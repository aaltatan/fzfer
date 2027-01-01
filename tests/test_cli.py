import csv
import subprocess
import sys
from pathlib import Path

import pytest
from fzfer.cli import app
from fzfer.models import Folder, MatchRow, Source
from fzfer.readers import load_names
from fzfer.search import FolderIndex, match_tier
from fzfer.text import normalize
from openpyxl import Workbook, load_workbook
from typer.testing import CliRunner

ROOT = "ملف وزارة التعليم العالي"
runner = CliRunner()


@pytest.fixture
def config(tmp_path: Path) -> Path:
    folders = {
        ("clients", "2026-2027"): ["أحمد علي حسن", "علي حسن", "علي حسن/وثائق علي حسن"],
        ("clients", "2025-2026"): ["احمد على حسن", "محمود حسن", "سامر عبدالله"],
        ("suppliers", "2026-2027"): [
            "كلية/ليلى حمزة",
            "معهد/ليلي حمزه",
            ".gitignore d",
        ],
    }
    lines: dict[str, list[str]] = {"clients": [], "suppliers": []}

    for (group, year), names in folders.items():
        root = tmp_path / group / year / ROOT

        for name in names:
            (root / name).mkdir(parents=True)

        lines[group].append(f'"{year}" = "{root.as_posix()}"')

    typo = (tmp_path / "clients/2025-2026" / f"{ROOT} ").as_posix()
    lines["clients"].append(f'"2024-2025" = "{typo}x"')

    path = tmp_path / "config.toml"
    text = "\n".join(f"[{group}]\n" + "\n".join(rows) for group, rows in lines.items())
    path.write_text(text, encoding="utf-8")

    return path


def search(config: Path, names: list[str], *args: str) -> list[list[str]]:
    names_file = config.with_name("names.txt")
    names_file.write_text("\n".join(names), encoding="utf-8")
    result = runner.invoke(app, ["search", "-s", str(names_file), "-c", str(config), *args])

    assert result.exit_code == 0, result.output

    return [line.split("\t") for line in result.stdout.splitlines()]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("أحمد", "احمد"),
        ("إيمان", "ايمان"),
        ("فاطمة", "فاطمه"),
        ("ليلى", "ليلي"),
        ("عبد الله", "عبدالله"),
        ("مُحَمَّد", "محمد"),
        ("علي_حسن", "علي  حسن"),
        ("نور الدين", "نورالدين"),
        ("نصر الله", "نصرالله"),
        ("علی کریم", "علي كريم"),
    ],
)
def test_spelling_variants_are_equal(left: str, right: str) -> None:

    assert normalize(left) == normalize(right)


def test_match_tiers() -> None:

    assert match_tier("علي حسن", "علي حسن") == 0
    assert match_tier("علي حسن", "احمد علي حسن") == 1

    assert match_tier("علي حسن", "حسن علي") == 2
    assert match_tier("علي", "العلي") == 2


def find(
    name: str,
    *folders: str,
    fuzzy: bool = False,
    fzf_options: tuple[str, ...] = ("--exact",),
) -> MatchRow:
    source = Source("clients", "2026-2027", "/root")
    index = FolderIndex(
        [Folder(source, f"/root/{folder}", normalize(folder)) for folder in folders],
        fuzzy=fuzzy,
        fzf_options=fzf_options,
    )
    (row,) = index.find(name)

    return row


@pytest.mark.needs_tools
@pytest.mark.parametrize("folder", ["أحمد علي حسن", "علي محمد سعيد حسن"])
def test_extra_words_are_uncertain(folder: str) -> None:

    assert find("علي حسن", folder).status == "UNCERTAIN"


@pytest.mark.needs_tools
def test_final_hamza_is_found_but_never_sure() -> None:
    # علا and علاء can be two different people.

    assert find("علاء حسن", "علا حسن").status == "UNCERTAIN"
    assert find("علا حسن", "علاء حسن").status == "UNCERTAIN"

    row = find("علاء حسن", "علا حسن", "علاء حسن")

    assert (row.status, row.path) == ("MATCHED", "/root/علاء حسن")


@pytest.mark.needs_tools
@pytest.mark.parametrize("typo", ["سامر حداذ", "سامرر حداد", "سامر حدد"])
def test_fuzzy_finds_typos(typo: str) -> None:

    assert find(typo, "سامر حداد").status == "NOT FOUND"

    row = find(typo, "مروان الحاج", "سامر حداد", fuzzy=True)

    assert (row.status, row.path) == ("UNCERTAIN", "/root/سامر حداد")


@pytest.mark.needs_tools
def test_fuzzy_ignores_unrelated_names() -> None:

    assert find("رنا", "مروان الحاج", fuzzy=True).status == "NOT FOUND"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1256", "utf-16"])
@pytest.mark.parametrize("ext", ["csv", "txt"])
def test_text_encodings(tmp_path: Path, ext: str, encoding: str) -> None:
    names_file = tmp_path / f"names.{ext}"
    names_file.write_text("الاسم\nعلي حسن\nليلى حمزة\n", encoding=encoding)

    assert load_names(names_file) == ["علي حسن", "ليلى حمزة"]


