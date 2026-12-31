"""Read names from txt, csv and xlsx files."""

import codecs
import csv
import io
from collections.abc import Callable
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from fzfer.text import normalize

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
