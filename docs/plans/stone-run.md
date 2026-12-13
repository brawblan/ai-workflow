# Plan: `stone run`, a role runner

Status: proposed. This is a design only, and no code is written. It is item S9 of
[script-the-prose.md](script-the-prose.md). The owner approved the S9 design on 2026-12-13.

This plan claims no D number. Each build PR below claims the next free number when it merges.

## Goal

Today a person starts each role by hand, reads its result, runs the checks, and edits the progress
file. Five guides list this under "Not built yet". One command should do it:

```
stone run <profile> <ticket>
```

The command starts each role in a fresh session, in the order of the profile. It runs G3 after the
build. It sets `passes` in the progress file only after G3 passes. It stops at each gate that needs
a person.

Guides that this plan addresses:

| Guide | "Not built yet" line | Answer |
| --- | --- | --- |
| [small-change](../guides/small-change.md) | A run script that starts each role in order | S9a to S9c |
| [build-a-feature](../guides/build-a-feature.md) | A pipeline that sets `passes`. A run script. | S9a to S9c |
| [refactor-migration](../guides/refactor-migration.md) | A pipeline that sets `passes`. A run script. | S9a to S9c, then S9e. Fan-out is not built. |
| [dependency-upgrade](../guides/dependency-upgrade.md) | No role starts the implementer, tester, or reviewer | Later: this profile needs a `run` order. See "Profiles". |
| [adapter-refresh](../guides/adapter-refresh.md) | No role starts the next role | Later: same reason. |

## Scope

In scope:

- One ticket, on this machine, in the current checkout.
- A headless role run for each role that needs no person: the implementer, the tester, the reviewer,
  and the investigator.
- G3 between the roles, through the code of `stone verify`. K6 and K7 run too.
- The `passes` field of the progress file. The runner is the only writer.
- A journal file, a stop, and a resume.

Out of scope. Each item has a reason.

| Item | Reason |
| --- | --- |
| The shaper and the planner | They interview a person. The runner stops and prints the command. |
| G1, G2, G4, G5 approvals | A person passes them (P9, gates). The runner never records an approval. |
| Push, open a PR, merge | These leave the machine. `stone pr-create` stays the one way to open a PR. |
| CI workflows that run roles | Separate item. CI roles are read-only and have no shell. |
| Fan-out for many files | A different problem: many sessions for one change. Later item. |
| K9 and K13 steps in the G3 workflow | A render change, not a runner change. See "PR split", S9f. |
| Many tickets at the same time | The coordinator does this. The runner does one ticket. |

## Rules that bind this design

| Rule | Effect on the runner |
| --- | --- |
| P1 | A program counts the loops, sets `passes`, and tests the gates. A prompt does none of these. |
| P2 | Each role is a new process with a new session. The runner never reuses a session. |
| P8 | The runner writes its state to files before it ends a step. A resume needs no memory. |
| P9 | The runner has no push, merge, or approval step. A role gets no repo token. |
| P12 | The core names no harness. The adapter gives each harness command. |

## Command surface

```
stone run <profile> <ticket> [--from <step>] [--to <step>] [--task <id>] [--resume | --restart]
                             [--max-loops N] [--model <role>=<model>] [--base <ref>] [--dry-run]
                             [--root <path>]
stone run-status <ticket> [--root <path>]
```

| Argument | Meaning |
| --- | --- |
| `<profile>` | A profile id. Phase 1 accepts `single-ticket` and `app-slice`. |
| `<ticket>` | The ticket id. It is the `<id>` of the plan files (`docs/plans/<id>.progress.json`). The ticket text comes from `tickets` in the repo config. |
| `--from`, `--to` | The first and the last step to run. A step name is a role, `G3`, or a gate name. The default is the first step that the journal does not mark done. |
| `--task` | Run one task of the progress file. |
| `--resume` | Continue a stopped run. This is the default if a journal exists and the run is not done. |
| `--restart` | Delete the journal and start again. It does not change `passes`. |
| `--max-loops` | The most G3 loops for one task. Default 3 (the profile rule "Stop after 3 loops"). |
| `--model` | Use a model for one role. The default is `defaults.role_models` of the model profile. |
| `--dry-run` | Print the list of steps, the argv of each role, and the state that a run would start from. Start nothing. |

`stone run-status` reads the journal and the progress file. It changes nothing.

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | Each step is done. |
| 1 | A step failed, a loop cap was reached, or a role broke a rule. The journal says which. |
| 2 | The run cannot start: bad config, no adapter file, a dirty tree, or no ticket. |
| 3 | The run is paused for a person (a gate, or an interactive role). The output says what to do. |

