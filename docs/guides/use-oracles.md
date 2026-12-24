# Use oracles

An oracle says what correct means, apart from the code. A test that an agent wrote from its own code can repeat the
mistake of that code. An oracle cannot, because its answer comes from another source.

## Pick one

| Kind | Example |
| --- | --- |
| Known answers | A tax table from the government gives the right tax for 20 incomes |
| Old behavior | The new export gives the same file as the old export for 50 saved orders |
| A rule for all inputs | Each paid order is in the export one time |
| A simple second version | A slow search and the fast search give the same result for small inputs |
| A user journey | A guest books a seat on a phone and gets the email |

Write one for each behavior that must never break. Ten good oracles are better than hundreds of small tests.

## Add one

1. Agree with the person on the oracle and its expected results. The `shape` skill shows 3 to 5 examples.
2. Write it in the test tool of your repo, in a folder of the `oracles` key. The default is `tests/oracles/`.
3. Make sure that the `check` command runs that folder, or an entry of `slow_checks` that has the folder and the code in
   its paths. `stone` guards the oracle, but it does not run it.
4. Break the code on purpose, and see the oracle fail. Then undo it.
5. Add a row to `docs/testing-strategy.md`, so that nobody can lose the test. The `test-strategy` skill writes that file.

A new oracle needs no yes.

## Change one

If a branch edits, moves, or deletes an existing oracle, `stone verify` fails with the path. There are two ways to pass:

- Put the oracle back. This is right when the code is wrong.
- Get the yes of the person. Say which behavior is no longer proven. Then record the yes in a commit of the branch:

  ```text
  Oracle-change: tests/oracles/tax.spec.ts The owner said "use the 2027 table" on 2027-01-04.
  ```

An agent must never write this line without the yes. The guard cannot prove who wrote it, so the reviewer looks for it.

The same line, with the path of the file, records a yes for the other changes that the guard stops: a changed or dropped
check command in `.cornerstone/config.yaml`, `testing: none`, or a removed row of `docs/testing-strategy.md`.
