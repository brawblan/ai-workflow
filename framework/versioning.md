# Versioning and releases

Cornerstone uses version numbers in the form `X.Y.Z`. A release is a git tag `vX.Y.Z` of
`brawblan/ai-workflow`. A repo sets `framework_version` in its [repo config](customization.md) to
the tag that it uses. It sets `framework_commit` to the commit of that tag. The G3 workflow
installs `stone` from that commit, or from the tag if the key is not set (D92).

## What a version number means

| Kind | When | What a repo must do |
| --- | --- | --- |
| Patch | A fix. No new config key. A generated file changes only to fix a defect. | Set the new version, and render again. |
| Minor | A new optional config key, a new command, or a new generated file. Every default keeps the old behavior. | The same as patch. Read the notes, and use the new keys if you want them. |
| Major | A config key is renamed or removed, a default changes, or a gate or a check changes its meaning. | Follow each manual step in the notes, in order. Run the evals that touch the changed parts. |

A change can make a check stricter for a repo that did not change its config. Then it is a major
change. Or it has a setting that keeps the old behavior until the repo opts in.

## The record of releases: `upgrades.yaml`

`framework/upgrades.yaml` has one entry for each release, newest first. `stone upgrade` reads it.
`stone check` tests it.

```yaml
versions:
  - version: 1.1.0
    kind: minor              # major, minor, or patch
    released: 2026-11-01     # a date, or null for the next release
    summary: One sentence.
    config:
      added:   [{key: delivery, default: ci, note: "..."}]
      renamed: [{from: old.key, to: new.key}]
      removed: [{key: old.key, note: "..."}]
    files:                   # generated files that change in a repo
      - {path: .cornerstone/checks/protected_paths.py, change: changed, note: "..."}
    steps:                   # manual steps, in order
      - "Text."
```

`stone check` fails when:

- A version is not in the form `X.Y.Z`, or the order is not newest first.
- The `kind` does not match the step from the next older version. A new major number is `major`. A
  new minor number is `minor`. Else it is `patch`.
- A patch release changes the config, or a minor release renames or removes a key.
- A release other than the newest has no date.

`stone check` also warns when `framework_version` in the repo config is not the version of the
installed `stone`.

## Rules for a change

1. A PR can add, rename, or remove a config key, or change a generated file. It must add the
   change to the newest entry of `upgrades.yaml`. If the newest entry has a date, add a new entry.
2. Pick the kind from the table above. When in doubt, pick the larger kind.
3. Record the decision in the Decisions table of the [framework README](README.md).

## Release checklist

`dev` collects merged work. `main` holds only released code. Do the steps in this order.

0. For each minor release, refresh the model picks (D124). Skip this step for a patch release.
   1. List the current models of each harness. Use the command in its adapter doc. Compare the
      list with the `models` of each model profile that has picks.
   2. If a family that has picks has a new model, run the matrix for that model only. Use the
      [adapter-refresh](profiles/adapter-refresh.md) profile.
   3. Run a check eval with 3 trials on each current pick only. If a pick fails the rule of D120,
      run the full matrix for that role. Do the same if its cost for each passing run grows by
      more than 2 standard errors.
   4. Run the full matrix for each stale role. A change to an eval or a template of a role makes
      its picks stale.
   5. `stone check` warns about a pick past its review date, and about a pick whose model is not
      in `models`. A warning does not block the release.

0a. For each minor release, run one smoke run of `stone run` for each adapter that has a `run.yaml`. It uses the real
   harness and costs money, so CI does not run it (D152, D153).
   1. Make a fixture repo with a ready ticket. Set the harness and the model profile of the adapter in its config, and run `stone render`.
   2. Run `stone run single-ticket <ticket> --to implementer`. If the model pick of the profile is not available, add `--model implementer=<model>`.
   3. Run `stone run-status <ticket>`. The step must be `done`, and `git log` must show a commit with `Role: implementer`.
   4. If a flag of the `run.yaml` file fails, fix the file. Then remove its `[TO CONFIRM]` mark for that flag.

1. On a branch from `dev`, run `python -m unittest discover -s stone/tests`, `stone check`, and
   `stone check-writing --diff origin/dev`.
2. Run `stone release prep X.Y.Z --dry-run`, and read the list. Then run `stone release prep X.Y.Z`.
   It sets `released` of the newest entry of `upgrades.yaml`. It also sets the version in
   `stone/pyproject.toml`, `stone/src/stone/__init__.py`, `README.md`, and `website/content/index.md`.
   A unit test compares them (D143).
3. Run `stone release notes X.Y.Z`, and read the notes. Step 7 uses them.
4. If a skill changed, raise the version in the `plugin.json` file of the plugin.
5. Merge the changes of steps 2 to 4 into `dev` with a PR. Then open a release PR from `dev` into `main`. Wait for the checks
   `stone`, `checks`, and `build`.
6. The yes of the owner to the release covers steps 5 to 8 ([one yes](gates.md#one-yes)). Do not ask for another yes.
   The owner, or an agent, merges the release PR with a merge commit. Do not squash it: `dev` and `main` must keep
   the same history.
7. Run `stone release tag X.Y.Z`. It tests the tag rules, the merge commit, and the version on
   `main`. If all tests pass, it prints the commands for the tag and the release. Run them on your
   computer, or add `--run`. An agent with that yes can answer the question of `--run`. The tag starts the `pages` workflow, which deploys the docs site. A push
   to `dev` or `main` does not deploy it. When you publish the release, the `zipapp` workflow attaches
   `stone.pyz` and `stone.pyz.sha256`.
   After the workflows run, run `stone release verify X.Y.Z`. It tests the two runs, the two files, and the checksum.
8. Now move this repo to the new version. Run `stone upgrade --apply`. It sets `framework_version`
   and `framework_commit` in `.cornerstone/config.yaml`, and renders. Commit the config change
   alone, with `Role: maintainer` or `Role: human`. Then commit the generated files alone. Open this PR into `dev`. Do
   this after the tag exists, because `stone upgrade` reads the commit of the tag.

### Protect the release tags

`stone upgrade` reads the commit of a release tag (D92). A plugin install can pin a release tag too
(D94). Thus a moved tag changes the code that each repo and each machine runs (P9). The git host must
enforce these rules for each `v*` tag:

| Action | Who can do it |
| --- | --- |
| Create a tag | The owner only |
| Update or move a tag | No person, also not the owner |
| Delete a tag | No person, also not the owner |

Set up the rules once. `stone check-host` reads them back ([D144](README.md#decisions)), and `stone release tag` tests them again before each release. The host commands are in the
adapter doc ([D94](README.md#decisions)). If a release is bad, do not move or delete its tag.
Release a new patch version.

## A docs change between releases

The site shows what is on `main`. A docs change in `dev` reaches the site at the next release. To
publish it before then, deploy the site by hand ([D75](README.md#decisions)):

1. Make sure that `dev` has no unreleased code. Run `git log --oneline origin/main..origin/dev`.
   If a commit changes code, wait for the next release.
2. Open a PR from `dev` into `main`. Do not set a version or push a tag.
3. The owner merges the PR with a merge commit.
4. Run `gh workflow run pages.yml --ref main`. The deploy job runs only from `main`.
