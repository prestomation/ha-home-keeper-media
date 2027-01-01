"""Plan the tasks in Home Keeper for the loans.

An open loan with a due date has 1 task. The task has ``{SOURCE: {"loan_id": id}}`` in
its source, so a task always finds its loan. ``local.tasks`` in the document has
``{"task_id": id}`` for each loan with a task. ``{"task_id": None}`` says that the user
deleted the task, and the loan then gets no other one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from . import rules
from .models import Record, State

SOURCE = "home_keeper_media"
#: The key of the task texts in ``selector`` of ``strings.json``.
TEXTS = "loan_task"


@dataclass(frozen=True)
class Step:
    """1 step for the caller.

    * ``add``: add a task for the loan, and link it.
    * ``link``: store the task of the loan.
    * ``due``: give the task the due date of the loan.
    * ``complete``: complete the task, and forget the link.
    * ``return``: return the loan, because its task is done.
    * ``delete``: delete the task.
    * ``forget``: forget the link.
    """

    do: Literal["add", "link", "due", "complete", "return", "delete", "forget"]
    loan_id: str
    task_id: str | None = None


def loan_of(task: Record) -> str | None:
    """The id of the loan in the source of a task or of a task event."""
    source: Any = task.get("source")
    for key in (SOURCE, "loan_id"):
        source = source.get(key) if isinstance(source, dict) else None
    return source if isinstance(source, str) else None


def wants_task(loan: Record) -> bool:
    """Whether the loan has a task while it is open."""
    return rules.is_open(loan) and loan["due"] is not None


def _is_done(task: Record) -> bool:
    return not task.get("next_due") and bool(task.get("last_completed"))


def _due(task: Record) -> str:
    return str(task.get("due") or task.get("next_due") or "")[:10]


def plan(state: State, tasks: list[Record]) -> list[Step]:
    """The steps that make the tasks fit the loans. *tasks* is all tasks of Home Keeper.

    After a return, only a task with a link is completed. When the user undoes that in
    Home Keeper, the task thus stays open.
    """
    links = state["local"].get("tasks", {})
    steps: list[Step] = []
    found: dict[str, Record] = {}
    for task in tasks:
        if loan_id := loan_of(task):
            found.setdefault(loan_id, task)
            if loan_id not in state["loans"]:
                steps.append(Step("delete", loan_id, task["id"]))
    for loan_id, loan in state["loans"].items():
        loan_task = found.get(loan_id)
        link = links.get(loan_id)
        if not rules.is_open(loan):
            if link and loan_task and not _is_done(loan_task):
                steps.append(Step("complete", loan_id, loan_task["id"]))
            elif link:
                steps.append(Step("forget", loan_id))
        elif loan_task is None:
            if wants_task(loan) and (link is None or link["task_id"]):
                steps.append(Step("add", loan_id))
            elif link and link["task_id"]:
                steps.append(Step("forget", loan_id))
        elif _is_done(loan_task):
            steps.append(Step("return", loan_id))
        elif not wants_task(loan):
            steps.append(Step("delete", loan_id, loan_task["id"]))
        else:
            if _due(loan_task) != loan["due"]:
                steps.append(Step("due", loan_id, loan_task["id"]))
            if link != {"task_id": loan_task["id"]}:
                steps.append(Step("link", loan_id, loan_task["id"]))
    return steps
