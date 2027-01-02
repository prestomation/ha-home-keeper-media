"""The plan for the loan tasks: each step, and that the steps come to an end."""

from __future__ import annotations

import contextlib
import itertools
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from core_support import TODAY, context, examples, small
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule

from custom_components.home_keeper_media.core import loan_tasks, rules
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.loan_tasks import Deleted, Step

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


def no_link(state):
    return tr.remember(state, "tasks", "n7", None).state


def pending(state):
    return tr.remember(state, "tasks", "n7", {"due": DUE}).state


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
        # A call added the task while the user deleted the one before.
        (linked(lent(), None), [task()], [Step("delete", "n7", "t1")]),
        (linked(lent(), None), [task(entry="e0")], []),
        # The loan is open again, and the task is from the time before.
        (linked(lent(), due=None), [task(done=True)], [Step("add", "n7")]),
        (linked(lent(due=None), due=None), [task(done=True)], [Step("forget", "n7")]),
        (linked(lent(), due=None), [task()], [Step("link", "n7", "t1")]),
        (returned(linked(lent(), due=None)), [task(done=True)], [Step("forget", "n7")]),
        # Home Keeper can have a new task, and its id is not known.
        (pending(lent()), [task()], [Step("link", "n7", "t1")]),
        (pending(lent()), [], [Step("add", "n7")]),
        (pending(lent(due=None)), [], [Step("forget", "n7")]),
        (returned(pending(lent())), [task()], [Step("complete", "n7", "t1")]),
        (linked(lent()), [task(key="t0"), task(done=True)], [Step("return", "n7")]),
        # The user returned the loan.
        (returned(linked(lent())), [task()], [Step("complete", "n7", "t1")]),
        (returned(linked(lent())), [task(done=True)], [Step("forget", "n7")]),
        (returned(linked(lent())), [], [Step("forget", "n7")]),
        # The task has no link yet, or the user opened it again after the end.
        (returned(lent()), [task()], [Step("complete", "n7", "t1")]),
        (returned(lent()), [], [Step("forget", "n7")]),
        (no_link(returned(lent())), [task()], []),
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


# ── A step that the caller does later ────────────────────────────────────────


@pytest.mark.parametrize(
    ("change", "due"),
    [
        (lambda s: s, True),
        (lambda s: tr.update_item(s, "n5", {"title": "Dusk"}, context()).state, True),
        (lambda s: tr.update_loan(s, "n7", {"note": "x"}).state, False),
        (lambda s: linked(s, None), False),
        (lambda s: tr.delete_loan(s, "n7").state, False),
    ],
)
def test_a_step_needs_the_loan_and_the_link_of_the_plan(change, due):
    planned = linked(lent())
    now = change(planned)
    assert loan_tasks.is_due(NEW_DUE, planned, now) is due
    for do in ("link", "take", "return", "forget"):
        step = Step(do, "n7", "t2", "2026-12-01")
        result = loan_tasks.apply(step, planned, Deleted(), now, context("z"))
        assert (result.state is now) is not due


@pytest.mark.parametrize(
    ("do", "loan", "link"),
    [
        ("link", {}, {"task_id": "t2", "due": DUE}),
        ("take", {"due": "2026-12-01"}, {"task_id": "t2", "due": "2026-12-01"}),
        ("return", {"returned": TODAY}, None),
        ("forget", {}, None),
    ],
)
def test_the_change_of_a_step(do, loan, link):
    state = linked(lent())
    step = Step(do, "n7", "t2", "2026-12-01")
    new = loan_tasks.apply(step, state, Deleted(), state, context("z")).state
    assert new["loans"]["n7"] == state["loans"]["n7"] | loan
    assert new["local"]["tasks"] == ({"n7": link} if link else {})


def test_a_link_to_a_loan_that_is_gone():
    state = small(context())
    assert loan_tasks.store_link(state, "n7", {"due": DUE}).state is state
    new = loan_tasks.store_link(lent(), "n7", {"due": DUE}).state
    assert loan_tasks.link_of(new, "n7") == {"due": DUE}


