# Plan: configurable roles and approvals

Status: parts 1 and 2 done. Decision D138. A repo can document each role and set who passes each step.

## Owner choices (2026-12-08)

1. An agent may pass a protected-path change, G4 for a low-risk PR, G2, and waivers.
2. For a protected path, an agent commits with `Role: maintainer` and `Actor: agent`. A code owner rule makes a
   person review the PR on the host.
3. The K6 limit for each role is opt-in (`approvals.enforce: strict`), so the release stays minor.

## Floor that no config can lower

G3 stays checks only. G5 stays human for a destructive action (P9). An approver is never the role or the session
that made the work. The implementer never changes tests, checks, or CI (P2). A K6 waiver stays with a person.

## Parts

1. The keys `roles` and `approvals`, their checks, and the rules file sections. The default output does not change.
2. K6 with `approvals.enforce: strict`. With `protected_paths: agent`, `stone check` needs a CODEOWNERS rule for each protected path. Render does not write the file, because CODEOWNERS cannot use the `[ ]` ranges of the instruction globs.
3. `stone approval <step>`: it tests the evidence of a step.

## Risks

- A trailer is a claim. K6 passes any role value except `implementer`.
