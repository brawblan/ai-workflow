"""D133: the optional `ci.runs_on` key sets the runner of the G3 job."""

import contextlib
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path

import yaml

from stone import ci_setup, framework_check, render
from test_render import CONFIG, FRAMEWORK

WORKFLOW = ".github/workflows/cornerstone-checks.yml"


class CiRunsOnTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / ".cornerstone").mkdir()

    def tearDown(self) -> None:
        self.folder.cleanup()

    def write(self, extra: str) -> None:
        (self.root / ".cornerstone" / "config.yaml").write_text(CONFIG + extra, encoding="utf-8")

    def runner(self, extra: str = "") -> object:
        self.write(extra)
        with contextlib.redirect_stderr(io.StringIO()):
            render.render(self.root, FRAMEWORK, today=dt.date(2026, 10, 17))
        text = (self.root / WORKFLOW).read_text(encoding="utf-8")
        return yaml.safe_load(text)["jobs"]["checks"]["runs-on"]

    def findings(self, extra: str) -> list[str]:
        self.write(extra)
        return [str(f) for f in framework_check.check_config(self.root, FRAMEWORK)]

    def test_without_the_key_the_job_runs_on_ubuntu_latest(self) -> None:
        self.assertEqual(self.runner(), "ubuntu-latest")

    def test_one_label_sets_the_runner(self) -> None:
        self.assertEqual(self.runner("ci: {runs_on: ubuntu-24.04}\n"), "ubuntu-24.04")

    def test_a_list_of_labels_sets_the_runner(self) -> None:
        self.assertEqual(self.runner("ci: {runs_on: [self-hosted, bandogram]}\n"),
                         ["self-hosted", "bandogram"])

    def test_a_wrong_value_gives_one_finding_and_stops_render(self) -> None:
        for value in ("[]", "''", "3", "'${{ inputs.x }}'", "[self-hosted, 'a b']", "{a: 1}"):
            with self.subTest(value=value):
                found = self.findings(f"ci: {{runs_on: {value}}}\n")
                self.assertEqual(len(found), 1, found)
                self.assertIn("'ci.runs_on' must be a runner label", found[0])
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(render.RenderError):
                        render.render(self.root, FRAMEWORK, today=dt.date(2026, 10, 17))

    def test_a_good_value_gives_no_finding(self) -> None:
        for value in ("ubuntu-latest", "[self-hosted, linux, x64]"):
            with self.subTest(value=value):
                self.assertEqual(self.findings(f"ci: {{runs_on: {value}}}\n"), [])

    def test_runs_on_value(self) -> None:
        self.assertEqual(ci_setup.runs_on({}), "ubuntu-latest")
        self.assertEqual(ci_setup.runs_on({"ci": {"runs_on": ["self-hosted", "a"]}}),
                         "[self-hosted, a]")


if __name__ == "__main__":
    unittest.main()
