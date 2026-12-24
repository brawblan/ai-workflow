# stone

The Cornerstone CLI. It needs Python 3.11 or later, `git`, and PyYAML.

| Command | Does |
| --- | --- |
| `stone verify` | The one check of a repo: the oracle guard, the required tests, the `check` command, then the slow checks that the change needs. It runs in a clean worktree of `HEAD`. A pass counts for that commit for four hours, and `--again` runs the check again. `--all` runs each slow check. `--in-place` also tests changes that are not committed. `--ci` is for the workflow. |
| `stone check-oracles --base <ref>` | Fails if the branch edits, moves, or deletes an existing oracle, or weakens the check, with no recorded yes |
| `stone check-tests [--base <ref>]` | K27: fails if a required behavior of the approved testing strategy has no test |
| `stone render` | Writes the Cornerstone files, and removes the old ones. `--check` writes nothing. `--force` also replaces or deletes the files that a person changed. |
| `stone check` | Tests the config, the links in `paths.links`, and that the rendered files are current |
| `stone hook install` | Turns on the pre-push hook, which runs `stone verify` |

Exit code 0 is a pass, 1 is a failure, and 2 is a run that could not start. `check-oracles` gives 1 for both. After `stone render`, 2 means that it left a
file that a person changed.

## Install

```bash
pip install "cornerstone-stone @ git+https://github.com/brawblan/ai-workflow@vX.Y.Z#subdirectory=stone"
```

`uv tool install` and `pipx install` take the same text. Or download `stone.pyz` from a
[release](https://github.com/brawblan/ai-workflow/releases), and run `python stone.pyz`.

## Test

```bash
pip install -e ./stone
python -m unittest discover -s stone/tests
```
