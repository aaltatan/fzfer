"""Where to search: folders on the command line, or groups picked from a config."""

import os
from pathlib import Path

import pytest
import typer
from fzfer.cli import app
from fzfer.cli.commands import repeat_command
from typer.testing import CliRunner, Result

runner = CliRunner()


@pytest.fixture(autouse=True)
def default_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use a default config that doesn't exist yet, not the one of this computer."""
    path = tmp_path / "default.toml"
    monkeypatch.setattr("fzfer.cli.dependencies.DEFAULT_CONFIG_PATH", path)

    return path


@pytest.fixture
def names(tmp_path: Path) -> Path:
    path = tmp_path / "names.txt"
    path.write_text("Sam Lee", encoding="utf-8")

    return path


@pytest.fixture
def folders(tmp_path: Path) -> tuple[str, str]:
    """Make two folders called 2026, each with a Sam Lee inside."""
    roots = (tmp_path / "b" / "2026", tmp_path / "a" / "2026")

    for root in roots:
        (root / "Sam Lee").mkdir(parents=True)

    return roots[0].as_posix(), roots[1].as_posix()


def write_config(path: Path, folders: tuple[str, str], defaults: str = "") -> Path:
    first, second = folders
    path.write_text(
        f"[defaults]\n{defaults}\n"
        f'[clients]\n"2026" = "{first}"\n'
        f'["my projects"]\n"2026" = "{second}"\n"old" = "{second}"\n',
        encoding="utf-8",
    )

    return path


def search(names: Path, *args: str) -> Result:
    return runner.invoke(app, ["search", "-s", str(names), *args])


def error(result: Result) -> str:
    """Return the message without the box and the line breaks around it."""
    return " ".join(result.stderr.replace("\u2502", " ").split())


def rows(result: Result) -> list[list[str]]:
    assert result.exit_code == 0, result.output

    return [line.split("\t") for line in result.stdout.splitlines()]


@pytest.mark.needs_tools
def test_folders_need_no_config(names: Path, folders: tuple[str, str]) -> None:
    result = search(names, *folders)

    assert [row[1:5] for row in rows(result)] == [
        ["MATCHED", "", folder, f"{folder}/Sam Lee"] for folder in folders
    ]
    assert "Next time" not in result.stderr


@pytest.mark.needs_tools
def test_latest_prefers_the_first_folder(names: Path, folders: tuple[str, str]) -> None:
    (row,) = rows(search(names, *folders, "--latest"))

    assert row[3] == folders[0]


@pytest.mark.needs_tools
def test_same_folder_twice_is_searched_once(names: Path, folders: tuple[str, str]) -> None:
    same = [folders[0], f"{folders[0]}/", f"{folders[0]}/../2026"]

    if os.name == "nt":
        same.append(folders[0].upper())

    assert len(rows(search(names, *same))) == 1