@pytest.mark.parametrize(
    ("state", "task_id", "refused", "by_user"),
    [
        (linked(lent()), "t1", True, True),
        (linked(lent()), "t2", False, True),
        # The add of a task is in progress.
        (lent(), "t1", True, True),
        (tr.remember(lent(), "tasks", "n7", {"due": DUE}).state, "t1", True, True),
        (linked(lent(), None), "t1", False, True),
        (linked(lent(due=None)), "t1", False, False),
        (returned(linked(lent())), "t1", False, False),
        (small(context()), "t1", False, False),
    ],
)
def test_who_deleted_a_task(state, task_id, refused, by_user):
    deleted = Deleted()
    deleted.listed()
    assert deleted.is_refusal(state, "n7", task_id) is refused
    assert deleted.is_by_user({"task_id": task_id}) is by_user
    link = {"task_id": None} if by_user else {"task_id": task_id, "due": DUE}
    assert deleted.link(task_id, DUE) == link


def test_a_deletion_while_the_link_has_the_task_from_before():
    """A call added another task, and the link to it is not there."""
    state, deleted = linked(lent(), "t0"), Deleted()
    assert deleted.is_refusal(state, "n7", "t1") is True
    deleted.add_starts("n7")
    deleted.add_ends("n7")
    assert deleted.is_refusal(state, "n7", "t1") is True
    deleted.listed()
    assert deleted.is_refusal(state, "n7", "t1") is False
    deleted.add_starts("n7")
    assert deleted.is_refusal(state, "n7", "t1") is True
    deleted.add_ends("n7")
    assert deleted.is_refusal(state, "n7", "t1") is False


def test_the_deletion_of_the_caller_is_no_refusal():
    deleted = Deleted()
    deleted.own = "t1"
    assert deleted.is_refusal(linked(lent()), "n7", "t1") is False
    assert deleted.is_by_user({"task_id": "t1"}) is False
    assert deleted.is_refusal(linked(lent(), "t2"), "n7", "t2") is True


def test_a_refusal_stays_until_the_loan_ends():
    refused = linked(lent(), None)
    for row in (None, {"task_id": "t2", "due": DUE}):
        assert loan_tasks.store_link(refused, "n7", row).state is refused
    new = loan_tasks.store_link(returned(refused), "n7", None).state
    assert new["local"]["tasks"] == {}


class CallError(Exception):
    """A call of Home Keeper that fails."""


DATES = st.sampled_from(["2026-11-01", "2026-12-24", None])
WHICH = st.integers(0, 1)


