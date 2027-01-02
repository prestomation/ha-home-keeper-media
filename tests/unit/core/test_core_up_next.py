"""The changes of the to-do list "Up next" of a person."""

from __future__ import annotations

import pytest
from core_support import NOW, TODAY, check_events, context, small

from custom_components.home_keeper_media.core import up_next
from custom_components.home_keeper_media.core.wishlist import Titles


@pytest.mark.parametrize(
    ("caller", "is_admin", "is_own", "allowed"),
    [
        ("user", False, True, True),
        ("user", True, False, True),
        ("user", False, False, False),
        ("automation", False, False, True),
        # Such as Assist.
        ("unknown", False, False, True),
    ],
)
def test_who_may_change_a_list(caller, is_admin, is_own, allowed):
    may_change = up_next.may_change(caller, is_admin=is_admin, is_own=is_own)
    assert may_change is allowed


@pytest.mark.parametrize("title", ["Night Ferry", "night  FERRY!"])
def test_a_title_that_is_here_gets_the_status(title):
    state = small(context())
    change = up_next.add(state, Titles(), title, "alex", context("z"))
    assert change.state["items"] == state["items"]
    row = change.state["statuses"]["alex"]["n5"]
    assert (row["status"], row["updated_at"]) == ("want", NOW)
    assert [event.name for event in change.events] == ["status_changed"]
    check_events(change)


def test_a_new_title_is_a_new_item():
    state = small(context())
    change = up_next.add(state, Titles(), "Dusk", "alex", context("z"))
    assert change.state["items"]["z1"]["title"] == "Dusk"
    assert change.state["statuses"]["alex"]["z1"]["status"] == "want"
    assert [event.name for event in change.events] == ["item_added", "status_changed"]
    check_events(change)


def test_only_a_done_to_do_item_changes_the_status():
    state = small(context())
    state = up_next.add(state, Titles(), "Night Ferry", "alex", context()).state
    same = up_next.update(state, "n5", "alex", context(), is_done=False)
    assert (same.state, same.record, same.events) == (state, {}, ())
    change = up_next.update(state, "n5", "alex", context(), is_done=True)
    row = change.state["statuses"]["alex"]["n5"]
    assert (row["status"], row["finished"], row["times"]) == ("done", TODAY, 1)
