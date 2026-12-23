"""`stone render`: copy the few Cornerstone files into a repo, and remove the files of an older version.

The manifest keeps a hash of each file that render wrote. A file that a person changed is never replaced or
deleted without `--force`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from string import Template
from typing import Any

import yaml

from stone import hooks, retire
from stone.config import OFF, default_base, load, section

MANIFEST = Path(".cornerstone") / "manifest.yaml"
WORKFLOW = ".github/workflows/cornerstone-checks.yml"
SKILLS_FOLDER = ".claude/skills"  # both hosts read this folder
AGENT_FOLDERS = {"claude-code": ".claude/agents", "opencode": ".opencode/agents"}


class RenderError(Exception):
    """The manifest is not valid. Nothing was written."""


@dataclass
class Plan:
    """What render does to each file."""

    write: dict[str, str] = field(default_factory=dict)
    same: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)  # a person changed the file, so render leaves it
    unused: list[str] = field(default_factory=list)  # the changed files that --force deletes, not replaces
    notes: list[str] = field(default_factory=list)


def file_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _template(name: str) -> str:
    return (resources.files("stone") / "templates" / name).read_text(encoding="utf-8")


def _agents(config: dict[str, Any]) -> dict[str, str]:
    """Return the role files for each host: the header of the host, and the shared text of the role."""
    tests = ", ".join(f"`{path}`" for path in section(config, "paths").get("tests") or ["the test folders"])
    values = {"base": default_base(config), "tests": tests}
    return {f"{AGENT_FOLDERS[host]}/{role}.md":
            _template(f"{host}/{role}.md") + Template(_template(f"roles/{role}.md")).substitute(values)
            for host in config.get("hosts") or ["claude-code"] for role in config.get("roles") or ["reviewer"]}


def _skills() -> dict[str, str]:
    """Return the files of the skills. The plugin holds the same files."""
    found = {}
    for skill in sorted((resources.files("stone") / "templates" / "skills").iterdir(), key=lambda item: item.name):
        for path in _walk(skill, skill.name):
            found[f"{SKILLS_FOLDER}/{path}"] = _template(f"skills/{path}")
    return found


def _walk(folder: Any, name: str) -> list[str]:
    paths = []
    for item in sorted(folder.iterdir(), key=lambda item: item.name):
        paths += _walk(item, f"{name}/{item.name}") if item.is_dir() else [f"{name}/{item.name}"]
    return paths


def _yaml_step(step: dict[str, Any]) -> str:
    """Return a setup step as YAML lines at the indent of the workflow. JSON text is valid YAML."""
    lines = [f"{key}: {json.dumps(step[key])}" for key in ("name", "uses", "run") if key in step]
    if "with" in step:
        lines += ["with:"] + [f"  {json.dumps(str(key))}: {json.dumps(value)}" for key, value in step["with"].items()]
    return "\n".join(("      - " if number == 0 else "        ") + line for number, line in enumerate(lines)) + "\n\n"


def workflow(config: dict[str, Any]) -> str:
    """Return the CI workflow."""
    ci = section(config, "ci")
    runs_on = ci.get("runs_on", "ubuntu-latest")
    tag = f"v{config['framework_version']}"
    commit = config.get("framework_commit")
    env = {name: json.dumps(str(value)) for name, value in (ci.get("env") or {}).items()}
    env |= {name: f"${{{{ secrets.{name} }}}}" for name in ci.get("secrets") or []}
    return Template(_template("cornerstone-checks.yml")).substitute(
        runs_on=f"[{', '.join(runs_on)}]" if isinstance(runs_on, list) else runs_on,
        stone_ref=f"{commit} # {tag}" if commit else tag,
        setup_steps="".join(map(_yaml_step, ci.get("steps") or [])),
        check_env="".join(f"          {name}: {value}\n" for name, value in env.items()))


def build(config: dict[str, Any]) -> dict[str, str]:
    """Return each file that render writes: path to text."""
    files = {**_agents(config), **_skills(), hooks.PATH: hooks.SCRIPT}
    if config.get("ci") != OFF:
        files[WORKFLOW] = workflow(config)
    return files


def _manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise RenderError(f"{MANIFEST}: the YAML is not valid: {error}") from None
    return data if isinstance(data, dict) else {}


def _text(path: Path) -> str | None:
    """Return the text of a file with its own line ends, or None if there is no file."""
    return path.read_bytes().decode("utf-8", "replace") if path.is_file() else None


def plan(root: Path, config: dict[str, Any], force: bool = False) -> Plan:
    """Compare the files of this version with the checkout. Write nothing."""
    manifest = _manifest(root)
    old = retire.owned_files(root, manifest) if "components" in manifest else manifest.get("files") or {}
    result, files = Plan(), build(config)
    for path, text in files.items():
        disk = _text(root / path)
        if disk == text:
            result.same.append(path)
        elif disk is None or force or old.get(path) == file_hash(disk):
            result.write[path] = text
        else:
            result.changed.append(path)
    for path in sorted(set(old) - set(files)):
        disk = _text(root / path)
        if disk is not None:
            if force or old[path] == file_hash(disk):
                result.remove.append(path)
            else:
                result.changed.append(path)
                result.unused.append(path)
    if "components" in manifest:
        settings, result.notes = retire.settings(root, manifest)
        result.write.update({path: text for path, text in settings.items() if text})
        result.remove += [path for path, text in settings.items() if not text]
    hashes = {path: file_hash(text) for path, text in files.items() if path not in result.changed}
    hashes |= {path: old[path] for path in result.changed if path in old}
    text = yaml.safe_dump({"framework_version": str(config["framework_version"]), "files": hashes})
    if _text(root / MANIFEST) != text:
        result.write[str(MANIFEST)] = text
    return result


def _delete(root: Path, path: str) -> None:
    """Delete a file, and each folder that this leaves empty."""
    target = root / path
    target.unlink()
    for parent in target.parents:
        if parent == root or any(parent.iterdir()):
            break
        parent.rmdir()


def render(root: Path, check: bool = False, force: bool = False) -> int:
    """Write the files. Return 2 if a person changed one. With `check`, write nothing, and return 1 if a file is old."""
    result = plan(root, load(root), force)
    replaced = [path for path in result.changed if path not in result.unused]
    for label, paths in (("write", list(result.write)), ("remove", result.remove),
                         ("changed by a person, --force replaces it", replaced),
                         ("changed by a person, --force deletes it", result.unused)):
        for path in sorted(paths):
            print(f"{label}: {path}")
    for note in result.notes:
        print(f"note: {note}")
    if check:
        return 1 if result.write or result.remove or result.changed else 0
    for path in result.remove:
        _delete(root, path)
    for path, text in result.write.items():  # the manifest is the last one, so a run that stops can start again
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode("utf-8"))
        if path == hooks.PATH:
            (root / path).chmod(0o755)
    print(f"stone render: {len(result.write)} written, {len(result.remove)} removed, {len(result.same)} the same.")
    if result.changed:
        print("Render left each file that a person changed. To keep the change, move it to a file with "
              "another name. Then use --force.")
    return 2 if result.changed else 0
