# Offload small tasks to OpenCode

OpenCode can draft a small change on a cheaper model. Your session reads the patch, runs the checks, and ships it. The
steps are in the skill [`opencode-offload`](../../plugins/cornerstone/skills/opencode-offload/SKILL.md).

## Set it up

1. Install OpenCode, and sign in with `opencode auth login`.
2. Install the `cornerstone` plugin.
3. Ask the agent to offload a task. You can put a rule in `AGENTS.md`, for example: "Give small tasks that a check can prove
   to OpenCode with the `opencode-offload` skill."

## What to offload

| Offload | Keep in your session |
| --- | --- |
| A style or lint fix, or a mechanical edit | Shaping the work, or a design choice |
| A first draft of tests | A change to an oracle, to CI, or to an instruction file |
| A first look at a diff, or a research draft | A release, or work that needs a shell or a secret |

## Good to know

- OpenCode gets a throwaway worktree and only the files that you name. It has no shell, and it never commits.
- OpenCode does not read `CLAUDE.md`. Put the rules that the task needs in the task text.
- If two runs fail, do the task in your session.
- In the last evals (2026-11-18), `claude-haiku-5-5` gave the best result for the cost for writing, and `gpt-6-luna` for
  review.

## Use OpenCode for all the work

Set `hosts: [opencode]` in the config, and run `stone render`. It writes the roles to `.opencode/agents/`. OpenCode also
reads the skills in `.claude/skills/`, and your rules in `AGENTS.md`.
