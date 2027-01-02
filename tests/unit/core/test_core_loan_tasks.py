"""The plan for the loan tasks: each step, and that the steps come to an end."""

from __future__ import annotations

import contextlib
import itertools
from datetime import timedelta, timezone
from functools import partial
from zoneinfo import ZoneInfo

import pytest
from core_support import TODAY, context, examples, small
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule

from custom_components.home_keeper_media.core import loan_tasks, rules
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.loan_tasks import Deleted, Step
from custom_components.home_keeper_media.core.models import empty_state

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


def gone(key, **values):
    """The event of a deleted task."""
    return task(key=key, **values) | {"task_id": key}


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
        result = loan_tasks.apply(step, planned, now, context("z"))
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
    new = loan_tasks.apply(step, state, state, context("z")).state
    assert new["loans"]["n7"] == state["loans"]["n7"] | loan
    assert new["local"]["tasks"] == ({"n7": link} if link else {})


def test_a_link_to_a_loan_that_is_gone():
    state = small(context())
    assert loan_tasks.store_link(state, "n7", {"due": DUE}).state is state
    new = loan_tasks.store_link(lent(), "n7", {"due": DUE}).state
    assert loan_tasks.link_of(new, "n7") == {"due": DUE}


REFUSED = {"task_id": None}


def is_refusal(state, event, deleted=None):
    deleted = deleted or Deleted()
    deleted.note(state, event, ENTRY)
    return "n7" in deleted.refused


@pytest.mark.parametrize(
    ("state", "event", "refused"),
    [
        (linked(lent()), gone("t1"), True),
        # The link can have the task from before, or no id yet.
        (linked(lent()), gone("t2"), True),
        (lent(), gone("t1"), True),
        (pending(lent()), gone("t1"), True),
        # The user made this task.
        (linked(lent()), gone("t2", entry="e0"), False),
        (linked(lent()), gone("t1", entry="e0"), True),
        # It was done, such as before the loan opened again.
        (linked(lent()), gone("t1", done=True), False),
        (linked(lent()), gone("t2", done=True), False),
        (lent(), gone("t1", done=True), False),
        # The loan needs no task.
        (linked(lent(due=None)), gone("t1"), False),
        (returned(linked(lent())), gone("t1"), False),
        (small(context()), gone("t1"), False),
        (linked(lent()), OTHER | {"task_id": "t9", "next_due": DUE}, False),
    ],
)
def test_who_deleted_a_task(state, event, refused):
    assert is_refusal(state, event) is refused


def test_an_old_task_that_the_user_opened_again():
    """The loan has a new task now, so the old one is not its task."""
    deleted = Deleted()
    deleted.listed([task(key="t1", done=True), task(key="t2")])
    assert is_refusal(linked(lent(), "t2"), gone("t1"), deleted) is False
    assert is_refusal(linked(lent(), "t1"), gone("t1"), deleted) is True
    deleted = Deleted()
    deleted.listed([task(key="t1", done=True), task(key="t2")])
    assert is_refusal(linked(lent(), "t2"), gone("t2"), deleted) is True


def test_the_deletion_of_the_caller_is_no_refusal():
    deleted = Deleted()
    deleted.own = "t1"
    assert is_refusal(linked(lent()), gone("t1"), deleted) is False
    assert is_refusal(linked(lent(), "t2"), gone("t2"), deleted) is True


