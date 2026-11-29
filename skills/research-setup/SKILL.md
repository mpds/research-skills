---
name: research-setup
description: Put the research-skills conventions in place in a project, new or existing, or bring them up to date after a newer version of the skills was copied in. Use when the user wants to set up or update research-skills in a project.
---

# Setting up a project

This skill puts the conventions in place in the project that holds it. The
project may be an empty folder or one with work in it. Calling the skill again
after a newer version of the skills was copied into `.agents/skills/` brings
the project up to date.

Work in the project folder, which is the one that holds `.agents/`.

## Steps

1. Run `python3 .agents/skills/research-setup/tools/setup_project.py`. It makes
   the git repository if there is none, writes the rules for agents into
   `AGENTS.md` between two marker lines, adds the lines that `.gitignore`
   lacks, and makes `.claude/skills` a link to `.agents/skills`. It prints one
   line for each. If it refuses, tell the user what it said and stop.
2. If it printed that `CLAUDE.md` does not bring `AGENTS.md` in, add the line
   `@AGENTS.md` at the end of `CLAUDE.md`. Without that line Claude Code does
   not read the rules.
3. Read `AGENTS.md` from the top, and work by it from here on. Where a rule
   outside the marker lines contradicts one between them, show the user both
   and ask which one holds (see Rules of the project).
4. See to the `README.md` of the project (see README).
5. Commit `.agents/`, `.claude/skills`, `AGENTS.md`, `.gitignore`, and
   `README.md` and `CLAUDE.md` if you changed them. Commit nothing else that
   the project may hold uncommitted.
6. Tell the user in a few lines what was put in place. On an update, say what
   changed in the rules, from `git diff` of `AGENTS.md`.

Leave what the project already holds as it is. Experiments and literature
notes that were made before the setup are not converted.

## Rules of the project

The text between the two marker lines in `AGENTS.md` belongs to this skill. The
script replaces it on every update, so never edit it. The project's own rules
are the text outside the marker lines, and the script never changes them.

A rule of the project that only adds to the conventions stays as it is, such as
a folder that must not be written to. A rule that contradicts them cannot stay
beside them, such as another place for experiments or another way to record a
run. Change or remove it only as the user decides. If they are not there to
answer, leave it, and list the contradictions in your last message.

## README

The `README.md` of the project says what the project is about. The `ingest`
skill gives it to the reader of a paper, and a person who opens the repository
starts there.

- If there is none, write one with a title and one paragraph that says what the
  project wants to find out. Take that from what the user said when calling the
  skill, or ask them. Do not make it up. If they are not there to answer, write
  no README and say so.
- If there is one, do not rewrite it. If it does not say what the project wants
  to find out, propose a paragraph for its top and add it when the user agrees.
