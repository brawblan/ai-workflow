---
name: verify
description: "Check a change to Cornerstone by real use: run the stone CLI, the pre-push hook, offload.sh, and stone.pyz in a temp repo. Use after a change to stone, its templates, offload.sh, or check.sh, and before the review."
---

# Verify

`bash check.sh` runs the tests. This skill uses the changed part the way a person does. It needs `git` and
`python3` 3.11 or later, no screen, and no real data. Run all the blocks in one shell.

## 1. Install the code of this checkout

Start in the root of the repo.

```bash
repo="$PWD"
work="$(mktemp -d)"
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet "$repo/stone"
export PATH="$work/venv/bin:$PATH"
```

## 2. Make a repo that uses Cornerstone

```bash
git init -q -b dev "$work/app"
cd "$work/app"
git config user.name Verify
git config user.email verify@example.com
mkdir -p .cornerstone tests/oracles
printf 'framework_version: 2.0.0\ncheck: sh check.sh\nbranches: {integration: dev, main: main}\n' > .cornerstone/config.yaml
echo 'grep -q good app.txt' > check.sh
echo good > app.txt
echo 'expect good' > tests/oracles/app.txt
stone render
stone hook install
git add -A
git commit -qm base
git init -q --bare "$work/remote.git"
git remote add origin "$work/remote.git"
git push -q --no-verify origin dev
git switch -qc work
```

## 3. Use the changed part, and try one thing that must fail

Show the output of each step that you run.

A push with a failing check must be refused:

```bash
echo bad > app.txt
git commit -qam "feat: break the app"
git push origin work || echo "refused, as expected"
git reset -q --hard HEAD~1
```

A push of a branch that is not checked out must be refused:

```bash
git switch -qc other
git commit -q --allow-empty -m "feat: not checked out later"
git switch -q work
git push origin other || echo "refused, as expected"
git branch -qD other
```

A change to an oracle must fail:

```bash
echo 'expect anything' > tests/oracles/app.txt
git commit -qam "test: weaker oracle"
stone check-oracles --base origin/dev || echo "refused, as expected"
git reset -q --hard HEAD~1
```

For a change to `offload.sh`, a patch of a protected file must be refused:

```bash
echo rules > AGENTS.md
git add AGENTS.md
git diff --cached > "$work/agents.patch"
git reset -q
rm AGENTS.md
bash "$repo/plugins/cornerstone/skills/opencode-offload/scripts/offload.sh" --apply "$work/agents.patch" || echo "refused, as expected"
```

For a change to the CLI or to the zipapp, the release file must run by itself:

```bash
python "$repo/stone/build_zipapp.py" --out "$work/stone.pyz"
"$work/stone.pyz" --version
"$work/stone.pyz" check
```

## 4. Clean up

```bash
cd "$repo"
rm -rf "$work"
```
