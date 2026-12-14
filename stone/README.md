# stone

The Cornerstone CLI. Version 0.9 has seven commands:

| Command | Does |
| --- | --- |
| `stone check` | Validates the framework: profile frontmatter, gate rules, check IDs, the gates table, and P12 (no vendor names in the core). It tests relative links in the Cornerstone files (see `--links` and D54). If `.cornerstone/config.yaml` exists, it validates it too. Check K18: if `constitution/personas.md` exists, it validates its format. It also tests each persona ID and job story ID in the plans. Each K18 finding is an error (D53). Check K19: if the repo has spec deltas or specs, it tests the deltas, the `apply_order` values, and the specs against a replay. Each K19 finding is an error (D53). P5: each component in an adapter component list and in `.cornerstone/manifest.yaml` must have an eval plan, and each manifest entry a `review_by` date (D43). Each manifest entry must also have an owner, and its `models_tested` must list the model of each of its result files in `evals/results/` (D50). |
| `stone check-writing` | Check K17. Tests human-facing Markdown against the measurable rules of the [writing standard](../framework/writing.md). |
| `stone check-evidence` | Check K14. Fails if a required section of a PR body is missing or empty: Evidence, Decision log, Review findings, or Confidence. |
| `stone approval <step> [--body-file FILE] [--pr NUMBER] [--base BRANCH]` | Tests the evidence of a step that the config lets an agent pass (g1, g2, g4, protected_paths, waivers). It prints `ok` or `FAIL` for each item and exits with 1 if one fails, or if the approver of the step is a person. `checks_pass` and `human_review` need `--pr` and `gh`. The other items read the PR body and the diff. It cannot test who wrote the reviewer report. |
| `stone verify [--base REF] [--log FILE] [--in-place]` | Runs the checks of the repo (`commands.all_checks`, or `verify.command`) in a clean worktree of `HEAD`, with `TZ=UTC` and Node 24. It runs a failed step once more, writes a log, and prints only the failing step and its last 40 lines. If every changed file is under `docs/`, it skips the unit suite and runs `stone check`, K17, and `stone check-rules`. Exit code 0 is pass, 1 is a failed step, and 2 is a run that could not start (D142). |
| `stone check-host [--root DIR] [--strict]` | Reads the git host with `gh api` and changes nothing. It tests the branch rules of `branches.main` and `branches.integration`: a rule applies, `checks` is a required status check, and a review is required. It also tests the two `v*` tag rulesets and the CODEOWNERS file. It prints the fix for each missing setting. A missing setting is a warning with exit code 0. With `--strict`, it is a failure with exit code 1. Exit code 2 is a run that could not start (D144). |
| `stone hook install [--force]` | Sets `core.hooksPath` to `.cornerstone/hooks`, so that the hook `pre-push` that render writes runs `stone verify` before each push. It stops if `core.hooksPath` names another folder. `--force` replaces it. It is safe to repeat (D142). |
| `stone deliver prepare [--branch NAME] [--rebase] [--base B]` | Fetches the base. Prints the branch, how far it is behind and ahead, the `git status` list, and the `Profile:` line for the PR body. `--branch` creates `feature/`, `fix/`, or `chore/` from `HEAD`. `--rebase` rebases on the base, and it refuses a pushed branch, a tracked change that is not committed, and a conflict (it aborts the rebase). Exit code 1: nothing to ship, or no rebase. `stone deliver wrap [PR]` prints `gh pr checks` and fast-forwards the local base branch with no `reset`. [D148](../framework/README.md#decisions) |
| `stone run <profile> <ticket> [--dry-run] [--from S] [--to S] [--task T] [--max-loops N] [--resume \| --restart] [--model ROLE=MODEL]` | Starts each headless role of a profile that has a `run` key, in order. `--dry-run` prints the steps and starts nothing. `--from` and `--to` take a role, a gate, or a stage. `expect` steps check that a test fails or passes. G3 runs after the build. A failure starts the fix role again, up to `--max-loops`. Only the runner sets `passes`. It pauses at a gate with exit code 3. `--resume` and `--restart` control an old run. `stone run-status <ticket>` prints the journal and the `passes` of each task. [D150](../framework/README.md#decisions), [D152](../framework/README.md#decisions), [D153](../framework/README.md#decisions), [D154](../framework/README.md#decisions), [D155](../framework/README.md#decisions) |
| `stone release prep <version> [--date D] [--dry-run]` | Writes the `released` date of the newest entry of `framework/upgrades.yaml`. It also writes the version of the repo in 4 files (the list is in `release.py`). It writes files. `--dry-run` lists them. `stone release notes <version> [--output FILE]` prints the entry as release notes. `stone release tag <version> [--run]` tests the tag rules and the merge commit, and prints the commands for the tag and the release. `--run` runs them after a question. `stone release verify <version>` tests the workflow runs, the release files, and the checksum (D143). |
| `stone pr-create --body-file FILE [gh pr create options]` | Runs K17, K14, and K7 on the PR body, the checks that CI runs. It calls `gh pr create` only if all three pass. `stone pr-edit <number> --body-file FILE` does the same for `gh pr edit`. `--dry-run` prints the `gh` command and calls nothing. |
| `stone upgrade [--to V] [--apply]` | Plans the move to a new version from `framework/upgrades.yaml`: new, renamed, and removed config keys, changed files, manual steps, and a render dry run. `--apply` sets `framework_version` and renders. It stops if a person must act first. See [Upgrade Cornerstone](../docs/guides/upgrade-cornerstone.md). |
| `stone spec apply <plan>` | Applies the spec delta of one plan (`<plans>/<plan>.spec.md`). It gives the delta the next `apply_order`, and writes the specs in `<specs>/`. It stops if a spec is not the same as a replay of the applied deltas. See [Specs](../framework/workflow-model.md#specs). |
| `stone spec sync` | After a merge of the base branch: gives the applied deltas the orders 1 to n, and writes the specs from a replay. It overwrites a spec that is not the same as the replay. |
| `stone eval <component-id>` | Runs the eval of one component, with the component and without it. It writes a result table to `evals/results/`. `stone render` reads these files and writes `models_tested` in the manifest (D50). `--model` can repeat, and `--summary ... --by model` prints a model matrix (see [Many models](../evals/README.md#many-models)). See [Eval design](../framework/lifecycle.md#eval-design). |
| `stone usage [PATH ...]` | Reports the token use of local session transcripts. It prints one row for each session: the calls, cache reads and writes, output, largest context, cache rebuilds, and share of the weighted cost. It reads the transcript format, the default folders, and the weights from `usage.yaml` of the adapter (D114). `--since DATE`, `--rebuild-tokens N`, and `--json` change the output. It reads only local files. The weights are relative units, not money. |
| `stone render` | Writes the generated files and `.cornerstone/manifest.yaml` into a target repo. Version 0.4 supports the single-ticket and app-slice profiles: role files, the protected-path hook, check K6, and the G3 CI workflow. Version 0.7 adds a K14 step on the PR body to that workflow. Version 0.8 renders the roles of all 10 profiles, with the new investigator role. It writes the G3 workflow and K6 only for a profile that has them (D24, D25). Item 6b adds check K7 (change size) and its step in the G3 workflow (D27). For a profile with K15, it writes check K15 and a K15 step in the G3 workflow (D28). Item 6d adds a step to the G3 workflow for a "by profile" check (K4, K5, K8, K10, K11, K12). A selected profile must list the check, and the repo config must have its command (D29). It writes check K16 as a CI workflow for a profile that lists K16, such as spike (D30). Item 6g adds a trigger workflow for each `label`, `schedule`, and `ci:<event>` trigger of a selected profile (D31). |

The other commands in [the generator design](../framework/generator/design.md) are not built yet.

## Prerequisites

- Python 3.11 or later
- git (for `--diff`)

## Install

Choose one option. Replace `vX.Y.Z` with a release tag, for example `v1.6.0`.

| Option | Use it when |
| --- | --- |
| pip | You have a clone of this repo. |
| uv | You use uv. It puts `stone` in its own environment. |
| pipx | You use pipx. It puts `stone` in its own environment. |
| zipapp | You want one file and no install step. |

### pip

Run this from the repo root:

```bash
pip install ./stone
```

### uv

```bash
uv tool install "git+https://github.com/brawblan/ai-workflow.git@vX.Y.Z#subdirectory=stone"
```

### pipx

```bash
pipx install "git+https://github.com/brawblan/ai-workflow.git@vX.Y.Z#subdirectory=stone"
```

### zipapp

Each release from 1.6.0 has two files: `stone.pyz` and `stone.pyz.sha256`. Download both, test the
checksum, and run the file with Python 3.11 or later:

```bash
base=https://github.com/brawblan/ai-workflow/releases/download/vX.Y.Z
curl -fsSL --remote-name-all "$base/stone.pyz" "$base/stone.pyz.sha256"
sha256sum -c stone.pyz.sha256   # on macOS: shasum -a 256 -c stone.pyz.sha256
python3 stone.pyz --version
```

If the checksum test fails, do not run the file. The zipapp has PyYAML in it, so it needs no other
install. It has no compiled module, so PyYAML uses its pure-Python code. To build the file from a
clone, run `python stone/build_zipapp.py --out stone.pyz`. Two builds from the same commit and the
same PyYAML version give the same bytes.

## Use

1. Validate the framework:

   ```bash
   stone check
   ```

2. Test files or folders in full:

   ```bash
   stone check-writing framework docs README.md
   ```

3. Test only the lines that changed since a base branch:

   ```bash
   stone check-writing --diff origin/main
   ```

   The diff starts at the merge base of the base branch and `HEAD`. It ends at the working tree.
   Thus K17 tests your commits, staged changes, unstaged changes, and new Markdown files. You can
   run it before `git commit`.

4. Make K17 fail on errors. Use this mode after the 2-week warning period:

   ```bash
   stone check-writing --diff origin/main --mode block
   ```

Add `--format github` to show the findings as annotations in a GitHub Actions run.

5. Test a PR body for the evidence sections (K14). Use `-` to read the body from standard input:

   ```bash
   gh pr view <number> --json body --jq .body | stone check-evidence -
   ```

   K14 warns by default. Add `--mode block` to fail on findings. The G3 workflow uses `--mode block` (D49).
   Add `--section <name>` for each section that your repo requires. It replaces the default list.

   To check the body and open the PR in one step, run `stone pr-create --body-file body.md --base dev
   --title "<title>"`. It runs K17, K14, and K7 first. If a check fails, it prints the findings, does not
   call `gh`, and exits with 1. `--base` also sets the base ref of K7 (`origin/<base>`). The command
   refuses `--body`, `--fill`, `--web`, and the other options that change the body. Use `--body-file`.

6. Render the generated files into a target repo. Write `.cornerstone/config.yaml` first (see
   [customization.md](../framework/customization.md)):

   ```bash
   stone render --root <target-repo> --framework <this-repo>/framework --dry-run
   ```

   Remove `--dry-run` to write the files. A second run changes only the files whose input changed.
   If a profile lists K16, render needs `branches.main` and `branches.integration`. Make the K16 job
   a required status check on both branches.
   The G3 workflow installs stone from the tag `v<framework_version>` for its K14 step. Use
   0.5.0 or later. Render warns about an earlier version.
   A profile can list K4, K5, K8, K10, K11, or K12, with no command for it in the repo config.
   Then render warns, and the G3 workflow has no step for that check. See
   [customization.md](../framework/customization.md#commands-for-the-by-profile-checks).

   A trigger workflow needs the harness secret and the trigger labels in the target repo. The
   [adapter](../framework/adapters/claude-code.md#trigger-workflows) names them.

7. Run check K7 (change size) on your branch before you open the PR. Render writes it for each
   profile with K7. Use `-` to read the PR body from standard input:

   ```bash
   gh pr view <number> --json body --jq .body | python3 .cornerstone/checks/change_size.py origin/main --body -
   ```

   K7 reads the `Profile: <id>` line in the PR body to find the limit. With no body or no line, it
   uses the smallest limit. A `Waiver (P10)` section with text passes. Add `--mode warn` to only
   warn. The G3 workflow uses `--mode block` (D45).

8. Commit the render output alone, with the trailers `Role: generator` and `Actor: human`. K6 counts
   a commit with no `Role:` trailer as an implementer commit, and the output is in protected paths.

9. Validate the scenarios of a component eval. This step starts no run:

   ```bash
   stone eval role.tester --check-only
   ```

10. Run the eval with 3 trials for each scenario and variant:

    ```bash
    stone eval role.tester --trials 3
    ```

    Each run starts the harness, so it costs tokens and time. Use `--scenario <id>` to run one
    scenario. Use `--keep` to keep the workspace of each run for a review.

11. Use the code index. `stone` has no command for it. The default index is CodeGraph (D135), and
    you run `codegraph` yourself. Guide: [Use the code index](../docs/guides/code-index.md).

## Outputs

Each finding is one line: path, line, severity, check, and a message with the fix.

```text
framework/principles.md:68: error: K17: Rule 8: The sentence has 26 words. The limit for a description is 25. Split the sentence.
```

| Exit code | Meaning |
| --- | --- |
| 0 | No blocking finding. In `--mode warn`, K17, K14, and K7 always exit with 0. `render`: no drift. |
| 1 | One or more blocking findings. `render`: an input is not valid, and no file was written. `eval`: one or more runs with the component failed. |
| 2 | Wrong arguments, or `check-evidence` cannot read the PR body. `pr-create` and `pr-edit`: `gh` is not on PATH, the body file cannot be read, or the repo has no `.cornerstone/` config and checks.  K7: git cannot compare the base with `HEAD`. `eval`: the scenarios or the run config are not valid, and no run started. `render`: drift in one or more files. Render did not change those files. |

`stone render` logs one line for each file to standard error: `wrote`, `skipped`, or `drift`.

## Errors

| Finding | Fix |
| --- | --- |
| A K17 finding on a correct use of a word | Add `<!-- ste-ignore -->` at the end of that line. A reviewer checks each mark. |
| `No framework folder` | Run `stone` from the repo root, or pass `--framework <path>`. |
| `render`: `'<field>' is a TODO value` | Write the real value in `.cornerstone/config.yaml`. |
| `render`: `profile <id> lists K10, but ... has no commands.mutation` | Add the command to `.cornerstone/config.yaml`, then render again. |
| `render`: `drift <path>` | A person changed a generated file. Move the change to the repo config. Then delete the file and render again. |

## Limits

- K17 skips agent-facing files (skills, `AGENTS.md`, `CLAUDE.md`, `.claude/`, templates, golden-file fixtures), code, inline code, URLs, and quoted text.
- In `--diff` mode, K17 reports a finding only if the sentence starts on a changed line.
- In `--diff` mode, K17 tests each line of an untracked Markdown file. It skips a file that git ignores.
- The tense test (rule 2) and the passive test (rule 11) are warnings, because they also match some adjectives.
- K14 finds a section by a heading (`## Evidence`) or a line with only bold text (`**Evidence**`). It does not judge if the content is true. The reviewer and the human do that.
- `render` refuses an adapter with `status: eval-only`. For `opencode`, it writes only the role files and `opencode.json`: no hook, check, or workflow.
- `usage` reads only an adapter that has a `usage.yaml`. Today only `claude-code` has one.
- K7 counts the added and deleted lines from the merge base to `HEAD`. A binary file counts 0. A
  generated file and a lock file count too. Add a `Waiver (P10)` section for them.
- `render` does not check `framework_version` against the framework folder. Check out the tag yourself.
- `render` does not read profile overrides (`.cornerstone/profiles/`) yet.
- `eval` runs on the local machine, not in CI. The runs need harness authentication and cost tokens.
- `eval` puts each workspace in the system temp folder, so that no instruction file in a parent folder goes into the run.
- `eval --model` sets the model on the command line. If the role file also sets a model, the harness decides which one wins. Use the model in the model profile, or check the adapter doc.
- K15 takes its line limit from `instruction_file_max_lines` in the model profile. The repo config cannot tighten it yet.
- If the hook entry in `.claude/settings.json` changes in a new framework version, `render` adds the new entry. Remove the old entry by hand.

## Test

```bash
python -m unittest discover -s stone/tests
```
