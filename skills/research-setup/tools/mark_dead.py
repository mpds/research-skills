#!/usr/bin/env python3
"""Mark a run as dead, when it ended without writing the end of its record.

A run that is killed outright, by a lack of memory, a failed node or a reboot,
leaves its record at the status running. Call this from inside the experiment
folder once you know that the run is over:

    python3 ../../.agents/skills/research-setup/tools/mark_dead.py <run>

The run is the name of its folder in runs/. The status becomes dead, and the
record gets the time of the mark. The time the run ended stays empty, because
nobody knows it. It refuses a run that is not recorded as running.

It does not look whether the run is really over. That is for you to know, from
remote.py wait or from the processes and the queue of the machine.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone


class Refusal(Exception):
    pass


def mark_dead(run):
    folder = os.path.realpath(os.getcwd())
    if os.path.basename(os.path.dirname(folder)) != "experiments":
        raise Refusal("Call this from inside an experiment folder, experiments/<name>/.")
    name = os.path.basename(run.rstrip("/"))
    path = os.path.join("runs", name, "run.json")
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except OSError:
        raise Refusal("There is no run named {} here.".format(name or run))
    except ValueError:
        raise Refusal("This run record cannot be read: " + path)
    if record.get("status") != "running":
        message = "Only a run that is recorded as running can be marked. This one is {}."
        raise Refusal(message.format(record.get("status")))

    record["status"] = "dead"
    record.setdefault("extra", {})["marked_dead_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(path + ".tmp", path)
    print("mark_dead: runs/{} is marked as dead.".format(name), file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Mark a run as dead, when it ended without writing the end of its record.")
    parser.add_argument("run", help="the name of the folder of the run in runs/")
    options = parser.parse_args()
    try:
        return mark_dead(options.run)
    except Refusal as refusal:
        print("mark_dead: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
