"""The plan for the loan tasks: each step, and that the steps come to an end."""

from __future__ import annotations

import itertools

import pytest
from core_support import context, small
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


def task(loan_id="n7", key="t1", due=DUE, done=False):
    return {
        "id": key,
        "source": {"home_keeper_media": {"loan_id": loan_id}},
        "due": f"{due}T00:00:00+02:00",
        "next_due": None if done else f"{due}T00:00:00+02:00",
        "last_completed": "2026-10-20T10:00:00+00:00" if done else None,
    }


def linked(state, key="t1"):
    return tr.remember(state, "tasks", "n7", {"task_id": key}).state


def returned(state):
    return tr.return_loan(state, "n7", context("z")).state


@pytest.mark.parametrize(
    ("state", "tasks", "steps"),
    [
        (lent(), [], [Step("add", "n7")]),
        (lent(due=None), [], []),
        (lent(), [task()], [Step("link", "n7", "t1")]),
        (linked(lent()), [task()], []),
        (linked(lent(), "t0"), [task()], [Step("link", "n7", "t1")]),
        # The due date changed here.
        (linked(lent()), [task(due="2026-10-30")], [Step("due", "n7", "t1")]),
        (linked(lent(due=None)), [task()], [Step("delete", "n7", "t1")]),
        # The task is gone for another reason than the user, such as a restore.
        (linked(lent()), [], [Step("add", "n7")]),
        (linked(lent(due=None)), [], [Step("forget", "n7")]),
        # The user deleted the task.
        (linked(lent(), None), [], []),
        (linked(lent(due=None), None), [], []),
        # The user completed the task.
        (linked(lent()), [task(done=True)], [Step("return", "n7")]),
        # The user returned the loan.
        (returned(linked(lent())), [task()], [Step("complete", "n7", "t1")]),
        (returned(linked(lent())), [task(done=True)], [Step("forget", "n7")]),
        (returned(linked(lent())), [], [Step("forget", "n7")]),
        (returned(lent()), [task()], []),
        (small(context()), [task()], [Step("delete", "n7", "t1")]),
        # 2 tasks for 1 loan: the first one counts.
        (linked(lent()), [task(), task(key="t2")], []),
    ],
)
def test_plan(state, tasks, steps):
    assert loan_tasks.plan(state, tasks) == steps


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
    assert loan_tasks.plan(small(context()), [{"id": "t", "source": source}]) == []


def test_a_task_without_a_due_field():
    row = task() | {"due": None}
    assert loan_tasks.plan(linked(lent()), [row]) == []
    both_empty = row | {"next_due": None}
    assert loan_tasks.plan(linked(lent()), [both_empty]) == [Step("due", "n7", "t1")]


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
                link = {"task_id": key}
            case "due":
                self.rows[step.task_id] = task(step.loan_id, step.task_id, loan["due"])
                return state
            case "link":
                link = {"task_id": step.task_id}
            case "complete":
                self.rows[step.task_id] = task(step.loan_id, step.task_id, done=True)
            case "delete":
                del self.rows[step.task_id]
            case "return":
                return tr.return_loan(state, step.loan_id, context("z")).state
        return tr.remember(state, "tasks", step.loan_id, link).state

    def settle(self, state):
        for _ in range(4):
            steps = loan_tasks.plan(state, list(self.rows.values()))
            if not steps:
                return state
            for step in steps:
                state = self.do(state, step)
        raise AssertionError("the plan does not end")


ACTIONS = ("return", "delete loan", "due", "no due", "done", "delete task", "lose task")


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
        elif action == "lose task" and row:
            del hk.rows[row]
        elif action == "delete task" and row:
            del hk.rows[row]
            if loan and loan_tasks.wants_task(loan):
                state = tr.remember(state, "tasks", "n7", {"task_id": None}).state
                unwanted = True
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
