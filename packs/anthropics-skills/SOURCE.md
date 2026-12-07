# Source: anthropics-skills

| Field | Value |
| --- | --- |
| Upstream | https://github.com/anthropics/skills |
| Pinned commit | c82f95b |
| Copied from | `skills/`. Only 4 skills: `frontend-design`, `mcp-builder`, `skill-creator`, `webapp-testing`. |
| License | Apache-2.0. Each skill folder has its own `LICENSE.txt`. The upstream repo has no root LICENSE. |
| Local edits | None |

The pack leaves out the document skills (`docx`, `pdf`, `pptx`, `xlsx`) and the creative and
branding skills. They add many tokens to every session and do not fit most repos. Add one of them
as a copy in `local/skills/` if you want it.
