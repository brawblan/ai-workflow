# Plan: configurable roles and approvals

Status: part 1 in progress. Decision D138.

## Goal

A repo can document each role and set who passes each step. Steps that need a person today can move to
an agent, with evidence that a program can read.

## Owner choices (2026-12-08)

1. Steps that an agent may pass: a protected-path change, G4 for a low-risk PR, G2, and waivers.
2. Protected paths: an agent commits with `Role: maintainer` and `Actor: agent`. A code owner rule makes a person
   review the PR on the host.
3. The K6 limit for each role is opt-in (`approvals.enforce: strict`), so the release stays minor.

## What the code does today

- K6 fails `Role: implementer`, or no trailer, on a protected path. It passes any other role value.
- Nothing checks who wrote a trailer. G4, the host rules, and `docs/coordinator-rules.md` are the controls.
- `Role: maintainer` is not a framework role. Two commits on `main` use it.

## Floor that no config can lower

G3 stays checks only. G5 stays human for a destructive action (P9). An approver is never the role or the session
that made the work. The implementer never changes tests, checks, or CI (P2).

## Parts

1. Done in this part: the keys `roles` and `approvals`, and their checks in `stone check`.
   Also the roles table and the steps section of `docs/coordinator-rules.md`, and the docs.
   Default output does not change.
2. K6 with `approvals.enforce: strict`: each role may change only its path classes, and `Role: human` needs
   `Actor: human`. Render writes `.github/CODEOWNERS` for the protected paths (opt-in key).
   `stone check` fails if an agent may commit a protected path and the file has no rule for it.
3. `stone approval <step> --body <file> --base <ref>`: tests the evidence of a step and prints the result. The rules
   file tells a session to run it before it passes a step.

## Risks

- A trailer is a claim. `enforce: strict` makes a false `Role: human` contradict `Actor: agent`, but it does not
  stop a session that writes both falsely.
- GitHub does not let the author of a PR approve it. A repo where the person and the agent share an account cannot
  use the code owner review. Keep `protected_paths` at `human` there.
