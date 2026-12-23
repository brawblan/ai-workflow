# Checks

A check is a program that returns pass or fail with no model judgment (P1, P6). Gate G3 runs the
checks for the profile in CI. Each check SHOULD also run on the developer's machine first.

## Check catalog

| ID | Check | Fails when | Baseline | Example tools |
| --- | --- | --- | --- | --- |
| K1 | Format and lint | The code breaks a style or lint rule. | yes | ruff, eslint, prettier |
| K2 | Type check | The code has a type error. | yes, if the language has types | mypy, pyright, tsc |
| K3 | Unit tests | A unit test fails. | yes | pytest, vitest |
| K4 | Integration tests | Components fail to work together. | by profile | pytest, testcontainers |
| K5 | Acceptance tests | Behavior does not match the acceptance criteria. | by profile | playwright, pytest |
| K6 | Protected paths | An implementer commit changes a test, check, CI, or check-config path. With `protect_instruction_files: true`, an instruction file is a protected path too (D87). Each commit has a `Role:` trailer. A commit with no trailer counts as an implementer commit. K6 also reads a `Role:` line from trailers that a blank line splits into more than one paragraph, and prints a notice (D156). Human and agent commits follow the same rule. With `adoption: opt-in`, a commit with `Actor: human` and no `Role:` does not count (D58). A bot commit on a PR that a bot opened passes with a notice, if the PR body has a `waiver (K6)` heading with text (D83). | yes | script in the generator output |
| K7 | Change size | The diff is over the size limit of the PR profile, and the PR has no waiver. The PR body names the profile on a `Profile: <id>` line. With no such line, the smallest limit of the selected profiles applies. A waiver is a Markdown heading of any level with `waiver (P10)` in its text, in any case, and text under it. Examples: `## Waiver (P10)` and `### Size waiver (P10)`. A list item is not a waiver. An empty section, `None`, or `TBD` does not count (D46). | yes | script in the generator output |
| K8 | Architecture fitness | A dependency breaks a layer, boundary, or cycle rule. | by profile | import-linter, dependency-cruiser, ArchUnit |
| K9 | Complexity caps | A function is over the cyclomatic, cognitive, nesting, parameter, or length limit. | yes | ruff (mccabe), radon, eslint complexity. The G3 step runs `commands.complexity` (D151). |
| K10 | Mutation score | Too many mutants survive in the changed code. | by profile | mutmut, Stryker (incremental), pitest |
| K11 | Property and fuzz tests | A generated input breaks a stated rule or crashes the code. | by profile | hypothesis, fast-check, atheris |
| K12 | Differential tests | Two independent implementations give different outputs. | by profile | custom harness, `git bisect run` |
| K13 | Secret scan | A secret or token is in the diff. | yes | gitleaks, platform secret scanning. The G3 step runs `commands.secrets` (D151). |
| K14 | PR evidence | A required PR section (evidence, decision log, review findings, confidence) is missing or empty. | yes | `stone check-evidence`. Blocks in the G3 workflow (D49). |
| K15 | Instruction size | The instruction file is over the line limit (`instruction_file_max_lines` in the model profile). The adapter names the instruction file. | yes | script in the generator output. Blocks in the G3 workflow (D52). |
| K16 | No merge to main | A spike branch targets the main or the integration branch. | spike profile | branch protection, script |
| K17 | Writing standard | New or changed human-facing text breaks a measurable rule. See [writing.md](writing.md#what-k17-tests). | yes, also for profiles that only write reports | script in the generator output |
| K18 | Persona references | The personas file breaks the format in [workflow-model.md](workflow-model.md#personas), or a plan names a persona or a job story that the file does not have. | by profile | `stone check`. An error since 2026-10-21 (D53). A `Personas:` label in the middle of a line gives a warning, and it can become an error only in a major release (D77). |
| K19 | Spec replay | A spec delta breaks the format in [workflow-model.md](workflow-model.md#specs). Two applied deltas have the same `apply_order`. A spec is not the same as a replay of the applied deltas. | by profile | `stone check`. An error since 2026-10-21 (D53). |
| K20 | Specialist findings | A `blocks: true` specialist that matches the PR has a finding with severity high, or has no report. A PR that a specialist matches has no `Ticket: <id>` line. A heading with `waiver (K20)` and text under it passes, with a notice (D66). | yes, if the repo config has `specialists` | `stone check-specialists`. Blocks since 1.4.0 (D80). |
| K21 | Definition of Ready | A ticket has no field that its profile needs, or the field is empty or vague. The fields come from the table in [workflow-model.md](workflow-model.md#definition-of-ready-default). A `Field: value` line under `## Definition of Ready`, or a heading with the field name, counts (D82). | G1, if the profile has `G1: check` | `stone check-ready`. A warning in 1.x. |
| K22 | Instruction text | A tracked instruction file has a package install from a registry, or a download piped to a shell. Or it has an API base URL or proxy override, a URL to a host that is not in `instruction_text.hosts`, or a hidden Unicode character. An HTML comment gives a warning. A package in `instruction_text.packages` passes. A heading with `waiver (K22)` and text under it passes, with a notice (D89). | yes, with `protect_instruction_files: true` | script in the generator output |
| K23 | New dependencies | A manifest gets a package that it did not have at the base. The PR body has no `Dependencies` section that names the package. The section gives the reason and the source of each new package. The manifests are `package.json`, `pyproject.toml`, and `requirements*.txt`, in any folder (D90). | yes, as a warning in 1.x | `stone check-dependencies` |
| K24 | Unpinned tool in a workflow | A workflow file that the PR adds or changes gets a tool with no pin. These are the patterns: a `uses:` action with no 40-character commit SHA, or a `docker://` image with no `@sha256:` digest. A download piped to a shell. A `pip install` package with no `==`, unless the command has `--require-hashes`. A `git+` URL with no commit SHA. An `npx`, `bunx`, `pnpm dlx`, or `yarn dlx` package with no `@X.Y.Z`. A global `npm`, `pnpm`, or `yarn` install with no version. A `go install` with no `@vX.Y.Z` or commit SHA. A local action, a local path, a `-r` file, and a value that the check cannot read pass. An `env` key in the file gives the value of a variable. A heading with `waiver (K24)` and text under it passes, with a notice (D93). | yes, as a warning in 1.x | `stone check-workflows` |
| K25 | Explicit state machine | A source file that the PR adds or changes adds or changes a state type with 3 or more states, and has no transition table. A state type is a Python `Enum` or `Flag` class, a TypeScript `enum`, or a TypeScript string union. Its name ends in `State`, `Status`, `Phase`, or `Stage`. A transition table is a line that defines a name with `transition`, `next_state`, or `allowed_next` in it. The name can be a variable, a map, or a function. The line can be in the same file or in a source file of the same folder. Test files, `node_modules`, `vendor`, `dist`, and `build` are not read. A heading with `waiver (K25)` and text under it passes, with a notice (D121). | yes, as a warning in 1.x | `stone check-states` |
| K26 | Independent evidence | The PR diff changes a file that is not a document, and no commit of the PR has a `Role: tester` trailer. The check also reads a `Role:` line from trailers that a blank line splits into more than one paragraph (D159). A document is a `.md`, `.mdx`, `.rst`, or `.txt` file, or a file under `docs/`. The check also fails when the PR body has no text under `Review findings`. With `commits.trailers` set to `none` or `notes`, the tester part is skipped. A heading with `waiver (K26)` and text under it passes, with a notice (D149). | yes, as a warning in 1.x | `stone check-independent` |
| K27 | Required tests | The person approved the testing strategy (`docs/testing-strategy.md`, the `approved` date), and no tracked file under `paths.tests` names one of its IDs. The name of `export.R1` is `export_r1`. With a base ref, a requirement that a changed spec delta adds or changes needs a test too. The form of the table is wrong, or the change removes an approved strategy or its approval. With no approved strategy, the check gives a notice. `testing: none` turns it off (D163). | yes, after the yes of the person | `stone check-tests` |

`stone check` also reports setup leftovers (D146). It reads the instruction files in the repo root and the Markdown files of
`constitution/`. It does not read code blocks and code spans. Each finding is a warning in 1.x. It finds a
`<!-- Guide:` comment, a template placeholder such as `<command>`, an open `TODO(`, and an `AGENTS.md` over
120 lines. The `project-setup` skill runs it in its check step.

"Baseline" checks run in each profile that changes code. A profile adds the "by profile" checks.
K4, K5, K8, K10, K11, and K12 run a repo tool. The repo config gives the command for each one. See
[customization.md](customization.md#commands-for-the-by-profile-checks).

## K16 and the spike branch

K16 is the control that stops spike code from merging. The protected-path hook trusts the branch
name (D25). On a branch with the `spike/` prefix, the investigator can write any file except the
harness and Cornerstone files. K16 fails a pull request from that branch into the main branch or
the integration branch (D33). Thus spike code cannot get to the main branch through the integration
branch.

- `stone render` writes K16 as a CI job for each profile that lists K16 (D30).
- Render needs `branches.main` and `branches.integration`. The two can be the same branch.
- The job runs from the base branch, so a commit on the spike branch cannot change or remove it.
- K16 blocks from the start. A warning does not stop a merge, and D25 depends on K16.
- Make the K16 job a required status check on the main branch and on the integration branch.
- K16 reads only the head branch name. It does not find spike commits on a branch with a different
  name (D33). Examples: a renamed spike branch, or a spike branch merged into a feature branch. Gate
  G4 is then the control. Do not merge a spike branch into a different branch.

## Choose a test technique by what you can state

| You can state | Use | Check |
| --- | --- | --- |
| An example input and its output | Unit test | K3 |
| A rule that holds for all inputs | Property-based test | K11 |
| The format of valid input | Structure-aware fuzzing | K11 |
| A second, independent implementation | Differential test | K12 |
| How the output changes when the input changes | Metamorphic test | K11 |
| A structural rule about the code | Fitness function | K8 |
| A model of the correct behavior for generated inputs and operation sequences | Oracle (see rule 6) | K11 |

Source: dossier B14, C3, C11.

## Rules for checks

1. A check MUST be read-only for the implementer. A different role changes a check: a person, or from
   1.13.0 an agent with the role `maintainer` ([one yes](gates.md#one-yes)). K6 enforces this for
   the implementer only: it fails an implementer commit that changes a protected path. No check
   sees the same change by the tester, the planner, the investigator, or the reviewer. For those
   roles, the file hook limits the file tools. The reviewer and gate G4 are the control (D39, D51).
2. A check failure message SHOULD say how to fix the failure. Agents act on the message (dossier C7).
3. A new check starts as a warning for 2 weeks. Then it becomes blocking. The repo config can
   change this period. A check may block early if a replay shows no false positive (D45).
   Exception: K16 blocks from the start, because a role permission depends on it (D30).
   Exception: K27 blocks from the start, because the person turns it on with the approval (D163).
4. When an agent makes the same mistake twice, add a check if the rule can be stated. Add an
   instruction only if it cannot (P6).
5. Limits (size, complexity, mutation score) are in the repo config, not in the check code.
6. An oracle SHOULD be independent of the code it judges. It MUST fail on each planted fault.
   Test that before you run it as a check (dossier C11). Its owner reviews the model when a bug
   gets through. Status: proposed (D126). No profile requires an oracle yet.
