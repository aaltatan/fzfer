"""Turn command-line arguments into the values the commands use."""

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from typer_di import Depends

from fzfer.config import load_defaults, load_groups
from fzfer.exporters import get_exporter
from fzfer.models import Groups
from fzfer.readers import load_names

DEFAULT_CONFIG_PATH = Path(typer.get_app_dir("fzfer")) / "config.toml"


@dataclass(frozen=True, slots=True)
class SearchOptions:
    groups: tuple[str, ...]
    labels: tuple[str, ...]
    latest: bool
    fuzzy: bool
    fzf: tuple[str, ...]
    output_path: Path | None


def apply_defaults(ctx: typer.Context, config: Path) -> Path:
    try:
        ctx.default_map = load_defaults(config)
    except (OSError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    return config


def get_groups(
    config: Annotated[
        Path,
        typer.Option(
            "-c",
            "--config",
            exists=True,
            dir_okay=False,
            readable=True,
            is_eager=True,  # read before the options it has defaults for
            callback=apply_defaults,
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
        typer.Option("--tac/--no-tac", help="Reverse the input.", rich_help_panel=FZF_PANEL),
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
            "--latest/--no-latest",
            help="Keep one folder per name: the first label in the config that has it.",
        ),
    ] = False,
    fuzzy: Annotated[
        bool,
        typer.Option("--fuzzy/--no-fuzzy", help="Suggest a similar name for names not found."),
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
