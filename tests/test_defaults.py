"""The [defaults] section of the config sets search options; flags win over it."""

from pathlib import Path

import pytest
from fzfer.cli import app
from fzfer.config import load_groups
from typer.testing import CliRunner, Result

runner = CliRunner()


def write(tmp_path: Path, defaults: str) -> Path:
    lines = ["[defaults]", defaults]

    for group in ("clients", "projects"):
        lines.append(f"[{group}]")

        for label in ("2026", "2025"):
            root = tmp_path / group / label
            (root / "Sara Haddad").mkdir(parents=True)
            lines.append(f'"{label}" = "{root.as_posix()}"')

    path = tmp_path / "config.toml"
    path.write_text("\n".join(lines), encoding="utf-8")
    (tmp_path / "names.txt").write_text("Sara Hadad\nSara Haddad", encoding="utf-8")

    return path


def search(config: Path, *args: str) -> Result:
    names_file = config.with_name("names.txt")

    # The config comes last: it must be read before the options in front of it.
    return runner.invoke(app, ["search", "-s", str(names_file), *args, "-c", str(config)])


def found(result: Result) -> list[tuple[str, ...]]:
    assert result.exit_code == 0, result.output

    rows = [line.split("\t") for line in result.stdout.splitlines()]

    return [tuple(row[1:4]) for row in rows]


DEFAULTS = 'group = ["clients"]\nlabel = ["2026", "2025"]\nlatest = true\nfuzzy = true'


@pytest.mark.needs_tools
def test_defaults_are_used(tmp_path: Path) -> None:
    result = search(write(tmp_path, DEFAULTS))

    assert found(result) == [("UNCERTAIN", "clients", "2026"), ("MATCHED", "clients", "2026")]


@pytest.mark.needs_tools
def test_flags_win_over_defaults(tmp_path: Path) -> None:
    args = ["-g", "projects", "-l", "2025", "-l", "2026", "--no-latest", "--no-fuzzy"]
    result = search(write(tmp_path, DEFAULTS), *args)

    assert found(result) == [
        ("NOT FOUND", "", ""),
        ("MATCHED", "projects", "2026"),
        ("MATCHED", "projects", "2025"),
    ]


@pytest.mark.needs_tools
def test_fzf_defaults_reach_fzf(tmp_path: Path) -> None:
    config = write(tmp_path, 'label = ["2026"]\nscheme = "wrong"')

    assert search(config).exit_code == 1
    assert search(config, "--scheme", "path").exit_code == 0


@pytest.mark.needs_tools
def test_one_label_needs_no_list(tmp_path: Path) -> None:
    result = search(write(tmp_path, 'group = "projects"\nlabel = "2025"'))

    assert found(result) == [("NOT FOUND", "", ""), ("MATCHED", "projects", "2025")]


@pytest.mark.parametrize(
    ("defaults", "error"),
    [
        ("lastest = true", "lastest"),
        ('output = "results.csv"', "output"),
        ('latest = "maybe"', "--latest"),
    ],
)
def test_bad_defaults_are_reported(tmp_path: Path, defaults: str, error: str) -> None:
    result = search(write(tmp_path, defaults))

    assert result.exit_code == 2, result.output
    assert error in result.stderr


def test_defaults_must_be_a_table(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('defaults = 1\n[work]\n"2026" = "/root"', encoding="utf-8")
    result = runner.invoke(app, ["check", "-c", str(path)])

    assert result.exit_code == 2, result.output
    assert "[defaults]" in result.stderr


def test_defaults_are_not_a_group(tmp_path: Path) -> None:
    config = write(tmp_path, DEFAULTS)

    assert list(load_groups(config)) == ["clients", "projects"]
    assert runner.invoke(app, ["check", "-c", str(config)]).exit_code == 0
