"""The repo config, `.cornerstone/config.yaml`: its keys, their defaults, and their problems."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

CONFIG = Path(".cornerstone") / "config.yaml"
OFF = "none"
HOSTS = ("claude-code", "opencode")
ROLES = ("reviewer", "tester")
DEFAULT_ORACLES = "tests/oracles/"
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
NODE = re.compile(r"^\d+(\.\d+){0,2}$")
LABEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PINNED = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
RESERVED = "BASE_REF"  # the workflow sets it for the check
STEP_KEYS = ("name", "uses", "with", "run")


class ConfigError(Exception):
    """The config has a problem. The message says how to fix it."""


def _text(value: Any) -> str:
    return "" if isinstance(value, str) and value.strip() else "must be a text"


def _bool(value: Any) -> str:
    return "" if isinstance(value, bool) else "must be true or false"


def _texts(value: Any) -> str:
    good = isinstance(value, list) and value and all(isinstance(item, str) and item.strip() for item in value)
    return "" if good else "must be a list of texts"


def _match(pattern: re.Pattern[str], hint: str) -> Any:
    return lambda value: "" if isinstance(value, str) and pattern.match(value) else f"must be {hint}"


def _some_of(names: tuple[str, ...]) -> Any:
    def check(value: Any) -> str:
        good = isinstance(value, list) and value and all(item in names for item in value)
        return "" if good else f"must be a list with one or more of: {', '.join(names)}"
    return check


def _oracles(value: Any) -> str:
    return "" if value == OFF or not _texts(value) else "must be none, or a list of folders"


def _runs_on(value: Any) -> str:
    labels = value if isinstance(value, list) else [value]
    good = labels and all(isinstance(label, str) and LABEL.match(label) for label in labels)
    return "" if good else "must be a runner label, or a list of labels"


def _env(value: Any) -> str:
    good = isinstance(value, dict) and RESERVED not in value and all(
        isinstance(key, str) and ENV_NAME.match(key) and isinstance(item, (str, int)) and "${{" not in str(item)
        for key, item in value.items())
    return "" if good else "must be a map of variable names to plain texts. Put a secret in 'ci.secrets'. Render sets BASE_REF"


def _secrets(value: Any) -> str:
    good = isinstance(value, list) and RESERVED not in value and all(
        isinstance(item, str) and ENV_NAME.match(item) for item in value)
    return "" if good else "must be a list of secret names, without BASE_REF"


def _slow_checks(value: Any) -> str:
    good = isinstance(value, list) and value and all(
        isinstance(item, dict) and set(item) == {"run", "paths"} and not _text(item["run"]) and not _texts(item["paths"])
        for item in value)
    if not good:
        return "must be a list of maps, each with 'run' (a command) and 'paths' (a list of texts)"
    bad = [path for item in value for path in item["paths"]
           if path.startswith(("/", "!", ":")) or ".." in path.split("/") or "{" in path]
    return f"has the path '{bad[0]}'. Use a path inside the repo, with no '{{a,b}}' and no '!'" if bad else ""


def _steps(value: Any) -> str:
    if not isinstance(value, list):
        return "must be a list of steps"
    for number, step in enumerate(value, 1):
        if not isinstance(step, dict) or set(step) - set(STEP_KEYS) or ("uses" in step) == ("run" in step):
            return f"item {number} must be a map with 'uses' or 'run', and only the keys {', '.join(STEP_KEYS)}"
        if any(_text(step[key]) for key in ("name", "uses", "run") if key in step):
            return f"item {number}: name, uses, and run must be texts"
        if "uses" in step and not PINNED.match(step["uses"].strip()):
            return f"item {number}: pin the action to a commit: owner/repo@<40 characters>"
        if "with" in step and ("uses" not in step or not isinstance(step["with"], dict)):
            return f"item {number}: 'with' must be a map, on a step with 'uses'"
    return ""


# Each key with its test. A map is a section with its own keys.
KEYS: dict[str, Any] = {
    "framework_version": _match(VERSION, "a version in quotes or plain, for example 2.0.0"),
    "framework_commit": _match(COMMIT, "the commit of the release tag, 40 characters in quotes"),
    "hosts": _some_of(HOSTS),
    "roles": _some_of(ROLES),
    "branches": {"integration": _text, "main": _text},
    "check": _text,
    "docs_check": _text,
    "slow_checks": _slow_checks,
    "paths": {"tests": _texts, "links": _texts},
    "oracles": _oracles,
    "testing": lambda value: "" if value in (OFF, "default") else "must be none or default",
    "verify": {"node": _match(NODE, 'a version in quotes, for example "24"'), "tz": _text, "clean_worktree": _bool},
    "ci": {"runs_on": _runs_on, "env": _env, "secrets": _secrets, "steps": _steps},
}
REQUIRED = ("framework_version", "check")
SWITCHES = {"ci"}  # a section that `none` turns off


def problems(config: Any) -> list[str]:
    """Return the problems of a config, each with its key."""
    if not isinstance(config, dict):
        return ["the file must be a map of keys"]
    missing = [f"'{key}' has no value. Add it" for key in REQUIRED if key not in config]
    return missing + _section(config, KEYS, "")


def _section(section: dict[str, Any], keys: dict[str, Any], prefix: str) -> list[str]:
    found = []
    for key, value in section.items():
        name = f"{prefix}{key}"
        test = keys.get(key)
        if test is None:
            found.append(f"'{name}' is not a key of Cornerstone 2. Delete it, or see the guide for the move to 2.0.0")
        elif isinstance(test, dict):
            if isinstance(value, dict):
                found += _section(value, test, f"{name}.")
            elif not (key in SWITCHES and value == OFF):
                found.append(f"'{name}' must be a map with the keys {', '.join(test)}")
        elif problem := test(value):
            found.append(f"'{name}' {problem}")
    return found


def read(root: Path) -> Any:
    """Return the parsed file, or an empty map if the repo has none."""
    path = root / CONFIG
    if not path.is_file():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise ConfigError(f"{CONFIG}: cannot read the file: {error}") from None


def load(root: Path) -> dict[str, Any]:
    """Return the config. Raise ConfigError if there is none, or for its problems."""
    if not (root / CONFIG).is_file():
        raise ConfigError(f"{CONFIG}: no file. Write it first (framework/README.md, 'The config').")
    config = read(root)
    if found := problems(config):
        raise ConfigError("\n".join(f"{CONFIG}: {problem}." for problem in found))
    return config


def section(config: dict[str, Any], key: str) -> dict[str, Any]:
    """Return a section of the config. A section that is not set, or is none, is empty."""
    value = config.get(key)
    return value if isinstance(value, dict) else {}


def is_release(config: dict[str, Any], base: str) -> bool:
    """True if a change goes into the main branch of a repo that also has an integration branch."""
    branches = section(config, "branches")
    main = branches.get("main", "main")
    return branches.get("integration", main) != main and base == f"origin/{main}"


def require_local_base(root: Path, base: str) -> str:
    """Return a commit ref or explain how to fetch the missing base."""
    done = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if done.returncode:
        if base.startswith("origin/"):
            branch = base.removeprefix("origin/")
            raise ConfigError(f"{base} not found locally. Run `git fetch origin {branch}` or pass `--base` with an "
                              "existing ref (for example `--base origin/main`).")
        raise ConfigError(f"{base} not found locally. Fetch it or pass `--base` with an existing ref.")
    return base


def default_base(config: dict[str, Any], root: Path | None = None) -> str:
    """Return the comparison branch, checking it when a repository root is provided."""
    branches = section(config, "branches")
    base = f"origin/{branches.get('integration') or branches.get('main') or 'main'}"
    return require_local_base(root, base) if root is not None else base
