"""The `command_guard` key: the Bash command guard hook that render adds (D145)."""
from __future__ import annotations

from typing import Any

KEY = "command_guard"
MODES = ("none", "ask", "deny")
FORMS = "Use none, ask, or deny."


def mode(config: dict[str, Any]) -> str:
    """Return how the guard treats a push to a protected branch. `none` (the default) is off."""
    value = config.get(KEY)
    return "none" if value is None else str(value)


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `command_guard` value."""
    if KEY not in config or config[KEY] in MODES:
        return []
    return [f"The {KEY} value is not valid. {FORMS}"]


def branches(config: dict[str, Any]) -> list[str]:
    """Return the protected branches: the integration branch and the main branch."""
    section = config.get("branches") or {}
    names = (str(section.get(key)).strip() for key in ("integration", "main") if section.get(key))
    return sorted({name for name in names if name})


def off_ids(registry: list[dict[str, Any]], config: dict[str, Any]) -> set[str]:
    """Return the ids of the components that `command_guard: none` turns off."""
    return {entry["id"] for entry in registry
            if entry.get("needs_command_guard") and mode(config) == "none"}
