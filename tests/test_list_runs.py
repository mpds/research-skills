"""Tests for skills/research-setup/tools/list_runs.py. Standard library only, so they also run on Python 3.6."""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools", "list_runs.py")

README = (
    "# Toy\n\n## Runs\n\n<!-- runs:start -->\nold table\n<!-- runs:end -->\n\n"
    "The pilot run plays no part in the result.\n"
)


def record(run_id, purpose, status="completed", seconds=1.43, dirty=False):
    return {
        "id": run_id,
        "purpose": purpose,
        "status": status,
        "elapsed_seconds": seconds,
        "code": {"commit": "1f72e312f01e8e6944736beacfe7466b9b2b24b0", "dirty": dirty},
    }


class ListRunsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.experiment = os.path.join(os.path.realpath(self.temporary.name), "experiments", "2026-01-01-toy")
        os.makedirs(self.experiment)
        self.write_readme(README)

    def tearDown(self):
        self.temporary.cleanup()

    def write_readme(self, text):
        with open(os.path.join(self.experiment, "README.md"), "w") as handle:
            handle.write(text)

    def read_readme(self):
        with open(os.path.join(self.experiment, "README.md")) as handle:
            return handle.read()

    def add_run(self, entry):
        folder = os.path.join(self.experiment, "runs", entry["id"])
        os.makedirs(folder)
        with open(os.path.join(folder, "run.json"), "w") as handle:
            json.dump(entry, handle)

    def list_runs(self, *arguments, **options):
        return subprocess.run(
            [sys.executable, SCRIPT] + list(arguments),
            cwd=options.get("cwd", self.experiment),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def test_the_table_lists_every_run_in_order_and_keeps_the_text_around_it(self):
        self.add_run(record("2026-01-02T000000Z-full", "Answer the question."))
        self.add_run(record("2026-01-01T000000Z-pilot", "Check the script.", seconds=0.03))
        self.assertEqual(self.list_runs().returncode, 0)
        expected = README.replace(
            "old table",
            "| Run | Purpose | Status | Commit | Duration |\n"
            "|---|---|---|---|---|\n"
            "| `2026-01-01T000000Z-pilot` | Check the script. | completed | `1f72e31` | 0.03 s |\n"
            "| `2026-01-02T000000Z-full` | Answer the question. | completed | `1f72e31` | 1.43 s |",
        )
        self.assertEqual(self.read_readme(), expected)

    def test_running_failed_and_long_runs_are_shown(self):
        self.add_run(record("2026-01-01T000000Z-a", "Wait | see.", status="running", seconds=None))
        self.add_run(record("2026-01-01T000001Z-b", "Fail.", status="failed", seconds=300, dirty=True))
        self.add_run(record("2026-01-01T000002Z-c", "Train.", seconds=9000))
        self.add_run(record("2026-01-01T000003Z-d", "Run where git is not installed.", dirty=None))
        self.list_runs()
        text = self.read_readme()
        self.assertIn("| `2026-01-01T000000Z-a` | Wait \\| see. | running | `1f72e31` |  |", text)
        self.assertIn("| `2026-01-01T000001Z-b` | Fail. | failed | `1f72e31`, dirty | 5.0 min |", text)
        self.assertIn("| `2026-01-01T000002Z-c` | Train. | completed | `1f72e31` | 2.5 h |", text)
        self.assertIn("| `2026-01-01T000003Z-d` | Run where git is not installed. | completed | `1f72e31` | 1.43 s |", text)

    def test_check_reports_a_stale_table_without_writing(self):
        self.add_run(record("2026-01-01T000000Z-pilot", "Check the script."))
        result = self.list_runs("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("out of date", result.stderr)
        self.assertEqual(self.read_readme(), README)
        self.list_runs()
        self.assertEqual(self.list_runs("--check").returncode, 0)

    def test_the_readme_template_is_up_to_date_for_an_experiment_without_runs(self):
        template = os.path.join(os.path.dirname(SCRIPT), "experiment-template", "README.md")
        with open(template) as handle:
            self.write_readme(handle.read())
        self.assertEqual(self.list_runs("--check").returncode, 0)

    def test_it_refuses_a_readme_without_the_two_marker_lines(self):
        self.write_readme("# Toy\n\n## Runs\n")
        result = self.list_runs()
        self.assertEqual(result.returncode, 2)
        self.assertIn("runs:start", result.stderr)

    def test_it_refuses_a_record_that_cannot_be_read(self):
        folder = os.path.join(self.experiment, "runs", "2026-01-01T000000Z-pilot")
        os.makedirs(folder)
        with open(os.path.join(folder, "run.json"), "w") as handle:
            handle.write("{")
        result = self.list_runs()
        self.assertEqual(result.returncode, 2)
        self.assertIn("run.json", result.stderr)

    def test_it_refuses_outside_an_experiment_folder(self):
        result = self.list_runs(cwd=os.path.dirname(self.experiment))
        self.assertEqual(result.returncode, 2)

    @unittest.skipIf(sys.version_info < (3, 8), "the syntax check needs Python 3.8 or later")
    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
