#!/usr/bin/env python3
"""Start and build the report of an experiment.

Call it from inside an experiment folder:

    python3 <skill folder>/scripts/report.py start
    python3 <skill folder>/scripts/report.py build

start copies the template to report/report.tex and fills in the project, the
experiment and the date. build checks report/report.tex and then makes
report/report.pdf with latexmk.
"""

import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "report.tex")
PLACEHOLDERS = ["TITLE", "PROJECT", "EXPERIMENT", "AGENT", "MODEL", "DATE"]
MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
RUN_ID = re.compile(r"\d{4}-\d{2}-\d{2}T\d{6}Z-[a-z0-9]+(?:-[a-z0-9]+)*")
SECTION = re.compile(r"^\\section\{(.+)\}\s*$", flags=re.MULTILINE)
AUTHOR = re.compile(r"Author: \S.*? \$\\cdot\$ Model: \S")


class Refusal(Exception):
    pass


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def project_name(folder):
    """The name of the project folder, also when the folder given is a worktree of it."""
    command = ("git", "-C", folder, "worktree", "list", "--porcelain")
    try:
        listing = subprocess.check_output(command, stderr=subprocess.DEVNULL).decode("utf-8")
        folder = listing.splitlines()[0][len("worktree ") :]
    except (subprocess.CalledProcessError, OSError, IndexError):
        pass
    return os.path.basename(folder)


def locate():
    experiment_folder = os.path.realpath(os.getcwd())
    experiments = os.path.dirname(experiment_folder)
    if os.path.basename(experiments) != "experiments":
        raise Refusal("Call this from inside an experiment folder, experiments/<name>/.")
    return project_name(os.path.dirname(experiments)), os.path.basename(experiment_folder)


def in_typewriter(name):
    return "\\texttt{" + re.sub(r"([_#%&$])", r"\\\1", name) + "}"


def start():
    project, experiment = locate()
    if os.path.exists("report/report.tex"):
        raise Refusal("report/report.tex already exists.")
    today = datetime.date.today()
    date = "{} {} {}".format(today.day, MONTHS[today.month - 1], today.year)
    text = read(TEMPLATE)
    text = text.replace("\\texttt{PROJECT}", in_typewriter(project))
    text = text.replace("\\texttt{EXPERIMENT}", in_typewriter(experiment))
    text = text.replace("\\date{DATE}", "\\date{" + date + "}")
    os.makedirs("report", exist_ok=True)
    with open("report/report.tex", "w", encoding="utf-8") as handle:
        handle.write(text)
    print("report: wrote report/report.tex", file=sys.stderr)
    return 0


def preamble(text):
    lines = text.split("\\title{", 1)[0].splitlines()
    return [line.rstrip() for line in lines]


def section_problems(body, expected):
    found = SECTION.findall(body)
    if found != expected:
        return [
            "The sections must be exactly these, in this order: {}. Found: {}.".format(
                "; ".join(expected), "; ".join(found) or "none"
            )
        ]
    problems = []
    summary = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", body, flags=re.DOTALL)
    if summary is None or not summary.group(1).strip():
        problems.append("The summary, which is the abstract, is empty.")
    pieces = SECTION.split(body)[1:]
    for name, content in zip(pieces[0::2], pieces[1::2]):
        content = content.replace("\\appendix", "").replace("\\end{document}", "")
        if not content.strip():
            problems.append("The section '{}' is empty.".format(name))
    return problems


def float_problems(body):
    problems = []
    for kind in ("figure", "table"):
        blocks = re.findall(r"\\begin\{%s\*?\}(.*?)\\end\{%s\*?\}" % (kind, kind), body, flags=re.DOTALL)
        for number, block in enumerate(blocks, 1):
            if "\\caption" not in block:
                problems.append("{} {} has no \\caption.".format(kind.capitalize(), number))
    return problems


def graphic_problems(body):
    problems = []
    for name in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", body):
        path = os.path.normpath(os.path.join("report", name))
        if not os.path.splitext(path)[1]:
            path += ".pdf"
        stem = os.path.splitext(path)[0]
        if os.path.dirname(path) != "figures":
            problems.append("The figure {} is not in the figures/ folder of the experiment.".format(name))
        elif not os.path.isfile(path):
            problems.append("The figure {} does not exist.".format(path))
        else:
            for needed in (stem + ".py", stem + ".csv"):
                if not os.path.isfile(needed):
                    problems.append("The figure {} lacks {} beside it.".format(path, os.path.basename(needed)))
    return problems


def run_problems(body):
    recorded = []
    if os.path.isdir("runs"):
        recorded = sorted(name for name in os.listdir("runs") if os.path.isfile(os.path.join("runs", name, "run.json")))
    named = set(RUN_ID.findall(body))
    problems = ["The run {} is not named in the report.".format(run) for run in recorded if run not in named]
    problems += ["The report names the run {}, which does not exist.".format(run) for run in sorted(named - set(recorded))]
    return problems


def find_problems(text, template):
    problems = []
    if "\\title{" not in text or "\\begin{document}" not in text:
        return ["The report has no \\title or no \\begin{document}."]
    if preamble(text) != preamble(template):
        problems.append("The preamble differs from the template's. Restore the lines above \\title.")
    title_block = text.split("\\title{", 1)[1].split("\\begin{document}", 1)[0]
    left = [word for word in PLACEHOLDERS if re.search(r"\b" + word + r"\b", title_block)]
    if left:
        problems.append("The title block still holds: {}.".format(", ".join(left)))
    if not AUTHOR.search(title_block):
        problems.append("The author line must read: Author: <agent> $\\cdot$ Model: <model>.")
    body = re.sub(r"(?<!\\)%.*", "", text)
    problems += section_problems(body, SECTION.findall(template))
    problems += float_problems(body)
    problems += graphic_problems(body)
    problems += run_problems(body)
    return problems


def latex_errors():
    try:
        with open("report/build/report.log", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    errors = []
    for index, line in enumerate(lines):
        if line.startswith("!"):
            errors += lines[index : index + 3]
    return errors


def build():
    locate()
    if not os.path.isfile("report/report.tex"):
        raise Refusal("There is no report/report.tex. Run start first.")
    problems = find_problems(read("report/report.tex"), read(TEMPLATE))
    if problems:
        print("report: not built. Fix these first:", file=sys.stderr)
        for problem in problems:
            print("  - " + problem, file=sys.stderr)
        return 1
    if shutil.which("latexmk") is None:
        raise Refusal("latexmk is not installed.")
    command = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-outdir=build", "report.tex"]
    result = subprocess.run(command, cwd="report", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode != 0:
        print("report: LaTeX stopped with an error. From report/build/report.log:", file=sys.stderr)
        for line in latex_errors():
            print("  " + line, file=sys.stderr)
        return 1
    shutil.copyfile("report/build/report.pdf", "report/report.pdf")
    print("report: wrote report/report.pdf", file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Start and build the report of an experiment.")
    parser.add_argument("action", choices=["start", "build"])
    options = parser.parse_args()
    try:
        return start() if options.action == "start" else build()
    except Refusal as refusal:
        print("report: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
