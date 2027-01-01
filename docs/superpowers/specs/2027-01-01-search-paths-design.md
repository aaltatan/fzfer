# Search plain folders, or pick groups from the config

Status: approved and built. Size: small change.

## Why

`search` always needs a config file, so a quick search of one folder means editing the config
first. And with a config, the prompt asks only for labels, never for groups.

## The command

```
fzfer search -s NAMES [PATH]...        # search these folders
fzfer search -s NAMES [-c CONFIG]      # pick groups, then labels
```

```sh
fzfer s -s names.xlsx D:/clients D:/projects
fzfer s -s names.xlsx
fzfer s -s names.xlsx -c work.toml -g clients -l 2026
```

Decided by the user:

- `-s`, `--source` is the names file. It is required and replaces the positional argument.
- `PATH` is optional and repeatable: the folders to start from.
- `-c`, `--config` is the other way to say where to search.
- With a config there are two prompts: tick the groups, then tick the labels those groups have.

## With paths (proposed)

- No prompt and no config file needed.
- Each path must be an existing folder; otherwise exit code 2. The same folder given twice is
  searched once.
- In the results `group` is empty and `label` is the full folder path, so two folders called
  `2026` stay distinct. `--latest` prefers the path typed first.
- Paths together with a typed `-c`, `-g` or `-l` is an error (exit code 2): they are two
  different ways to say where to search.
- If the default config exists, its `[defaults]` still apply, except `group` and `label`.
  If it exists but is invalid, that is still an error.

## With a config (proposed)

| Given | Groups prompt | Labels prompt |
|---|---|---|
| nothing | yes, all ticked | yes, first ticked |
| `-g` | no | yes |
| `-l` | no, all groups | no |
| `-g` and `-l` | no | no |

- `group` and `label` under `[defaults]` count as given, as they do today.
- The groups prompt is skipped when the config has one group.
- A ticked label applies to every ticked group that has it.
- Without a terminal there is no prompt; the error says to pass `--label`, as today.
- With no paths and no config file, the error says to pass a folder or create the config.

## Making it easy (proposed)

The user asked for best practice and an easy life for the person typing. The shape already
follows common CLI advice: name the inputs that differ in kind, keep positional arguments to one
kind, prompt only when something is missing, and let flags replace every prompt. Added to that:

- **Repeat without prompts:** after a prompt, print the same search as a full command on standard
  error, e.g. `Next time: fzfer search -s names.xlsx -g clients -l 2026`, including the other
  options that were typed. Arguments with spaces are quoted.
- **Old form:** `fzfer search names.xlsx` answers `Pass the names file with -s: fzfer search -s
  names.xlsx`, not only "missing option".
- **Nothing to search:** with no path and no config, the error shows both fixes: a command with a
  folder, and where to create the config.
- **Conflicts** name the two options and say which one to remove.

## Approaches

1. **`-s` for names, positional paths, `-c` for the config: picked by the user.** Every input is
   named except the folders, which are easy to type or complete. Breaks `fzfer search names.xlsx`.
2. Names file first, then paths. Breaks nothing, but two kinds of positional argument are easy
   to mix up.
3. A repeatable `-p`/`--path`. Explicit, but long for several folders.
4. One argument that takes folders or a `.toml` file. Needs rules for mixing the two.

## What changes

- `cli/dependencies.py`: the `--source` option, the paths, and the conflicts between them.
- `cli/commands.py`: the groups prompt, sharing the checkbox code with the labels prompt.
- Paths become one unnamed group of `path -> path`, so scanning, matching and exporting don't
  change. `check` keeps its behavior.
- Tests: existing calls move to `-s`; new ones cover paths without a config, each conflict,
  ignored default `group`/`label`, the prompt table, the repeat command and the old-form error.
- `README.md` (the docs pages include it), and `CHANGELOG.md` under Unreleased, marked as a
  breaking change.
- `mkdocs.yml`: exclude `superpowers/`, so this file isn't published with the site.

## Not included

- Different labels for different groups in one search.
- Mixing paths and config groups in one search.
- Keeping the old positional names file working; it only gets the helpful error above.
- Releasing a new version.
