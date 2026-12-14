# Plan: turn deterministic prose into scripts

Status: proposed. No item is built. The owner picks the items. Decisions start at D142.

## Goal

If a rule in a Markdown file can be a program, make it a program (P1, P6). Prose keeps only what a
model cannot find in the code or test with a tool. The test for each line: "Did a person correct the
agent twice on this? Then write a check, not another line."

## What exists today

These rules already have a program. This plan does not touch them.

| Prose | Program |
| --- | --- |
| Protected paths, trailers, size, PR sections | K6, K7, K14, `protect-paths.py` hook |
| Action pins, plugin version bump, event text in `env`, commit subject | R1 to R4 (`stone check-rules`) |
| Open a PR only if K17, K14, and K7 pass | `stone pr-create`, `stone pr-edit` |
| Run G3 on this machine | `stone gate` |
| Who passes a step, and the evidence for it | `stone approval` |
| Spec delta apply, specialist review, upgrade, render | `stone spec`, `stone specialists`, `stone upgrade`, `stone render` |
| Offload patch only, edit paths only | `opencode-offload/scripts/offload.sh` |
| Index sync at session start | `SessionStart` hook for CodeGraph |
| Version strings agree | A unit test |

## Audit result

I read `AGENTS.md`, the 6 skills, the 4 role files, `docs/coordinator-rules.md`, the release
checklist, `global/`, the check catalog, and 3 guides in full. I read the "Not built yet" list of
each other guide. Each instruction has one of three classes.

| Class | Meaning | Count |
| --- | --- | --- |
| A | A program enforces it today | K1 to K25, R1 to R4, and the commands in the table above |
| B | A program could enforce it, and none does | 9 items, in the table below |
| C | It needs judgment. Keep it as prose. | Shaping, plans, COA mapping, review, interviews, "if the code and the doc disagree, ask" |

Two more findings:

- `AGENTS.md` repeats 5 rules that R1 to R4 and K7 already enforce (action pins, `env`, plugin
  version, commit subject, size). The code index block is in 3 files. Delete the prose that a check
  covers. See T1.
- Each guide has a "Not built yet" list. Most of them are scripts that do not exist. They are item S9.

## Items to script (class B), ranked

Rank is value divided by size. "Human patch" means the tests are in `stone/tests/`, which is a
protected path. A person commits them with `Role: human`. Each item is its own PR under 600 lines.

| Rank | Item | Prose it replaces | Script and place | Protected paths | Size |
| --- | --- | --- | --- | --- | --- |
| S1 | Pre-push gate | Coordinator rules "Local checks"; the implementer steps "run once, save the output, read the last 40 lines"; the stop after 2 failed fixes | `stone verify`: runs `commands.all_checks` in a clean worktree with `TZ=UTC`, runs a failed step once more, and writes the log to a file. If every changed file is under `docs/`, it skips the unit tests. It prints only the failing step and its last 40 lines. `stone render` adds `.cornerstone/hooks/pre-push`, and `stone hook install` sets `core.hooksPath`. | Tests (human patch). The rendered hook is generator output. | About 350 lines |
| S2 | Release commands | Release checklist steps 2, 3, 7, 8, and the tag script that each release writes by hand | `stone release prep <version>` sets the `released` date and every version string. `stone release notes` copies the `upgrades.yaml` entry. `stone release tag` tests the merge commit and the tag rules, then prints or runs the tag, push, and `gh release create` commands. `stone release verify` checks the `pages` and `zipapp` runs, the assets, and the checksum. | Tests (human patch) | 2 PRs of about 300 lines |
| S3 | Command guard hook | "Never push to `dev` or `main`", "never force-push", "no `--no-verify` unless the person says so", "no `git add -A`", "auto-merge needs the person's words" | A `PreToolUse` hook on `Bash`. It denies `git add -A` and a push to a protected branch. It returns `ask` for a force push, `--no-verify`, and `gh pr merge --auto`, so the person decides. The adapter owns it (P12). | `.claude/` and `.cornerstone/` output (generator commit); tests (human patch) | About 200 lines |
| S4 | Host settings check | Release step 7 "read the tag rules back"; the setup manual steps "make the job a required check, require a review" | `stone check-host`: read-only `gh api` calls. It checks branch protection, required checks, tag rules for `v*`, and the CODEOWNERS file. It reports and changes nothing. | Tests (human patch) | About 250 lines |
| S5 | Delivery prepare and wrap | `ticket-delivery` steps 3, 4, 7 (profile line), and 8: branch name, behind count, `git status` list, rebase, `gh pr checks`, fast-forward of the base | `stone deliver prepare` and `stone deliver wrap`. It extends `stone pr-create`. The skill keeps only the COA mapping and the questions to the person. | Tests (human patch). The skill change needs a plugin version bump (R2). | About 300 lines |
| S6 | Independent evidence check | `ticket-delivery` step 2: "check that the tester and the reviewer ran" | A check, K26, in warning mode first (D45). It looks for a commit with `Role: tester` and for a reviewer report. It extends `stone approval`. | Tests (human patch) | About 150 lines |
| S7 | Template leftovers | `project-setup` step 6: no `<!-- Guide:` comment, no `<placeholder>`, `TODO(` list, `AGENTS.md` near 120 lines | Add to `stone check`. Links and K15 already exist. | Tests (human patch) | About 100 lines |
| S8 | Offload apply step | `opencode-offload` steps 1, 5, and 6: preflight, `git apply --check`, run the checks | `offload.sh --apply`, and a preflight function in the same script | None | About 60 lines |
| S9 | Role runner | The "Not built yet" lists of 5 guides. No script starts each role in order. No script sets `passes` in the progress file. K9 and K13 have no step. | `stone run <profile> <ticket>`. It needs a design first. The adapter owns the harness commands. Split it into 2 or more PRs. | Adapter files, tests | Over 600 lines in total |

