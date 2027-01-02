"""The changes that a person makes with their to-do list "Up next"."""

from __future__ import annotations

from typing import Literal, assert_never

from . import transitions
from .models import State
from .transitions import Change, Context
from .wishlist import Titles


def may_change(
    caller: Literal["user", "automation", "unknown"], *, is_admin: bool, is_own: bool
) -> bool:
    """Whether a caller can change a list. *is_own* is True for the list of the user.

    An automation calls a service with no user. Assist calls no service, so nobody knows
    which user speaks, and each person can use it for each list.
    """
    match caller:
        case "user":
            return is_admin or is_own
        case "automation" | "unknown":
            return True
        case _:
            assert_never(caller)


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
