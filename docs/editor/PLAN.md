# Plan: `stone editor`

Status: proposed. No phase has started.

Related: [DESIGN.md](DESIGN.md), [PROFILE-FORMAT.md](PROFILE-FORMAT.md), [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md).

## Before phase 1

Answer the four questions in [OPEN-QUESTIONS.md](OPEN-QUESTIONS.md). Question 4 blocks phase 2.
Verify the SDK facts in the same document.

## Phase 1: schema and converter

Build the schema, the parser, and the validator. Generate the YAML for all 10 profiles.

Steps:

1. Write the schema from the frontmatter keys in [PROFILE-FORMAT.md](PROFILE-FORMAT.md).
2. Write the parser for the body sections and the comments.
3. Write the validator. It reports each error with the file and the line.
4. Write golden-file tests for the 10 profiles.
5. Check in the generated YAML.
6. Add the CI step that regenerates the YAML and fails on a diff.

Exit criteria:

- The converter produces YAML for all 10 profiles.
- The golden files match the output for all 10 profiles.
- A test with an unknown key fails and reports the line.
- A test with a `to` value that has no `node` fails and reports the line.
- The CI diff check fails when the checked-in YAML is stale.
- The Python tests pass with `TZ=UTC`.

## Phase 2: read-only view

Add `stone editor`. It shows each profile as a graph. It uses the vendored Workflow Builder bundle.

Steps:

1. Pin `@workflowbuilder/sdk` to one exact version. Record the license and the check result.
2. Build the bundle. Commit it under the vendor folder.
3. Map each element to a node, as the table in [DESIGN.md](DESIGN.md) shows.
4. Add the `stone editor` command. It serves the bundle and the YAML. It makes no network call.
5. Add the update config for Renovate or Dependabot.
6. Add the golden-file tests that run on each update PR.

Exit criteria:

- `stone editor` opens the graph for each of the 10 profiles.
- The graph has one node for each Flow step and one for each check in the `checks` list.
- Selecting a node shows its profile line and its Exit criteria.
- The app runs with the network turned off.
- The bundle version matches the pin.
- An update PR runs the golden-file tests for all 10 profiles.
- Question 4 has a recorded answer.

## Phase 3: write-back by PR

Add editing. An edit changes the profile Markdown on a branch. Then the tool opens a PR.

Steps:

1. Write the edit path for each field that the graph can change.
2. Write the branch step. It creates a branch from `dev`.
3. Run `stone render` on the changed profile.
4. Run `gh pr create` with the PR body template of the repo.
5. Run the same checks as CI before the push.

Exit criteria:

- An edit produces one PR with the changed Markdown and the rendered output.
- The PR passes `stone check` and K17.
- The PR body has the four evidence sections.
- The PR is a protected-path change when it changes a check or a workflow. The owner makes that commit.
- Questions 1 to 3 have recorded answers.

## Risks by phase

| Phase | Risk | Response |
| --- | --- | --- |
| 1 | The Flow text has no step IDs. | Use the comments in PROFILE-FORMAT.md. Review the first golden files with the owner. |
| 2 | The Node build fails in CI. | Run the build in a separate job. Keep the Python job unchanged. |
| 3 | An edit breaks a protected path. | The write path opens a PR. It does not write to protected paths. |
