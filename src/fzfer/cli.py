"""Find the folder of every name listed in a names file."""

import codecs
import csv
import difflib
import io
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise
from pathlib import Path
from typing import Annotated
from zipfile import BadZipFile

import questionary
import tomllib
import typer
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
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

# ---------------------------------------------------------------------------
# Domain
# ---------------------------------------------------------------------------

type Groups = dict[str, dict[str, str]]  # group -> label -> folder


class Status(StrEnum):
    MATCHED = "MATCHED"  # exactly one folder with the same name
    AMBIGUOUS = "AMBIGUOUS"  # several folders with the same name: choose by hand
    UNCERTAIN = "UNCERTAIN"  # weak match: check by hand
    NOT_FOUND = "NOT FOUND"


@dataclass(frozen=True, slots=True)
class Source:
    group: str
    label: str
    root: str


@dataclass(frozen=True, slots=True)
class Folder:
    source: Source
    path: str
    key: str  # normalized folder name


@dataclass(frozen=True, slots=True)
class MatchRow:
    name: str
    status: Status
    group: str = ""
    label: str = ""
    path: str = ""
    alternatives: tuple[str, ...] = ()

    def as_cells(self) -> tuple[str, ...]:
        return (
            self.name,
            self.status.value,
            self.group,
            self.label,
            self.path,
            " | ".join(self.alternatives),
        )


HEADERS = ("name", "status", "group", "label", "path", "alternatives")


# ---------------------------------------------------------------------------
# Text normalization
# ---------------------------------------------------------------------------

LETTER_VARIANTS = str.maketrans({"ٱ": "ا", "ى": "ي", "ی": "ي", "ک": "ك", "ة": "ه", "ـ": None})
ABD_PREFIX = re.compile(r"\bعبد (?=\w)")
COMPOUND_SUFFIX = re.compile(r"(?<=\w) (?=(?:الدين|الله)\b)")


def normalize(text: str) -> str:
    """Make spelling variants equal: أ/إ/آ/ا, ة/ه, ى/ي, tashkeel, نور الدين/نورالدين."""
    # NFKD splits letters such as أ into a base letter plus a combining mark.
    decomposed = unicodedata.normalize("NFKD", text)
    letters = "".join(char for char in decomposed if not unicodedata.combining(char))
    unified = letters.translate(LETTER_VARIANTS).casefold()
    words = "".join(char if char.isalnum() else " " for char in unified).split()

    return COMPOUND_SUFFIX.sub("", ABD_PREFIX.sub("عبد", " ".join(words)))


def drop_hamza(key: str) -> str:
    """Let علاء find علا; match_tier still sees the difference, so it stays unsure."""
    return key.replace("ء", "")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


def load_groups(config_path: Path) -> Groups:
    try:
        with config_path.open("rb") as file:
            raw_data = tomllib.load(file)
    except ValueError as exc:  # bad TOML or not UTF-8
        msg = f"Invalid TOML in {config_path}: {exc}"
        raise ValueError(msg) from exc

    groups: Groups = {}

    for group, label_map in raw_data.items():
        if not isinstance(label_map, dict):
            msg = f"Invalid config section '[{group}]': expected a label-to-path table."
            raise TypeError(msg)

        if label_map:
            groups[group] = {label: str(path) for label, path in label_map.items()}

    if not groups:
        msg = f"No groups with folders in {config_path}."
        raise ValueError(msg)

    order_labels(groups)  # report a conflict now, not after the names are matched

    return groups


def order_labels(groups: Groups) -> list[str]:
    """Merge the label order of all groups, so --latest means the same in each."""
    sorter: TopologicalSorter[str] = TopologicalSorter()

    for label_map in groups.values():
        labels = list(label_map)
        sorter.add(labels[0])

        for before, after in pairwise(labels):
            sorter.add(after, before)

    try:
        return list(sorter.static_order())
    except CycleError as exc:
        labels = ", ".join(dict.fromkeys(exc.args[1]))
        msg = f"List these labels in the same order in every group: {labels}."
        raise ValueError(msg) from exc


