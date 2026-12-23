---
name: ticket-delivery
description: "Collect the evidence that a ticket's acceptance criteria are met, then branch, commit, and open the PR into the integration branch (default `dev`). Use when asked to verify a ticket, check COAs, deliver a ticket, ship the current changes, branch and commit, or open a PR into dev. With no ticket, it summarizes the work."
---

# Ticket Delivery

A delivery pass on finished work. This skill collects evidence, then ships the work as a PR. It does
not make the evidence. The session that wrote the code cannot judge it (P2), so the tests and the
review come from other sessions. The `stone` commands do the git steps. This skill keeps the COA
mapping and the questions to the person. Without `stone`, do the same steps with `git` and `gh`.

Read `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, `.github/pull_request_template.md`, and the CI
workflows. Follow them over this skill where they conflict. `<base>` is the branch that PRs target.
`stone deliver` finds it. Without `stone`, use `dev` if it is on `origin`, or the default branch.

## 1. Find the ticket and its COAs

- If the config has `tickets.source: file`, the ticket is the file `tickets.path`, with the ticket ID
  for `{id}`. Read it. Do not use the issue CLI.
- Otherwise find the ticket in the conversation, the branch name, the linked issue, or the plan files.
- Extract each acceptance criterion (COA). The COAs are the source of truth.
- If there is no ticket, do not invent criteria. Summarize the diff instead: what changed, which
  checks ran, and what is not verified. Say that the PR has no COA evidence. Skip step 4.

## 2. Check that the independent work exists

| Evidence | Made by | Where to find it |
| --- | --- | --- |
| Tests for each COA, and a test report | tester | Test commits (trailer `Role: tester`), a PR comment, or a report file |
| Review findings, confidence, and open risks | reviewer | A PR review, a PR comment, or a report file |
| Decision log | implementer | `docs/plans/<id>.decisions.md`, or the path in the repo config |

If the tester or the reviewer has not run, start that role in a new session with the ticket and the
diff. If your harness cannot start one, stop and tell the user. Do not write the tests or the review in
this session. Check K26 tests
that the evidence exists. It does not test who made it.

## 3. Branch, commit, and check

- Run `stone deliver prepare [--branch <name>] [--rebase]`. It prints the branch, the behind and
  ahead counts, the `git status` list, and the `Profile:` line. It stops on a conflict, a pushed
  branch, or a tracked change that is not committed. If it stops, or the sync is not clear, ask. Do
  not guess.
- If the tree is clean and the branch has no commits to ship, stop and ask what goes into the PR.
- If a file in the `git status` list does not relate to the work, leave it out and say so. If the
  branch is an existing feature branch with uncommitted work of this ticket, reuse it. Else make a new one.
- Commit: stage specific paths. Never run `git add -A` or `git add .`. Run the formatter that the
  repo docs name. Write a message that explains why, in the repo style.
- If the repo uses role trailers, add `Role: <role>` and `Actor: agent|human` to each commit. A
  commit with no `Role:` trailer counts as an implementer commit. If `commits.trailers` is `notes`
  or `none`, add no trailers. If `commits.by` is `human`, do not commit: give the message.
- End each commit message with the attribution line that the harness gives. If it gives none, use
  `Co-Authored-By: Claude <model name> <noreply@anthropic.com>`.
- Run the checks after the rebase. Use `commands.all_checks` from `.cornerstone/config.yaml` or
  `AGENTS.md`, and each check that CI requires for the touched paths. Record each command and its
  result. If a check cannot run locally, say so in the PR. If a check fails, stop and report the
  output. The implementer fixes it, not this skill.
- If the plan has a spec delta (`<plans>/<id>.spec.md`) with no `apply_order`, run
  `stone spec apply <id>`. Commit its output alone, with `Role: generator` and `Actor: agent`. Then
  run the checks again.
- If `.cornerstone/specialists.md` exists, run `stone specialists --base <base> --ticket <id>
  --labels <ticket labels> --personas <ticket persona IDs>`. Add its table to the PR as a
  "Specialist findings" section, and commit each findings report. Add the lines `Ticket: <id>` and
  `Personas: <IDs>` to the PR body (check K20 reads them). For a status `missing`, tell the user to
  start its `run` command in a new session, and stop. For a status `blocking`, give the finding to the
  implementer, and run the specialist again. If the finding stays, tell the user.

## 4. Map the evidence to each COA

| Status | When |
| --- | --- |
| `met` | A tester test covers the COA, the test passes, and the reviewer has no open finding on it. |
| `not met` | A test for the COA fails, or the reviewer has an open finding on it. |
| `no evidence` | No tester test covers the COA, or the reviewer did not check it. |

Give the evidence for each status: the test name, the command and its result, or the finding. Do
not mark a COA `met` from your own reading of the code.

## 5. Push and open the PR

- Run `git push -u origin <branch-name>`. Open the PR into `<base>`. Never open it into a release or
  production branch (for example `staging` or `main`), unless the repo docs say that `<base>` is
  that branch.
- Write the PR body to a file. Put the `Profile:` line from step 3 at the top. If it says to ask,
  ask the user.
- Run `stone pr-create --body-file <file> --base <base> --title "<title>"`. It runs K17, K14, and K7
  on the body, and it opens the PR only if all three pass. Do not call `gh pr create` by hand to
  skip a check. To change an open PR, run `stone pr-edit <number> --body-file <file>`.
- If the diff is over the limit of K7, split the PR, or add a `Waiver (P10)` section with the reason,
  the owner, and the end date. Run `stone approval waivers --body-file <file>`. If it says that a person
  passes the step, write the waiver only after the user approves it.
- Use all sections of the repo PR template. Otherwise use, in this order: **Summary**, **Why this
  change**, **Validation run**, **Risks**, **Rollback plan**, then the four evidence sections (K14)
  below. Add them also when the template has none. Write `None` and the reason for a section that
  does not apply. Keep the PR to one concern. Put deferred work in an issue.

  | Section | Content |
  | --- | --- |
  | **Evidence** | The COA table from step 4, or the diff summary from step 1. |
  | **Decision log** | A link to the decision log, or a list: decision, options, choice, reason. |
  | **Review findings** | The findings of the reviewer, with severity. Write who reviewed, or that no review ran. |
  | **Confidence** | The reviewer's confidence (high, medium, or low), the reason, and the open risks. Add each `not met` or `no evidence` COA as a risk. |

- Add `Closes #<n>` only if all COAs are `met`, and only in the PR that completes the issue.
  Otherwise use `Related #<n>`.
- End the PR body with the attribution line that the harness gives. If it gives none, use the same
  `Co-Authored-By` line as the commit.

## 6. Merge and wrap up

Run `stone approval g4 --body-file <file> --pr <number>` after the checks of the PR end. If it passes,
merge the PR, and do not ask. If it says that a person passes G4, leave the PR open. If an item fails,
fix the cause, or tell the user. If only `no_oracle_change` fails, ask, and merge after the user says yes. Without `stone`, leave the PR open.

Run `stone deliver wrap [<number>]`, and report its result. If it says that local `<base>` cannot
fast-forward, stop and flag it. Do not reset it. Then answer in this order: the COA table (or the
work summary), the check results, the missing evidence and who must make it, and the PR link.

## Guardrails

- Never mark a COA `met` without a test from the tester and a passing result.
- Never force-push. Never rewrite the history of a pushed or shared branch.
- Never bypass a branch protection. Never skip a status check that applies to the touched area.
- Never discard unrelated local changes to make a clean branch.
- If a step is blocked (auth, remotes, conflicts, unrelated work), say what is blocked. Choose the
  safest non-destructive path.
