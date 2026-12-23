#!/usr/bin/env bash
# The release steps that a script can do. The checklist is in framework/versioning.md.
#   bash release.sh prep X.Y.Z   write the version in the 4 files, and the date in the changelog
#   bash release.sh tag X.Y.Z    test main, and print the commands for the tag and the release
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

step="${1:-}"
version="${2:-}"
if ! [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Usage: bash release.sh prep|tag X.Y.Z" >&2
  exit 2
fi

case "$step" in
  prep)
    python3 - "$version" <<'PY'
import datetime, pathlib, re, sys

version = sys.argv[1]
edits = [
    ("stone/pyproject.toml", r'^version = ".*"$', f'version = "{version}"'),
    ("stone/src/stone/__init__.py", r'^__version__ = ".*"$', f'__version__ = "{version}"'),
    ("README.md", r"^Version \d+\.\d+\.\d+\. ", f"Version {version}. "),
    ("website/content/index.md", r"^Version \d+\.\d+\.\d+\. ", f"Version {version}. "),
    ("CHANGELOG.md", rf"^## {re.escape(version)} \(.*\)$", f"## {version} ({datetime.date.today()})"),
]
texts = {}
for name, pattern, new in edits:
    text, count = re.subn(pattern, new, pathlib.Path(name).read_text(encoding="utf-8"), flags=re.M)
    if count != 1:
        sys.exit(f"{name}: found {count} lines to change, not 1. Nothing was written.")
    texts[name] = text
for name, text in texts.items():
    pathlib.Path(name).write_text(text, encoding="utf-8")
    print(f"wrote {name}")
PY
    ;;
  tag)
    git fetch --quiet --tags origin main dev
    commit="$(git rev-parse origin/main)"
    fail() { echo "STOP: $1" >&2; exit 1; }
    git show "$commit:stone/src/stone/__init__.py" | grep -cxF "__version__ = \"$version\"" >/dev/null || fail "main does not have the version $version."
    git show "$commit:CHANGELOG.md" | grep -c "^## $version ([0-9-]*)$" >/dev/null || fail "the changelog on main has no date for $version."
    if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then fail "the tag v$version exists. Never move a tag."; fi
    git merge-base --is-ancestor "$commit^2" origin/dev 2>/dev/null || fail "the last commit of main is not a merge of dev."
    mkdir -p build
    git show "$commit:CHANGELOG.md" | awk -v h="## $version " 'index($0, h) == 1 {on = 1; next} /^## / {on = 0} on' > build/notes.md
    echo "main is ready. The notes are in build/notes.md. Run:"
    echo "  git tag -a v$version $commit -m v$version && git push origin v$version"
    echo "  gh release create v$version --verify-tag --title v$version --notes-file build/notes.md"
    ;;
  *)
    echo "Usage: bash release.sh prep|tag X.Y.Z" >&2
    exit 2
    ;;
esac
