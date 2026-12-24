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
- Read the issues and the docs for what the program must do.

## 2. Ask the person

Ask 1 to 3 questions about what must never break. Give 2 to 4 options for each, and mark one as
recommended. Do not ask what the repo already says.

## 3. Write the strategy

Write `docs/testing-strategy.md`. If it exists, change it, and keep its `approved` date.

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

A program reads this file, so keep this form:

- List only the behaviors that must be proven, usually 5 to 15. A person reads each row.
- An ID is `<capability>.R<n>`. The capability has lower case letters, digits, and `-`. Do not use an ID again.
- A row has one test type: `unit`, `end-to-end`, `property`, `differential`, or `eval`.
- Under `Skipped test types`, give one row and a reason for each of `end-to-end`, `property`,
  `differential`, and `mutation` that the project does not use.

## 4. Get one yes

Show the strategy to the person and ask for a yes. After the yes, set `approved:` to the date
(`YYYY-MM-DD`). Never set it without the yes. A project needs this yes one time. After the date is
set, `stone verify` fails a change that leaves a row with no test (K27).

A later change needs no new yes. Add a line under `## Changes` with the date, the change, and the
reason. Do not remove or loosen a row to make a test or a check pass. Ask the person. `stone verify` fails a
change that removes a row, unless a commit has `Oracle-change: docs/testing-strategy.md <their words>`.

## 5. Write the tests first

- Write one test or more for each row, under the test folders of the repo (`paths.tests`).
- Put the ID in the test name, in lower case, with `_` for `.` and `-`. For `user-export.R1`, write
  `test_user_export_r1_keeps_each_row` in Python, or `it("user_export_r1: keeps each row")` in
  TypeScript. Write a Markdown or YAML check as a test of the test runner, so that it has a name.
- If a row covers money, data loss, security, or a migration, start the `tester` role in a fresh
  session. Give it the strategy file as its ticket. There is no diff yet.
- Run the tests, and show the result of each one.
- For a new feature, add a row for each new behavior that must be proven.
- **A behavior that does not exist yet:** its test must fail. To merge the test before the code,
  mark it as an expected failure that turns red when it passes. Examples are
  `unittest.expectedFailure`, `pytest.mark.xfail(strict=True)`, and `test.fails` in Vitest. Remove
  the mark in the PR that adds the code.
- **A behavior that exists:** its test passes at once. Prove that it can fail. Break the code for a
  moment, see the test fail, and put the code back.
- Do not weaken a test to make it pass.
- Put the few tests that define what correct means in an oracle folder of the repo (the `oracles` key, or
  `tests/oracles/`). `stone verify` then fails a change to one of them without a recorded yes of the person.

## 6. Write the verify skill

Write `verify/SKILL.md` in the skills folder of the repo, for example `.claude/skills/verify/`. If
the repo has one, change it and keep what works. It says how to check a change by real use of the program:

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

Follow the commit rules of the repo. Then use the `deliver` skill.
