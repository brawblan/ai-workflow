# Agent guide

This repo holds Cornerstone, a small framework for agent work with its `stone` CLI and a plugin with skills, and my
personal settings. Read [framework/README.md](framework/README.md) before you change the framework.

## Repo map

| Path | What it is |
| --- | --- |
| `global/` | The owner's personal rules and settings. `install.sh` links them into `~/.claude`. |
| `stone/src/stone/templates/skills/` | Symlinks to the plugin skills that `stone render` copies |
| `website/content/` | Symlinks that mirror the repo folders for the docs site (https://brawblan.github.io/ai-workflow/) |
| `docs/archive/` | Old records. Do not update them. |

## Checks

1. Run `bash check.sh` before each push. CI runs the same script. If only `docs/` changed, it skips the unit suite, except for the testing strategy.
2. If a step fails, fix the cause, and run the script again. Do not use CI to find a failure.
3. If you changed a skill, also run `claude plugin validate .` and `stone render`.
4. Open the PR as a draft while you still push to it. Mark it ready when the work is complete: that starts CI.

## Rules for every task

- This repo is public. Do not commit secrets, tokens, employer names, or private project details. Use a placeholder such
  as `[SECRET_NAME]`.
- One yes, then ship. Agree with the owner on what to build (the `shape` skill). Then build it, open the PR, and merge it
  after the checks and a review in a fresh session pass (the `deliver` skill).
- Ask again only before a release or a destructive action, when what you build or an approved result must change, or
  before you edit or delete an existing oracle, check command, or testing strategy row. After that yes, add the trailer `Oracle-change: <path> <the owner's words>` to the commit. Never write it
  without the yes.
- Before a destructive action (delete, force push, overwrite, tag move), show a WARNING and get approval.
- Before you start, if you are not sure of the direction, ask 1 to 3 questions. Give 2 to 4 options for each, and mark one
  as recommended.
- If the code and a doc disagree, and the answer changes what you build, ask. Else choose, and write the choice in the PR.
- Give small tasks that a check can prove to OpenCode with the `opencode-offload` skill. Review its patch yourself.

## Framework and skills

- Keep it small. Before you add a check, a key, or a page, show the defect that it catches. Remove one that catches none.
- A change that a repo can see goes in `CHANGELOG.md`. A choice goes in `framework/decisions.md`.
- Keep skills generic. Repo facts go in the target repo's `AGENTS.md`.
- Tests use `unittest`. The CLI uses PyYAML only.

## Branches and PRs

- `dev` is the integration branch. `main` holds only released code, and it is the default branch on GitHub.
- Branch from `dev`: `feature/<slug>`, `fix/<slug>`, or `chore/<slug>`. Open each PR into `dev`.
- Never push to `dev` or `main` directly. Never force-push a shared branch.
- For a release, follow [versioning.md](framework/versioning.md#release-checklist).
- Explain why in the commit body.

## Writing

Human-facing text follows the rules in [ste.md](plugins/cornerstone/skills/ste-writing/references/ste.md). Do not rewrite
old text only for style. Diagrams in repo files use Mermaid.
