"""Tests for skills/report/scripts/report.py. Standard library only."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "skills", "report", "scripts", "report.py")
RUN = "2026-01-01T000000Z-full"
SECTIONS = [
    "Background and question", "What was run", "How the result was measured",
    "What was found", "Limits", "Changes to the plan", "Runs and files",
]
FIGURE = (
    "\\begin{figure}[ht]\n\\includegraphics{../figures/curve.pdf}\n"
    "\\caption{The curve, from run \\texttt{%s}.}\n\\end{figure}\n" % RUN
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = os.path.join(os.path.realpath(self.temporary.name), "my_project")
        self.experiment = os.path.join(root, "experiments", "2026-01-01-toy")
        write(os.path.join(self.experiment, "runs", RUN, "run.json"), "{}\n")
        for extension in ("py", "pdf", "csv"):
            write(os.path.join(self.experiment, "figures", "curve." + extension), "x\n")
        self.tex = os.path.join(self.experiment, "report", "report.tex")

    def tearDown(self):
        self.temporary.cleanup()

    def report(self, action, cwd=None):
        return subprocess.run(
            [sys.executable, SCRIPT, action],
            cwd=cwd or self.experiment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def read_tex(self):
        with open(self.tex) as handle:
            return handle.read()

    def write_complete_report(self, figure=""):
        self.assertEqual(self.report("start").returncode, 0)
        text = self.read_tex()
        text = text.replace("\\title{TITLE}", "\\title{A toy}")
        text = text.replace("Author: AGENT $\\cdot$ Model: MODEL", "Author: Tester $\\cdot$ Model: None")
        text = text.replace("\\begin{abstract}\n", "\\begin{abstract}\nIt worked.\n")
        for name in SECTIONS:
            content = "Some text about run \\texttt{%s}.\n" % RUN
            if name == "What was found":
                content += figure
            text = text.replace("\\section{%s}\n" % name, "\\section{%s}\n\n%s" % (name, content))
        write(self.tex, text)
        return text

    def assert_not_built(self, message):
        result = self.report("build")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.experiment, "report", "report.pdf")))

    def test_start_fills_in_the_project_the_experiment_and_the_date(self):
        result = self.report("start")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = self.read_tex()
        self.assertIn("Project \\texttt{my\\_project}", text)
        self.assertIn("Experiment \\texttt{2026-01-01-toy}", text)
        self.assertRegex(text, r"\\date\{\d{1,2} [A-Z][a-z]+ \d{4}\}")
        self.assertIn("\\title{TITLE}", text)
        self.assertIn("Author: AGENT $\\cdot$ Model: MODEL", text)

    def test_in_a_worktree_start_names_the_project_and_not_the_worktree(self):
        project = os.path.dirname(os.path.dirname(self.experiment))
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false")
        worktree = os.path.join(project, ".worktrees", "other")
        for arguments in (
            ("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "Start"),
            ("worktree", "add", "-q", "-b", "other", worktree),
        ):
            subprocess.check_call(("git", "-C", project) + identity + arguments, stderr=subprocess.DEVNULL)
        experiment = os.path.join(worktree, "experiments", "2026-01-01-toy")
        self.assertEqual(self.report("start", cwd=experiment).returncode, 0)
        with open(os.path.join(experiment, "report", "report.tex")) as handle:
            self.assertIn("Project \\texttt{my\\_project}", handle.read())

    def test_start_refuses_to_replace_a_report(self):
        self.report("start")
        result = self.report("start")
        self.assertEqual(result.returncode, 2)
        self.assertIn("already exists", result.stderr)

    def test_both_actions_refuse_outside_an_experiment_folder(self):
        outside = os.path.dirname(self.experiment)
        self.assertEqual(self.report("start", cwd=outside).returncode, 2)
        self.assertEqual(self.report("build", cwd=outside).returncode, 2)

    def test_build_refuses_without_a_report(self):
        result = self.report("build")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Run start first", result.stderr)

    def test_a_fresh_report_is_not_built(self):
        self.report("start")
        self.assert_not_built("TITLE, AGENT, MODEL")

    def test_each_kind_of_problem_stops_the_build(self):
        cases = [
            ("a changed preamble", "\\usepackage{tikz}", "\\usepackage{tikz}\n\\usepackage{fancyhdr}", "preamble differs"),
            ("a placeholder", "Author: Tester", "Author: AGENT", "still holds: AGENT"),
            ("a changed author line", "Author: Tester $\\cdot$ Model: None", "Tester (None)", "author line must read"),
            ("a renamed section", "\\section{What was found}", "\\section{Results}", "exactly these"),
            ("an extra section", "\\section{Limits}", "\\section{Discussion}\n\nText.\n\n\\section{Limits}", "exactly these"),
            ("an empty summary", "It worked.\n", "", "summary"),
            ("a figure without a caption", "\\caption{The curve, from run \\texttt{%s}.}\n" % RUN, "", "Figure 1 has no"),
            ("a figure from elsewhere", "../figures/curve.pdf", "../plots/curve.pdf", "not in the figures/ folder"),
            ("a figure that does not exist", "../figures/curve.pdf", "../figures/other.pdf", "does not exist"),
            ("an unknown run", "\\section{Limits}\n\n", "\\section{Limits}\n\nSee 2026-01-02T000000Z-other. ", "which does not exist"),
        ]
        for name, old, new, message in cases:
            with self.subTest(name):
                shutil.rmtree(os.path.dirname(self.tex), ignore_errors=True)
                text = self.write_complete_report(figure=FIGURE)
                self.assertIn(old, text)
                write(self.tex, text.replace(old, new))
                self.assert_not_built(message)

    def test_an_empty_section_stops_the_build(self):
        text = self.write_complete_report()
        write(self.tex, text.replace("\\section{Limits}\n\nSome text about run \\texttt{%s}.\n" % RUN, "\\section{Limits}\n\n"))
        self.assert_not_built("The section 'Limits' is empty")

    def test_a_figure_without_its_data_file_stops_the_build(self):
        self.write_complete_report(figure=FIGURE)
        os.remove(os.path.join(self.experiment, "figures", "curve.csv"))
        self.assert_not_built("lacks curve.csv")

    def test_a_run_that_is_not_named_stops_the_build(self):
        self.write_complete_report()
        write(os.path.join(self.experiment, "runs", "2026-01-02T000000Z-pilot", "run.json"), "{}\n")
        self.assert_not_built("2026-01-02T000000Z-pilot is not named")

    @unittest.skipIf(shutil.which("latexmk") is None, "latexmk is not installed")
    def test_a_complete_report_is_built(self):
        self.write_complete_report()
        result = self.report("build")
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(self.experiment, "report", "report.pdf"), "rb") as handle:
            self.assertEqual(handle.read(5), b"%PDF-")

    @unittest.skipIf(shutil.which("latexmk") is None, "latexmk is not installed")
    def test_a_latex_error_is_reported(self):
        text = self.write_complete_report()
        write(self.tex, text.replace("It worked.", "It \\undefinedcommand worked."))
        result = self.report("build")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Undefined control sequence", result.stderr)


if __name__ == "__main__":
    unittest.main()
