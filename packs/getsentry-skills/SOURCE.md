# Source: getsentry-skills

| Field | Value |
| --- | --- |
| Upstream | https://github.com/getsentry/skills |
| Pinned commit | a582c51 |
| Copied from | `skills/`. Only 5 skills: `agents-md`, `code-simplifier`, `find-bugs`, `gha-security-review`, `skill-scanner`. |
| License | Apache-2.0 (see [LICENSE](LICENSE)). `skills/security-review` is not copied. |
| Local edits | None |

The pack leaves out the skills that are about Sentry's own tools. It also leaves out the skills that
clash with Cornerstone or with built-in commands: `commit`, `create-branch`, `pr-writer`, `iterate-pr`,
`code-review`, and `security-review`. Cornerstone sets the commit trailers and the PR body, and
`code-review` and `security-review` are built-in commands in Claude Code.