Not ranked, and not proposed now:

- `release-coordination` wave pick ("ready if `todo` and `After` is `done`"). The state file has no
  fixed format. Fix the format first, then add `stone wave next`. Value is low until then.
- A `Stop` hook that tests replies against the STE rules of `global/AGENTS.md`. K17 has the
  measurable rules. A blocking hook can loop, so use a warning only. Value is low.
- The `setup` survey (`stone init --survey`). It saves 3 questions in an interview. Value is low.

## Prose to delete or shorten (no new script)

The patch for T1 is ready. It also adds the rule "a change under `docs/` skips the unit tests".

| Id | Change | Why | Protected paths |
| --- | --- | --- | --- |
| T1 | Delete from `AGENTS.md` the lines for action pins, `env` text, the plugin version, the commit format, and the size limit. Keep one line: "`stone check-rules` enforces R1 to R4." | A check already fails on each one. | `AGENTS.md` is an instruction file. A person commits it with `Role: human`. |
| T2 | Move the code index block of `AGENTS.md`, the implementer, and the reviewer to one line each. The hook syncs the index. | Three copies drift. | The role files are generated. Change the template, then render. |
| T3 | After S5 ships, cut `ticket-delivery` from 175 lines to about 100. | The CLI holds the steps. | Plugin version bump (R2). |

## Order

1. S1 and T1 first. S1 saves CI minutes and tokens for every thread. T1 is a small cleanup.
2. S2 next. Each release (1.8.0, 1.9.0, 1.11.0) used a hand-written script.
3. S3 and S4. They add control with little code.
4. S5 to S8 as small PRs, any order. S5 first, because T3 depends on it.
5. S9 last. It needs a design plan of its own.

## Rules for each item

- Each program is read-only unless its name says it writes. It prints how to fix a failure (checks
  rule 2).
- A new check starts as a warning for 2 weeks (checks rule 3).
- Harness details go in the adapter (P12). The core names no vendor.
- Each item gets a D number in `framework/README.md`, and an `upgrades.yaml` entry if the config
  changes. A new key is optional and off or opt-in where the default would change behavior.
- OpenCode may write the first draft of the tests of S7 and S8, and the T1 edit. A Claude session
  reviews the patch and commits it (see `opencode-offload`).

## Risks

- S1 in a clean worktree can be slow for a large repo. Make the clean worktree a config option.
- S3 can block a valid command. Ship it with `ask` first, and move to `deny` only for the rules that
  have no exception.
- S2 touches the release path. Run it on a dry run for one release before it replaces the checklist.
- The count of class B items comes from one reading. A second reader may find more.

## Open questions

1. Is the pre-push rule (S1) the same for each target repo? Or does a repo set its own command and
   environment, for example the Node version?
2. Do you want S3 as `ask` or `deny` for a push to `dev`?
3. Do you want S9 planned now, or after S1 to S5?

## Done when

Each picked item has a merged PR, a D number, and a test. The prose that it replaced is gone.
