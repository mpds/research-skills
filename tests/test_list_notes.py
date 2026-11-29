"""Tests for skills/research-setup/tools/list_notes.py. Standard library only, so they also run on Python 3.6."""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "research-setup", "tools")
PLACE = ".agents/skills/research-setup/tools"
SCRIPT = os.path.join(TOOLS, "list_notes.py")
HEADINGS = "Reference; Takeaway; Method; Evidence; Limits; Use in this project; Open questions"


def template():
    with open(os.path.join(TOOLS, "literature-template", "NOTE.md")) as handle:
        return handle.read()


def note(title="A paper", takeaway="It works on small data. It fails on large data."):
    """The template with a title and some text under every heading."""
    text = re.sub(r"(?m)^(## .+)$", r"\1\n\nSome text.", template().replace("TITLE", title))
    return text.replace("## Takeaway\n\nSome text.", "## Takeaway\n\n" + takeaway)


class ListNotesTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.project = os.path.realpath(self.temporary.name)
        shutil.copytree(TOOLS, os.path.join(self.project, PLACE))
        self.notes = os.path.join(self.project, "literature", "notes")
        os.makedirs(self.notes)

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, name, text):
        with open(os.path.join(self.notes, name), "w") as handle:
            handle.write(text)

    def list_notes(self, cwd=None):
        return subprocess.run(
            [sys.executable, os.path.join(self.project, PLACE, "list_notes.py")],
            cwd=cwd or self.project,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def assert_problem(self, text):
        result = self.list_notes()
        self.assertEqual(result.returncode, 1)
        self.assertIn(text, result.stderr)

    def test_the_template_has_the_agreed_headings(self):
        self.assertEqual("; ".join(re.findall(r"(?m)^## (.+)$", template())), HEADINGS)

    def test_it_prints_one_line_for_each_note_in_the_order_of_their_names(self):
        self.write("2024-silva-docking.md", note(takeaway="Docking improves\nwith more poses. But only up to 50."))
        self.write("2021-souza-folding.md", note(takeaway="Is folding solved? Not for complexes."))
        result = self.list_notes()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = "2021-souza-folding: Is folding solved?\n2024-silva-docking: Docking improves with more poses.\n"
        self.assertEqual(result.stdout, expected)
        self.assertEqual(result.stderr, "")

    def test_it_can_be_called_from_any_folder(self):
        self.write("2024-silva-docking.md", note())
        result = self.list_notes(cwd=self.notes)
        self.assertEqual(result.stdout, "2024-silva-docking: It works on small data.\n")

    def test_a_project_without_notes_gives_an_empty_list(self):
        shutil.rmtree(os.path.join(self.project, "literature"))
        result = self.list_notes()
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    def test_a_note_as_the_template_comes_is_listed_with_its_problems(self):
        self.write("2024-silva-docking.md", template())
        result = self.list_notes()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "2024-silva-docking: \n")
        self.assertIn("the first line must read '# <title of the paper>'", result.stderr)
        self.assertIn("2024-silva-docking.md: the section 'Takeaway' is empty.", result.stderr)

    def test_a_note_with_other_headings_is_a_problem(self):
        self.write("2024-silva-docking.md", note().replace("## Limits", "## Limitations and unresolved issues"))
        self.assert_problem("the headings must be exactly these, in this order: " + HEADINGS)

    def test_a_note_with_a_name_of_another_form_is_a_problem(self):
        self.write("Silva2024.md", note())
        self.assert_problem("Silva2024.md: the name must read <year>-<first author>-<slug>.md")

    def test_every_problem_of_every_note_is_listed(self):
        self.write("2024-silva-docking.md", note().replace("## Method\n\nSome text.", "## Method\n"))
        self.write("2021-souza-folding.md", note().replace("# A paper", "# "))
        result = self.list_notes()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(result.stderr.strip().splitlines()), 3)

    def test_the_script_uses_only_syntax_that_python_3_6_has(self):
        with open(SCRIPT) as handle:
            ast.parse(handle.read(), feature_version=(3, 6))


if __name__ == "__main__":
    unittest.main()
