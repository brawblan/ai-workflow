# Use the code index

Use this guide to decide whether to keep the code index, turn it off, or use another indexer. The
default index is CodeGraph (D135), a local index of the symbols and calls in a repo. An agent asks
the index where a symbol is, who calls it, and what a change affects, and reads fewer files.

| | |
| --- | --- |
| Default | On. `stone render` adds the rule, the permission, the build hook, and the telemetry `env` (D111, D135). |
| Opt out | `code_index: none` in `.cornerstone/config.yaml` |
| Another indexer | `code_index` with `command`, `rule`, and `build` |
| Install | Render does not install `codegraph`. Install it yourself. |
| Reference | [CodeGraph](https://github.com/colbymchenry/codegraph) |

## Result first

- The eval `guidance.index` ran CodeGraph 1.6.7 on 2026-12-12 (D135). It used `claude-sonnet-5-5`,
  k = 3, 12 tasks on two fixture repos (228 and 624 files), and 72 runs. The index did not lower
  the cost. The mean cost was 0.0944 USD with no rule and 0.1012 USD with the rule. The difference
  (+0.0069 USD) is within 2 standard errors. The rule added about 0.7 turns for each task. The
  outcome rate was 1.00 with the rule and 0.94 without it (2 failed runs of 36, which is within the
  noise at k = 3). [Result file](../../evals/results/20261212-220935-guidance.index-claude-sonnet-5-5.md).
- The `rule` variant built the index in each run, so its cost counted one extra turn. A second
  eval (`guidance.index-prebuilt`) built the index before the run. Then the `rule` mean cost was
  0.0928 USD against 0.0944 USD with no index (difference -0.0016 USD, SE 0.0051). The extra turn
  was gone, and the cost was the same. A third run used 3 harder tasks: a call chain, the callers of
  a function, and the callees of a method (30 runs, k = 5). The cost was 0.1029 USD with the rule
  and 0.1064 USD without it (difference -0.0036 USD, SE 0.0060). The outcome rate was 1.00 in both
  variants.
  [Result file](../../evals/results/20261213-140107-guidance.index-prebuilt-claude-sonnet-5-5.md).
- A fourth run used a real private repo of about 1,100 files (TypeScript and Python) with its own
  `AGENTS.md`. It had 5 caller and import questions, k = 4, and 40 runs. The agent ran `codegraph` in
  0 of 20 runs with the rule, so the two variants behaved the same. The mean cost was 0.1103 USD
  with the rule and 0.1095 USD without it (SE 0.0053). The pass rate was 0.95 in both variants.
  The files of this run are not in the repo, because the repo is private.
- In 2 of 3 runs of one task (X1) with the pre-built index, the agent took the method from the
  index. It did not read the class name. It then said that it could not name the class. The sample
  is small. But a short index answer can replace a check.
- The tasks were small. Without the rule, the agent found the answer in 1 to 6 tool calls. The eval
  does not test a long session or a repo of 5000 files or more. Neither the cold start nor the pre-built index gave a saving.
- CodeGraph reports a mean cost saving of about 35 percent on 7 open-source repos. Its authors made
  that measure. It is not ours.
- The same authors report that its answers leave about 80 percent more context in the window at the
  end of a session. A long session in a small window can cost more.
- The former index, `stone-index`, had a cost saving inside the noise in the evals of D107 and D109
  (the section [Former index](#former-index-stone-index)).

## What the index does

`codegraph init` walks the repo, parses each file with tree-sitter, and writes the index to
`.codegraph/`. It covers 19 languages, and it follows calls, imports, and inheritance. Later syncs read
only the files that changed.

| Command | What it does |
| --- | --- |
| `codegraph init --yes --local-only` | Makes the index of the repo. `--local-only` keeps `.codegraph/` out of git. |
| `codegraph sync` | Updates the index with the changed files. The build hook runs it. |
| `codegraph explore "<question>"` | Prints the source of the symbols that answer the question, and the call paths between them. |
| `codegraph node <symbol or file>` | Prints one symbol with its callers, or a file with line numbers. |
| `codegraph callers <symbol>` and `codegraph callees <symbol>` | Print what calls a function, and what it calls. |
| `codegraph impact <symbol>` | Prints the code that a change of the symbol can affect. |
| `codegraph query <words>` | Searches the symbol names. |
| `codegraph status` | Prints the state of the index. |

## Install

CodeGraph is an npm package. It bundles its runtime, and npm gets the native package for your platform
(Linux, macOS, and Windows, x64 and arm64).

```sh
npm install --global @colbymchenry/codegraph@1.6.7
codegraph --version
npm audit signatures
```

Use an exact version. The package has one maintainer and releases often. Do not run the installer
(`codegraph install`, or `npx @colbymchenry/codegraph` with no command). It edits the agent config and
the instruction files, and the render manifest owns those entries. Render does the wiring that you
need.

Then, once in each repo:

```sh
codegraph init --yes --local-only
```

If you skip this step, the rule tells the agent to run it. The build hook runs `codegraph sync`, which
fails with "not initialized" until the repo has an index. The hook does nothing if `codegraph` is not on
`PATH`.

## Telemetry

CodeGraph sends anonymous usage statistics unless you turn them off. For the default command, render adds
`CODEGRAPH_TELEMETRY=0` to the `env` of `.claude/settings.json`. Render does not set `DO_NOT_TRACK`,
because the harness reads it as "nonessential traffic off" and then refuses some sessions (D136). To
turn telemetry off in your own shell, run `codegraph telemetry off`.

## Opt out, or use another indexer

The key `code_index` in `.cornerstone/config.yaml` sets the index. Run `stone render` after you
change it. The next render removes the entries that it added before. Full rules:
[Code index](../../framework/customization.md#code-index-code_index).

Opt out. This adds no rule, no permission, no hook, and no `env`:

```yaml
code_index: none
```

Use another indexer. The `rule` has 1 to 3 lines, and its first line starts with the guard. The
`build` is optional:

```yaml
code_index:
  command: my-index
  rule: |
    - If `my-index` is on PATH, ask it before you search or read code.
    - Use `my-index query "<words>"`.
  build: my-index update .
```

## Limits

| Limit | What it means |
| --- | --- |
| No saving measured | The eval of 2026-12-12 found no cost saving on small fixture repos (D135). The claim of the authors of CodeGraph is untested on a large repo, a long session, or a real repo. |
| One maintainer | The package has one maintainer on npm. Pin the version, and check a new one before you upgrade. |
| Context stays in the window | One dense answer replaces many small ones. A long session can end with more context. |
| The first sync needs `init` | The hook runs `codegraph sync`. Run `codegraph init --yes --local-only` once in each repo. |
| CI roles | The CI roles have no `codegraph` installed, so the rule does nothing there. |

## Former index (stone-index)

Before D135, the default was `stone-index`, a Rust index of this repo (D104 to D111). It read 8
languages and had no call graph. It is gone from this repo. The tags up to `v1.8.0` have its source
and its release files, and a custom `code_index` can still run it. Its eval results:

| Eval | Variant | Runs | Mean cost (SE) | Mean output tokens | Pass rate | Source |
| --- | --- | --- | --- | --- | --- | --- |
| 8 small scenarios, 224 source files | `none` | 24 | 0.04369 (not in the record) | 238.5 | 24 of 24 | D107 |
| | `rule` | 24 | 0.04307 (not in the record) | 186.9 | 24 of 24 | D107 |
| 12 scenarios (X1 to X8 on shop, M1 to M4 on market, 624 files) | `none` | 36 | 0.05273 (0.00351) | 463.1 | 36 of 36 | D109 |
| | `rule` | 36 | 0.05215 (0.00286) | 400.7 | 36 of 36 | D109 |

- The saving was inside the noise: under 1 SE in D107, and 0.13 SE in D109.
- On one large multi-file task (M3, 3 trials, no SE in the record) the rule cost 11 percent less.
- The fixtures were synthetic, and each trial used one model.

## Sources

| Source | What it holds |
| --- | --- |
| D135 in the [decision log](../../framework/README.md#decisions) | The choice of CodeGraph and its risks |
| D104 to D111 in the [decision log](../../framework/README.md#decisions) | The former index and its eval results |
| [CodeGraph](https://github.com/colbymchenry/codegraph) | Commands and install |
| [Customization](../../framework/customization.md#code-index-code_index) | The `code_index` key |
