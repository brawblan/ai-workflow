"""`stone render`: write the generated files and the manifest into a target repo."""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any

import yaml

from stone import accessibility, approvals, ci_role, ci_setup, code_index, command_guard, context_guard, coordinator_rules, form, framework_check, hooks, oracle_tool, overrides, packs, results, specialists, specs, triggers
from stone.markdown import split_frontmatter
from stone.template_path import template_file

CONFIG = Path(".cornerstone/config.yaml")
MANIFEST = Path(".cornerstone/manifest.yaml")
REQUIRED_FIELDS = ["framework_version", "harness", "model_profile", "profiles", "owners.default"]
REVIEW_MONTHS = 6
CONFIG_SECTION = {"command": "commands", "paths": "paths", "branch": "branches", "limit": "limits"}
PLACEHOLDER_HINT = {"tests_json": "paths.tests and paths.checks",
                    "protected_json": "paths.tests and paths.checks",
                    "branch_main_json": "branches.main",
                    "branch_integration_json": "branches.integration"}
MODEL_VALUES = {"instruction_file_max_lines"}  # template values from `defaults` in the model profile
FOLDER_DEFAULTS = {"plans": "docs/plans/", "specs": "docs/specs/", "reports": "docs/reports/"}
COMMIT_DEFAULTS = {"by": "agent", "trailers": "commit"}
MARKER_IF = "        if: steps.marker.outputs.cornerstone == 'true'"
PR_TYPES = "    types: [opened, synchronize, reopened, edited]"  # a body edit runs the G3 checks again (#371)
PR_TYPES_OPT_IN = "    types: [opened, synchronize, reopened, edited, labeled, unlabeled]"  # a label can set the marker
MARKER_STEP = r"""      # Opt-in adoption (#122): only a PR with a "Profile: <id>" line or the label cornerstone
      # gets the Cornerstone checks. The ID must be a profile of this repo. The repo's own CI is in
      # other workflows.
      - name: Find the Cornerstone marker
        id: marker
        env:
          PR_BODY: ${{ github.event.pull_request.body }}
          PR_LABELS: ${{ toJSON(github.event.pull_request.labels.*.name) }}
        run: |
          if printf '%s\n' "${PR_BODY}" | tr -d '\r' | grep -Eq '^Profile: *(PROFILE_IDS)[[:space:]]*$' ||
            printf '%s\n' "${PR_LABELS}" | grep -Fq '"cornerstone"'; then
            echo "cornerstone=true" >> "${GITHUB_OUTPUT}"
          else
            echo "cornerstone=false" >> "${GITHUB_OUTPUT}"
            echo "::notice::No Cornerstone marker on this PR, so the Cornerstone checks are skipped."
          fi
"""
SHAPER_FORM = """The section has this form, with one line for each field of the Definition of Ready:

```
## Definition of Ready
Problem: <the problem or goal>
Acceptance criteria:
- <a testable criterion>
Non-goals: <what the change does not do>
Test oracle: <how a person knows that it works>
Personas: <IDs>, or none
```

Add `Reproduction:` for a bug and `Time box:` for a spike or an audit, if the profile needs them."""
CORE_PROTECTED = [".cornerstone/"]  # the hook and the check; the adapter adds its own folders (P12, D76)
K14_SINCE = (0, 5, 0)  # the first framework tag with `stone check-evidence`
K23_SINCE = (1, 5, 0)  # the first framework tag with `stone check-dependencies` (D90)
K24_SINCE = (1, 5, 0)  # the first framework tag with `stone check-workflows` (D93)
K25_SINCE = (1, 8, 0)  # the first framework tag with `stone check-states` (D121)
PACKS_SINCE = (1, 8, 0)  # the first framework tag that renders the packs by default (D129)
ACCESSIBILITY_SINCE = (1, 8, 0)  # the first framework tag that adds the accessibility plugin by default (D131)
ORACLES_SINCE = (1, 8, 0)  # the first framework tag with the oracle step in the G3 workflow (D130)
K26_SINCE = (1, 12, 0)  # the first framework tag with `stone check-independent` (D149)
K9_K13_SINCE = (1, 12, 0)  # the first framework tag with the K9 and K13 command steps (D151)
K27_SINCE = (1, 14, 0)  # the first framework tag with `stone check-tests` (D163)
STEP_SINCE = {"k9": K9_K13_SINCE, "k13": K9_K13_SINCE, "k23": K23_SINCE, "k24": K24_SINCE, "k25": K25_SINCE, "k26": K26_SINCE, "oracles": ORACLES_SINCE, "k27": K27_SINCE}
DEFAULT_PR_LINES = overrides.DEFAULT_PR_LINES  # D4, customization.md
BLOCKS = ["all_checks_env", "step_env", "check_steps", "ci_setup", "code_index_rule", "gate_if", "marker_if", "marker_step", "pr_types"]  # placeholders that hold whole lines; render removes an empty one (D29)


class RenderError(Exception):
    """An input is not valid. Nothing was written."""


@dataclass
class Component:
    id: str
    kind: str
    purpose: str
    principle: list[str]
    eval: str
    files: dict[str, str]  # target path -> rendered content
    merge: bool = False  # True: a JSON fragment to merge into a shared file
    owned: list[str] = field(default_factory=list)  # keys of the code index entries (D111)
    skills: dict[str, dict[str, str]] = field(default_factory=dict)  # a pack: skill name -> files (D129)
    skills_dir: str = ""

    @property
    def hash(self) -> str:
        return content_hash(self.files)


@dataclass
class Result:
    wrote: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    drift: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)  # a skill that a person changed and render no longer owns
    notes: list[str] = field(default_factory=list)  # one line for each pack (D129)
    executable: set[str] = field(default_factory=set)  # pack files that keep their run bit

    @property
    def exit_code(self) -> int:
        return 2 if self.drift else 0


