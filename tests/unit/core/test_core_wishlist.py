"""The plan for the to-do items of the wishlist, with a fake list of each person."""

from __future__ import annotations

import itertools
from functools import partial

import pytest
from core_support import context, examples, small
from core_support import todo_link as link
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, rule

from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core import wishlist
from custom_components.home_keeper_media.core.schedule import Waiting
from custom_components.home_keeper_media.core.wishlist import Step

A, B = "todo.alex", "todo.sam"


def wished(*, buy=True, todo=A):
    """The item ``n5`` on the wishlist of Alex."""
    ctx = context()
    state = small(ctx)
    state = tr.set_person(state, "alex", {"wishlist_todo": todo}).state
    state = tr.set_person(state, "sam", {"wishlist_todo": B}).state
    return tr.wish(state, "n5", "alex", ctx, buy=buy).state


def with_link(state, row, key="n5"):
    return tr.remember(state, "todo", key, row).state


def renamed(state, title="Dawn", key="n5"):
    return tr.update_item(state, key, {"title": title}, context("z")).state


def leaving(state, uid="u1", entity_id=A):
    row = {"entity_id": entity_id, "uid": uid}
    return tr.remember(state, "todo_remove", tr.todo_key(**row), row).state


def row(uid="u1", text="Night Ferry", status="needs_action"):
    return {"uid": uid, "summary": text, "status": status}


#: A link of an earlier version has no text.
OLD = link(uid=None)
NEW = OLD | {"text": "Night Ferry"}
#: The row of a to-do item on its way after its item left, and its key.
COMING = {"entity_id": A, "uid": None, "text": "Night Ferry"}
LATE = NEW | {"is_late": True}
OPEN, DONE = row(), row(status="completed")


@pytest.mark.parametrize(
    ("state", "lists", "steps"),
    [
        (wished(), {A: []}, [Step("add", "n5", A, text="Night Ferry", link=NEW)]),
        (wished(buy=False), {A: []}, []),
        (wished(todo=None), {}, []),
        # The same text is there already.
        (wished(), {A: [OPEN]}, [Step("link", "n5", A, link=link())]),
        (
            wished(),
            {A: [row(text="night  ferry!")]},
            [Step("link", "n5", A, link=link())],
        ),
        (wished(), {A: [DONE, row("u2")]}, [Step("link", "n5", A, link=link("u2"))]),
        (with_link(wished(), NEW), {A: [OPEN]}, [Step("link", "n5", A, link=link())]),
        # The list changed the text, so a second add would give 2 to-do items.
        (with_link(wished(), NEW), {A: [row(text="Night Ferry x1")]}, []),
        (with_link(wished(), link()), {A: [row(text="Other text")]}, []),
        # An earlier call failed, and its to-do item can come later.
        (
            with_link(wished(), LATE),
            {A: []},
            [Step("again", "n5", A, text="Night Ferry", link=NEW)],
        ),
        (with_link(wished(), LATE), {A: [OPEN]}, [Step("link", "n5", A, link=link())]),
        (with_link(wished(), OLD), {A: [OPEN]}, [Step("link", "n5", A, link=link())]),
        (
            with_link(wished(), OLD | {"is_late": True}),
            {A: []},
            [Step("again", "n5", A, text="Night Ferry", link=NEW)],
        ),
        # The item has another title now, but the list has the one of that day.
        (
            with_link(renamed(wished()), LATE),
            {A: [row("u2", "Dawn"), OPEN]},
            [Step("link", "n5", A, link=link())],
        ),
        (
            with_link(renamed(wished()), LATE),
            {A: [row("u2", "Dawn")]},
            [Step("again", "n5", A, text="Night Ferry", link=NEW)],
        ),
        # Bought.
        (
            with_link(wished(), link()),
            {A: [DONE]},
            [Step("link", "n5", A, link=link(bought=True))],
        ),
        (with_link(wished(), link(bought=True)), {A: []}, []),
        (with_link(wished(), link(bought=True)), {A: [OPEN]}, []),
        # The user deleted the to-do item.
        (with_link(wished(), link()), {A: []}, [Step("keep", "n5", A)]),
        # No step for a list that does not answer.
        (wished(), {A: None}, []),
        (with_link(wished(), link()), {A: None}, []),
        (with_link(wished(buy=False), link()), {A: None}, []),
        # The item does not belong on the list now.
        (
            with_link(wished(buy=False), link()),
            {A: [OPEN]},
            [Step("leave", "n5", A, "u1")],
        ),
        (
            with_link(wished(buy=False), link()),
            {A: [DONE]},
            [Step("leave", "n5", A, "u1")],
        ),
        (with_link(wished(buy=False), link()), {A: []}, [Step("leave", "n5", A, "u1")]),
        (
            with_link(wished(buy=False), NEW),
            {A: [OPEN]},
            [Step("leave", "n5", A, "u1")],
        ),
        (
            with_link(wished(buy=False), link(bought=True)),
            {A: [DONE]},
            [Step("leave", "n5", A, "u1")],
        ),
        # Alex has another list now.
        (
            with_link(wished(todo=B), link()),
            {A: [OPEN], B: []},
            [Step("leave", "n5", A, "u1")],
        ),
        (
            with_link(wished(todo=B), link()),
            {A: None, B: []},
            [Step("leave", "n5", A, "u1")],
        ),
        (with_link(wished(todo=B), NEW), {A: None, B: []}, [Step("leave", "n5", A)]),
        (with_link(wished(todo=B), link(bought=True)), {A: [DONE], B: []}, []),
        # Only an open to-do item fits a new link.
        (wished(), {A: [DONE]}, [Step("add", "n5", A, text="Night Ferry", link=NEW)]),
        (with_link(wished(), NEW), {A: [DONE]}, []),
        # The item left the wishlist.
        (leaving(small(context())), {A: [OPEN]}, [Step("drop", f"{A} u1", A, "u1")]),
        (leaving(small(context())), {A: [DONE]}, [Step("drop", f"{A} u1", A)]),
        (leaving(small(context())), {A: []}, [Step("gone", f"{A} u1", A, "u1")]),
        (leaving(small(context())), {A: None}, []),
        # It is back before its to-do item is off the list.
        (
            leaving(wished()),
            {A: [OPEN]},
            [
                Step("drop", f"{A} u1", A, "u1"),
                Step("add", "n5", A, text="Night Ferry", link=NEW),
            ],
        ),
        # Another list can use the same uid.
        (
            leaving(wished(), entity_id=B),
            {A: [OPEN], B: [OPEN]},
            [
                Step("drop", f"{B} u1", B, "u1"),
                Step("link", "n5", A, link=link()),
            ],
        ),
    ],
)
def test_plan(state, lists, steps):
    assert wishlist.plan(state, lists) == steps