def get_sources(groups: Groups, wanted: Sequence[str]) -> list[Source]:
    """Return the folders of the wanted groups, or of all groups if none are named."""
    if unknown := [group for group in wanted if group not in groups]:
        msg = f"Unknown group(s): {', '.join(unknown)}. Use: {', '.join(groups)}."
        raise ValueError(msg)

    return [
        Source(group, label, root)
        for group in dict.fromkeys(wanted or groups)
        for label, root in groups[group].items()
    ]


def suggest_path(root: str) -> str | None:
    """Find an existing sibling folder whose name is close to a missing one."""
    path = Path(root)

    try:
        siblings = {
            item.name: normalize(item.name) for item in path.parent.iterdir() if item.is_dir()
        }
    except OSError:
        return None

    wanted = normalize(path.name)
    close = difflib.get_close_matches(wanted, siblings.values(), n=1, cutoff=0.6)

    if not close:
        return None

    name = next(name for name, key in siblings.items() if key == close[0])

    return (path.parent / name).as_posix()


# ---------------------------------------------------------------------------
# Search (fd + fzf)
# ---------------------------------------------------------------------------


def resolve_executable(name: str) -> str:
    executable = shutil.which(name)

    if executable is None:
        msg = f"Required executable '{name}' was not found on PATH."
        raise FileNotFoundError(msg)

    return executable


