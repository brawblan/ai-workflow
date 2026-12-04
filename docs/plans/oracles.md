# Plan: add oracles to Cornerstone

Status: draft. Decision D118 is proposed. This plan turns it into work.

## Goal

A repo can declare oracles. `stone check-oracles` runs each oracle on generated inputs. It also
checks that each oracle fails on each planted fault. The check is a pass or fail with no model
judgment (P1).

## Decisions

1. **Pilot target (chosen).** The parsing code in `stone/src/stone/ready_check.py`.
2. **Oracle location (chosen).** `stone/tests/oracles/`. This is a protected path, so an
   implementer cannot change an oracle or its faults (K6).
3. **TanStack Oracles (chosen, D119).** Opt-in. Pinned to `@tanstack/oracles` 0.0.1 in the Claude
   Code adapter. No profile requires it. The owner first chose a required tool, then opt-in.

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
4. Eval: measure caught faults for the oracle against the unit tests (the D118 eval plan).
5. Adapter: a vendor oracle tool, if one is wanted, goes in `framework/adapters/` only (P12).

## Out of scope

- A gate that requires an oracle (D118 non-goal).
- An oracle tool in the core.
- JavaScript or TypeScript oracles (no such module in this repo yet).

## Risks

- A wrong model passes the oracle. The fault check catches only the faults that someone planted.
- A reference model grows into a second implementation. Keep each model under about 30 lines.

## Done when

`stone check`, `stone check-oracles`, and the unit tests pass. The D118 eval result is in
`evals/results/` or in the PR.