def coming(state, number=0, **data):
    return tr.remember(state, "todo_remove", f"{A} ?{number}", COMING | data).state


@pytest.mark.parametrize(
    ("state", "rows", "steps"),
    [
        (small(context()), [], [Step("gone", f"{A} ?0", A)]),
        (small(context()), None, []),
        (small(context()), [row(text="Dusk")], [Step("gone", f"{A} ?0", A)]),
        (small(context()), [DONE], [Step("gone", f"{A} ?0", A)]),
        (small(context()), [OPEN], [Step("drop", f"{A} ?0", A, "u1")]),
        # Another item has this to-do item, and its link comes first.
        (with_link(wished(), link()), [OPEN], [Step("gone", f"{A} ?0", A)]),
        (
            with_link(wished(), NEW),
            [OPEN, row("u2")],
            [Step("link", "n5", A, link=link()), Step("drop", f"{A} ?0", A, "u2")],
        ),
        # The item is wanted again, so nothing is added.
        (wished(), [], [Step("link", "n5", A, link=LATE, left=f"{A} ?0")]),
        (
            wished(),
            [OPEN],
            [Step("link", "n5", A, link=link()), Step("gone", f"{A} ?0", A)],
        ),
    ],
)
def test_a_to_do_item_that_comes_after_its_item_left(state, rows, steps):
    assert wishlist.plan(coming(state), {A: rows}) == steps


def test_2_to_do_items_on_their_way():
    state = coming(coming(small(context())), 1)
    steps = wishlist.plan(state, {A: [OPEN]})
    assert [(s.do, s.key) for s in steps] == [("drop", f"{A} ?0"), ("gone", f"{A} ?1")]
    other = coming(wished(), entity_id=B)
    steps = wishlist.plan(other, {A: [], B: []})
    assert [s.do for s in steps] == ["add", "gone"]
    other = coming(wished(), text="Dusk")
    assert [s.do for s in wishlist.plan(other, {A: []})] == ["add", "gone"]


def test_a_row_goes_to_the_link():
    planned = coming(wished())
    (step,) = wishlist.plan(planned, {A: []})
    new = wishlist.done(step, planned, planned, context()).state
    assert new["local"] == {"todo": {"n5": LATE}, "todo_remove": {}}
    gone = tr.remember(planned, "todo_remove", step.left, None).state
    assert wishlist.is_due(step, planned, planned)
    assert not wishlist.is_due(step, planned, gone)


