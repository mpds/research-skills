"""Tests for skills/research-setup/tools/check_experiment.py. Standard library only, so they also run on Python 3.6."""

import ast
import os
import re
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools")
SCRIPT = os.path.join(TOOLS, "check_experiment.py")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


def template(name):
    with open(os.path.join(TOOLS, "experiment-template", name)) as handle:
        return handle.read()


def filled(name):
    """A template with a title and some text under every heading."""
    return re.sub(r"(?m)^(## .+)$", r"\1\n\nSome text.", template(name).replace("TITLE", "A toy"))


class CheckExperimentTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = os.path.join(os.path.realpath(self.temporary.name), "my_project")
        self.experiment = os.path.join(root, "experiments", "2026-01-01-toy")
        self.plan = os.path.join(self.experiment, "PLAN.md")
        self.readme = os.path.join(self.experiment, "README.md")
        write(self.plan, filled("PLAN.md"))
        write(self.readme, filled("README.md"))

    def tearDown(self):
        self.temporary.cleanup()

    def check(self, *arguments, **options):
        return subprocess.run(
            [sys.executable, SCRIPT] + list(arguments),
            cwd=options.get("cwd", self.experiment),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def change(self, path, old, new):
        with open(path) as handle:
            text = handle.read()
        self.assertIn(old, text)
        write(path, text.replace(old, new))

    def assert_passes(self, *arguments):
        result = self.check(*arguments)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def assert_problem(self, message, *arguments):
        result = self.check(*arguments)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        return result

    def test_an_experiment_in_the_agreed_form_passes(self):
        self.assert_passes()
        self.assert_passes("--plan")

    def test_the_templates_as_they_are_copied_do_not_pass(self):
        write(self.plan, template("PLAN.md"))
        write(self.readme, template("README.md"))
        result = self.assert_problem("PLAN.md: the first line must read '# Plan: <title>'.")
        for message in (
            "PLAN.md: the section 'Question' is empty.",
            "PLAN.md: the section 'Out of scope' is empty.",
            "README.md: the first line must read '# <title>'.",
            "README.md: the section 'Question' is empty.",
        ):
            self.assertIn(message, result.stderr)
        self.assertNotIn("'Amendments' is empty", result.stderr)
        self.assertNotIn("'Result' is empty", result.stderr)

    def test_each_kind_of_problem_in_the_plan_is_reported(self):
        cases = [
            ("a renamed heading", "## Expected result", "## Hypothesis", "the headings must be exactly these"),
            ("a missing heading", "## Inputs\n\nSome text.\n", "", "Found: Question; Background; Expected result; Method"),
            ("an added heading", "## Method", "## Decision criteria\n\nText.\n\n## Method", "Found: Question"),
            ("a heading out of order", "## Question\n\nSome text.", "## Question\n\nSome text.\n\n## Amendments\n\nNone.", "exactly these"),
            ("an empty section", "## Method\n\nSome text.", "## Method\n", "PLAN.md: the section 'Method' is empty."),
            ("another title line", "# Plan: A toy", "# Plan for a toy", "PLAN.md: the first line must read '# Plan: <title>'."),
        ]
        for name, old, new, message in cases:
            with self.subTest(name):
                write(self.plan, filled("PLAN.md"))
                self.change(self.plan, old, new)
                self.assert_problem(message)
                self.assert_problem(message, "--plan")

    def test_a_dated_amendment_under_a_smaller_heading_passes(self):
        self.change(self.plan, "None.", "### 2026-01-02\n\nThe full run uses 400 repetitions, because 200 were too few.")
        self.assert_passes()

    def test_each_kind_of_problem_in_the_readme_is_reported(self):
        cases = [
            ("a status that is not one of the four", "`planned`", "`done`", "README.md: the status line must read"),
            ("no status line", "**Status:** `planned`\n", "", "README.md: the status line must read"),
            ("a renamed heading", "## Result", "## Findings", "README.md: the headings must be exactly these"),
            ("an empty section", "## Question\n\nSome text.", "## Question\n", "README.md: the section 'Question' is empty."),
            ("a table that is out of date", "|---|---|---|---|---|\n", "", "README.md: the table of runs is out of date."),
            ("no marker lines", "<!-- runs:end -->\n", "", "README.md: README.md needs one line"),
        ]
        for name, old, new, message in cases:
            with self.subTest(name):
                write(self.readme, filled("README.md"))
                self.change(self.readme, old, new)
                self.assert_problem(message)
                self.assert_passes("--plan")

    def test_the_readme_must_hold_the_question_of_the_plan_word_for_word(self):
        self.change(self.plan, "## Question\n\nSome text.", "## Question\n\nDoes the error shrink\nwith the sample size?")
        self.assert_problem("README.md: the Question section must hold the question of PLAN.md word for word.")
        question = "## Question\n\nDoes the error shrink with the\nsample size? `PLAN.md` has the design."
        self.change(self.readme, "## Question\n\nSome text.", question)
        self.assert_passes()
        self.change(self.readme, "Does the error shrink", "Does the error grow")
        self.assert_problem("README.md: the Question section must hold the question of PLAN.md word for word.")

    def test_other_markdown_files_at_the_top_level_are_reported(self):
        write(os.path.join(self.experiment, "NOTES.md"), "# Notes\n")
        write(os.path.join(self.experiment, "report", "review.md"), "Fine.\n")
        self.assert_passes()
        write(os.path.join(self.experiment, "SUMMARY.md"), "# Summary\n")
        self.assert_problem("The top level of the experiment has other Markdown files than")

    def test_a_figure_without_its_three_files_is_reported(self):
        for extension in ("py", "pdf", "csv"):
            write(os.path.join(self.experiment, "figures", "curve." + extension), "x\n")
        self.assert_passes()
        write(os.path.join(self.experiment, "figures", "other.pdf"), "x\n")
        self.assert_problem("figures/: the figure 'other' lacks other.py and other.csv.")

    def test_a_missing_file_is_reported(self):
        os.remove(self.plan)
        self.assert_problem("PLAN.md is missing.")
        os.remove(self.readme)
        self.assert_problem("README.md is missing.")

    def test_the_plan_of_an_abandoned_experiment_is_not_checked(self):
        write(self.plan, template("PLAN.md"))
        self.change(self.readme, "`planned`", "`abandoned`")
        self.assert_passes()
        self.assert_problem("PLAN.md: the section 'Question' is empty.", "--plan")

    def test_it_refuses_outside_an_experiment_folder(self):
        result = self.check(cwd=os.path.dirname(self.experiment))
        self.assertEqual(result.returncode, 2)
        self.assertIn("inside an experiment folder", result.stderr)

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
