#!/usr/bin/env python3
"""Run a command as a recorded run of an experiment.

Call it from inside an experiment folder:

    python3 ../../.agents/skills/research-setup/tools/record_run.py --label full --purpose "Answer the question." -- \\
        python3 estimate.py --seed 1 --run-dir {run_dir}

It creates runs/<UTC timestamp>-<label>/, replaces {run_dir} in the command
with that folder, runs the command and writes run.json there. It refuses to
start while the repository has uncommitted changes outside run folders, while
PLAN.md does not pass check_experiment.py, and while the status in README.md is
not active, the status that records the user's approval of the plan.

The folder {run_dir}/outputs exists when the command starts. It is a link to
outputs/<experiment>/<run>/ in a folder that all the worktrees of this clone
share: the project folder, or on another machine the folder that remote.py set
up. The outputs of the earlier runs that this machine holds are linked into the
worktree in the same way, so a command reads them under
experiments/<experiment>/runs/<run>/outputs/. A run that writes nothing to its
outputs keeps neither the folder nor the link.

When the command starts with a Python interpreter, the record gets the version
of that interpreter. For another command, give the version with --python.

Where git is not installed, as on the compute nodes of some clusters, it can
start a run only in a checkout that remote.py made. It reads the commit from
the files of that checkout and writes null for "dirty", because it cannot look
for changes itself: remote.py did that before the command started.
"""

import argparse
import glob
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone

SCHEMA = 1
PLACEHOLDER = "{run_dir}"
LABEL = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*$")
INSIDE_A_RUN_FOLDER = re.compile(r"experiments/[^/]+/runs/")
STATUS = re.compile(r"^\*\*Status:\*\* `(\w+)`", flags=re.MULTILINE)
COMMIT = re.compile(r"[0-9a-f]{40}$|[0-9a-f]{64}$")
PYTHON = re.compile(r"python[0-9.]*$")
FOLDERS_OF_WORKTREES = (".worktrees", "checkouts")


class Refusal(Exception):
    pass


def git(root, *arguments):
    output = subprocess.check_output(("git", "-C", root) + arguments, stderr=subprocess.DEVNULL)
    return output.decode("utf-8")


def find_project_root(folder):
    try:
        return os.path.realpath(git(folder, "rev-parse", "--show-toplevel").strip())
    except (subprocess.CalledProcessError, OSError):
        raise Refusal("This folder is not inside a git repository.")


def find_checkout_without_git(folder):
    """The top folder and the commit of a checkout that remote.py made, read from the files of git."""
    root = folder
    while not os.path.exists(os.path.join(root, ".git")):
        if os.path.dirname(root) == root:
            raise Refusal("This folder is not inside a git repository.")
        root = os.path.dirname(root)
    try:
        folder_of_git = os.path.join(root, ".git")
        if os.path.isfile(folder_of_git):
            with open(folder_of_git, encoding="utf-8") as handle:
                folder_of_git = os.path.join(root, handle.read().strip()[len("gitdir: ") :])
        with open(os.path.join(folder_of_git, "HEAD"), encoding="utf-8") as handle:
            head = handle.read().strip()
    except OSError:
        head = ""
    if not COMMIT.match(head):
        raise Refusal("git is not installed here, so a run can start only in a checkout that remote.py made.")
    return root, head


def current_commit(root):
    try:
        return git(root, "rev-parse", "HEAD").strip()
    except subprocess.CalledProcessError:
        raise Refusal("The repository has no commit yet.")


