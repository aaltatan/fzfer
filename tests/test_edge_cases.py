"""Failures and unusual input."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
import typer
from fzfer.cli import app
from fzfer.cli.commands import choose_labels
from fzfer.config import load_groups, suggest_path
from fzfer.exporters import get_exporter
from fzfer.models import Folder, MatchRow, Source, Status
from fzfer.readers import load_names
from fzfer.search import list_folders, order_rows, pick_best
from fzfer.text import normalize
from openpyxl import Workbook
from typer.testing import CliRunner, Result

type Run = Callable[..., Result]

SOURCE = Source("work", "2026", "/root")
runner = CliRunner()


@pytest.fixture
def run(tmp_path: Path) -> Run:
    """Search for names in a 2026 folder that has Sam Lee and Mona Adel."""
    root = tmp_path / "2026"

    for person in ("Sam Lee", "Mona Adel"):
        (root / person).mkdir(parents=True)

    config = tmp_path / "config.toml"
    config.write_text(f'[work]\n"2026" = "{root.as_posix()}"\n', encoding="utf-8")
    names_file = tmp_path / "names.txt"

    def search(names: list[str], *args: str) -> Result:
        names_file.write_text("\n".join(names), encoding="utf-8")

        return runner.invoke(app, ["search", "-s", str(names_file), "-c", str(config), *args])

    return search


def fake_fd(monkeypatch: pytest.MonkeyPatch, code: int, stdout: str, stderr: str) -> None:
    done = subprocess.CompletedProcess([], code, stdout, stderr)
    monkeypatch.setattr("fzfer.search.resolve_executable", lambda name: name)
    monkeypatch.setattr("fzfer.search.subprocess.run", lambda *_, **__: done)


@pytest.mark.parametrize(
    ("stderr", "detail"), [("access denied\n", "access denied"), ("", "fd exited with code 2")]
)
def test_failed_scan_is_an_error(
    monkeypatch: pytest.MonkeyPatch, stderr: str, detail: str
) -> None:
    fake_fd(monkeypatch, 2, "", stderr)

    with pytest.raises(RuntimeError, match=f"Failed to scan /root: {detail}"):
        list_folders(SOURCE)


def test_partly_failed_scan_keeps_the_folders_and_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_fd(monkeypatch, 1, "/root/Sam Lee/\0/root/Mona/\0", "access denied: x\n")
    folders, warning = list_folders(SOURCE)

    assert [folder.path for folder in folders] == ["/root/Sam Lee", "/root/Mona"]
    assert warning == "access denied: x"


def test_empty_root_has_no_folders(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_fd(monkeypatch, 0, "", "")

    assert list_folders(SOURCE) == ([], None)


@pytest.mark.needs_tools
def test_scan_warning_is_shown(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("fzfer.cli.commands.list_folders", lambda _: ([], "access denied"))
    result = run(["Sam Lee"], "-l", "2026")

    assert result.exit_code == 0
    assert "Warning: access denied" in result.stderr
    assert "NOT FOUND" in result.stdout


@pytest.mark.needs_tools
def test_personal_fzf_defaults_are_ignored(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FZF_DEFAULT_OPTS", "--no-such-option")

    assert "MATCHED" in run(["Sam Lee"], "-l", "2026").stdout


@pytest.mark.needs_tools
@pytest.mark.parametrize("name", ["!!!", "'", "| ^ $", "ء"])
def test_name_without_letters_is_not_found(run: Run, name: str) -> None:
    result = run([name], "-l", "2026")

    assert result.exit_code == 0
    assert result.stdout.split("\t")[:2] == [name, "NOT FOUND"]


@pytest.mark.needs_tools
@pytest.mark.parametrize("name", ["!Sam Lee", "'Sam Lee'", "^Sam Lee$", "Sam | Lee", "SAM-LEE"])
def test_fzf_syntax_in_a_name_is_plain_text(run: Run, name: str) -> None:

    assert run([name], "-l", "2026").stdout.split("\t")[1] == "MATCHED"


@pytest.mark.needs_tools
def test_two_names_for_one_folder_warn(run: Run) -> None:
    result = run(["Sam Lee", "Sam"], "-l", "2026")

    assert "2 different names matched the same folder" in result.stderr
    assert "same folder" not in run(["Sam Lee", "SAM  LEE"], "-l", "2026").stderr


@pytest.mark.needs_tools
def test_summary_counts_every_status(run: Run) -> None:
    stderr = run(["Sam Lee", "Mona", "Nobody"], "-l", "2026").stderr

    assert "3 names: 1 MATCHED, 0 AMBIGUOUS, 1 UNCERTAIN, 1 NOT FOUND" in stderr


@pytest.mark.needs_tools
def test_unknown_label_lists_the_known_ones(run: Run) -> None:
    result = run(["Sam Lee"], "-l", "1999")

    assert result.exit_code == 1
    assert "Unknown label(s): 1999. Use: 2026." in result.stderr


@pytest.mark.needs_tools
def test_no_reachable_folder_is_an_error(run: Run, tmp_path: Path) -> None:
    (tmp_path / "2026").rename(tmp_path / "moved")
    result = run(["Sam Lee"], "-l", "2026")

    assert result.exit_code == 1
    assert "None of the selected folders can be reached" in result.stderr


@pytest.mark.needs_tools
def test_failed_export_still_prints_the_results(run: Run, tmp_path: Path) -> None:
    output = tmp_path / "out.csv"
    output.mkdir()  # a folder cannot be written as a file
    result = run(["Sam Lee"], "-l", "2026", "-o", str(output))

    assert result.exit_code == 1
    assert "MATCHED" in result.stdout
    assert "Exported" not in result.stderr


@pytest.mark.parametrize("output", ["out.pdf", "out", "no-folder/out.csv"])
def test_bad_output_is_rejected_before_searching(run: Run, tmp_path: Path, output: str) -> None:
    result = run(["Sam Lee"], "-l", "2026", "-o", str(tmp_path / output))

    assert result.exit_code == 2
    assert result.stdout == ""


@pytest.mark.parametrize(("answer", "expected"), [(["2025"], ["2025"]), (None, None)])
def test_label_prompt(
    monkeypatch: pytest.MonkeyPatch, answer: list[str] | None, expected: list[str] | None
) -> None:
    class Terminal:
        def isatty(self) -> bool:
            return True

    class Prompt:
        def ask(self) -> list[str] | None:
            return answer

    asked: dict[str, list] = {}

    def checkbox(_: str, **options: list) -> Prompt:
        asked.update(options)

        return Prompt()

    monkeypatch.setattr("fzfer.cli.commands.sys.stdin", Terminal())
    monkeypatch.setattr("fzfer.cli.commands.sys.stderr", Terminal())
    monkeypatch.setattr("fzfer.cli.commands.create_output", lambda **_: None)
    monkeypatch.setattr("fzfer.cli.commands.questionary.checkbox", checkbox)

    if expected is None:  # Ctrl+C in the prompt is not an error
        with pytest.raises(typer.Exit) as stopped:
            choose_labels(["2026", "2025"], [])

        assert stopped.value.exit_code == 0
    else:
        assert choose_labels(["2026", "2025"], []) == expected

    assert [choice.checked for choice in asked["choices"]] == [True, False]


@pytest.mark.parametrize("command", [[], ["search"]])
def test_no_arguments_shows_help(command: list[str]) -> None:

    assert "Usage" in runner.invoke(app, command).output


@pytest.mark.parametrize(
    ("toml", "error"),
    [
        ("[work", "Invalid TOML"),
        ('work = "/root"', r"Invalid config section '\[work\]'"),
        ("[work]", "No groups with folders"),
    ],
)
def test_bad_config(tmp_path: Path, toml: str, error: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(toml, encoding="utf-8")

    with pytest.raises((TypeError, ValueError), match=error):
        load_groups(path)

    assert runner.invoke(app, ["check", "-c", str(path)]).exit_code == 2


def test_config_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[عمل]\n"2026" = "/root"', encoding="cp1256")

    with pytest.raises(ValueError, match="Invalid TOML"):
        load_groups(path)


def test_empty_group_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('[empty]\n[work]\n"2026" = "/root"', encoding="utf-8")

    assert load_groups(path) == {"work": {"2026": "/root"}}


def test_missing_config_is_reported(tmp_path: Path) -> None:

    assert runner.invoke(app, ["check", "-c", str(tmp_path / "none.toml")]).exit_code == 2


def test_no_suggestion_without_a_close_sibling(tmp_path: Path) -> None:
    (tmp_path / "invoices").mkdir()

    assert suggest_path(str(tmp_path / "zzz")) is None
    assert suggest_path(str(tmp_path / "no-parent" / "invoices")) is None


@pytest.mark.parametrize(
    ("file_name", "text", "error"),
    [
        ("names.pdf", "Sam", "Unsupported input format '.pdf'"),
        ("names.txt", "", "No names found"),
        ("names.txt", " \n\t\n", "No names found"),
        ("names.csv", "Name\n", "No names found"),
    ],
)
def test_bad_names_file(tmp_path: Path, file_name: str, text: str, error: str) -> None:
    path = tmp_path / file_name
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match=error):
        load_names(path)


def test_only_the_first_column_and_filled_rows_are_read(tmp_path: Path) -> None:
    csv_file = tmp_path / "NAMES.CSV"
    csv_file.write_text('"Lee, Sam",x\n\n  Mona  ,y\n,z\n', encoding="utf-8")

    assert load_names(csv_file) == ["Lee, Sam", "Mona"]

    book = Workbook()

    for row in (["Sam", "x"], [None, "y"], [123, "z"]):
        book.active.append(row)

    book.save(tmp_path / "names.xlsx")

    assert load_names(tmp_path / "names.xlsx") == ["Sam", "123"]


def test_exporter_ignores_the_case_of_the_extension() -> None:

    assert get_exporter(Path("OUT.CSV")) is get_exporter(Path("out.csv"))


@pytest.mark.parametrize("text", ["", "   ", "!?-", "ًٌٍ"])
def test_text_without_letters_is_empty(text: str) -> None:

    assert normalize(text) == ""


def test_latest_prefers_a_sure_match_over_a_newer_unsure_one() -> None:
    new = MatchRow("Sam", Status.UNCERTAIN, label="2026")
    old = MatchRow("Sam", Status.MATCHED, label="2025")
    older = MatchRow("Sam", Status.UNCERTAIN, label="2024")
    labels = ["2026", "2025", "2024"]

    assert order_rows([older, old, new], labels, latest=True) == [old]
    assert order_rows([older, new], labels, latest=True) == [new]
    assert order_rows([older, old, new], labels, latest=False) == [new, old, older]
    assert order_rows([], labels, latest=True) == []


def test_similar_path_start_is_not_nested() -> None:
    # "/root/a/Sam" is not the parent of "/root/a/Sam 2/Sam".
    paths = ("/root/a/Sam", "/root/a/Sam/Sam", "/root/a/Sam 2/Sam")
    row = pick_best("Sam", "sam", [Folder(SOURCE, path, "sam") for path in paths])

    assert (row.status, row.path) == (Status.AMBIGUOUS, paths[0])
    assert row.alternatives == (paths[2],)
