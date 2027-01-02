"""Plan the tasks in Home Keeper for the loans.

An open loan with a due date has 1 task. The task has ``{SOURCE: {"loan_id": id}}`` in
its source, so a task always finds its loan. ``local.tasks`` in the document has the
link for each loan with a task::

    {"task_id": id, "due": the due date that the loan and the task had last}

``{"task_id": None}`` says that the user deleted the task, and the loan then gets no
other one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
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
    * ``due``: give the task the due date of the loan, and link it.
    * ``take``: give the loan the date ``due`` of the task, and link it.
    * ``complete``: complete the task, and forget the link.
    * ``return``: return the loan, because its task is done.
    * ``delete``: delete the task.
    * ``forget``: forget the link.
    """

    do: Literal["add", "link", "due", "take", "complete", "return", "delete", "forget"]
    loan_id: str
    task_id: str | None = None
    due: str | None = None


def loan_of(task: Record) -> str | None:
    """The id of the loan in the source of a task or of a task event."""
    source: Any = task.get("source")
    for key in (SOURCE, "loan_id"):
        source = source.get(key) if isinstance(source, dict) else None
    return source if isinstance(source, str) else None


def link_of(state: State, loan_id: Any) -> Record:
    """The link of a loan, or an empty dict."""
    link: Record = state["local"].get("tasks", {}).get(loan_id) or {}
    return link


def wants_task(loan: Record) -> bool:
    """Whether the loan has a task while it is open."""
    return rules.is_open(loan) and loan["due"] is not None


def _is_done(task: Record) -> bool:
    return not task.get("next_due") and bool(task.get("last_completed"))


def _due(task: Record, zone: tzinfo) -> str:
    """The due date at home. The panel of Home Keeper stores a time in UTC."""
    text = str(task.get("due") or task.get("next_due") or "")
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return ""
    return (when.astimezone(zone) if when.tzinfo else when).date().isoformat()


def _is_from(task: Record, entry_id: str) -> bool:
    return (task.get("managed_by") or {}).get("config_entry_id") == entry_id


def plan(state: State, tasks: list[Record], entry_id: str, zone: tzinfo) -> list[Step]:
    """The steps that make the tasks fit the loans. *tasks* is all tasks of Home Keeper.

    Only the task in the link can end a loan, because each user can add a task with the
    same source. A task of a loan that is gone is deleted if the config entry *entry_id*
    made it. The other ones can belong to a document that the user restores later.
    *zone* is the time zone of the home.

    After a return, only a task with a link is completed. When the user undoes that in
    Home Keeper, the task thus stays open.

    A linked task that is gone is added again, because Home Keeper can be new. Only the
    caller sees that the user deletes a task, and it then stores a link without an id.
    """
    steps: list[Step] = []
    found: dict[str, Record] = {}
    for task in tasks:
        loan_id = loan_of(task)
        if loan_id is None:
            continue
        if loan_id not in state["loans"]:
            if _is_from(task, entry_id):
                steps.append(Step("delete", loan_id, task["id"]))
        elif link_of(state, loan_id).get("task_id") == task["id"]:
            found[loan_id] = task
        elif not _is_done(task):
            found.setdefault(loan_id, task)
    for loan_id, loan in state["loans"].items():
        loan_task = found.get(loan_id)
        link = link_of(state, loan_id)
        if not rules.is_open(loan):
            if link and loan_task and not _is_done(loan_task):
                steps.append(Step("complete", loan_id, loan_task["id"]))
            elif link:
                steps.append(Step("forget", loan_id))
        elif loan_task is None:
            if wants_task(loan) and (not link or link["task_id"]):
                steps.append(Step("add", loan_id))
            elif link.get("task_id"):
                steps.append(Step("forget", loan_id))
        elif _is_done(loan_task):
            steps.append(Step("return", loan_id))
        elif not wants_task(loan):
            steps.append(Step("delete", loan_id, loan_task["id"]))
        else:
            steps += _same_due(loan, link, loan_task["id"], _due(loan_task, zone))
    return steps


def _same_due(loan: Record, link: Record, key: str, due: str) -> list[Step]:
    """The step that gives the loan and its open task *key* the same due date."""
    if due == loan["due"]:
        same = link == {"task_id": key, "due": due}
        return [] if same else [Step("link", loan["id"], key)]
    if link == {"task_id": key, "due": loan["due"]} and due >= loan["started"]:
        # Only the task changed since the link.
        return [Step("take", loan["id"], key, due)]
    return [Step("due", loan["id"], key)]
