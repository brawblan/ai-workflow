"""stone check-oracles: run each oracle on generated cases, and require a failure for each planted
fault (framework/checks.md, rule 6, D126).

An oracle file is a Python file in a folder that the repo config key 'oracles' lists. It defines:

- generate(rng) -> case: one input from a random.Random.
- model(case) -> expected: the correct result.
- code_under_test(case) -> actual: the result of the code that the oracle judges.
- FAULTS: a dict of fault name to (target, replacement). The check applies
  unittest.mock.patch(target, replacement), and restores the code after.
- SEED (optional): the seed of the cases. Default: DEFAULT_SEED.

A raised exception is a result too: two exceptions of the same type match.
"""

from __future__ import annotations

import copy
import importlib.util
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Callable
from unittest import mock

import yaml

CONFIG = Path(".cornerstone") / "config.yaml"
CONFIG_KEY = "oracles"
DEFAULT_FOLDER = "tests/oracles/"  # the folder when the key is not set (D130)
OFF = "none"  # the value that turns the check off (D130)
DEFAULT_CASES = 200
DEFAULT_SEED = 0
REQUIRED = ("generate", "model", "code_under_test")
MAX_REPR = 200


@dataclass(frozen=True)
class Line:
    """One output line. 'failed' is True if the line makes the check fail."""
    text: str
    failed: bool


class OracleError(Exception):
    """A problem with the repo config or an oracle file, with a message that says how to fix it."""


def oracle_value(root: Path) -> Any:
    """The value of the 'oracles' key in the repo config, or None if the key is not set."""
    path = root / CONFIG
    if not path.exists():
        return None
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise OracleError(f"{CONFIG}: cannot read the file: {error}") from error
    return config.get(CONFIG_KEY) if isinstance(config, dict) else None


def oracle_folders(root: Path) -> list[Path]:
    """The folders of the 'oracles' key in the repo config.

    Without the key, the folder is DEFAULT_FOLDER (D130). With the value 'none', no folder.
    """
    value = oracle_value(root)
    if value is None:
        return [root / DEFAULT_FOLDER]
    if value == OFF:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise OracleError(f"{CONFIG}: '{CONFIG_KEY}' must be none, or a list of folders, for "
                          f"example '{CONFIG_KEY}: [tests/oracles/]'.")
    return [root / item for item in value]


def oracle_files(folder: Path) -> list[Path]:
    """The oracle files of one folder: each .py file whose name does not start with '_'."""
    if not folder.is_dir():
        raise OracleError(f"{folder}: no such folder. Fix the '{CONFIG_KEY}' key in {CONFIG}, or "
                          "make the folder.")
    return sorted(path for path in folder.glob("*.py") if not path.name.startswith("_"))


def load_oracle(path: Path) -> ModuleType:
    """Import one oracle file, and test that it has the required names."""
    name = f"_stone_oracle_{abs(hash(str(path.resolve())))}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise OracleError("cannot import the file.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except (Exception, SystemExit) as error:  # an oracle file is user code, and it must not end the check
        raise OracleError(f"the import failed: {error!r}. Fix the oracle file.") from error
    missing = [item for item in REQUIRED if not callable(getattr(module, item, None))]
    if missing:
        raise OracleError(f"no function {', '.join(missing)}. Define "
                          "generate(rng), model(case), and code_under_test(case).")
    return module


def faults(module: ModuleType) -> dict[str, tuple[str, Any]]:
    """The planted faults of one oracle. An oracle with no fault is an error (rule 6)."""
    value = getattr(module, "FAULTS", None)
    if not isinstance(value, dict) or not value:
        raise OracleError("no FAULTS. Add a dict of fault name to (target, "
                          "replacement), with 1 fault or more.")
    for name, fault in value.items():
        if not (isinstance(fault, tuple) and len(fault) == 2 and isinstance(fault[0], str)):
            raise OracleError(f"fault {name!r} must be a (target, replacement) tuple, for "
                              "example ('package.module.function', replacement).")
    return value


def make_cases(module: ModuleType, count: int) -> list[Any]:
    """The generated cases, from the seed of the oracle file."""
    rng = random.Random(getattr(module, "SEED", DEFAULT_SEED))
    return [module.generate(rng) for _ in range(count)]


