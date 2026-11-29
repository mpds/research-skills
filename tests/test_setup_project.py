"""Tests for skills/research-setup/tools/setup_project.py. Standard library only, so they also run on Python 3.6."""

import ast
import datetime
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills")
PLACE = ".agents/skills/research-setup/tools"
START = "<!-- research-skills: start -->"
END = "<!-- research-skills: end -->"
IDENTITY = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.org",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.org",
}
OWN_RULES = "# Rules of my project\n\nNever write to /storage/shared.\n"


def read(path):
    with open(path) as handle:
        return handle.read()


def write(path, text):
    with open(path, "w") as handle:
        handle.write(text)


BLOCK = read(os.path.join(SKILLS, "research-setup", "assets", "agents-block.md")).strip()
IGNORED = read(os.path.join(SKILLS, "research-setup", "assets", "gitignore"))


class SetupProjectTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project = os.path.join(os.path.realpath(self.temporary.name), "my_project")
        self.copy_skills(self.project)
        self.agents = os.path.join(self.project, "AGENTS.md")
        self.ignore = os.path.join(self.project, ".gitignore")
        self.link = os.path.join(self.project, ".claude", "skills")

    def tearDown(self):
        self.temporary.cleanup()

    def copy_skills(self, project):
        target = os.path.join(project, ".agents", "skills")
        shutil.copytree(SKILLS, target, ignore=shutil.ignore_patterns("__pycache__"))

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

    def setup_project(self, script=None, folder=None):
        script = script or os.path.join(self.project, PLACE, "setup_project.py")
        return self.run_in(folder or self.project, [sys.executable, script])

    def assert_set_up(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")

    def assert_refused(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_the_block_has_the_two_marker_lines_around_it(self):
        self.assertEqual((BLOCK.splitlines()[0], BLOCK.splitlines()[-1]), (START, END))
        self.assertEqual((BLOCK.count(START), BLOCK.count(END)), (1, 1))

    def test_in_an_empty_folder_it_makes_everything(self):
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertTrue(os.path.isdir(os.path.join(self.project, ".git")))
        self.assertEqual(read(self.agents), "# Instructions for agents\n\n" + BLOCK + "\n")
        self.assertEqual(read(self.ignore), IGNORED)
        self.assertTrue(os.path.islink(self.link))
        self.assertEqual(os.readlink(self.link), os.path.join("..", ".agents", "skills"))
        self.assertTrue(os.path.isfile(os.path.join(self.link, "experiment", "SKILL.md")))
        expected = [
            "git: the repository was made",
            "AGENTS.md: made",
            ".gitignore: {} lines added".format(len(IGNORED.splitlines())),
            ".claude/skills: the link was made",
        ]
        self.assertEqual(result.stdout.splitlines(), expected)

    def test_a_second_call_changes_nothing(self):
        self.setup_project()
        before = (read(self.agents), read(self.ignore))
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertEqual((read(self.agents), read(self.ignore)), before)
        expected = [
            "git: the repository was already there",
            "AGENTS.md: the block is up to date",
            ".gitignore: nothing to add",
            ".claude/skills: the link was already there",
        ]
        self.assertEqual(result.stdout.splitlines(), expected)

    def test_it_can_be_called_from_any_folder_and_through_the_link(self):
        self.setup_project()
        os.remove(self.agents)
        through_link = os.path.join(self.link, "research-setup", "tools", "setup_project.py")
        result = self.setup_project(script=through_link, folder=os.path.dirname(self.project))
        self.assert_set_up(result)
        self.assertEqual(read(self.agents), "# Instructions for agents\n\n" + BLOCK + "\n")

    def test_in_a_project_with_rules_of_its_own_it_adds_the_block_after_them(self):
        write(self.agents, OWN_RULES)
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertEqual(read(self.agents), OWN_RULES + "\n" + BLOCK + "\n")
        self.assertIn("AGENTS.md: the block was added at the end, after the text that was there", result.stdout)

    def test_an_update_replaces_the_block_and_nothing_else(self):
        below = "\n## More rules of mine\n\nAsk before using a GPU.\n"
        write(self.agents, OWN_RULES + "\n" + START + "\n## Experiments\n\nAn older text.\n" + END + "\n" + below)
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertEqual(read(self.agents), OWN_RULES + "\n" + BLOCK + "\n" + below)
        self.assertNotIn("An older text.", read(self.agents))
        self.assertIn("AGENTS.md: the block was replaced", result.stdout)

    def test_it_adds_only_the_ignore_lines_that_are_not_there(self):
        write(self.ignore, "*.pdb\n.worktrees/\n/outputs/")
        result = self.setup_project()
        self.assert_set_up(result)
        lines = read(self.ignore).splitlines()
        self.assertEqual(lines[:3], ["*.pdb", ".worktrees/", "/outputs/"])
        self.assertEqual(sorted(lines[3:]), sorted(set(IGNORED.splitlines()) - {".worktrees/", "/outputs/"}))
        self.assertEqual(len(lines), len(set(lines)))
        self.assertIn(".gitignore: {} lines added".format(len(IGNORED.splitlines()) - 2), result.stdout)

    def test_it_keeps_the_repository_that_is_there(self):
        self.git("init", "-q")
        self.git("config", "commit.gpgsign", "false")
        write(os.path.join(self.project, "notes.txt"), "x\n")
        self.git("add", "notes.txt")
        self.git("commit", "-q", "-m", "Start")
        start = self.git("rev-parse", "HEAD")
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertIn("git: the repository was already there", result.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), start)

    def test_after_the_first_commit_an_experiment_can_be_created(self):
        self.setup_project()
        self.git("config", "commit.gpgsign", "false")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "Set the project up")
        self.assertEqual(self.git("status", "--porcelain"), "")
        created = self.run_in(self.project, [sys.executable, PLACE + "/new_experiment.py", "toy"])
        self.assertEqual(created.returncode, 0, created.stderr)
        worktree = os.path.join(self.project, ".worktrees", datetime.date.today().isoformat() + "-toy")
        self.assertEqual(created.stdout.strip(), worktree)
        self.assertTrue(os.path.isfile(os.path.join(worktree, PLACE, "record_run.py")))
        self.assertTrue(os.path.isfile(os.path.join(worktree, ".claude", "skills", "report", "SKILL.md")))
        self.assertEqual(read(os.path.join(worktree, "AGENTS.md")), read(self.agents))

    def test_it_says_when_a_claude_file_does_not_bring_the_rules_in(self):
        claude = os.path.join(self.project, "CLAUDE.md")
        write(claude, "# Notes for Claude\n\nPrefer short answers.\n")
        result = self.setup_project()
        self.assert_set_up(result)
        self.assertEqual(len(result.stdout.splitlines()), 5)
        self.assertIn("CLAUDE.md: it does not bring AGENTS.md in", result.stdout)
        self.assertIn("Add the line '@AGENTS.md' to it.", result.stdout)
        self.assertEqual(read(claude), "# Notes for Claude\n\nPrefer short answers.\n")

    def test_it_accepts_a_claude_file_that_brings_the_rules_in(self):
        claude = os.path.join(self.project, "CLAUDE.md")
        for text in ("Prefer short answers.\n\n@AGENTS.md\n", "See @./AGENTS.md for the rules.\n"):
            with self.subTest(text):
                write(claude, text)
                self.assertIn("CLAUDE.md: it brings AGENTS.md in", self.setup_project().stdout)
        os.remove(claude)
        os.symlink("AGENTS.md", claude)
        result = self.setup_project()
        self.assertIn("CLAUDE.md: it brings AGENTS.md in", result.stdout)
        self.assertNotIn("@AGENTS.md", read(self.agents))

    def test_it_refuses_marker_lines_that_do_not_pair_and_writes_nothing(self):
        for text in (START + "\nOld text.\n", END + "\n" + START + "\n", START + "\n" + END + "\n" + START + "\n"):
            with self.subTest(text):
                write(self.agents, text)
                self.assert_refused(self.setup_project(), "AGENTS.md needs one line")
                self.assertEqual(read(self.agents), text)
                self.assertFalse(os.path.exists(self.ignore))
                self.assertFalse(os.path.lexists(self.link))
                self.assertFalse(os.path.exists(os.path.join(self.project, ".git")))

    def test_it_refuses_when_claude_skills_is_a_folder_of_its_own_and_writes_nothing(self):
        os.makedirs(os.path.join(self.link, "mine"))
        self.assert_refused(self.setup_project(), ".claude/skills is there and is not a link to .agents/skills")
        self.assertFalse(os.path.exists(self.agents))
        self.assertFalse(os.path.exists(self.ignore))
        self.assertFalse(os.path.exists(os.path.join(self.project, ".git")))

    def test_it_refuses_the_copy_that_is_not_inside_a_project(self):
        script = os.path.join(SKILLS, "research-setup", "tools", "setup_project.py")
        self.assert_refused(self.setup_project(script=script), "Copy the skills into .agents/skills/ of the project")

    def test_it_refuses_in_a_worktree(self):
        write(os.path.join(self.project, ".git"), "gitdir: /somewhere/else\n")
        self.assert_refused(self.setup_project(), "not in a worktree of it")
        self.assertFalse(os.path.exists(self.agents))

    def test_it_refuses_a_folder_below_the_top_of_a_repository(self):
        above = os.path.dirname(self.project)
        self.git("init", "-q", folder=above)
        self.assert_refused(self.setup_project(), "must be the top folder of its git repository")
        self.assertFalse(os.path.exists(self.agents))
        self.assertFalse(os.path.exists(os.path.join(self.project, ".git")))

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(os.path.join(SKILLS, "research-setup", "tools", "setup_project.py")) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
