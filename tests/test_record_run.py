"""Tests for skills/research-setup/tools/record_run.py. Standard library only, so they also run on Python 3.6."""

import ast
import hashlib
import json
import os
import platform
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools")
SCRIPT = os.path.join(TOOLS, "record_run.py")

WRITE_RESULTS = (
    "import os, sys\n"
    "run = sys.argv[1]\n"
    "open(os.path.join(run, 'summary.json'), 'w').write('{}\\n')\n"
    "open(os.path.join(run, 'outputs', 'table.csv'), 'w').write('a,b\\n1,2\\n')\n"
    "sys.exit(int(sys.argv[2]) if len(sys.argv) > 2 else 0)\n"
)
WRITE_SUMMARY = "import os, sys\nopen(os.path.join(sys.argv[1], 'summary.json'), 'w').write('{}\\n')\n"
COPY = "import os, shutil, sys\nshutil.copy(sys.argv[1], os.path.join(sys.argv[2], 'outputs', 'copy.csv'))\n"
WAIT = (
    "import os, sys, time\n"
    "open(os.path.join(sys.argv[1], 'started'), 'w').close()\n"
    "time.sleep(60)\n"
)
KEYS = [
    "schema", "id", "experiment", "purpose", "status", "started_at", "ended_at", "elapsed_seconds",
    "exit_code", "command", "cwd", "host", "code", "inputs", "environment", "outputs", "extra",
]


def write(path, text):
    with open(path, "w") as handle:
        handle.write(text)


def template(name):
    with open(os.path.join(TOOLS, "experiment-template", name)) as handle:
        return handle.read()


def filled(name):
    """A template with a title and some text under every heading."""
    return re.sub(r"(?m)^(## .+)$", r"\1\n\nSome text.", template(name).replace("TITLE", "A toy"))


class RecordRunTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.temporary.name)
        self.experiment = os.path.join(self.root, "experiments", "2026-01-01-toy")
        os.makedirs(self.experiment)
        os.makedirs(os.path.join(self.root, "data"))
        write(os.path.join(self.experiment, "PLAN.md"), filled("PLAN.md"))
        write(os.path.join(self.experiment, "README.md"), filled("README.md").replace("`planned`", "`active`"))
        write(os.path.join(self.root, "data", "points.txt"), "1 2 3\n")
        write(os.path.join(self.root, ".gitignore"), "experiments/*/runs/*/outputs\n/outputs/\n.worktrees/\ncheckouts/\n")
        self.git("init", "-q")
        self.commit("Start")

    def tearDown(self):
        self.temporary.cleanup()

    def git(self, *arguments):
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false")
        output = subprocess.check_output(("git", "-C", self.root) + identity + arguments)
        return output.decode("utf-8").strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def record(self, *arguments, **options):
        return subprocess.run(
            [sys.executable, SCRIPT] + list(arguments),
            cwd=options.get("cwd", self.experiment),
            env=dict(os.environ, **options.get("env", {})),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def record_results(self, label="pilot", exit_code=0, extra=(), cwd=None):
        return self.record(
            "--label", label, "--purpose", "Try it.", *extra,
            "--", sys.executable, "-c", WRITE_RESULTS, "{run_dir}", str(exit_code), cwd=cwd or self.experiment
        )

    def add_worktree(self, folder):
        """Another worktree of the repository inside the project folder. Return its experiment folder."""
        self.git("worktree", "add", "-q", "--detach", os.path.join(self.root, folder))
        return os.path.join(self.root, folder, "experiments", "2026-01-01-toy")

    def run_folders(self):
        runs = os.path.join(self.experiment, "runs")
        return sorted(os.listdir(runs)) if os.path.isdir(runs) else []

    def read_record(self, run_id):
        with open(os.path.join(self.experiment, "runs", run_id, "run.json")) as handle:
            return json.load(handle)

    def assert_refused(self, result, text):
        self.assertEqual(result.returncode, 2)
        self.assertIn(text, result.stderr)
        self.assertEqual(self.run_folders(), [])

    def test_a_completed_run_is_recorded_in_the_agreed_form(self):
        result = self.record_results()
        self.assertEqual(result.returncode, 0, result.stderr)
        (run_id,) = self.run_folders()
        self.assertRegex(run_id, r"^\d{4}-\d{2}-\d{2}T\d{6}Z-pilot$")
        record = self.read_record(run_id)
        self.assertEqual(list(record), KEYS)
        self.assertEqual(record["schema"], 1)
        self.assertEqual(record["id"], run_id)
        self.assertEqual(record["experiment"], "2026-01-01-toy")
        self.assertEqual(record["purpose"], "Try it.")
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["exit_code"], 0)
        self.assertRegex(record["started_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertRegex(record["ended_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertGreaterEqual(record["elapsed_seconds"], 0)
        self.assertEqual(record["cwd"], "experiments/2026-01-01-toy")
        self.assertEqual(record["code"], {"commit": self.git("rev-parse", "HEAD"), "dirty": False})
        self.assertEqual(record["inputs"], {})
        self.assertEqual(record["environment"]["python"], platform.python_version())
        self.assertEqual(record["extra"], {})
        self.assertTrue(record["command"].endswith(" runs/{} 0".format(run_id)))
        self.assertNotIn("{run_dir}", record["command"])

    def test_every_file_in_the_run_folder_is_listed_with_size_and_hash(self):
        self.record_results()
        (run_id,) = self.run_folders()
        outputs = self.read_record(run_id)["outputs"]
        self.assertEqual(list(outputs), ["outputs/table.csv", "summary.json"])
        self.assertEqual(outputs["summary.json"], {"bytes": 3, "sha256": hashlib.sha256(b"{}\n").hexdigest()})
        self.assertEqual(outputs["outputs/table.csv"]["bytes"], 8)

    def test_the_outputs_of_a_run_are_kept_outside_the_run_folder_behind_a_link(self):
        self.record_results()
        (run_id,) = self.run_folders()
        link = os.path.join(self.experiment, "runs", run_id, "outputs")
        kept = os.path.join(self.root, "outputs", "2026-01-01-toy", run_id)
        self.assertTrue(os.path.islink(link))
        self.assertFalse(os.path.isabs(os.readlink(link)))
        self.assertEqual(os.path.realpath(link), kept)
        self.assertEqual(os.listdir(kept), ["table.csv"])
        self.git("check-ignore", "--quiet", link)
        self.git("check-ignore", "--quiet", os.path.join(kept, "table.csv"))

    def test_a_run_that_writes_no_outputs_keeps_neither_the_folder_nor_the_link(self):
        result = self.record(
            "--label", "pilot", "--purpose", "Try it.", "--", sys.executable, "-c", WRITE_SUMMARY, "{run_dir}"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        (run_id,) = self.run_folders()
        self.assertEqual(sorted(os.listdir(os.path.join(self.experiment, "runs", run_id))), ["run.json", "summary.json"])
        self.assertEqual(os.listdir(os.path.join(self.root, "outputs", "2026-01-01-toy")), [])
        self.assertEqual(list(self.read_record(run_id)["outputs"]), ["summary.json"])

    def test_a_run_in_one_worktree_reads_the_outputs_of_a_run_that_another_worktree_made(self):
        first = self.add_worktree(".worktrees/first")
        second = self.add_worktree("checkouts/0123456789ab")
        self.assertEqual(self.record_results(label="train", cwd=first).returncode, 0)
        (earlier,) = os.listdir(os.path.join(first, "runs"))
        table = "runs/{}/outputs/table.csv".format(earlier)
        result = self.record(
            "--label", "evaluate", "--purpose", "Try it.", "--input", "table=" + table,
            "--", sys.executable, "-c", COPY, table, "{run_dir}", cwd=second,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        later = [run for run in os.listdir(os.path.join(second, "runs")) if run != earlier][0]
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "outputs", "2026-01-01-toy"))), sorted([earlier, later]))
        with open(os.path.join(second, "runs", later, "run.json")) as handle:
            record = json.load(handle)
        self.assertEqual(record["inputs"]["table"]["path"], "experiments/2026-01-01-toy/" + table)
        self.assertEqual(record["inputs"]["table"]["sha256"], hashlib.sha256(b"a,b\n1,2\n").hexdigest())
        self.assertEqual(list(record["outputs"]), ["outputs/copy.csv"])
        untracked = self.git("-C", second, "status", "--porcelain", "--untracked-files=all")
        self.assertEqual(untracked, "?? experiments/2026-01-01-toy/runs/{}/run.json".format(later))

    def test_outputs_of_an_experiment_that_the_worktree_does_not_have_are_not_linked(self):
        os.makedirs(os.path.join(self.root, "outputs", "2026-01-02-other", "2026-01-02T000000Z-full"))
        self.assertEqual(self.record_results().returncode, 0)
        self.assertEqual(os.listdir(os.path.join(self.root, "experiments")), ["2026-01-01-toy"])

    def test_a_failing_command_is_recorded_as_failed(self):
        result = self.record_results(exit_code=3)
        self.assertEqual(result.returncode, 3)
        record = self.read_record(self.run_folders()[0])
        self.assertEqual((record["status"], record["exit_code"]), ("failed", 3))
        self.assertIn("summary.json", record["outputs"])

    def test_a_command_that_cannot_start_is_recorded_as_failed(self):
        result = self.record("--label", "pilot", "--purpose", "Try it.", "--", "no-such-program", "{run_dir}")
        self.assertEqual(result.returncode, 127)
        record = self.read_record(self.run_folders()[0])
        self.assertEqual((record["status"], record["exit_code"]), ("failed", 127))

    def test_a_changed_file_blocks_the_run(self):
        write(os.path.join(self.experiment, "PLAN.md"), filled("PLAN.md") + "\nChanged.\n")
        self.assert_refused(self.record_results(), "experiments/2026-01-01-toy/PLAN.md")

    def test_a_plan_that_is_not_written_blocks_the_run(self):
        write(os.path.join(self.experiment, "PLAN.md"), template("PLAN.md"))
        self.commit("Start again from the template")
        result = self.record_results()
        self.assert_refused(result, "The plan is not ready for a run")
        self.assertIn("PLAN.md: the section 'Question' is empty", result.stderr)
        self.assertEqual(self.run_folders(), [])

    def test_a_plan_that_the_user_has_not_approved_blocks_the_run(self):
        for status in ("planned", "finished", "abandoned"):
            with self.subTest(status):
                write(os.path.join(self.experiment, "README.md"), filled("README.md").replace("`planned`", "`%s`" % status))
                self.commit("Set the status to " + status)
                self.assert_refused(self.record_results(), "A run needs the status active in README.md")
                self.assertIn("It is {}.".format(status), self.record_results().stderr)

    def test_a_new_file_blocks_the_run(self):
        write(os.path.join(self.experiment, "analysis.py"), "print(1)\n")
        self.assert_refused(self.record_results(), "experiments/2026-01-01-toy/analysis.py")

    def test_files_of_earlier_runs_do_not_block_the_next_run(self):
        self.assertEqual(self.record_results(label="first").returncode, 0)
        result = self.record_results(label="second")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.run_folders()), 2)

    def test_where_git_is_not_installed_it_refuses_outside_a_checkout_that_remote_made(self):
        nowhere = {"PATH": os.path.join(self.root, "no-such-folder")}
        result = self.record(
            "--label", "pilot", "--purpose", "Try it.", "--", sys.executable, "-c", WRITE_RESULTS, "{run_dir}", env=nowhere
        )
        self.assert_refused(result, "git is not installed here")

    def test_it_refuses_outside_an_experiment_folder(self):
        result = self.record(
            "--label", "pilot", "--purpose", "Try it.", "--", sys.executable, "-c", WRITE_RESULTS, "{run_dir}",
            cwd=self.root,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("inside an experiment folder", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, "runs")))

    def test_it_refuses_a_command_without_the_run_folder(self):
        result = self.record("--label", "pilot", "--purpose", "Try it.", "--", sys.executable, "-c", "pass")
        self.assert_refused(result, "{run_dir}")

    def test_it_refuses_a_missing_command(self):
        self.assert_refused(self.record("--label", "pilot", "--purpose", "Try it."), "after '--'")

    def test_it_refuses_a_label_that_is_not_plain(self):
        self.assert_refused(self.record_results(label="Full_Run"), "label")

    def test_an_input_file_is_recorded_with_size_and_hash(self):
        self.record_results(extra=("--input", "points=../../data/points.txt", "--python", "3.9.6"))
        record = self.read_record(self.run_folders()[0])
        expected = {"path": "data/points.txt", "bytes": 6, "sha256": hashlib.sha256(b"1 2 3\n").hexdigest()}
        self.assertEqual(record["inputs"], {"points": expected})
        self.assertEqual(record["environment"]["python"], "3.9.6")

    def test_a_command_that_does_not_start_with_python_gets_no_python_version(self):
        result = self.record("--label", "pilot", "--purpose", "Try it.", "--", "sh", "-c", 'echo 1 > "$0/n.txt"', "{run_dir}")
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.read_record(self.run_folders()[0])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["environment"]["python"], None)

    def test_a_program_that_is_only_named_python_gets_no_python_version(self):
        program = os.path.join(self.experiment, "python")
        write(program, '#!/bin/sh\n[ "$1" = "-c" ] && exit 1\necho 1 > "$1/n.txt"\n')
        os.chmod(program, 0o755)
        self.commit("Add a program")
        result = self.record("--label", "pilot", "--purpose", "Try it.", "--", "./python", "{run_dir}")
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.read_record(self.run_folders()[0])
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["environment"]["python"], None)

    def test_a_missing_input_blocks_the_run(self):
        self.assert_refused(self.record_results(extra=("--input", "points=../../data/none.txt")), "not a file")

    def test_a_run_that_is_stopped_is_recorded_as_cancelled(self):
        process = subprocess.Popen(
            [sys.executable, SCRIPT, "--label", "long", "--purpose", "Wait.", "--", sys.executable, "-c", WAIT, "{run_dir}"],
            cwd=self.experiment,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.time() + 20
            while time.time() < deadline:
                folders = self.run_folders()
                if folders and os.path.exists(os.path.join(self.experiment, "runs", folders[0], "started")):
                    break
                time.sleep(0.05)
            else:
                self.fail("the command did not start")
            (run_id,) = self.run_folders()
            running = self.read_record(run_id)
            self.assertEqual((running["status"], running["ended_at"], running["exit_code"]), ("running", None, None))
            process.send_signal(signal.SIGTERM)
            process.communicate(timeout=20)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        self.assertEqual(process.returncode, 128 + signal.SIGTERM)
        record = self.read_record(run_id)
        self.assertEqual((record["status"], record["exit_code"]), ("cancelled", -signal.SIGTERM))
        self.assertIsNotNone(record["ended_at"])
        self.assertIn("started", record["outputs"])

    @unittest.skipIf(sys.version_info < (3, 8), "the syntax check needs Python 3.8 or later")
    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
