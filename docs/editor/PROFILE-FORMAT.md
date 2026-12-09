# Profile format for `stone editor`

Status: proposed. The format below matches the 10 profiles in
[framework/profiles/README.md](../../framework/profiles/README.md) today. The comment syntax in section 4 is new.

Related: [DESIGN.md](DESIGN.md), [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md).

## 1. Scope

A profile file is one Markdown file with a YAML frontmatter block and named body sections.
The converter reads each profile file. It does not read `README.md` or `_template.md`.

## 2. Frontmatter

The frontmatter sits between two `---` lines at the top of the file. It has these keys.

| Key | Type | Allowed values |
| --- | --- | --- |
| `id` | string | Kebab-case. Equals the file name. |
| `name` | string | A short title. |
| `version` | string | Semantic version of the profile. |
| `purpose` | string | One sentence. |
| `triggers` | list | `command`, `label:<name>`, `schedule:<cron>`, or `ci:<event>`. |
| `stages` | list | `intake`, `shape`, `plan`, `build`, `test`, `verify`, `review`, `deliver`, `learn`. |
| `roles` | list | `shaper`, `planner`, `implementer`, `tester`, `reviewer`, `investigator`. |
| `plan_form` | string | `plan-artifact`, `decision-log`, or `none`. |
| `mode` | string | `agent-centric`, `hybrid`, or `human-centric`. |
| `gates` | map | Keys `G1` to `G5`. Values depend on the gate (see the table below). |
| `checks` | list | Check IDs `K1` to `K25`. |
| `limits` | map | Optional. `pr_changed_lines` is an integer. |
| `outputs` | list | `pr`, `plan`, `report`, or `labels`. |

Gate values:

| Gate | Allowed values |
| --- | --- |
| G1 | `human`, `check`, `skip` |
| G2 | `human`, `skip` |
| G3 | `required`, `skip` |
| G4 | `human`, `skip` |
| G5 | `always`, `if-needed` |

The converter fails on an unknown key. It also fails on a missing required key.
The `roles` list in `_template.md` omits `investigator`. The profiles use it. The schema must allow it.

## 3. Body sections

The body has these sections. Use the same heading names in each profile.

| Heading | Content | Used by the graph |
| --- | --- | --- |
| `## Use when` | A list of conditions. | No |
| `## Do not use when` | A list of conditions. Each item names another profile. | No |
| `## Flow` | A numbered list of steps. | Yes. Each step becomes a node or an edge. |
| `## Exit criteria` | A list of conditions. | Shown in the node detail. |
| `## Failure handling` | A table with the columns Failure and Action. | Yes. Used for loop edges. |
| `## Evidence` | Dossier IDs. | No |

## 4. Comments for the graph

The graph needs stable IDs and some edge data. Add an HTML comment on its own line above a
numbered step. The comment applies to the next step. The renderer hides it.

```text
<!-- editor: node=<id> [role=<role>] [kind=<kind>] -->
<!-- editor: edge to=<id> when="<condition>" [max-loops=<n>] -->
```

| Key | Rule |
| --- | --- |
| `node` | Required on each step that the graph shows. Unique in the profile. Lowercase kebab-case. |
| `role` | Optional. A value from the `roles` list. Sets the agent node type. |
| `kind` | Optional. `agent`, `check`, or `approval`. The default is `agent`. |
| `edge to` | Adds an edge from this step to the node named by `to`. |
| `when` | The condition on the edge. Required with `edge`. Quote it. |
| `max-loops` | Optional. The integer limit on the loop. |

Each `to` value must match a `node` value in the same file. The converter fails otherwise. It
reports the line of the comment.

## 5. Error reporting

The converter prints one line for each error:

```text
framework/profiles/<file>.md:<line>: <message>
```

The message names the key, the value, or the comment that breaks the rule. The converter exits
with a non-zero status. CI shows the same lines.

## 6. Annotated example

This excerpt uses the frontmatter of [single-ticket.md](../../framework/profiles/single-ticket.md).
The lines marked `# comment` are notes for this document. They are not in the file.

```yaml
---
id: single-ticket                 # kebab-case, equals the file name
name: Single ticket
version: 0.2.0
purpose: Deliver one small, clear change as one PR.
triggers: [command, label:agent-ready]
stages: [intake, shape, build, test, verify, review, deliver, learn]
roles: [shaper, implementer, tester, reviewer]
plan_form: decision-log           # one of three values
mode: agent-centric
gates:
  G1: check                       # human, check, or skip
  G2: skip
  G3: required
  G4: human
  G5: if-needed
checks: [K1, K2, K3, K6, K7, K9, K13, K14, K17, K18, K20, K21, K22, K23, K24, K25]
limits:
  pr_changed_lines: 600
outputs: [pr]
---
```

The Flow section of the same profile contains this step. The comments add the graph data.

```markdown
<!-- editor: node=check-g3 kind=check -->
7. Run the checks (G3). If a check fails, send the output to the implementer. Stop after 3 loops.
<!-- editor: edge to=implement when="a check fails" max-loops=3 -->
```

The `to` value `implement` needs a step with `node=implement` in the same file. The converter
checks this.

## 7. Open points

The comment syntax and the key names are not final. See the questions on the format in
[OPEN-QUESTIONS.md](OPEN-QUESTIONS.md).
