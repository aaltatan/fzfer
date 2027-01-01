"""Turn command-line arguments into the values the commands use."""

import os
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


def apply_defaults(ctx: typer.Context, config: Path | None) -> Path | None:
    if config is None and DEFAULT_CONFIG_PATH.is_file():
        config = DEFAULT_CONFIG_PATH

    if config is None:
        return None

    try:
        ctx.default_map = load_defaults(config)
    except (OSError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    return config


def get_config(
    config: Annotated[
        Path | None,
        typer.Option(
            "-c",
            "--config",
            exists=True,
            dir_okay=False,
            readable=True,
            is_eager=True,  # read before the options it has defaults for
            callback=apply_defaults,
            show_default=str(DEFAULT_CONFIG_PATH),
            help="TOML file that maps each group and label to a folder.",
        ),
    ] = None,
) -> Path | None:
    return config


def get_groups(config: Annotated[Path | None, Depends(get_config)]) -> Groups:
    if config is None:
        msg = f"No config file. Create {DEFAULT_CONFIG_PATH}, or pass one with -c."
        raise typer.BadParameter(msg)

    try:
        return load_groups(config)
    except (OSError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def reject_files(paths: list[Path] | None) -> list[Path] | None:
    for path in paths or ():
        if path.is_file():
            msg = (
                f"'{path}' is a file, not a folder. "
                f"Pass the names file with -s: fzfer search -s {path}"
            )
            raise typer.BadParameter(msg)

    return paths


def get_paths(
    ctx: typer.Context,
    paths: Annotated[
        list[Path] | None,
        typer.Argument(
            metavar="PATH",
            exists=True,
            callback=reject_files,
            help="Folders to search. Without any, pick groups and labels from the config.",
        ),
    ] = None,
) -> list[str]:
    """Return the folders in full and without repeats, or nothing to use the config."""
    if not paths:
        return []

    # Options set under [defaults] don't conflict; only the typed ones do.
    flags = {"config": "-c", "group": "-g", "label": "-l"}
    typed = [
        flag
        for name, flag in flags.items()
        if (source := ctx.get_parameter_source(name)) and source.name == "COMMANDLINE"
    ]

    if typed:
        msg = (
            "Folders can't be combined with the groups of a config. "
            f"Remove the folders or {', '.join(typed)}."
        )
        raise typer.BadParameter(msg)

    full = [Path(os.path.abspath(path)) for path in paths]  # also resolves ".."

    return [path.as_posix() for path in dict.fromkeys(full)]


def get_search_groups(
    paths: Annotated[list[str], Depends(get_paths)],
    config: Annotated[Path | None, Depends(get_config)],
) -> Groups:
    if paths:
        return {"": {path: path for path in paths}}

    if config is None:
        msg = (
            "Nothing to search. Pass a folder: fzfer search -s names.txt FOLDER, "
            f"or create the config file {DEFAULT_CONFIG_PATH}"
        )
        raise typer.BadParameter(msg)

    return get_groups(config)


def get_names(
    source: Annotated[
        Path,
        typer.Option(
            "-s",
            "--source",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Names file (.csv, .txt or .xlsx); names are in the first column.",
        ),
    ],
) -> list[str]:
    try:
        return load_names(source)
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
    paths: Annotated[list[str], Depends(get_paths)],
    fzf: Annotated[tuple[str, ...], Depends(get_fzf_options)],
    group: Annotated[
        list[str] | None,
        typer.Option("-g", "--group", help="Group to search; repeatable. Skips its prompt."),
    ] = None,
    label: Annotated[
        list[str] | None,
        typer.Option("-l", "--label", help="Label to search; repeatable. Skips both prompts."),
    ] = None,
    latest: Annotated[
        bool,
        typer.Option(
            "--latest/--no-latest",
            help="Keep one folder per name: the first label or folder that has it.",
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
        groups=() if paths else tuple(group or ()),
        labels=tuple(paths or label or ()),
        latest=latest,
        fuzzy=fuzzy,
        fzf=fzf,
        output_path=output,
    )
