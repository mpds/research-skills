"""Tests for skills/research-setup/tools/mark_dead.py. Standard library only, so they also run on Python 3.6."""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools", "mark_dead.py")
RUN = "2026-11-26T101500Z-full"


class MarkDeadTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.experiment = os.path.join(os.path.realpath(self.temporary.name), "experiments", "2026-11-26-toy")
        os.makedirs(os.path.join(self.experiment, "runs", RUN))
        self.path = os.path.join(self.experiment, "runs", RUN, "run.json")
        self.write({"schema": 1, "id": RUN, "status": "running", "ended_at": None, "exit_code": None, "extra": {}})

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, record):
        with open(self.path, "w") as handle:
            json.dump(record, handle)

    def record(self):
        with open(self.path) as handle:
            return json.load(handle)

    def mark(self, run, folder=None):
        return subprocess.run(
            [sys.executable, SCRIPT, run],
            cwd=folder or self.experiment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)

    def test_a_running_run_becomes_dead_and_gets_the_time_of_the_mark(self):
        result = self.mark(RUN)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("runs/{} is marked as dead".format(RUN), result.stderr)
        record = self.record()
        self.assertEqual(record["status"], "dead")
        self.assertRegex(record["extra"]["marked_dead_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        del record["extra"]
        self.assertEqual(record, {"schema": 1, "id": RUN, "status": "dead", "ended_at": None, "exit_code": None})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["run.json"])

    def test_the_run_may_be_given_as_its_folder(self):
        self.assertEqual(self.mark("runs/{}/".format(RUN)).returncode, 0)
        self.assertEqual(self.record()["status"], "dead")

    def test_it_refuses_a_run_that_is_not_recorded_as_running(self):
        for status in ["completed", "failed", "cancelled", "dead"]:
            self.write({"id": RUN, "status": status})
            self.assert_refused(self.mark(RUN), "This one is {}.".format(status))
            self.assertEqual(self.record(), {"id": RUN, "status": status})

    def test_it_refuses_a_run_that_is_not_here(self):
        self.assert_refused(self.mark("2026-11-26T101500Z-other"), "There is no run named 2026-11-26T101500Z-other here.")
        self.assert_refused(self.mark(".."), "There is no run named")

    def test_it_refuses_a_record_that_cannot_be_read(self):
        with open(self.path, "w") as handle:
            handle.write("{")
        self.assert_refused(self.mark(RUN), "This run record cannot be read")

    def test_it_refuses_outside_an_experiment_folder(self):
        self.assert_refused(self.mark(RUN, folder=os.path.dirname(self.experiment)), "inside an experiment folder")

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            source = handle.read()
        ast.parse(source, feature_version=(3, 6))
        imported = set(re.findall(r"(?m)^(?:import|from) (\w+)", source))
        self.assertEqual(imported, {"argparse", "json", "os", "sys", "datetime"})


if __name__ == "__main__":
    unittest.main()
