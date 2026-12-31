"""Write results to txt, csv and xlsx files."""

import csv
from collections.abc import Callable, Sequence
from pathlib import Path

from openpyxl import Workbook

from fzfer.models import HEADERS, MatchRow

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
