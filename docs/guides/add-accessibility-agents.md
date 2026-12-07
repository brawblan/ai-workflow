# Add accessibility-agents to a repo

Use this guide to add an accessibility expert to agent work in one repo. The plugin is
`accessibility-agents`, from [Community-Access/accessibility-agents](https://github.com/Community-Access/accessibility-agents).

Two parts are on by default from `framework_version` 1.8.0:

- The skills of the plugin are in the `accessibility-agents` [pack](../../packs/README.md). `stone render`
  writes these skills to the repo (D129). To turn them off, add `accessibility-agents` to `packs.disabled`,
  or set `packs: none`, in `.cornerstone/config.yaml`.
- The plugin itself (the edit gate and the MCP server) is on by default in the Claude Code adapter (D131).
  `stone render` adds its two entries to `.claude/settings.json`. To turn it off, set
  `accessibility_plugin: none` in `.cornerstone/config.yaml`.

The pack and the plugin have the same skills. If you keep the plugin, add the pack to `packs.disabled`
so that the repo loads each skill once.

| | |
| --- | --- |
| Scope | One repo. On by default from `framework_version` 1.8.0. |
| Pinned release | v7.1.0 (published 2026-10-28) |
| Harness | Claude Code |
| Status | Partial. The keys are in the Claude Code docs. The steps are not yet tested in a clean repo. |
| Time | About 10 minutes |

## What you get

| Part | Effect |
| --- | --- |
| Edit gate | Edits to user-facing files need an accessibility-lead review first. The hook also checks `Bash`. |
| Six router skills | Each skill sends a task to a specialist. The upstream README lists them. |
| MCP server | Scanners for accessibility checks. The browser scans need more installs. |

## What to know first

- The hooks and the MCP server run on `node`. Install Node on each machine that works in the repo.
- Claude Code asks each person to trust the folder before it loads a marketplace that a repo declares.
  A cloud session does not add that marketplace, so the gate does not run there.
- The GLOW tools of the MCP server send a named file to a third party. They run only when a person
  calls them. See the [privacy policy](https://github.com/Community-Access/accessibility-agents/blob/main/PRIVACY.md).
- Codex does not run the plugin hooks, so it has no edit gate from the plugin. The upstream README
  describes `npm run setup` for Codex.

## Steps for a repo on `framework_version` 1.8.0 or later

1. Run `stone render`. It merges these two keys into `.claude/settings.json` and keeps the other keys:

   ```json
   {
     "extraKnownMarketplaces": {
       "community-access": {
         "source": {
           "source": "github",
           "repo": "Community-Access/accessibility-agents",
           "ref": "v7.1.0"
         }
       }
     },
     "enabledPlugins": {
       "accessibility-agents@community-access": true
     }
   }
   ```

2. Commit the generated file alone, with the trailers `Role: generator` and `Actor: agent`.
3. Restart Claude Code in the repo, and trust the folder when it asks.
4. Open the plugin list in Claude Code. Confirm that the list shows `accessibility-agents` on.
5. Optional. Install the browser scanners only if you need them. The upstream README gives the
   steps. Run them from a checkout of the upstream repo, in its `mcp-server/` folder.

The Claude Code settings reference lists `extraKnownMarketplaces` and `enabledPlugins`. The marketplace
reference says that a `github` source takes `repo` and `ref`, and that `ref` is a branch or a tag.

## Steps for a repo on an older `framework_version`

Add the two keys of step 1 to `.claude/settings.json` by hand. In a Cornerstone repo, `.claude/` is a
protected path, so commit the change alone with the trailer `Role: human`.

## Turn it off

1. In `.cornerstone/config.yaml`, set `accessibility_plugin: none`. Commit it alone, with `Role: human`.
2. Run `stone render`. It removes the two entries if nobody changed them. Commit the generated file alone.

To turn the plugin off for one person, set `"accessibility-agents@community-access": false` in
`.claude/settings.local.json`. Render does not touch that file.

## Rules for the team

- Keep the `ref` at a release tag. Change it only in a PR, with a reason in the PR body.
- Do not add the plugin to a user-wide settings file.
- If you change a plugin key in `.claude/settings.json` by hand, the next render writes it again. Use the
  config key.

## Not built yet

- A Cornerstone check that confirms the plugin is enabled. Check it by hand.
- A test that shows the edit gate blocks an edit to a user-facing file in a scratch repo.