Exit code 3 is new. `stone verify` uses 0, 1, and 2.

The last line of a finished run prints the next command, for example
`stone pr-create --body-file <file>`. The runner never runs it.

## Role order as data: the `run` key

The order is in the prose of each profile. It cannot be read from the front matter. The `roles` list
is not the order: `debugging` lists the investigator first and runs the tester first. So each profile
gets an optional front matter key, `run`. It is a list of steps. The core defines four step kinds.

| Step | Meaning |
| --- | --- |
| `{role: <role>}` | Start the role headless, in a fresh session. |
| `{gate: <G>}` | Read `gates` of the profile. `check`: run its program (G1: `stone check-ready`). `human`: pause. `skip`: do nothing. |
| `{checks: G3, on_fail: <role>}` | Run K6, K7, and the checks of `stone verify`. If a check fails, start `on_fail` with the output, and run G3 again. Stop at `--max-loops`. |
| `{each: task, steps: [...]}` | Repeat the steps for each task of the progress file. A `checks` step in it sets `passes` for the task when G3 passes. |

Examples. `single-ticket`:

```yaml
run:
  - {gate: G1}
  - {role: implementer}
  - {role: tester}
  - {checks: G3, on_fail: implementer}
  - {role: reviewer}
  - {gate: G4}
```

`app-slice`:

```yaml
run:
  - {gate: G1}              # a person runs the shaper. The runner stops if G1 fails.
  - {role: planner}         # interactive: the runner stops and prints the command.
  - {gate: G2}
  - each: task
    steps:
      - {role: implementer}
      - {role: tester}
      - {checks: G3, on_fail: implementer}
  - {role: reviewer}
  - {gate: G4}
```

Rules for the key:

- `stone check` tests it. Each role in `run` must be in `roles`. Each role in `roles` must be in
  `run`, or the profile must say why not.
- A role in `run` must be a role file in the adapter, as `render` tests today.
- A profile with no `run` key is not runnable. `stone run` says so and exits with 2.

### Profiles

| Profile | Phase | Reason |
| --- | --- | --- |
| `single-ticket`, `app-slice` | 1 (S9a to S9c) | The order is straight. |
| `debugging`, `refactor-migration` | S9e | The tester goes first, and the test must fail (debugging) or pass (refactor) on the old code. This needs one more step kind, `{expect: fail \| pass}`. |
| `dependency-upgrade` | Later | A person bumps the version. The implementer starts only if G3 fails. |
| `adapter-refresh` | Later | The first role stops the run if nothing changed. |
| `bug-triage`, `code-audit`, `spike`, `full-project` | Not planned | The flow is a person's choice, a fan-out, or a time box. |

## The adapter owns the harness command

The core runs one thing: an argv list that the adapter gives. The core holds no flag, no tool name,
and no permission mode. `stone check` already fails on a vendor name in the core (P12).

Each harness adapter adds a data file, `framework/adapters/<name>/run.yaml`. It is a new row in the
"Adapter data files" table of [contract.md](../../framework/adapters/contract.md). An adapter with no
file cannot use `stone run`. The command exits with 2 and names the file.

Why not reuse `eval.yaml`? Its argv has `--setting-sources project` and a budget for a test run in a
temporary workspace. A real run must load the person's user-level rules, and it runs in the repo.

| Key | Meaning |
| --- | --- |
| `argv` | The argv template of one headless role run. The runner fills `$role`, `$model`, `$prompt`, `$budget`, and `$tools`. |
| `env` | Variables to set. For example the role name, which the protect-paths hook reads. |
| `tools_from` | The `tools` map of `eval.yaml`, so the tool lists are not copied. |
| `parser` | A parser file. `parse` returns the report and the usage. It is the file that `eval.yaml` uses. |
| `output` | The dotted paths of the report, the cost, the turns, and the session id in the harness output. |
| `interactive` | Optional argv of an interactive role session. The runner prints it for the shaper and the planner. |
| `unsupported` | A reason, for a feature that the adapter cannot do. |

A sketch of the Claude Code file. Each flag is `[TO CONFIRM]` on the current version in S9b.

```yaml
parser: parsers/claude_code.py
argv: [claude, -p, --agent, $role, --model, $model, --output-format, stream-json, --verbose,
       --permission-mode, acceptEdits, --max-budget-usd, $budget, --allowedTools, $tools, --, $prompt]
env: {STONE_ROLE: $role}
tools_from: eval.yaml
output: {report: result, cost_usd: total_cost_usd, session: session_id, turns: num_turns}
interactive: [claude, --agent, $role, --, $prompt]
```

