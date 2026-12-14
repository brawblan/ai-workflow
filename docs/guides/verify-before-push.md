# Verify before you push

Use this guide to run the checks of the repo on your machine in the same way each time. The command
`stone verify` does the steps that the coordinator rules list in prose. It saves CI minutes.

| | |
| --- | --- |
| Status | Works today. |
| Needs | `stone` installed, `commands.all_checks` in `.cornerstone/config.yaml` |
| Version | `stone` 1.12.0 or later |

## Run it

1. Commit your work. The run tests `HEAD`, not uncommitted files.
2. Run `stone verify` from the repo root.
3. If it prints `pass`, push.
4. If it prints `FAIL`, read the step and the 40 lines. Fix the cause. Run `stone verify` again.

## What it does

| Step | Detail |
| --- | --- |
| Clean worktree | It checks out `HEAD` in a new worktree. Untracked and uncommitted files cannot hide a failure. It removes the worktree after the run. |
| Same environment as CI | It sets `TZ=UTC` and puts Node 24 first in `PATH`, if Node 24 is on your machine. |
| Steps | It runs `commands.all_checks`, one step for each top-level `&&`. |
| Retry | It runs a failed step once more. A step that passes on the second run is a flaky step, and the report says so. |
| Short report | It prints one line for each step that passes. For a failed step, it prints the step and its last 40 lines. It saves the full output of each run in a log, and prints the path. |
| Docs only | If every changed file is under `docs/`, it skips the unit suite. It runs `stone check`, K17, and `stone check-rules`. |

## Run it on each push

Render writes a git hook that runs `stone verify` before each push. It needs `framework_version` 1.12.0 or later.

1. Run `stone render`. Commit `.cornerstone/hooks/pre-push` alone, with the trailers `Role: generator` and `Actor: agent`.
2. Run `stone hook install` once on each machine. It sets `core.hooksPath` to `.cornerstone/hooks`.
3. Push as usual. A failed check stops the push.

If `core.hooksPath` already names another folder, the command stops. Use `--force` to replace it.
Do not use `git push --no-verify` unless the person says so. A push that only deletes a branch skips the hook.

## Change the settings

Add the optional key `verify` to `.cornerstone/config.yaml`. A person commits this change, with `Role: human`.

```yaml
verify:
  command: "npm ci && npm test"
  node: "22"
  tz: America/New_York
  clean_worktree: false
```

Each field is optional. The reference is in [Local verify](../../framework/customization.md#local-verify-verify).

## Flags

| Flag | Effect |
| --- | --- |
| `--base REF` | Compare with this ref to find the changed files. Default: `origin/<integration branch>`. |
| `--log FILE` | Write the log to this file. |
| `--in-place` | Run in your checkout. It tests uncommitted files too. |

The exit code is 0 for a pass, 1 for a failed step, and 2 if the run could not start.
