---
title: Loan tasks
summary: How an open loan with a due date becomes a task in Home Keeper, and how both stay the same.
implements:
  - custom_components/home_keeper_media/core/loan_tasks.py
  - custom_components/home_keeper_media/loan_sync.py
related: [store-and-services, architecture]
source_hash: 6d3439fdc33d
---

# Loan tasks

An open loan with a due date is a one-off task in Home Keeper. The household then sees it with the
other work of the home.

## Goals

- **G1. 1 loan, 1 task.** A restart, a reload or a lost link never gives a second task.
- **G2. Both ways.** The end of the loan completes the task, and the end of the task returns the
  loan.
- **G3. The user decides.** A task that the user deletes does not come back.

## Non-goals

- A task for a loan without a due date.
- A reminder of our own. Home Keeper shows the task and sends its reminders.

## Design

`loan_tasks.plan` compares the loans with all tasks of Home Keeper and gives the next steps.
`loan_sync.py` does them with the services of Home Keeper. A pass runs after the start, after a
change of a loan, and after Home Keeper loads, completes or deletes a task of ours. So a change
during a stop of Home Assistant is found later.

The source of the task has the id of the loan: `{"home_keeper_media": {"loan_id": "…"}}`. So a task
finds its loan with no other data. The document has the link in `local.tasks`. The value
`{"task_id": null}` says that the user deleted the task.

| Loan | Task | Step |
|---|---|---|
| Open, with a due date | None, and the user deleted none | Add |
| Open, another due date | Open | Change the due date of the task |
| Open, no due date now | Open | Delete the task |
| Open | Completed | Return the loan |
| Returned | Open, with a link | Complete the task |
| Deleted | Any | Delete the task |

A step causes an event of Home Keeper, and that event causes 1 more pass. The plan is then empty, so
the loop ends.

The removal of the config entry deletes the tasks, because Home Keeper cannot do it for a managed
task.

## Trade-offs

- **The name of the task is from the day it was made.** It has the language of Home Assistant and
  the title of that day.
- **A pass reads all tasks of Home Keeper.** In return, there is no list of our own that can be
  wrong.

## One-way doors

- The source of the task, and `local.tasks` in the document.
