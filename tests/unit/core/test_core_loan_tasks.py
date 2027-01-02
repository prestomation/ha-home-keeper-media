"""The plan for the loan tasks: each step, and that the steps come to an end."""

from __future__ import annotations

import itertools
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from core_support import TODAY, context, small
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import loan_tasks
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.loan_tasks import Step

DUE = "2026-11-01"


def lent(due=DUE):
    """A document with the loan ``n7``."""
    ctx = context()
    state = small(ctx)
    return tr.lend(state, "n6", {"party": "Robin", "due": due}, ctx).state


ENTRY = "e1"
ZONE = timezone(timedelta(hours=2))


def plan(state, tasks, zone=ZONE):
    return loan_tasks.plan(state, tasks, ENTRY, zone)


def task(loan_id="n7", key="t1", due=DUE, done=False, entry=ENTRY):
    return {
        "id": key,
        "source": {"home_keeper_media": {"loan_id": loan_id}},
        "due": f"{due}T00:00:00+02:00",
        "next_due": None if done else f"{due}T00:00:00+02:00",
        "last_completed": "2026-10-20T10:00:00+00:00" if done else None,
        "managed_by": {"config_entry_id": entry},
    }


def linked(state, key="t1", due=DUE):
    link = {"task_id": key} | ({"due": due} if key else {})
    return tr.remember(state, "tasks", "n7", link).state


def returned(state):
    return tr.return_loan(state, "n7", context("z")).state


OTHER = {"id": "t9", "source": {}}
NEW_DUE = Step("due", "n7", "t1")


@pytest.mark.parametrize(
    ("state", "tasks", "steps"),
    [
        (lent(), [], [Step("add", "n7")]),
        (lent(due=None), [], []),
        (lent(), [task()], [Step("link", "n7", "t1")]),
        (linked(lent()), [task()], []),
        (linked(lent(), "t0"), [task()], [Step("link", "n7", "t1")]),
        # The due date changed here.
        (linked(lent(), due="2026-10-30"), [task(due="2026-10-30")], [NEW_DUE]),
        # It changed in Home Keeper.
        (
            linked(lent()),
            [task(due="2026-10-30")],
            [Step("take", "n7", "t1", "2026-10-30")],
        ),
        (
            linked(lent()),
            [task(due=TODAY)],
            [Step("take", "n7", "t1", TODAY)],
        ),
        # It changed on both sides, or to a day before the loan.
        (linked(lent(), due="2026-10-29"), [task(due="2026-10-30")], [NEW_DUE]),
        (linked(lent()), [task(due="2026-10-03")], [NEW_DUE]),
        (lent(), [task(due="2026-10-30")], [NEW_DUE]),
        (linked(lent(), "t0"), [task(due="2026-10-30")], [NEW_DUE]),
        (linked(lent(), due="2026-10-30"), [task()], [Step("link", "n7", "t1")]),
        (linked(lent(due=None)), [task()], [Step("delete", "n7", "t1")]),
        # The task is gone, such as after a new install of Home Keeper.
        (linked(lent()), [], [Step("add", "n7")]),
        (linked(lent()), [OTHER], [Step("add", "n7")]),
        (lent(), [OTHER], [Step("add", "n7")]),
        (linked(lent(due=None)), [OTHER], [Step("forget", "n7")]),
        (linked(lent(), None), [OTHER], []),
        (linked(lent(due=None)), [], [Step("forget", "n7")]),
        # The user deleted the task.
        (linked(lent(), None), [], []),
        (linked(lent(due=None), None), [], []),
        # The user completed the task.
        (linked(lent()), [task(done=True)], [Step("return", "n7")]),
        # A user can add a done task with the same source.
        (linked(lent()), [task(key="t2", done=True), task()], []),
        (linked(lent()), [task(), task(key="t2", done=True)], []),
        (lent(), [task(done=True)], [Step("add", "n7")]),
        (linked(lent(), None), [task(done=True)], []),
        (linked(lent()), [task(key="t0"), task(done=True)], [Step("return", "n7")]),
        # The user returned the loan.
        (returned(linked(lent())), [task()], [Step("complete", "n7", "t1")]),
        (returned(linked(lent())), [task(done=True)], [Step("forget", "n7")]),
        (returned(linked(lent())), [], [Step("forget", "n7")]),
        (returned(lent()), [task()], []),
        (small(context()), [task()], [Step("delete", "n7", "t1")]),
        # The loan can come back with a backup of the document of another entry.
        (small(context()), [task(entry="e0")], []),
        (small(context()), [task() | {"managed_by": None}], []),
        # 2 tasks for 1 loan: the one in the link counts.
        (linked(lent(), "t2"), [task(), task(key="t2")], []),
        (linked(lent()), [task(), task(key="t2")], []),
    ],
)
def test_plan(state, tasks, steps):
    assert plan(state, tasks) == steps


@pytest.mark.parametrize(
    "source",
    [
        None,
        "x",
        {},
        {"home_keeper_media": None},
        {"home_keeper_media": {}},
        {"home_keeper_media": {"loan_id": 5}},
        {"home_keeper_library": {"loan_id": "n7"}},
    ],
)
def test_a_task_of_another_source_stays(source):
    assert loan_tasks.loan_of({"source": source}) is None
    assert plan(small(context()), [{"id": "t", "source": source}]) == []


