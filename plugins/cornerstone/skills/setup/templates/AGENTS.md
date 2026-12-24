# Agent guide

<One or two sentences: what this project is, and who uses it.>

## Repo map

| Path | What it is |
| --- | --- |
| `<path>` | <what an agent cannot see from the name> |

## Workflow

- Agree with the person on what to build (the `shape` skill). After their one yes, build it, check it, get a review in a
  fresh session, open the PR, and merge it (the `deliver` skill).
- Ask again only before a release or a destructive action, when what you build or an approved result must change, or
  before you edit or delete an existing oracle, check command, or testing strategy row.
- Run `stone verify` before each push. CI runs the same check.
- Branch from `<integration branch>`, and open each PR into it.

## Rules

- <A rule that a reader of the code cannot know.>
