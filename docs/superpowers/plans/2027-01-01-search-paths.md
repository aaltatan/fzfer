# Search paths Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** `fzfer search -s NAMES [PATH]...`, or `-c CONFIG` with a groups prompt and a labels prompt.

**Architecture:** Paths become one unnamed group, `{"": {path: path}}`, with every path as a given
label. So they skip both prompts, and `search` needs no second code path.

**Tech Stack:** typer, typer-di, questionary, pytest. No new dependency.

**Spec:** `docs/superpowers/specs/2027-01-01-search-paths-design.md`

## Global Constraints

- Wrong input exits with code 2; a failed search exits with code 1. Standard output holds only rows.
- Blank line after each statement or small group, and around every block (the user's code style).

## Review Focus

- Default config has `label = ["2026"]` and paths are given: the defaults are ignored, no conflict error.
- Same folder typed twice, or with a trailing slash or other case on Windows: searched once.
- Relative path such as `.`: the label is the absolute path.
- Group or label with a space or `&` in the repeat command: quoted.
- No terminal and no `-l`: the error still names `--label`, not `--group`.

### Task 1: `-s` and folders

**Files:** `src/fzfer/cli/dependencies.py`, `src/fzfer/cli/commands.py`, `tests/test_paths.py` (new),
and every `search` call in the existing tests.

**Produces:** `get_config(config) -> Path | None`, `get_paths(ctx, paths) -> list[str]`,
`get_groups(config) -> Groups` (for `check`), `get_search_groups(paths, config) -> Groups`;
`get_options` sets `groups=()` and `labels=paths` when there are paths.

- [ ] Write failing tests: paths without a config, row order and `--latest`, each conflict, default
  `group`/`label` ignored while `latest` applies, missing folder, duplicates, relative path, old form,
  and nothing to search.
- [ ] Implement, move existing tests to `-s`, run `uv run pytest -q`: all pass.

### Task 2: groups prompt and repeat command

**Files:** `src/fzfer/cli/commands.py`, `tests/test_edge_cases.py`, `tests/test_paths.py`

**Produces:** `ask(question, choices, *, all_checked) -> list[str]`, used by `choose_labels` and
`choose_groups(available, options)`; `repeat_command(args, groups, labels) -> str`.

- [ ] Write failing tests: the prompt table in the spec, one group, only labels of ticked groups
  offered, the repeat command and its quoting, and no repeat command without a prompt.
- [ ] Implement, run `uv run pytest -q`: all pass.

### Task 3: docs

**Files:** `README.md`, `CHANGELOG.md`, `config.example.toml`, `mkdocs.yml`

- [ ] Update every command and the option table, the config and troubleshooting text, and Unreleased
  in the changelog. Add `exclude_docs: superpowers/`.
- [ ] `uv run --group docs mkdocs build --strict` passes and its output has no `superpowers` folder.
