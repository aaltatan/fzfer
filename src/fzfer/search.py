"""Scan folders with fd and match names with fzf."""

import difflib
import os
import shutil
import subprocess
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from fzfer.models import Folder, MatchRow, Source, Status
from fzfer.text import drop_hamza, normalize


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
