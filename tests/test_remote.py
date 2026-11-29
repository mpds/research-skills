"""Tests for skills/research-setup/tools/remote.py. Standard library only, so they also run on Python 3.6.

The machine is a folder on this one, so no test opens a connection.
"""

import ast
import datetime
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools")
PLACE = ".agents/skills/research-setup/tools"
SCRIPT = os.path.join(TOOLS, "remote.py")
IDENTITY = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
}
IGNORED = ".worktrees/\n/outputs/\nexperiments/*/runs/*/outputs\nexperiments/*/report/build/\n"
WRITE_RESULTS = (
    "import os, sys\n"
    "open(os.path.join(sys.argv[1], 'summary.json'), 'w').write('{}\\n')\n"
    "open(os.path.join(sys.argv[1], 'outputs', 'table.csv'), 'w').write('a,b\\n1,2\\n')\n"
)

sys.dont_write_bytecode = True
sys.path.insert(0, TOOLS)
import remote  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


def read(path):
    with open(path) as handle:
        return handle.read()


def filled(name):
    """A template with a title, some text under every heading and the status active."""
    text = read(os.path.join(TOOLS, "experiment-template", name)).replace("TITLE", "A toy")
    return re.sub(r"(?m)^(## .+)$", r"\1\n\nSome text.", text).replace("`planned`", "`active`")


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        top = os.path.realpath(self.temporary.name)
        self.project = os.path.join(top, "my_project")
        self.machine = os.path.join(top, "machine", "my_project")
        write(os.path.join(self.project, ".gitignore"), IGNORED)
        shutil.copytree(TOOLS, os.path.join(self.project, PLACE), ignore=shutil.ignore_patterns("__pycache__"))
        self.git("init", "-q")
        self.git("config", "commit.gpgsign", "false")
        self.commit("Start")
        self.name = datetime.date.today().isoformat() + "-toy"
        self.worktree = os.path.join(self.project, ".worktrees", self.name)
        self.experiment = os.path.join(self.worktree, "experiments", self.name)
        created = self.run_in(self.project, [sys.executable, PLACE + "/new_experiment.py", "toy"])
        self.assertEqual(created.returncode, 0, created.stderr)
        write(os.path.join(self.experiment, "PLAN.md"), filled("PLAN.md"))
        write(os.path.join(self.experiment, "README.md"), filled("README.md"))
        write(os.path.join(self.experiment, "results.py"), WRITE_RESULTS)
        self.commit("Write the plan", folder=self.worktree)

    def tearDown(self):
        self.temporary.cleanup()

    def run_in(self, folder, command, environment=None):
        return subprocess.run(
            command,
            cwd=folder,
            env=dict(os.environ, **dict(IDENTITY, **(environment or {}))),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def git(self, *arguments, **options):
        result = self.run_in(options.get("folder", self.project), ("git",) + arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, message, folder=None):
        self.git("add", "-A", folder=folder or self.project)
        self.git("commit", "-q", "-m", message, folder=folder or self.project)

    def remote(self, *arguments, **options):
        folder = options.get("folder", self.experiment)
        command = [sys.executable, os.path.join(self.project, PLACE, "remote.py")] + list(arguments)
        return self.run_in(folder, command, options.get("environment"))

    def add_the_machine(self):
        added = self.remote("add", "machine", self.machine, folder=self.project)
        self.assertEqual(added.returncode, 0, added.stderr)

    def record(self, label, *options):
        command = [sys.executable, "../../" + PLACE + "/record_run.py", "--label", label, "--purpose", "Answer."]
        return self.remote("run", "machine", *(list(options) + ["--"] + command + ["--", sys.executable, "results.py", "{run_dir}"]))

    def checkouts(self):
        folder = os.path.join(self.machine, "checkouts")
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def runs_on_the_machine(self, checkout):
        return os.path.join(self.machine, "checkouts", checkout, "experiments", self.name, "runs")

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)

    def path_with_squeue(self, script):
        """A PATH that starts with a folder whose squeue is the given shell script."""
        folder = os.path.join(os.path.dirname(self.project), "bin")
        write(os.path.join(folder, "squeue"), "#!/bin/sh\n" + script + "\n")
        os.chmod(os.path.join(folder, "squeue"), 0o755)
        return folder + os.pathsep + os.environ["PATH"]

    def process_that_is_over(self):
        process = subprocess.Popen([sys.executable, "-c", "pass"])
        process.wait()
        return str(process.pid)

    def test_add_makes_a_repository_that_receives_pushes_and_names_it_as_a_remote(self):
        self.add_the_machine()
        self.assertEqual(self.git("remote", "get-url", "machine"), self.machine)
        self.assertEqual(self.git("rev-parse", "--is-bare-repository", folder=self.machine), "true")
        branch = self.git("symbolic-ref", "--short", "HEAD")
        self.assertEqual(self.git("rev-parse", branch, folder=self.machine), self.git("rev-parse", "HEAD"))

    def test_add_refuses_a_name_that_is_taken(self):
        self.add_the_machine()
        self.assert_refused(self.remote("add", "machine", self.machine + "-2", folder=self.project), "already a remote")
        self.assertFalse(os.path.exists(self.machine + "-2"))

    def test_add_refuses_a_folder_that_holds_something_else(self):
        write(os.path.join(self.machine, "notes.txt"), "x\n")
        self.assert_refused(self.remote("add", "machine", self.machine, folder=self.project), "is not empty")
        self.assertEqual(self.git("remote"), "")
        self.assertEqual(os.listdir(self.machine), ["notes.txt"])

    def test_add_takes_a_repository_that_it_made_before(self):
        self.add_the_machine()
        self.git("remote", "remove", "machine")
        self.add_the_machine()
        self.assertEqual(self.git("remote", "get-url", "machine"), self.machine)

    def test_add_refuses_an_address_that_it_cannot_use(self):
        for address in ["https://example.org/project.git", "ssh://host/folder", "some/folder", "host:~/folder"]:
            self.assert_refused(self.remote("add", "machine", address, folder=self.project), "Give the address as")
        self.assertEqual(self.git("remote"), "")

    def test_an_address_is_split_into_the_host_and_the_folder(self):
        self.assertEqual(remote.split_address("ana@login.example.org:/scratch/ana/p"), ("ana@login.example.org", "/scratch/ana/p"))
        self.assertEqual(remote.split_address("box:work/p"), ("box", "work/p"))
        self.assertEqual(remote.split_address("/data/p"), (None, "/data/p"))
        self.assertEqual(remote.command_on(None, "ls"), ["sh", "-c", "ls"])
        self.assertEqual(remote.command_on("box", "echo 'a b'")[-2:], ["box", "sh -c 'echo '\"'\"'a b'\"'\"''"])

    def test_a_run_is_recorded_in_a_checkout_of_the_commit(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)
        result = self.record("full")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.checkouts(), [commit[:12]])
        (run,) = os.listdir(self.runs_on_the_machine(commit[:12]))
        record = json.loads(read(os.path.join(self.runs_on_the_machine(commit[:12]), run, "run.json")))
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["code"], {"commit": commit, "dirty": False})
        self.assertEqual(record["cwd"], "experiments/" + self.name)
        self.assertEqual(self.git("rev-parse", self.name, folder=self.machine), commit)
        self.assertFalse(os.path.exists(os.path.join(self.experiment, "runs")))
        self.assertEqual(self.git("status", "--porcelain", folder=self.worktree), "")

    def test_run_passes_on_the_exit_code_of_the_command(self):
        self.add_the_machine()
        result = self.remote("run", "machine", "--", "sh", "-c", "echo there; exit 7")
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(result.stdout, "there\n")

    def test_run_refuses_while_something_is_uncommitted(self):
        self.add_the_machine()
        write(os.path.join(self.experiment, "extra.py"), "x = 1\n")
        self.assert_refused(self.record("full"), "Commit these files first")
        self.assertIn("extra.py", self.record("full").stderr)
        self.assertEqual(self.checkouts(), [])
        self.assertEqual(self.git("branch", "--list", self.name, folder=self.machine), "")

    def test_run_refuses_while_the_plan_is_not_approved(self):
        self.add_the_machine()
        readme = os.path.join(self.experiment, "README.md")
        write(readme, read(readme).replace("`active`", "`planned`"))
        self.commit("Take the approval back", folder=self.worktree)
        self.assert_refused(self.record("full"), "A run needs the status active")
        self.assertEqual(self.checkouts(), [])
        self.assertEqual(self.git("branch", "--list", self.name, folder=self.machine), "")

    def test_run_refuses_a_plan_that_is_not_written(self):
        self.add_the_machine()
        write(os.path.join(self.experiment, "PLAN.md"), read(os.path.join(TOOLS, "experiment-template", "PLAN.md")))
        self.commit("Empty the plan", folder=self.worktree)
        self.assert_refused(self.record("full"), "The plan is not ready for a run.")
        self.assertEqual(self.checkouts(), [])

    def test_run_refuses_a_checkout_that_holds_a_new_or_a_changed_file(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("one").returncode, 0)
        there = os.path.join(self.machine, "checkouts", commit, "experiments", self.name)
        write(os.path.join(there, "slurm-1.out"), "x\n")
        write(os.path.join(there, "results.py"), WRITE_RESULTS + "# changed\n")
        for options in [(), ("--detach",)]:
            result = self.record("two", *options)
            self.assert_refused(result, "Nothing may be edited in a checkout")
            self.assertIn("Files that a build makes belong in .gitignore.", result.stderr)
            self.assertIn("slurm-1.out", result.stderr)
            self.assertIn("results.py", result.stderr)
        self.assertEqual(len(os.listdir(self.runs_on_the_machine(commit))), 1)

    def test_a_run_where_git_is_not_installed_takes_the_commit_from_the_checkout(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)
        empty = os.path.join(os.path.dirname(self.project), "empty")
        os.makedirs(empty)
        record = [sys.executable, "../../" + PLACE + "/record_run.py", "--label", "full", "--purpose", "Answer."]
        command = ["env", "PATH=" + empty] + record + ["--", sys.executable, "results.py", "{run_dir}"]
        result = self.remote("run", "machine", "--", *command)
        self.assertEqual(result.returncode, 0, result.stderr)
        (run,) = os.listdir(self.runs_on_the_machine(commit[:12]))
        record = json.loads(read(os.path.join(self.runs_on_the_machine(commit[:12]), run, "run.json")))
        self.assertEqual(record["status"], "completed")
        self.assertEqual(record["code"], {"commit": commit, "dirty": None})

    def test_run_refuses_a_machine_that_was_not_added(self):
        self.assert_refused(self.record("full"), "There is no machine named machine")

    def test_run_refuses_a_remote_that_holds_no_repository_of_this_script(self):
        os.makedirs(self.machine)
        self.git("remote", "add", "machine", self.machine)
        self.assert_refused(self.record("full"), "has no repository at its address")
        self.assertEqual(os.listdir(self.machine), [])

    def test_run_refuses_outside_an_experiment_folder(self):
        self.add_the_machine()
        result = self.remote("run", "machine", "--", "true", folder=self.worktree)
        self.assert_refused(result, "inside an experiment folder")

    def test_run_refuses_a_missing_command(self):
        self.add_the_machine()
        self.assert_refused(self.remote("run", "machine"), "after '--'")

    def test_runs_of_one_commit_share_a_checkout_and_a_new_commit_gets_its_own(self):
        self.add_the_machine()
        first = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("one").returncode, 0)
        self.assertEqual(self.record("two").returncode, 0)
        self.assertEqual(self.checkouts(), [first])
        self.assertEqual(len(os.listdir(self.runs_on_the_machine(first))), 2)
        write(os.path.join(self.experiment, "results.py"), WRITE_RESULTS + "\n")
        self.commit("Change the code", folder=self.worktree)
        second = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        result = self.record("three")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.checkouts(), sorted([first, second]))
        earlier = sorted(os.listdir(self.runs_on_the_machine(first)))
        self.assertEqual(len(earlier), 2)
        records = [run for run in os.listdir(self.runs_on_the_machine(second)) if run not in earlier]
        self.assertEqual(len(records), 1)
        self.assertEqual(sorted(os.listdir(os.path.join(self.machine, "outputs", self.name))), sorted(earlier + records))
        for run in earlier:
            table = os.path.join(self.runs_on_the_machine(second), run, "outputs", "table.csv")
            self.assertEqual(read(table), "a,b\n1,2\n")

    def test_a_detached_run_goes_on_and_its_output_is_kept(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        result = self.record("full", "--detach")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertRegex(result.stderr, r"started on machine as process \d+")
        log = result.stderr.strip().splitlines()[-1]
        self.assertEqual(os.path.dirname(log), os.path.join(self.machine, "logs"))
        deadline = time.time() + 30
        while time.time() < deadline and "completed after" not in (read(log) if os.path.isfile(log) else ""):
            time.sleep(0.1)
        self.assertIn("completed after", read(log))
        (run,) = os.listdir(self.runs_on_the_machine(commit))
        record = json.loads(read(os.path.join(self.runs_on_the_machine(commit), run, "run.json")))
        self.assertEqual(record["status"], "completed")

    def test_fetch_brings_the_run_folders_back_without_the_outputs(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("full").returncode, 0)
        (run,) = os.listdir(self.runs_on_the_machine(commit))
        result = self.remote("fetch", "machine")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "runs/{}  completed\n".format(run))
        here = os.path.join(self.experiment, "runs", run)
        self.assertEqual(sorted(os.listdir(here)), ["run.json", "summary.json"])
        there = os.path.join(self.runs_on_the_machine(commit), run)
        self.assertEqual(read(os.path.join(here, "run.json")), read(os.path.join(there, "run.json")))
        self.assertEqual(read(os.path.join(there, "outputs", "table.csv")), "a,b\n1,2\n")
        self.assertEqual(os.listdir(os.path.join(self.machine, "outputs", self.name, run)), ["table.csv"])
        self.assertFalse(os.path.exists(os.path.join(self.project, "outputs")))
        listed = self.run_in(self.experiment, [sys.executable, "../../" + PLACE + "/list_runs.py"])
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.commit("Add the run", folder=self.worktree)
        checked = self.run_in(self.experiment, [sys.executable, "../../" + PLACE + "/check_experiment.py"])
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_fetch_takes_a_run_only_from_the_checkout_where_it_was_made(self):
        self.add_the_machine()
        first = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("one").returncode, 0)
        self.assertEqual(self.remote("fetch", "machine").returncode, 0)
        (run_one,) = os.listdir(os.path.join(self.experiment, "runs"))
        self.commit("Add the first run", folder=self.worktree)
        self.assertEqual(self.record("two").returncode, 0)
        self.git("worktree", "remove", "--force", "checkouts/" + first, folder=self.machine)
        result = self.remote("fetch", "machine")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertNotIn(run_one, result.stdout)
        self.assertIn("-two  completed", result.stdout)

    def test_fetch_says_when_the_machine_holds_no_runs(self):
        self.add_the_machine()
        result = self.remote("fetch", "machine")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("holds no run of this experiment that is new", result.stderr)

    def test_fetch_lists_a_run_again_only_when_its_record_changed_or_it_is_still_running(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("full").returncode, 0)
        (run,) = os.listdir(self.runs_on_the_machine(commit))
        record = os.path.join(self.runs_on_the_machine(commit), run, "run.json")
        completed = read(record)
        write(record, completed.replace('"completed"', '"running"'))
        self.assertEqual(self.remote("fetch", "machine").stdout, "runs/{}  running\n".format(run))
        self.assertEqual(self.remote("fetch", "machine").stdout, "runs/{}  running\n".format(run))
        write(record, completed)
        self.assertEqual(self.remote("fetch", "machine").stdout, "runs/{}  completed\n".format(run))
        again = self.remote("fetch", "machine")
        self.assertEqual(again.stdout, "")
        self.assertIn("holds no run of this experiment that is new", again.stderr)

    def test_fetch_does_not_put_running_over_a_record_that_ended_here(self):
        self.add_the_machine()
        commit = self.git("rev-parse", "HEAD", folder=self.worktree)[:12]
        self.assertEqual(self.record("full").returncode, 0)
        (run,) = os.listdir(self.runs_on_the_machine(commit))
        there = os.path.join(self.runs_on_the_machine(commit), run, "run.json")
        here = os.path.join(self.experiment, "runs", run, "run.json")
        completed = read(there)
        write(there, completed.replace('"completed"', '"running"'))
        self.assertEqual(self.remote("fetch", "machine").stdout, "runs/{}  running\n".format(run))
        marked = self.run_in(self.experiment, [sys.executable, "../../" + PLACE + "/mark_dead.py", run])
        self.assertEqual(marked.returncode, 0, marked.stderr)
        again = self.remote("fetch", "machine")
        self.assertEqual(again.stdout, "")
        self.assertEqual(json.loads(read(here))["status"], "dead")
        write(there, completed)
        self.assertEqual(self.remote("fetch", "machine").stdout, "runs/{}  completed\n".format(run))
        self.assertEqual(read(here), completed)

    def test_a_process_is_going_while_it_is_alive(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            self.assertIs(remote.is_going(None, "process", [str(sleeper.pid)]), True)
            self.assertIs(remote.is_going(None, "process", [self.process_that_is_over(), str(sleeper.pid)]), True)
        finally:
            sleeper.kill()
            sleeper.wait()
        self.assertIs(remote.is_going(None, "process", [str(sleeper.pid)]), False)

    def test_a_job_is_going_until_slurm_lists_it_as_over_or_no_longer_knows_it(self):
        answers = [
            ("echo RUNNING", True),
            ("echo PENDING; echo COMPLETED", True),
            ("echo COMPLETING", True),
            ("echo COMPLETED; echo TIMEOUT", False),
            ("true", False),
            ("echo 'slurm_load_jobs error: Invalid job id specified' >&2; exit 1", False),
            ("echo 'slurm_load_jobs error: Socket timed out on send/recv operation' >&2; exit 1", None),
        ]
        for script, expected in answers:
            with mock.patch.dict(os.environ, {"PATH": self.path_with_squeue(script)}):
                self.assertIs(remote.is_going(None, "job", ["12"]), expected, script)

    def test_asking_about_a_job_is_refused_where_slurm_is_not_installed(self):
        folder = os.path.join(os.path.dirname(self.project), "only_sh")
        os.makedirs(folder)
        os.symlink(shutil.which("sh"), os.path.join(folder, "sh"))
        with mock.patch.dict(os.environ, {"PATH": folder}):
            with self.assertRaisesRegex(remote.Refusal, "has no squeue"):
                remote.is_going(None, "job", ["12"])

    def test_wait_ends_when_the_process_is_over_and_brings_the_runs_back(self):
        self.add_the_machine()
        started = self.record("full", "--detach")
        self.assertEqual(started.returncode, 0, started.stderr)
        process = re.search(r"as process (\d+)", started.stderr).group(1)
        result = self.remote("wait", "machine", "--process", process, "--every", "0.1")
        self.assertEqual(result.returncode, 0, result.stderr)
        what_ended, run_line = result.stdout.splitlines()
        self.assertEqual(what_ended, "my_project, {}: ended on machine, process {}.".format(self.name, process))
        (run,) = os.listdir(os.path.join(self.experiment, "runs"))
        self.assertEqual(run_line, "runs/{}  completed".format(run))

    def test_wait_asks_again_while_the_job_is_going_and_while_the_machine_gives_no_answer(self):
        self.add_the_machine()
        self.assertEqual(self.record("full").returncode, 0)
        questions = os.path.join(os.path.dirname(self.project), "questions")
        path = self.path_with_squeue(
            'echo "$@" >> {0}\n'
            'case $(wc -l < {0} | tr -d " ") in\n'
            "1) echo PENDING ;;\n"
            "2|3) echo 'slurm_load_jobs error: Socket timed out' >&2; exit 1 ;;\n"
            "4) echo RUNNING ;;\n"
            "*) echo COMPLETED ;;\n"
            "esac".format(shlex.quote(questions))
        )
        result = self.remote("wait", "machine", "--job", "12", "13_4", "--every", "0.05", environment={"PATH": path})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read(questions).splitlines(), ["--noheader --format=%T --jobs=12,13_4"] * 5)
        self.assertEqual(result.stderr.count("gave no answer"), 1)
        what_ended, run_line = result.stdout.splitlines()
        self.assertEqual(what_ended, "my_project, {}: ended on machine, job 12 13_4.".format(self.name))
        self.assertRegex(run_line, r"^runs/\S+-full  completed$")

    def test_wait_says_what_ended_when_no_run_was_made(self):
        self.add_the_machine()
        process = self.process_that_is_over()
        result = self.remote("wait", "machine", "--process", process)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "my_project, {}: ended on machine, process {}.\n".format(self.name, process))
        self.assertIn("holds no run of this experiment that is new", result.stderr)

    def test_wait_refuses_a_machine_that_was_not_added_and_what_is_not_a_number(self):
        self.assert_refused(self.remote("wait", "machine", "--process", "12"), "There is no machine named machine")
        self.add_the_machine()
        self.assert_refused(self.remote("wait", "machine", "--job", "12; ls"), "is not the number of a job")
        self.assert_refused(self.remote("wait", "machine", "--process", "12_3"), "is not the number of a process")
        self.assertEqual(self.remote("wait", "machine").returncode, 2)

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