def test_no_add():
    """Only a call that was made can add a to-do item."""
    first, again = (Step(do, "n5", A, text="Night Ferry") for do in ("add", "again"))
    late = with_link(wished(), LATE)
    off = tr.unwish(late, "n5").state
    both = coming(off, 1, text="Dusk")
    assert wishlist.no_add(first, late, context()).state["local"] == {"todo": {}}
    assert wishlist.no_add(first, off, context()).state["local"]["todo_remove"] == {}
    rows = wishlist.no_add(first, both, context()).state["local"]["todo_remove"]
    assert list(rows) == [f"{A} ?1"]
    assert wishlist.no_add(first, wished(), context()).state == wished()
    for state in (late, off):
        assert wishlist.no_add(again, state, context()).state is state


def test_2_items_with_1_title_get_their_own_to_do_item():
    ctx = context("m")
    state = tr.add_item(wished(), {"title": "Night Ferry"}, ctx).state
    state = tr.wish(state, "m1", "alex", ctx, buy=True).state
    steps = wishlist.plan(state, {A: [OPEN, row("u2")]})
    assert [(s.key, s.link["uid"]) for s in steps] == [("m1", "u1"), ("n5", "u2")]
    other = with_link(state, link("u2"), "n5")
    assert wishlist.plan(other, {A: [OPEN, row("u2")]}) == [
        Step("link", "m1", A, link=link("u1"))
    ]
    # The late link comes first by its id, but its to-do item can still be on its way.
    late = with_link(with_link(state, LATE, "m1"), NEW, "n5")
    assert [(s.do, s.key) for s in wishlist.plan(late, {A: [OPEN]})] == [
        ("link", "n5"),
        ("again", "m1"),
    ]
    # A to-do item with no uid cannot be a link.
    assert [s.do for s in wishlist.plan(wished(), {A: [OPEN | {"uid": None}]})] == [
        "add"
    ]


@pytest.mark.parametrize("first", [None, [OPEN]])
def test_an_item_with_no_step_stops_no_other_item(first):
    """The first list is away, or its item is bought."""
    state = tr.set_person(wished(), "sam", {"wishlist_todo": B}).state
    state = tr.add_item(state, {"title": "Dusk"}, context("z")).state
    state = tr.wish(state, "z1", "sam", context(), buy=True).state
    state = with_link(state, link(bought=first is not None))
    (step,) = wishlist.plan(state, {A: first, B: []})
    assert (step.do, step.key) == ("add", "z1")


def test_lists_to_read():
    assert wishlist.lists_to_read(small(context())) == []
    assert wishlist.lists_to_read(wished(buy=False)) == []
    state = with_link(wished(todo=B), link())
    assert wishlist.lists_to_read(state) == [A, B]
    assert wishlist.lists_to_read(leaving(small(context()))) == [A]


def test_lists_to_fill():
    """Only these lists get a repair issue when they are gone."""
    state = with_link(wished(todo=B), link())
    assert wishlist.lists_to_fill(state, {"alex"}) == {B}
    assert wishlist.lists_to_fill(state, {"sam"}) == set()
    bought = with_link(state, link(bought=True))
    assert wishlist.lists_to_fill(bought, {"alex"}) == set()
    assert wishlist.lists_to_fill(wished(buy=False), {"alex"}) == set()
    assert wishlist.lists_to_fill(wished(), {"alex"}) == {A}
    other = tr.add_item(bought, {"title": "Dusk"}, context("z")).state
    other = tr.wish(other, "z1", "alex", context(), buy=True).state
    assert wishlist.lists_to_fill(other, {"alex"}) == {B}


def test_text_and_find():
    state = small(context())
    item = state["items"]["n5"]
    assert wishlist.text_of(item) == "Night Ferry"
    state = tr.update_item(state, "n5", {"year": 1999}, context("z")).state
    assert wishlist.text_of(state["items"]["n5"]) == "Night Ferry (1999)"
    find = wishlist.Titles().find
    for text in ("night ferry", "Night Ferry (1999)", " NIGHT  FERRY "):
        assert find(state, text)["id"] == "n5"
    for text in ("", "!!!", "Ferry"):
        assert find(state, text) is None
    signs = tr.update_item(state, "n5", {"title": "!!!"}, context("z")).state
    assert find(signs, "???") is None