@pytest.mark.parametrize(
    ("zone", "due"),
    [
        # The panel of Home Keeper stores the selected time in UTC.
        ("Europe/Berlin", "2026-11-09T23:00:00+00:00"),
        ("Pacific/Auckland", "2026-11-09T11:00:00+00:00"),
        ("America/New_York", "2026-11-11T02:30:00+00:00"),
        ("UTC", "2026-11-10T00:00:00+00:00"),
        # A service call gives the local time, or no zone.
        ("Europe/Berlin", "2026-11-10T00:00:00+01:00"),
        ("America/New_York", "2026-11-10T00:00:00"),
        ("America/New_York", "2026-11-10"),
    ],
)
def test_the_due_date_is_the_day_at_home(zone, due):
    row = task() | {"due": due, "next_due": due}
    steps = plan(linked(lent()), [row], ZoneInfo(zone))
    assert steps == [Step("take", "n7", "t1", "2026-11-10")]


def test_a_due_date_that_is_no_date_gets_the_one_of_the_loan():
    assert plan(linked(lent()), [task() | {"due": "soon"}]) == [NEW_DUE]


def test_each_loan_gets_its_step():
    state = tr.add_copy(linked(lent()), "n5", {}, context("m")).state
    state = tr.lend(state, "m1", {"party": "Kim", "due": DUE}, context("m2")).state
    (key,) = [key for key in state["loans"] if key != "n7"]
    state = tr.remember(state, "tasks", key, {"task_id": "t2", "due": DUE}).state
    tasks = [task(due="2026-10-30"), task(key, "t2", due="2026-11-02")]
    assert [step.loan_id for step in plan(state, tasks)] == ["n7", key]
    tasks[1] = task(key, "t2", done=True)
    assert plan(state, tasks) == [
        Step("take", "n7", "t1", "2026-10-30"),
        Step("return", key),
    ]


def test_an_open_task_that_was_done_before_is_not_done():
    """Such as after an undo in Home Keeper."""
    row = task() | {"last_completed": "2026-10-01T10:00:00+00:00"}
    assert plan(linked(lent()), [row]) == []


def test_a_task_without_a_due_field():
    row = task() | {"due": None}
    assert plan(linked(lent()), [row]) == []
    both_empty = row | {"next_due": None}
    assert plan(linked(lent()), [both_empty]) == [Step("due", "n7", "t1")]


class FakeTasks:
    """The tasks of Home Keeper, and the work of ``loan_sync.py``."""

    def __init__(self) -> None:
        self.rows: dict = {}
        self.ids = itertools.count(1)
        self.added: list = []

    def do(self, state, step):
        loan = state["loans"].get(step.loan_id)
        link = None
        match step.do:
            case "add":
                key = f"t{next(self.ids)}"
                self.rows[key] = task(step.loan_id, key, loan["due"])
                self.added.append(step.loan_id)
                link = {"task_id": key, "due": loan["due"]}
            case "due":
                self.rows[step.task_id] = task(step.loan_id, step.task_id, loan["due"])
                link = {"task_id": step.task_id, "due": loan["due"]}
            case "link":
                link = {"task_id": step.task_id, "due": loan["due"]}
            case "take":
                state = tr.update_loan(state, step.loan_id, {"due": step.due}).state
                link = {"task_id": step.task_id, "due": step.due}
            case "complete":
                self.rows[step.task_id] = task(step.loan_id, step.task_id, done=True)
            case "delete":
                del self.rows[step.task_id]
            case "return":
                return tr.return_loan(state, step.loan_id, context("z")).state
        return tr.remember(state, "tasks", step.loan_id, link).state

    def settle(self, state):
        for _ in range(4):
            steps = plan(state, [OTHER, *self.rows.values()])
            if not steps:
                return state
            for step in steps:
                state = self.do(state, step)
        raise AssertionError("the plan does not end")


ACTIONS = (
    "return",
    "open again",
    "delete loan",
    "due",
    "no due",
    "due in Home Keeper",
    "done",
    "delete task",
    "lose task",
)


@given(st.lists(st.sampled_from(ACTIONS), max_size=6))
def test_the_plan_ends_and_gives_1_task(actions):
    hk = FakeTasks()
    state = hk.settle(lent())
    unwanted = False
    for action in actions:
        loan = state["loans"].get("n7")
        is_open = loan is not None and loan["returned"] is None
        row = next(iter(hk.rows), None)
        if action == "return" and is_open:
            state = returned(state)
        elif action == "delete loan" and loan:
            state = tr.delete_loan(state, "n7").state
        elif action == "due" and loan:
            state = tr.update_loan(state, "n7", {"due": "2026-12-24"}).state
        elif action == "no due" and loan:
            state = tr.update_loan(state, "n7", {"due": None}).state
        elif action == "done" and row:
            hk.rows[row] = task("n7", row, done=True)
        elif action == "open again" and loan:
            state = tr.update_loan(state, "n7", {"returned": None}).state
            unwanted = unwanted and is_open
        elif action == "due in Home Keeper" and row:
            hk.rows[row] = hk.rows[row] | {"due": "2026-12-05T00:00:00+01:00"}
        elif action == "delete task" and row:
            # ``loan_sync.py`` stores the refusal when the event of Home Keeper comes.
            is_open = bool(hk.rows.pop(row)["next_due"])
            if is_open and loan_tasks.wants_task(loan):
                state = tr.remember(state, "tasks", "n7", {"task_id": None}).state
                unwanted = True
        elif action == "lose task":
            hk.rows.clear()
        adds = len(hk.added)
        state = hk.settle(state)
        loan = state["loans"].get("n7")
        if unwanted:
            assert len(hk.added) == adds
        elif loan and loan_tasks.wants_task(loan):
            open_tasks = [r for r in hk.rows.values() if r["next_due"]]
            assert [r["due"][:10] for r in open_tasks] == [loan["due"]]
        else:
            assert not any(r["next_due"] for r in hk.rows.values())
