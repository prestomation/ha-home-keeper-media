"""Shared parts of the core tests: a context, strategies and a small document."""

from __future__ import annotations

import itertools
from datetime import date
from typing import Any

from hypothesis import settings
from hypothesis import strategies as st

from custom_components.home_keeper_media import api_surface
from custom_components.home_keeper_media.core import models
from custom_components.home_keeper_media.core import transitions as tr

NOW = "2026-10-04T10:00:00+00:00"
TODAY = "2026-10-04"


def examples(count: int) -> int:
    """The number of examples of a test, and more of them in the profile ``nightly``."""
    return max(count, count * settings.default.max_examples // 100)


def hex_context(now: str = NOW, today: str = TODAY) -> tr.Context:
    """A context with ids in the form that the integration uses."""
    numbers = itertools.count(1)
    return tr.Context(now, today, lambda: f"{next(numbers):032x}")


def context(prefix: str = "n", now: str = NOW, today: str = TODAY) -> tr.Context:
    """A context with the ids ``n1``, ``n2`` and so on."""
    numbers = itertools.count(1)
    return tr.Context(now, today, lambda: f"{prefix}{next(numbers)}")


_EVENTS = {event.name: set(event.fields) for event in api_surface.EVENTS}


def check_events(change: tr.Change) -> None:
    """Each event has the keys that ``api_surface.py`` promises."""
    for event in change.events:
        assert set(event.data) == _EVENTS[f"home_keeper_media_{event.name}"]


def small(ctx: tr.Context) -> dict[str, Any]:
    """1 room, 1 bookcase, 2 shelves, and 1 movie with 1 copy on the first shelf.

    The ids are ``n1`` to ``n6`` in this order.
    """
    state = models.empty_state()
    state = tr.add_place(state, "rooms", {"name": "Den"}, ctx).state
    case = {"room_id": "n1", "name": "Case"}
    state = tr.add_place(state, "bookcases", case, ctx).state
    for name in ("Top", "Low"):
        shelf = {"bookcase_id": "n2", "name": name}
        state = tr.add_place(state, "shelves", shelf, ctx).state
    state = tr.add_item(state, {"title": "Night Ferry"}, ctx).state
    return tr.add_copy(state, "n5", {"shelf_id": "n3"}, ctx).state


def todo_link(uid="u1", *, bought=False, entity_id="todo.alex") -> dict[str, Any]:
    """The link of an item to its to-do item."""
    return {"entity_id": entity_id, "uid": uid, "bought": bought}


_text = st.text(max_size=12).map(str.strip)
# The same name must come often, because places with 1 name are the hard case.
names = st.sampled_from(["A", "A", "a", "Á", "B", "Shelf 1", "!!!", "x" * 100])
words = st.text(min_size=1, max_size=8).filter(lambda s: bool(s.strip()))
dates = st.dates(date(1000, 1, 1), date(2200, 12, 31)).map(date.isoformat)
years = st.none() | st.integers(1000, 2200)
lists = st.lists(_text, max_size=3)
money = st.none() | st.integers(0, 10**9) | st.floats(0, 1e6)

movie_fields = st.fixed_dictionaries(
    {},
    optional={
        "original_title": _text,
        "runtime": st.none() | st.integers(1, 100_000),
        "directors": lists,
        "cast": lists,
    },
)
item_fields = st.fixed_dictionaries(
    {},
    optional={
        "title": words,
        "creators": lists,
        "year": years,
        "barcode": st.sampled_from(["", "4006381333931", "036000291452"]),
        "description": _text,
        "genres": lists,
        "tags": lists,
        "notes": _text,
        "refs": st.dictionaries(words, _text, max_size=2),
        "movie": movie_fields,
        "other": st.fixed_dictionaries({"label": words}),
    },
)
copy_fields = st.fixed_dictionaries(
    {},
    optional={
        "format": st.sampled_from(models.FORMATS),
        "edition": _text,
        "condition": st.none() | st.sampled_from(models.CONDITIONS),
        "acquired": st.none() | dates,
        "acquired_from": _text,
        "price": money,
        "value": money,
        "note": _text,
    },
)
loan_fields = st.fixed_dictionaries(
    {"party": words},
    optional={"started": dates, "due": st.none() | dates, "note": _text},
)
status_fields = st.fixed_dictionaries(
    {},
    optional={
        "status": st.none() | st.sampled_from(models.STATUSES),
        "rating": st.none() | st.integers(1, 5),
        "started": st.none() | dates,
        "finished": st.none() | dates,
        "times": st.integers(0, 1000),
        "private_notes": _text,
    },
)