def test_the_index_follows_the_items(monkeypatch):
    reads = []
    real = wishlist.fold
    monkeypatch.setattr(wishlist, "fold", lambda text: reads.append(text) or real(text))
    titles, state = wishlist.Titles(), small(context())
    state = tr.add_item(state, {"title": "Dusk"}, context("m")).state
    titles.update(state)
    reads.clear()
    assert titles.find(state, "dusk")["id"] == "m1"
    assert reads == ["dusk"]
    new = tr.update_item(state, "m1", {"title": "Dawn"}, context("z")).state
    reads.clear()
    assert titles.find(new, "Dusk") is None
    assert titles.find(new, "Dawn")["title"] == "Dawn"
    assert "Night Ferry" not in reads
    assert titles.find(tr.delete_item(new, "m1").state, "Dawn") is None


# ── A step that the caller does later ────────────────────────────────────────


def test_which_steps_wait_and_which_ones_add():
    """A list can load its items late, and it can need long for a new one."""
    steps = ("add", "again", "link", "leave", "drop", "gone", "keep")
    assert [do for do in steps if Step(do, "n5", A).waits] == ["again", "gone", "keep"]
    assert [do for do in steps if Step(do, "n5", A).adds] == ["add", "again"]


@pytest.mark.parametrize(
    ("change", "due"),
    [
        (lambda s: s, True),
        (lambda s: tr.update_item(s, "n5", {"title": "Dusk"}, context()).state, True),
        (lambda s: leaving(s), True),
        (lambda s: with_link(s, link("u2")), False),
        (lambda s: tr.wish(s, "n5", "alex", context()).state, False),
        (lambda s: tr.wish(s, "n5", "sam", context(), buy=True).state, False),
        (lambda s: tr.set_person(s, "alex", {"wishlist_todo": B}).state, False),
        (lambda s: tr.delete_item(s, "n5").state, False),
    ],
)
def test_a_step_needs_the_wish_and_the_link_of_the_plan(change, due):
    planned = with_link(wished(), link())
    now = change(planned)
    for do in ("link", "leave", "keep"):
        step = Step(do, "n5", A, "u1", link=link(bought=True))
        assert wishlist.is_due(step, planned, now) is due
        result = wishlist.done(step, planned, now, context())
        assert (result.state is now) is not due


def test_a_removal_needs_its_row():
    planned = leaving(wished())
    key = f"{A} u1"
    other = tr.wish(planned, "n5", "sam", context()).state
    gone = tr.remember(planned, "todo_remove", key, None).state
    for do in ("drop", "gone"):
        step = Step(do, key, A, "u1")
        assert wishlist.is_due(step, planned, other) is True
        assert wishlist.is_due(step, planned, gone) is False
        new = wishlist.done(step, planned, other, context()).state
        assert new["local"] == {"todo_remove": {}}


def test_the_change_of_a_step():
    state, late = with_link(wished(), link()), with_link(wished(), LATE)
    new = wishlist.done(Step("link", "n5", A, link=NEW), state, state, context())
    assert new.state["local"]["todo"] == {"n5": NEW}
    new = wishlist.done(Step("leave", "n5", A, "u1"), state, state, context())
    assert new.state["local"] == leaving(small(context()))["local"] | {"todo": {}}
    new = wishlist.done(Step("keep", "n5", A), state, state, context())
    assert new.state["local"]["todo"] == {}
    entry = new.state["items"]["n5"]["wishlist"]
    assert (entry["person_id"], entry["buy"]) == ("alex", False)
    sure = wishlist.done(Step("add", "n5", A, link=NEW), state, late, context())
    assert sure.state["local"]["todo"] == {"n5": NEW}
    # The item left during the call. Then its row waits for the to-do item.
    off = tr.unwish(late, "n5").state
    new = wishlist.done(Step("add", "n5", A, link=NEW), late, off, context())
    assert new.state == off
    new = wishlist.is_late(Step("add", "n5", A, link=NEW), state, context())
    assert new.state["local"]["todo"] == {"n5": LATE}


class CallError(Exception):
    """A call of a to-do list that fails."""


PEOPLE = {"alex": A, "sam": B}
SWEEP = 600
LISTS = st.sampled_from([A, B])
WHICH = st.integers(0, 1)


