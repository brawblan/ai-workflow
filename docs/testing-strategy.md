---
approved: 2026-12-24
---
# Testing strategy

## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| guard.R1 | A change to an existing oracle fails, unless a commit records a yes for that path. A new oracle passes. | property |
| guard.R2 | If the oracle guard cannot compare the branch with its base, it fails. | unit |
| guard.R3 | A change that can weaken the check fails without a recorded yes: a check command, `testing: none`, or a removed row of this table. | unit |
| verify.R1 | A push of the current branch with a failing check is refused. A file that is not committed cannot make it pass. | end-to-end |
| verify.R2 | A failed run removes the saved pass. A new commit or a new base does not use it. | unit |
| verify.R3 | A slow check runs when its files change. Each slow check runs for a release. | unit |
| verify.R4 | A push of a commit that is not checked out is refused, unless a tracking branch of that remote has it. | end-to-end |
| required.R1 | With an approved strategy, a behavior with no test fails. Removal of the approval fails too. | end-to-end |
| render.R1 | `stone render` does not replace or delete a file that a person changed, without `--force`. | end-to-end |
| offload.R1 | `offload.sh` does not apply a patch that changes a protected path. | property |
| release.R1 | The released `stone.pyz` gives the same results as the installed `stone`. | differential |
| check.R1 | `check.sh` runs the oracle guard and the required tests. It runs each oracle unless only other docs changed. CI runs `check.sh`. | end-to-end |

## Skipped test types

| Test type | Reason |
| --- | --- |
| mutation | The check does not run it. A hand run on 2026-12-24 caught 600 of 667 changes made to the code of `stone`. |
| eval | No test of the skill text. An eval costs model tokens on each run. |

## Changes

- 2026-12-24: Add verify.R4. The pre-push hook checked only `HEAD`, so a push of another branch had no check.
- 2026-12-24: Add guard.R3. A branch could weaken its own check with no yes.
