#!/usr/bin/env bash
# Re-vendor the starter packs from their upstream repos at a pinned commit.
#
# Usage: packs/vendor.sh
#
# Each pack keeps a SOURCE.md with the repo, commit, and license. To update a pack,
# change its commit below, run this script, review the diff, and update SOURCE.md.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PACKS="$ROOT/packs"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# pack-name  repo  pinned-commit  skills-source-dir  [category filter]
# The skills-source-dir is the folder whose children are copied into the pack.
PACK_SPECS=(
  "tanstack-oracles|TanStack/oracles|ba926fa|packages/oracles/skills"
  "addyosmani-agent-skills|addyosmani/agent-skills|57d90c8|skills"
  "mattpocock-skills|mattpocock/skills|5da0a43|skills"
  "accessibility-agents|Community-Access/accessibility-agents|a538edc|skills"
)

clone_at() {
  local repo="$1" commit="$2" dest="$3"
  git clone -q "https://github.com/$repo.git" "$dest"
  git -C "$dest" checkout -q "$commit"
}

for spec in "${PACK_SPECS[@]}"; do
  IFS='|' read -r name repo commit src <<< "$spec"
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
  else
    cp -R "$dest/$src/." "$out/skills/"
  fi

  cp "$dest/LICENSE" "$out/LICENSE"
  find "$out/skills" -name .git -prune -exec rm -rf {} + 2>/dev/null || true
  echo "vendored $name @ $commit"
done
