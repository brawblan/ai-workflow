# Agent guide

This repo holds my AI workflow: the `cornerstone` plugin (skills), personal settings, tips, and
Cornerstone, a tool-neutral framework for agent-assisted delivery with its `stone` CLI. Read
[framework/README.md](framework/README.md) before you change the framework.

## Repo map

| Path | What it is |
| --- | --- |
| `global/` | The owner's personal rules and settings. `install.sh` links them into `~/.claude`. |
| `framework/adapters/` | The only place for harness, vendor, model, and spec-tool details (P12) |
| `docs/research/dossier.md` | The cited evidence for the framework |
| `website/content/` | Symlinks that mirror the repo folders for the docs site (https://brawblan.github.io/ai-workflow/) |

## Checks

1. Run `bash check.sh` before each push. CI runs the same script. If only `docs/` changed, it skips the unit
   suite.
2. If a step fails, fix the cause, and run the script again. Do not use CI to find a failure.
3. If you changed a skill, also run `claude plugin validate .`.
4. Open the PR as a draft while you still push to it. Mark it ready when the work is complete: that starts CI.
   A draft starts no run.

## Rules for every task

- This repo is public. Do not commit secrets, tokens, employer names, or private project details.
  Use a placeholder such as `[SECRET_NAME]`.
- One yes, then ship ([D162](framework/README.md#decisions)). Agree with the owner on what to build.
  Then build it, open the PR, and merge it after the checks and a review in a fresh session pass.
- Ask again only before a release or a destructive action, when what you build must change, or before
  you edit or delete an existing oracle. After that yes, add the trailer
  `Oracle-change: <path> <the owner's words>` to the commit. `check.sh` fails without it. Never write it without the yes.
- Before you start, if you are not sure of the direction, ask 1 to 3 questions. Give 2 to 4 options
  for each, and mark one as recommended.
- If the code and a doc disagree, and the answer changes what you build, ask. Else choose, and write
  the choice in the PR body.
- Give small tasks that a check can prove to OpenCode with the `opencode-offload` skill. Review its patch yourself.
- Before a destructive action (delete, force push, overwrite, tag move), show a WARNING and get
  approval.

## Code index

If `codegraph` is on PATH, use `codegraph explore "<question>"` before you search or read code.

## Framework and skills

- Before you change `framework/`, read [framework/contributing.md](framework/contributing.md).
- Keep skills generic. Repo facts go in the target repo's `AGENTS.md`.
- Tests use `unittest`. The CLI uses PyYAML only.

## Branches and PRs

- `dev` is the integration branch. `main` holds only released code. The default branch of the
  GitHub repo is still `main`.
- Branch from `dev`. Name branches `feature/<slug>`, `fix/<slug>`, or `chore/<slug>`.
- Open each PR into `dev`. Never push to `dev` or `main` directly. Never force-push a shared branch.
- A release is a PR from `dev` into `main`, then a tag `vX.Y.Z` on the merge commit.
  Steps: [versioning.md](framework/versioning.md#release-checklist). A docs change between
  releases: [versioning.md](framework/versioning.md#a-docs-change-between-releases).
- Explain why in the commit body.
- Role trailers: a commit that changes `stone/tests/` gets `Role: tester`. A commit that changes
  another protected path (`.cornerstone/`, `.claude/`, `.github/workflows/`, an instruction file) gets
  `Role: maintainer`. Both get `Actor: agent` and are commits of their own. Do not write `Role: human`.
  Do not rewrite a pushed commit to fix a trailer. Put `Role: generator` on a commit that holds only
  `stone render` or `stone upgrade` output.
- PR body: use the nine sections of the `ticket-delivery` skill, each under its own heading. If a
  section does not apply, write `None` and the reason.

## Writing

- Human-facing text follows ASD-STE100. Scope: [framework/writing.md](framework/writing.md).
  Rules: [ste.md](plugins/cornerstone/skills/ste-writing/references/ste.md).
- Do not rewrite old text only for style. To keep a correct word that K17 flags, add
  `<!-- ste-ignore -->` at the end of that line.
- Diagrams in repo files use Mermaid.