def _short(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= MAX_REPR else text[:MAX_REPR] + "..."


def outcome(function: Callable[[Any], Any], case: Any) -> tuple[str, Any]:
    """The result of one call: ('value', result) or ('raises', exception type name)."""
    try:
        return "value", function(copy.deepcopy(case))
    except (Exception, SystemExit) as error:  # the code under test can raise: compare the exception type
        return "raises", type(error).__name__


def first_mismatch(module: ModuleType, cases: list[Any]) -> str:
    """A text about the first case where the code and the model disagree, or '' if none."""
    for number, case in enumerate(cases):
        actual = outcome(module.code_under_test, case)
        expected = outcome(module.model, case)
        if actual != expected:
            return (f"case {number}: the code gave {_short(actual[1])} ({actual[0]}), the model "
                    f"gave {_short(expected[1])} ({expected[0]}). Input: {_short(case)}")
    return ""


def check_fault(module: ModuleType, cases: list[Any], label: str,
                name: str, fault: tuple[str, Any]) -> Line:
    """Apply one fault, run the oracle, and restore the code. A missed fault fails."""
    try:
        with mock.patch(fault[0], fault[1]):
            mismatch = first_mismatch(module, cases)
    except (AttributeError, ImportError) as error:
        return Line(f"fault {label}::{name}: FAIL: cannot patch {fault[0]!r}: {error}. Fix the "
                    "target of the fault.", True)
    if mismatch:
        return Line(f"fault {label}::{name}: caught at {mismatch.split(':')[0]}.", False)
    return Line(f"fault {label}::{name}: FAIL: the oracle missed the fault in {len(cases)} cases. "
                "Make the model or generate() stronger, so that a case shows the fault. Make sure "
                "that code_under_test() calls the patched target.", True)


def check_oracle(path: Path, root: Path, count: int) -> list[Line]:
    """The lines of one oracle file: one for the oracle, and one for each fault."""
    label = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
    try:
        module = load_oracle(path)
        planted = faults(module)
        cases = make_cases(module, count)
        mismatch = first_mismatch(module, cases)
    except OracleError as error:
        return [Line(f"oracle {label}: FAIL: {error}", True)]
    except (Exception, SystemExit) as error:  # generate() is user code: report each error
        return [Line(f"oracle {label}: FAIL: generate() failed: {error!r}. Fix the oracle file.",
                     True)]
    if mismatch:
        return [Line(f"oracle {label}: FAIL: {mismatch}. Fix the code. If the model is wrong, its "
                     "owner fixes the model.", True)] + [
            Line(f"fault {label}::{name}: skipped, the oracle fails on the code.", False)
            for name in planted]
    seed = getattr(module, "SEED", DEFAULT_SEED)
    return [Line(f"oracle {label}: pass ({len(cases)} cases, seed {seed}).", False)] + [
        check_fault(module, cases, label, name, fault) for name, fault in planted.items()]


def run(root: Path, count: int = DEFAULT_CASES) -> list[Line]:
    """The lines of each oracle file in each folder of the 'oracles' key."""
    try:
        folders = oracle_folders(root)
        defaulted = oracle_value(root) is None
    except OracleError as error:
        return [Line(f"check-oracles: FAIL: {error}", True)]
    if not folders:
        return [Line(f"check-oracles: notice: the '{CONFIG_KEY}' key in {CONFIG} is {OFF}. "
                     "No oracle to run.", False)]
    if defaulted and not folders[0].is_dir():
        return [Line(f"check-oracles: notice: no '{CONFIG_KEY}' key in {CONFIG}, and no "
                     f"{DEFAULT_FOLDER} folder. No oracle to run.", False)]
    lines: list[Line] = []
    for folder in folders:
        try:
            files = oracle_files(folder)
        except OracleError as error:
            lines.append(Line(f"check-oracles: FAIL: {error}", True))
            continue
        if not files:
            lines.append(Line(f"check-oracles: notice: {folder}: no oracle file.", False))
        for path in files:
            lines += check_oracle(path, root, count)
    return lines