A sketch of the OpenCode file. The role file holds the tools, so the argv has no `$tools`.

```yaml
parser: parsers/opencode.py
argv: [opencode, --standalone, run, --agent, $role, --model, $model, --format, json, --auto, $prompt]
env: {STONE_ROLE: $role}
```

The runner starts the process with a minimal environment: `PATH`, `HOME`, `TERM`, `LANG`, `TZ`, the
`env` of the adapter, and the names in `runner.env`. It does not pass `GH_TOKEN` or `GITHUB_TOKEN`.
`[TO CONFIRM]` that each harness keeps its login with this environment.

## The prompt of a role

The core builds the prompt. It holds paths and ids, not ticket text, so the role reads the ticket
itself. It has no harness words.

| Role | Prompt holds |
| --- | --- |
| implementer | The ticket id and where to read it. The plan path. The task id, description, and test steps. For a loop: the last 40 lines of the failing check. |
| tester | The ticket id. The task. The base branch, to read the diff. |
| reviewer | The ticket id. The base branch. The path of the last G3 log. The decision log path. |
| investigator | The ticket id. The reports path. |

The prompt says "do one task, then end the session". It does not repeat the rules of the role file.

## State: the journal and `passes`

Two files hold the state. The progress file is the fact. The journal is the history.

| File | Holds | Tracked | Writer |
| --- | --- | --- | --- |
| `docs/plans/<id>.progress.json` | The tasks and `passes` | Yes | The planner writes the tasks. The runner writes `passes`. |
| `<git dir>/cornerstone/run/<id>.json` | One record for each step run | No | The runner |

The journal is in the git directory, from `git rev-parse --git-path cornerstone/run`. A role cannot
commit it. It is not in a protected path, and it needs no `.gitignore` line. It stays with the worktree.

If the clone is new, the journal is gone. A run then starts from the progress file and the git log.

Journal format, version 1:

```json
{
  "version": 1,
  "ticket": "issue-123-export-csv",
  "profile": "app-slice",
  "profile_version": "0.3.0",
  "framework_version": "1.12.0",
  "harness": "claude-code",
  "base": "origin/dev",
  "branch": "feature/export-csv",
  "status": "paused",
  "stop": {"step": 2, "reason": "gate", "detail": "G2: a person approves the plan"},
  "steps": [
    {"n": 3, "task": "t1", "kind": "role", "role": "implementer", "loop": 1, "state": "done",
     "started": "2026-12-14T09:00:00Z", "ended": "2026-12-14T09:07:10Z",
     "head_before": "a1b2c3d", "head_after": "e4f5a6b", "exit": 0,
     "cost_usd": 0.41, "turns": 18, "session": "<harness session id>", "log": "<path>"},
    {"n": 5, "task": "t1", "kind": "checks", "gate": "G3", "loop": 1, "state": "done",
     "result": "pass", "head": "e4f5a6b", "log": "<path>"}
  ]
}
```

| Key | Rule |
| --- | --- |
| `status` | `running`, `paused`, `failed`, or `done` |
| `stop.reason` | `gate`, `interactive`, `failure`, `loop_cap`, `rule`, or `harness` |
| `steps[].state` | `running`, `done`, or `failed` |
| `head_before`, `head_after` | The commit ids around a role run. They show what the role changed. |
| `log` | The path of the full output. The journal holds no output. |

The `passes` rules:

1. The runner sets `passes: true` for a task only when G3 passes for the head after the task.
2. The runner sets it with one JSON write of that file. It keeps the other keys and the order.
3. A role must not change `passes`. The runner compares the progress file before and after each
   role. If a role changed a `passes` value, the runner restores the old value. Then it stops with
   reason `rule` and names the role. The implementer can write the plans path, so this can happen.
4. The runner never sets `passes` to `false` again. A new commit after a pass makes the next G3 run
   fail, not the old value.

## Gates and pauses

The runner reads the `gates` of the profile. It never passes a gate for a person.

| Gate | Runner action |
| --- | --- |
| G1 `check` | Run `stone check-ready`. If it fails, pause with the shaper command. |
| G1 `human`, G2, G4 | Pause. Print what the person must read. Exit with 3. |
| G3 | Run it. It is a program. |
| G5 `if-needed` | Never run. A destructive action is a person's (P9). |
| `approvals` set to `agent` | No change in phase 1. `stone approval` needs a PR, and the run ends before the PR. |

