# Move a repo from 1.x to 2.x

Version 2 has few config keys, and it removes most of the files that 1.x wrote. Plan about 30 minutes for each repo.

## Before you start

1. Finish or close the open PRs that change `.cornerstone/`.
2. Install the new `stone`. Take the commit from the release:

   ```bash
   pip install "cornerstone-stone @ git+https://github.com/brawblan/ai-workflow@v2.0.0#subdirectory=stone"
   ```

3. Make a branch from the integration branch.

## 1. Write the new config

Replace `.cornerstone/config.yaml`. This table says where each old key goes:

| 1.x | 2.x |
| --- | --- |
| `commands.install`, `commands.all_checks`, `verify.command` | `check`: one command that installs and runs all the checks |
| `harness` | `hosts`, a list |
| `ci.setup.steps` | `ci.steps`. Pin each action to a commit. |
| `ci.setup.node` | A step in `ci.steps` with `actions/setup-node`, and `verify.node` |
| `ci.runs_on`, `ci.env`, `ci.secrets` | The same keys |
| `ci.branches` | Delete it. The workflow runs for each ready PR. |
| `branches`, `paths.tests`, `oracles`, `testing` | The same keys |
| `verify.clean_worktree`, `verify.node`, `verify.tz` | The same keys |
| `framework_commit` | The same key. Set it to the commit of the new tag. With the old commit, CI installs the old `stone` and fails. |
| Each other key | Delete it |

If your tests ran in more than one CI job, put the fast ones in `check` and the slow ones in `slow_checks`, with the paths
that need them. If your oracles are slow tests, name the oracle folder in those paths. Then remove the old jobs.

The full list of keys is in the [overview](../../framework/README.md#the-config).

## 2. Render

1. Run `stone render --check`, and read the list.
2. Run `stone render`. It removes the files that 1.x wrote. It keeps each file that a person changed, and it lists them.
3. Each file in "changed by a person" is one that you or an agent changed. Read the change (`git log -p <file>`). To keep
   it, move it to a file with another name. Then run `stone render --force`, which replaces or deletes the files in that list.
   Do this before you commit: an old workflow calls files that render removed.
4. Run `stone hook install`.
5. After the merge, pull your main checkout. The desktop app can load its skills from there and not from the worktree.

Render also takes its entries out of `.claude/settings.json`. It keeps your entries.

## 3. Remove what is left

| Look for | Do |
| --- | --- |
| Role trailers, K-numbers, gates, and the nine PR sections in `AGENTS.md` | Delete them. The template is in the `setup` skill. |
| `.github/PULL_REQUEST_TEMPLATE.md` from 1.x | Delete it, or keep the sections that you read |
| `docs/coordinator-rules.md` | Render removes it. Delete the links to it. |
| `opencode.json` with 1.x rules | Delete the rules that you did not write |
| Python oracles for the 1.x runner | Rewrite each one in your test tool. This changes an oracle, so it needs the yes of the person. |

## 4. Change the required checks

The CI job is still `checks`. If a branch rule requires another job of 1.x, that job never reports, and the PR cannot
merge. Remove each old name from the branch rules.

## 5. Prove it

1. Commit, and run `stone verify`.
2. Open the PR. See that one Cornerstone job runs, and that it passes.
3. On a test branch, change one line of an oracle. `stone verify` must fail. Then delete the branch.
