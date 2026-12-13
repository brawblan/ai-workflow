"""`stone run`: read the adapter file `run.yaml`, the command of one headless role run (D151, P12)."""

from __future__ import annotations

from pathlib import Path
from string import Template
from typing import Any

import yaml

FILE = "run.yaml"
KEYS = {"argv", "env", "tools_from", "parser", "output", "output_where", "interactive", "unsupported"}


class AdapterError(Exception):
    """The adapter file is missing or not valid."""


def path_of(framework: Path, harness: str) -> Path:
    return framework / "adapters" / harness / FILE


SHAPES = ((("argv", "interactive"), lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v), "a list of strings"),
          (("env", "output", "output_where", "unsupported"), lambda v: isinstance(v, dict), "a mapping"),
          (("parser", "tools_from"), lambda v: isinstance(v, str), "a file path string"))


def problems(data: Any) -> list[str]:
    """Return what is wrong with the content of a `run.yaml`."""
    if not isinstance(data, dict):
        return ["The file must be a mapping."]
    found = [f"Unknown key '{key}'." for key in sorted(set(data) - KEYS)]
    for keys, ok, what in SHAPES:
        found += [f"'{key}' must be {what}." for key in keys if data.get(key) is not None and not ok(data[key])]
    return found + ([] if data.get("argv") else ["'argv' is required."])


def load(framework: Path, harness: str) -> dict[str, Any]:
    """Return the checked `run.yaml` of a harness. Raise AdapterError if it has none."""
    path = path_of(framework, harness)
    if not path.is_file():
        raise AdapterError(f"{path}: no file. The adapter '{harness}' cannot start a role. See contract.md.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise AdapterError(f"{path}: the YAML is not valid: {error}") from None
    if (found := problems(data)):
        raise AdapterError(f"{path}: {found[0]}")
    return data


def tools_of(framework: Path, harness: str, data: dict[str, Any], role: str) -> list[str]:
    """Return the tool list of a role, from the `tools` map of the file that `tools_from` names."""
    name = data.get("tools_from")
    if not name:
        return []
    source = framework / "adapters" / harness / name
    tools = (yaml.safe_load(source.read_text(encoding="utf-8")) or {}).get("tools") if source.is_file() else None
    return list((tools or {}).get(role) or [])


def argv(data: dict[str, Any], values: dict[str, Any], tools: list[str]) -> list[str]:
    """Fill the argument list. An item that is only `$tools` becomes one item for each tool."""
    out: list[str] = []
    for item in data["argv"]:
        out.extend(tools if item == "$tools" else [Template(item).safe_substitute(values)])
    return out


def env(data: dict[str, Any], values: dict[str, Any]) -> dict[str, str]:
    """Return the variables that the adapter sets, with the values filled."""
    return {name: Template(str(text)).safe_substitute(values) for name, text in (data.get("env") or {}).items()}
