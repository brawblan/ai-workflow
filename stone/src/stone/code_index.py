"""The `code_index` key: the code index rule, permission, and build hook that render adds (D111, D135)."""
from __future__ import annotations

import re
from typing import Any

DEFAULT = {
    "command": "codegraph",
    "rule": ("- If `codegraph` is on PATH, ask the code index before you search or read code. "
             "Then read only the lines that it gives.\n"
             "- Use `codegraph explore \"<question>\"`, `codegraph node <symbol or file>`, "
             "`codegraph callers <symbol>`, or `codegraph impact <symbol>`.\n"
             "- If it says that CodeGraph is not initialized, run "
             "`codegraph init --yes --local-only` once."),
    "build": "codegraph sync",
}
# CodeGraph sends anonymous usage statistics unless this is set. Render adds it to the harness
# settings for the default command only (D135). DO_NOT_TRACK is not set: the harness reads it as
# "nonessential traffic off" and then refuses project threads (D136).
TELEMETRY_OFF = {"CODEGRAPH_TELEMETRY": "0"}
MAX_RULE_LINES = 3  # P4: the rule goes in each role file that reads code
COMMAND = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
BUILD = re.compile(r"[A-Za-z0-9._+/=:@%,-]+( [A-Za-z0-9._+/=:@%,-]+)*")  # one command, no shell syntax
FORMS = ("Use codegraph, none, or a map with command, rule, and optional build.")


def settings(config: dict[str, Any]) -> dict[str, str] | None:
    """Return the command, rule, and build of the index, or None if the repo opts out."""
    value = config.get("code_index", "codegraph")
    if value == "none":
        return None
    if not isinstance(value, dict):
        return dict(DEFAULT)
    command = str(value["command"])
    return {"command": command, "rule": str(value["rule"]).strip(),
            "build": str(value.get("build") or f"{command} build")}


def _guard(command: str) -> str:
    return f"If `{command}` is on PATH"


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `code_index` value."""
    value = config.get("code_index", "codegraph")
    if value in ("codegraph", "none"):
        return []
    if not isinstance(value, dict) or set(value) - {"command", "rule", "build"} \
            or not {"command", "rule"} <= set(value):
        return [f"The code_index value is not valid. {FORMS}"]
    return (_command_problems(value["command"]) + _rule_problems(value["command"], value["rule"])
            + _build_problems(value.get("build", "")))


def _command_problems(command: Any) -> list[str]:
    if isinstance(command, str) and COMMAND.fullmatch(command):
        return []
    return ["code_index.command is not valid. Use one command name with no spaces "
            "and no shell characters."]


def _rule_problems(command: Any, rule: Any) -> list[str]:
    lines = rule.strip().splitlines() if isinstance(rule, str) else []
    if not lines or len(lines) > MAX_RULE_LINES:
        return [f"code_index.rule is not valid. Use 1 to {MAX_RULE_LINES} lines (P4)."]
    if isinstance(command, str) and not lines[0].lstrip("-* ").startswith(_guard(command)):
        return [f"code_index.rule must start with the guard \"{_guard(command)}\"."]
    return []


def _build_problems(build: Any) -> list[str]:
    if isinstance(build, str) and (not build or BUILD.fullmatch(build)):
        return []
    return ["code_index.build is not valid. Use one command with words and single "
            "spaces, and no quotes or shell characters."]


def role_block(config: dict[str, Any]) -> str:
    """Return the rule section of a role file that reads code, or "" if the repo opts out."""
    index = settings(config)
    return f"## Code index\n\n{index['rule']}\n" if index else ""
