# Open questions for `stone editor`

Status: open. This document does not decide these questions. The owner decides each one.

Related: [DESIGN.md](DESIGN.md), [PROFILE-FORMAT.md](PROFILE-FORMAT.md), [PLAN.md](PLAN.md).

## 1. Is the generated YAML checked in?

Options:

| Option | Effect |
| --- | --- |
| A. Check it in. CI regenerates it and fails on a diff. | Reviewers see each graph change in the PR. Merges can conflict on generated lines. |
| B. Build it on demand. Keep it out of git. | No merge conflicts on generated files. CI cannot show a graph diff in the PR. |
| C. Check it in only at each release. | Less churn. The dev branch can drift from the Markdown between releases. |

Recommendation: A. The design already checks it in, and the CI diff check protects against drift.
The cost is merge conflicts on generated lines. Confirm that the owner accepts this cost.

## 2. Is Markdown or YAML the long-term canonical format?

Options:

| Option | Effect |
| --- | --- |
| A. Markdown is canonical. YAML is generated. | Matches the current design. People edit prose and frontmatter in one file. |
| B. YAML is canonical. Markdown is generated. | Tools get a strict format. The prose in the profiles becomes a generated copy. |
| C. Both are hand-edited. A check fails when they differ. | Two sources to keep in step. More work for each change. |

Recommendation: A for version 1. The profiles already use Markdown with YAML frontmatter, and the
prose is the part that people read. Review this choice at the end of phase 2.

## 3. Does the editor need its own repo, or does it stay in `stone`?

Options:

| Option | Effect |
| --- | --- |
| A. Stay in `stone`, in one folder. | One release and one version. The Node build is a new toolchain in this repo. |
| B. A separate repo, `stone-editor`. | Separate releases and CI. Each release needs a version pin in `stone`. |
| C. Stay in `stone`, with the Node build in its own CI job. | Same as A. CI keeps the Python and Node jobs apart. |

Recommendation: C. One release covers the converter and the viewer. The Node job runs only when the
editor folder changes.

## 4. Do the Claude headless calls in agent nodes use subscription limits, API billing, or a separate credit pool?

Options:

| Option | Effect on the cost model |
| --- | --- |
| A. Subscription limits. | Cost is the time within the limits. No per-call charge. |
| B. API billing. | Each agent node call has a token cost. The cost model needs a budget per run. |
| C. A separate credit pool. | The cost model depends on the pool rules. |

Recommendation: Assume B for the cost model until a current source confirms the rules. Anthropic's
rules for this case are unclear, so check them before phase 2. The framework has `stone usage`,
which reads local session transcripts. It can measure the token use of a real run.

## Gaps in the profiles

These gaps affect the converter. The profiles are not changed in this change.

| Gap | Evidence | Effect |
| --- | --- | --- |
| The Flow steps have no IDs. | Each profile lists steps as a numbered list. | The graph needs stable node IDs. The comments in PROFILE-FORMAT.md add them. |
| The loop limit is in prose only. | Only [single-ticket.md](../../framework/profiles/single-ticket.md) has a loop limit, "Stop after 3 loops". | The graph cannot show the loop limit for the other profiles until their Flow text has one. |
| The `roles` list in the template omits `investigator`. | [_template.md](../../framework/profiles/_template.md) lists five roles. Six profiles use `investigator`. | The schema must allow it. The template should change too. |
| No check compares the Flow text with the `checks` list. | The check table in [checks.md](../../framework/checks.md) has no such check. | The graph can show a check that the Flow never runs, or the reverse. |
| The gate values differ by profile. | Each profile sets its own `gates` map. | The graph must show the gates of each profile, not one shared set. |
| The mode can change per repo. | [modes.md](../../framework/modes.md) lets a repo or a ticket change the stage drivers. | The profile graph shows the default mode only. Question: should a repo view show the repo's mode? |
| The SDK facts are not verified. | The package name, the license, and the runtime version come from the request, not from a check. | Verify each fact before the build. Record the result in the phase 2 PR. |
| The repo has no Node toolchain. | [stone/pyproject.toml](../../stone/pyproject.toml) lists PyYAML as its only dependency. | The vendored bundle and its build add a new toolchain. See question 3. |