def uncommitted_paths(root):
    entries = git(root, "status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    paths = []
    position = 0
    while position < len(entries):
        entry = entries[position]
        position += 1
        if not entry:
            continue
        state, path = entry[:2], entry[3:]
        if state[0] in "RC":
            position += 1
        if not INSIDE_A_RUN_FOLDER.match(path):
            paths.append(path)
    return paths


def plan_problems():
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_experiment.py")
    command = [sys.executable, checker, "--plan"]
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    return result.stderr.strip() if result.returncode != 0 else ""


def read_status():
    try:
        with open("README.md", encoding="utf-8") as handle:
            found = STATUS.search(handle.read())
    except OSError:
        return None
    return found.group(1) if found else None


def python_version_of(command):
    """The version of the Python interpreter that the command starts with, or None for another command."""
    if not PYTHON.match(os.path.basename(command[0])):
        return None
    question = [command[0], "-c", "import platform; print(platform.python_version())"]
    try:
        answer = subprocess.run(
            question, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.strip() or None if answer.returncode == 0 else None


def describe_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return {"bytes": os.path.getsize(path), "sha256": digest.hexdigest()}


def describe_inputs(root, declarations):
    inputs = {}
    for declaration in declarations:
        name, separator, path = declaration.partition("=")
        if not (name and separator and path):
            raise Refusal("Give each input as NAME=PATH, not '{}'.".format(declaration))
        if not os.path.isfile(path):
            raise Refusal("The input '{}' is not a file: {}".format(name, path))
        location = os.path.abspath(path)
        if location.startswith(root + os.sep):
            location = os.path.relpath(location, root).replace(os.sep, "/")
        inputs[name] = dict({"path": location}, **describe_file(path))
    return inputs


def find_shared_outputs(root):
    """The folder that holds the outputs of every run. The worktrees of a clone share it, and it outlives them."""
    above = os.path.dirname(root)
    is_worktree = os.path.isfile(os.path.join(root, ".git")) and os.path.basename(above) in FOLDERS_OF_WORKTREES
    return os.path.join(os.path.dirname(above) if is_worktree else root, "outputs")


def link_outputs(root, shared, experiment, run):
    """Make runs/<run>/outputs in this worktree a link to the outputs of that run in the shared folder."""
    link = os.path.join(root, "experiments", experiment, "runs", run, "outputs")
    if not os.path.lexists(link):
        os.makedirs(os.path.dirname(link), exist_ok=True)
        try:
            os.symlink(os.path.relpath(os.path.join(shared, experiment, run), os.path.dirname(link)), link)
        except FileExistsError:
            pass


def link_earlier_outputs(root, shared):
    """Link the outputs of every run that has some, for the experiments that this worktree has."""
    for kept in glob.glob(os.path.join(glob.escape(shared), "*", "*")):
        experiment, run = kept.split(os.sep)[-2:]
        if os.path.isdir(kept) and os.path.isdir(os.path.join(root, "experiments", experiment)):
            link_outputs(root, shared, experiment, run)


def drop_empty_outputs(run_folder, kept):
    """Remove the outputs folder of a run that wrote nothing there, and the link to it."""
    try:
        os.rmdir(kept)
    except OSError:
        return
    link = os.path.join(run_folder, "outputs")
    if os.path.islink(link):
        os.unlink(link)


def describe_outputs(run_folder):
    outputs = {}
    link = os.path.join(run_folder, "outputs")
    for top in [run_folder] + ([link] if os.path.islink(link) else []):
        for folder, subfolders, names in os.walk(top):
            for name in names:
                path = os.path.join(folder, name)
                inside = os.path.relpath(path, run_folder).replace(os.sep, "/")
                if inside != "run.json" and os.path.isfile(path):
                    outputs[inside] = describe_file(path)
    return dict(sorted(outputs.items()))


def write_record(run_folder, record):
    unfinished = os.path.join(run_folder, "run.json.tmp")
    with open(unfinished, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(unfinished, os.path.join(run_folder, "run.json"))


def run_command(command):
    signals_received = []
    child = []

    def on_signal(number, frame):
        signals_received.append(number)
        if number == signal.SIGTERM and child and child[0].poll() is None:
            child[0].terminate()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    try:
        child.append(subprocess.Popen(command))
    except OSError as error:
        print("record_run: the command could not be started: {}".format(error), file=sys.stderr)
        return 127, "failed"
    exit_code = child[0].wait()
    if exit_code == 0:
        return exit_code, "completed"
    return exit_code, "cancelled" if signals_received else "failed"


def record_run(options, command):
    experiment_folder = os.path.realpath(os.getcwd())
    has_git = shutil.which("git") is not None
    if has_git:
        root, commit = find_project_root(experiment_folder), None
    else:
        root, commit = find_checkout_without_git(experiment_folder)
    cwd = os.path.relpath(experiment_folder, root).replace(os.sep, "/")
    parts = cwd.split("/")
    if len(parts) != 2 or parts[0] != "experiments":
        raise Refusal("Call this from inside an experiment folder, experiments/<name>/.")
    if not LABEL.match(options.label):
        raise Refusal("The label may hold lowercase letters, digits and single hyphens only.")
    if not any(PLACEHOLDER in argument for argument in command):
        raise Refusal("The command must contain {run_dir}, so that it knows where to write.")
    problems = plan_problems()
    if problems:
        raise Refusal("The plan is not ready for a run.\n" + problems)
    status = read_status()
    if status != "active":
        message = "A run needs the status active in README.md, which records that the user approved the plan. It is {}."
        raise Refusal(message.format(status or "missing"))
    if has_git:
        commit = current_commit(root)
        uncommitted = uncommitted_paths(root)
        if uncommitted:
            listing = "\n".join("  " + path for path in uncommitted)
            raise Refusal("Commit these files before starting a run:\n" + listing)
    shared = find_shared_outputs(root)
    link_earlier_outputs(root, shared)
    inputs = describe_inputs(root, options.input)

    started = datetime.now(timezone.utc)
    run_id = started.strftime("%Y-%m-%dT%H%M%SZ") + "-" + options.label
    run_folder = "runs/" + run_id
    kept = os.path.join(shared, parts[1], run_id)
    try:
        os.makedirs(run_folder)
        os.makedirs(kept)
    except FileExistsError:
        raise Refusal("The run folder already exists: " + run_folder)
    link_outputs(root, shared, parts[1], run_id)

    command = [argument.replace(PLACEHOLDER, run_folder) for argument in command]
    record = {
        "schema": SCHEMA,
        "id": run_id,
        "experiment": parts[1],
        "purpose": options.purpose,
        "status": "running",
        "started_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ended_at": None,
        "elapsed_seconds": None,
        "exit_code": None,
        "command": " ".join(shlex.quote(argument) for argument in command),
        "cwd": cwd,
        "host": socket.gethostname(),
        "code": {"commit": commit, "dirty": False if has_git else None},
        "inputs": inputs,
        "environment": {"platform": platform.platform(), "python": options.python or python_version_of(command)},
        "outputs": {},
        "extra": {},
    }
    write_record(run_folder, record)

    clock = time.monotonic()
    exit_code, status = run_command(command)
    elapsed = round(time.monotonic() - clock, 2)

    drop_empty_outputs(run_folder, kept)
    record.update(
        status=status,
        ended_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        elapsed_seconds=elapsed,
        exit_code=exit_code,
        outputs=describe_outputs(run_folder),
    )
    write_record(run_folder, record)
    print("record_run: {} {} after {} s".format(run_folder, status, elapsed), file=sys.stderr)
    return exit_code if exit_code >= 0 else 128 - exit_code


def parse_arguments(arguments):
    split = arguments.index("--") if "--" in arguments else len(arguments)
    parser = argparse.ArgumentParser(
        description="Run a command as a recorded run of an experiment.",
        usage="record_run.py --label LABEL --purpose TEXT [--input NAME=PATH] [--python VERSION] -- COMMAND",
    )
    parser.add_argument("--label", required=True, help="short name of the run, such as pilot or full")
    parser.add_argument("--purpose", required=True, help="one sentence on what the run is for")
    parser.add_argument("--input", action="append", default=[], metavar="NAME=PATH", help="a file the command reads")
    parser.add_argument("--python", metavar="VERSION", help="Python version, for a command that does not start with python")
    options = parser.parse_args(arguments[:split])
    command = arguments[split + 1 :]
    if not command:
        raise Refusal("Put the command to run after '--'.")
    return options, command


def main():
    try:
        options, command = parse_arguments(sys.argv[1:])
        return record_run(options, command)
    except Refusal as refusal:
        print("record_run: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
