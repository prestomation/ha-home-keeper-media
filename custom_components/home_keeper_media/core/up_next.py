"""The changes that a person makes with their to-do list "Up next"."""

from __future__ import annotations

from . import transitions
from .models import State
from .transitions import Change, Context
from .wishlist import Titles


def may_change(*, is_admin: bool, caller: str | None, person_id: str) -> bool:
    """Whether the person *caller* can change the list of *person_id*."""
    return is_admin or caller == person_id


def add(
    state: State, titles: Titles, title: str, person_id: str, ctx: Context
) -> Change:
    """Give the status ``want`` to the item with this title, or to a new item."""
    found = titles.find(state, title)
    change = (
        Change(state, found, ())
        if found
        else transitions.add_item(state, {"title": title}, ctx)
    )
    want = {"status": "want"}
    return change.then(
        lambda new, item: transitions.set_status(new, item["id"], person_id, want, ctx)
    )


def update(
    state: State, item_id: str, person_id: str, ctx: Context, *, is_done: bool
) -> Change:
    """Set the status ``done`` when the to-do item is done.

    Home Assistant also sends an update for a new text. The title belongs to the item,
    so that update changes nothing.
    """
    if not is_done:
        return Change(state, {}, ())
    done = {"status": "done"}
    return transitions.set_status(state, item_id, person_id, done, ctx)
