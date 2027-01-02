"""The calculated values and the rules of the document."""

from __future__ import annotations

import pytest
from core_support import context, small
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import models, rules
from custom_components.home_keeper_media.core import transitions as tr


def test_the_people_who_need_new_entities():
    shown = {"a": "Alex", "s": "Sam", "gone": "Kim"}
    now = {"a": "Alex", "s": "Samuel", "n": "Robin"}
    assert rules.new_names(shown, now) == {"s": "Samuel", "n": "Robin"}
    assert rules.new_names(now, now) == {}


def test_overdue():
    loan = models.blank_loan("2026-10-01") | {"due": "2026-10-04"}
    assert not rules.is_overdue(loan, "2026-10-04")
    assert rules.is_overdue(loan, "2026-10-05")
    assert not rules.is_overdue(loan | {"returned": "2026-10-05"}, "2026-10-06")
    assert not rules.is_overdue(loan | {"due": None}, "2026-10-06")


def test_days_left():
    loan = models.blank_loan("2026-10-01") | {"due": "2026-10-04"}
    for today, days in (("2026-10-01", 3), ("2026-10-04", 0), ("2026-11-04", -31)):
        assert rules.days_left(loan, today) == days
    assert rules.days_left(loan | {"returned": "2026-10-02"}, "2026-10-03") is None
    assert rules.days_left(loan | {"due": None}, "2026-10-03") is None


@given(due=st.dates(), today=st.dates())
def test_a_loan_is_overdue_if_no_day_is_left(due, today):
    loan = models.blank_loan("0001-01-01") | {"due": due.isoformat()}
    left = rules.days_left(loan, today.isoformat())
    assert (left < 0) == rules.is_overdue(loan, today.isoformat())


def test_copies_are_in_the_order_of_their_time():
    state = small(context())
    for key, now in (("b", "2026-01-02"), ("a", "2026-01-02"), ("c", "2026-01-01")):
        row = models.blank_copy(now) | {"id": key, "item_id": "n5"}
        state["copies"][key] = row
    state["copies"]["x"] = models.blank_copy("") | {"id": "x", "item_id": "z"}
    assert [c["id"] for c in rules.copies_of(state, "n5")] == ["c", "a", "b", "n6"]


def test_where_is_a_copy_with_no_shelf():
    state = small(context())
    state = tr.update_copy(state, "n6", {"shelf_id": None}).state
    assert rules.where_is(state, state["copies"]["n6"]) == ("none", None)


def test_item_key():
    item = models.blank_item("") | {"title": "Amélie!", "year": 2001}
    assert rules.item_key(item) == ("movie", "", "amelie", 2001)
    signs = models.blank_item("") | {"title": "!!!"}
    assert rules.item_key(signs) != rules.item_key(signs | {"title": "???"})


def test_next_order_counts_only_the_same_parent():
    rows = {"a": {"order": 4, "p": 1}, "b": {"order": 9, "p": 2}}
    assert rules.next_order(rows, "p", 1) == 5
    assert rules.next_order(rows, "p", 3) == 0
    assert rules.next_order(rows, None, None) == 10


BROKEN = {
    "rooms n1: the id is not the key": ("rooms", "n1", {"id": "x"}),
    "bookcases n2: no room_id": ("bookcases", "n2", {"room_id": "x"}),
    "shelves n4: no bookcase_id": ("shelves", "n4", {"bookcase_id": "x"}),
    "items n5: no title": ("items", "n5", {"title": ""}),
    "items n5: unknown kind": ("items", "n5", {"kind": "game"}),
    "items n5: no label": ("items", "n5", {"kind": "other"}),
    "copies n6: no shelf": ("copies", "n6", {"shelf_id": "x"}),
    "copies n6: a digital copy on a shelf": ("copies", "n6", {"format": "digital"}),
    "loans n7: no item": ("loans", "n7", {"item_id": "x"}),
    "loans n7: no copy": ("loans", "n7", {"copy_id": "x"}),
    "loans n7: due before the start": ("loans", "n7", {"due": "2020-01-01"}),
    "loans n7: returned before the start": ("loans", "n7", {"returned": "2020-01-01"}),
    "loans n7: a borrowed item with a copy": ("loans", "n7", {"direction": "in"}),
}


@pytest.fixture
def lent():
    ctx = context()
    return tr.lend(small(ctx), "n6", {"party": "P"}, ctx).state


@pytest.mark.parametrize("text", BROKEN)
def test_problems_names_a_broken_rule(lent, text):
    assert rules.problems(lent) == []
    section, key, values = BROKEN[text]
    lent[section][key] = lent[section][key] | values
    assert text in rules.problems(lent)


def test_problems_with_2_records(lent):
    lent["loans"]["n8"] = lent["loans"]["n7"] | {"id": "n8"}
    assert rules.problems(lent) == ["copies n6: 2 open loans"]
    lent["loans"]["n8"]["returned"] = "2026-10-05"
    assert rules.problems(lent) == []
    lent["statuses"] = {"alex": {"x": {}}}
    assert rules.problems(lent) == ["statuses alex: no item x"]
    lent["statuses"] = {}
    lent["copies"]["n6"] |= {"item_id": "x"}
    assert "copies n6: no item" in rules.problems(lent)
    lent["copies"]["n6"] |= {"item_id": "n5", "shelf_id": None, "format": "digital"}
    assert rules.problems(lent) == ["loans n7: a digital copy on loan"]
