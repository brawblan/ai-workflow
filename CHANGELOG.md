# Changelog

The notes of 1.x are in the [GitHub releases](https://github.com/brawblan/ai-workflow/releases).

## 2.2.0 (2026-12-24)

The check is stricter, which makes a major release by [versioning.md](framework/versioning.md). The owner chose a minor
release, because only the owner uses Cornerstone now. No config must change.

**After the update**

- Run `stone render`. It adds the `tester` role and the new text of the skills and roles. If you have your own
  `tester.md` in an agent folder, render leaves it and ends with code 2.
- A PR into `main` can fail one time, if `dev` already changed a check command or removed a strategy row. After the yes
  of the person, add `Oracle-change: <path> <their words>` to a commit.

**Changed**

- The oracle guard also fails a branch that changes or drops `check`, `docs_check`, or a slow check, sets
  `testing: none`, or removes a row of an approved testing strategy. The same `Oracle-change` trailer records the yes.
- The shape shows 3 to 5 examples of the oracle with their expected results, and says if the tester runs.
- The `reviewer` role gets the approved text only. It reports an example that no test has, a test that changed after the
  code, code that only passes the tests, and new dependencies, workflows, and agent instruction files.
- `stone render` writes the `tester` role in each repo. The `roles` key has no effect now.

**Fixed**

- `offload.sh --apply` refuses a patch that moves a protected file away, or that names one with another case or with a
  letter outside ASCII. Before, it applied such a patch.
- The pre-push hook refuses a push of a commit that is not checked out, unless that remote has it. Before, it checked
  `HEAD`, so `git push origin other-branch` sent commits with no check. To push the branch, check it out first. Run
  `stone render` to get the new hook.

## 2.1.0 (2026-12-23)

**Changed**

- The skill `ship` is now `deliver`. Claude Code has its own `/ship`, and it does not load another skill with that name.
  `stone render` removes the old copy from a repo. If your `AGENTS.md` names the `ship` skill, change it to `deliver`.
- `stone verify` runs the check one time for each commit. After a pass in the clean worktree, the pre-push hook does not
  repeat it for four hours. The oracle guard and the required tests still run. `--again` runs the check again.

**New**

- The key `slow_checks`: commands with the paths that need them, such as browser tests. `stone verify` runs one when a
  file in its paths changed, and names each one that it skips. A release runs them all, and so does `--all`.
- The `deliver` skill has a step for a change that a person can see: run the app and look, before the review.
- The `reviewer` role and the `shape` skill ask what happens if an outside call or a saved state is slow, fails, runs
  twice, or arrives late.
- `stone verify` prints a note if the main checkout has an older Cornerstone, or if the pre-push hook is off.

## 2.0.1 (2026-12-23)

**Fixed**

- The CI workflow runs the steps of `ci.steps` before it installs `stone`. A self-hosted runner with no Python venv
  can now set it up there.
- `stone verify` removes the `GIT_DIR` variables that git gives a hook. In a linked worktree, the pre-push hook sent
  them to the check, so its git commands used the wrong repo.

## 2.0.0 (2026-12-23)

A rebuild from the core. Each repo must change its config: follow the
[guide for the move](https://github.com/brawblan/ai-workflow/blob/main/docs/guides/move-to-2.md).

**New**

- `stone verify` is the one check. The pre-push hook and CI run the same command.
- The oracle guard. A branch that edits, moves, or deletes an existing oracle fails, unless a commit has the trailer
  `Oracle-change: <path> <the person's words>`. It works for each test language.
- The skills `shape` and `ship`. `stone render` copies them into the repo.
- One CI job that runs only for a ready PR, one time, on the runner that you name.
- The first `stone render` of 2.x removes the files that 1.x wrote and nobody changed.

**Removed**

- Profiles, modes, gates, triggers, specs, personas, waivers, and approvals.
- The checks of labels, headings, PR text, writing, and change size.
- The hooks that stopped edits and commands, and the roles shaper, planner, implementer, and investigator.
- `stone run`, `eval`, `usage`, `upgrade`, `release`, `deliver`, `approval`, `pr-create`, `check-host`, and `check-writing`.
- The skill packs, the accessibility plugin, and the code index.
- The skills `project-setup` (now in `setup`) and `ticket-delivery` (now `ship`).
