"""Tests for the repo config: a config with a problem stops each command, and the message names the key."""

from __future__ import annotations

import unittest

import yaml

from helpers import BASE, CONFIG, Repo
from stone import config

SHA = "a" * 40
GOOD = f"""
framework_version: 2.0.0
framework_commit: "{SHA}"
hosts: [claude-code, opencode]
roles: [reviewer, tester]
branches: {{integration: dev, main: main}}
check: npm ci && npm test
docs_check: npm run docs
slow_checks: [{{run: npm run e2e, paths: [web/, "**/*.css"]}}]
paths: {{tests: ["**/*.test.ts"], links: [docs]}}
oracles: [tests/oracles/]
testing: default
verify: {{node: "24", tz: UTC, clean_worktree: false}}
ci:
  runs_on: [self-hosted, linux]
  env: {{WORKERS: 3}}
  secrets: [API_KEY]
  steps:
    - {{name: Node, uses: "actions/setup-node@{SHA} # v4", with: {{node-version: 24}}}}
    - {{run: make tools}}
"""


class ProblemsTest(unittest.TestCase):
    def test_each_key_can_have_a_good_value(self) -> None:
        self.assertEqual(config.problems(yaml.safe_load(GOOD.replace(" # v4", ""))), [])

    def test_none_turns_off_ci_and_oracles_only(self) -> None:
        data = yaml.safe_load(BASE)
        self.assertEqual(config.problems({**data, "ci": "none", "oracles": "none", "testing": "none"}), [])
        for key in ("verify", "paths", "branches", "hosts"):
            self.assertTrue(config.problems({**data, key: "none"}), key)

    def test_a_bad_value_names_its_key(self) -> None:
        step = {"uses": "actions/setup-node@v4"}
        cases = [("framework_version", 2.0), ("framework_commit", "abc"), ("hosts", ["codex"]), ("hosts", []),
                 ("roles", ["planner"]), ("check", ""), ("check", ["npm test"]), ("oracles", "tests/oracles/"),
                 ("testing", "strict"), ("verify.node", 24), ("verify.clean_worktree", "no"), ("ci.runs_on", "a b"),
                 ("ci.env", {"A": "${{ secrets.B }}"}), ("ci.env", {"A B": "1"}), ("ci.secrets", ["${{ x }}"]), ("ci.secrets", ["BASE_REF"]), ("ci.env", {"BASE_REF": "x"}),
                 ("ci.steps", [step]), ("ci.steps", [{"run": "a", "uses": f"a/b@{SHA}"}]), ("ci.steps", [{"if": "x"}]),
                 ("slow_checks", "npm run e2e"), ("slow_checks", []), ("slow_checks", ["npm run e2e"]),
                 ("slow_checks", [{"run": "a"}]), ("slow_checks", [{"run": "a", "paths": []}]),
                 ("slow_checks", [{"run": "", "paths": ["a"]}]),
                 ("slow_checks", [{"run": "a", "paths": ["a"], "name": "b"}]),
                 ("slow_checks", [{"run": "a", "paths": ["/web"]}]), ("slow_checks", [{"run": "a", "paths": ["../x"]}]),
                 ("slow_checks", [{"run": "a", "paths": ["b", "*.{ts,tsx}"]}]),
                 ("slow_checks", [{"run": "a", "paths": ["!docs/"]}]),
                 ("profiles", ["single-ticket"]), ("ci.setup", {}), ("paths.source", ["src/"])]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                data = yaml.safe_load(BASE)
                section, _, name = key.rpartition(".")
                (data.setdefault(section, {}) if section else data)[name] = value
                found = config.problems(data)
                self.assertEqual(len(found), 1, found)
                self.assertIn(f"'{key}'", found[0])

    def test_a_required_key_and_a_map_are_needed(self) -> None:
        self.assertEqual(len(config.problems({})), 2)
        self.assertTrue(config.problems(["a"]))


class CommandsTest(Repo):
    def test_a_bad_config_stops_each_command_with_2(self) -> None:
        for text in ("check: [\n", "profiles: [a]\n", "- a\n"):
            self.write(CONFIG, text)
            for command in (["verify"], ["render"], ["check"], ["check-tests"], ["hook", "install"]):
                with self.subTest(text=text, command=command):
                    code, out = self.stone(*command)
                    self.assertEqual(code, 2, out)
                    self.assertIn(CONFIG, out)

    def test_no_config_stops_verify(self) -> None:
        (self.root / CONFIG).unlink()
        self.assertEqual(self.stone("verify")[0], 2)