class LoanMachine(RuleBasedStateMachine):
    """The user, Home Keeper and ``loan_sync.py``, 1 small step at a time.

    A pass is a generator that stops before and after each call and before each change.
    So the user can do several things between 2 passes and also during a pass, and a
    call can fail or be cancelled before or after it has an effect.
    """

    def __init__(self) -> None:
        super().__init__()
        self.ctx = context()
        self.state = small(self.ctx)
        self.state = tr.add_copy(self.state, "n5", {}, self.ctx).state
        self.copies = list(self.state["copies"])
        self.tasks: dict[str, dict] = {}
        self.ids = itertools.count(1)
        self.is_on = True
        self.deleted = Deleted()
        self.run = None
        self.saves: list[str] = []
        #: The loans that the user refused a task for, ended, or must see ended.
        self.refused: set[str] = set()
        self.ended: set[str] = set()
        self.must_end: set[str] = set()
        #: The loans with a task that the user completed or deleted during this pass. If
        #: the user also opens such a loan again in that pass, the order is in doubt.
        self.touched: set[str] = set()
        self.in_doubt: set[str] = set()
        for copy_id in self.copies:
            self.user(tr.lend, copy_id, {"party": "Kim", "due": DUE}, self.ctx)
        self.settle()

    # ── loan_sync.py ─────────────────────────────────────────────────────────

    def call(self, effect):
        yield
        if not self.is_on:
            raise CallError
        result = effect()
        yield
        return result

    def delete_task(self, key):
        if key not in self.tasks:
            raise CallError
        row = self.tasks.pop(key)
        loan_id = loan_tasks.loan_of(row)
        if self.deleted.is_refusal(self.state, loan_id, key):
            self.saves.append(loan_id)

    def add_task(self, loan_id, due):
        key = f"t{next(self.ids)}"
        self.tasks[key] = task(loan_id, key, due)
        return key

    def change_task(self, key, row):
        if key not in self.tasks:
            raise CallError
        self.tasks[key] |= row

    def store(self, step):
        yield
        # The store does the changes in their order, so a refusal from before is first.
        self.save()
        self.state = step(self.state).state

    def link(self, loan_id, row):
        return self.store(lambda s: loan_tasks.store_link(s, loan_id, row))

    def one_pass(self):
        rows = yield from self.call(lambda: [dict(r) for r in self.tasks.values()])
        self.deleted.listed()
        planned = self.state
        for step in plan(planned, [OTHER, *rows]):
            try:
                if loan_tasks.is_due(step, planned, self.state):
                    yield from self.do(step, planned)
            except (CallError, tr.MediaError):
                pass

    def do(self, step, planned):
        loan_id, key, deleted = step.loan_id, step.task_id, self.deleted
        due = planned["loans"].get(loan_id, {}).get("due")
        match step.do:
            case "delete":
                deleted.own = key
                try:
                    yield from self.call(lambda: self.delete_task(key))
                finally:
                    deleted.own = None
                yield from self.link(loan_id, None)
            case "complete":
                yield from self.call(lambda: self.change_task(key, DONE))
                yield from self.link(loan_id, None)
            case "due":
                row = {"due": due, "next_due": due}
                yield from self.call(lambda: self.change_task(key, row))
                yield from self.link(loan_id, deleted.link(key, due))
            case "add":
                if deleted.is_by_user(loan_tasks.link_of(planned, loan_id)):
                    yield from self.link(loan_id, {"task_id": None})
                    return
                yield
                self.save()
                if not loan_tasks.is_due(step, planned, self.state):
                    return
                deleted.add_starts(loan_id)
                new = yield from self.call(lambda: self.add_task(loan_id, due))
                yield from self.link(loan_id, deleted.link(new, due))
                deleted.add_ends(loan_id)
            case _:
                yield from self.store(
                    lambda s: loan_tasks.apply(step, planned, deleted, s, self.ctx)
                )

    def next_step(self, error=None):
        try:
            if self.run is None:
                self.touched = set()
                self.run = self.one_pass()
                next(self.run)
            elif error:
                self.run.throw(error)
            else:
                next(self.run)
        except (StopIteration, CallError):
            self.run = None

    def save(self):
        for loan_id in self.saves:
            row = {"task_id": None}
            self.state = loan_tasks.store_link(self.state, loan_id, row).state
        self.saves = []

    @rule(steps=st.integers(1, 8))
    def go_on(self, steps):
        for _ in range(steps):
            self.next_step()

    @rule()
    def a_call_fails(self):
        if self.run is not None:
            self.next_step(CallError())

    @rule()
    def reload(self):
        """The pass is cancelled, and only the document stays."""
        if self.run is not None:
            self.run.close()
            self.run = None
        self.save()
        self.deleted = Deleted()

    @rule()
    def a_save_ends(self):
        self.save()

    # ── The user ─────────────────────────────────────────────────────────────

    def user(self, step, *args, **kwargs):
        self.save()
        self.is_calm = False
        with contextlib.suppress(tr.MediaError):
            change = step(self.state, *args, **kwargs)
            self.state = change.state
            return change.record
        return None

    def pick(self, which):
        return [*self.state["loans"], "none", "none"][which]

    @rule(which=WHICH, due=DATES)
    def lend(self, which, due):
        if len(self.state["loans"]) < 2:
            data = {"party": "Kim", "due": due}
            self.user(tr.lend, self.copies[which], data, self.ctx)

    @rule(which=WHICH)
    def return_loan(self, which):
        if record := self.user(tr.return_loan, self.pick(which), self.ctx):
            self.ended.add(record["id"])
            self.refused.discard(record["id"])

    @rule(which=WHICH)
    def open_again(self, which):
        loan_id = self.pick(which)
        is_closed = self.state["loans"].get(loan_id, {}).get("returned")
        if is_closed and self.user(tr.update_loan, loan_id, {"returned": None}):
            self.ended.discard(loan_id)
            self.must_end.discard(loan_id)
            if loan_id in self.touched:
                self.in_doubt.add(loan_id)

    @rule(which=WHICH, due=DATES)
    def set_due(self, which, due):
        self.user(tr.update_loan, self.pick(which), {"due": due})

    @rule(which=WHICH)
    def delete_loan(self, which):
        self.user(tr.delete_loan, self.pick(which))

    @rule()
    def switch_home_keeper(self):
        self.is_on = not self.is_on

    def open_tasks(self, loan_id):
        rows = self.tasks.values()
        return [r for r in rows if loan_tasks.loan_of(r) == loan_id and r["next_due"]]

    def pick_task(self, which):
        """An open task, if the user can use Home Keeper."""
        rows = [row["id"] for row in self.tasks.values() if row["next_due"]]
        return rows[which] if self.is_on and which < len(rows) else None

    def touch(self, loan_id):
        if self.run is not None:
            self.touched.add(loan_id)

    @rule(which=WHICH)
    def complete_task(self, which):
        if key := self.pick_task(which):
            self.tasks[key] |= DONE
            loan_id = loan_tasks.loan_of(self.tasks[key])
            self.ended.add(loan_id)
            self.touch(loan_id)
            if self.is_calm and self.run is None:
                self.must_end.add(loan_id)
            self.is_calm = False

    @rule(which=WHICH)
    def delete_open_task(self, which):
        if key := self.pick_task(which):
            loan_id = loan_tasks.loan_of(self.tasks[key])
            self.delete_task(key)
            self.touch(loan_id)
            loan = self.state["loans"].get(loan_id)
            if loan and rules.wants_task(loan):
                self.refused.add(loan_id)
            self.is_calm = False

    @rule(which=WHICH, due=DATES.filter(bool))
    def set_due_of_task(self, which, due):
        if key := self.pick_task(which):
            self.tasks[key] |= {"due": due, "next_due": due}
            self.is_calm = False

    # ── The result ───────────────────────────────────────────────────────────

    @rule()
    def settle(self):
        """Home Keeper is there, and no one does anything for a time."""
        self.is_on = True
        self.save()
        for _ in range(200):
            if self.run is None and not plan(self.state, [*self.tasks.values()]):
                break
            self.next_step()
        else:
            raise AssertionError("the passes do not end")
        loans = self.state["loans"]
        links = self.state["local"].get("tasks", {})
        assert set(links) <= {key for key, loan in loans.items() if rules.is_open(loan)}
        for loan_id in {loan_tasks.loan_of(row) for row in self.tasks.values()}:
            assert loan_id in loans
        for loan_id, loan in loans.items():
            if loan_id in self.in_doubt:
                continue
            rows = self.open_tasks(loan_id)
            if loan_id in self.refused or not rules.wants_task(loan):
                assert rows == []
            else:
                assert [row["due"][:10] for row in rows] == [loan["due"]]
            assert rules.is_open(loan) or loan_id in self.ended
            assert not rules.is_open(loan) or loan_id not in self.must_end
        self.must_end = set()
        self.is_calm = True

    def teardown(self):
        self.settle()


