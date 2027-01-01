# fzfer

<!-- --8<-- [start:intro] -->
Give it a list of names, and it finds the folder of each one and says how sure it is.
You choose which folders it searches: clients, projects, employees, anything.

- Reads names from `.txt`, `.csv` or `.xlsx`, and exports the results to the same formats.
- Searches many folders at once, including network shares.
- Understands Arabic spelling variants: `أحمد` and `احمد`, `فاطمة` and `فاطمه`,
  `عبد الله` and `عبدالله`.
- Never hides a doubt: every result is `MATCHED`, `AMBIGUOUS`, `UNCERTAIN` or `NOT FOUND`.
<!-- --8<-- [end:intro] -->

**Documentation: [aaltatan.github.io/fzfer](https://aaltatan.github.io/fzfer/)**

<!-- --8<-- [start:install] -->
## Prerequisites

| Tool | Version | Why |
|---|---|---|
| [Python](https://www.python.org/downloads/) | 3.12 or newer | Runs fzfer. uv can download it for you. |
| [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/) | any recent | Installs fzfer. |
| [fd](https://github.com/sharkdp/fd) | any recent | Lists the folders. |
| [fzf](https://github.com/junegunn/fzf) | 0.33 or newer | Matches the names. `--tiebreak pathname` needs 0.59. |

`fd` and `fzf` are separate programs, not Python packages, so installing fzfer doesn't
install them. Both must be on `PATH`:

| System | Command |
|---|---|
| Windows (winget) | `winget install sharkdp.fd junegunn.fzf` |
| Windows ([Scoop](https://scoop.sh/)) | `scoop install fd fzf` |
| macOS | `brew install fd fzf` |
| Debian, Ubuntu | `sudo apt install fd-find fzf` |
| Fedora | `sudo dnf install fd-find fzf` |
| Arch | `sudo pacman -S fd fzf` |

On Debian and Ubuntu the program is called `fdfind`, but fzfer looks for `fd`. Add a link,
and make sure `~/.local/bin` is on `PATH`:

```sh
mkdir -p ~/.local/bin
ln -s "$(which fdfind)" ~/.local/bin/fd
```

Open a new terminal, and check both:

```sh
fd --version
fzf --version
```

## Install

```sh
uv tool install fzfer
```

Or with pipx: `pipx install fzfer`.

To upgrade, run `uv tool upgrade fzfer`. To remove it, run `uv tool uninstall fzfer`.
For tab completion, run `fzfer --install-completion` and restart the shell.
<!-- --8<-- [end:install] -->

<!-- --8<-- [start:quickstart] -->
## Quick start

Put the names in a file, one per line, and pass the folders to search:

```sh
fzfer search -s names.txt D:/work/clients D:/work/projects
```

To search the same folders often, save them in a config file:

1. Create the [config file](https://aaltatan.github.io/fzfer/configuration/) with the
   folders to search:

    ```toml
    [clients]
    "2026" = "D:/work/clients/2026"
    "2025" = "D:/work/clients/2025"
    ```

2. Check that the folders exist:

    ```sh
    fzfer check
    ```

3. Search, and pick the groups and labels when asked, or pass them:

    ```sh
    fzfer search -s names.txt
    fzfer search -s names.txt --label 2026 --label 2025 --latest -o results.xlsx
    ```

The results of the last command, one row per name:

| name | status | group | label | path |
|---|---|---|---|---|
| Sara Haddad | `MATCHED` | clients | 2026 | D:/work/clients/2026/Sara Haddad |
| Omar Khalil | `UNCERTAIN` | clients | 2026 | D:/work/clients/2026/Omar Khalil Nasser |
| Lina Saleh | `MATCHED` | clients | 2026 | D:/work/clients/2026/Lina Saleh |
| Rami Azis | `NOT FOUND` | | | |
<!-- --8<-- [end:quickstart] -->

<!-- --8<-- [start:config] -->
## Config file

Create `config.toml` in the place for your system, or pass another file with `-c`:

| System | Config file |
|---|---|
| Windows | `%APPDATA%\fzfer\config.toml` |
| macOS | `~/Library/Application Support/fzfer/config.toml` |
| Linux | `~/.config/fzfer/config.toml` |

Each `[group]` holds one or more labels, and each label points to a folder:

```toml
[clients]
"2026" = "//server/share/clients/2026"
"2025" = "//server/share/clients/2025"

[projects]
"2026" = "D:/projects/2026"
"archive" = "D:/projects/archive"
```

- Groups and labels can have any names: years, branches or anything else.
- Put the newest label first. The labels prompt ticks the first one, and `--latest` prefers it.
- Labels that several groups share must be in the same order in each group.
- Write paths with `/`, also on Windows. In TOML, `\` inside `"..."` is an escape character.

## Default options

To stop repeating the same options, set them once in a `[defaults]` section:

```toml
[defaults]
group = ["clients"]
label = ["2026", "2025"]
latest = true
fuzzy = true
```

- The keys are the long option names without `--`: `group`, `label`, `latest`, `fuzzy`,
  `exact`, `extended`, `nth`, `scheme`, `algo`, `tiebreak`, `sort` and `tac`.
- An option on the command line wins. To turn one off for a single search, use its `--no-`
  form, such as `--no-latest`. `-g` and `-l` replace the default list; they don't add to it.
- With a default `group`, `search` doesn't ask for the groups. With a default `label`, it asks
  for nothing.
- When you pass folders to `search`, the default `group` and `label` are ignored.
- `defaults` can't be the name of a group, and `output` can't have a default.

## Check the folders

```sh
fzfer check
```

It lists every folder in the config as `OK` or `MISSING`, and suggests a similar name for a
missing one if there is one.
<!-- --8<-- [end:config] -->

<!-- --8<-- [start:usage] -->
## Names file

Names are read from the first column of a `.txt`, `.csv` or `.xlsx` file (in Excel, the
active sheet). A header such as `name` or `الاسم` is skipped. Text files can be UTF-8,
UTF-16 or Arabic Windows (1256).

## Search

```sh
fzfer search -s names.xlsx D:/clients D:/projects    # search these folders
fzfer search -s names.xlsx                           # pick groups, then labels
fzfer search -s names.xlsx -g clients -l 2026 -o results.xlsx
fzfer search -s names.txt -g clients -g projects -l 2026 -l 2025 --latest
```

There are two ways to say where to search:

- **Folders:** needs no config file and asks nothing. In the results, `group` is empty and
  `label` is the full path of the folder you passed.
- **The config file:** asks for the groups, then for the labels those groups have. Afterwards
  it prints the same search as one command, to repeat it without the prompts.

Short forms: `fzfer s` for `search`, and `fzfer c` for `check`.

| Option | Meaning |
|---|---|
| `-s`, `--source` | The names file. Required. |
| `-g`, `--group` | Group to search; repeat for several. Skips the groups prompt. |
| `-l`, `--label` | Label to search; repeat for several. Skips both prompts: without `-g`, all groups are searched. |
| `--latest`, `--no-latest` | One row per name: the first label in the config, or the first folder you passed, that has it, preferring sure matches. |
| `--fuzzy`, `--no-fuzzy` | Suggest a similar name (typos) for names not found, marked `UNCERTAIN`. |
| `-o`, `--output` | Also export to `.csv`, `.txt` or `.xlsx`. An existing file is overwritten. |
| `-c`, `--config` | Use another config file. |

Folders can't be combined with `-g`, `-l` or `-c`.

In a script there is no prompt, so pass folders, or the labels with `-l`. Options you always use can go
in the [config file](https://aaltatan.github.io/fzfer/configuration/#default-options).

## fzf options

These are passed to fzf, with the same names and meaning. The defaults suit most lists.

| Option | Meaning |
|---|---|
| `--no-exact` | Also find folders when the list skips letters. |
| `--no-extended` | The words must be together and in the same order. |
| `--nth` | Search only these words of the folder name: `1`, `-1`, `1..2`. |
| `--scheme` | Scoring: `default`, `path` or `history`. |
| `--algo` | `v1` (faster) or `v2` (better ranking). |
| `--tiebreak` | Order of equal scores: `length`, `chunk`, `pathname`, `begin`, `end`, `index`. |
| `--no-sort` | Keep the order folders were scanned in. |
| `--tac` | Reverse the input. |

The last five only change which equally good folder is put in `path` and which go in
`alternatives`. For a negative value write `--nth=-1`. `--fuzzy` doesn't use these options.
Your own `FZF_DEFAULT_OPTS` is ignored, so results are the same on every computer.
<!-- --8<-- [end:usage] -->

<!-- --8<-- [start:results] -->
## Columns and statuses

Columns: `name`, `status`, `group`, `label`, `path`, `alternatives`.
Without `--latest`, there is one row for each group and label where the name has a folder.

| Status | Meaning |
|---|---|
| `MATCHED` | One folder has the same name. |
| `AMBIGUOUS` | Several folders have the same name; see `alternatives`. |
| `UNCERTAIN` | Extra words, part of a word, a different word order, or a similar name. Check it. |
| `NOT FOUND` | No folder under the selected labels. |

The rows go to standard output, separated by tabs and without a header. Warnings and the
summary go to standard error, so `fzfer search ... > results.txt` holds only the rows.
Exported files do have a header.

## How matching works

- Only the folder's own name is compared, never its parent path. Otherwise `علي`
  would match every folder under `وزارة التعليم العالي`.
- These are treated as equal: `أ إ آ ا`, `ة ه`, `ى ي ی`, `ك ک`, `عبد الله عبدالله`,
  `نور الدين نورالدين`, and text with or without tashkeel.
- `علاء` finds `علا`, but as `UNCERTAIN`, because they can be two people.
- Configured folders that can't be reached are reported, not silently skipped.
- You get a warning if different names match the same folder.

## Limits

- Every word in the list must be in the folder name. `علي محمد حسن` won't find a
  folder called `علي حسن`.
- `علي حسن` finds a folder called `أحمد علي حسن` only as `UNCERTAIN`, so use full names.
<!-- --8<-- [end:results] -->

<!-- --8<-- [start:troubleshooting] -->
## Common problems

| Message | What to do |
|---|---|
| `Required executable 'fd' was not found on PATH` | Install [fd](https://github.com/sharkdp/fd), or [fzf](https://github.com/junegunn/fzf) if it names `fzf`, and open a new terminal. On Debian and Ubuntu, link `fdfind` to `fd`. |
| `Nothing to search` | Pass a folder, or create the config file. |
| `No config file` | Create the config file, or pass one with `-c`. |
| `... is a file, not a folder` | Pass the names file with `-s`. Version 0.1.0 took it without `-s`. |
| `Folders can't be combined with the groups of a config` | Remove the folders, or the options the message names. |
| `Invalid TOML` | Often a Windows path with `\`. Write it with `/`. |
| `SKIPPED ..., not found` | The folder is missing or the share is offline. Run `fzfer check`. |
| `No terminal to ask for the labels` | Pass the labels with `-l`, or pass folders. |
| `Unknown option(s) in [defaults]` | Fix the key; the message lists the ones you can use. |
| `Invalid value for '--latest'`, but you didn't pass it | Fix that key under `[defaults]` in the config. |
| `List these labels in the same order in every group` | Reorder the labels in the config. |

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Done, even if some names were not found. |
| `1` | `search` failed, or `check` found a missing folder. |
| `2` | A wrong option, folder, names file or config file. |
<!-- --8<-- [end:troubleshooting] -->

<!-- --8<-- [start:development] -->
## Development

With uv, fd and fzf installed:

```sh
git clone https://github.com/aaltatan/fzfer
cd fzfer
uv sync
uv run pytest
uv run --group docs mkdocs serve
```

The last command previews the documentation. Its pages take their text from marked sections
of `README.md`, so edit the text there. Every push to `main` publishes the site to GitHub
Pages.

## Releasing

1. Set `version` in `pyproject.toml`, run `uv lock`, and add the version to `CHANGELOG.md`.
2. Commit, then push a tag such as `v0.1.0`. The release workflow builds the package,
   publishes it to PyPI with trusted publishing, and creates a GitHub release.
<!-- --8<-- [end:development] -->

## Changelog

See [CHANGELOG.md](https://github.com/aaltatan/fzfer/blob/main/CHANGELOG.md).

## License

[MIT](https://github.com/aaltatan/fzfer/blob/main/LICENSE)
