"""Read the folder groups from the TOML config."""

import difflib
from collections.abc import Sequence
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise
from pathlib import Path

import tomllib

from fzfer.models import Groups, Source
from fzfer.text import normalize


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
