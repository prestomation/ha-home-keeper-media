"""Plan the tasks in Home Keeper for the loans.

An open loan with a due date has 1 task. The task has ``{SOURCE: {"loan_id": id}}`` in
its source, so a task always finds its loan. ``local.tasks`` in the document has the
link for each loan with a task::

    {"task_id": id, "due": the due date that the loan and the task had last}

* ``{"task_id": None}`` says that the user deleted the task, and the loan then gets no
  other one.
* ``{"due": ...}`` with no ``task_id`` says that the loan wanted a task until now, and
  that no link came for it. Home Keeper can have that task, such as after a stop of Home
  Assistant during the call that adds it.
* ``due`` is None after the loan opens again. If the task of the link is done, that was
  before, so the loan stays open and gets a new task.

Home Keeper can be off for a time, and a change can come during each call of Home
Keeper. So :func:`is_due` checks a step again before the caller does it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any, Literal

from . import rules
from .models import Record, State
from .transitions import Change, Context, remember, return_loan, update_loan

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
    * ``return``: return the loan, because its task is done, and forget the link.
    * ``delete``: delete the task, and forget the link.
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

    A call that runs while the user deletes a task can still add another one. So a task
    of this entry goes away if the user refused one for the loan.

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
        elif (link := link_of(state, loan_id)).get("task_id") == task["id"]:
            if link.get("due") or not _is_done(task):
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
            if rules.is_refused(link):
                continue
            if rules.wants_task(loan):
                steps.append(Step("add", loan_id))
            elif link:
                steps.append(Step("forget", loan_id))
        elif _is_done(loan_task):
            steps.append(Step("return", loan_id))
        elif rules.is_refused(link):
            if _is_from(loan_task, entry_id):
                steps.append(Step("delete", loan_id, loan_task["id"]))
        elif not rules.wants_task(loan):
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


def is_due(step: Step, planned: State, state: State) -> bool:
    """Whether *step* of a plan for the document *planned* still fits.

    A change of the loan or of its link asks for the next pass, which plans again.
    """
    loan_id = step.loan_id
    old, new = planned["loans"].get(loan_id), state["loans"].get(loan_id)
    return old is new and link_of(planned, loan_id) == link_of(state, loan_id)


def store_link(state: State, loan_id: str, row: Record | None) -> Change:
    """Store the link of a loan after a call.

    The user can delete the loan or its task during the call. A refusal stays until the
    loan ends.
    """
    loan = state["loans"].get(loan_id)
    is_refused = rules.is_refused(link_of(state, loan_id))
    if loan is None or (rules.is_open(loan) and is_refused):
        return Change(state, {}, ())
    return remember(state, "tasks", loan_id, row)


class Deleted:
    """The tasks that went away, for as long as Home Assistant runs.

    The document gets a refusal a moment later, or only after a reload. Home Keeper also
    tells of a deleted task later than its list does, so the loan can have another task
    or another link at that time.
    """

    def __init__(self) -> None:
        #: The loans with a refusal that the document can still need.
        self.refused: set[str] = set()
        #: The task that the caller itself deletes now. The user can give the loan a due
        #: date at that moment, and the call can fail after the task is gone.
        self.own: str | None = None
        self._done: set[str] = set()

    def listed(self, tasks: list[Record]) -> None:
        """Note the tasks that are done. The user can open one again and delete it."""
        self._done |= {task["id"] for task in tasks if _is_done(task)}

    def note(self, state: State, event: Record, entry_id: str) -> None:
        """Note the *event* of a deleted task.

        It is a refusal if the loan wants a task and the user deleted an open one that
        has the link or that the config entry *entry_id* made.
        """
        loan_id, task_id = loan_of(event), event["task_id"]
        loan = state["loans"].get(loan_id)
        is_open = event.get("next_due") and task_id != self.own
        if loan_id is None or loan is None or not (is_open and rules.wants_task(loan)):
            return
        is_new = _is_from(event, entry_id) and task_id not in self._done
        if is_new or link_of(state, loan_id).get("task_id") == task_id:
            self.refused.add(loan_id)

    def changed(self, state: State) -> None:
        """Forget the refusals of the loans that ended. The user can open one again."""
        loans = state["loans"]
        self.refused = {
            key for key in self.refused if key in loans and rules.is_open(loans[key])
        }

    def refuse(self, loan_id: str, state: State, _ctx: Context) -> Change:
        """Store the refusal of a loan, if the loan did not end since."""
        if loan_id not in self.refused:
            return Change(state, {}, ())
        return remember(state, "tasks", loan_id, {"task_id": None})

    def link(self, loan_id: str, task_id: str | None, due: str | None) -> Record:
        """The link to a task after a call, or the refusal if the task is gone."""
        if loan_id in self.refused:
            return {"task_id": None}
        return {"task_id": task_id, "due": due}


def apply(
    step: Step, planned: State, deleted: Deleted, state: State, ctx: Context
) -> Change:
    """The change of the document for a step that needs no call of Home Keeper."""
    change = Change(state, {}, ())
    if not is_due(step, planned, state):
        return change
    loan_id, row = step.loan_id, None
    match step.do:
        case "link":
            row = deleted.link(loan_id, step.task_id, state["loans"][loan_id]["due"])
        case "take":
            change = update_loan(state, loan_id, {"due": step.due})
            row = deleted.link(loan_id, step.task_id, step.due)
        case "return":
            change = return_loan(state, loan_id, ctx)
    return change.then(lambda new, _: store_link(new, loan_id, row))