def test_a_refusal_in_memory_stays_until_the_loan_ends():
    def refuse(state):
        return deleted.refuse("n7", state, context())

    deleted = Deleted()
    assert refuse(linked(lent())).state == linked(lent())
    deleted.refused.add("n7")

    assert loan_tasks.link_of(refuse(linked(lent())).state, "n7") == REFUSED
    # A loan without a due date keeps its refusal for the next one.
    deleted.changed(linked(lent(due=None)))
    assert deleted.refused == {"n7"}
    for state in (returned(lent()), small(context())):
        deleted.refused = {"n7"}
        deleted.changed(state)
        assert refuse(state).state is state
    # The document is the one of a new installation, and it gets its loans later.
    deleted.refused = {"n7"}
    assert refuse(small(context())).state == small(context())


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
        #: Whether an event writes a refusal now, and whether the entry is unloaded.
        self.saves = False
        self.is_off = False
        #: The deletions that Home Keeper still has to save before their event.
        self.events: list[dict] = []
        #: The document from before the removal of the integration.
        self.backup = None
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
        self.tell(self.tasks.pop(key))

    def tell(self, row):
        """The event of a deleted task."""
        event = row | {"task_id": row["id"]}
        self.deleted.note(self.state, event, ENTRY)
        self.saves = not self.is_off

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
        self.deleted.changed(self.state)

    def link(self, loan_id, row):
        return self.store(lambda s: loan_tasks.store_link(s, loan_id, row))

    def one_pass(self):
        for loan_id in sorted(self.deleted.refused):
            refuse = partial(self.deleted.refuse, loan_id)
            yield from self.store(lambda s, do=refuse: do(s, self.ctx))
            self.deleted.refused.discard(loan_id)
        rows = yield from self.call(lambda: [dict(r) for r in self.tasks.values()])
        self.deleted.listed(rows)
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
                yield from self.link(loan_id, {"task_id": key, "due": due})
            case "add":
                yield
                self.save()
                if not loan_tasks.is_due(step, planned, self.state):
                    return
                new = yield from self.call(lambda: self.add_task(loan_id, due))
                yield from self.link(loan_id, {"task_id": new, "due": due})
            case _:
                yield from self.store(
                    lambda s: loan_tasks.apply(step, planned, s, self.ctx)
                )

    def next_step(self, error=None):
        try:
            if self.run is None:
                self.is_off = False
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
        if self.saves:
            for loan_id in self.deleted.refused:
                self.state = self.deleted.refuse(loan_id, self.state, self.ctx).state
            self.deleted.refused.clear()
        self.saves = False

    @rule(steps=st.integers(1, 8))
    def go_on(self, steps):
        for _ in range(steps):
            self.next_step()

    @rule()
    def a_call_fails(self):
        if self.run is not None:
            self.next_step(CallError())

    def stop(self):
        if self.run is not None:
            self.run.close()
            self.run = None

    @rule()
    def unload(self):
        """The pass is cancelled, and a refusal that waits for the store is lost."""
        self.stop()
        self.is_off = True
        self.saves = False

    @rule()
    def restart(self):
        """Only the document stays, so nobody knows of a deletion that it lacks."""
        self.stop()
        self.saves = False
        lost = {loan_tasks.loan_of(row) for row in self.events} | self.deleted.refused
        links = self.state["local"].get("tasks", {})
        self.refused -= {key for key in lost if not rules.is_refused(links.get(key))}
        self.events = []
        self.deleted = Deleted()

    @rule()
    def remove(self):
        """Remove the integration with its tasks, and install it again."""
        if not self.is_on or self.backup:
            return
        self.stop()
        self.is_off = True
        self.saves = False
        self.events = []
        self.deleted = Deleted()
        self.tasks = {}
        self.refused, self.must_end = set(), set()
        self.backup, self.state = self.state, empty_state()

    @rule()
    def import_the_backup(self):
        if self.backup and not self.is_off:
            self.state = self.backup | {"local": {}}
            self.deleted.changed(self.state)
            self.backup = None
            self.is_calm = False

    @rule()
    def a_save_ends(self):
        self.save()

    @rule()
    def an_event_comes(self):
        if self.events:
            row = self.events.pop(0)
            loan_id = loan_tasks.loan_of(row)
            loan = self.state["loans"].get(loan_id)
            if loan and rules.wants_task(loan):
                self.refused.add(loan_id)
            self.tell(row)

    # ── The user ─────────────────────────────────────────────────────────────

    def user(self, step, *args, **kwargs):
        if self.is_off:
            return None
        self.save()
        self.is_calm = False
        with contextlib.suppress(tr.MediaError):
            change = step(self.state, *args, **kwargs)
            self.state = change.state
            self.deleted.changed(self.state)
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

    @rule(which=WHICH, is_slow=st.booleans())
    def delete_open_task(self, which, is_slow=False):
        if key := self.pick_task(which):
            row = self.tasks.pop(key)
            self.events.append(row)
            self.touch(loan_tasks.loan_of(row))
            self.is_calm = False
            # The user is too late if the pass deletes the same task at that moment.
            if key == self.deleted.own:
                self.tell(self.events.pop())
            elif not is_slow:
                while self.events:
                    self.an_event_comes()

    @rule(which=WHICH)
    def delete_done_task(self, which):
        """Without its task, a loan that is still open gets a new one."""
        rows = [row["id"] for row in self.tasks.values() if not row["next_due"]]
        if self.is_on and which < len(rows):
            key = rows[which]
            self.must_end.discard(loan_tasks.loan_of(self.tasks[key]))
            self.delete_task(key)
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
        while self.events:
            self.an_event_comes()
        self.save()
        for _ in range(200):
            # The load of the entry does a pass.
            is_idle = self.run is None and not self.is_off
            if is_idle and not plan(self.state, [*self.tasks.values()]):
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


