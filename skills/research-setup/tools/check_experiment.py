#!/usr/bin/env python3
"""Check that the files of an experiment have the agreed form.

Call it from inside an experiment folder:

    python3 ../../.agents/skills/research-setup/tools/check_experiment.py
    python3 ../../.agents/skills/research-setup/tools/check_experiment.py --plan

It lists every problem it finds and writes nothing. The exit code is 1 when
there is a problem. With --plan it checks PLAN.md only, as record_run.py does
before a run. finish_experiment.py runs the whole check before the merge.

The title lines and the headings come from .agents/skills/research-setup/tools/experiment-template/. The
plan of an abandoned experiment is not checked.
"""

import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "experiment-template")
HEADING = re.compile(r"^## +(.+?)\s*$", flags=re.MULTILINE)
COMMENT = re.compile(r"<!--.*?-->", flags=re.DOTALL)
STATUS = re.compile(r"^\*\*Status:\*\* `(\w+)`", flags=re.MULTILINE)
STATUSES = ["planned", "active", "finished", "abandoned"]
MARKDOWN = ["PLAN.md", "README.md", "NOTES.md"]
FIGURE = [".py", ".pdf", ".csv"]


def read(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def sections_of(text):
    """The text under each '## ' heading, without comments, in the order of the file."""
    pieces = HEADING.split(COMMENT.sub("", text))
    return list(zip(pieces[1::2], (piece.strip() for piece in pieces[2::2])))


def form_problems(name, text, template):
    """Compare the title line, the headings and the sections of a file with its template."""
    problems = []
    start = template.split("\n", 1)[0].split("TITLE")[0]
    title = text.split("\n", 1)[0]
    if not title.startswith(start) or title[len(start) :].strip() in ("", "TITLE"):
        problems.append("{}: the first line must read '{}<title>'.".format(name, start))
    expected = [heading for heading, content in sections_of(template)]
    found = sections_of(text)
    if [heading for heading, content in found] != expected:
        message = "{}: the headings must be exactly these, in this order: {}. Found: {}."
        listed = "; ".join(heading for heading, content in found) or "none"
        problems.append(message.format(name, "; ".join(expected), listed))
    for heading, content in found:
        if not content:
            problems.append("{}: the section '{}' is empty.".format(name, heading))
    return problems


def question_of(text):
    return " ".join(dict(sections_of(text)).get("Question", "").split())


def readme_problems(readme, plan, status):
    problems = []
    if status not in STATUSES:
        message = "README.md: the status line must read **Status:** `<word>`, with one of these words: {}."
        problems.append(message.format(", ".join(STATUSES)))
    if plan is not None and status != "abandoned" and question_of(plan) not in question_of(readme):
        problems.append("README.md: the Question section must hold the question of PLAN.md word for word.")
    checked = subprocess.run(
        [sys.executable, os.path.join(HERE, "list_runs.py"), "--check"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    if checked.returncode == 1:
        problems.append("README.md: the table of runs is out of date. Update it with list_runs.py.")
    elif checked.returncode != 0:
        problems.append("README.md: " + checked.stderr.strip().replace("list_runs: ", "", 1))
    return problems


def folder_problems():
    problems = []
    others = sorted(name for name in os.listdir(".") if name.lower().endswith(".md") and name not in MARKDOWN)
    if others:
        message = "The top level of the experiment has other Markdown files than {}: {}."
        problems.append(message.format(", ".join(MARKDOWN), ", ".join(others)))
    names = os.listdir("figures") if os.path.isdir("figures") else []
    for stem in sorted(set(os.path.splitext(name)[0] for name in names if os.path.splitext(name)[1] in FIGURE)):
        missing = [stem + extension for extension in FIGURE if stem + extension not in names]
        if missing:
            problems.append("figures/: the figure '{}' lacks {}.".format(stem, " and ".join(missing)))
    return problems


def find_problems(plan_only):
    plan = read("PLAN.md")
    readme = read("README.md")
    found = STATUS.search(readme or "")
    status = found.group(1) if found else None
    problems = []
    if plan_only or status != "abandoned":
        if plan is None:
            problems.append("PLAN.md is missing.")
        else:
            problems += form_problems("PLAN.md", plan, read(os.path.join(TEMPLATE, "PLAN.md")))
    if plan_only:
        return problems
    if readme is None:
        problems.append("README.md is missing.")
    else:
        problems += form_problems("README.md", readme, read(os.path.join(TEMPLATE, "README.md")))
        problems += readme_problems(readme, plan, status)
    return problems + folder_problems()


def main():
    parser = argparse.ArgumentParser(description="Check that the files of an experiment have the agreed form.")
    parser.add_argument("--plan", action="store_true", help="check PLAN.md only")
    options = parser.parse_args()
    if os.path.basename(os.path.dirname(os.path.realpath(os.getcwd()))) != "experiments":
        print("check_experiment: Call this from inside an experiment folder, experiments/<name>/.", file=sys.stderr)
        return 2
    problems = find_problems(options.plan)
    if not problems:
        return 0
    print("check_experiment: these do not have the agreed form:", file=sys.stderr)
    for problem in problems:
        print("  - " + problem, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