@pytest.mark.needs_tools
def test_fzf_options_change_what_is_found() -> None:

    assert find("سمر حدد", "سامر حداد").status == "NOT FOUND"
    assert find("سمر حدد", "سامر حداد", fzf_options=()).status == "UNCERTAIN"

    phrase = ("--exact", "--no-extended")

    assert find("علي حسن", "حسن علي", fzf_options=phrase).status == "NOT FOUND"

    last_word = ("--exact", "--nth=-1")

    assert find("علي", "علي حسن", fzf_options=last_word).status == "NOT FOUND"


@pytest.mark.needs_tools
def test_fzf_order_picks_between_equal_matches() -> None:
    folders = ("سامر علي حسن", "علي حسن محمد")
    plain = ("--exact", "--no-sort")

    assert find("علي حسن", *folders, fzf_options=plain).path == f"/root/{folders[0]}"

    row = find("علي حسن", *folders, fzf_options=(*plain, "--tac"))

    assert row.path == f"/root/{folders[1]}"


@pytest.mark.needs_tools
def test_fzf_options_from_the_command_line(config: Path) -> None:
    args = ("-g", "clients", "-l", "2026-2027")

    assert search(config, ["حسن علي"], *args)[0][1] == "UNCERTAIN"
    assert search(config, ["حسن علي"], *args, "--no-extended")[0][1] == "NOT FOUND"

    every = "--no-exact --nth 1..2 --scheme path --algo v1 --tiebreak begin,index --tac"

    assert search(config, ["علي حسن"], *args, *every.split())[0][1] == "MATCHED"


@pytest.mark.needs_tools
@pytest.mark.parametrize("option", ["--nth", "--scheme", "--algo", "--tiebreak"])
def test_bad_fzf_option_is_reported(config: Path, option: str) -> None:
    names = config.with_name("names.txt")
    names.write_text("علي حسن", encoding="utf-8")
    args = [
        "search",
        "-s",
        str(names),
        "-c",
        str(config),
        "-g",
        "clients",
        "-l",
        "2026-2027",
        option,
        "bad",
    ]
    result = runner.invoke(app, args)

    assert result.exit_code == 1
    assert "fzf failed" in result.stderr


@pytest.mark.needs_tools
def test_root_path_does_not_create_matches(config: Path) -> None:
    # "علي" is inside "التعليم" in the root, so the old search found محمود حسن.
    rows = search(config, ["علي حسن"], "-g", "clients", "-l", "2025-2026")

    assert [row[4].rsplit("/", 1)[-1] for row in rows] == ["احمد على حسن"]


@pytest.mark.needs_tools
def test_one_row_per_year_and_latest(config: Path) -> None:
    years = ("-l", "2025-2026", "-l", "2026-2027")
    rows = search(config, ["أحمد علي حسن"], "-g", "clients", *years)

    assert [(row[1], row[3]) for row in rows] == [
        ("MATCHED", "2026-2027"),
        ("MATCHED", "2025-2026"),
    ]

    assert search(config, ["أحمد علي حسن"], "-g", "clients", *years, "--latest") == rows[:1]


@pytest.mark.needs_tools
def test_exact_name_wins_and_nested_folder_is_ignored(config: Path) -> None:
    (row,) = search(config, ["علي حسن"], "-g", "clients", "-l", "2026-2027")

    assert row[1] == "MATCHED"
    assert row[4].endswith(f"{ROOT}/علي حسن")


@pytest.mark.needs_tools
def test_ambiguous_lists_alternatives(config: Path) -> None:
    (row,) = search(config, ["ليلى حمزة"], "-g", "suppliers", "-l", "2026-2027")

    assert row[1] == "AMBIGUOUS"
    assert row[5]


@pytest.mark.needs_tools
def test_not_found_and_fuzzy(config: Path) -> None:

    assert search(config, ["سامر عبدله"], "-g", "clients", "-l", "2025-2026")[0][1] == "NOT FOUND"
    (row,) = search(config, ["سامر عبدله"], "-g", "clients", "-l", "2025-2026", "--fuzzy")

    assert row[1] == "UNCERTAIN"


@pytest.mark.needs_tools
def test_missing_folder_is_reported(config: Path) -> None:
    names = config.with_name("names.txt")
    names.write_text("علي حسن", encoding="utf-8")
    args = [
        "search",
        "-s",
        str(names),
        "-c",
        str(config),
        "-g",
        "clients",
        "-l",
        "2024-2025",
        "-l",
        "2025-2026",
    ]

    assert "SKIPPED clients 2024-2025" in runner.invoke(app, args).stderr

    result = runner.invoke(app, ["check", "-c", str(config)])

    assert result.exit_code == 1
    assert "did you mean" in result.stderr


def test_header_is_skipped_and_bad_excel_is_reported(tmp_path: Path) -> None:
    good, bad = tmp_path / "good.xlsx", tmp_path / "bad.xlsx"
    book = Workbook()
    book.active.append(["الاسم"])
    book.active.append(["علي حسن"])
    book.save(good)
    bad.write_text("not excel")

    assert load_names(good) == ["علي حسن"]

    with pytest.raises(ValueError, match="not a valid Excel file"):
        load_names(bad)