DONE = {"next_due": None, "last_completed": "2026-10-20T10:00:00+00:00"}
TestLoans = LoanMachine.TestCase
TestLoans.settings = settings(stateful_step_count=30, max_examples=examples(400))


# ── Sequences that the model found ───────────────────────────────────────────


def test_a_refusal_while_a_pass_adds_the_task():
    """The call fails after the task is there, and the next pass plans an add."""
    model = LoanMachine()
    model.delete_loan(which=0)
    model.go_on(steps=1)
    model.lend(which=0, due="2026-11-01")
    model.go_on(steps=6)
    model.a_call_fails()
    model.delete_open_task(which=1)
    model.go_on(steps=3)
    model.settle()


@pytest.mark.parametrize("fails", [False, True])
def test_a_due_date_comes_back_while_the_task_goes(fails):
    """The event of this deletion is no refusal, also if the call then fails."""
    model = LoanMachine()
    model.go_on(steps=1)
    model.set_due(which=0, due=None)
    model.go_on(steps=2)
    model.set_due(which=0, due="2026-11-01")
    model.go_on(steps=1)
    if fails:
        model.a_call_fails()
    model.settle()
    model.complete_task(which=1)
    model.settle()


def test_a_refusal_of_a_task_that_has_no_link():
    """The call fails after the task is there. The link has the task from before."""
    model = LoanMachine()
    model.set_due(which=0, due=None)
    model.delete_open_task(which=0)
    model.complete_task(which=0)
    model.set_due(which=0, due="2026-11-01")
    model.go_on(steps=5)
    model.a_call_fails()
    model.delete_open_task(which=0)
    model.settle()
