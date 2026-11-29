#!/usr/bin/env python3
"""Run an experiment on another machine and bring its run folders back.

A machine is a git remote of this clone, so its address is in .git/config and
is never committed. On the machine, the folder at that address is a repository
that only receives pushes. It holds one checkout for each commit that has runs,
checkouts/<commit>/. Nothing is edited or committed there.

Set a machine up once, from anywhere inside the project:

    python3 .agents/skills/research-setup/tools/remote.py add <machine> <user>@<host>:<folder>

Run a command there, from inside the experiment folder:

    python3 ../../.agents/skills/research-setup/tools/remote.py run <machine> -- <command>

It pushes the branch, makes the checkout of the commit this folder is on, and
runs the command inside the same experiment folder of that checkout. The
command is what would be run here: a call of record_run.py, or sbatch with a
job script that calls record_run.py. With --detach the command keeps running
after the connection closes, and its output goes to a file in logs/ on the
machine. It refuses while anything outside run folders is uncommitted here,
while record_run.py would refuse a run here because of the plan or the status,
and when the checkout holds a file that is new or changed.

Bring back the run folders that were made there:

    python3 ../../.agents/skills/research-setup/tools/remote.py fetch <machine>

It copies the files that git does not ignore, so the outputs/ folders stay on
the machine. It lists the runs whose record is new or changed here, and those
that are still running. A record that has ended here is not replaced by one
that says running, so a run that mark_dead.py marked stays marked.

Wait until a job or a process on the machine is over, then bring the run
folders back as fetch does:

    python3 ../../.agents/skills/research-setup/tools/remote.py wait <machine> --job <number>
    python3 ../../.agents/skills/research-setup/tools/remote.py wait <machine> --process <number>

A job is one of Slurm, with the number that sbatch printed. A process is the
one that run --detach started. It asks the machine once a minute, and it goes
on asking while the machine gives no answer. Then it prints one line that says
what ended and where, and the lines of fetch.

The address may also be a folder on this machine, given as an absolute path.
"""

import argparse
import io
import json
import os
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*$")
OVER_SSH = re.compile(r"([^/:]+):(.+)$")
INSIDE_A_RUN_FOLDER = re.compile(r"experiments/[^/]+/runs/")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20"]
CAPTURED = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "universal_newlines": True}
RECEIVES_PUSHES = '[ "$(git -C {0} rev-parse --git-dir 2>/dev/null)" = . ]'
NOT_PREPARED = 96
CHANGED = 97
STATUS = re.compile(r"^\*\*Status:\*\* `(\w+)`", flags=re.MULTILINE)
ASK = {"job": "squeue --noheader --format=%T --jobs={}", "process": "ps -o pid= -p {}"}
NUMBER = {"job": re.compile(r"[0-9]+(_[0-9]+)?$"), "process": re.compile(r"[0-9]+$")}
STATES_OF_A_JOB_THAT_IS_OVER = {
    "BOOT_FAIL", "CANCELLED", "COMPLETED", "DEADLINE", "FAILED", "NODE_FAIL", "OUT_OF_MEMORY", "PREEMPTED", "TIMEOUT",
}
NO_SUCH_PROGRAM = 127

MAKE_REPOSITORY = """
if {receives_pushes}; then exit 0; fi
if [ -e {place} ] && [ -n "$(ls -A {place})" ]; then exit {not_prepared}; fi
mkdir -p {place} && git init --quiet --bare {place}
"""

ENTER_CHECKOUT = """
root=$(cd {place} && pwd) || exit {not_prepared}
cd "$root" || exit {not_prepared}
if [ ! -d {checkout} ]; then
    git worktree prune
    git worktree add --quiet --detach {checkout} {commit} || exit {not_prepared}
fi
[ "$(git -C {checkout} rev-parse HEAD)" = {commit} ] || exit {not_prepared}
changed=$(git -C {checkout} status --porcelain --untracked-files=all | grep -v -E '^.. "?experiments/[^/]+/runs/')
if [ -n "$changed" ]; then echo "$changed" >&2; exit {changed}; fi
cd {checkout}/experiments/{name} || exit {not_prepared}
"""

START_DETACHED = """
mkdir -p "$root/logs" || exit {not_prepared}
log="$root/logs/{stamp}-{name}.log"
nohup {command} > "$log" 2>&1 < /dev/null &
echo "$! $log"
"""