class WishlistMachine(RuleBasedStateMachine):
    """The user, 2 to-do lists and ``wishlist_sync.py``, 1 small step at a time.

    As in the model of the loan tasks, a pass stops before and after each call.
    """

    @initialize(title=st.sampled_from(["Dusk", "Night Ferry"]))
    def start(self, title):
        ctx = context()
        state = tr.add_item(small(ctx), {"title": title}, ctx).state
        self.items = list(state["items"])
        for person, entity_id in PEOPLE.items():
            data = {"wishlist_todo": entity_id}
            state = tr.set_person(state, person, data).state
        self.state = state
        self.lists = {A: [], B: []}
        self.uids = itertools.count(1)
        self.now = 0
        self.missing = Waiting(SWEEP)
        self.run = None
        #: How each list answers: ``on``, ``away`` with no answer, ``late`` with no item
        #: because it still loads, or ``slow`` with a new to-do item after the time-out.
        self.mode = {A: "on", B: "on"}
        self.coming: list = []
        #: The time of the first read of a late list, if each later read was late too.
        self.late_since = {}
        #: Whether a list changed since the start of the last pass.
        self.is_asked = False
        #: The items to buy, and the ones with a to-do item that the user changed.
        self.to_buy: set[str] = set()
        self.in_doubt: set[str] = set()
        #: The to-do items that the user wrote and that no thing to buy uses. They stay.
        self.by_hand: set[str] = set()
        #: The to-do items of a list that was empty for too long. They can stay.
        self.lost: set[str] = set()
        for person, item_id in zip(PEOPLE, self.items, strict=True):
            self.wish(item_id, person, True)
        self.settle()

    # ── wishlist_sync.py ─────────────────────────────────────────────────────

    def call(self, entity_id, effect):
        yield
        if self.mode[entity_id] == "away":
            raise CallError
        result = effect()
        yield
        return result

    def read(self, entity_id):
        if self.mode[entity_id] == "late":
            self.late_since.setdefault(entity_id, self.now)
            # The pass does not see what the user wrote, so it can take that later.
            self.lost |= self.by_hand
            self.by_hand = set()
            return []
        self.late_since.pop(entity_id, None)
        return [dict(r) for r in self.lists[entity_id]]

    def add(self, step):
        new = row(f"u{next(self.uids)}", step.text)
        if self.mode[step.entity_id] == "slow":
            self.coming.append((step.entity_id, new))
            raise CallError
        self.lists[step.entity_id].append(new)

    def remove(self, step):
        rows = self.lists[step.entity_id]
        if all(r["uid"] != step.uid for r in rows) or self.mode[step.entity_id] != "on":
            raise CallError
        if step.key.startswith(f"{step.entity_id} ?"):
            self.take_lost(step.uid)
        rows[:] = [r for r in rows if r["uid"] != step.uid]

    def one_pass(self):
        added = True
        while added:
            added = False
            lists = {}
            for name in wishlist.lists_to_read(self.state):
                try:
                    lists[name] = yield from self.call(name, partial(self.read, name))
                except CallError:
                    self.late_since.pop(name, None)
                    lists[name] = None
            planned = self.state
            steps = wishlist.plan(planned, lists)
            left = self.missing.left((s.key for s in steps if s.waits), self.now)
            for step in steps:
                if left.get(step.key) or not wishlist.is_due(step, planned, self.state):
                    continue
                if step.adds:
                    self.missing.again(step.key)
                try:
                    yield from self.do(step, planned)
                    added = added or step.adds
                except CallError:
                    pass

    def do(self, step, planned):
        if step.adds:
            yield from self.store(partial(wishlist.is_late, step))
            if not wishlist.can_add(step, self.state):
                yield from self.store(partial(wishlist.no_add, step))
                return
            yield from self.call(step.entity_id, partial(self.add, step))
        elif step.do == "drop" and step.uid:
            yield from self.call(step.entity_id, partial(self.remove, step))
        elif step.do == "leave" and not planned["local"]["todo"][step.key]["uid"]:
            self.take_lost(step.uid)
        yield from self.store(partial(wishlist.done, step, planned))
        if step.do == "link":
            self.take_lost(step.link["uid"])

    def lose(self, late):
        """Nobody waits for the to-do items of these lists now: 1 of each link."""
        for link_ in self.links():
            if link_["entity_id"] in late:
                known = {row["uid"] for row in self.links()} | self.lost
                coming = [r for name, r in self.coming if name == link_["entity_id"]]
                same = [
                    r["uid"]
                    for r in (*self.lists[link_["entity_id"]], *coming)
                    if r["summary"] == link_.get("text") and r["uid"] not in known
                ]
                self.lost |= {link_["uid"]} if link_["uid"] else {*same[:1]}

    def take_lost(self, uid):
        """A lost to-do item is found by its text, so the new one with it stays."""
        rows = [*itertools.chain(*self.lists.values()), *(r for _, r in self.coming)]
        text = next((r["summary"] for r in rows if r["uid"] == uid), None)
        if uid in self.lost:
            known = {row["uid"] for row in self.links()} | self.lost
            self.lost.remove(uid)
            twins = (r["uid"] for r in rows if r["summary"] == text)
            self.lost |= {*[key for key in twins if key not in known][:1]}

    def store(self, change):
        yield
        self.state = change(self.state, context()).state
        self.by_hand -= {row["uid"] for row in self.links()}

    def next_step(self, error=None):
        try:
            if self.run is None:
                self.is_asked = False
                self.run = self.one_pass()
                next(self.run)
            elif error:
                self.run.throw(error)
            else:
                next(self.run)
        except (StopIteration, CallError):
            self.run = None

    def end_pass(self):
        while self.run is not None:
            self.next_step()

    @rule(steps=st.integers(1, 12))
    def go_on(self, steps):
        for _ in range(steps):
            self.next_step()

    @rule()
    def a_call_fails(self):
        if self.run is not None:
            self.next_step(CallError())

    @rule()
    def reload(self):
        if self.run is not None:
            self.run.close()
            self.run = None
        self.missing = Waiting(SWEEP)

    # ── The user and the lists ───────────────────────────────────────────────

    def links(self):
        local = self.state["local"]
        return [*local.get("todo", {}).values(), *local.get("todo_remove", {}).values()]

    def wish(self, item_id, person, buy):
        if item_id not in self.state["items"]:
            return
        self.state = tr.wish(self.state, item_id, person, context(), buy=buy).state
        (self.to_buy.add if buy else self.to_buy.discard)(item_id)

    @rule(which=WHICH, person=st.sampled_from(list(PEOPLE)), buy=st.booleans())
    def change_wish(self, which, person, buy):
        self.wish(self.items[which], person, buy)

    @rule(which=WHICH, title=st.sampled_from(["Night Ferry", "Dusk", "Dawn"]))
    def rename(self, which, title):
        item_id = self.items[which]
        if item_id in self.state["items"]:
            self.state = renamed(self.state, title, item_id)

    @rule(which=WHICH, how=st.sampled_from([tr.unwish, tr.delete_item]))
    def take_off(self, which, how):
        item_id = self.items[which]
        if self.state["items"].get(item_id, {}).get("wishlist"):
            self.to_buy.discard(item_id)
            self.state = how(self.state, item_id).state

    @rule(person=st.sampled_from(list(PEOPLE)), entity_id=LISTS | st.none())
    def select_list(self, person, entity_id):
        data = {"wishlist_todo": entity_id}
        self.state = tr.set_person(self.state, person, data).state

    @rule(entity_id=LISTS, which=WHICH, how=st.sampled_from(["done", "delete"]))
    def change_to_do_item(self, entity_id, which, how):
        rows = [r for r in self.lists[entity_id] if r["status"] != "completed"]
        if which < len(rows) and self.mode[entity_id] == "on":
            uid = rows[which]["uid"]
            if uid in self.by_hand and self.run is not None:
                # A pass has read it already, and can still give it to an item.
                self.in_doubt |= set(self.state["items"])
            self.by_hand.discard(uid)
            if how == "done":
                rows[which]["status"] = "completed"
            else:
                self.lists[entity_id].remove(rows[which])
            text, links = rows[which]["summary"], self.state["local"].get("todo", {})
            self.in_doubt |= {
                key
                for key, item in self.state["items"].items()
                if text in (item["title"], links.get(key, {}).get("text"))
                or links.get(key, {}).get("uid") == uid
            }

    @rule(entity_id=LISTS, title=st.sampled_from(["Night Ferry", "Dusk"]))
    def write_by_hand(self, entity_id, title):
        """Write a to-do item while none with this text is on its way."""
        ways = [r for r in self.links() if not r["uid"] and r["text"] == title]
        if self.run is None and not self.coming and not ways:
            new = row(f"u{next(self.uids)}", title)
            self.lists[entity_id].append(new)
            self.by_hand.add(new["uid"])

    @rule()
    def the_new_items_come(self):
        for entity_id, new in self.coming:
            self.lists[entity_id].append(new)
        self.coming = []

    @rule(entity_id=LISTS, mode=st.sampled_from(["on", "away", "late", "slow"]))
    def change_list(self, entity_id, mode):
        self.mode[entity_id] = mode
        self.is_asked = True

    @rule(seconds=st.sampled_from([60, SWEEP - 1, SWEEP]))
    def wait(self, seconds):
        """A pass needs less time, and so does a new to-do item.

        A list that changes also asks for a pass, and that one comes in this time.
        """
        self.end_pass()
        if self.is_asked:
            self.next_step()
            self.end_pass()
        self.the_new_items_come()
        self.now += seconds
        late = [
            name
            for name, since in self.late_since.items()
            if self.mode[name] == "late" and self.now - since >= SWEEP
        ]
        if late:
            # Nobody can tell this from a list that lost its items.
            self.lose(late)
            self.in_doubt |= set(self.items)

    # ── The result ───────────────────────────────────────────────────────────

    def run_passes(self):
        for _ in range(300):
            self.next_step()
            if self.run is None:
                steps = wishlist.plan(self.state, self.lists)
                if all(step.waits for step in steps):
                    return
        raise AssertionError("the passes do not end")

    @rule()
    def settle(self):
        """The lists are there, and no one does anything for a time."""
        self.mode = {A: "on", B: "on"}
        self.late_since = {}
        self.the_new_items_come()
        for _ in range(4):
            self.run_passes()
            self.next_step()
            self.end_pass()
            self.now += SWEEP
        assert wishlist.plan(self.state, self.lists) == []
        local = self.state["local"]
        assert not local.get("todo_remove")
        least, most = {A: 0, B: 0}, {A: 0, B: 0}
        for item_id, item in self.state["items"].items():
            entry = item["wishlist"]
            is_on = bool(entry and entry["buy"])
            assert is_on == (item_id in self.to_buy) or item_id in self.in_doubt
            # The user changed its to-do item, or nobody can tell what its list has.
            most[A] += item_id in self.in_doubt
            most[B] += item_id in self.in_doubt
            target = entry and self.state["people"][entry["person_id"]]["wishlist_todo"]
            if is_on and target:
                bought = local["todo"][item_id]["bought"]
                most[target] += not bought
                # Without its id, nobody knows what the user did with a to-do item.
                least[target] += not bought and item_id not in self.in_doubt
                assert not bought or item_id in self.in_doubt
        for name, rows in self.lists.items():
            uids = {r["uid"] for r in rows if r["status"] != "completed"}
            assert least[name] <= len(uids)
            assert len(uids - self.lost - self.by_hand) <= most[name]
        assert self.by_hand <= {r["uid"] for r in itertools.chain(*self.lists.values())}

    def teardown(self):
        if hasattr(self, "state"):
            self.settle()


