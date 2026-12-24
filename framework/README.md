# Cornerstone

Cornerstone is the way that I work with coding agents. A person agrees once on what to build. Then the agent builds it,
proves it, gets it reviewed in a fresh session, and merges it. The person comes back for a release.

It has five parts. Each one is there because agents fail in that way without it.

| Part | What it stops |
| --- | --- |
| [Oracles](#oracles) | An agent writes the code and the tests, and both agree on the same mistake |
| [One yes](#one-yes) | A person approves the same work five times, or an agent builds the wrong thing |
| [One check](#one-check) | CI finds a failure that a local run can find, and each failed run costs minutes |
| [A review in a fresh session](#the-review) | The session that wrote the code calls it correct |
| [Help to shape the work](#shape) | A vague request gives a vague result |

## How the work moves

```mermaid
flowchart LR
  R[Request] --> S[Shape:<br/>goal, criteria, oracle] -->|one yes| B[Build] --> C[stone verify] --> L[Look at the<br/>running app] --> V[Review in a<br/>fresh session] --> P[PR and CI] --> M[Merge]
  C -. fails .-> B
  L -. a fault .-> B
  V -. a defect .-> B
```

Two skills hold the steps: `shape` and `deliver`. If the change fits in one sentence and has one reading, start with `deliver`.

### One yes

The person says yes to the goal, the acceptance criteria, and the oracle with its expected results. The agent asks again
only before these steps:

- A release, or a destructive action.
- A change of what gets built, or of an approved expected result.
- An edit or a delete of an existing oracle, check command, or testing strategy row that the yes did not name.

### Shape

The agent reads the repo, asks 1 to 3 questions, and writes the shape of the work on one screen. The shape shows the
oracle with 3 to 5 examples, so the person approves the answers and not only a name. It also says if the `tester` role
runs. Work of more than one session gets a file in `docs/plans/`.

### Oracles

An oracle says what correct means, apart from the code. Examples are known answers, the old behavior, a rule for all
inputs, or a user journey. It is a test in the test tool of your repo, in a folder that the `oracles` key names. See
[Use oracles](../docs/guides/use-oracles.md).

An agent can add an oracle. If a branch edits, moves, or deletes one that exists, `stone verify` fails. The same guard
fails a branch that can weaken the check in another way:

- It changes or drops `check`, `docs_check`, or a slow check. A new slow check passes, and so does a new `docs_check`.
- It sets `testing: none`.
- It removes a row of an approved `docs/testing-strategy.md`.

The guard reads the config and the strategy, not the scripts that a command runs. After the yes of the person, the agent
records it in a commit, with the path of the file:

```text
Oracle-change: <path> <the person's words>
```

### One check

`stone verify` is the check of a repo. An agent runs it before a push, the pre-push hook runs it, and CI runs the same
command. It stops at the first failure:

1. The oracle guard, which also covers the check commands and the strategy rows.
2. The required tests: each behavior in an approved `docs/testing-strategy.md` has a test (K27).
3. The `check` command of your repo.
4. The slow checks that the change needs: each entry of `slow_checks` has a command and paths. It runs if a file in its
   paths changed. A line names each one that did not run. A PR into the `main` branch of a release runs them all, and so
   does `stone verify --all`.

On your computer it runs in a clean worktree of `HEAD`, with `TZ=UTC` and one Node version. Thus a file that you forgot to
commit fails here, not in CI. It runs a failed check one more time, to find a flaky test.

The pre-push hook checks the commit that is checked out. It refuses a push of another commit, unless a tracking
branch of that remote has it already, so a tag of a released commit still goes through.

A pass in the clean worktree counts for that commit for four hours. So the push after it runs only steps 1 and 2. The
record is a file in your `.git` folder, and CI does not use it. `stone verify --again` runs the check again.

The CI workflow is made to use few minutes:

- It has one job. It runs only for a PR that is ready, not for a draft.
- A new push stops the older run. An edit of the PR text starts no run.
- A failed check does not run again.
- A change in `docs/` only runs `docs_check`, or nothing, and a slow check only if it names a path in `docs/`.
  A release PR runs each check.
- `ci.runs_on` can name your own runner.

### The review

The `reviewer` role reads the diff in a fresh session, with the goal, the criteria, and the examples as the person
approved them. It reports defects, and it changes no file. Among other things it looks for code that only passes the
tests, a test that changed after the code, and a new dependency, workflow, or agent instruction file.

For money, data loss, security, or a migration, the `tester` role writes tests from the criteria, also in a fresh
session.

## What `stone render` writes

| File | What it is |
| --- | --- |
| `.claude/agents/`, `.opencode/agents/` | The `reviewer` and `tester` roles |
| `.claude/skills/` | The skills `shape`, `deliver`, and `test-strategy`. Claude Code and OpenCode read this folder. |
| `.cornerstone/hooks/pre-push` | The hook that runs `stone verify`. Turn it on with `stone hook install`. |
| `.github/workflows/cornerstone-checks.yml` | The CI workflow |
| `.cornerstone/manifest.yaml` | A hash of each file, so that render does not replace a file that you changed |

## The config

The file is `.cornerstone/config.yaml`. Only `framework_version` and `check` are required. An unknown key is an error.

```yaml
framework_version: 2.0.0
framework_commit: "<commit of the release tag>" # CI installs stone from this commit
hosts: [claude-code]           # claude-code, opencode, or both
roles: [reviewer, tester]      # no effect: each repo gets both roles
branches: {integration: main, main: main}
check: npm ci && npm test      # it must work in a fresh clone
docs_check: npm run docs       # the command for a change in docs/ only. Default: no command
slow_checks:                   # for example, browser or database tests. They run after `check`, in the same folder
  - {run: npm run e2e, paths: [web/, e2e/, package-lock.json]}
paths:
  tests: ["**/*.test.ts", e2e/] # where the required tests can be
  links: [README.md, docs]     # the Markdown files whose links `stone check` tests
oracles: [tests/oracles/]      # this is the default. `none` turns the guard off
testing: default               # `none` turns K27 off
verify:
  node: "24"
  tz: UTC
  clean_worktree: true         # false: run in your checkout, for a repo with a slow install
ci:                            # `none`: render writes no workflow
  runs_on: [self-hosted, linux] # default: ubuntu-latest
  env: {E2E_WORKERS: 3}
  secrets: [TEST_API_KEY]      # the names of the secrets that the check needs
  steps:                       # the setup of the runner, before stone and the check. Pin each action to a commit
    - {name: Node, uses: "actions/setup-node@<commit>", with: {node-version: 24}}
```

`paths.tests` and the paths of a slow check take a folder, a file, or a glob. In a glob, `*` stays in
one folder, and `**/` also matches no folder. In a slow check, `[id]` is a name, and `{ts,tsx}` is an error: write
`**/*.ts` and `**/*.tsx`. Each slow check must work after `check` alone, and not need another slow check.

## More

- [The `stone` CLI](../stone/README.md)
- [Move a repo from 1.x](../docs/guides/move-to-2.md)
- [Decisions](decisions.md) and [releases](versioning.md)
- [The evidence](../docs/research/dossier.md)