To continue after a pause, the person starts the next step: `stone run <profile> <ticket> --from build`.
The runner checks what the step needs, not who asked. For example, `--from build` needs a progress
file with at least one task. The journal records no approval, because a record of approval from a
command would look like evidence and prove nothing. See open question 1.

## Failure and resume

| Event | Runner action |
| --- | --- |
| The tree is dirty at the start | Exit 2. Print the files. |
| Another run holds the lock for this ticket | Exit 2. The lock is a file in the journal folder with the process id. |
| The harness exits with a code other than 0, or the role runs past `runner.timeout_min` | Run the role once more in a new session. If it fails again, stop with reason `harness`. |
| The role ends and leaves uncommitted files | Stop with reason `rule`. Print the files. The runner never commits for a role. |
| The role changes a protected path | K6 fails in the G3 step. The loop sends the output to the implementer. For a tester or planner, stop with reason `rule`. |
| The role changes `passes` | Restore it. Stop with reason `rule`. |
| G3 fails | Start the `on_fail` role with the last 40 lines. Run G3 again. After `--max-loops` loops, stop with reason `loop_cap`. `passes` stays `false`. |
| The reviewer reports a finding with severity high | Stop with reason `failure`. A person reads the report. The runner never loops on the reviewer. |
| The process is killed | A step with state `running` is a crash. A resume runs it again in a new session. |

A resume reads the journal and the git log. A step counts as done only if its record says `done` and
its `head_after` is in the history of `HEAD`. A new session is always a new session (P2). A resume
never sends an old session a new prompt.

The runner does not stop a role in the middle of a task for cost. It sets `--budget` for each role
from `runner.budget_usd` (default 5), and it adds the cost of each step to the journal. A total
limit, `runner.total_budget_usd`, stops the run between steps.

## Config keys

All keys are optional. A run with no key uses the defaults.

```yaml
runner:
  budget_usd: 5          # the cap of one role run. Default 5.
  total_budget_usd: 25   # stop between steps over this sum. Default: none.
  timeout_min: 45        # the time limit of one role run. Default 45.
  max_loops: 3           # the G3 loops for one task. Default 3.
  env: [NODE_OPTIONS]    # more variable names to pass to a role.
```

`stone check` validates the keys. A new key needs an `upgrades.yaml` entry (checks rule). The keys
change no behavior until a person runs `stone run`.

## Test plan

Tests are in `stone/tests/`, a protected path. A person commits them with `Role: human`. A tester
agent writes the first draft from the criteria below.

| Area | Test |
| --- | --- |
| `run` key | `stone check` accepts the two phase 1 profiles. It rejects a role that is not in `roles`, an unknown step kind, and a `gate` that the profile has not set. |
| Plan builder | For each runnable profile, the list of steps equals a golden file. An `each` with 3 tasks gives 3 groups. |
| Progress file | Read and write keep the key order and the other keys. A write sets one `passes` value. A `passes` change by a role is restored. |
| Journal | A write is atomic (write a new file, then rename). A record with an unknown version fails with a clear message. |
| Fake harness | A test script in `stone/tests/` stands in for the harness. The test `run.yaml` points at it. It can commit, change a file, change `passes`, exit with a code, sleep, and print a JSON result. The tests cover each row of "Failure and resume". |
| G3 glue | A failing check starts the implementer with the tail. A pass sets `passes`. A third failure stops with `loop_cap`. |
| Resume | Kill the runner after each step of a fake run. A resume gives the same final state as an unbroken run. |
| Adapter | Each adapter file passes the schema test. `stone check` fails if the core names a harness. The OpenCode argv has no `$tools`. |
| Dry run | `--dry-run` prints the argv and starts no process. |

A real-harness smoke run is not in CI, because it costs money. It is a line in the release checklist:
run `stone run single-ticket <ticket> --to implementer` on a fixture repo, once for each adapter.
Eval plan (P5): the unit tests above, and a review of the smoke result at each minor release.

## PR split

Each PR stays under 600 changed lines. The sizes include tests. The split follows P10.

