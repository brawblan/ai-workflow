# ai-workflow

Version 2.1.0. The way that I work with coding agents: one yes, one check, and proof that is not the agent's own word.

This repo has two things:

- **Cornerstone**: a small framework for agent work, with the `stone` CLI and a plugin with skills.
- **My settings**: my rules and settings for coding agents, in [`global/`](global/README.md).

The docs are also a [site](https://brawblan.github.io/ai-workflow/).

## What Cornerstone does

1. You agree once with the agent on what to build, and on what proves it.
2. The agent builds it, and runs one check on your computer.
3. A fresh session reviews the diff.
4. The agent opens the PR. CI runs the same check one time, and the agent merges.
5. An agent cannot change an existing oracle without your recorded yes.

Read the [overview](framework/README.md). It is one page.

## Set up a repo

You need Python 3.11 or later, `git`, the GitHub CLI (`gh`), and Claude Code or OpenCode.

1. Install the CLI. Use the newest tag from [Releases](https://github.com/brawblan/ai-workflow/releases) for `vX.Y.Z`:

   ```bash
   pip install "cornerstone-stone @ git+https://github.com/brawblan/ai-workflow@vX.Y.Z#subdirectory=stone"
   ```

2. Install the plugin in Claude Code:

   ```text
   /plugin marketplace add brawblan/ai-workflow#vX.Y.Z
   /plugin install cornerstone@brawblan
   ```

3. In your repo, run `/cornerstone:setup`.

If the repo has Cornerstone 1.x, read [the guide for the move](docs/guides/move-to-2.md).

## The skills

| Skill | What it does |
| --- | --- |
| `setup` | Set up a repo, or move it from 1.x |
| `shape` | Turn a request into a goal, criteria, and an oracle, and get one yes |
| `deliver` | Build, check, review, open the PR, and merge |
| `test-strategy` | Agree on the behaviors that must never break, and on how to prove each one |
| `opencode-offload` | Give a small task to a cheaper model, and review its patch |
| `release-coordination` | Run a release across more than one session |
| `ste-writing` | Write clear text with the rules of Simplified Technical English |

The skills use the open `SKILL.md` format. [Other tools](docs/tips/other-tools.md) can read them too.

## Repo map

| Path | What it has |
| --- | --- |
| [`framework/`](framework/README.md) | The overview, the decisions, and the release steps |
| [`stone/`](stone/README.md) | The CLI and its tests |
| [`plugins/cornerstone/skills/`](plugins/cornerstone/skills/) | The skills |
| [`docs/`](docs/guides/use-oracles.md) | Guides, tips, the [research](docs/research/dossier.md), and the archive |
| [`website/`](website/), [`mkdocs.yml`](mkdocs.yml) | The docs site |
| [`global/`](global/README.md) | My personal rules and settings |

## Contribute

Read [AGENTS.md](AGENTS.md). Run `bash check.sh` before a push. This repo is public, so read each `git diff` first.

## License

[MIT](LICENSE)