TestWishlist = WishlistMachine.TestCase
TestWishlist.settings = settings(stateful_step_count=30, max_examples=examples(400))


def test_the_link_to_a_new_to_do_item_is_not_saved():
    """The write fails, and the person has no list any more."""
    model = WishlistMachine()
    model.start(title="Dusk")
    model.select_list(person="sam", entity_id=None)
    model.settle()
    model.select_list(person="sam", entity_id=A)
    model.go_on(steps=5)
    model.a_call_fails()
    model.select_list(person="sam", entity_id=None)
    model.settle()


def test_2_items_with_the_same_title_come_on_1_list():
    """Each one gets its own to-do item, also if the first one has no id yet."""
    model = WishlistMachine()
    model.start(title="Night Ferry")
    model.go_on(steps=4)
    model.select_list(person="sam", entity_id=None)
    model.go_on(steps=2)
    model.select_list(person="alex", entity_id=B)
    model.select_list(person="sam", entity_id=B)
    model.settle()
    assert len(model.lists[B]) == 2


def test_a_list_that_is_empty_for_a_long_time_ends_a_removal():
    model = WishlistMachine()
    model.start(title="Dusk")
    model.change_list(entity_id=A, mode="late")
    model.take_off(which=0, how=tr.delete_item)
    model.go_on(steps=1)
    model.wait(seconds=SWEEP - 1)
    model.go_on(steps=8)
    assert model.state["local"]["todo_remove"]
    model.wait(seconds=1)
    model.go_on(steps=8)
    assert model.state["local"]["todo_remove"] == {}
    model.settle()


