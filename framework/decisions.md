# Decisions

One row for each choice that a later reader can ask about. The log of 1.x has 164 decisions. It is an
[archive](../docs/archive/decisions-1.x.md), and it is not current.

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-23 | Cornerstone 2.0.0 is a rebuild from the core, for one owner. It keeps oracles, one yes, one check, a review in a fresh session, and help to shape the work. | An audit found that most failed checks caught labels, headings, and sentence length. The Cornerstone workflows used about half of the GitHub-hosted CI minutes. |
| 2026-12-23 | An oracle is a test in the test tool of the repo. `stone` guards the oracle and does not run it. | The 1.x runner read only Python files. Each app repo already has a test tool. |
| 2026-12-23 | A yes for an oracle is the commit trailer `Oracle-change`. | The check needs no GitHub access, and an edit of the PR text starts no run. |
| 2026-12-23 | The CI job runs `stone verify`, the same command as on your computer. | A pass on your computer is then a pass in CI, so CI finds few failures. |
| 2026-12-23 | The hosts are Claude Code and OpenCode only. | The owner uses these two. |
| 2026-12-23 | A role file names a model alias, or no model. | A model version in a file is old after each model release. |
| 2026-12-23 | The writing rules are a skill. No check tests them. | The check failed many PRs for sentence length, and it caught no defect. |
| 2026-12-23 | The evals, the skill packs, the code index, and `stone run` are removed. | They cost more to keep than they gave. The [last version with them](https://github.com/brawblan/ai-workflow/tree/v1.14.0) stays. |
| 2026-12-23 | The skill that builds and merges is `deliver`, not `ship`. | Claude Code reserves `ship` for its own command, so the skill did not load. The setting that turns that command off is needed on each computer, and it also removes `/steward`. |
| 2026-12-23 | A pass of `stone verify` counts for its commit for four hours, on the same computer. | The skill ran the check, and then the push ran it again on the same commit. In one repo that is 3.5 minutes for each push. The limit is there because a check can depend on something outside the commit. |
| 2026-12-23 | Slow tests are in `slow_checks`, with the paths that need them. | Each repo left its browser and database tests out of the one check, and CI found those failures. To run them for each change costs 2 to 4 minutes. |
| 2026-12-23 | The reviewer asks what happens if an outside call or a saved state is slow, fails, runs twice, or arrives late. | A test on five old changes with known defects of this kind, 14 reviews in total: with the question the reviewer found 10 of 12, and without it 5 of 12. The same question in `shape` is not tested. |
| 2026-12-24 | The oracles of this repo run the real commands in a temp repo, and use no helper from outside `stone/tests/oracles/`. | A change to a shared helper could weaken an oracle with no yes of the owner. |
| 2026-12-24 | No mutation run in the check of this repo. | A hand run caught 600 of 667 changes to `stone`. A run on each push costs more CI minutes than the gaps that it finds. |
| 2026-12-24 | The pre-push hook refuses a commit that is not checked out, and does not check it. | A check of another commit needs a second worktree path in `stone verify`, and cannot work with `clean_worktree: false`. To check out the branch costs one command. |
| 2026-12-24 | The person approves the expected results of an oracle, not only its name. The builder can write the tests. The shape says if the `tester` role runs, and each repo has the role. | One session writes the code, the tests, and each new oracle, so it can repeat its own mistake. In [a study of 5,000 runs](https://arxiv.org/abs/2602.07900), tests that the agent wrote did not change how many tasks it solved. |
| 2026-12-24 | The oracle guard also stops a changed or dropped check command, `testing: none`, and a removed strategy row. | A branch could weaken its own check with no yes. |
| 2026-12-24 | The reviewer gets only the text that the person approved. It looks for code that only passes the tests, for a test that changed after the code, and for new dependencies, workflows, and instruction files. | In a [preprint](https://arxiv.org/abs/2603.12123), a fresh session did better than a second look in the same session, but not clearly better than one look (weak evidence). With a visible oracle, agents can [pass it and not build the product](https://arxiv.org/abs/2606.28430). |
| 2026-12-24 | No tester for each change, and no second model as a required reviewer. | The first doubles the sessions. For the second the evidence is mixed: a [top second model did not clearly beat a fresh session of the same model](https://arxiv.org/abs/2610.01471). |
| 2026-12-24 | The stricter oracle guard and the `tester` role in each repo ship as 2.2.0, not 3.0.0. | Only the owner uses Cornerstone now, and no config must change. [Releases](versioning.md) has the rule. |
