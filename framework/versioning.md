# Versions and releases

A release is a tag `vX.Y.Z` on `main`. A repo names the version in `framework_version`, and the commit of the tag in
`framework_commit`.

| Kind | When |
| --- | --- |
| Patch | A fix. No new config key. |
| Minor | A new key, a new command, or a new file. A repo that changes no config keeps its behavior. |
| Major | A key goes, a default changes, or a check gets stricter. The changelog gives each manual step. |

While only the owner uses Cornerstone, the owner can ship a stricter check or a changed default in a minor release. The
changelog then says so. The first one is 2.2.0. This ends when another person uses Cornerstone.

Add each change that a repo can see to the top entry of the [changelog](../CHANGELOG.md), in the PR that makes the change.

## Release checklist

The owner says yes to the release first. That yes covers each step.

1. On a branch from `dev`, run `bash release.sh prep X.Y.Z`. It writes the version in 4 files and the date in the changelog.
2. If a skill changed, raise the version in `plugins/cornerstone/.claude-plugin/plugin.json`.
3. Merge the branch into `dev`. Then open a PR from `dev` into `main`, and merge it with a merge commit.
4. Run `bash release.sh tag X.Y.Z`. It tests that `main` has the version, the date, and a merge of `dev`. It prints the commands for the tag and the release. Run them.
5. The tag deploys the docs site. The release gets `stone.pyz` and its checksum from the `zipapp` workflow. Look at both.
6. Set `framework_commit` in the repos that use the new version.

Never move or delete a release tag. A tag rule on the host stops both. If a release is bad, release a new patch.

## A docs change between releases

The site shows `main`. If `dev` has only docs changes, open a PR from `dev` into `main` and merge it with a merge commit.
Then run `gh workflow run pages.yml --ref main`.
