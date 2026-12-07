# Plan: add oracles to Cornerstone

Status: steps 1 to 4 done. Decision D126 is proposed. This plan turns it into work.

## Goal

A repo can declare oracles. `stone check-oracles` runs each oracle on generated inputs. It also
checks that each oracle fails on each planted fault. The check is a pass or fail with no model
judgment (P1).

## Decisions

1. **Pilot target (chosen).** The parsing code in `stone/src/stone/ready_check.py`.
2. **Oracle location (chosen).** `stone/tests/oracles/`. This is a protected path, so an
   implementer cannot change an oracle or its faults (K6).
3. **TanStack Oracles (chosen, D127, changed by D130).** The Claude Code adapter pins
   `@tanstack/oracles` 0.0.1. The owner first chose a required tool, then opt-in (2026-12-04). On
   2026-12-07 the owner chose to turn on the opinionated items in 1.8.0. Now the check is on by default
   (D130). The `oracles` key defaults to `tests/oracles/`. The G3 workflow has an `Oracles` step.
   `oracles: none` turns it off. No profile requires an oracle. Render does not edit `package.json`. It
   prints a note when the tool is missing.

## Ownership

- The implementer writes `stone/src/` code and the framework text. It does not write
  `stone/tests/` or any oracle file.
- A human commits the tests and the oracle files with `Role: human` (AGENTS.md, branches and PRs).

## Design

- **Oracle file.** One Python file per oracle. It defines `model(case) -> expected` and
  `generate(rng) -> case`. It also lists faults: each fault is a name and a patch that the check
  applies to the code under test.
- **Run.** A fixed seed. N cases for each oracle, default 200. Each case compares the code output
  with `model`. A mismatch is a failure.
- **Fault check.** For each fault, apply the patch, run the oracle, and expect a failure. A fault
  that the oracle misses fails the check.
- **Stdlib only.** Use `random` and `unittest`. No new dependency (AGENTS.md).
- **Config.** A new optional repo config key, `oracles`, lists the oracle folders. Add the key to
  the newest entry of `framework/upgrades.yaml`.

## Steps

1. Core: write the oracle contract in `framework/checks.md` (neutral, no tool names). Human review.
2. CLI: add `stone check-oracles` and its tests in `stone/tests/`. Human commits the tests with
   `Role: human`.
3. Pilot: write one oracle and its faults for the pilot target, under `stone/tests/oracles/`.
   Human commits with `Role: human`.
4. Eval: measure caught faults for the oracle against the unit tests (the D126 eval plan).
5. Adapter: a vendor oracle tool, if you need one, goes in `framework/adapters/` only (P12).

## Test cases for stone check-oracles (step 2)

For a human-role session. Write them in `stone/tests/test_check_oracles.py`, with `unittest`, and
commit them with `Role: human`. Use a temp repo, a target module on `sys.path`, and a config file
with `oracles: [oracles]`.

- No config file, or no `oracles` key: one notice, no failure.
- `oracles` is not a list: failure, "must be a list of folders".
- Folder does not exist: failure, "no such folder".
- Folder has no oracle file, or only files that start with `_`: notice.
- Passing oracle with a fault that the oracle catches: no failure, "caught" line.
- Fault that the oracle misses (replacement equals the original): failure, "missed the fault".
- Code that disagrees with the model: failure with "the code gave", and each fault "skipped".
- No `FAULTS`, or a fault that is not a `(target, replacement)` tuple: failure.
- Missing `generate`, `model`, or `code_under_test`: failure, names the missing functions.
- Import error in the oracle file, or an error in `generate()`: failure.
- Unpatchable target: failure, "cannot patch".
- Code and model raise the same exception type: pass.
- `SEED` is used: the output shows the seed.
- CLI: `stone check-oracles --root <dir>` exits 0 on pass, 1 on failure. `--cases 0` exits 2 with a message.

Note for the test author: `code_under_test` must call the patched name through the module, or the
patch does not reach it. Run the tests with the source tree on the path (`PYTHONPATH=stone/src`),
not the installed copy.

## Handoff notes

- The implementer's code is in `stone/src/stone/oracles_check.py` and the `check-oracles` wiring in
  `stone/src/stone/cli.py` (commit `check-oracles` on branch `claude/eager-pasteur-014qxc`).
- The `oracles` key has an entry in `framework/upgrades.yaml` for 1.8.0.
- The pilot oracle is `stone/tests/oracles/k21_ready.py`, with 10 planted faults (step 3). The
  repo config lists the folder under `oracles`.

## Eval result (step 4)

Date: 2026-12-06. Target: `stone/src/stone/ready_check.py` (K21). The oracle uses 200 cases with
seed 126. The unit tests are the 52 tests in `stone/tests/test_ready_check.py`. The eval applies
each fault, then runs the oracle and the unit tests.

| Fault | Oracle | Unit tests (failing tests) |
| --- | --- | --- |
| `question-mark-is-a-value` | caught | caught (1) |
| `placeholder-is-a-value` | caught | caught (1) |
| `list-labels-missed` | caught | caught (1) |
| `bold-labels-missed` | caught | caught (1) |
| `fences-not-skipped` | caught | caught (2) |
| `section-not-scoped` | caught | caught (3) |
| `line-off-by-one` | caught | caught (11) |
| `headings-ignored` | caught | caught (7) |
| `profile-case-sensitive` | caught | caught (1) |
| `personas-none-refused` | caught | caught (6) |

- Each side caught 10 of 10 faults. On these faults, the oracle found no fault that the unit tests
  did not find.
- 7 faults made only 1 or 2 unit tests fail. The oracle caught each fault in 81 cases or fewer.
- The oracle found 2 facts that the unit tests do not show:
  - `none` in `VAGUE` has no effect. `is_empty` already reads `none` as empty. A fault that removed
    it from `VAGUE` was not a fault, so the eval replaced it.
  - K21 read a Personas value of `none` on its own list line (`Personas:`, then `1. none`) as
    empty. The owner decided that it counts as `none` (2026-12-06). K21 now accepts it, the
    workflow model says so, and the generator makes this case.
- The code passed 20,000 cases on 40 other seeds.
- Result for D126: on this module, the oracle is as strong as the unit tests, not stronger. It
  found one edge case that is not specified. Run the eval on a module with weaker unit tests before
  a profile requires an oracle.

## Out of scope

- A gate that requires an oracle (D126 non-goal).
- An oracle tool in the core.
- JavaScript or TypeScript oracles (no such module in this repo yet).

## Risks

- A wrong model passes the oracle. The fault check catches only the faults that someone planted.
- A reference model grows into a second implementation. Keep each model under about 30 lines.

## Done when

`stone check`, `stone check-oracles`, and the unit tests pass. The D126 eval result is in
`evals/results/` or in the PR.
