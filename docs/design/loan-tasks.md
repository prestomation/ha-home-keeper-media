---
title: Loan tasks
summary: How an open loan with a due date becomes a task in Home Keeper, and how both stay the same.
implements:
  - custom_components/home_keeper_media/core/loan_tasks.py
  - custom_components/home_keeper_media/loan_sync.py
related: [store-and-services, architecture]
source_hash: 21e12e5e74d6
---

# Loan tasks

An open loan with a due date is a one-off task in Home Keeper. The household then sees it with the
other work of the home.

## Goals

- **G1. 1 loan, 1 task.** A restart, a reload or a lost link never gives a second task.
- **G2. Both ways.** The end of the loan completes the task, and the end of the task returns the
  loan.
- **G3. The user decides.** A task that the user deletes while this integration runs does not
  come back.

## Non-goals

- A task for a loan without a due date.
- A reminder of our own. Home Keeper shows the task and sends its reminders.

## Design

`loan_tasks.plan` compares the loans with all tasks of Home Keeper and gives the next steps.
`loan_sync.py` does them with the services of Home Keeper. A pass runs after the start, after a
change of a loan, and after Home Keeper loads, or completes, deletes or gives a new due date to a
task of ours. So a change during a stop of Home Assistant is found later.

The source of the task has the id of the loan: `{"home_keeper_media": {"loan_id": "…"}}`. So a task
finds its loan with no other data. The document has the link in `local.tasks`, with the id of the
task and the due date that both had last. It has 3 more forms:

- `{"task_id": null}` says that the user deleted the task. The event `home_keeper_task_deleted` of
  the linked task writes it.
- `{"due": "…"}` says that the loan wanted a task until it ended or lost its due date, and that no
  id of a task came. Home Keeper can still have that task, such as after a stop during the call
  that adds it. So the next pass looks for it.
- A link with `"due": null` says that the loan opened again. Its task can still be open, such as
  when Home Keeper was off at the end of the loan. If the task is done, the loan gets a new one.

Each user can add a task with such a source. So only the task in the link can end its loan.

| Loan | Task | Step |
|---|---|---|
| Open, with a due date | None, and no link | Add |
| Open, with a due date | The linked one is gone, and no event told of it | Add |
| Open, a new due date | Open | Change the due date of the task |
| Open | Open, a new due date | Change the due date of the loan |
| Open, no due date now | Open | Delete the task |
| Open | The linked one is completed | Return the loan |
| Open, and the user deleted its task | Open, from this config entry | Delete the task |
| Returned | Open, with a link | Complete the task |
| Deleted | Any that this config entry made | Delete the task |

Home Keeper stores a due date as a time, and its panel gives that time in UTC. The due date is thus
the day of that time in the time zone of the home.

If both due dates changed, the date of the loan goes to the task. A due date before the start of the
loan does not fit the loan, so the task gets the date of the loan back.

The user can change a loan or a task during each call of Home Keeper. So a step runs only while the
loan and its link are the ones of the plan. Each change asks for the next pass. The model test does
each call in small steps, and the user, an error or a stop can come between them.

**A refusal.** The user refuses a task when they delete an open task that has the link or that this
config entry made. A completed task is not a refusal, because it can be from before the loan opened
again. A refusal in the link stays until the loan ends, and a task of ours that comes later goes
away. So the user can also delete a task while a call adds one.

**A refusal that comes late.** Home Keeper saves its file before it sends the event of a deletion,
and its list lacks the task before that. So a pass can add another task first, and the event then
counts for that one too. The unload of this integration can also stop the change that writes a
refusal. So `loan_tasks.Deleted` and its listener stay in memory during a reload, and each pass
first writes the refusals that the document lacks. Such a refusal also ends with its loan.

A step that fails leaves the other steps as they are. The next pass comes 60 seconds later, with 1
warning in the log until all steps work.

A change of a loan is 1 write of the document, and the new link is another one.

A step causes an event of Home Keeper, and that event causes 1 more pass. The plan is then empty, so
the loop ends.

The removal of the config entry deletes the tasks, because Home Keeper cannot do it for a managed
task. It first forgets each refusal and ends the listener, so the next installation starts new.

## Trade-offs

- **The name of the task is from the day it was made.** It has the language of Home Assistant and
  the title of that day.
- **The due date of the task stays open for a change.** Home Keeper can lock a field, but the lock
  also stops our own changes. So the new date goes to the loan.
- **A deleted task comes back 1 time** if Home Assistant stops before its event comes. This looks
  the same as a new Home Keeper. The user can delete it again, and a lost reminder is worse.
- **Our own deletion wins.** The user can delete a task in the same moment as a pass does, such as
  after the due date of the loan went away. That is no refusal, so a new due date gives a new task.
- **A completed task that the user deletes at once** does not return the loan if no pass saw it.
  The loan then gets a new task.
- **A task of a config entry from before stays** when its loan is deleted. It can belong to a
  document that the user restores later.
- **A pass reads all tasks of Home Keeper.** In return, there is no list of our own that can be
  wrong.

## One-way doors

- The source of the task, and `local.tasks` in the document.
