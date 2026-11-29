---
name: experiment
description: Plan a new experiment in a research project that follows the research-skills conventions. Use when the user wants to start or plan an experiment.
---

# Planning an experiment

This skill takes an idea of the user's to a plan that the user has approved. It
ends there and starts no run.

The user may give a short description of the idea when calling the skill. If
they gave none and the conversation holds no idea either, ask what they want to
find out, and continue from the answer.

## Steps

1. Look for the experiments that the idea builds on or resembles: the ones
   that are over, in `experiments/`, and the ones that are still active, each
   in its worktree at `.worktrees/<name>/experiments/<name>/`. Read their
   `README.md`, and their `PLAN.md` where you need the detail. Run
   `python3 .agents/skills/research-setup/tools/list_notes.py` and read the
   literature notes that bear on the idea, and the file in `directions/` that
   the idea belongs to, if there is one.
2. Send the user one message with every question you need answered before you
   can write the plan (see Questions).
3. When they have answered, create the experiment with
   `python3 .agents/skills/research-setup/tools/new_experiment.py <slug>` and
   work inside the worktree whose path it prints.
4. Write `PLAN.md`, and the title and the question in `README.md`, under the
   headings they come with. Run
   `python3 ../../.agents/skills/research-setup/tools/check_experiment.py --plan`
   from the experiment folder, fix what it lists, and commit.
5. Tell the user where `PLAN.md` is, name the choices in it that they have not
   seen yet, and ask whether they approve it. Change the plan and commit again
   until they do.
6. When they approve, set the status in `README.md` to `active` and commit.
   Then stop: a run is a separate request.

Only the user approves a plan. If they are not there to answer, stop with the
status `planned`.

## Questions

Ask everything in one numbered list, so that the user can answer in one
message. Give each question the answer you propose, so that they can accept it
with one word. Do not ask what the repository already answers.

Two questions are always in the list:

- **The question of the experiment.** Propose a wording from the user's
  description: one question, worded neutrally, as in "does X change Y?" and
  never "show that X improves Y". The user owns it, so take their wording when
  they change yours.
- **How the result will be judged.** Propose what will be compared and how it
  will be analysed. Do not propose a limit of your own that decides between yes
  and no. If the user sets one, use it. Where none can be set beforehand, the
  plan says what will be compared and how, and leaves the verdict to the
  analysis.

The other questions cover what you could not settle yourself, such as the
data, the size of the runs, what is left out, and the name of the experiment.