| PR | Content | Protected paths | Size |
| --- | --- | --- | --- |
| S9a | The `run` key for `single-ticket` and `app-slice`. Its check in `stone check`. The plan builder, `--dry-run`, the journal, the progress file reader and writer, `stone run-status`. No harness. | Tests (human patch) | About 500 |
| S9b | `run.yaml` for `claude-code`, the contract row, the loader, the prompt builder, and the role runner (start, time limit, parse, journal). `stone run --to <role>` runs roles and stops before G3. | Tests (human patch) | About 450 |
| S9c | The G3 step, the loop, `passes`, the pauses, the lock, and the resume. The guides lose three "Not built yet" lines. | Tests (human patch) | About 550 |
| S9d | `run.yaml` for `opencode`. A new guide section in `run-the-roles.md`. The release checklist smoke line. | None | About 200 |
| S9e | The `expect` step. The `run` key for `debugging` and `refactor-migration`. | Tests (human patch) | About 300 |
| S9f | `complexity` and `secrets` command keys (K9, K13) in the "by profile" table, and their render steps. | Tests (human patch), rendered workflow (generator commit) | About 250 |

Order: S9a, S9b, S9c in sequence. S9d and S9e follow S9c and do not depend on each other. S9f has no
link to the runner. The owner can pick it at any time, or drop it. D98 says the K9 limits wait for a
tool choice, so S9f needs that choice first.

Each PR gets a D number when it merges, and a `framework/README.md` row. S9a to S9c each need an
`upgrades.yaml` entry. A new optional key is not a breaking change, so the release is minor.

OpenCode may write the first draft of the S9a tests, the S9d adapter file, and the guide edits (see
`opencode-offload`). A Claude session keeps the design of the runner loop, the failure rules, and the
`passes` rules (S9b, S9c). A Claude session reviews each patch and commits it.

## Risks

| Risk | Control |
| --- | --- |
| The `run` key and the prose of a profile disagree | `stone check` tests the roles. A golden test pins the order. The prose stays the human text. |
| A headless role with `acceptEdits` and a shell can damage the checkout | The tool list limits the shell. The hook limits the paths. The run needs a clean tree and starts no role on a dirty one. Open question 2 offers a separate worktree. |
| A role writes `passes: true` | The runner restores it and stops (rule 3). |
| The journal is lost | The progress file and the git log hold the facts. A run starts again from them. |
| A prompt injection in the ticket or a file | The role has no repo token, no push, and a limited shell. The runner passes paths only. P9 still holds: the person approves the PR. |
| Cost grows with each loop | A cap for each role, a cap for the run, and a loop cap. The journal shows the cost of each step. |
| `commits.by: human` | The role ends with a proposed message and the runner cannot commit it. Phase 1 refuses this config with exit 2. |
| Local G3 differs from CI G3 | The runner runs K6, K7, and `commands.all_checks`. It does not run the "by profile" commands or K20. CI stays the evidence (P1). The runner says so in its last line. |
| A fixed flag changes in a new harness version | The flags are in `run.yaml`, marked `[TO CONFIRM]`. The release smoke run finds the change. |
| Two runs on one ticket | The lock file. |

## Open questions

1. **How does a person pass G2 and G4 in a run?**
   - A. The person starts the next step with `--from build`. The runner records no approval.
     Recommended. It adds no claim that looks like evidence.
   - B. The person runs `stone run ... --approved G2`. The journal records it. A script or an agent
     can run the same command, so the record proves nothing.
   - C. The runner reads the host: a PR approval or the `plan-approved` label. This needs a PR before
     the build, which the local flow does not have.
2. **Where does the run happen?**
   - A. In the current checkout, with a clean tree. Recommended for phase 1: it is simple and it
     matches `stone verify`.
   - B. In a new worktree for each run. A role cannot dirty your checkout. It adds about 150 lines to
     S9b and a clean-up rule.
3. **How wide is the first release?**
   - A. `single-ticket` and `app-slice` only (S9a to S9c). Recommended. The other profiles have a
     test-first order, a conditional role, or a time box, and each needs a design choice.
   - B. Also `debugging` and `refactor-migration` in the first release (S9e before the release).
   - C. All ten profiles. Not recommended: 4 of them have no straight order.

A decision that I made without asking: K9 and K13 are not part of the runner (S9f). The runner runs
whatever `commands.all_checks` holds. If a repo puts its complexity and secret tools there, G3 covers
them. The CI workflow has no step for them yet. That is a render change, so it is a separate PR.

## Done when

- S9a to S9c are merged. `stone run single-ticket <ticket>` runs the implementer, the tester, G3, and
  the reviewer, and stops at G4.
- `stone run app-slice <ticket>` sets `passes: true` for each task whose G3 passed, and for no other.
- A killed run resumes, and the final state equals the state of an unbroken run.
- Each guide in the table at the top has no line that the runner answers.
- Each merged PR has a D number, a test, and an `upgrades.yaml` entry where the config changes.
