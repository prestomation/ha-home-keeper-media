"""Plan the to-do items for the things to buy.

A person can have a to-do list for their wishlist. A wishlist item with ``buy`` is on
that list as 1 to-do item. ``local.todo`` in the document has the link by item id::

    {"entity_id": the list, "uid": the to-do item or None, "bought": bool}

The to-do item of an item that left the wishlist has its link under its uid, until it is
off the list.

``todo.add_item`` of Home Assistant gives no uid, so a new link has None until the next
plan finds the to-do item by its text. A link without a uid never adds a second to-do
item, also if the list changed the text.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from . import rules
from .fields import fold
from .models import Record, State

#: The to-do items of each list by its entity id. None is a list that did not answer.
Lists = dict[str, list[Record] | None]


@dataclass(frozen=True)
class Step:
    """1 step for the caller.

    * ``add``: add ``text`` to the list, and store ``link``.
    * ``link``: store ``link``.
    * ``remove``: remove the to-do item ``uid``, if it is set, and forget the link.
    * ``keep``: turn ``buy`` off, because the user deleted the to-do item.
    """

    do: Literal["add", "link", "remove", "keep"]
    item_id: str
    entity_id: str
    uid: str | None = None
    text: str = ""
    link: Record | None = None


def text_of(item: Record) -> str:
    """The text of an item on a to-do list: its title, with the year if it has one."""
    return f"{item['title']} ({item['year']})" if item["year"] else str(item["title"])


def find_item(state: State, text: str) -> Record | None:
    """The item with this title or with this text on a to-do list."""
    key = fold(text)
    for item in state["items"].values():
        if key and key in (fold(item["title"]), fold(text_of(item))):
            return dict(item)
    return None


def _is_done(row: Record) -> bool:
    return row.get("status") == "completed"


def _target(state: State, item: Record) -> Any:
    """The list where the item must be, or None."""
    wish = item["wishlist"]
    if not wish or not wish["buy"]:
        return None
    return rules.settings_of(state, wish["person_id"])["wishlist_todo"]


def _targets(state: State) -> dict[str, str]:
    """The list of each item that must be on one."""
    return {
        key: target
        for key, item in state["items"].items()
        if (target := _target(state, item))
    }


def lists_to_read(state: State) -> list[str]:
    """The lists that :func:`plan` needs."""
    links = state["local"].get("todo", {}).values()
    return sorted({link["entity_id"] for link in links} | {*_targets(state).values()})


def plan(state: State, lists: Lists) -> list[Step]:
    """The steps that make the lists fit the wishlist.

    A list that did not answer gets no step. A to-do item that is done stays as it is.
    """
    links = state["local"].get("todo", {})
    targets = _targets(state)
    used = {(link["entity_id"], link["uid"]) for link in links.values()}
    steps: list[Step] = []
    for key in sorted({*links, *targets}):
        link, target = links.get(key), targets.get(key)
        entity_id: str = link["entity_id"] if link else targets[key]
        rows = lists.get(entity_id)
        if link and link["bought"] and target:
            continue
        if rows is None:
            if link and target not in (None, entity_id):
                # The person has another list now, and the old one can be gone for good.
                steps.append(Step("remove", key, entity_id))
            continue
        uid = link["uid"] if link else None
        if uid is None and key in state["items"]:
            text = text_of(state["items"][key])
            uid = _find_text(rows, text, entity_id, used)
            if uid:
                used.add((entity_id, uid))
        row = next((r for r in rows if uid and r.get("uid") == uid), None)
        if target != entity_id:
            still_open = uid if row and not _is_done(row) else None
            steps.append(Step("remove", key, entity_id, still_open))
        elif row:
            new = {"entity_id": entity_id, "uid": uid, "bought": _is_done(row)}
            if new != link:
                steps.append(Step("link", key, entity_id, link=new))
        elif link is None:
            new = {"entity_id": entity_id, "uid": None, "bought": False}
            steps.append(Step("add", key, entity_id, text=text, link=new))
        elif link["uid"]:
            steps.append(Step("keep", key, entity_id))
    return steps


def _find_text(
    rows: list[Record], text: str, entity_id: str, used: set[tuple[str, Any]]
) -> Any:
    """The to-do item with this text that no other link has. An open one comes first."""
    found = [
        row
        for row in rows
        if row.get("uid")
        and fold(row.get("summary")) == fold(text)
        and (entity_id, row["uid"]) not in used
    ]
    return min(found, key=_is_done)["uid"] if found else None
