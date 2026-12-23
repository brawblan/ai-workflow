# Packs: the micro layer

A pack is a set of skills from one source. Packs hold the small, swappable items.
The macro workflow (stages, gates, roles, checks) stays in [framework/](../framework/README.md) and
[plugins/cornerstone](../plugins/cornerstone/).

## Rules

1. Every pack is on by default. You opt out. Nothing needs a flag to turn on.
2. `stone render` copies the active skills into a repo from `framework_version` 1.8.0 (D129).
   Without a render, the skills stay in this folder.
3. To turn off a pack or one skill for all repos, add it to `disabled` in [config.yaml](config.yaml).
   To turn it off for one repo, use the `packs` key of that repo ([Opt-out](#opt-out)).
4. To replace a default, put your own skill with the same name in `local/skills/`. In one repo, put
   your own skill with that name in the skills folder of the repo ([Replace a default](#replace-a-default)).
5. Each vendored pack keeps its upstream license and a `SOURCE.md` with the pinned commit.
6. Keep upstream text as it is. Edit it only to fix a defect, and note the edit in `SOURCE.md`.

## Layout

```text
packs/
  README.md          this file
  config.yaml        order and opt-out list
  vendor.sh          re-vendors the upstream packs at their pinned commits
  local/skills/      your own skills. Highest priority. Holds test-strategy (D163).
  tanstack-oracles/          SOURCE.md, LICENSE, skills/
  addyosmani-agent-skills/   SOURCE.md, LICENSE, skills/
  mattpocock-skills/         SOURCE.md, LICENSE, skills/
  accessibility-agents/      SOURCE.md, LICENSE, skills/
  anthropics-skills/         SOURCE.md, skills/ (a LICENSE.txt in each skill)
  getsentry-skills/          SOURCE.md, LICENSE, skills/
```

## Opt-out

`disabled` takes paths relative to `packs/`. It is in [config.yaml](config.yaml) for all repos. A repo
can add its own list with the `packs` key in `.cornerstone/config.yaml`. `packs: none` turns off all
packs in that repo. See [customization.md](../framework/customization.md#skill-packs-packs).

| Entry | Effect |
| --- | --- |
| `accessibility-agents` | Turns off the whole pack. |
| `mattpocock-skills/skills/in-progress/**` | Turns off one folder of skills. |
| `addyosmani-agent-skills/skills/code-review-and-quality` | Turns off one skill. |

The next render removes the files that it wrote for a skill that you turned off. If a person changed
a file, render keeps it.

## Replace a default

For all repos:

1. Create `local/skills/<skill-name>/SKILL.md`. Use the same name as the default.
2. Add the default's pack or path to `disabled`, if you want no copy of it.
3. Keep `local` first in `order`. Local skills win over every default.

For one repo, put your own skill in the skills folder of the repo, with the same name, for example
`.claude/skills/<skill-name>/SKILL.md`. Render did not write it, so render keeps it and does not write
the pack skill. To replace a skill that render already wrote, add its path to `packs.disabled` in the
repo config, then change the files.

## Name collisions

A skill name must be unique after `disabled` is applied. The first source in `order` wins.
Check for collisions with the command in [Commands](#commands).

## Update a pack

1. Change the commit in `vendor.sh` to the new pin.
2. Run `packs/vendor.sh`.
3. Review the diff. Remove any upstream file that you do not want.
4. Update the commit and date in that pack's `SOURCE.md`.

## Sources

| Pack | Upstream | Pinned commit | License |
| --- | --- | --- | --- |
| tanstack-oracles | [TanStack/oracles](https://github.com/TanStack/oracles) | ba926fa | MIT |
| addyosmani-agent-skills | [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | 57d90c8 | MIT |
| mattpocock-skills | [mattpocock/skills](https://github.com/mattpocock/skills) | 5da0a43 | MIT |
| accessibility-agents | [Community-Access/accessibility-agents](https://github.com/Community-Access/accessibility-agents) | a538edc | MIT |
| anthropics-skills | [anthropics/skills](https://github.com/anthropics/skills) | c82f95b | Apache-2.0 |
| getsentry-skills | [getsentry/skills](https://github.com/getsentry/skills) | a582c51 | Apache-2.0 |

## Commands

| Task | Command |
| --- | --- |
| Re-vendor all upstream packs | `packs/vendor.sh` |
| Re-vendor one or more packs | `packs/vendor.sh <pack-name> ...` |
| List active skills and replacements | `python3 packs/resolve.py` |
| Fail on collisions between default packs | `python3 packs/resolve.py --check` |
