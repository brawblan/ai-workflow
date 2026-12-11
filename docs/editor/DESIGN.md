# Design: `stone editor`

Status: proposed. No code is in this change.

Related: [PROFILE-FORMAT.md](PROFILE-FORMAT.md), [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md), [PLAN.md](PLAN.md).

## Summary

`stone editor` shows each Cornerstone profile as a graph. Version 1 is read-only. The editor uses
the React SDK of Workflow Builder (`@workflowbuilder/sdk`, Apache 2.0) for the canvas, the editor
UI, and the run view. It ships as part of `stone`.

## Decisions

| Decision | Reason |
| --- | --- |
| Cornerstone is the base. Workflow Builder gives the UI only. | Cornerstone owns the workflow model, the gates, and the checks. |
| Workflow Builder's Temporal, backend, and worker are not used. | Cornerstone runs the work. The editor does not run it. |
| Profiles are the source of truth. | One definition avoids drift between the editor and the framework. |
| Profiles are structured Markdown. Generated YAML is checked in. | People read Markdown. Tools read YAML. CI catches a stale YAML file. |
| Version 1 is read-only. | The graph view shows the value before any write path exists. |
| Workflow Builder is pinned to an exact version. The built bundle is vendored. | `stone editor` works offline. Updates need a reviewed change. |
| Non-goals for version 1: Temporal, a backend, a worker, run from the UI, multi-user access. | Each one adds a service that the framework does not need yet. |

## Pipeline

```mermaid
flowchart LR
  A["Profile Markdown<br/>framework/profiles/*.md"] --> B["Parse and validate"]
  B -->|"fail: file and line"| X["Stop"]
  B -->|"pass"| C["Generated YAML<br/>checked in"]
  C --> D["Graph model"]
  D --> E["Read-only canvas<br/>version 1"]
  E -.-> F["Edit in canvas<br/>phase 3"]
  F -.-> G["Write Markdown on a branch"]
  G -.-> H["stone render"]
  H -.-> I["gh pr create"]
```

Steps for version 1:

1. The parser reads the YAML frontmatter, the body sections, and the HTML comments of each profile.
2. The validator checks the schema. It fails on an unknown key or a missing field.
3. The validator names the file and the line of each error.
4. The script writes the YAML for each profile.
5. CI runs steps 1 to 4 and fails on any diff from the checked-in YAML.
6. The editor loads the YAML and draws one graph for each profile.

The format of the Markdown and the comments is in [PROFILE-FORMAT.md](PROFILE-FORMAT.md).

## Node mapping

| Framework element | Graph node | Source in the profile | Behavior in the graph |
| --- | --- | --- | --- |
| Role: shaper, planner, implementer, tester, reviewer, investigator | Agent node | Flow step, with a `role` comment | Runs the Claude Code adapter in a fresh session. Roles are actor-neutral (see [modes.md](../../framework/modes.md)). The node shows the driver from the mode. |
| Gate G1 (Ready) | Approval node, or check node | `gates: G1` | A check when the value is `check`. A human approval when the value is `human`. |
| Gate G2 (Plan approved) | Approval node | `gates: G2` | Human approval. |
| Gate G3 (Checks pass) | Check group | `gates: G3` | Runs the checks in the `checks` list. |
| Gate G4 (Change approved) | Approval node | `gates: G4` | Human approval after review. |
| Gate G5 (Release approved) | Approval node | `gates: G5` | Human approval before deliver. |
| Check K1 to K25 | Check node | `checks` list | Runs the same command that CI runs. |
| Failure path "verify fails, then build" | Conditional edge | Flow step, or a comment | Returns to the build node. The loop limit is a label on the edge. |
| Stage | Lane | `stages` list | Groups the nodes. |
| Output: pr, plan, report, labels | Terminal node | `outputs` list | Shows the artifact the profile makes. |

## Pinning and vendoring

1. Pin `@workflowbuilder/sdk` to one exact version. Do not use a range.
2. Build the bundle once. Commit the built files under the vendor folder.
3. `stone editor` serves the vendored files. It makes no network call.
4. Renovate or Dependabot opens an update PR for the pin.
5. Each update PR must pass the golden-file tests for all 10 profiles.
6. A human reviews the update PR. The owner merges it.

This repo has no Renovate or Dependabot config today. Phase 2 adds one.

## Risks

| Risk | Effect | Response |
| --- | --- | --- |
| The Node toolchain is new to `stone`. | `stone` is Python with PyYAML only today. A Node build adds a second toolchain. | Confirm the build in CI before phase 2. Keep the Node code in one folder. |
| The SDK does not match the stated license or runtime. | The vendored bundle may not fit the project rules. | Check the license and the package before any build. See [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md). |
| The Markdown and the YAML drift apart. | The graph shows a flow that the profile does not have. | CI regenerates the YAML and fails on a diff. |
| The cost of agent nodes is unclear. | The cost model may be wrong. | Resolve question 4 before phase 2. |

## Non-goals (version 1)

- Temporal, or any workflow engine.
- A backend service.
- A worker that runs the workflow.
- Running a profile from the editor.
- Multi-user access, or shared sessions.
- Editing profiles. Phase 3 adds this.
