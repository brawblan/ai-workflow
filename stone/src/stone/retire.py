"""Read the manifest of Cornerstone 1.x, so that render can remove what 1.x wrote into a repo.

Version 1.x kept one hash for all the files of a component, and one for each copied skill. It also merged entries
into the settings file of the host. Delete this module when no repo is on 1.x.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SETTINGS = {".claude/settings.json", "opencode.json"}  # 1.x merged entries into these files of the repo
HOOKS = ".cornerstone/hooks/"  # each hook command of 1.x runs a file of this folder
UNKNOWN = "changed"  # not a hash, so render sees the file as changed by a person


def _read(root: Path, paths: list[str]) -> dict[str, str]:
    return {path: (root / path).read_bytes().decode("utf-8", "replace") for path in paths if (root / path).is_file()}


def _old_hash(files: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\0{files[path]}\0".encode("utf-8"))
    return digest.hexdigest()


def _groups(entry: dict[str, Any]) -> list[tuple[list[str], str]]:
    """Return each (files, hash) of a component. A skill pack has one for each skill."""
    files = entry.get("files") or []
    if skills := entry.get("skills"):
        return [([path for path in files if f"/{name}/" in f"/{path}"], digest) for name, digest in skills.items()]
    return [(files, str(entry.get("hash")))]


def owned_files(root: Path, manifest: dict[str, Any]) -> dict[str, str]:
    """Return {path: hash} for each file that 1.x wrote. A changed file gets a value that no text has."""
    owned = {}
    for entry in manifest.get("components") or []:
        if entry.get("source") == "repo":
            continue  # a component of the repo itself
        for paths, digest in _groups(entry):
            disk = _read(root, [path for path in paths if path not in SETTINGS])
            same = _old_hash(disk) == digest
            owned |= {path: hashlib.sha256(text.encode("utf-8")).hexdigest() if same else UNKNOWN
                      for path, text in disk.items()}
    return owned


def _item_hash(item: Any) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _is_old_hook(item: Any) -> bool:
    commands = [hook.get("command", "") for hook in item.get("hooks") or [] if isinstance(hook, dict)] \
        if isinstance(item, dict) else []
    return bool(commands) and all(HOOKS in str(command) for command in commands)


def _strip(data: dict[str, Any], owned: set[str], path: str = "") -> None:
    """Remove the entries of 1.x: a hook that runs a 1.x file, and each entry that the manifest lists."""
    for name in list(data):
        here, value = f"{path}/{name}", data[name]
        was_empty = value in ({}, [])
        if isinstance(value, dict):
            _strip(value, owned, here)
        elif isinstance(value, list):
            data[name] = [item for item in value
                          if f"{here}={_item_hash(item)}" not in owned and not _is_old_hook(item)]
        elif f"{here}={_item_hash(value)}" in owned:
            del data[name]
            continue
        if data[name] in ({}, []) and not was_empty:
            del data[name]  # 1.x made all of it


def settings(root: Path, manifest: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """Return the new text of each settings file ("" to delete it), and a note for what a person must do."""
    texts, notes = {}, []
    for entry in manifest.get("components") or []:
        for path in SETTINGS & set(entry.get("files") or []):
            if not (root / path).is_file():
                continue
            if path == "opencode.json":
                notes.append(f"{path}: 1.x added entries under 'permissions'. Remove them by hand.")
                continue
            old = (root / path).read_text(encoding="utf-8")
            try:
                data = json.loads(old)
                _strip(data, set(entry.get("owned") or []))
            except (ValueError, AttributeError):
                notes.append(f"{path} is not a valid JSON map. Remove the hooks that run {HOOKS} by hand.")
                continue
            if data != json.loads(old):
                texts[path] = json.dumps(data, indent=2, ensure_ascii=False) + "\n" if data else ""
    return texts, notes
