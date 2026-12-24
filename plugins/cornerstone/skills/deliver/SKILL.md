---
name: deliver
description: "Build agreed work, prove it with one check and a fresh-session review, then open the PR and merge it. Use after the person said yes to the work, or when asked to deliver, ship, finish, or open and merge a PR for the current changes."
---

# Deliver

The person said yes one time. Build, check, review, open the PR, and merge. Do not ask again for the PR text or the
merge.

**Ask again only before:** a release, a destructive action, a change of what you build, or an edit of an existing
oracle that the yes did not name.

If there is no agreed goal, use the `shape` skill first.

## 1. Build

1. Make a branch from the integration branch (`branches` in `.cornerstone/config.yaml`).
2. Write the test or the oracle for each acceptance criterion first, and see it fail.
3. Make the smallest change that meets the criteria. Do not weaken a test to make it pass.
4. For risky work (money, data loss, security, a migration), start the `tester` role in a fresh session.
5. Commit specific paths. Say why in the message. Add no change that the goal does not need.

## 2. Check

Commit, then run `stone verify`. CI runs the same check, so a pass here is a pass there. Fix a failure here, not
through CI: each CI run costs minutes. If the check still fails after your second fix, stop and report what you know.

If the oracle guard fails, put the oracle back, or ask the person. After their yes, add this trailer to a commit. Never
write it without their yes:

```text
Oracle-change: <path> <the person's words>
```

A push of the same commit does not repeat a check that passed. Before a release, run `stone verify --all`.

## 3. Look at the running app

Do this step only if a person can see the change. Run the app, and do the steps of each acceptance criterion in it, at
phone width and at desktop width. Compare what you see with the criterion. Fix each fault, and take a screenshot for the
PR. In Claude Code, the `run` skill starts the app, and `/run-skill-generator` saves how to start it. If you cannot run
the app, say so in the PR.

## 4. Review

Start the `reviewer` role in a fresh session. Give it the goal, the acceptance criteria, and the base branch. The
session that wrote the code cannot review it. Fix each finding that is a real defect, and run `stone verify` again. For a
finding that you do not fix, write the reason in the PR.

If you cannot start a fresh session, say so, and leave the merge to the person.

## 5. Open the PR

Push the branch and open the PR into the integration branch. Open it as a draft if you will still push. CI starts when
the PR is ready, so mark it ready one time, when the work is complete.

Use the PR template of the repo. If it has none, write:

- **What and why:** the goal, and the result for the user.
- **Proof:** each criterion with its test, the result of `stone verify`, and the screenshots of a visible change.
- **Review:** the findings, and what you did with each one.
- **Risks:** what can go wrong, how to undo it, and your confidence with its reason.

## 6. Merge

Merge when CI is green and the review has no open defect. Do not skip a required check. Do not force-push a shared
branch. If CI fails, read the log, fix the cause here, run `stone verify`, and push one time.

Then delete the branch, and report in a few lines: the result, the PR link, and what is still open.
