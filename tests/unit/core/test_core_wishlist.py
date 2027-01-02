"""The plan for the to-do items of the wishlist, with a fake list of each person."""

from __future__ import annotations

import itertools

import pytest
from core_support import context, small
from core_support import todo_link as link
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core import wishlist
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


def leaving(state, uid="u1", entity_id=A):
    row = {"entity_id": entity_id, "uid": uid}
    return tr.remember(state, "todo_remove", tr.todo_key(**row), row).state


def row(uid="u1", text="Night Ferry", status="needs_action"):
    return {"uid": uid, "summary": text, "status": status}


NEW = link(uid=None)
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
        (leaving(small(context())), {A: []}, [Step("drop", f"{A} u1", A)]),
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


class FakeLists:
    """The 2 to-do lists, and the work of ``wishlist_sync.py``."""

    def __init__(self) -> None:
        self.lists: dict = {A: [], B: []}
        self.uids = itertools.count(1)

    def settle(self, state):
        for _ in range(6):
            steps = wishlist.plan(state, self.lists)
            if not steps:
                return state
            for step in steps:
                rows = self.lists[step.entity_id]
                if step.do == "add":
                    rows.append(row(f"u{next(self.uids)}", step.text))
                elif step.uid:
                    rows[:] = [r for r in rows if r["uid"] != step.uid]
                if step.do == "keep":
                    state = tr.wish(state, step.key, "alex", context()).state
                if step.do == "leave":
                    state = tr.leave_list(state, step.key, step.uid).state
                    continue
                purpose = "todo_remove" if step.do == "drop" else "todo"
                state = tr.remember(state, purpose, step.key, step.link).state
        raise AssertionError("the plan does not end")


ACTIONS = ("buy", "off", "other list", "no list", "done", "user deletes", "unwish")


@given(st.lists(st.sampled_from(ACTIONS), max_size=7))
def test_the_plan_ends_and_gives_1_to_do_item(actions):
    todo = FakeLists()
    state = todo.settle(wished())
    for action in actions:
        rows = todo.lists[A] + todo.lists[B]
        match action:
            case "buy" | "off":
                change = tr.wish(state, "n5", "alex", context(), buy=action == "buy")
                state = change.state
            case "other list" | "no list":
                new = B if action == "other list" else None
                state = tr.set_person(state, "alex", {"wishlist_todo": new}).state
            case "done":
                for r in rows:
                    r["status"] = "completed"
            case "user deletes":
                todo.lists = {A: [], B: []}
            case "unwish" if state["items"]["n5"]["wishlist"]:
                state = tr.unwish(state, "n5").state
        state = todo.settle(state)
        rows = [r for r in todo.lists[A] + todo.lists[B] if r["status"] != "completed"]
        wish = state["items"]["n5"]["wishlist"]
        target = state["people"]["alex"]["wishlist_todo"]
        bought = state["local"]["todo"].get("n5", {}).get("bought", False)
        wanted = bool(wish and wish["buy"] and target and not bought)
        assert len(rows) == wanted
        assert set(state["local"]["todo"]) <= {"n5"}
        assert not state["local"].get("todo_remove")