@pytest.mark.needs_tools
def test_relative_folder_is_shown_in_full(
    names: Path, folders: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(folders[0])

    assert rows(search(names, "."))[0][3] == folders[0]


@pytest.mark.needs_tools
def test_folders_keep_the_other_defaults(
    names: Path, folders: tuple[str, str], default_config: Path
) -> None:
    write_config(default_config, folders, 'group = "clients"\nlabel = "2026"\nlatest = true')
    (row,) = rows(search(names, *reversed(folders)))

    assert row[2:4] == ["", folders[1]]


@pytest.mark.parametrize("option", ["-c", "-g", "-l"])
def test_folders_and_config_options_conflict(
    names: Path, folders: tuple[str, str], tmp_path: Path, option: str
) -> None:
    config = write_config(tmp_path / "config.toml", folders)
    value = str(config) if option == "-c" else "2026"
    result = search(names, folders[0], option, value)

    assert result.exit_code == 2
    assert f"Remove the folders or {option}" in error(result)


def test_missing_folder_is_rejected(names: Path, tmp_path: Path) -> None:

    assert search(names, str(tmp_path / "nope")).exit_code == 2


def test_old_form_shows_the_new_one(names: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(names.parent)
    result = runner.invoke(app, ["search", names.name, "-l", "2026"])

    assert result.exit_code == 2
    assert "fzfer search -s names.txt" in error(result)


def test_nothing_to_search_shows_both_ways(names: Path) -> None:
    result = search(names)

    assert result.exit_code == 2
    assert "fzfer search -s names.txt FOLDER" in error(result)
    assert "default.toml" in error(result).replace(" ", "")


def test_check_without_a_config_is_an_error() -> None:
    result = runner.invoke(app, ["check"])

    assert result.exit_code == 2
    assert "default.toml" in error(result).replace(" ", "")


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Answer each prompt with its ticked choices, and record all its choices."""
    prompts: list[list[str]] = []

    def ask(_: str, choices: list[str], *, all_checked: bool) -> list[str]:
        prompts.append(list(choices))

        return list(choices) if all_checked else list(choices)[:1]

    monkeypatch.setattr("fzfer.cli.commands.ask", ask)
    monkeypatch.setattr("sys.argv", ["fzfer", "s", "-s", "names.txt", "--no-latest"])

    return prompts


GROUPS = ["clients", "my projects"]


@pytest.mark.needs_tools
@pytest.mark.parametrize(
    ("args", "prompts", "found"),
    [
        ((), [GROUPS, ["2026", "old"]], GROUPS),
        (("-g", "clients"), [["2026"]], ["clients"]),
        (("-l", "2026"), [], GROUPS),
        (("-g", "clients", "-l", "2026"), [], ["clients"]),
    ],
)
def test_prompts(
    names: Path,
    folders: tuple[str, str],
    default_config: Path,
    asked: list[list[str]],
    args: tuple[str, ...],
    prompts: list[list[str]],
    found: list[str],
) -> None:
    write_config(default_config, folders)
    result = search(names, *args)

    assert [row[2] for row in rows(result)] == found
    assert asked == prompts
    assert ("Next time: fzfer s -s names.txt --no-latest -l 2026" in result.stderr) == bool(prompts)


@pytest.mark.needs_tools
def test_ticked_groups_decide_the_labels(
    names: Path,
    folders: tuple[str, str],
    default_config: Path,
    asked: list[list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_config(default_config, folders)

    def ask(_: str, choices: list[str], *, all_checked: bool) -> list[str]:
        asked.append(list(choices))

        return [choices[-1]]

    monkeypatch.setattr("fzfer.cli.commands.ask", ask)
    result = search(names)

    assert asked == [GROUPS, ["2026", "old"]]
    assert [row[2:4] for row in rows(result)] == [["my projects", "old"]]
    assert '-g "my projects" -l old' in result.stderr.replace("'", '"')


@pytest.mark.needs_tools
def test_one_group_is_not_asked_for(
    names: Path, folders: tuple[str, str], default_config: Path, asked: list[list[str]]
) -> None:
    default_config.write_text(f'[clients]\n"2026" = "{folders[0]}"\n', encoding="utf-8")
    rows(search(names))

    assert asked == [["2026"]]


def test_repeat_command_quotes_what_the_shell_would_split() -> None:
    command = repeat_command(["s", "-s", "my names.txt"], ["A&B"], ["أرشيف"])

    assert command.replace("'", '"').startswith('fzfer s -s "my names.txt" -g "A&B" -l ')
    assert "أرشيف" in command


@pytest.mark.needs_tools
def test_cancelled_prompt_is_not_an_error(
    names: Path, folders: tuple[str, str], default_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cancel(*_: object, **__: object) -> None:
        raise typer.Exit(code=0)

    write_config(default_config, folders)
    monkeypatch.setattr("fzfer.cli.commands.ask", cancel)
    result = search(names)

    assert (result.exit_code, result.output) == (0, "")
