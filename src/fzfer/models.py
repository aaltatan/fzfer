"""Data passed between the modules."""

from dataclasses import dataclass
from enum import StrEnum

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
