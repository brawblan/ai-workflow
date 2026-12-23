---
name: setup
description: "Set up a repo for Cornerstone, or move it from 1.x to 2.x: write a short AGENTS.md and .cornerstone/config.yaml, run stone render, and turn on the pre-push hook. Use when asked to set up Cornerstone, add it to a repo, or upgrade it."
disable-model-invocation: true
---

# Setup

Work on a branch. Ask the person only for facts that the repo does not have.

## 1. Read the repo

Find the integration branch, the test folders, the oracles, the CI workflows, and the commands that install and test the
project. Look in `AGENTS.md`, `README*`, `CONTRIBUTING*`, the manifests, and `.github/workflows/`.

## 2. Make the one check

The repo needs one command that installs what it needs and runs all the checks. It must work in a fresh clone. If the repo
has none, write `scripts/check.sh`. Put the fast steps first. Put browser and database tests in `slow_checks`, with the
paths that need them. Then remove each other CI job that runs the same tests.

## 3. Write `AGENTS.md`

If the repo has no `AGENTS.md`, copy [templates/AGENTS.md](templates/AGENTS.md) and fill it. Keep it below 100 lines. Write
what an agent cannot find in the code. Make `CLAUDE.md` one line: `@AGENTS.md`.

## 4. Write the config

Write `.cornerstone/config.yaml`. The keys are in the
[overview](https://github.com/brawblan/ai-workflow/blob/main/framework/README.md#the-config).
For a repo on 1.x, follow the
[guide for the move](https://github.com/brawblan/ai-workflow/blob/main/docs/guides/move-to-2.md).

## 5. Render and test

1. Run `stone render --check`, and read the list. Then run `stone render`.
2. If a file is "changed by a person", show the difference to the person. Move the change, then use `--force`.
3. Run `stone hook install`, so that each push runs the check.
4. Commit, and run `stone verify`.
5. Open the PR with the `deliver` skill. After its first green run, make the job `checks` a required check of the branch. That
   is a change of the repo settings, so ask the person first.

If the repo has no testing strategy, offer the `test-strategy` skill.
