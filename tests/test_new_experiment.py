"""Tests for skills/research-setup/tools/new_experiment.py. Standard library only, so they also run on Python 3.6."""

import ast
import datetime
import os
import re
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools")
SCRIPT = os.path.join(TOOLS, "new_experiment.py")
IDENTITY = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
}


def write(path, text):
    with open(path, "w") as handle:
        handle.write(text)


def filled(name):
    """A template with a title and some text under every heading."""
    with open(os.path.join(TOOLS, "experiment-template", name)) as handle:
        text = handle.read().replace("TITLE", "A toy")
    return re.sub(r"(?m)^(## .+)$", r"\1\n\nSome text.", text)


class NewExperimentTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project = os.path.join(os.path.realpath(self.temporary.name), "my_project")
        os.makedirs(self.project)
        write(os.path.join(self.project, ".gitignore"), ".worktrees/\nexperiments/*/runs/*/outputs/\n")
        self.git("init", "-q")
        self.git("config", "commit.gpgsign", "false")
        self.commit("Start")
        self.name = datetime.date.today().isoformat() + "-toy"
        self.worktree = os.path.join(self.project, ".worktrees", self.name)

    def tearDown(self):
        self.temporary.cleanup()

    def run_in(self, folder, command):
        return subprocess.run(
            command,
            cwd=folder,
            env=dict(os.environ, **IDENTITY),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def git(self, *arguments, **options):
        result = self.run_in(options.get("folder", self.project), ("git",) + arguments)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def new_experiment(self, slug="toy", folder=None):
        return self.run_in(folder or self.project, [sys.executable, SCRIPT, slug])

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)

    def test_it_makes_the_branch_the_worktree_and_the_first_commit(self):
        start = self.git("rev-parse", "HEAD")
        result = self.new_experiment()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.worktree)
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD", folder=self.worktree), self.name)
        self.assertEqual(self.git("rev-parse", "HEAD~1", folder=self.worktree), start)
        self.assertEqual(self.git("log", "-1", "--format=%s", folder=self.worktree), "Start experiment " + self.name)
        committed = self.git("show", "--name-only", "--format=", "HEAD", folder=self.worktree).splitlines()
        folder = "experiments/" + self.name
        self.assertEqual(sorted(committed), [folder + "/PLAN.md", folder + "/README.md"])
        self.assertEqual(self.git("status", "--porcelain", folder=self.worktree), "")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), start)

    def test_from_inside_a_worktree_it_still_starts_from_the_project_folder(self):
        self.new_experiment()
        write(os.path.join(self.worktree, "extra.txt"), "x\n")
        self.git("add", "-A", folder=self.worktree)
        self.git("commit", "-q", "-m", "More", folder=self.worktree)
        result = self.new_experiment("other", folder=os.path.join(self.worktree, "experiments", self.name))
        self.assertEqual(result.returncode, 0, result.stderr)
        other = os.path.join(self.project, ".worktrees", self.name[:10] + "-other")
        self.assertEqual(result.stdout.strip(), other)
        self.assertEqual(self.git("rev-parse", "HEAD~1", folder=other), self.git("rev-parse", "HEAD"))
        self.assertFalse(os.path.exists(os.path.join(other, "extra.txt")))

    def test_the_new_experiment_takes_a_run_once_its_plan_is_written_and_lists_it(self):
        self.new_experiment()
        experiment = os.path.join(self.worktree, "experiments", self.name)
        record = [sys.executable, os.path.join(TOOLS, "record_run.py"), "--label", "pilot", "--purpose", "Try it."]
        record += ["--", sys.executable, "-c", "print('ok')", "{run_dir}"]
        refused = self.run_in(experiment, record)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("The plan is not ready for a run", refused.stderr)
        write(os.path.join(experiment, "PLAN.md"), filled("PLAN.md"))
        write(os.path.join(experiment, "README.md"), filled("README.md"))
        self.git("commit", "-q", "-am", "Write the plan", folder=self.worktree)
        refused = self.run_in(experiment, record)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("A run needs the status active", refused.stderr)
        write(os.path.join(experiment, "README.md"), filled("README.md").replace("`planned`", "`active`"))
        self.git("commit", "-q", "-am", "Approve the plan", folder=self.worktree)
        result = self.run_in(experiment, record)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.run_in(experiment, [sys.executable, os.path.join(TOOLS, "list_runs.py")]).returncode, 0)
        with open(os.path.join(experiment, "README.md")) as handle:
            self.assertIn("-pilot` | Try it. | completed |", handle.read())

    def test_it_refuses_a_slug_that_is_not_plain(self):
        for slug in ("Toy", "my_toy", "toy-", "a--b"):
            with self.subTest(slug):
                self.assert_refused(self.new_experiment(slug), "lowercase letters")

    def test_it_refuses_outside_a_git_repository(self):
        self.assert_refused(self.new_experiment(folder=os.path.dirname(self.project)), "not inside a git repository")

    def test_it_refuses_a_repository_without_a_commit(self):
        empty = os.path.join(os.path.dirname(self.project), "empty")
        os.makedirs(empty)
        self.git("init", "-q", folder=empty)
        self.assert_refused(self.new_experiment(folder=empty), "no commit yet")

    def test_it_refuses_when_git_does_not_ignore_the_worktrees_folder(self):
        write(os.path.join(self.project, ".gitignore"), "")
        self.assert_refused(self.new_experiment(), "Add the line '.worktrees/' to .gitignore")
        self.assertFalse(os.path.exists(self.worktree))

    def test_it_refuses_the_same_experiment_twice(self):
        self.new_experiment()
        self.assert_refused(self.new_experiment(), "already exists")

    def test_it_refuses_an_experiment_that_the_project_already_holds(self):
        os.makedirs(os.path.join(self.project, "experiments", self.name))
        write(os.path.join(self.project, "experiments", self.name, "PLAN.md"), "# Plan\n")
        self.commit("An earlier experiment")
        self.assert_refused(self.new_experiment(), "The experiment {} already exists".format(self.name))
        self.assertFalse(os.path.exists(self.worktree))

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
