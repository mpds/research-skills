#!/usr/bin/env python3
"""Rewrite the table of runs in an experiment's README.md from its run records.

Call it from inside an experiment folder:

    python3 ../../.agents/skills/research-setup/tools/list_runs.py
    python3 ../../.agents/skills/research-setup/tools/list_runs.py --check

The table goes between the two marker lines in README.md, and the text around
them is left alone. With --check nothing is written, and the exit code is 1
when the table is out of date.
"""

import argparse
import json
import os
import sys

START = "<!-- runs:start -->"
END = "<!-- runs:end -->"
HEADER = ["| Run | Purpose | Status | Commit | Duration |", "|---|---|---|---|---|"]


class Refusal(Exception):
    pass


def read_records():
    records = []
    names = sorted(os.listdir("runs")) if os.path.isdir("runs") else []
    for name in names:
        path = os.path.join("runs", name, "run.json")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                records.append(json.load(handle))
        except ValueError:
            raise Refusal("This run record cannot be read: " + path)
    return records


def duration(seconds):
    if seconds is None:
        return ""
    if seconds < 120:
        return "{:g} s".format(seconds)
    if seconds < 7200:
        return "{:.1f} min".format(seconds / 60)
    return "{:.1f} h".format(seconds / 3600)


def row(record):
    code = record["code"]
    commit = "`{}`".format(code["commit"][:7]) + (", dirty" if code["dirty"] else "")
    purpose = " ".join(record["purpose"].split()).replace("|", "\\|")
    cells = ["`{}`".format(record["id"]), purpose, record["status"], commit, duration(record["elapsed_seconds"])]
    return "| " + " | ".join(cells) + " |"


def with_table(text, records):
    lines = text.split("\n")
    if lines.count(START) != 1 or lines.count(END) != 1 or lines.index(START) > lines.index(END):
        raise Refusal("README.md needs one line '{}' followed by one line '{}'.".format(START, END))
    table = HEADER + [row(record) for record in records]
    return "\n".join(lines[: lines.index(START) + 1] + table + lines[lines.index(END) :])


def main():
    parser = argparse.ArgumentParser(description="Rewrite the table of runs in README.md from the run records.")
    parser.add_argument("--check", action="store_true", help="write nothing; exit with 1 if the table is out of date")
    options = parser.parse_args()
    try:
        folder = os.path.realpath(os.getcwd())
        if os.path.basename(os.path.dirname(folder)) != "experiments" or not os.path.isfile("README.md"):
            raise Refusal("Call this from inside an experiment folder that has a README.md.")
        with open("README.md", encoding="utf-8") as handle:
            current = handle.read()
        updated = with_table(current, read_records())
    except Refusal as refusal:
        print("list_runs: {}".format(refusal), file=sys.stderr)
        return 2
    if updated == current:
        return 0
    if options.check:
        print("list_runs: the table of runs in README.md is out of date.", file=sys.stderr)
        return 1
    with open("README.md", "w", encoding="utf-8") as handle:
        handle.write(updated)
    return 0


if __name__ == "__main__":
    sys.exit(main())
