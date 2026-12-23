# Gates

A gate stops the work until its approver passes it. The framework has a fixed set of gates. Each
profile selects gates from this set. A repo can add gates. To remove a gate, a repo records a
waiver with a reason.

| Gate | Name | Position | Approver | Passes when |
| --- | --- | --- | --- | --- |
| G1 | Ready | After Shape | human, or a check for low-risk profiles | The ticket meets the Definition of Ready. |
| G2 | Plan approved | After Plan | human | A human approves the plan artifact. |
| G3 | Checks pass | After Verify | checks only | All checks for the profile pass in CI. |
| G4 | Change approved | After Review | human, or an agent from 1.13.0 ([one yes](#one-yes)) | The approver accepts the PR after the agent review. |
| G5 | Release approved | Before Deliver, or before any destructive action | human | A human approves the release or the action. |

## Rules

1. G3 is always on for each profile that changes code on a branch that can merge. No waiver can
   remove G3. With `adoption: opt-in`, G3 runs only for a marked PR (D58). Spike code never merges (check K16), so G3 does not apply to it. With
   `delivery: local`, G3 stays on, but a person runs it on a machine with `stone gate` (D56).
2. G5 is always on for each destructive action, in each profile. See P9.
3. A gate approver cannot be the role that made the work. An agent cannot approve G1, G2, G4, or G5.
   From `framework_version` 1.13.0, an agent passes G4 by default. See [one yes](#one-yes).
   There are two more exceptions. One is the [solo developer](modes.md#solo-developer) rule for G4. The other is a
   repo that sets `approvals.<step>.approver: agent` with the evidence of that step
   ([customization.md](customization.md#roles-and-approvals-roles-approvals)). G5 never has this exception.
4. A gate decision is recorded where the work is: a label, a PR review, or a CI status.
5. Before a human passes G2 or G4, the agent states its confidence and the open risks (P11).
6. The [mode](modes.md) does not change the gates. Only the profile and recorded waivers change them.
7. A specialist review with `blocks: true` and a high finding stops G4 until a human decides (D59).
   Check K20 enforces this in G3 (D66).

## One yes

The person says yes once, to what the agent builds ([D162](README.md#decisions)). That yes is G1, or
G2 for a profile that has G2. From `framework_version` 1.13.0:

- An agent passes G4. The checks of the PR pass, and a reviewer in a fresh session has no finding of
  severity high. A `human` value for G4 in a profile means that the gate exists. The repo config names
  its approver.
- An agent commits a change to a protected path, and writes a waiver.
- A new oracle needs no yes. An edit or a delete of an oracle needs the yes of the person.
- G5 stays with a person. One yes covers one release, with its merge, tag, and upgrade.

To get a gate back, set `approvals.<step>.approver: human` in the repo config
([customization.md](customization.md#roles-and-approvals-roles-approvals)).

## Gate selection by profile

| Profile | G1 | G2 | G3 | G4 | G5 |
| --- | --- | --- | --- | --- | --- |
| [full-project](profiles/full-project.md) | human | human | yes | human | always |
| [app-slice](profiles/app-slice.md) | human | human | yes | human | if needed |
| [single-ticket](profiles/single-ticket.md) | check | — | yes | human | if needed |
| [bug-triage](profiles/bug-triage.md) | — | — | — | human (label decisions) | if needed |
| [debugging](profiles/debugging.md) | check | — | yes | human | if needed |
| [code-audit](profiles/code-audit.md) | human (scope) | — | — | human (which findings become tickets) | if needed |
| [refactor-migration](profiles/refactor-migration.md) | human | human | yes | human | if needed |
| [dependency-upgrade](profiles/dependency-upgrade.md) | — | — | yes | human (a repo waiver MAY skip it for patch versions) | if needed |
| [adapter-refresh](profiles/adapter-refresh.md) | — | — | yes | human | if needed |
| [spike](profiles/spike.md) | human (question and time box) | — | — | human (reads findings) | if needed |

"If needed" means: G5 applies when the work includes a release or a destructive action. G5 is never
skipped (rule 2).

Profile frontmatter values: `human`, `check`, `skip`, `required` (G3), `always`, `if-needed` (G5).
