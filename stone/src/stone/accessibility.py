"""The `accessibility_plugin` key: the accessibility plugin entries that render adds to the harness settings (D131)."""
from __future__ import annotations

from typing import Any

KEY = "accessibility_plugin"
FORMS = "Use default, or none."


def off(config: dict[str, Any]) -> bool:
    """True if the repo turned the plugin off with `accessibility_plugin: none`."""
    return config.get(KEY) == "none"


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `accessibility_plugin` value."""
    if KEY not in config or config[KEY] in ("none", "default"):
        return []
    return [f"The {KEY} value is not valid. {FORMS}"]
