"""Remove the skills that an older render copied from the packs. 2.0.0 has no packs.

The manifest of an older render has one `pack.<name>` entry for each pack, with the files and one hash for
each skill. Render removes a skill that nobody changed. A changed skill stays, and render stops owning it.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

PREFIX = "pack."  # the id prefix of a pack component


def skill_hash(files: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\0{files[path]}\0".encode("utf-8"))
    return digest.hexdigest()


def _read(root: Path, paths: list[str]) -> dict[str, str]:
    """Return the text of each file with no newline change, so a CRLF file keeps its hash."""
    return {path: (root / path).read_bytes().decode("utf-8", "replace") for path in paths}


def _retire(root: Path, entry: dict[str, Any], remove: list[str], kept: list[str]) -> None:
    for name, digest in sorted((entry.get("skills") or {}).items()):
        mine = [path for path in entry.get("files") or []
                if f"/{name}/" in f"/{path}" and (root / path).is_file()]
        if mine and skill_hash(_read(root, mine)) == digest:
            remove.extend(mine)
        elif mine:
            kept.append(name)


def retire_old(root: Path, entries: dict[str, dict[str, Any]], remove: list[str],
               kept: list[str]) -> dict[str, dict[str, Any]]:
    """Retire each pack of the manifest. Return the other entries."""
    others = {}
    for entry_id, entry in entries.items():
        if entry_id.startswith(PREFIX):
            _retire(root, entry, remove, kept)
        else:
            others[entry_id] = entry
    return others
