"""fzfer on a PC without fd or fzf. These tests need neither tool installed."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fzfer.cli import app
from fzfer.models import Source
from fzfer.search import FolderIndex, list_folders, resolve_executable
from typer.testing import CliRunner

runner = CliRunner()


def add_tool(bin_dir: Path, name: str) -> Path:
    """Add an empty program: it is found on PATH, but it cannot run."""
    tool = bin_dir / (f"{name}.exe" if os.name == "nt" else name)
    tool.touch()
    tool.chmod(0o755)

    return tool


@pytest.fixture
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make an empty folder the only one on PATH."""
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", str(path))

    return path


@pytest.fixture
def args(tmp_path: Path) -> list[str]:
    root = tmp_path / "2026"
    (root / "Sam Lee").mkdir(parents=True)

    names = tmp_path / "names.txt"
    names.write_text("Sam Lee", encoding="utf-8")

    config = tmp_path / "config.toml"
    config.write_text(f'[work]\n"2026" = "{root.as_posix()}"\n', encoding="utf-8")

    return ["-s", str(names), "-c", str(config)]


@pytest.mark.parametrize("command", ["search", "s"])
@pytest.mark.parametrize(
    ("installed", "missing"),
    [((), "fd"), (("fzf",), "fd"), (("fd",), "fzf")],
    ids=["no tools", "no fd", "no fzf"],
)
def test_search_names_the_missing_tool(
    bin_dir: Path, args: list[str], command: str, installed: tuple[str, ...], missing: str
) -> None:
    for name in installed:
        add_tool(bin_dir, name)

    result = runner.invoke(app, [command, *args, "-l", "2026"])

    assert result.exit_code == 1
    assert f"'{missing}' was not found on PATH" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("installed", ["fd", "fzf"])
def test_missing_tool_is_reported_before_asking_or_scanning(
    bin_dir: Path, args: list[str], monkeypatch: pytest.MonkeyPatch, installed: str
) -> None:
    def fail(*_: object) -> None:
        pytest.fail("went on without the missing tool")

    add_tool(bin_dir, installed)
    monkeypatch.setattr("fzfer.cli.commands.choose_labels", fail)
    monkeypatch.setattr("fzfer.cli.commands.scan", fail)

    assert "was not found on PATH" in runner.invoke(app, ["search", *args]).stderr


@pytest.mark.parametrize("installed", ["fd", "fzf"])
def test_missing_tool_keeps_the_old_export(
    bin_dir: Path, tmp_path: Path, args: list[str], installed: str
) -> None:
    add_tool(bin_dir, installed)
    output = tmp_path / "out.csv"
    output.write_text("old results", encoding="utf-8")

    result = runner.invoke(app, ["search", *args, "-l", "2026", "-o", str(output)])

    assert result.exit_code == 1
    assert output.read_text(encoding="utf-8") == "old results"


def test_fzf_that_cannot_run_is_reported(bin_dir: Path, args: list[str]) -> None:
    add_tool(bin_dir, "fd")
    add_tool(bin_dir, "fzf")

    result = runner.invoke(app, ["search", *args, "-l", "2026"])

    assert result.exit_code == 1
    assert "Error:" in result.stderr


def test_no_tools_in_a_real_process_shows_no_traceback(bin_dir: Path, args: list[str]) -> None:
    code = "from fzfer.cli import app; app()"
    result = subprocess.run(
        [sys.executable, "-c", code, "search", *args, "-l", "2026"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    assert result.returncode == 1
    assert "'fd' was not found on PATH" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.usefixtures("bin_dir")
@pytest.mark.parametrize("command", ["check", "c"])
def test_check_works_without_tools(args: list[str], command: str) -> None:
    result = runner.invoke(app, [command, *args[2:]])

    assert result.exit_code == 0
    assert "OK" in result.stderr


@pytest.mark.usefixtures("bin_dir")
@pytest.mark.parametrize("command", [[], ["search"], ["check"]])
def test_help_works_without_tools(command: list[str]) -> None:
    result = runner.invoke(app, [*command, "--help"])

    assert result.exit_code == 0
    assert "Usage" in result.stdout


def test_resolve_executable(bin_dir: Path) -> None:
    with pytest.raises(FileNotFoundError, match="'fd' was not found on PATH"):
        resolve_executable("fd")

    tool = add_tool(bin_dir, "fd")

    assert Path(resolve_executable("fd")).samefile(tool)


@pytest.mark.usefixtures("bin_dir")
def test_scan_and_index_need_their_tool(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="'fd'"):
        list_folders(Source("work", "2026", str(tmp_path)))

    with pytest.raises(FileNotFoundError, match="'fzf'"):
        FolderIndex([])
