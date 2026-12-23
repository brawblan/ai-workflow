#!/usr/bin/env bash
# All checks of this repo. CI runs this same script, so a pass here is a pass there.
# Usage: bash check.sh [base ref]    Default base: origin/dev.
# If every changed file is under docs/, the script skips the unit suite.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
base="${1:-origin/dev}"
export TZ=UTC

# Tools in a venv of this checkout, so an older `stone` on your PATH does no check here.
venv="$PWD/build/check-venv"
[ -x "$venv/bin/python" ] || python3 -m venv "$venv"
export PATH="$venv/bin:$PATH"
pip install --quiet --disable-pip-version-check -e ./stone -r website/requirements.txt

committed="$(git diff --name-only --no-renames "$base...HEAD")" # a missing base stops the script here
local_edits="$(git status --porcelain --no-renames | cut -c4-)"
changed="$(printf '%s\n' "$committed" "$local_edits" | sed '/^$/d')"
docs_only=no
# No pipe here: `grep -q` stops early, and then a long list breaks the pipe and looks like "only docs".
if [ -n "$changed" ] && ! grep -qv '^docs/' <<<"$changed"; then docs_only=yes; fi

step() {
  local start=$SECONDS name="$1"
  shift
  echo "== $name"
  "$@" || { echo "FAIL $name. Run this step alone: $*" >&2; exit 1; }
  echo "ok $name ($((SECONDS - start))s)"
}

# The fast steps come first, so that a small mistake fails in seconds.
step "oracles" stone check-oracles --base "$base"
step "stone check" stone check
if [ "$base" = "origin/main" ]; then
  step "repo rules" stone check-rules --base "$base" --skip-k9 # a release PR holds only checked changes (D103)
else
  step "repo rules" stone check-rules --base "$base"
fi
step "docs site" mkdocs build --strict --quiet
if [ "$docs_only" = yes ]; then
  echo "Only docs/ changed since $base: no unit suite."
  exit 0
fi
step "docs site tests" python -m unittest discover -q -s website/tests
step "zipapp build" python stone/build_zipapp.py --out build/stone.pyz
step "zipapp run" python build/stone.pyz check
step "render format" bash stone/tests/format/check_render_format.sh
step "unit tests" python stone/tests/run_parallel.py -q