@pytest.mark.needs_tools
@pytest.mark.parametrize("ext", ["csv", "txt", "xlsx"])
def test_exports(config: Path, ext: str) -> None:
    output = config.with_name(f"out.{ext}")
    search(config, ["علي حسن"], "-g", "clients", "-l", "2026-2027", "-o", str(output))

    if ext == "xlsx":
        rows = [list(row) for row in load_workbook(output).active.values]
    else:
        with output.open(encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file, delimiter="\t" if ext == "txt" else ","))

    assert rows[0][:2] == ["name", "status"]
    assert rows[1][:2] == ["علي حسن", "MATCHED"]


def write_config(tmp_path: Path, toml: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(toml, encoding="utf-8")

    return path


def group_toml(tmp_path: Path, group: str, labels: list[str], person: str) -> str:
    lines = [f"[{group}]"]

    for label in labels:
        root = tmp_path / group / label
        (root / person).mkdir(parents=True)
        lines.append(f'"{label}" = "{root.as_posix()}"')

    return "\n".join(lines) + "\n"


@pytest.mark.needs_tools
def test_all_groups_are_searched_by_default(config: Path) -> None:
    rows = search(config, ["علي حسن", "ليلى حمزة"], "-l", "2026-2027")

    assert {row[2] for row in rows} == {"clients", "suppliers"}


@pytest.mark.needs_tools
def test_several_groups_and_a_repeated_one(config: Path) -> None:
    args = ("-g", "clients", "-g", "suppliers", "-g", "clients", "-l", "2026-2027")
    (row,) = search(config, ["علي حسن"], *args)

    assert (row[1], row[2]) == ("MATCHED", "clients")


@pytest.mark.needs_tools
def test_unknown_group_lists_the_known_ones(config: Path) -> None:
    names = config.with_name("names.txt")
    names.write_text("علي حسن", encoding="utf-8")
    args = ["search", "-s", str(names), "-c", str(config), "-g", "nope", "-l", "2026-2027"]
    result = runner.invoke(app, args)

    assert result.exit_code == 1
    assert "nope" in result.stderr
    assert "clients, suppliers" in result.stderr


@pytest.mark.needs_tools
def test_config_order_decides_the_latest_label(tmp_path: Path) -> None:
    # Sorting the labels as text, newest first, would put "old" first.
    config = write_config(tmp_path, group_toml(tmp_path, "work", ["new", "old"], "Sam Lee"))
    rows = search(config, ["sam lee"], "-l", "old", "-l", "new")

    assert [row[3] for row in rows] == ["new", "old"]
    assert search(config, ["sam lee"], "-l", "old", "-l", "new", "--latest") == rows[:1]


@pytest.mark.needs_tools
def test_label_order_is_merged_across_groups(tmp_path: Path) -> None:
    # The first group has only the old label, so first-seen order would be wrong.
    config = write_config(
        tmp_path,
        group_toml(tmp_path, "a", ["2025"], "Sam Lee")
        + group_toml(tmp_path, "b", ["2026", "2025"], "Sam Lee"),
    )
    (row,) = search(config, ["Sam Lee"], "-l", "2025", "-l", "2026", "--latest")

    assert row[3] == "2026"


def test_conflicting_label_order_is_reported(tmp_path: Path) -> None:
    config = write_config(
        tmp_path,
        group_toml(tmp_path, "a", ["x", "y"], "Sam Lee")
        + group_toml(tmp_path, "b", ["y", "x"], "Sam Lee"),
    )
    result = runner.invoke(app, ["check", "-c", str(config)])

    assert result.exit_code == 2
    assert "same order" in result.stderr


def test_empty_config_is_reported(tmp_path: Path) -> None:
    result = runner.invoke(app, ["check", "-c", str(write_config(tmp_path, ""))])

    assert result.exit_code == 2
    assert "No groups" in result.stderr


@pytest.mark.needs_tools
def test_no_terminal_asks_for_the_label_option(config: Path) -> None:
    # A real process: on Windows the null device claims to be a terminal.
    names = config.with_name("names.txt")
    names.write_text("علي حسن", encoding="utf-8")
    code = "from fzfer.cli import app; app()"
    result = subprocess.run(
        [sys.executable, "-c", code, "search", "-s", str(names), "-c", str(config)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 1
    assert "pass them with --label" in result.stderr


@pytest.mark.needs_tools
def test_command_aliases(config: Path) -> None:
    names = config.with_name("names.txt")
    names.write_text("علي حسن", encoding="utf-8")
    args = ["-s", str(names), "-c", str(config), "-g", "clients", "-l", "2026-2027"]
    short, full = (runner.invoke(app, [name, *args]) for name in ("s", "search"))

    assert short.exit_code == 0, short.output
    assert short.stdout == full.stdout
    assert "MISSING" in runner.invoke(app, ["c", "-c", str(config)]).stderr
