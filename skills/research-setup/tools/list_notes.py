#!/usr/bin/env python3
"""List the literature notes of the project, one line for each.

Call it from anywhere in the project, by the path of this file:

    python3 .agents/skills/research-setup/tools/list_notes.py

It prints the name of each note in literature/notes/ and the first sentence of
its Takeaway section. The list is made from the notes each time, so there is no
index file to keep current.

It also checks the form of each note: a name that reads
<year>-<first author>-<slug>.md, a title line, the headings of
.agents/skills/research-setup/tools/literature-template/NOTE.md in the same order, and no empty section. It
lists every problem it finds, and the exit code is then 1.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "literature-template", "NOTE.md")
PROJECT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
NOTES = os.path.join(PROJECT, "literature", "notes")
NAME = re.compile(r"[0-9]{4}(-[a-z0-9]+){2,}\.md$")
HEADING = re.compile(r"^## +(.+?)\s*$", flags=re.MULTILINE)
COMMENT = re.compile(r"<!--.*?-->", flags=re.DOTALL)
FIRST_SENTENCE = re.compile(r"(.+?[.!?])(\s|$)")
SHOWN = "Takeaway"


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def sections_of(text):
    """The text under each '## ' heading, without comments, in the order of the file."""
    pieces = HEADING.split(COMMENT.sub("", text))
    return list(zip(pieces[1::2], (piece.strip() for piece in pieces[2::2])))


def form_problems(name, text, template):
    """Compare the name, the title line, the headings and the sections of a note with the template."""
    problems = []
    if not NAME.match(name):
        problems.append("{}: the name must read <year>-<first author>-<slug>.md, in lowercase.".format(name))
    title = text.split("\n", 1)[0]
    if not title.startswith("# ") or title[2:].strip() in ("", "TITLE"):
        problems.append("{}: the first line must read '# <title of the paper>'.".format(name))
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


def first_sentence(text):
    """The text up to the first full stop, question mark or exclamation mark that ends a word."""
    text = " ".join(text.split())
    found = FIRST_SENTENCE.match(text)
    return found.group(1) if found else text


def main():
    names = sorted(name for name in os.listdir(NOTES) if name.endswith(".md")) if os.path.isdir(NOTES) else []
    template = read(TEMPLATE)
    problems = []
    for name in names:
        text = read(os.path.join(NOTES, name))
        problems += form_problems(name, text, template)
        print("{}: {}".format(name[:-3], first_sentence(dict(sections_of(text)).get(SHOWN, ""))))
    if not problems:
        return 0
    print("list_notes: these notes do not have the agreed form:", file=sys.stderr)
    for problem in problems:
        print("  - " + problem, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
