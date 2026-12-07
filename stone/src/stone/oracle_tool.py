"""The vendor oracle tool of the adapter: render never edits the package file, and tells the owner if the tool is missing (D130)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

KEY = "oracle_tool"  # the key of the adapter components.yaml with the package, the pin, and the package file


def missing_note(root: Path, registry_doc: dict[str, Any], config: dict[str, Any]) -> str:
    """Return a note if the repo has the package file of the tool but not the tool, or an empty text."""
    tool = registry_doc.get(KEY)
    if not tool or config.get("oracles") == "none":
        return ""
    path = root / tool["manifest"]
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    found = {name: version for key in tool["dependency_keys"] for name, version in (data.get(key) or {}).items()}
    if tool["package"] in found:
        return ""
    return (f"note: {tool['manifest']} has no {tool['package']}. Install it at the exact version "
            f"{tool['version']} (npm install --save-dev --save-exact {tool['package']}@{tool['version']}) "
            "to write oracles for JavaScript or TypeScript. Render does not edit the file. "
            "oracles: none turns this note off.")


def print_note(root: Path, registry_doc: dict[str, Any], config: dict[str, Any]) -> None:
    text = missing_note(root, registry_doc, config)
    if text:
        print(text, file=sys.stderr)
