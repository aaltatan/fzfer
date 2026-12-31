# fzfer

Give it a list of names, and it finds the folder of each one and says how sure it is.
You choose which folders it searches: clients, projects, employees, anything.

## Setup

1. Install [uv](https://docs.astral.sh/uv/), [fd](https://github.com/sharkdp/fd)
   and [fzf](https://github.com/junegunn/fzf), and make sure they are on PATH.
2. In this folder, run `uv tool install .`
3. Copy `config.example.toml` to the place for your system, and put in your paths:

   | System | Config file |
   |---|---|
   | Windows | `%APPDATA%\fzfer\config.toml` |
   | macOS | `~/Library/Application Support/fzfer/config.toml` |
   | Linux | `~/.config/fzfer/config.toml` |

4. Check the paths: `fzfer check`

## Config

Each `[group]` holds one or more labels, and each label points to a folder:

```toml
[clients]
"2026" = "//server/share/clients/2026"
"2025" = "//server/share/clients/2025"
```

Labels can be years, branches or anything else. Their order matters: `--latest`
prefers the first one. Labels that several groups share must be in the same order.

## Usage

```sh
fzfer search names.xlsx                          # all groups; asks for the labels
fzfer search names.xlsx -g clients -l 2026 -o results.xlsx
fzfer search names.txt -g clients -g projects -l 2026 -l 2025 --latest
fzfer check                                      # reports config folders that don't exist
```

Short forms: `fzfer s` for `search`, and `fzfer c` for `check`.

| Option | Meaning |
|---|---|
| `-g`, `--group` | Group to search; repeat for several. Default: all groups. |
| `-l`, `--label` | Label to search; repeat for several. Skips the prompt. |
| `--latest` | One row per name: the first label in the config that has it, preferring sure matches. |
| `--fuzzy` | Suggest a similar name (typos) for names not found, marked `UNCERTAIN`. |
| `-o`, `--output` | Also export to `.csv`, `.txt` or `.xlsx`. |
| `-c`, `--config` | Use another config file. |

### fzf options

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

Names are read from the first column of a `.txt`, `.csv` or `.xlsx` file. A header
such as `name` or `الاسم` is skipped. Text files can be UTF-8, UTF-16 or Arabic Windows (1256).

## Results

Columns: `name`, `status`, `group`, `label`, `path`, `alternatives`.
Without `--latest`, there is one row for each group and label where the name has a folder.

| Status | Meaning |
|---|---|
| `MATCHED` | One folder has the same name. |
| `AMBIGUOUS` | Several folders have the same name; see `alternatives`. |
| `UNCERTAIN` | Extra words, part of a word, a different word order, or a similar name. Check it. |
| `NOT FOUND` | No folder under the selected labels. |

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

## Tests

```sh
uv run pytest
```