def list_folders(source: Source) -> tuple[list[Folder], str | None]:
    result = subprocess.run(
        [
            resolve_executable("fd"),
            "--type",
            "d",
            "--hidden",
            "--no-ignore",
            "--absolute-path",
            "--path-separator",
            "/",
            "--print0",
            ".",
            str(Path(source.root)),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    stderr_text = result.stderr.strip() or None

    if result.returncode != 0 and not result.stdout:
        detail = stderr_text or f"fd exited with code {result.returncode}"
        msg = f"Failed to scan {source.root}: {detail}"
        raise RuntimeError(msg)

    paths = (raw.rstrip("/") for raw in result.stdout.split("\0") if raw)
    folders = [Folder(source, path, normalize(path.rsplit("/", 1)[-1])) for path in paths]

    return folders, stderr_text


FUZZY_CUTOFF = 0.8  # about one wrong letter in a short name


class FolderIndex:
    """Folders grouped by normalized name, so fzf never sees their parent paths."""

    def __init__(
        self,
        folders: Sequence[Folder],
        *,
        fuzzy: bool = False,
        fzf_options: Sequence[str] = ("--exact",),
    ) -> None:
        self._fzf = resolve_executable("fzf")
        self._fzf_options = fzf_options
        self._fuzzy = fuzzy
        self._by_key: dict[str, list[Folder]] = defaultdict(list)

        for folder in folders:
            if key := drop_hamza(folder.key):
                self._by_key[key].append(folder)

        self._blob = "\n".join(self._by_key)

        # Personal fzf defaults (such as --no-sort) must not change the results.
        self._env = {
            key: value for key, value in os.environ.items() if not key.startswith("FZF_DEFAULT")
        }

    def _run_fzf(self, query: str) -> list[str]:
        result = subprocess.run(
            [self._fzf, *self._fzf_options, f"--filter={query}"],
            input=self._blob,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=self._env,
            check=False,
        )

        if result.returncode > 1:  # 1 only means "no match"
            msg = f"fzf failed: {result.stderr.strip()}"
            raise RuntimeError(msg)

        return result.stdout.splitlines()

    def find(self, name: str) -> list[MatchRow]:
        """Return one row per group and label where the name has a folder."""
        query = normalize(name)
        search_key = drop_hamza(query)

        if not search_key:
            return [MatchRow(name, Status.NOT_FOUND)]

        by_source: dict[Source, list[Folder]] = defaultdict(list)

        for key in self._run_fzf(search_key):
            for folder in self._by_key[key]:
                by_source[folder.source].append(folder)

        if by_source:
            return [pick_best(name, query, found) for found in by_source.values()]

        if self._fuzzy and (
            keys := difflib.get_close_matches(search_key, self._by_key, n=1, cutoff=FUZZY_CUTOFF)
        ):
            folder = self._by_key[keys[0]][0]

            return [make_row(name, Status.UNCERTAIN, [folder])]

        return [MatchRow(name, Status.NOT_FOUND)]


def match_tier(query: str, key: str) -> int:
    """Rank a match: 0 same name, 1 whole words in order, 2 anything weaker."""
    if query == key:
        return 0

    key_words = iter(key.split())

    return 1 if all(word in key_words for word in query.split()) else 2


def drop_nested(folders: Sequence[Folder]) -> list[Folder]:
    """Drop folders inside another matching folder; keep the order fzf ranked them."""
    return [
        folder
        for folder in folders
        if not any(folder.path.startswith(f"{parent.path}/") for parent in folders)
    ]


def make_row(name: str, status: Status, folders: Sequence[Folder]) -> MatchRow:
    first, *others = folders

    return MatchRow(
        name=name,
        status=status,
        group=first.source.group,
        label=first.source.label,
        path=first.path,
        alternatives=tuple(folder.path for folder in others),
    )


def pick_best(name: str, query: str, folders: Sequence[Folder]) -> MatchRow:
    """Choose the best folder among those of a single group and label."""
    tiers: dict[int, list[Folder]] = defaultdict(list)

    for folder in folders:
        tiers[match_tier(query, folder.key)].append(folder)

    best_tier = min(tiers)
    best = drop_nested(tiers[best_tier])

    if best_tier > 0:  # extra words can mean another person
        status = Status.UNCERTAIN
    elif len(best) > 1:
        status = Status.AMBIGUOUS
    else:
        status = Status.MATCHED

    return make_row(name, status, best)


def order_rows(rows: Sequence[MatchRow], labels: Sequence[str], *, latest: bool) -> list[MatchRow]:
    """Sort by label order; with `latest`, keep one row, preferring sure matches."""
    if len(rows) < 2:  # a NOT FOUND row has no label
        return list(rows)

    ordered = sorted(rows, key=lambda row: labels.index(row.label))

    if not latest:
        return ordered

    sure = [row for row in ordered if row.status is not Status.UNCERTAIN]

    return (sure or ordered)[:1]


# ---------------------------------------------------------------------------
# Reader registry
# ---------------------------------------------------------------------------

type Reader = Callable[[Path], list[str]]

READERS: dict[str, Reader] = {}
HEADER_NAMES = {
    normalize(header)
    for header in ("name", "names", "full name", "الاسم", "الأسماء", "الاسم الكامل")
}


def register_reader(*extensions: str) -> Callable[[Reader], Reader]:
    def decorator(fn: Reader) -> Reader:
        for ext in extensions:
            READERS[ext.lower()] = fn

        return fn

    return decorator


def read_text(names_file: Path) -> str:
    data = names_file.read_bytes()

    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16")  # Excel's "Unicode Text"

    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1256")  # Excel's plain CSV on Arabic Windows


@register_reader(".txt")
def read_txt(names_file: Path) -> list[str]:
    return read_text(names_file).splitlines()


@register_reader(".csv")
def read_csv(names_file: Path) -> list[str]:
    file = io.StringIO(read_text(names_file), newline="")

    return [row[0] for row in csv.reader(file) if row]


@register_reader(".xlsx")
def read_xlsx(names_file: Path) -> list[str]:
    try:
        workbook = load_workbook(names_file, read_only=True, data_only=True)
    except (BadZipFile, InvalidFileException, KeyError) as exc:
        msg = f"{names_file} is not a valid Excel file."
        raise ValueError(msg) from exc

    try:
        sheet = workbook.active

        if sheet is None:
            msg = f"No active worksheet found in {names_file}."
            raise ValueError(msg)

        return [
            str(row[0])
            for row in sheet.iter_rows(min_col=1, max_col=1, values_only=True)
            if row and row[0] is not None
        ]
    finally:
        workbook.close()


def load_names(names_file: Path) -> list[str]:
    reader = READERS.get(names_file.suffix.lower())

    if reader is None:
        supported = ", ".join(sorted(READERS))
        msg = f"Unsupported input format '{names_file.suffix}'. Supported: {supported}."
        raise ValueError(msg)

    names = [stripped for name in reader(names_file) if (stripped := name.strip())]

    if names and normalize(names[0]) in HEADER_NAMES:
        names = names[1:]

    if not names:
        msg = f"No names found in {names_file}."
        raise ValueError(msg)

    return names


# ---------------------------------------------------------------------------
# Exporter registry
# ---------------------------------------------------------------------------

type Exporter = Callable[[Sequence[MatchRow], Path], None]

EXPORTERS: dict[str, Exporter] = {}


def register_exporter(*extensions: str) -> Callable[[Exporter], Exporter]:
    def decorator(fn: Exporter) -> Exporter:
        for ext in extensions:
            EXPORTERS[ext.lower()] = fn

        return fn

    return decorator


@register_exporter(".csv")
def export_csv(results: Sequence[MatchRow], output_path: Path) -> None:
    with output_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(HEADERS)
        writer.writerows(row.as_cells() for row in results)


@register_exporter(".txt")
def export_txt(results: Sequence[MatchRow], output_path: Path) -> None:
    lines = ["\t".join(cells) for cells in (HEADERS, *(r.as_cells() for r in results))]
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


@register_exporter(".xlsx")
def export_xlsx(results: Sequence[MatchRow], output_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active

    if sheet is None:
        msg = "Failed to initialize Excel worksheet."
        raise RuntimeError(msg)

    sheet.title = "Matches"
    sheet.append(HEADERS)

    for row in results:
        sheet.append(row.as_cells())

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    for column, width in zip("ABCDEF", (32, 13, 12, 12, 90, 60), strict=True):
        sheet.column_dimensions[column].width = width

    workbook.save(output_path)


def get_exporter(output_path: Path) -> Exporter:
    exporter = EXPORTERS.get(output_path.suffix.lower())

    if exporter is None:
        supported = ", ".join(sorted(EXPORTERS))
        msg = f"Unsupported export format '{output_path.suffix}'. Supported: {supported}."
        raise ValueError(msg)

    return exporter


# ---------------------------------------------------------------------------
# CLI (Typer / Questionary / Rich)
# ---------------------------------------------------------------------------

DEFAULT_CONFIG_PATH = Path(typer.get_app_dir("fzfer")) / "config.toml"
MAX_WORKERS = 8

err_console = Console(stderr=True)
app = TyperDI(help="Find the folder of every name listed in a names file.")


@dataclass(frozen=True, slots=True)
class SearchOptions:
    groups: tuple[str, ...]
    labels: tuple[str, ...]
    latest: bool
    fuzzy: bool
    fzf: tuple[str, ...]
    output_path: Path | None


def fail(exc: Exception) -> typer.Exit:
    err_console.print(f"[bold red]Error:[/bold red] {escape(str(exc))}")

    return typer.Exit(code=1)


def warn(message: str) -> None:
    err_console.print(f"[yellow]Warning:[/yellow] {escape(message)}", soft_wrap=True)


def get_groups(
    config: Annotated[
        Path,
        typer.Option(
            "-c",
            "--config",
            exists=True,
            dir_okay=False,
            readable=True,
            help="TOML file that maps each group and label to a folder.",
        ),
    ] = DEFAULT_CONFIG_PATH,
) -> Groups:
    try:
        return load_groups(config)
    except (OSError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def get_names(
    names_file: Annotated[
        Path,
        typer.Argument(
            exists=True,
            dir_okay=False,
            readable=True,
            help="Names file (.csv, .txt or .xlsx); names are in the first column.",
        ),
    ],
) -> list[str]:
    try:
        return load_names(names_file)
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


FZF_PANEL = "fzf options"


def get_fzf_options(
    exact: Annotated[
        bool,
        typer.Option(
            "--exact/--no-exact",
            help="--no-exact also finds folders when the list skips letters.",
            rich_help_panel=FZF_PANEL,
        ),
    ] = True,
    extended: Annotated[
        bool,
        typer.Option(
            "--extended/--no-extended",
            help="--no-extended needs the words together and in the same order.",
            rich_help_panel=FZF_PANEL,
        ),
    ] = True,
    nth: Annotated[
        str | None,
        typer.Option(
            help="Search only these words of the folder name, e.g. 1, -1 or 1..2.",
            rich_help_panel=FZF_PANEL,
        ),
    ] = None,
    scheme: Annotated[
        str | None,
        typer.Option(help="default, path or history.", rich_help_panel=FZF_PANEL),
    ] = None,
    algo: Annotated[
        str | None,
        typer.Option(help="v1 (faster) or v2 (better ranking).", rich_help_panel=FZF_PANEL),
    ] = None,
    tiebreak: Annotated[
        str | None,
        typer.Option(
            help="Comma-separated: length, chunk, pathname, begin, end, index.",
            rich_help_panel=FZF_PANEL,
        ),
    ] = None,
    sort: Annotated[
        bool,
        typer.Option(
            "--sort/--no-sort",
            help="--no-sort keeps the order folders were scanned in.",
            rich_help_panel=FZF_PANEL,
        ),
    ] = True,
    tac: Annotated[
        bool,
        typer.Option("--tac", help="Reverse the input.", rich_help_panel=FZF_PANEL),
    ] = False,
) -> tuple[str, ...]:
    flags = {
        "--exact": exact,
        "--no-extended": not extended,
        "--no-sort": not sort,
        "--tac": tac,
    }
    values = {"--nth": nth, "--scheme": scheme, "--algo": algo, "--tiebreak": tiebreak}

    return (
        *(flag for flag, enabled in flags.items() if enabled),
        *(f"{flag}={value}" for flag, value in values.items() if value is not None),
    )


def get_options(
    fzf: Annotated[tuple[str, ...], Depends(get_fzf_options)],
    group: Annotated[
        list[str] | None,
        typer.Option("-g", "--group", help="Group to search; repeatable. Default: all groups."),
    ] = None,
    label: Annotated[
        list[str] | None,
        typer.Option("-l", "--label", help="Label to search; repeatable. Skips the prompt."),
    ] = None,
    latest: Annotated[
        bool,
        typer.Option(
            "--latest", help="Keep one folder per name: the first label in the config that has it."
        ),
    ] = False,
    fuzzy: Annotated[
        bool,
        typer.Option("--fuzzy", help="Suggest a similar name for names not found."),
    ] = False,
    output: Annotated[
        Path | None,
        typer.Option("-o", "--output", help="Also export to .csv, .txt or .xlsx."),
    ] = None,
) -> SearchOptions:
    if output is not None:
        try:
            get_exporter(output)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc

        if not output.absolute().parent.is_dir():
            msg = f"Output folder does not exist: {output.absolute().parent}"
            raise typer.BadParameter(msg)

    return SearchOptions(
        groups=tuple(group or ()),
        labels=tuple(label or ()),
        latest=latest,
        fuzzy=fuzzy,
        fzf=fzf,
        output_path=output,
    )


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


@app.command()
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


@app.command()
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
