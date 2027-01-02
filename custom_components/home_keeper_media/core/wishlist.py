"""Plan the to-do items for the things to buy.

A person can have a to-do list for their wishlist. A wishlist item with ``buy`` is on
that list as 1 to-do item. ``local.todo`` in the document has the link by item id::

    {"entity_id": the list, "uid": the to-do item or None, "bought": bool}

When an item leaves the wishlist, the same change moves its link to
``local.todo_remove`` as ``{"entity_id": ..., "uid": ...}``. The row stays there until
the to-do item is off the list. If the to-do item has no uid yet, the row has the
``"text"`` too, and the to-do item goes away when it comes.

``todo.add_item`` of Home Assistant gives no uid, so a new link has None until the next
plan finds the to-do item by its text. Until then, the link has the ``"text"`` too,
because the title of the item can change. A link without a uid never adds a second to-do
item, also if the list changed the text.

A call that fails, needs too long or is cancelled can still add the to-do item. So the
link has ``"is_late": True`` before the call and until its answer, and the next try
waits until the to-do item can be there.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

from . import rules
from .fields import fold
from .models import Record, State
from .transitions import (
    TODO_REMOVE,
    Change,
    Context,
    leave_list,
    remember,
    wish,
)

#: The to-do items of each list by its entity id. None is a list that did not answer.
Lists = dict[str, list[Record] | None]


Do = Literal["add", "again", "link", "leave", "drop", "gone", "keep"]


@dataclass(frozen=True)
class Step:
    """1 step for the caller.

    * ``add``: store :func:`is_late`, add ``text`` to the list, and store ``link``.
    * ``again``: the same, because an earlier ``add`` did not work.
    * ``link``: store ``link``, and forget the row ``left`` of ``local.todo_remove``.
    * ``leave``: forget the link, and remember to remove the to-do item ``uid``.
    * ``drop``: remove the to-do item ``uid``, if it is set, and forget the row ``key``
      of ``local.todo_remove``.
    * ``gone``: forget the row ``key``, because the list does not have the to-do item.
    * ``keep``: turn ``buy`` off, because the to-do item is gone.
    """

    do: Do
    key: str
    entity_id: str
    uid: str | None = None
    text: str = ""
    link: Record | None = None
    left: str = ""

    @property
    def adds(self) -> bool:
        """Whether the list gets a new to-do item."""
        return self.do in ("add", "again")

    @property
    def waits(self) -> bool:
        """Whether the to-do item must be missing for some time before this step.

        A list can load its items late, and it can need long for a new one.
        """
        return self.do in ("again", "gone", "keep")


def text_of(item: Record) -> str:
    """The text of an item on a to-do list: its title, with the year if it has one."""
    return f"{item['title']} ({item['year']})" if item["year"] else str(item["title"])


class Titles:
    """An index that finds an item by its text. It reads each title only 1 time."""

    def __init__(self) -> None:
        self._keys: dict[str, tuple[Record, tuple[str, str]]] = {}

    def update(self, state: State) -> None:
        """Read the titles of the new and the changed items."""
        old = self._keys
        keys = {}
        for item_id, item in state["items"].items():
            known = old.get(item_id)
            if known is None or known[0] is not item:
                known = item, (fold(item["title"]), fold(text_of(item)))
            keys[item_id] = known
        self._keys = keys

    def find(self, state: State, text: str) -> Record | None:
        """The item with this title or with this text on a to-do list."""
        self.update(state)
        key = fold(text)
        for item, texts in self._keys.values():
            if key and key in texts:
                return dict(item)
        return None


def _is_done(row: Record) -> bool:
    return row.get("status") == "completed"


def _target(state: State, item: Record) -> Any:
    """The list where the item must be, or None."""
    entry = item["wishlist"]
    if not entry or not entry["buy"]:
        return None
    return rules.settings_of(state, entry["person_id"])["wishlist_todo"]


def _targets(state: State) -> dict[str, str]:
    """The list of each item that must be on one."""
    return {
        key: target
        for key, item in state["items"].items()
        if (target := _target(state, item))
    }


def lists_to_fill(state: State, people: Collection[str]) -> set[str]:
    """The lists of these people that must have an item which is not bought yet."""
    links = state["local"].get("todo", {})
    return {
        target
        for key, target in _targets(state).items()
        if state["items"][key]["wishlist"]["person_id"] in people
        and not (key in links and links[key]["bought"])
    }


def lists_to_read(state: State) -> list[str]:
    """The lists that :func:`plan` needs."""
    local = state["local"]
    rows = (*local.get("todo", {}).values(), *local.get(TODO_REMOVE, {}).values())
    return sorted({row["entity_id"] for row in rows} | {*_targets(state).values()})


def plan(state: State, lists: Lists) -> list[Step]:
    """The steps that make the lists fit the wishlist.

    A list that did not answer gets no step. A to-do item that is done stays as it is.
    """
    links = state["local"].get("todo", {})
    targets = _targets(state)
    leaving = state["local"].get(TODO_REMOVE, {})
    used = {
        (row["entity_id"], row["uid"]) for row in (*links.values(), *leaving.values())
    }
    unseen = {key: row for key, row in leaving.items() if row.get("text")}
    steps: list[Step] = []
    do: Do
    for key, left in sorted(leaving.items()):
        rows = lists.get(left["entity_id"])
        if rows is not None and not left.get("text"):
            row = _find_uid(rows, left["uid"])
            uid = None if row and _is_done(row) else left["uid"]
            do = "drop" if row else "gone"
            steps.append(Step(do, key, left["entity_id"], uid))

    def order(key: str) -> tuple[bool, bool, str]:
        """A new to-do item is for the link that surely has one, then for a late one."""
        link = links.get(key)
        return link is None, bool(link and link.get("is_late")), key

    for key in sorted({*links, *targets}, key=order):
        link, target = links.get(key), targets.get(key)
        entity_id: str = link["entity_id"] if link else targets[key]
        rows = lists.get(entity_id)
        if link and link["bought"] and target:
            continue
        if rows is None:
            if link and target not in (None, entity_id):
                # The person has another list now, and the old one can be gone for good.
                steps.append(Step("leave", key, entity_id, link["uid"]))
            continue
        uid = link["uid"] if link else None
        if uid is None and key in state["items"]:
            # A link of an earlier version has no text.
            text = (link or {}).get("text") or text_of(state["items"][key])
            uid = _find_text(rows, text, entity_id, used)
        row = _find_uid(rows, uid)
        if target != entity_id:
            steps.append(Step("leave", key, entity_id, uid))
        elif row:
            new = {"entity_id": entity_id, "uid": uid, "bought": _is_done(row)}
            if new != link:
                steps.append(Step("link", key, entity_id, link=new))
        elif link is None or link.get("is_late"):
            new = {"entity_id": entity_id, "uid": None, "bought": False, "text": text}
            if link is None and (coming := _find_row(unseen, entity_id, text)):
                # Its to-do item is on its way, from before the item left.
                new = unseen.pop(coming) | {"bought": False, "is_late": True}
                steps.append(Step("link", key, entity_id, link=new, left=coming))
                continue
            do = "again" if link else "add"
            steps.append(Step(do, key, entity_id, text=text, link=new))
        elif link["uid"]:
            steps.append(Step("keep", key, entity_id))
    for key, left in sorted(unseen.items()):
        entity_id = left["entity_id"]
        if (rows := lists.get(entity_id)) is not None:
            uid = _find_text(rows, left["text"], entity_id, used)
            steps.append(Step("drop" if uid else "gone", key, entity_id, uid))
    return steps


def _reason(step: Step, state: State) -> tuple[Any, Any]:
    """What a step of a plan depends on."""
    if step.do in ("drop", "gone"):
        return state["local"].get(TODO_REMOVE, {}).get(step.key), None
    item = state["items"].get(step.key)
    if step.left and step.left not in state["local"].get(TODO_REMOVE, {}):
        return None, None
    return state["local"].get("todo", {}).get(step.key), item and _target(state, item)


def is_due(step: Step, planned: State, state: State) -> bool:
    """Whether *step* of a plan for the document *planned* still fits.

    The user can change the wishlist during a call. That change asks for the next pass.
    """
    return _reason(step, planned) == _reason(step, state)


def is_late(step: Step, state: State, _ctx: Context) -> Change:
    """Store that the to-do item of an ``add`` can still come."""
    return remember(state, "todo", step.key, (step.link or {}) | {"is_late": True})


def no_add(step: Step, state: State, _ctx: Context) -> Change:
    """Take back :func:`is_late`, because the first call for the item is not made."""
    if step.do == "again":
        # The to-do item of an earlier call can still come.
        return Change(state, {}, ())
    if state["local"].get("todo", {}).get(step.key, {}).get("is_late"):
        return remember(state, "todo", step.key, None)
    rows = state["local"].get(TODO_REMOVE, {})
    key = _find_row(rows, step.entity_id, step.text)
    return remember(state, TODO_REMOVE, key, None) if key else Change(state, {}, ())


def can_add(step: Step, state: State) -> bool:
    """Whether the document still wants the to-do item after :func:`is_late`."""
    item = state["items"].get(step.key)
    is_wanted = item is not None and _target(state, item) == step.entity_id
    return is_wanted and step.key in state["local"].get("todo", {})


def done(step: Step, planned: State, state: State, ctx: Context) -> Change:
    """The change of the document after the to-do list has its part of *step*."""
    if step.adds:
        # If the item left during the call, its link is in ``local.todo_remove`` now.
        link = state["local"].get("todo", {}).get(step.key)
        sure = link and {k: v for k, v in link.items() if k != "is_late"}
        return remember(state, "todo", step.key, sure)
    if not is_due(step, planned, state):
        return Change(state, {}, ())
    match step.do:
        case "leave":
            return leave_list(state, step.key, step.uid)
        case "drop" | "gone":
            return remember(state, TODO_REMOVE, step.key, None)
        case "keep":
            person = state["items"][step.key]["wishlist"]["person_id"]
            change = remember(state, "todo", step.key, None)
            return change.then(lambda new, _: wish(new, step.key, person, ctx))
    change = remember(state, "todo", step.key, step.link)
    return change.then(lambda new, _: remember(new, TODO_REMOVE, step.left, None))


def _find_row(rows: Record, entity_id: str, text: str) -> str | None:
    """The key of a row of ``local.todo_remove`` for a to-do item on its way."""
    for key, row in sorted(rows.items()):
        same = row["entity_id"] == entity_id and row.get("text")
        if same and fold(same) == fold(text):
            return str(key)
    return None


def _find_uid(rows: list[Record], uid: Any) -> Record | None:
    return next((row for row in rows if uid and row.get("uid") == uid), None)


def _find_text(
    rows: list[Record], text: str, entity_id: str, used: set[tuple[str, Any]]
) -> Any:
    """The open to-do item with this text that no other link has. It is *used* then.

    A done one can be from long ago, so it says nothing about this item.
    """
    for row in rows:
        if (
            row.get("uid")
            and not _is_done(row)
            and fold(row.get("summary")) == fold(text)
            and (entity_id, row["uid"]) not in used
        ):
            used.add((entity_id, row["uid"]))
            return row["uid"]
    return None
