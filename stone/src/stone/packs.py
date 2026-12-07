"""The `packs` key: the skill packs that render copies into a repo, on by default (D129)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

KEY = "packs"
PREFIX = "pack."  # the id prefix of a pack component
FORMS = "Use none, or a map with the key disabled (a list of paths relative to packs/)."
SKILL = "SKILL.md"
ID_FOLDER = "packs"  # the folder next to the framework folder


@dataclass
class Skill:
    name: str
    source: str  # the pack folder, for example `tanstack-oracles`
    files: dict[str, str] = field(default_factory=dict)  # path inside the skill -> text


def folder(framework: Path) -> Path:
    """Return the packs folder that sits next to the framework folder."""
    return framework.parent / ID_FOLDER


def off(config: dict[str, Any]) -> bool:
    return config.get(KEY) == "none"


def repo_disabled(config: dict[str, Any]) -> list[str]:
    value = config.get(KEY)
    return [str(item) for item in value.get("disabled") or []] if isinstance(value, dict) else []


def problems(config: dict[str, Any]) -> list[str]:
    """Return the problems of the `packs` value."""
    if KEY not in config or config[KEY] in ("none", "default"):
        return []
    value = config[KEY]
    if not isinstance(value, dict) or set(value) - {"disabled"}:
        return [f"The packs value is not valid. {FORMS}"]
    disabled = value.get("disabled") or []
    if not isinstance(disabled, list) or not all(
            isinstance(item, str) and item.strip() and not item.startswith("/")
            and ".." not in Path(item).parts for item in disabled):
        return ["packs.disabled is not valid. Use a list of paths relative to packs/, "
                "with no leading slash and no '..'."]
    return []


def is_disabled(rel: str, patterns: list[str]) -> bool:
    """Return True if a path, relative to packs/, matches a disabled entry."""
    return any(rel == pat or rel.startswith(pat + "/") or fnmatch(rel, pat) for pat in patterns)


def text(path: Path) -> str:
    """Return a file as text with no newline change, so a CRLF file stays as it is."""
    return path.read_bytes().decode("utf-8")


def skill_name(skill_md: Path) -> str:
    """Return the name from the SKILL.md frontmatter, or the folder name."""
    lines = text(skill_md).splitlines()
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            if line.startswith("name:"):
                return line.split(":", 1)[1].strip().strip("\"'")
    return skill_md.parent.name


def active_skills(packs: Path, config: dict[str, Any]) -> list[Skill]:
    """Return the skills that are on, in the order of packs/config.yaml.

    A path in `disabled` of packs/config.yaml or of the repo config turns a skill off. If two
    skills have one name, the first source wins (the same rule as packs/resolve.py).
    """
    path = packs / "config.yaml"
    settings = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    settings = settings or {}
    disabled = [str(item) for item in settings.get("disabled") or []] + repo_disabled(config)
    seen: set[str] = set()
    found: list[Skill] = []
    for source in settings.get("order") or []:
        base = packs / source
        for skill_md in sorted(base.rglob(SKILL)) if base.is_dir() else []:
            if is_disabled(skill_md.parent.relative_to(packs).as_posix(), disabled):
                continue
            name = skill_name(skill_md)
            if name in seen:
                continue
            seen.add(name)
            folder_ = skill_md.parent
            files = {file.relative_to(folder_).as_posix(): text(file)
                     for file in sorted(folder_.rglob("*")) if file.is_file()}
            found.append(Skill(name, source, files))
    return found


def skill_hash(files: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\0{files[path]}\0".encode("utf-8"))
    return digest.hexdigest()


def old_files(manifest: dict[str, Any]) -> set[str]:
    """Return each path that an earlier render wrote for a pack."""
    return {path for entry in manifest.get("components", [])
            if str(entry.get("id", "")).startswith(PREFIX) for path in entry.get("files", [])}


def target_paths(skills_dir: str, skill: Skill) -> dict[str, str]:
    """Return target path -> text for each file of a skill."""
    base = skills_dir.rstrip("/")
    return {f"{base}/{skill.name}/{rel}": body for rel, body in skill.files.items()}


def replaced(root: Path | None, paths: dict[str, str], owned: set[str]) -> bool:
    """True if the repo has its own skill of this name: a file that render did not write (D129)."""
    if root is None:
        return False
    return any((root / path).exists() and path not in owned
               and text(root / path) != new
               for path, new in paths.items())


def read(root: Path, paths: list[str]) -> dict[str, str]:
    return {path: text(root / path) for path in paths if (root / path).is_file()}


def belongs(path: str, name: str) -> bool:
    """True if a target path is a file of the skill `name`."""
    return f"/{name}/" in f"/{path}"


@dataclass
class Plan:
    write: dict[str, str] = field(default_factory=dict)
    remove: list[str] = field(default_factory=list)
    drift: list[str] = field(default_factory=list)  # a skill folder that a person changed
    kept: list[str] = field(default_factory=list)  # a skill that render no longer owns
    hashes: dict[str, str] = field(default_factory=dict)  # skill name -> hash for the manifest
    wrote: int = 0
    skipped: int = 0


def retire(root: Path, old: dict[str, Any], keep: set[str], plan: Plan) -> None:
    """Remove the old files of each skill that is not in `keep`, unless a person changed them.

    A skill whose files differ from the last render stays on disk, and render stops owning it.
    This is how a repo replaces a default after the first render.
    """
    paths = list(old.get("files") or [])
    for name, digest in sorted((old.get("skills") or {}).items()):
        if name in keep:
            continue
        mine = [path for path in paths if belongs(path, name)]
        present = [path for path in mine if (root / path).is_file()]
        if skill_hash(read(root, mine)) == digest:
            plan.remove.extend(present)
        elif present:
            plan.kept.append(name)


def plan(root: Path, skills: dict[str, dict[str, str]], skills_dir: str,
         old: dict[str, Any] | None) -> Plan:
    """Decide for each skill of a pack: skip it, write it, or report that a person changed it."""
    result = Plan()
    old_hashes = (old or {}).get("skills") or {}
    old_paths = list((old or {}).get("files") or [])
    for name, paths in sorted(skills.items()):
        disk = read(root, list(paths))
        mine = [path for path in old_paths if belongs(path, name)]
        stale = [path for path in mine if path not in paths and (root / path).is_file()]
        untouched = name in old_hashes and skill_hash(read(root, mine)) == old_hashes[name]
        if disk == paths and not (stale and untouched):
            result.skipped += 1
        elif not disk or untouched or disk == paths:
            result.write.update(paths)  # new, or unchanged since the last render
            result.remove.extend(stale if untouched else [])
            result.wrote += 1
        else:
            result.drift.append(f"{skills_dir.rstrip('/')}/{name}/")
            result.hashes[name] = old_hashes.get(name, skill_hash(paths))
            continue
        result.hashes[name] = skill_hash(paths)
    if old:
        retire(root, old, set(skills), result)
    return result