def test_the_user_deletes_a_task_that_a_pass_deletes_too():
    """The loan gets a due date after that, so it has a task again."""
    model = LoanMachine()
    model.delete_loan(which=0)
    model.set_due(which=0, due=None)
    model.go_on(steps=6)
    model.set_due(which=0, due=DUE)
    assert model.deleted.own
    model.delete_open_task(which=0)
    model.settle()
    assert len(model.open_tasks(model.pick(0))) == 1


def test_an_old_task_goes_while_a_pass_adds_the_new_one():
    model = LoanMachine()
    model.delete_loan(which=0)
    model.settle()
    model.complete_task(which=0)
    model.settle()
    model.open_again(which=0)
    model.restart()
    model.delete_done_task(which=0)
    model.settle()
    assert len(model.open_tasks(model.pick(0))) == 1


def test_the_event_of_a_deletion_comes_after_the_next_task():
    """Home Keeper saves its file first, and its list already lacks the task."""
    model = LoanMachine()
    model.delete_loan(which=0)
    model.settle()
    model.delete_open_task(which=0, is_slow=True)
    model.go_on(steps=8)
    assert len(model.tasks) == 1
    model.an_event_comes()
    model.settle()
    assert model.tasks == {}


@pytest.mark.parametrize("is_slow", [False, True])
def test_a_refusal_during_a_reload(is_slow):
    """A pass adds the task, and the refusal does not come into the document."""
    model = LoanMachine()
    model.delete_loan(which=0)
    model.settle()
    model.delete_open_task(which=0, is_slow=is_slow)
    model.unload()
    if is_slow:
        model.an_event_comes()
    assert not rules.is_refused(loan_tasks.link_of(model.state, model.pick(0)))
    model.settle()
    assert model.tasks == {}


def test_a_reload_after_the_link_to_the_next_task():
    """The refusal is only in memory, and the link and the task of the loan agree."""
    model = LoanMachine()
    model.delete_open_task(which=0, is_slow=True)
    model.go_on(steps=7)
    model.an_event_comes()
    model.unload()
    model.settle()
    assert len(model.tasks) == 1


def test_a_refusal_does_not_come_2_times():
    """The loan opens again while the pass waits to save the refusal."""
    model = LoanMachine()
    model.delete_open_task(which=1)
    model.go_on(steps=1)
    model.delete_loan(which=0)
    model.return_loan(which=0)
    model.open_again(which=0)
    model.settle()
    assert len(model.tasks) == 1


def test_a_loan_opens_again_before_its_refusal_is_saved():
    """The refusal is from before the reload, and it ends with the loan."""
    model = LoanMachine()
    model.delete_open_task(which=0)
    model.unload()
    model.go_on(steps=1)
    model.return_loan(which=0)
    model.open_again(which=0)
    model.settle()
    assert len(model.tasks) == 2


def test_the_due_date_goes_before_the_refusal_is_saved():
    model = LoanMachine()
    model.delete_open_task(which=0)
    model.unload()
    model.go_on(steps=1)
    model.set_due(which=0, due=None)
    model.set_due(which=0, due=DUE)
    model.settle()
    assert len(model.tasks) == 1


@pytest.mark.parametrize("steps", [0, 20])
def test_a_removal_forgets_each_refusal(steps):
    """The import comes before or after the first pass of the new installation."""
    model = LoanMachine()
    model.delete_open_task(which=0)
    model.remove()
    model.next_step()
    model.go_on(steps=steps)
    model.import_the_backup()
    model.settle()
    assert len(model.tasks) == 2
