<!-- research-skills: start -->
<!-- The research-setup skill writes the text between the two marker lines and
replaces it when the skills are updated. Put the rules of this project outside
them. -->

## Experiments

An experiment answers one question. It lives in
`experiments/<YYYY-MM-DD>-<slug>/`, and its folder holds:

- `PLAN.md`: the design the user approved. After approval, change it only by
  adding a dated entry under Amendments.
- `README.md`: the current state of the experiment. It gives the status
  (`planned`, `active`, `finished` or `abandoned`), the question copied from
  the plan, the result so far and the list of runs. Rewrite it when the state
  changes. Do not append history to it.
- `NOTES.md`, optional: working notes that a later session would need and that
  no other file holds, such as dead ends, surprises and the reasons for choices
  made during the work. Append them under a heading with the day's date.
- `runs/`: one folder for each execution.
- `figures/`: figures drawn from the results of runs. Each is a script, a PDF
  and a CSV file with the same name.
- `report/`: the report for human readers, written with the `report` skill.
- The code and configuration that only this experiment uses.

Do not add other Markdown files at the top level of an experiment.

A change to how the question is answered is an amendment. A different question,
including a follow-up, is a new experiment.

Plan a new experiment with the `experiment` skill. It creates the experiment
with `python3 .agents/skills/research-setup/tools/new_experiment.py <slug>`,
which makes a branch and a worktree, `.worktrees/<YYYY-MM-DD>-<slug>/`, with
the new experiment folder in it. The project folder is the folder that holds
`.worktrees/`. Do the work of the experiment inside the worktree. Write
`PLAN.md` and `README.md` under the headings they come with. When the user
approves the plan, set the status to `active`. Runs are refused until then.

When the user agrees that an experiment is over, set the status in its
`README.md` to `finished` or `abandoned`, commit, and run
`python3 .agents/skills/research-setup/tools/finish_experiment.py <name>` from
the project folder. It merges the branch and removes the worktree.

## Runs

Every execution whose results you will use must be a run. Start a run with
`record_run.py`, from inside the experiment folder:

    python3 ../../.agents/skills/research-setup/tools/record_run.py --label <label> --purpose "<one sentence>" -- <command>

The command must contain the literal text `{run_dir}` where it takes its output
folder, for example `python3 train.py --out {run_dir}`. The script replaces it
with a new folder `runs/<UTC timestamp>-<label>/`, writes `run.json` there, and
refuses to start while anything is uncommitted.

- Write large files to `{run_dir}/outputs/`, which exists when the command
  starts, and small result files beside it. Git ignores `outputs/`. It is a
  link to `outputs/<experiment>/<run>/` in the project folder, so the files
  outlive the worktree.
- A command reads a large file of an earlier run under `runs/<run>/outputs/`,
  or under `../<experiment>/runs/<run>/outputs/` for another experiment. Name
  each file that the command reads with `--input <name>=<path>`.
- A number quoted in `README.md` comes from a result file in a run folder, and
  the text names that file.
- After a run, update the table of runs in `README.md` with
  `python3 ../../.agents/skills/research-setup/tools/list_runs.py`. Do not edit
  the table by hand.
- An execution that does not go through the script is a try, not a run. Do not
  quote its results.
- When the plan does not describe a run, amend the plan before starting it.
- The files that define the environment of the command, such as a lock file or
  the definition of a container, are committed. Name a file that is too large
  to commit, such as a container image, with `--input <name>=<path>`, which
  records its size and hash.

## Runs on other machines

A machine is a git remote of this clone, and `git remote -v` lists the ones
that are set up. Set a machine up once, from the project folder:

    python3 .agents/skills/research-setup/tools/remote.py add <machine> <user>@<host>:<folder>

To run there, put `remote.py run <machine> --` in front of the command, from
inside the experiment folder:

    python3 ../../.agents/skills/research-setup/tools/remote.py run <machine> -- python3 ../../.agents/skills/research-setup/tools/record_run.py --label <label> --purpose "<one sentence>" -- <command>

- On a machine without a job scheduler, add `--detach` to a command that takes
  long, so that it goes on after the connection closes.
- On a cluster, the command is the submission, such as `sbatch job.sbatch`. The
  job script is a file of the experiment, and it calls `record_run.py` as above.
- Where the nodes that run jobs have no internet, build the environment on the
  login node before the submission, with `remote.py run <machine> -- <command>`.
- To learn when a run is over, start `wait` as a background command and go on
  with other work. It takes the number that `sbatch` or `run --detach` printed:

      python3 ../../.agents/skills/research-setup/tools/remote.py wait <machine> --job <number>
      python3 ../../.agents/skills/research-setup/tools/remote.py wait <machine> --process <number>

  When the job or the process is over, it brings the run folders back and
  prints one line for each run.
- When the user asked for a message at the end of a run, put the command that
  sends it after `wait` on the same line, and send what `wait` printed.
- A run that is still `running` after `wait` ended was killed outright. Mark it
  with `python3 ../../.agents/skills/research-setup/tools/mark_dead.py <run>`.
- `python3 ../../.agents/skills/research-setup/tools/remote.py fetch <machine>`
  brings the run folders back at any other time. After either, update the table
  of runs and commit. The `outputs/` folders stay on the machine, so a run that
  reads one of them runs there too.
- Do not edit anything on the machine. Change it here, commit and run again.

## Literature

What the project knows about a paper is a note,
`literature/notes/<year>-<first author>-<slug>.md`, written with the `ingest`
skill from a reading of the whole paper. The papers themselves are in
`literature/sources/`, which git ignores.

- `python3 .agents/skills/research-setup/tools/list_notes.py` prints one line
  for each note. Start from that list when a task touches the literature, and
  read the notes that bear on it.
- Literature is kept in the project folder. Read and write it there, also while
  you work in the worktree of an experiment.

## Directions

A direction is a line of research that several experiments and papers belong
to. Each has one file, `directions/<slug>.md`, which says where the direction
stands, under the headings of
`.agents/skills/research-setup/tools/directions-template/DIRECTION.md`.

- Write or update a direction file when the user asks for it.
- It holds the current state. Rewrite the text under a heading when the state
  changes, and do not append history to it.
- Every claim in it names the note or the experiment that it rests on.

<!-- research-skills: end -->
