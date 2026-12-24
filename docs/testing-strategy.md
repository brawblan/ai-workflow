---
approved: 2026-12-24
---
# Testing strategy

## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| guard.R1 | A change to an existing oracle fails, unless a commit records a yes for that path. A new oracle passes. | property |
| guard.R2 | If the oracle guard cannot compare the branch with its base, it fails. | unit |
| verify.R1 | A push with a failing check is refused. A file that is not committed cannot make it pass. | end-to-end |
| verify.R2 | A saved pass never hides a later failure, a new commit, or a new base. | unit |
| verify.R3 | A slow check runs when its files change. Each slow check runs for a release. | unit |
| required.R1 | With an approved strategy, a behavior with no test fails. Removal of the approval fails too. | end-to-end |
| render.R1 | `stone render` does not replace or delete a file that a person changed, without `--force`. | end-to-end |
| offload.R1 | `offload.sh` does not apply a patch that changes a protected path. | property |
| release.R1 | The released `stone.pyz` gives the same results as the installed `stone`. | differential |
| check.R1 | `check.sh` runs the oracle guard, the required tests, and each oracle. CI runs `check.sh`. | end-to-end |

## Skipped test types

| Test type | Reason |
| --- | --- |
| mutation | The check does not run it. A hand run on 2026-12-24 caught 600 of 667 changes made to the code of `stone`. |
| eval | No test of the skill text. An eval costs model tokens on each run. |
