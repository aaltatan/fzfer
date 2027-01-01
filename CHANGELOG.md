# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - 2027-01-01

### Changed

- **Breaking:** `fzfer search` takes the names file with `-s`/`--source`:
  `fzfer search names.xlsx` is now `fzfer search -s names.xlsx`.
- With a config, `fzfer search` asks for the groups before the labels. `-g` skips the first
  prompt, and `-l` skips both.

### Added

- Search folders without a config file: `fzfer search -s names.xlsx D:/clients D:/projects`.
- After the prompts, the same search is printed as one command, to repeat it without them.

### Fixed

- Cancelling a prompt with Ctrl+C no longer prints an empty error.

## [0.1.0] - 2026-12-31

First release.

### Added

- `fzfer search` (`s`): find the folder of every name in a `.txt`, `.csv` or `.xlsx` file,
  with a status that says how sure each match is.
- `fzfer check` (`c`): report config folders that don't exist, and suggest similar names.
- Groups and labels in a TOML config file, and `--latest` to keep one row per name.
- Default search options in the `[defaults]` section of the config; flags win over them.
- Matching that ignores Arabic spelling differences, and `--fuzzy` for typos.
- fzf options: `--exact`, `--extended`, `--nth`, `--scheme`, `--algo`, `--tiebreak`,
  `--sort` and `--tac`.
- Export to `.csv`, `.txt` and `.xlsx`.
- Documentation site on GitHub Pages, and the MIT License.

[0.2.0]: https://github.com/aaltatan/fzfer/releases/tag/v0.2.0
[0.1.0]: https://github.com/aaltatan/fzfer/releases/tag/v0.1.0