@pytest.mark.parametrize("step", ["buy", "keep"])
def test_an_item_leaves_after_its_list_was_empty(step):
    """Its to-do item has no id yet, or the list lost it for 10 minutes."""
    model = WishlistMachine()
    model.start(title="Dusk")
    if step == "buy":
        model.change_wish(which=1, person="alex", buy=False)
        model.change_wish(which=1, person="sam", buy=True)
        model.go_on(steps=1)
        model.change_list(entity_id=B, mode="late")
        model.go_on(steps=10)
        model.change_wish(which=1, person="sam", buy=False)
    else:
        model.change_list(entity_id=A, mode="late")
        model.go_on(steps=1)
        model.wait(seconds=SWEEP)
        model.go_on(steps=6)
        model.take_off(which=0, how=tr.delete_item)
    model.settle()


def test_a_late_item_does_not_take_the_to_do_item_of_another_one():
    """The add of the first item fails, and the second one has the same title."""
    model = WishlistMachine()
    model.start(title="Night Ferry")
    model.select_list(person="alex", entity_id=None)
    model.go_on(steps=12)
    model.a_call_fails()
    model.select_list(person="alex", entity_id=A)
    model.select_list(person="sam", entity_id=A)
    model.go_on(steps=6)
    model.a_call_fails()
    model.settle()
    assert len(model.lists[A]) == 2


