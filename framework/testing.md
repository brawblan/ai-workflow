# Testing

Cornerstone holds an opinion about tests. It does not ship a test template. An agent uses the
opinion to build the suite of each project ([D163](README.md#decisions)).

## Parts

| Part | Where | What it does |
| --- | --- | --- |
| Principles | [principles.md](../packs/local/skills/test-strategy/references/principles.md) | Says why, and names the anti-patterns |
| Skill `test-strategy` | [SKILL.md](../packs/local/skills/test-strategy/SKILL.md) | Writes the strategy, the first tests, and the `verify` skill of the project |
| Reviewer role | `stone render` | Asks in a fresh session if the tests would catch the bug |

`stone render` copies the skill with the other [packs](../packs/README.md), in an adapter that has a
skills folder. The key `packs` turns it off. An adapter with no skills folder gets the reviewer lines
only.

## Flow

```mermaid
flowchart LR
  R[Read the project] --> S[Write the strategy] --> Y{One yes} --> T[Write failing tests] --> V[Write the verify skill]
```

The person says yes to the strategy one time for each project.

## Evidence

Dossier B3, B10, B13, B14, B16, and B17.
