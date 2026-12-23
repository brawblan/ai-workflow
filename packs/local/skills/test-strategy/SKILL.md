---
name: test-strategy
description: Plans and builds the test suite of one project. Writes docs/testing-strategy.md, gets one yes from the person, writes the failing tests first, and writes the verify skill of the project. Use when a project has no testing strategy, when the person asks for a test strategy, a test plan, or a test suite, or before the first feature of a new project.
---

# Test strategy

Build the suite from this project, not from a template. Read
[references/principles.md](references/principles.md) first.

## 1. Read the project

- Find the languages, the test runner, the test folders, and the CI steps.
- Run the tests that exist. Write down what fails and what is slow.
- Find how a person runs the program: the commands, the test data, and the services.
- Read the tickets, the specs, and the docs for what the program must do.

## 2. Ask the person

Ask 1 to 3 questions about what must never break. Give 2 to 4 options for each, and mark one as
recommended. Do not ask what the repo already says.

## 3. Write the strategy

Write `docs/testing-strategy.md`:

```markdown
---
approved:
---
# Testing strategy

## Required behavior

| ID | Behavior | Test type |
| --- | --- | --- |
| export.R1 | An exported file has each row of the table one time. | property |

## Skipped test types

| Test type | Reason |
| --- | --- |
| mutation | The repo has no mutation tool for its language. |
```

- List only the behaviors that must be proven, usually 5 to 15. A person reads each row.
- An ID is `<capability>.R<n>`. If a spec already has an ID for the behavior, use it. Do not use an
  ID again.
- Give each test type that you do not use a row under `Skipped test types`, with its reason.

## 4. Get one yes

Show the strategy to the person and ask for a yes. After the yes, set `approved:` to the date
(`YYYY-MM-DD`). Never set it without the yes. A project needs this yes one time. A later change
needs no new yes, but it gives its reason in the file.

## 5. Write the tests first

- Write one test or more for each row. Put the ID in the test name, for example `test_export_r1`.
- If the repo has a tester role, start it in a fresh session to write the tests.
- Run the tests. Show which tests fail and why. A new behavior fails before its code exists.
- Do not weaken a test to make it pass.

## 6. Write the verify skill

Write `verify/SKILL.md` in the skills folder of the repo, for example `.claude/skills/verify/`. It
says how to check a change by real use of the program:

- The exact commands to install, to start, and to load test data.
- The steps work from a fresh clone, with no screen, and with test data only.
- For each change: use the changed part, try one thing that must fail, and show the output.

Follow the skill one time in a fresh clone. Fix each step that does not work.

## Tools by language

Use the tools that the repo has. If it has none, these are the usual choices.

| Language | Tests | Property tests | Mutation |
| --- | --- | --- | --- |
| Python | pytest or unittest | Hypothesis | mutmut |
| TypeScript | Vitest | fast-check | Stryker |
| Markdown and YAML | schema, link, and front matter checks | — | — |

## Commit

Follow the commit rules of the repo. Test folders and harness folders are often protected paths.
