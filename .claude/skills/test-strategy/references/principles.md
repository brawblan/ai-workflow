# Testing principles

## Rules

1. **Test first.** Write the test for a new behavior before the code, and see it fail. A test that
   never failed can pass for the wrong reason.
2. **The person fixes the answers.** The person approves the expected results before the code. The session that
   builds can then write the tests. For money, data loss, security, or a migration, the `tester` role also writes
   tests, in a session that did not write the code. Tests from the author alone show only that the code agrees with
   that reading of the task.
3. **Few tests from outside.** Prefer a small set of end-to-end, property, and differential tests.
   They are harder to fool than unit tests. A person can read all of them.
4. **Technique by what you can state.** One example: unit test. A rule for all inputs: property
   test. An input format: fuzz test. Old code and new code: differential test.
5. **Mutation score, not coverage.** Coverage shows that a line ran. A mutant that survives shows
   that no test checks the line.
6. **Real use.** Run the program the way a user does. Unit tests alone do not show that it works.

## Anti-patterns

| Pattern | Sign | Do this |
| --- | --- | --- |
| Weakened test | An assertion is removed, made looser, or skipped | Fix the code, or ask the person to change the behavior |
| Mirrored test | The expected value comes from the code under test | Take the value from the spec or the ticket |
| Coverage gaming | The test runs code and checks nothing | Check a result that the user sees |
| Flaky test | It passes and fails with no change | Find the cause. A retry hides it |
| One-run eval | A model step is judged on one trial | Run more trials, and set a pass rate |
| Mock of the thing under test | The test passes when the real code is wrong | Mock only what is outside the project |
