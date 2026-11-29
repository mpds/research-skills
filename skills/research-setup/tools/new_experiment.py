#!/usr/bin/env python3
"""Create an experiment on a branch and in a worktree of its own.

Call it from anywhere inside the project:

    python3 .agents/skills/research-setup/tools/new_experiment.py <slug>

The experiment is named <today's date>-<slug>. The script makes a branch with
that name from the commit the project folder is on, checks it out as a worktree
in .worktrees/<name>/, copies .agents/skills/research-setup/tools/experiment-template/ there as
experiments/<name>/ and commits it. It prints the path of the worktree.
"""

import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*$")
TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "experiment-template")
WORKTREES = ".worktrees"


class Refusal(Exception):
    pass


def git(folder, *arguments):
    """Run git in a folder. Return whether it succeeded and what it printed."""
    result = subprocess.run(
        ("git", "-C", folder) + arguments,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def find_project_folder():
    found, listing = git(os.getcwd(), "worktree", "list", "--porcelain")
    if not found:
        raise Refusal("This folder is not inside a git repository.")
    return listing.splitlines()[0][len("worktree ") :]


def new_experiment(slug):
    if not SLUG.match(slug):
        raise Refusal("The slug may hold lowercase letters, digits and single hyphens only.")
    project = find_project_folder()
    name = "{}-{}".format(datetime.date.today().isoformat(), slug)
    worktree = os.path.join(project, WORKTREES, name)
    experiment = "experiments/" + name

    if not git(project, "rev-parse", "--verify", "--quiet", "HEAD")[0]:
        raise Refusal("The repository has no commit yet.")
    if not git(project, "check-ignore", "--quiet", WORKTREES + "/" + name)[0]:
        raise Refusal("Add the line '{}/' to .gitignore first.".format(WORKTREES))
    if git(project, "cat-file", "-e", "HEAD:" + experiment)[0]:
        raise Refusal("The experiment {} already exists.".format(name))

    made, message = git(project, "worktree", "add", "--quiet", "-b", name, worktree, "HEAD")
    if not made:
        raise Refusal("git could not make the branch and the worktree:\n" + message)
    shutil.copytree(TEMPLATE, os.path.join(worktree, "experiments", name))
    git(worktree, "add", experiment)
    committed, message = git(worktree, "commit", "--quiet", "-m", "Start experiment " + name)
    if not committed:
        raise Refusal("The worktree {} was made, but its first commit failed:\n{}".format(worktree, message))
    print(worktree)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Create an experiment on a branch and in a worktree of its own.")
    parser.add_argument("slug", help="short name of the experiment, such as error-scaling")
    options = parser.parse_args()
    try:
        return new_experiment(options.slug)
    except Refusal as refusal:
        print("new_experiment: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