PACK_RUNS = """
cd {place}/checkouts 2>/dev/null || exit 0
for checkout in *; do
    [ -d "$checkout/experiments/{name}/runs" ] || continue
    git -C "$checkout" ls-files --others --exclude-per-directory=.gitignore -z -- experiments/{name}/runs |
        COPYFILE_DISABLE=1 tar -C "$checkout" -cf - --null -T - || exit 1
done
"""


class Refusal(Exception):
    pass


def git(folder, *arguments):
    """Run git in a folder. Return whether it succeeded and what it printed."""
    environment = dict(os.environ)
    environment.setdefault("GIT_SSH_COMMAND", " ".join(SSH))
    result = subprocess.run(("git", "-C", folder) + arguments, env=environment, **CAPTURED)
    return result.returncode == 0, (result.stdout + result.stderr).rstrip()


def split_address(address):
    """The host of an address, or None for a folder on this machine, and the folder."""
    over_ssh = OVER_SSH.match(address)
    if "://" not in address and over_ssh and not over_ssh.group(2).startswith("~"):
        return over_ssh.group(1), over_ssh.group(2)
    if "://" not in address and not over_ssh and os.path.isabs(address):
        return None, address
    raise Refusal(
        "Give the address as <user>@<host>:<folder>, or as an absolute path on this machine. "
        "A folder that does not start with / is taken from the home folder, so leave out ~/."
    )


def read_address(folder, machine):
    known, address = git(folder, "remote", "get-url", machine)
    if not known:
        message = "There is no machine named {0}. Set it up with: remote.py add {0} <address>"
        raise Refusal(message.format(machine))
    return split_address(address)


def command_on(host, script):
    """The command that runs a shell script on the machine, or here when the machine is a folder."""
    return ["sh", "-c", script] if host is None else SSH + [host, "sh -c " + shlex.quote(script)]


def find_experiment():
    """The top folder of this worktree and the name of the experiment that this folder holds."""
    here = os.path.realpath(os.getcwd())
    found, top = git(here, "rev-parse", "--show-toplevel")
    if not found:
        raise Refusal("This folder is not inside a git repository.")
    parts = os.path.relpath(here, os.path.realpath(top)).split(os.sep)
    if len(parts) != 2 or parts[0] != "experiments":
        raise Refusal("Call this from inside an experiment folder, experiments/<name>/.")
    return top, parts[1]


def find_branch(folder):
    on_a_branch, branch = git(folder, "symbolic-ref", "--quiet", "--short", "HEAD")
    if not on_a_branch:
        raise Refusal("This folder is not on a branch.")
    return branch


def uncommitted_paths(top):
    listing = git(top, "status", "--porcelain", "--untracked-files=all")[1]
    paths = [line[3:] for line in listing.splitlines()]
    return [path for path in paths if not INSIDE_A_RUN_FOLDER.match(path.strip('"'))]


def plan_problems():
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_experiment.py")
    result = subprocess.run([sys.executable, checker, "--plan"], **CAPTURED)
    return result.stderr.strip() if result.returncode != 0 else ""


def read_status():
    try:
        with open("README.md", encoding="utf-8") as handle:
            found = STATUS.search(handle.read())
    except OSError:
        return None
    return found.group(1) if found else None


def add(machine, address):
    here = os.getcwd()
    if not NAME.match(machine):
        raise Refusal("The name of a machine may hold letters, digits, dots, hyphens and underscores only.")
    if not git(here, "rev-parse", "--show-toplevel")[0]:
        raise Refusal("This folder is not inside a git repository.")
    if git(here, "remote", "get-url", machine)[0]:
        raise Refusal("There is already a remote named {}.".format(machine))
    branch = find_branch(here)
    host, folder = split_address(address)

    place = shlex.quote(folder)
    script = MAKE_REPOSITORY.format(
        receives_pushes=RECEIVES_PUSHES.format(place), place=place, not_prepared=NOT_PREPARED
    )
    made = subprocess.run(command_on(host, script), **CAPTURED)
    if made.returncode == NOT_PREPARED:
        message = "The folder {} there is not empty and is not a repository that this script made."
        raise Refusal(message.format(folder))
    if made.returncode != 0:
        message = "The repository could not be made at {}:\n{}"
        raise Refusal(message.format(address, (made.stdout + made.stderr).strip()))
    git(here, "remote", "add", machine, address)
    pushed, message = git(here, "push", "--quiet", machine, "HEAD:refs/heads/" + branch)
    if not pushed:
        git(here, "remote", "remove", machine)
        raise Refusal("The repository is made at {}, but the first push failed:\n{}".format(address, message))
    print("remote: the machine {} is ready.".format(machine), file=sys.stderr)
    return 0


