---
hide:
  - navigation
  - toc
---

# Cornerstone

**One yes, one check, and proof that is not the agent's own word.**

Version 2.0.1. A small framework for work with coding agents, for Claude Code and OpenCode.

[Read the overview](framework/README.md){ .md-button .md-button--primary }
[Use oracles](docs/guides/use-oracles.md){ .md-button }

## Why

An agent stops when the work looks done. It can write tests that agree with its own mistakes, and it can say that a check
passed when it did not run. More rules and more approvals do not fix this. They cost your time and your CI minutes.

Cornerstone keeps five parts:

<div class="grid cards" markdown>

-   :material-scale-balance:{ .lg .middle } **Oracles**

    ---

    A test that knows the right answer from another source. An agent cannot change one without your recorded yes.

-   :material-thumb-up:{ .lg .middle } **One yes**

    ---

    You agree on what to build one time. The agent asks again only before a release or a destructive action.

-   :material-check-decagram:{ .lg .middle } **One check**

    ---

    `stone verify` runs before each push. CI runs the same command one time, so few CI runs fail.

-   :material-account-switch:{ .lg .middle } **A fresh review**

    ---

    A new session reviews the diff. The session that wrote the code is not the judge.

-   :material-clipboard-check:{ .lg .middle } **Help to shape the work**

    ---

    The agent asks 1 to 3 questions. Then it writes the goal, the criteria, and the oracle on one screen.

</div>

## Start

1. Install the CLI. Use the newest [release](https://github.com/brawblan/ai-workflow/releases) for `vX.Y.Z`:

    ```bash
    pip install "cornerstone-stone @ git+https://github.com/brawblan/ai-workflow@vX.Y.Z#subdirectory=stone"
    ```

2. Install the plugin in Claude Code:

    ```text
    /plugin marketplace add brawblan/ai-workflow#vX.Y.Z
    /plugin install cornerstone@brawblan
    ```

3. In your repo, run `/cornerstone:setup`.

If your repo has Cornerstone 1.x, read [Move a repo from 1.x](docs/guides/move-to-2.md).
