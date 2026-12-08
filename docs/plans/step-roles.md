# Plan: configurable roles and approvals

Status: part 1 in progress. Decision D138. A repo can document each role and set who passes each step.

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
2. K6 with `approvals.enforce: strict`, and a code owner file for the protected paths.
3. `stone approval <step>`: it tests the evidence of a step.

## Risks

- A trailer is a claim. K6 passes any role value except `implementer`.
- GitHub does not let the author of a PR approve it. If the person and the agent share one account, keep
  `protected_paths` at `human`.