def run(machine, command, detach):
    top, name = find_experiment()
    host, folder = read_address(top, machine)
    uncommitted = uncommitted_paths(top)
    if uncommitted:
        listing = "\n".join("  " + path for path in uncommitted)
        raise Refusal("Commit these files first, because only commits reach the machine:\n" + listing)
    problems = plan_problems()
    if problems:
        raise Refusal("The plan is not ready for a run.\n" + problems)
    status = read_status()
    if status != "active":
        message = "A run needs the status active in README.md, which records that the user approved the plan. It is {}."
        raise Refusal(message.format(status or "missing"))
    branch = find_branch(top)
    commit = git(top, "rev-parse", "HEAD")[1]

    place = shlex.quote(folder)
    answer = subprocess.run(command_on(host, RECEIVES_PUSHES.format(place)), **CAPTURED)
    if answer.returncode != 0:
        message = "The machine {0} has no repository at its address that this script made. {1}"
        raise Refusal(message.format(machine, answer.stderr.strip()).rstrip())
    pushed, message = git(top, "push", "--quiet", machine, "HEAD:refs/heads/" + branch)
    if not pushed:
        raise Refusal("The push to {} failed:\n{}".format(machine, message))

    words = {
        "place": place,
        "checkout": "checkouts/" + commit[:12],
        "commit": commit,
        "name": shlex.quote(name),
        "command": " ".join(shlex.quote(argument) for argument in command),
        "stamp": time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime()),
        "not_prepared": NOT_PREPARED,
        "changed": CHANGED,
    }
    script = ENTER_CHECKOUT.format(**words)
    if detach:
        started = subprocess.run(command_on(host, script + START_DETACHED.format(**words)), **CAPTURED)
        sys.stderr.write(started.stderr)
        exit_code = started.returncode
    else:
        exit_code = subprocess.run(command_on(host, script + words["command"])).returncode
    if exit_code == NOT_PREPARED:
        raise Refusal("The checkout of the commit {} could not be made on {}.".format(commit[:12], machine))
    if exit_code == CHANGED:
        message = (
            "The checkout of the commit {} on {} holds the new or changed files listed above. Nothing may be "
            "edited in a checkout: delete them there, or commit a change here, which gets a checkout of its own. "
            "Files that a build makes belong in .gitignore."
        )
        raise Refusal(message.format(commit[:12], machine))
    if not detach:
        return exit_code
    if exit_code != 0:
        raise Refusal("The command could not be started on {}.".format(machine))
    process, log = started.stdout.strip().split(" ", 1)
    message = "remote: started on {} as process {}. Its output goes to this file there:\n{}"
    print(message.format(machine, process, log), file=sys.stderr)
    return 0


def unpack(stream, name):
    """Write the files of the archives under runs/. Return the names of the runs they belong to."""
    runs = set()
    try:
        archives = tarfile.open(fileobj=stream, mode="r|", ignore_zeros=True)
        for member in archives:
            parts = posixpath.normpath(member.name).split("/")
            inside_runs = parts[:3] == ["experiments", name, "runs"] and len(parts) > 4 and ".." not in parts
            if not (member.isfile() and inside_runs):
                continue
            content = archives.extractfile(member)
            if parts[4:] == ["run.json"]:
                content = io.BytesIO(content.read())
                ended_here = read_run_status(parts[3]) not in ("running", "unknown")
                if ended_here and status_in(content.getvalue()) == "running":
                    continue
            target = os.path.join("runs", *parts[3:])
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                shutil.copyfileobj(content, handle)
            runs.add(parts[3])
    except tarfile.ReadError:
        pass
    return sorted(runs)


def status_in(record):
    """The status that the content of a record gives, or None when it cannot be read."""
    try:
        return json.loads(record.decode("utf-8")).get("status")
    except (ValueError, AttributeError):
        return None


def read_run_status(run):
    try:
        with open(os.path.join("runs", run, "run.json"), encoding="utf-8") as handle:
            return json.load(handle).get("status", "unknown")
    except (OSError, ValueError):
        return "unknown"


def read_records():
    """The record of every run that is here, as the content of its file."""
    records = {}
    for run in os.listdir("runs") if os.path.isdir("runs") else []:
        try:
            with open(os.path.join("runs", run, "run.json"), "rb") as handle:
                records[run] = handle.read()
        except OSError:
            pass
    return records


