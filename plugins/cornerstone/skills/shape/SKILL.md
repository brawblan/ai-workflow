---
name: shape
description: "Turn a request into a goal, acceptance criteria, and an oracle, then get one yes from the person. Use before you build a feature, a fix, or a refactor, when a request is vague or has more than one good reading, or when asked to plan, scope, or shape work."
---

# Shape

Agree with the person on what to build. After their one yes, the `deliver` skill builds and merges it with no more
questions. Write no code in this step.

If the diff fits in one sentence and has one reading, do not shape it. Go to `deliver`.

## 1. Read first

Read the request, `AGENTS.md`, the code that the change touches, and `docs/testing-strategy.md` if the repo has one.
Find the patterns and helpers to use again. Do not ask what the repo already says.

## 2. Ask 1 to 3 questions

Ask only what changes the work. Give 2 to 4 options for each question, and mark one as recommended. Good questions
are about the result that the person wants, what must never break, and what to leave out.

For each outside call and each saved state in the work, find what must happen if it is slow, fails, runs twice, or
arrives late. A failure must show as a failure, and not as empty or zero. Make each answer that matters a criterion.

## 3. Write the shape

Keep it to one screen. For work of more than one session, write it to `docs/plans/<slug>.md`. Else keep it in the
conversation, and copy it into the PR body.

```markdown
Goal: <the problem, and what is different for the user after the change>
Acceptance criteria:
1. <a result that a test can check>
Oracle: <where it is, and 3 to 5 inputs with their expected results, or the rule>
Tester: <yes or no, and why>
Approach: <the files to change, and the choice that matters>
Not included: <what this change does not do>
Risks: <what can go wrong, and how you find out>
```

**The oracle** says what correct means, apart from the code. Pick the strongest one that fits:

| Kind | Use it when |
| --- | --- |
| Known answers | A person, a standard, or a trusted source gives the right result for some inputs |
| Old behavior | A rewrite must give the same result as the code that it replaces |
| A rule for all inputs | You can state a rule, for example "an export keeps each row one time" |
| A simple second version | A slow, clear version gives the right answer for small inputs |
| A user journey | The value is in the steps that a person does on the screen |

**Show real values.** The person approves the answers, not the name of a test. Give 3 to 5 inputs with their expected
results, with at least one edge case. For a rule, give the rule in one sentence and one example. Take each result from
the request, the person, or a trusted source, and not from the code that you plan. If you do not know a result, ask.

**The tester** writes tests from the criteria in a session that did not write the code. Say yes for money, data loss,
security, or a migration. Else say no. The person can change the answer.

Put a new oracle in an oracle folder of the repo (the `oracles` key, or `tests/oracles/`). Write it in the test tool of
the repo, and make sure that the `check` command or an entry of `slow_checks` runs it. If the behavior must never break, add a row for it to
`docs/testing-strategy.md`.

## 4. Get the one yes

Show the shape, and ask for one yes. The yes covers the expected results. If the work changes or deletes an existing
oracle, a check command, or a row of the testing strategy, say so, and say what is no longer proven. The yes must cover
it by name.

After the yes, use the `deliver` skill. Ask again only if what you build must change, or an approved result must change.