@pytest.mark.parametrize("steps", range(3, 12))
def test_an_item_goes_while_its_link_is_saved(steps):
    """The list gets no to-do item for an item that is gone."""
    model = WishlistMachine()
    model.start(title="Dusk")
    model.take_off(which=1, how=tr.unwish)
    model.change_wish(which=0, person="sam", buy=True)
    model.go_on(steps=steps)
    model.take_off(which=0, how=tr.delete_item)
    model.settle()


def test_an_add_needs_the_wish():
    state = with_link(wished(), LATE)
    step = Step("add", "n5", A, link=NEW)
    assert wishlist.can_add(step, state) is True
    for changed in (
        wished(),
        tr.unwish(state, "n5").state,
        tr.delete_item(state, "n5").state,
        tr.wish(state, "n5", "alex", context()).state,
        tr.set_person(state, "alex", {"wishlist_todo": B}).state,
    ):
        assert wishlist.can_add(step, changed) is False


def test_a_list_that_is_empty_2_times_for_a_moment():
    """A pass sees the to-do items between, so nothing is gone."""
    model = WishlistMachine()
    model.start(title="Dusk")
    model.change_list(entity_id=A, mode="late")
    model.go_on(steps=2)
    model.wait(seconds=SWEEP - 1)
    model.change_list(entity_id=A, mode="on")
    model.wait(seconds=60)
    model.change_list(entity_id=A, mode="late")
    model.go_on(steps=2)
    model.settle()
    assert len(model.lists[A]) == 1


def test_a_lost_to_do_item_gets_the_link_again():
    """Its list was empty for too long, so 1 to-do item stays, but not 2."""
    model = WishlistMachine()
    model.start(title="Dusk")
    model.change_list(entity_id=B, mode="late")
    model.wait(seconds=SWEEP)
    model.go_on(steps=6)
    model.change_wish(buy=True, person="sam", which=1)
    model.go_on(steps=4)
    model.settle()
    model.take_off(how=tr.delete_item, which=1)
    model.settle()
    assert len(model.lists[B]) == 1


def test_a_second_slow_add_has_its_own_time():
    """The to-do item of the second try also needs some time to come."""
    model = WishlistMachine()
    model.start(title="Dusk")
    model.take_off(how=tr.unwish, which=0)
    model.settle()
    model.change_list(entity_id=A, mode="slow")
    model.change_wish(buy=True, person="alex", which=0)
    model.run_passes()
    model.run_passes()
    model.now += SWEEP
    model.run_passes()
    assert len(model.coming) == 2
    model.run_passes()
    assert len(model.coming) == 2


def test_a_new_title_while_the_list_adds_the_item():
    model = WishlistMachine()
    model.start(title="Dusk")
    model.take_off(how=tr.unwish, which=0)
    model.settle()
    model.change_list(entity_id=A, mode="slow")
    model.change_wish(buy=True, person="alex", which=0)
    model.run_passes()
    model.rename(which=0, title="Dawn")
    model.the_new_items_come()
    model.settle()
    assert [r["summary"] for r in model.lists[A]] == ["Night Ferry"]


@pytest.mark.parametrize("reloads", [False, True])
def test_an_item_leaves_while_its_add_is_late(reloads):
    model = WishlistMachine()
    model.start(title="Dusk")
    model.take_off(how=tr.unwish, which=0)
    model.settle()
    model.change_list(entity_id=A, mode="slow")
    model.change_wish(buy=True, person="alex", which=0)
    model.run_passes()
    model.take_off(how=tr.delete_item, which=0)
    if reloads:
        model.reload()
    model.run_passes()
    model.the_new_items_come()
    model.settle()
    assert model.lists[A] == []