def fetch(machine):
    top, name = find_experiment()
    host, folder = read_address(top, machine)
    script = PACK_RUNS.format(place=shlex.quote(folder), name=shlex.quote(name))
    before = read_records()
    packing = subprocess.Popen(command_on(host, script), stdout=subprocess.PIPE)
    runs = unpack(packing.stdout, name)
    packing.stdout.read()
    if packing.wait() != 0:
        raise Refusal("The copy from {} failed.".format(machine))
    after = read_records()
    news = [run for run in runs if after.get(run) != before.get(run) or read_run_status(run) == "running"]
    for run in news:
        print("runs/{}  {}".format(run, read_run_status(run)))
    if not news:
        message = "remote: the machine {} holds no run of this experiment that is new, changed or still running."
        print(message.format(machine), file=sys.stderr)
    return 0


def find_project_name(top):
    """The name of the folder of the clone, which its worktrees share."""
    folder_of_git = git(top, "rev-parse", "--git-common-dir")[1]
    return os.path.basename(os.path.dirname(os.path.realpath(os.path.join(top, folder_of_git))))


def is_going(host, kind, numbers):
    """Whether one of the jobs or processes is still going. None when the machine gave no answer."""
    answer = subprocess.run(command_on(host, ASK[kind].format(",".join(numbers))), **CAPTURED)
    if answer.returncode == NO_SUCH_PROGRAM:
        raise Refusal("The machine has no {}, so it cannot tell about a {}.".format(ASK[kind].split()[0], kind))
    if kind == "process":
        # ps lists the processes that are alive, and it exits with 1 when none is.
        return bool(answer.stdout.strip()) if answer.returncode in (0, 1) else None
    if answer.returncode == 0:
        # squeue lists a job for some minutes after its end, in the state it ended in.
        return any(state not in STATES_OF_A_JOB_THAT_IS_OVER for state in answer.stdout.split())
    # Asked about one job that is over for longer, squeue says that it does not know the job.
    return False if "Invalid job id" in answer.stderr else None


def wait(machine, kind, numbers, every):
    top, name = find_experiment()
    host, _ = read_address(top, machine)
    for number in numbers:
        if not NUMBER[kind].match(number):
            raise Refusal("{} is not the number of a {}.".format(number, kind))
    answered = True
    while True:
        going = is_going(host, kind, numbers)
        if going is False:
            break
        if going is None and answered:
            message = "remote: the machine {} gave no answer. Asking again every {:g} s."
            print(message.format(machine, every), file=sys.stderr)
        answered = going is not None
        time.sleep(every)
    print("{}, {}: ended on {}, {} {}.".format(find_project_name(top), name, machine, kind, " ".join(numbers)))
    return fetch(machine)


def parse_arguments(arguments):
    split = arguments.index("--") if "--" in arguments else len(arguments)
    parser = argparse.ArgumentParser(description="Run an experiment on another machine and bring its run folders back.")
    actions = parser.add_subparsers(dest="action")
    actions.required = True
    adding = actions.add_parser("add", help="set a machine up, once")
    adding.add_argument("machine", help="the name to give the machine, such as cluster")
    adding.add_argument("address", help="<user>@<host>:<folder>, or an absolute path on this machine")
    running = actions.add_parser("run", help="run a command on a machine, in a checkout of this commit")
    running.add_argument("machine")
    running.add_argument("--detach", action="store_true", help="let the command run on after the connection closes")
    fetching = actions.add_parser("fetch", help="bring back the run folders that were made on a machine")
    fetching.add_argument("machine")
    waiting = actions.add_parser("wait", help="wait until a job or a process on a machine is over, then fetch")
    waiting.add_argument("machine")
    what = waiting.add_mutually_exclusive_group(required=True)
    what.add_argument("--job", nargs="+", metavar="NUMBER", help="jobs of Slurm, as sbatch numbered them")
    what.add_argument("--process", nargs="+", metavar="NUMBER", help="processes that run --detach started")
    waiting.add_argument("--every", type=float, default=60, metavar="SECONDS", help="time between two questions")
    options = parser.parse_args(arguments[:split])
    command = arguments[split + 1 :]
    if options.action == "run" and not command:
        raise Refusal("Put the command to run after '--'.")
    return options, command


def main():
    try:
        options, command = parse_arguments(sys.argv[1:])
        if options.action == "add":
            return add(options.machine, options.address)
        if options.action == "run":
            return run(options.machine, command, options.detach)
        if options.action == "wait":
            kind = "job" if options.job else "process"
            return wait(options.machine, kind, options.job or options.process, options.every)
        return fetch(options.machine)
    except Refusal as refusal:
        print("remote: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
