#!/usr/bin/env python3
"""Put the conventions of research-skills in place in a project.

Copy the skills into .agents/skills/ of the project first. Then call the copy
of this script that is there:

    python3 .agents/skills/research-setup/tools/setup_project.py

The project is the folder that holds .agents/. The script does four things:

- It makes the project a git repository, if it is not one.
- It writes the rules for agents into AGENTS.md, between two marker lines. It
  makes the file, or adds the block at the end of the file that is there, or
  replaces the block that an earlier call wrote. It never changes the text
  outside the marker lines.
- It adds to .gitignore the lines of assets/gitignore that are not in it.
- It makes .claude/skills a link to .agents/skills, which is where Claude Code
  looks for the skills.

It checks everything before it writes anything, prints one line for each of
the four, and commits nothing. Call it again after copying a newer version of
the skills, and the project is up to date.

Where the project has a CLAUDE.md, Claude Code reads that file and not
AGENTS.md. The script then prints a fifth line, which says whether CLAUDE.md
brings AGENTS.md in. It does not change CLAUDE.md.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
PLACE = os.path.join(".agents", "skills", "research-setup", "tools")
PROJECT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
ASSETS = os.path.join(os.path.dirname(HERE), "assets")
START = "<!-- research-skills: start -->"
END = "<!-- research-skills: end -->"
TITLE = "# Instructions for agents"
LINK = os.path.join(".claude", "skills")
TARGET = os.path.join("..", ".agents", "skills")
BRINGS_IN = re.compile(r"@(\./)?AGENTS\.md\b")


class Refusal(Exception):
    pass


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def git(*arguments):
    """Run git in the project folder. Return whether it succeeded and what it printed."""
    try:
        result = subprocess.run(
            ("git", "-C", PROJECT) + arguments,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
    except FileNotFoundError:
        raise Refusal("git is not installed, and a project needs it.")
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def has_repository():
    """Whether the project folder is a git repository. Refuse a folder that this script is not meant for."""
    if os.path.relpath(HERE, PROJECT) != PLACE:
        message = "Copy the skills into .agents/skills/ of the project and call the copy of this script there. "
        raise Refusal(message + "This one is in {}.".format(HERE))
    if os.path.isfile(os.path.join(PROJECT, ".git")):
        raise Refusal("Call this in the project folder, not in a worktree of it.")
    found, top = git("rev-parse", "--show-toplevel")
    if found and os.path.realpath(top) != PROJECT:
        raise Refusal("The project must be the top folder of its git repository, and that is {}.".format(top))
    return found


def link_is_missing():
    """Whether .claude/skills is still to be made. Refuse when something else is in its place."""
    link = os.path.join(PROJECT, LINK)
    if not os.path.lexists(link):
        return True
    if os.path.realpath(link) == os.path.join(PROJECT, ".agents", "skills"):
        return False
    message = ".claude/skills is there and is not a link to .agents/skills. "
    raise Refusal(message + "Move the skills that it holds into .agents/skills/ and remove it first.")


def with_block(text, block):
    """The text of AGENTS.md with the block in it. Only what is between the marker lines changes."""
    lines = text.splitlines()
    starts = [number for number, line in enumerate(lines) if line.strip() == START]
    ends = [number for number, line in enumerate(lines) if line.strip() == END]
    if not starts and not ends:
        return (text.rstrip() + "\n\n" if text.strip() else TITLE + "\n\n") + block + "\n"
    if len(starts) != 1 or len(ends) != 1 or starts[0] > ends[0]:
        raise Refusal("AGENTS.md needs one line '{}' followed by one line '{}', or neither.".format(START, END))
    return "\n".join(lines[: starts[0]] + [block] + lines[ends[0] + 1 :]) + "\n"


def with_ignored(text, wanted):
    """The text of .gitignore with the wanted lines that it lacks added at the end, and how many they are."""
    present = set(line.strip() for line in text.splitlines())
    missing = [line.strip() for line in wanted.splitlines() if line.strip() and line.strip() not in present]
    if not missing:
        return text, 0
    return text + ("\n" if text and not text.endswith("\n") else "") + "\n".join(missing) + "\n", len(missing)


def claude_file():
    """What to say about CLAUDE.md, or None where the project has none."""
    path = os.path.join(PROJECT, "CLAUDE.md")
    if not os.path.isfile(path):
        return None
    if os.path.realpath(path) == os.path.join(PROJECT, "AGENTS.md") or BRINGS_IN.search(read(path)):
        return "it brings AGENTS.md in"
    return "it does not bring AGENTS.md in, so Claude Code will not read the rules. Add the line '@AGENTS.md' to it."


def setup_project():
    repository = has_repository()
    link = link_is_missing()
    agents = os.path.join(PROJECT, "AGENTS.md")
    ignore = os.path.join(PROJECT, ".gitignore")
    before = read(agents) if os.path.isfile(agents) else None
    after = with_block(before or "", read(os.path.join(ASSETS, "agents-block.md")).strip())
    ignored = read(ignore) if os.path.isfile(ignore) else ""
    ignored_after, added = with_ignored(ignored, read(os.path.join(ASSETS, "gitignore")))

    if not repository:
        made, message = git("init", "--quiet")
        if not made:
            raise Refusal("git could not make the repository:\n" + message)
    if after != before:
        write(agents, after)
    if added:
        write(ignore, ignored_after)
    if link:
        os.makedirs(os.path.join(PROJECT, ".claude"), exist_ok=True)
        os.symlink(TARGET, os.path.join(PROJECT, LINK))

    if before is None:
        done = "made"
    elif after == before:
        done = "the block is up to date"
    elif START in before:
        done = "the block was replaced"
    else:
        done = "the block was added at the end, after the text that was there"
    print("git: the repository {}".format("was already there" if repository else "was made"))
    print("AGENTS.md: {}".format(done))
    print(".gitignore: {}".format("{} lines added".format(added) if added else "nothing to add"))
    print(".claude/skills: the link {}".format("was made" if link else "was already there"))
    if claude_file():
        print("CLAUDE.md: {}".format(claude_file()))
    return 0


def main():
    try:
        return setup_project()
    except Refusal as refusal:
        print("setup_project: {}".format(refusal), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
