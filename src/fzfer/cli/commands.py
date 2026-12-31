"""Find the folder of every name listed in a names file."""

import io
import sys
from collections import defaultdict
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

import questionary
import typer
from prompt_toolkit.output import create_output
from rich.console import Console
from rich.markup import escape
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from typer_di import Depends, TyperDI
from typer_swissknife import command

from fzfer.cli.dependencies import SearchOptions, get_groups, get_names, get_options
from fzfer.config import get_sources, order_labels, suggest_path
from fzfer.exporters import get_exporter
from fzfer.models import Folder, Groups, MatchRow, Source, Status
from fzfer.search import FolderIndex, list_folders, order_rows, resolve_executable
from fzfer.text import normalize

MAX_WORKERS = 8

err_console = Console(stderr=True)
app = TyperDI(
    help="Find the folder of every name listed in a names file.",
    no_args_is_help=True,
)


def fail(exc: Exception) -> typer.Exit:
    err_console.print(f"[bold red]Error:[/bold red] {escape(str(exc))}")

    return typer.Exit(code=1)


def warn(message: str) -> None:
    err_console.print(f"[yellow]Warning:[/yellow] {escape(message)}", soft_wrap=True)


def choose_labels(available: Sequence[str], requested: Sequence[str]) -> list[str]:
    if requested:
        if unknown := [label for label in requested if label not in available]:
            msg = f"Unknown label(s): {', '.join(unknown)}. Use: {', '.join(available)}."
            raise ValueError(msg)

        return list(requested)

    # The prompt is drawn on stderr; on Windows even the null device is a tty stdin.
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        msg = "No terminal to ask for the labels; pass them with --label."
        raise ValueError(msg)

    selected: list[str] | None = questionary.checkbox(
        "Select the label(s) to include:",
        choices=[
            questionary.Choice(title=label, value=label, checked=(index == 0))
            for index, label in enumerate(available)
        ],
        validate=lambda items: True if items else "Please select at least one label.",
        output=create_output(stdout=sys.stderr),  # keep stdout clean for results
    ).ask()

    if selected is None:
        raise typer.Exit(code=0)

    return selected


def keep_reachable(sources: Sequence[Source]) -> list[Source]:
    reachable: list[Source] = []

    for source in sources:
        if Path(source.root).is_dir():
            reachable.append(source)
        else:
            warn(f"SKIPPED {source.group} {source.label}, not found: {source.root}")

    if not reachable:
        msg = "None of the selected folders can be reached."
        raise FileNotFoundError(msg)

    return reachable


def scan(sources: Sequence[Source]) -> list[Folder]:
    folders: list[Folder] = []

    with ThreadPoolExecutor(MAX_WORKERS) as pool:
        for found, warning in pool.map(list_folders, sources):
            folders.extend(found)

            if warning is not None:
                warn(warning)

    return folders


def match_names(
    names: Sequence[str], index: FolderIndex, labels: Sequence[str], *, latest: bool
) -> Iterator[MatchRow]:
    with (
        Progress(
            SpinnerColumn(),
            TextColumn("{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=err_console,
            transient=True,
        ) as progress,
        ThreadPoolExecutor(MAX_WORKERS) as pool,
    ):
        for rows in progress.track(
            pool.map(index.find, names),
            total=len(names),
            description="Matching names...",
        ):
            yield from order_rows(rows, labels, latest=latest)


def warn_shared_folders(results: Sequence[MatchRow]) -> None:
    owners: dict[str, set[str]] = defaultdict(set)

    for row in results:
        if row.path:
            owners[row.path].add(normalize(row.name))

    for path, names in owners.items():
        if len(names) > 1:
            warn(f"{len(names)} different names matched the same folder: {path}")


def print_results(results: Sequence[MatchRow]) -> None:
    # Redirected output on Windows may use an encoding without Arabic letters.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    for row in results:
        typer.echo("\t".join(row.as_cells()))


def print_summary(results: Sequence[MatchRow]) -> None:
    names: dict[Status, set[str]] = defaultdict(set)

    for row in results:
        names[row.status].add(row.name)

    summary = ", ".join(f"{len(names[status])} {status.value}" for status in Status)
    total = len({row.name for row in results})
    err_console.print(f"[green]{total} names:[/green] {summary}")


@command(app, aliases=("s",), no_args_is_help=True)
def search(
    names: Annotated[list[str], Depends(get_names)],
    groups: Annotated[Groups, Depends(get_groups)],
    options: Annotated[SearchOptions, Depends(get_options)],
) -> None:
    """Find the folder of every name in a names file."""
    try:
        # Fail before the slow network scan if a tool or an fzf option is bad.
        resolve_executable("fd")
        FolderIndex([], fzf_options=options.fzf).find("test")

        sources = get_sources(groups, options.groups)
        present = {source.label for source in sources}
        available = [label for label in order_labels(groups) if label in present]
        labels = choose_labels(available, options.labels)
        sources = keep_reachable([item for item in sources if item.label in labels])

        with err_console.status(f"Scanning {len(sources)} folder(s) with fd..."):
            folders = scan(sources)

        index = FolderIndex(folders, fuzzy=options.fuzzy, fzf_options=options.fzf)
        results = list(match_names(names, index, available, latest=options.latest))
    except (OSError, RuntimeError, ValueError) as exc:
        raise fail(exc) from exc

    print_results(results)
    warn_shared_folders(results)
    print_summary(results)

    if options.output_path is not None:
        try:
            get_exporter(options.output_path)(results, options.output_path)
        except OSError as exc:
            raise fail(exc) from exc

        err_console.print(
            f"[green]Exported {len(results)} rows to {escape(str(options.output_path))}[/green]",
        )


@command(app, aliases=("c",))
def check(groups: Annotated[Groups, Depends(get_groups)]) -> None:
    """Check that every folder in the config exists."""
    missing = 0

    for source in get_sources(groups, ()):
        label = f"{source.group} {source.label}"

        if Path(source.root).is_dir():
            err_console.print(f"[green]OK[/green]       {escape(label)}")
            continue

        missing += 1
        err_console.print(f"[red]MISSING[/red]  {escape(label)}: {escape(source.root)}")

        if suggestion := suggest_path(source.root):
            err_console.print(f"         did you mean: {escape(suggestion)}")

    if missing:
        raise typer.Exit(code=1)
