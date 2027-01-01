"""The plan for the to-do items of the wishlist, with a fake list of each person."""

from __future__ import annotations

import itertools

import pytest
from core_support import context, small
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


def link(uid="u1", bought=False, entity_id=A):
    return {"entity_id": entity_id, "uid": uid, "bought": bought}


def with_link(state, row, key="n5"):
    return tr.remember(state, "todo", key, row).state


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
            [Step("remove", "n5", A, "u1")],
        ),
        (with_link(wished(buy=False), link()), {A: [DONE]}, [Step("remove", "n5", A)]),
        (with_link(wished(buy=False), link()), {A: []}, [Step("remove", "n5", A)]),
        (
            with_link(wished(buy=False), NEW),
            {A: [OPEN]},
            [Step("remove", "n5", A, "u1")],
        ),
        (
            with_link(wished(buy=False), link(bought=True)),
            {A: [DONE]},
            [Step("remove", "n5", A)],
        ),
        # Alex has another list now.
        (
            with_link(wished(todo=B), link()),
            {A: [OPEN], B: []},
            [Step("remove", "n5", A, "u1")],
        ),
        (
            with_link(wished(todo=B), link()),
            {A: None, B: []},
            [Step("remove", "n5", A)],
        ),
        (with_link(wished(todo=B), link(bought=True)), {A: [DONE], B: []}, []),
        # A link of an item that left the wishlist is under its uid.
        (
            with_link(small(context()), link("u9"), "u9"),
            {A: [row("u9")]},
            [Step("remove", "u9", A, "u9")],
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
    assert [(s.item_id, s.link["uid"]) for s in steps] == [("m1", "u1"), ("n5", "u2")]
    other = with_link(state, link("u2"), "n5")
    assert wishlist.plan(other, {A: [OPEN, row("u2")]}) == [
        Step("link", "m1", A, link=link("u1"))
    ]
    # A to-do item with no uid cannot be a link.
    assert [s.do for s in wishlist.plan(wished(), {A: [OPEN | {"uid": None}]})] == [
        "add"
    ]


def test_lists_to_read():
    assert wishlist.lists_to_read(small(context())) == []
    assert wishlist.lists_to_read(wished(buy=False)) == []
    state = with_link(wished(todo=B), link())
    assert wishlist.lists_to_read(state) == [A, B]


def test_text_and_find():
    state = small(context())
    item = state["items"]["n5"]
    assert wishlist.text_of(item) == "Night Ferry"
    state = tr.update_item(state, "n5", {"year": 1999}, context("z")).state
    assert wishlist.text_of(state["items"]["n5"]) == "Night Ferry (1999)"
    for text in ("night ferry", "Night Ferry (1999)", " NIGHT  FERRY "):
        assert wishlist.find_item(state, text)["id"] == "n5"
    for text in ("", "!!!", "Ferry"):
        assert wishlist.find_item(state, text) is None
    signs = tr.update_item(state, "n5", {"title": "!!!"}, context("z")).state
    assert wishlist.find_item(signs, "???") is None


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
                elif step.do == "remove" and step.uid:
                    rows[:] = [r for r in rows if r["uid"] != step.uid]
                if step.do == "keep":
                    state = tr.wish(state, step.item_id, "alex", context()).state
                state = with_link(state, step.link, step.item_id)
        raise AssertionError("the plan does not end")


ACTIONS = ("buy", "off", "other list", "no list", "done", "user deletes", "unwish")


@given(st.lists(st.sampled_from(ACTIONS), max_size=7))
def test_the_plan_ends_and_gives_1_to_do_item(actions):
    todo = FakeLists()
    state = todo.settle(wished())
    for action in actions:
        rows = todo.lists[A] + todo.lists[B]
        left = ()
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
                change = tr.unwish(state, "n5")
                state, left = change.state, change.dropped
        for gone in left:
            if gone.row["uid"]:
                state = with_link(state, gone.row, gone.row["uid"])
        state = todo.settle(state)
        rows = [r for r in todo.lists[A] + todo.lists[B] if r["status"] != "completed"]
        wish = state["items"]["n5"]["wishlist"]
        target = state["people"]["alex"]["wishlist_todo"]
        bought = state["local"]["todo"].get("n5", {}).get("bought", False)
        wanted = bool(wish and wish["buy"] and target and not bought)
        assert len(rows) == wanted
        assert set(state["local"]["todo"]) <= {"n5"}
