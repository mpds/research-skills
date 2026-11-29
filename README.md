# research-skills

`research-skills` is a way of working for computational research that is done
together with a coding agent, such as Claude Code or Codex. It is meant for
researchers who let an agent write code, run experiments and read papers with
them, and who want to stay in the loop while it does: you choose the questions,
you approve the plans, and you judge the results.

<p align="center">
  <img src="docs/workflow.svg" width="780" alt="The workflow. You describe an idea, approve the plan, ask for runs, judge the results, ask for the report and agree that the experiment is over. The agent writes the plan, records every run on this computer, on a workstation or on a Slurm cluster, writes the report as a PDF and merges the experiment. The plan, the run records and the report are kept in the project.">
</p>

## The problem it addresses

With an agent you can try many ideas in an afternoon, but in research projects,
especially open-ended ones, this speed often has a cost. The agent has run
experiments and analyses that you have a hard time following. You find a number
in your notes and can no longer tell which version of the code produced it. Two
experiments have grown into each other, and it is hard to say what each of them
was asking. These troubles come from the lack of an agreed way of organising
the work.

This repository gives the agent that agreed way. Once it is installed in a
project, the agent keeps four habits:

- **It plans an experiment with you before it runs anything.** It asks what you
  want to find out, proposes how to test it, and writes the plan down. Nothing
  runs until you have approved the plan.
- **It keeps a record of every run whose result you will use.** A run is one
  execution of your code. Beside its results the agent leaves a small file that
  says which version of the code ran, with which command, and which data files
  it read. Months later you can still trace a number back to what produced it.
- **It writes a report when you ask for one.** The report is a short PDF for a
  human reader, which says what the experiment asked, what was done and what
  was found.
- **It reads a paper in full before it summarises it.** The summary is a note
  with the same sections for every paper, and the agent goes back to these
  notes when it plans the next experiment.

## The four skills, and the rules for everyday work

A skill is a set of written instructions that an agent follows for one kind of
task. You call a skill by its name when you want that task done, by typing
`/experiment` in Claude Code or `$experiment` in Codex. The agent may also
start one by itself when your request plainly asks for it.

| Skill | When you use it | What the agent does |
| --- | --- | --- |
| `research-setup` | Once, when you start using `research-skills` in a project | It prepares the project. |
| `experiment` | When you have an idea that you want to test | It looks at what the project has already done, asks you its questions in one message, and writes the plan. It stops when you approve the plan. |
| `report` | When you want an experiment written up | It draws the figures from the recorded results and writes the PDF. |
| `ingest` | When you want the project to know a paper | It reads the whole paper and writes the note. |

The rest of the work needs no skill. To start a run, to send it to a cluster
and follow it there, or to close an experiment, you ask in your own words, for
example "run the pilot on the GPU machine". The agent knows how to do each of
these because the setup writes the rules into a file named `AGENTS.md`, which
Claude Code and Codex both read at the start of a session.

## How one experiment goes

Suppose you wonder whether doubling the training set improves your model on a
benchmark.

1. You tell the agent the idea. It reads what the project already has on the
   subject and comes back with a few questions, each with the answer it would
   suggest: how to word the question exactly, how the result will be judged,
   which data to use.
2. It writes the plan to a file and tells you where it is. You read it, ask for
   changes if you want any, and approve it.
3. You ask for the runs. If a run belongs on another machine, such as a
   workstation with a GPU or a Slurm cluster, the agent sends the committed
   code there, starts the run, and brings the record and the small result files
   back. Large output files stay on the machine that made them, unless you ask
   for a copy.
4. When you want the experiment written up, you ask for the report. When you
   agree that the experiment is over, the agent merges it into the project.

While an experiment is active it has a folder and a git branch of its own, so
two experiments that are in progress do not disturb each other.

## What a project looks like afterwards

Everything that `research-skills` adds lives inside your project, so a
colleague who clones the project gets the same skills and scripts, at the same
version.

    my-project/
      AGENTS.md          the rules for agents: your own, and a part that the setup writes
      README.md          what the project wants to find out
      .agents/skills/    the four skills, with their scripts and templates
      .claude/skills     a link to .agents/skills, which is where Claude Code looks
      experiments/       one folder for each experiment: plan, runs, figures, report
      literature/        one note for each paper that was read
      directions/        where each line of research stands, across experiments and papers
      outputs/           the large files of runs, which git does not track

The last four folders appear when they are first used.

## Installing it in a project

Open a terminal in the folder of your project. The folder may be empty, or it
may already hold work. These four lines copy the skills into it:

    git clone --depth 1 https://github.com/mpds/research-skills /tmp/research-skills
    mkdir -p .agents/skills .claude
    cp -R /tmp/research-skills/skills/* .agents/skills/
    ln -s ../.agents/skills .claude/skills

Then start your agent in that folder and call the setup skill, with
`/research-setup` in Claude Code or `$research-setup` in Codex. If you prefer,
give the agent the address of this page and ask it to install `research-skills`
in your project, and it will run the four lines itself.

The setup skill does the rest. It turns the folder into a git repository if it
is not one yet, writes its rules into `AGENTS.md`, and asks you what the
project wants to find out, so that it can write a first `README.md`.

In a project that already holds work, the setup is careful with what is there.
Its rules go into a marked part of `AGENTS.md`, and your own rules in that file
stay as they are. Where one of your rules contradicts the conventions, the
agent shows you both and asks which one holds. It does not rewrite a README
that exists, and it does not convert experiments or notes that were made
before.

### Updating a project

When this repository has changed and you want the changes in a project, copy
the skills again:

    git -C /tmp/research-skills pull
    rm -rf .agents/skills/research-setup .agents/skills/experiment .agents/skills/report .agents/skills/ingest
    cp -R /tmp/research-skills/skills/* .agents/skills/

Then call `research-setup` again. It replaces the marked part of `AGENTS.md`
and tells you what changed in the rules. A project that you do not update keeps
working with the version it has. If `/tmp/research-skills` is gone, as it is
after a restart, clone it again with the first line of the installation.

## What you need installed

- git, and Python 3.6 or later. The scripts use only Python's standard library,
  so there is nothing to install with pip.
- For the `report` skill, a LaTeX installation with `latexmk`, and
  [uv](https://docs.astral.sh/uv/), which runs the figure scripts and fetches
  the plotting packages that they name.
- An agent that is allowed to commit in your project, because the skills commit
  their work. For a run on another machine the agent also needs the network,
  since it reaches the machine over SSH. Codex blocks both in its default
  sandbox, and how much to allow is your choice.

## Running the tests

The scripts have tests, for those who want to change them:

    python3 -m unittest discover -s tests

They need git and Python 3.8 or later, and nothing else.

## Licence

The scripts and the texts are under the MIT licence, which is in `LICENSE`.