def content_hash(files: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(f"{path}\0{files[path]}\0".encode("utf-8"))
    return digest.hexdigest()


def _get(data: dict[str, Any], dotted: str) -> Any:
    value: Any = data
    for key in dotted.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def load_config(root: Path, framework: Path) -> dict[str, Any]:
    path = root / CONFIG
    if not path.exists():
        raise RenderError(f"{CONFIG}: no file. Write the repo config first (customization.md).")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for name in REQUIRED_FIELDS:
        value = _get(config, name)
        if value in (None, "", []):
            raise RenderError(f"{CONFIG}: '{name}' has no value. Add it.")
        if "TODO(" in str(value):
            raise RenderError(f"{CONFIG}: '{name}' is a TODO value. Fill it.")
    findings = framework_check.check_config(root, framework)
    if findings:
        raise RenderError(f"{findings[0].path}: {findings[0].message}")
    return config


def framework_at_least(version: Any, since: tuple[int, ...]) -> bool:
    """True if the framework tag is `since` or later. A tag that does not parse is not."""
    try:
        return tuple(int(part) for part in str(version).split(".")) >= since
    except ValueError:
        return False


def warn_old_framework(version: Any) -> None:
    """Warn if the framework tag has no `stone check-evidence`. The G3 workflow installs it."""
    try:
        parts = tuple(int(part) for part in str(version).split("."))
    except ValueError:
        return
    if parts < K14_SINCE:
        print(f"warning: framework_version {version} is not a tag with 'stone check-evidence'. "
              "The K14 step in the G3 workflow fails. Use a full tag, 0.5.0 or later.",
              file=sys.stderr)


def stone_ref(config: dict[str, Any]) -> str:
    """Return the git ref that G3 installs stone from: the commit, else the tag (D92)."""
    tag = f"v{config.get('framework_version', '')}"
    commit = config.get("framework_commit")
    return f"{commit} # {tag}" if commit else tag


def warn_about_repo(root: Path, framework: Path, config: dict[str, Any], components: list[Component]) -> None:
    """Print the warnings and notes about the repo: a missing framework commit, and a missing oracle tool."""
    warn_no_commit(config, components)
    if framework_at_least(config["framework_version"], ORACLES_SINCE):
        oracle_tool.print_note(root, _registry(framework, config)[1], config)


def warn_no_commit(config: dict[str, Any], components: list[Component]) -> None:
    """Warn if a CI job installs stone from a tag, because a moved tag changes the code (D92)."""
    if config.get("framework_commit") or not any(c.kind == "ci-job" for c in components):
        return
    print("warning: framework_commit is not set, so G3 installs stone from the tag "
          f"v{config['framework_version']}. A moved tag changes the code. Run stone upgrade "
          "--apply, or set framework_commit to the commit of the tag.", file=sys.stderr)


def load_profiles(framework: Path, names: list[str],
                  adapter_roles: set[str]) -> list[dict[str, Any]]:
    """Return the selected profiles. Skip a profile with a role that the adapter has no file for."""
    profiles = []
    for name in names:
        text = (framework / "profiles" / f"{name}.md").read_text(encoding="utf-8")
        profile = split_frontmatter(text)[0]
        missing = sorted(set(profile["roles"]) - adapter_roles)
        if missing:
            print(f"skipped profile {name}: the adapter has no role file for {missing}",
                  file=sys.stderr)
            continue
        profiles.append(profile)
    return profiles


def needed(entry: dict[str, Any], profiles: list[dict[str, Any]]) -> bool:
    """Return True if a selected profile needs the component (D24)."""
    if entry["kind"] == "role":
        return any(entry["role"] in profile["roles"] for profile in profiles)
    return bool(profiles_that_need(entry, profiles))


def profiles_that_need(entry: dict[str, Any], profiles: list[dict[str, Any]]) -> list[str]:
    """Return the IDs of the profiles that match the `when` of a component or a step."""
    when = entry.get("when") or {}
    if "gate" in when:
        return [profile["id"] for profile in profiles
                if profile["gates"].get(when["gate"], "skip") != "skip"]
    if "check" in when:
        return [profile["id"] for profile in profiles if when["check"] in profile["checks"]]
    return [profile["id"] for profile in profiles]


def size_limits(config: dict[str, Any], profiles: list[dict[str, Any]]) -> dict[str, int]:
    """Return the K7 limit of each selected profile with K7 (D27). The repo limit only tightens."""
    repo = _get(config, "limits.pr_changed_lines")
    if repo is not None and (isinstance(repo, bool) or not isinstance(repo, int) or repo < 1):
        raise RenderError(f"{CONFIG}: 'limits.pr_changed_lines' must be a whole number above 0.")
    limits = {}
    for profile in profiles:
        if "K7" in profile["checks"] and "limit_override" in profile:
            limits[profile["id"]] = profile["limit_override"]  # stone check tested it (D85)
        elif "K7" in profile["checks"]:
            own = (profile.get("limits") or {}).get("pr_changed_lines", DEFAULT_PR_LINES)
            limits[profile["id"]] = min(own, repo) if repo else own
    return limits


def one_folder(value: Any, key: str = "plans") -> str:
    """Return a path as one folder that ends with '/'. Templates add the file name to it."""
    if isinstance(value, list):
        if len(value) != 1:
            raise RenderError(f"{CONFIG}: 'paths.{key}' must be one folder, not {len(value)}.")
        value = value[0]
    folder = str(value or FOLDER_DEFAULTS[key]).strip()
    problem = specs.ticket_folder_problem(key, folder)
    if problem:
        raise RenderError(f"{CONFIG}: {problem}")
    return folder if folder.endswith("/") else folder + "/"


def env_steps(config: dict[str, Any]) -> list[str]:
    """Return the commands whose step gets ci.env and ci.secrets: ci.env_steps, else all_checks (D134)."""
    return list((config.get("ci") or {}).get("env_steps") or ["all_checks"])


def all_checks_env(config: dict[str, Any], command: str = "all_checks") -> str:
    """Return the `env:` lines of the step of a command (#163, D134). A secret is passed by name only.

    Return "" when the command is not in ci.env_steps.
    """
    if command not in env_steps(config):
        return ""
    ci = config.get("ci") or {}
    env = {name: json.dumps(str(value)) for name, value in (ci.get("env") or {}).items()}
    env.update({name: "${{ secrets." + name + " }}" for name in ci.get("secrets") or []})
    if not env:
        return ""
    return "        env:\n" + "\n".join(f"          {name}: {value}" for name, value in env.items())


def template_values(config: dict[str, Any], model: str,
                    harness_dirs: list[str] | None = None,
                    adapter: Path | None = None) -> dict[str, str]:
    """Return the repo facts that templates can use. TODO values are left out on purpose."""
    # The framework tag. The G3 workflow installs stone from framework_commit, else from the tag (D92).
    version = str(config.get("framework_version", ""))
    values = {"model": model, "framework_version": version, "stone_ref": stone_ref(config),
              "limit_session_context_tokens": str(context_guard.limit(config)),  # D115
              "command_guard_branches_json": json.dumps(command_guard.branches(config)),  # D145
              "command_guard_push_json": json.dumps(command_guard.mode(config))}
    for key, value in (config.get("commands") or {}).items():
        if value is not None and str(value).strip():  # an empty command has no value
            values[f"command_{key}"] = str(value)
    for key, value in (config.get("paths") or {}).items():
        # A list becomes inline code items. A single path stays plain, so a template can extend it.
        values[f"paths_{key}"] = (", ".join(f"`{item}`" for item in value)
                                  if isinstance(value, list) else str(value))
    problems = framework_check.branch_name_problems(config) + framework_check.ci_branch_problems(config)
    if problems:
        raise RenderError(f"{CONFIG}: {problems[0]}")
    for key, value in (config.get("branches") or {}).items():
        if value is None or not str(value).strip():
            continue  # no branch name: a template that needs it raises an error that names it
        values[f"branch_{key}"] = str(value)
        values[f"branch_{key}_json"] = json.dumps(str(value))  # a quoted YAML string
    for key, value in (config.get("limits") or {}).items():
        if value is not None and str(value).strip():  # an empty limit has no value
            values[f"limit_{key}"] = str(value)
    if ci_setup.problems(config):
        raise RenderError(f"{CONFIG}: {ci_setup.problems(config)[0]}")
    opt_in = config.get("adoption", "all") == "opt-in"
    no_k6 = commit_settings(config)["trailers"] == "none"
    values.update(ticket_values(config))
    values.update({
        "adoption_json": json.dumps("opt-in" if opt_in else "all"),
        "marker_if": MARKER_IF if opt_in else "",
        "gate_if": gate_condition(config, opt_in),
        "marker_step": (MARKER_STEP.replace("PROFILE_IDS", "|".join(config.get("profiles") or []))
                        if opt_in else ""),
        "pr_types": PR_TYPES_OPT_IN if opt_in else PR_TYPES,
        "ci_setup": ci_setup.block(config, MARKER_IF if opt_in else ""),
        "runs_on": ci_setup.runs_on(config),
        "marker_rule": (" If you open or edit a PR, add the line `Profile: <id>` to the PR body, "
                        "or the label `cornerstone`. The G3 workflow skips a PR with neither."
                        if opt_in else ""),
        "specialists_input": (" Also read the specialist findings that `.cornerstone/specialists.md` "
                              "lists." if specialists.listed(config) else ""),
        "k6_tail": " The paths are:" if no_k6 else " Check K6 fails the commit in CI:",
        "k6_checks_commit": "" if no_k6 else " Check K6 checks the commit."})
    problems = framework_check.ci_env_problems(config)
    if problems:
        raise RenderError(f"{CONFIG}: {problems[0]}")
    values["all_checks_env"] = all_checks_env(config)
    values.update(_path_values(config, harness_dirs))
    _merge_adapter_values(values, adapter, config)
    return {key: value for key, value in values.items() if "TODO(" not in value}


def _path_values(config: dict[str, Any], harness_dirs: list[str] | None) -> dict[str, str]:
    """Return the plan, report, spec, and protected-path values."""
    plans = one_folder(_get(config, "paths.plans"))
    reports = one_folder(_get(config, "paths.reports"), "reports")
    # '{id}' (#146): the role text names the ticket folder, and the hook matches each ticket folder.
    values = {
        "paths_plans": plans.replace(specs.TICKET_ID, "<ticket-id>"),
        "paths_plans_all": plans.replace(specs.TICKET_ID, "*"),
        "paths_specs": one_folder(_get(config, "paths.specs"), "specs"),
        "paths_reports": reports.replace(specs.TICKET_ID, "<ticket-id>"),
        "plans_json": json.dumps([plans.replace(specs.TICKET_ID, "*")]),
        "reports_json": json.dumps([reports.replace(specs.TICKET_ID, "*")]),
    }
    always = list(harness_dirs or []) + CORE_PROTECTED  # harness folders hold its settings (D76)
    values["harness_json"] = json.dumps(always)
    tests = list(_get(config, "paths.tests") or [])
    checks = list(_get(config, "paths.checks") or [])
    if tests and checks:
        values["tests_json"] = json.dumps(tests)
        protected = tests + checks + always + [values["paths_specs"]]
        values["protected_json"] = json.dumps(sorted(set(protected)))
    return values


def adapter_values(harness: Path, config: dict[str, Any]) -> dict[str, str]:
    """Load the optional template values of an adapter. No values file gives an empty map."""
    path = harness / "values.py"
    if not path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location(f"stone_adapter_values_{harness.name}", path)
    if spec is None or spec.loader is None:
        raise RenderError(f"{path}: cannot load the adapter values.")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (OSError, ImportError, SyntaxError) as error:
        raise RenderError(f"{path}: the adapter values failed to load: {error}") from error
    function = getattr(module, "values", None)
    if not callable(function):
        raise RenderError(f"{path}: the adapter values file has no callable 'values'.")
    values = function(config)
    if not isinstance(values, dict):
        raise RenderError(f"{path}: 'values' must return a dict.")
    return {key: str(value) for key, value in values.items()}


def _merge_adapter_values(values: dict[str, str], adapter: Path | None,
                          config: dict[str, Any]) -> None:
    """Merge adapter-owned values without letting them replace a core value."""
    extra = adapter_values(adapter, config) if adapter else {}
    for key, value in extra.items():
        if key in values:
            raise RenderError(f"The adapter value '{key}' reuses a core template key. "
                              "The adapter must use another name.")
        values[key] = value


def ticket_values(config: dict[str, Any]) -> dict[str, str]:
    """Return the neutral ticket source for the role files and the hook (#137)."""
    section = config.get("tickets")
    section = section if isinstance(section, dict) else {}
    if section.get("source") != "file" or not section.get("path"):
        return {"ticket_location": "", "tickets_json": json.dumps(""),
                "shaper_write": "Write the answers into the ticket fields. Do not invent a requirement.",
                "shaper_end": "Use `Bash` only to read the ticket with the issue CLI. "
                              "Do not change files in the repo."}
    path = str(section["path"])
    return {"ticket_location": f" The ticket is the file `{path}`. `{{id}}` is the ticket ID.",
            "tickets_json": json.dumps(path),
            "shaper_write": "Write the answers into the Definition of Ready section of the ticket "
                            "file. Do not invent a requirement.",
            "shaper_end": "Change only the ticket file. A hook blocks the file tools on other "
                          "paths. Use `Bash` only to read files.\n\n" + SHAPER_FORM}


def commit_settings(config: dict[str, Any]) -> dict[str, str]:
    section = config.get("commits")
    section = section if isinstance(section, dict) else {}
    return {**COMMIT_DEFAULTS, **{key: str(value) for key, value in section.items() if value}}


def commit_values(config: dict[str, Any], role: str) -> dict[str, str]:
    """Return the commit step of a role (#121). The default tells the agent to keep all trailers in one block (D160)."""
    settings = commit_settings(config)
    by, trailers = settings["by"], settings["trailers"]
    actor = "agent" if by == "agent" else "human"
    note = f'`git notes --ref=cornerstone add -m "Role: {role}" -m "Actor: {actor}" HEAD`'
    block = (" Put all trailers, also `Co-Authored-By`, in one block at the end of the message. "
             "Put one blank line before the block. Put no blank line inside the block.")
    if by == "agent":
        text = {"commit": f"Commit with the trailers `Role: {role}` and `Actor: {actor}`." + block,
                "notes": f"Commit with no trailers. Then record the role with {note}.",
                "none": "Commit with no trailers and no git notes."}[trailers]
    else:
        text = {"commit": "Do not commit. End with a proposed commit message that has the "
                          f"trailers `Role: {role}` and `Actor: {actor}`." + block,
                "notes": "Do not commit. End with a proposed commit message. Also give "
                         f"the command that records the role, for the human to run: {note}.",
                "none": "Do not commit. End with a proposed commit message with no trailers."}[trailers]
    if settings.get("message_format"):
        text += f" Follow the commit message format in `{settings['message_format']}`."
    return {"commit_step": text,
            "commit_failing_test": ("Commit the\nfailing test." if by == "agent"  # the break keeps the line wrap
                                    else "Keep the failing test.")}


def apply_overrides(root: Path, profiles: list[dict[str, Any]],
                    today: dt.date) -> list[dict[str, Any]]:
    """Apply the profile override files of the repo (layer 4, D85)."""
    found = {override.profile: override for override in overrides.load(root)}
    return [overrides.apply(profile, found[profile["id"]], today) if profile["id"] in found
            else profile for profile in profiles]


def _registry(framework: Path, config: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    """Return the adapter folder and its component list."""
    harness = framework / "adapters" / config["harness"]
    path = harness / "components.yaml"
    if not path.exists():
        raise RenderError(f"The harness '{config['harness']}' has no components.yaml. "
                          "Render supports only adapters with templates.")
    return harness, yaml.safe_load(path.read_text(encoding="utf-8"))


def _adapter_status(registry_doc: dict[str, Any], harness_name: str,
                    allow_eval_only: bool) -> None:
    """Raise when the adapter status is not valid, or when render must refuse it."""
    status = str(registry_doc.get("status") or "full")
    if status not in {"full", "eval-only"}:
        raise RenderError(f"The adapter status '{status}' is not valid. Use 'full' or 'eval-only'.")
    if status == "eval-only" and not allow_eval_only:
        raise RenderError(f"The harness '{harness_name}' is eval-only. stone render needs an "
                          "adapter with templates. Use stone eval.")


def check_config(config: dict[str, Any], harness: Path) -> None:
    """Raise RenderError for the first problem of the config values that render reads."""
    problems = (framework_check.path_pattern_problems(config, harness) + code_index.problems(config)
                + context_guard.problems(config) + command_guard.problems(config))
    if problems:
        raise RenderError(f"{CONFIG}: {problems[0]}")


def _default_role(config: dict[str, Any]) -> str:
    """Return the role of a session with no role. From 1.13.0 the protected-path hook does not limit it (D162)."""
    open_default = approvals.one_yes(config) and "protected_paths" in approvals.agent_steps(config)
    return "none" if open_default else "implementer"


def _role_values(config: dict[str, Any], registry_doc: dict[str, Any], harness_dirs: list[str]) -> dict[str, str]:
    """Return the values of the K6 check and of the protected-path hook."""
    classes = {"tests": [str(item) for item in _get(config, "paths.tests") or []],
               "checks": [str(item) for item in _get(config, "paths.checks") or []],
               "harness": [str(item) for item in registry_doc.get("protected_dirs") or []] + CORE_PROTECTED,
               "instructions": ([str(item) for item in registry_doc.get("instruction_files") or []]
                                if config.get("protect_instruction_files") is True else []),
               "specs": [one_folder(_get(config, "paths.specs"), "specs")]}
    everything = sorted(set(sum(classes.values(), []) + harness_dirs + CORE_PROTECTED))
    return {**approvals.role_values(config, classes, everything), "default_role": _default_role(config)}


def build_components(framework: Path, config: dict[str, Any], root: Path | None = None,
                     today: dt.date | None = None,
                     allow_eval_only: bool = False) -> list[Component]:
    harness, registry_doc = _registry(framework, config)
    _adapter_status(registry_doc, config["harness"], allow_eval_only)
    registry = registry_doc["components"]
    harness_dirs = [str(item) for item in registry_doc.get("protected_dirs") or []]
    instruction_files = [str(item) for item in registry_doc.get("instruction_files") or []]
    protect = config.get("protect_instruction_files") is True  # opt-in in 1.x (D87)
    if protect:
        harness_dirs += instruction_files
    model_profile = yaml.safe_load(
        (harness / "models" / f"{config['model_profile']}.yaml").read_text(encoding="utf-8"))
    if model_profile.get("status") != "active":
        print(f"warning: model profile {model_profile['id']} has status "
              f"'{model_profile.get('status')}', not 'active'", file=sys.stderr)
    check_config(config, harness)
    adapter_roles = {entry["role"] for entry in registry if entry["kind"] == "role"}
    profiles = load_profiles(framework, config["profiles"], adapter_roles)
    if root is not None:
        profiles = apply_overrides(root, profiles, today or dt.date.today())
    defaults = model_profile["defaults"]
    model_values = {**_role_values(config, registry_doc, harness_dirs), **{name: str(defaults[name])
                    for name in MODEL_VALUES if defaults.get(name) not in (None, "")}}

    # With `commits.trailers: none`, K6 cannot read a role, so it is not rendered (#121).
    off = ({entry["id"] for entry in registry if entry.get("needs_trailers")}
           if commit_settings(config)["trailers"] == "none" else set())
    if off:
        print("warning: commits.trailers is none. K6 cannot run, so it is not rendered. "
              "Nothing checks that an implementer commit leaves the protected paths.",
              file=sys.stderr)
    # K22 reads the instruction files, so it renders only with the key on (D89).
    off |= {entry["id"] for entry in registry if entry.get("needs_instruction_files") and not protect}
    off |= context_guard.off_ids(registry, config) | command_guard.off_ids(registry, config)  # D115, D145
    text = config.get("instruction_text") if isinstance(config.get("instruction_text"), dict) else {}
    model_values |= {"instruction_files_json": json.dumps(instruction_files),
                     "instruction_hosts_json": json.dumps(sorted(str(host).lower().rstrip(".")
                                                                for host in text.get("hosts") or [])),
                     "instruction_packages_json": json.dumps(sorted(text.get("packages") or []))}

    # A component with `ci_step` adds a step to the G3 workflow, only if it is rendered.
    steps: dict[str, str | None] = {step_name(entry["id"]): None
                                    for entry in registry if entry.get("ci_step")}
    limits_json = json.dumps(size_limits(config, profiles), sort_keys=True)
    base_values = {**template_values(config, "", harness_dirs, harness), **model_values,
                   "size_limits_json": limits_json}
    for entry in registry:
        if entry.get("ci_step") and needed(entry, profiles) and entry["id"] not in off:
            steps[step_name(entry["id"])] = substitute(harness, entry["ci_step"], base_values,
                                                       steps, config)

    local = config.get("delivery", "ci") == "local"
    components = []
    for entry in registry:
        if "trigger" in entry or not needed(entry, profiles) or entry["id"] in off:
            continue
        if local and entry["kind"] == "ci-job":
            continue  # delivery: local writes no workflow file
        model = defaults["role_models"].get(entry.get("role", ""), "")
        values = {**template_values(config, model, harness_dirs, harness), **model_values,
                  "size_limits_json": limits_json,
                  **{name: step for name, step in steps.items() if step is not None}}
        effort = (defaults.get("effort") or {}).get(entry.get("role", ""), "")
        values["effort_line"] = f"\neffort: {effort}" if effort else ""  # D63: the effort of the role
        values.update(commit_values(config, entry.get("role", "")))
        values["trailers_json"] = json.dumps(commit_settings(config)["trailers"])
        for block in BLOCKS:
            values.setdefault(block, "")
        if entry.get("steps"):
            values["check_steps"] = render_steps(harness, entry["steps"], profiles, values, config)
        content, owned = render_entry(harness, entry, values, steps, config, registry_doc.get("permission_actions"))
        components.append(Component(entry["id"], entry["kind"], entry["purpose"],
                                    entry["principle"], entry["eval"],
                                    {entry["target"]: content}, entry.get("merge") == "json", owned))
    if specialists.listed(config):
        components.append(Component(
            "doc.specialists", "doc", "Specialist reviews: the list, the triggers, and the order.",
            ["P2"], "", {specialists.DOC: specialists.document(config)}))
    try:
        components.extend([] if local else trigger_components(framework, harness, registry_doc, profiles, config,
                                             defaults["role_models"], components))
    except triggers.TriggerError as error:
        raise RenderError(str(error)) from None
    return components + file_components(registry_doc, config, profiles, framework, root)


def file_components(registry_doc: dict[str, Any], config: dict[str, Any], profiles: list[dict[str, Any]],
                    framework: Path, root: Path | None) -> list[Component]:
    """Return the components that are not in the adapter list: the coordinator rules and the packs."""
    return (coordinator_components(config, profiles, registry_doc) + hook_components(config)
            + pack_components(registry_doc, config, framework, root))


def hook_components(config: dict[str, Any]) -> list[Component]:
    """Return the git pre-push hook that runs `stone verify`, from framework_version 1.12.0 (D142)."""
    if not framework_at_least(config["framework_version"], hooks.SINCE):
        return []
    return [Component(hooks.ID, "hook", hooks.PURPOSE, ["P6"], "", {hooks.PATH: hooks.script()})]


def coordinator_components(config: dict[str, Any], profiles: list[dict[str, Any]],
                           registry_doc: dict[str, Any]) -> list[Component]:
    """Return the rules file for the sessions of a coordinator, from framework_version 1.10.0 (D137)."""
    if coordinator_rules.off(config) or not framework_at_least(config["framework_version"],
                                                               coordinator_rules.SINCE):
        return []
    checks = {check for profile in profiles for check in profile["checks"]}
    limits = size_limits(config, profiles)
    protected = sorted(set(list(_get(config, "paths.tests") or []) + list(_get(config, "paths.checks") or [])
                           + [str(item) for item in registry_doc.get("protected_dirs") or []]
                           + CORE_PROTECTED))
    text = coordinator_rules.document(config, checks, protected, min(limits.values()) if limits else None,
                                      commit_settings(config)["trailers"] != "none")
    return [Component("doc.coordinator-rules", "doc", coordinator_rules.PURPOSE, ["P6", "P10"], "",
                      {coordinator_rules.DOC: text})]


def pack_components(registry_doc: dict[str, Any], config: dict[str, Any], framework: Path,
                    root: Path | None) -> list[Component]:
    """Return one component for each pack that has a skill that is on (D129).

    Packs are on by default from `framework_version` 1.8.0. `packs: none` turns all of them off.
    """
    skills_dir = registry_doc.get("skills_dir")
    if (not skills_dir or packs.off(config) or not packs.folder(framework).is_dir()
            or not framework_at_least(config["framework_version"], PACKS_SINCE)):
        return []
    owned = packs.old_files(load_manifest(root)) if root is not None else set()
    return [Component(f"{packs.PREFIX}{source}", "pack", f"{len(found)} skill{'' if len(found) == 1 else 's'} of the {source} pack.",
                      ["P4"], "", {path: body for paths in found.values() for path, body in paths.items()},
                      skills=found, skills_dir=skills_dir)
            for source, found in packs.sources(root, framework, config, skills_dir, owned).items()]


def _render_pack(root: Path, component: Component, old: dict[str, Any] | None, config: dict[str, Any],
                 today: dt.date, tested: dict[str, list[str]], result: Result,
                 to_write: dict[str, str]) -> dict[str, Any]:
    """Plan the skills of one pack. Add its files to write, remove, and report. Return its manifest entry."""
    plan = packs.plan(root, component.skills, component.skills_dir, old)
    to_write.update(plan.write)
    result.executable.update(path for path, body in plan.write.items() if body.startswith("#!"))
    result.removed.extend(plan.remove)
    result.drift.extend(plan.drift)
    result.kept.extend(plan.kept)
    result.notes.append(f"{component.id}: {plan.wrote} skills written, {plan.skipped} skipped, "
                        f"{len(plan.drift)} changed by a person")
    return _manifest_entry(component, old, config, today, tested, plan.hashes)


def check_permission_actions(entry: dict[str, Any], content: str, actions: list[str]) -> None:
    """Refuse a rule in the `permissions` list of a role file with an action that the adapter does not list."""
    rules = split_frontmatter(content)[0].get("permissions") or []
    for rule in rules if isinstance(rules, list) else []:
        action = rule.get("action") if isinstance(rule, dict) else rule
        if action not in actions:
            raise RenderError(f"The template {entry['template']} has the permission action "
                              f"'{action}'. The adapter allows only: {', '.join(map(str, actions))}.")


def render_entry(harness: Path, entry: dict[str, Any], values: dict[str, str],
                 steps: dict[str, str | None], config: dict[str, Any],
                 actions: list[str] | None = None) -> tuple[str, list[str]]:
    """Fill the template of one component, with the code index parts that it takes (D111).

    Return the content and the keys of the code index entries that it holds. With `actions`, refuse
    a role file rule with another permission action (D118).
    """
    if entry.get("reads_code"):
        values["code_index_rule"] = code_index.role_block(config)
    content = substitute(harness, entry["template"], values, steps, config)
    if actions is not None and entry["kind"] == "role":
        check_permission_actions(entry, content, actions)
    owned: list[str] = []
    if entry.get("code_index_part"):
        content, owned = add_code_index(harness, entry["code_index_part"], content, config)
    content, added = add_guard_parts(harness, entry, content, config)
    return content, owned + added


def add_guard_parts(harness: Path, entry: dict[str, Any], content: str,
                    config: dict[str, Any]) -> tuple[str, list[str]]:
    """Merge the optional settings parts of the guards and the plugin (D114, D131, D145)."""
    owned: list[str] = []
    wanted = (("context_guard_part", bool(context_guard.limit(config))),
              ("command_guard_part", command_guard.mode(config) != "none"),
              ("accessibility_part", not accessibility.off(config)
               and framework_at_least(config["framework_version"], ACCESSIBILITY_SINCE)))
    for key, on in wanted:
        if entry.get(key) and on:
            content, added = add_part(harness, entry[key], content, config)
            owned += added
    return content, owned


def add_code_index(harness: Path, part: str, content: str,
                   config: dict[str, Any]) -> tuple[str, list[str]]:
    """Merge the permission and the build hook of the code index into a JSON fragment (D111).

    Return the fragment and the keys of the entries of the part, or no keys with `code_index: none`.
    """
    index = code_index.settings(config)
    if index is None:
        return content, []
    values = {f"code_index_{key}_json": json.dumps(value)[1:-1] for key, value in index.items()}
    data = json.loads(content)
    owned = json.loads(fill(template_file(harness, part).read_text(encoding="utf-8"),
                            part, values, config))
    if index["command"] == code_index.DEFAULT["command"]:
        owned["env"] = dict(code_index.TELEMETRY_OFF)  # the default indexer sends statistics (D135)
    _merge(data, owned)
    return json.dumps(data, indent=2) + "\n", _entry_keys(owned)


def add_part(harness: Path, part: str, content: str,
             config: dict[str, Any]) -> tuple[str, list[str]]:
    """Merge a fixed JSON fragment into a JSON fragment (D114). Return it and the keys of its entries."""
    data = json.loads(content)
    owned = json.loads(fill(template_file(harness, part).read_text(encoding="utf-8"),
                            part, {}, config))
    _merge(data, owned)
    return json.dumps(data, indent=2) + "\n", _entry_keys(owned)


def trigger_components(framework: Path, harness: Path, registry_doc: dict[str, Any],
                       profiles: list[dict[str, Any]], config: dict[str, Any],
                       role_models: dict[str, str], rendered: list[Component]) -> list[Component]:
    """Return one workflow for each profile trigger that is not `command` (D31).

    If the adapter sets `ci_role`, each workflow runs a read-only copy of the role file, and render
    also returns that copy once for each role (D119). A schedule workflow holds the result of the
    peak check of the model rates.
    """
    entries = {entry["trigger"]: entry for entry in registry_doc["components"] if "trigger" in entry}
    found = triggers.profile_triggers(profiles)
    ci = ci_role.settings(registry_doc)
    rates = triggers.load_rates(harness)
    # A value that one entry sets is empty in the others, so each template can use it.
    defaults = {key: "" for entry in entries.values() for key in (entry.get("values") or {})}
    defaults |= {"ci_agent": "", "peak_notice": ""}
    components, targets, copies = [], [], {}
    for trigger in triggers.supported(found, set(entries)):
        entry = entries[trigger.key]
        values = template_values(config, "", adapter=harness)
        values.update(defaults)
        values.update({key: str(value) for key, value in (entry.get("values") or {}).items()})
        values.update(triggers.values(trigger, found, role_models))
        role = trigger.profile["roles"][0]
        if ci:
            values["ci_agent"] = ci_role.agent_id(ci, role)
            if role not in copies:
                copies[role] = _ci_role_component(ci, role, rendered)
        values["peak_notice"] = _peak_notice(trigger, values, rates)
        component_id = f"{entry['id']}.{trigger.profile['id']}"
        target = fill(entry["target"], entry["template"], values, config)
        targets.append((trigger.text, target))
        components.append(Component(component_id, entry["kind"], entry["purpose"],
                                    entry["principle"], entry["eval"],
                                    {target: fill(_trigger_text(framework, harness, entry, trigger),
                                                  entry["template"], values, config)}))
    triggers.check_targets(targets)
    return components + list(copies.values())


def _trigger_text(framework: Path, harness: Path, entry: dict[str, Any],
                  trigger: triggers.Trigger) -> str:
    """Return the template of one trigger workflow with its parts and the profile steps."""
    text = template_file(harness, entry["template"]).read_text(encoding="utf-8")
    for name, part in (entry.get("parts") or {}).items():
        text = triggers.insert_block(
            text, name, template_file(harness, part).read_text(encoding="utf-8"))
    steps = triggers.prompt_steps(framework, trigger).replace("$", "$$")
    return triggers.insert_block(text, "profile_steps", steps)


def _peak_notice(trigger: triggers.Trigger, values: dict[str, str],
                 rates: dict[str, Any] | None) -> str:
    """Return the peak check line of a schedule workflow. Print a warning if a fire time is in a peak."""
    if trigger.key != "schedule":
        return ""
    notice = triggers.peak_notice(values["cron"], values["model"], rates)
    if notice.startswith("WARNING"):
        print(f"warning: profile {trigger.profile['id']}: {notice[len('WARNING: '):]}", file=sys.stderr)
    return notice


def _ci_role_component(ci: dict[str, Any], role: str, rendered: list[Component]) -> Component:
    """Return the read-only CI copy of the role file that render made for a role (D119)."""
    source = next((item for item in rendered if item.id == f"role.{role}"), None)
    if source is None or len(source.files) != 1:
        raise triggers.TriggerError(f"The trigger needs the role file of the {role}, and render "
                                    "made none. Check the roles of the profile.")
    target, content = ci_role.derive(ci, role, next(iter(source.files.values())))
    return Component(f"role-ci.{role}", "role",
                     f"Run the {role} in a CI job with read, grep, and glob only (D119).",
                     ["P2", "P6"], "", {target: content})


def _skip_step(step: dict[str, Any], need: list[str], config: dict[str, Any]) -> bool:
    """True if no profile needs the step, or the config or the framework tag leaves it out."""
    if not need:
        return True
    if step.get("needs") == "specialists" and not specialists.listed(config):
        return True
    if step.get("needs") == "oracles" and config.get("oracles") == "none":
        return True  # `oracles: none` turns the check off (D130)
    if step.get("needs") == "testing" and config.get("testing") == "none":
        return True  # `testing: none` turns K27 off (D163)
    since = STEP_SINCE.get(step["id"])  # the installed stone must have the command (D90, D93, D121, D130)
    return bool(since and not framework_at_least(config.get("framework_version"), since))


def render_steps(harness: Path, steps: list[dict[str, Any]], profiles: list[dict[str, Any]],
                 values: dict[str, str], config: dict[str, Any]) -> str:
    """Return the optional steps that a selected profile needs, as one block of lines (D29).

    A step with a `command` needs that key in `commands` of the repo config. If the key has no
    value, render skips the step and warns: the profile lists the check, but the repo cannot run it.
    A step with `needs: specialists` renders only if the repo config has specialists (D66).
    """
    blocks = []
    for step in steps:
        need = profiles_that_need(step, profiles)
        if _skip_step(step, need, config):
            continue
        step_values = dict(values, step_name=step.get("name", step["id"]))
        command = step.get("command")
        if command:
            if f"command_{command}" not in values:
                check = (step.get("when") or {}).get("check", step["id"])
                subject = (f"profile {need[0]} lists" if len(need) == 1
                           else f"profiles {', '.join(need)} list")
                print(f"warning: {subject} {check}, but {CONFIG} has no "
                      f"commands.{command}. The G3 workflow has no {check} step. Add the "
                      "command and render again.", file=sys.stderr)
                continue
            step_values["step_command"] = values[f"command_{command}"]
            step_values["step_env"] = all_checks_env(config, command)
        text = substitute(harness, step["template"], step_values, {}, config)
        blocks.append("\n" + text.rstrip("\n"))
    return "\n".join(blocks)


def gate_condition(config: dict[str, Any], opt_in: bool) -> str:
    """Return the `if:` line of the K6, K7, K14, and K20 steps (#164). Empty: they always run."""
    parts = ["steps.marker.outputs.cornerstone == 'true'"] if opt_in else []
    # A GitHub expression string uses single quotes. Two single quotes stand for one.
    bases = " || ".join("github.base_ref == '{}'".format(name.replace("'", "''"))
                        for name in _get(config, "ci.branches") or [])
    if bases:
        parts.append(f"({bases})" if parts and " || " in bases else bases)
    return f"        if: {' && '.join(parts)}" if parts else ""


def step_name(component_id: str) -> str:
    """Return the placeholder of a component's G3 step: `check.k15` gives `ci_step_check_k15`."""
    return "ci_step_" + re.sub(r"[^a-z0-9]", "_", component_id.lower())


def substitute(harness: Path, template_name: str, values: dict[str, str],
               steps: dict[str, str | None], config: dict[str, Any]) -> str:
    """Fill one template. Remove the line of each step that is not rendered, or empty block."""
    template = template_file(harness, template_name).read_text(encoding="utf-8")
    for name, step in steps.items():
        if step is None:
            template = template.replace(f"${name}\n", "").replace(f"${{{name}}}\n", "")
    for block in BLOCKS:
        if not values.get(block):
            template = re.sub(rf"^\$(?:{block}|\{{{block}\}})\n", "", template, flags=re.M)
    return fill(template, template_name, values, config)


def fill(template: str, template_name: str, values: dict[str, str],
         config: dict[str, Any]) -> str:
    """Substitute the values into a template text. Name the missing fact in the error."""
    try:
        return Template(template).substitute(values)
    except ValueError as error:
        raise RenderError(f"The template {template_name} is not valid: {error}.") from None
    except KeyError as error:
        name = error.args[0]
        if name in MODEL_VALUES:
            raise RenderError(f"The template {template_name} needs '${name}'. Add "
                              f"defaults.{name} to the model profile "
                              f"{config['model_profile']}.") from None
        prefix, _, key = name.partition("_")
        hint = PLACEHOLDER_HINT.get(name, f"{CONFIG_SECTION.get(prefix, prefix)}.{key}")
        raise RenderError(f"The template {template_name} needs '${name}'. Add {hint} "
                          f"to {CONFIG}, without a TODO value.") from None


def add_months(day: dt.date, months: int) -> dt.date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def load_manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    return data or {"components": []}


def _disk_files(root: Path, paths: list[str]) -> dict[str, str]:
    """Return the content of each path that exists on disk."""
    return {path: (root / path).read_text(encoding="utf-8")
            for path in paths if (root / path).exists()}


def _file_state(disk: dict[str, str], component: Component, old: dict[str, Any] | None) -> str:
    if disk == component.files:
        return "skipped"
    if not disk or (old and len(disk) == len(component.files)
                    and content_hash(disk) == old["hash"]):
        return "wrote"  # new, or unchanged since the last render
    if disk.keys() == component.files.keys() and all(
            form.same_form(path, text, component.files[path]) for path, text in disk.items()):
        return "skipped"  # a person changed the form only, for example with a format on save
    return "drift"  # a person changed, removed, or wrote a generated file


def _contains(data: Any, fragment: Any) -> bool:
    if isinstance(fragment, dict):
        return isinstance(data, dict) and all(
            key in data and _contains(data[key], value) for key, value in fragment.items())
    if isinstance(fragment, list):
        return isinstance(data, list) and all(item in data for item in fragment)
    return data == fragment


def _merge(data: dict[str, Any], fragment: dict[str, Any]) -> None:
    for key, value in fragment.items():
        if isinstance(value, dict):
            _merge(data.setdefault(key, {}), value)
        elif isinstance(value, list):
            items = data.setdefault(key, [])
            items.extend(item for item in value if item not in items)
        else:
            data[key] = value


SCALAR_ARRAY = re.compile(r'^([ \t]*)(.*)\[\n((?:[ \t]*(?:"(?:[^"\\\n]|\\.)*"|[-\w.+]+),?\n)+)'
                          r'[ \t]*\](,?)$', re.M)
JSON_WIDTH = 80  # the print width of a formatter with default options (D96)


def _short_arrays(text: str) -> str:
    """Put each short array of plain values on one line, as a formatter does (D96)."""
    def join(match: re.Match[str]) -> str:
        items = ", ".join(line.strip().rstrip(",") for line in match[3].splitlines())
        line = f"{match[1]}{match[2]}[{items}]{match[4]}"
        return line if len(line) <= JSON_WIDTH else match[0]
    return SCALAR_ARRAY.sub(join, text)


def _json_indent(text: str) -> str:
    """Return the indent of the first indented line of a JSON text: a tab, or N spaces."""
    for line in text.splitlines():
        stripped = line.lstrip(" \t")
        if stripped and stripped != line:
            return line[:len(line) - len(stripped)]
    return "  "


def _entry_keys(part: Any, path: str = "") -> list[str]:
    """Return a key for each list item and each plain value of a JSON part: its path and a short hash (D111, D131)."""
    if isinstance(part, dict):
        return [key for name, value in part.items() for key in _entry_keys(value, f"{path}/{name}")]
    if isinstance(part, list):
        return [f"{path}={_item_hash(item)}" for item in part]
    return [f"{path}={_item_hash(part)}"] if path.count("/") > 1 else []


def _item_hash(item: Any) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _remove(data: dict[str, Any], owned: set[str], path: str = "") -> bool:
    """Remove each list item whose key is in owned. Return True if one was removed."""
    removed = False
    for name in list(data):
        here, value = f"{path}/{name}", data[name]
        if isinstance(value, dict):
            changed = _remove(value, owned, here)
        elif isinstance(value, list):
            items = [item for item in value if f"{here}={_item_hash(item)}" not in owned]
            changed, data[name] = len(items) < len(value), items
        elif path.count("/") >= 1 and f"{here}={_item_hash(value)}" in owned:
            del data[name]  # a plain value that render wrote and nobody changed (D131)
            removed = True
            continue
        else:
            continue
        if changed and not data[name]:
            del data[name]  # render made it, and render removed all of it
        removed |= changed
    return removed


def _merge_json(root: Path, path: str, fragment_text: str,
                old: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Return (the file has the fragment, the file text with the fragment merged in).

    The merged text keeps the indent and the final newline state of the existing file (D70).
    First it removes the entries that the old manifest entry owns and the fragment no longer has (D111).
    """
    target = root / path
    text = target.read_text(encoding="utf-8") if target.exists() else ""
    try:
        data = json.loads(text) if text else {}
    except json.JSONDecodeError as error:
        raise RenderError(f"{path} is not valid JSON: {error}. Fix the file.") from None
    fragment = json.loads(fragment_text)
    owned = set((old or {}).get("owned") or []) - set(_entry_keys(fragment))
    removed = _remove(data, owned)
    present = _contains(data, fragment) and not removed
    _merge(data, fragment)
    newline = "\n" if not text or text.endswith("\n") else ""
    return present, _short_arrays(json.dumps(data, indent=_json_indent(text))) + newline


def _manifest_entry(component: Component, old: dict[str, Any] | None, config: dict[str, Any],
                    today: dt.date, tested: dict[str, list[str]],
                    skill_hashes: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "id": component.id,
        "kind": component.kind,
        "purpose": component.purpose,
        "principle": component.principle,
        "source": "framework",
        "owner": (old or {}).get("owner") or config["owners"]["default"],
        "eval": component.eval,
        "models_tested": tested.get(component.id, []),  # from evals/results/ (D50)
        "added": str(old["added"]) if old else today.isoformat(),
        "review_by": str(old["review_by"]) if old else add_months(today, REVIEW_MONTHS).isoformat(),
        "files": sorted(component.files),
        "hash": component.hash,
    } | ({"owned": component.owned} if component.owned else {}) \
      | ({"skills": dict(sorted(skill_hashes.items()))} if skill_hashes else {})


def render(root: Path, framework: Path | None = None, dry_run: bool = False,
           today: dt.date | None = None, allow_eval_only: bool = False) -> Result:
    """Render all components. Raise RenderError before any write if an input is not valid."""
    framework = framework or root / "framework"
    today = today or dt.date.today()
    config = load_config(root, framework)
    findings = framework_check.check_overrides(root, framework, today)
    if findings:
        raise RenderError(f"{findings[0].path}: {findings[0].message}")
    warn_old_framework(config["framework_version"])
    components = build_components(framework, config, root, today, allow_eval_only)
    warn_about_repo(root, framework, config, components)
    manifest = load_manifest(root)
    old_entries = {entry["id"]: entry for entry in manifest.get("components", [])}

    tested = results.result_models(root)
    result = Result()
    entries = [entry for entry in manifest.get("components", [])
               if entry.get("source") == "repo"
               and not entry["id"].startswith(specialists.ID_PREFIX)]  # from the config, below
    for spec in specialists.listed(config):
        entry_id = specialists.ID_PREFIX + spec["id"]
        if not spec.get("eval"):
            print(f"warning: {entry_id} has no eval plan (P5). Set 'eval' in its config.",
                  file=sys.stderr)
        entries.append(specialists.manifest_entry(spec, old_entries.get(entry_id), config, today,
                                                  add_months(today, REVIEW_MONTHS)))
    to_write: dict[str, str] = {}
    for component in components:
        old = old_entries.get(component.id)
        paths = sorted(component.files)
        if component.skills:
            entries.append(_render_pack(root, component, old, config, today, tested, result, to_write))
            continue
        if component.merge:
            present, merged = _merge_json(root, paths[0], component.files[paths[0]], old)
            write = {paths[0]: merged}
            state = ("skipped" if present
                     else "drift" if old and old["hash"] == component.hash  # entry removed
                     else "wrote")
        else:
            write = component.files
            state = _file_state(_disk_files(root, paths), component, old)
        getattr(result, state).extend(paths)
        if state == "wrote":
            to_write.update(write)
        if state == "drift":
            if old:
                entries.append(old)
            continue
        entries.append(_manifest_entry(component, old, config, today, tested))
    rendered_ids = {component.id for component in components}
    for entry_id, entry in packs.retire_old(root, old_entries, rendered_ids, result.removed, result.kept).items():
        if entry.get("source") != "repo" and entry_id not in rendered_ids:
            print(f"stale {entry_id}: no longer rendered. Delete its files by hand.",
                  file=sys.stderr)

    new_manifest = {"framework_version": str(config["framework_version"]),
                    "components": sorted(entries, key=lambda entry: entry["id"])}
    manifest_text = form.dump_yaml(new_manifest)
    manifest_path = root / MANIFEST
    disk_text = manifest_path.read_text(encoding="utf-8") if manifest_path.exists() else ""
    old_form = yaml.safe_dump(new_manifest, sort_keys=False, allow_unicode=True)  # before 1.5.0
    if disk_text in ("", old_form) or not form.same_form(str(MANIFEST), disk_text, manifest_text):
        to_write[str(MANIFEST)] = manifest_text
        result.wrote.append(str(MANIFEST))
    else:
        result.skipped.append(str(MANIFEST))

    _print_result(result, dry_run)
    if config.get("delivery", "ci") == "local":
        print("warning: delivery is local. No workflow file was written, so G3 runs on this "
              "machine only. Run 'stone gate' and paste its output in the PR.", file=sys.stderr)
        missing = not_ignored(root, ignore_patterns(config, components))
        if missing:
            print("Add these lines to .git/info/exclude:", file=sys.stderr)
        for pattern in missing:
            print(f"  {pattern}", file=sys.stderr)
    if not dry_run:
        _write(root, to_write, frozenset(result.executable))
        _delete_files(root, result.removed)
    return result


def _print_result(result: Result, dry_run: bool) -> None:
    wrote_label = "would write" if dry_run else "wrote"
    for label, paths in ((wrote_label, result.wrote), ("skipped", result.skipped),
                         ("drift", result.drift), ("would remove" if dry_run else "removed", result.removed)):
        for path in paths:
            print(f"{label} {path}", file=sys.stderr)
    for note in result.notes:
        print(note, file=sys.stderr)
    for name in result.kept:
        print(f"note: the pack skill {name} has changes of a person, so render keeps its files and "
              "no longer owns them.", file=sys.stderr)


def ignore_patterns(config: dict[str, Any], components: list[Component]) -> list[str]:
    """Return the git ignore patterns for the rendered files and the plan and report folders."""
    patterns = {"AGENTS.md", "constitution/", str(MANIFEST)}  # project-setup writes the first two
    for component in components:
        for path in component.files:
            top = path.split("/")[0]
            patterns.add(top + "/" if "/" in path else path)
    for key in ("plans", "specs", "reports"):
        patterns.add(specs.base_folder(one_folder(_get(config, f"paths.{key}"), key)))
    return sorted(patterns)


def not_ignored(root: Path, patterns: list[str]) -> list[str]:
    """Return the patterns that git does not ignore in root (#227).

    Ask git, so that anchored entries, parent folders, wildcards, .gitignore, and the global
    excludes file count. If git cannot answer (no repo, no git), return all the patterns.
    """
    try:
        out = subprocess.run(["git", "check-ignore", "--no-index", "--stdin", "-z"], cwd=root,
                             input="\0".join(patterns), capture_output=True, text=True,
                             check=False)
    except OSError:
        out = None
    if out is None or out.returncode not in (0, 1):  # 1: git ignores none of them
        print("note: git cannot check the ignore rules here, so all the lines show.",
              file=sys.stderr)
        return patterns
    ignored = set(out.stdout.split("\0"))
    return [pattern for pattern in patterns if pattern not in ignored]


def _delete_files(root: Path, paths: list[str]) -> None:
    """Delete each file, and each folder that it leaves empty. Keep the top folder of the path."""
    for path in paths:
        target = root / path
        target.unlink(missing_ok=True)
        for parent in target.parents:
            if len(parent.relative_to(root).parts) < 2 or any(parent.iterdir()):
                break
            parent.rmdir()


def _write(root: Path, files: dict[str, str], executable: frozenset[str] = frozenset()) -> None:
    written: list[str] = []
    for path, content in files.items():
        target = root / path
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            if path in executable or path == hooks.PATH:
                target.chmod(0o755)  # a pack script with a shebang line keeps its run bit. The git hook needs it.
        except OSError as error:
            raise RenderError(f"Cannot write {path}: {error}. Files written: {written}. "
                              "Run render again to complete the work.") from None
        written.append(path)
