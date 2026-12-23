"""The link check: each relative link in the Markdown files must point to a file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from stone.config import section
from stone.findings import Finding
from stone.markdown import relative_links

DEFAULT_PATHS = ["AGENTS.md", "CLAUDE.md", "README.md", "docs"]


def files(root: Path, paths: list[str]) -> list[Path]:
    """Return the Markdown files of the paths. A path that does not exist has none."""
    found: set[Path] = set()
    for item in paths:
        target = root / item
        if target.is_dir():
            found.update(path for path in target.rglob("*.md") if "node_modules" not in path.parts)
        elif target.suffix == ".md" and target.is_file():
            found.add(target)
    return sorted(found)


def _exists(root: Path, path: Path, name: str) -> bool:
    """A link that starts with / starts at the repo root. Another link starts at the real folder of its file."""
    return (root / name.lstrip("/") if name.startswith("/") else path.resolve().parent / name).exists()


def check(root: Path, config: dict[str, Any]) -> list[Finding]:
    """Return one finding for each dead link in the files of `paths.links`."""
    paths = section(config, "paths").get("links") or DEFAULT_PATHS
    return [Finding(str(path.relative_to(root)), line, "links", f"The link '{name}' points to no file. Fix the path.")
            for path in files(root, paths) for line, name in relative_links(path)
            if not _exists(root, path, name)]
