---
name: report
description: Write the PDF report of one experiment in a research project that follows the research-skills conventions. Use when the user asks for a report of an experiment.
---

# Report of an experiment

A report is a PDF for a human reader. It covers one experiment, is written in
LaTeX from a fixed template, and lives in the experiment's `report/` folder.

Paths that start with `scripts/`, `references/` or `assets/` are inside this
skill's folder. Run every command from inside the experiment folder.

## Steps

1. Read the experiment's `PLAN.md`, `README.md`, `NOTES.md` if it exists, and
   the result files of its runs. Then read `references/writing.md`, which
   applies to everything you write here.
2. Make the figures the report needs (see Figures).
3. Run `python3 scripts/report.py start`. It creates `report/report.tex` with
   the project, the experiment and the date filled in. Fill in the title, and
   yourself and your model as the author.
4. Write the sections (see Sections). Leave the lines above `\title` as they
   are.
5. Run `python3 scripts/report.py build` and fix what it lists, until it writes
   `report/report.pdf`.
6. Have the report checked (see Check). Then tell the user where the PDF and
   the check are.

## Sections

The section headings are fixed. Subsections are optional.

| Section | What it holds |
|---|---|
| Summary (the abstract) | The question, the answer and the main number, for a reader who reads nothing else |
| Background and question | What the reader needs in order to follow the rest, ending in the question |
| What was run | What the code did, to which data, in which runs |
| How the result was measured | The measurements, and the criteria that the plan fixed beforehand |
| What was found | The figures and tables, and how the result stands against the criteria |
| Limits | One short paragraph on the conditions the result holds under |
| Changes to the plan | The amendments and their reasons, or one sentence saying there were none |
| Runs and files | A table of every run, and where the files are |

Every number comes from a result file in a run folder, and the caption of each
figure and table names the run it comes from. Include a figure at its own size,
without scaling, so that its text matches the page. Leave the layout to the
template: do not add spacing or page-break commands.

Where a diagram or a small worked example explains something better than a
paragraph would, add one, but none for decoration. Draw diagrams in TikZ, with
the colours that the template defines.

## Figures

A figure is three files with the same name in the experiment's `figures/`
folder: the script, the PDF it draws, and a CSV file with exactly the plotted
numbers. Start the script from `assets/figure.py`, which sets the style and
saves both files, and run it with `uv run figures/<name>.py`. Keep the colours
and font sizes that the style sets. A figure script reads result files of the
runs it names and draws them. It computes no new result, so it is not a run.

## Check

When the PDF is built, give the report to a fresh agent that has not seen your
work: a subagent if you can start one, otherwise a new unattended session. Give
it the paths of `report/report.tex` and `references/writing.md`, and ask it for
two lists and nothing else: each place where the text breaks a writing rule,
and each number that differs from the result file it is said to come from. It
must not rewrite anything.

Save its answer unchanged as `report/review.md`. Fix the points you agree with
and build again. Tell the user which points you left as they were, and why.
