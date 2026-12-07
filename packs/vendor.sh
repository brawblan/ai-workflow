#!/usr/bin/env bash
# Re-vendor the starter packs from their upstream repos at a pinned commit.
#
# Usage: packs/vendor.sh [pack-name ...]
#
# With no argument, the script vendors every pack. With names, it vendors only those packs.
#
# Each pack keeps a SOURCE.md with the repo, commit, and license. To update a pack,
# change its commit below, run this script, review the diff, and update SOURCE.md.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PACKS="$ROOT/packs"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# pack-name  repo  pinned-commit  skills-source-dir  [skills to keep, comma separated]
# The skills-source-dir is the folder whose children are copied into the pack.
# With a fifth field, the script copies only the named skill folders (a curated subset).
PACK_SPECS=(
  "tanstack-oracles|TanStack/oracles|ba926fa|packages/oracles/skills"
  "addyosmani-agent-skills|addyosmani/agent-skills|57d90c8|skills"
  "mattpocock-skills|mattpocock/skills|5da0a43|skills"
  "accessibility-agents|Community-Access/accessibility-agents|a538edc|skills"
  "anthropics-skills|anthropics/skills|c82f95b|skills|frontend-design,mcp-builder,skill-creator,webapp-testing"
  "getsentry-skills|getsentry/skills|a582c51|skills|agents-md,code-simplifier,find-bugs,gha-security-review,skill-scanner"
)

clone_at() {
  local repo="$1" commit="$2" dest="$3"
  git clone -q "https://github.com/$repo.git" "$dest"
  git -C "$dest" checkout -q "$commit"
}

for spec in "${PACK_SPECS[@]}"; do
  IFS='|' read -r name repo commit src keep <<< "$spec"
  if [ "$#" -gt 0 ] && ! printf '%s\n' "$@" | grep -qx "$name"; then
    continue
  fi
  dest="$WORK/$name"
  clone_at "$repo" "$commit" "$dest"

  out="$PACKS/$name"
  rm -rf "$out/skills"
  mkdir -p "$out/skills"

  if [ "$name" = "mattpocock-skills" ]; then
    # Skip the deprecated folder. Keep in-progress, but disable it in config.yaml.
    for category in engineering productivity misc in-progress; do
      [ -d "$dest/$src/$category" ] || continue
      mkdir -p "$out/skills/$category"
      cp -R "$dest/$src/$category/." "$out/skills/$category/"
    done
  elif [ -n "${keep:-}" ]; then
    IFS=',' read -r -a keep_list <<< "$keep"
    for skill in "${keep_list[@]}"; do
      cp -R "$dest/$src/$skill" "$out/skills/$skill"
    done
  else
    cp -R "$dest/$src/." "$out/skills/"
  fi

  # A pack whose upstream has no root LICENSE keeps the LICENSE.txt inside each skill folder.
  if [ -f "$dest/LICENSE" ]; then
    cp "$dest/LICENSE" "$out/LICENSE"
  fi
  find "$out/skills" -name .git -prune -exec rm -rf {} + 2>/dev/null || true
  echo "vendored $name @ $commit"
done
