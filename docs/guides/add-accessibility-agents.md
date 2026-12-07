# Add accessibility-agents to a repo

Use this guide to add an accessibility expert to agent work in one repo. The plugin is
`accessibility-agents`, from [Community-Access/accessibility-agents](https://github.com/Community-Access/accessibility-agents).

Two parts are different:

- The skills of the plugin are in the `accessibility-agents` [pack](../../packs/README.md). Packs are on
  by default. From `framework_version` 1.8.0, `stone render` writes these skills to the repo
  (D129). You do nothing. To turn them off, add `accessibility-agents` to `packs.disabled`, or set
  `packs: none`, in `.cornerstone/config.yaml`.
- The plugin itself (the edit gate and the MCP server) is off by default. You turn it on for each
  repo with the steps below.

| | |
| --- | --- |
| Scope | One repo. The plugin is opt-in and off by default. The pack skills are on by default. |
| Pinned release | v7.1.0 (published 2026-10-28) |
| Harness | Claude Code |
| Status | Partial. The install steps are not yet tested in this repo. |
| Time | About 10 minutes |

## What you get

| Part | Effect |
| --- | --- |
| Edit gate | Edits to user-facing files need an accessibility-lead review first. |
| Six router skills | Each skill sends a task to a specialist. The upstream README lists them. |
| MCP server | Scanners for accessibility checks. The browser scans need more installs. |

## Before you start

1. Open the repo in Claude Code.
2. Check whether `.claude/settings.json` exists. If it does, you merge keys into it. Do not replace it.

## Steps

1. Add the marketplace and the plugin key to `.claude/settings.json`:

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

   [TO CONFIRM] The keys `extraKnownMarketplaces` and `enabledPlugins`, and the `ref` field. Check
   them against the Claude Code settings reference before you rely on this step.

2. Commit the change alone, in its own commit. In a Cornerstone repo, `.claude/` is a protected path.
   Add the trailer `Role: human` to that commit.

3. Restart Claude Code in the repo.

4. Open the plugin list in Claude Code. Confirm that the list shows `accessibility-agents` on.

5. Optional. Install the browser scanners only if you need them. The upstream README gives the
   steps. Run them from a checkout of the upstream repo, in its `mcp-server/` folder.

## Turn it off

1. Set the plugin key to `false`, or remove the entry:

   ```json
   "enabledPlugins": {
     "accessibility-agents@community-access": false
   }
   ```

2. Commit the change with `Role: human`.

## Rules for the team

- Enable the plugin in each repo that needs it. Do not add it to a user-wide settings file.
- Keep the `ref` at a release tag. Change it only in a PR, with a reason in the PR body.
- Codex does not run the plugin hooks, so it has no edit gate from the plugin. The upstream README
  describes `npm run setup` for Codex.

## Not built yet

- A Cornerstone check that confirms the plugin is enabled. Check it by hand.
- A test that shows the edit gate blocks an edit to a user-facing file in this repo.
