"""Each change of the document, as a pure function.

A transition gets the document and returns a :class:`Change` with a new document. It
never changes its arguments, and it raises :class:`~.fields.MediaError` before any
change. The caller gives the time and the ids in a :class:`Context`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import marks, rules
from .fields import (
    MAX_SHORT,
    MAX_TIMES,
    MediaError,
    boolean,
    choice,
    iso_date,
    text,
)
from .models import (
    COPY_FIELDS,
    FORMAT_DIGITAL,
    KIND_OTHER,
    KINDS,
    LOAN_FIELDS,
    PARENTS,
    PERSON_FIELDS,
    PLACE_FIELDS,
    SIDES,
    STATUS_FIELDS,
    Record,
    State,
    blank_copy,
    blank_item,
    blank_kind,
    blank_loan,
    blank_photo,
    blank_place,
    blank_status,
    check_fields,
    check_input,
    check_item,
    check_loan_format,
)

#: The word for 1 record of a section, in the event names and the error keys.
NOUNS = {
    "rooms": "room",
    "bookcases": "bookcase",
    "shelves": "shelf",
    "items": "item",
    "copies": "copy",
    "loans": "loan",
}

#: The purpose in ``local`` of the to-do items that must go from their lists.
TODO_REMOVE = "todo_remove"


def todo_key(entity_id: str, uid: str) -> str:
    """The key of a to-do item. 2 lists can use the same uid."""
    return f"{entity_id} {uid}"


def with_leaving(rows: Record, row: Record) -> Record:
    """The rows of :data:`TODO_REMOVE` and 1 more *row*.

    A to-do item that no read found has no uid. 2 such rows can have the same text, so
    each key has a number.
    """
    names = [row["uid"]] if row["uid"] else (f"?{n}" for n in range(len(rows) + 1))
    keys = [todo_key(row["entity_id"], name) for name in names]
    return rows | {next((key for key in keys if key not in rows), keys[0]): row}


@dataclass(frozen=True)
class Context:
    """The time, the date at home, and a source of new ids (32 hexadecimal digits)."""

    now: str
    today: str
    new_id: Callable[[], str]


@dataclass(frozen=True)
class Event:
    """1 change, for the event bus. ``data`` has the ids and the changed fields."""

    name: str
    data: Record


@dataclass(frozen=True)
class Change:
    """The result of a transition.

    Each change of the document has an event, except a change of ``local``.
    """

    state: State
    record: Record
    events: tuple[Event, ...]

    def then(self, step: Callable[[State, Record], Change]) -> Change:
        """Do *step* on the new document and its record, as 1 change.

        The result has the record of *step*. If *step* raises, nothing changed.
        """
        after = step(self.state, self.record)
        return Change(after.state, after.record, self.events + after.events)


class Draft:
    """A new document that shares each untouched section with the old one."""

    def __init__(self, state: State) -> None:
        self.state = dict(state)
        self._base = state
        self.events: list[Event] = []

    def section(self, name: str) -> dict[str, Any]:
        """A section that the transition can write."""
        if self.state[name] is self._base[name]:
            self.state[name] = dict(self._base[name])
        section: dict[str, Any] = self.state[name]
        return section

    def put(self, name: str, record: Record) -> None:
        """Store a record under its id."""
        self.section(name)[record["id"]] = record

    def fire(self, name: str, **data: Any) -> None:
        """Add an event."""
        self.events.append(Event(name, data))

    def drop_local(self, purpose: str, record_id: str) -> None:
        """Forget what only this installation knows about a record."""
        rows = self.state["local"].get(purpose, {})
        if record_id in rows:
            kept = {key: row for key, row in rows.items() if key != record_id}
            self.section("local")[purpose] = kept

    def follow_task(self, old: Record, loan: Record) -> None:
        """Change the link to the task after a change of a loan, see ``loan_tasks.py``.

        A loan that opens again can have an open task, and its link then has no date.
        The user can have refused a task only for the time before. A loan that wants no
        task now can have one without a link.
        """
        rows = self.state["local"].get("tasks", {})
        link = new = rows.get(loan["id"])
        if rules.is_open(loan) and not rules.is_open(old):
            new = link | {"due": None} if link and not rules.is_refused(link) else None
        elif rules.wants_task(old) and not rules.wants_task(loan) and link is None:
            new = {"due": old["due"]}
        if new != link:
            self.drop_local("tasks", loan["id"])
            if new:
                rows = self.state["local"].get("tasks", {})
                self.section("local")["tasks"] = rows | {loan["id"]: new}

    def leave_list(self, item_id: str) -> None:
        """Forget the to-do item of an item, and remember to remove it from its list.

        It can still be on its way to the list. Its row then has the text.
        """
        link = self.state["local"].get("todo", {}).get(item_id)
        self.drop_local("todo", item_id)
        if link and not link["bought"] and (link["uid"] or link.get("text")):
            names = (
                ("entity_id", "uid") if link["uid"] else ("entity_id", "uid", "text")
            )
            rows = self.state["local"].get(TODO_REMOVE, {})
            row = {name: link[name] for name in names}
            self.section("local")[TODO_REMOVE] = with_leaving(rows, row)

    def done(self, record: Record) -> Change:
        """The result with a copy of *record*."""
        return Change(self.state, dict(record), tuple(self.events))


def get(state: State, section: str, record_id: Any) -> Record:
    """A record, or an error that names what is missing."""
    records: dict[str, Record] = state[section]
    if not isinstance(record_id, str) or record_id not in records:
        raise MediaError(f"{NOUNS[section]}_not_found", id=record_id)
    return records[record_id]


def _merge(record: Record, values: Record) -> tuple[Record, list[str]]:
    changed = [name for name, value in values.items() if record.get(name) != value]
    return record | values, changed


def remember(state: State, purpose: str, record_id: str, row: Any) -> Change:
    """Store what only this installation knows about a record. None forgets it.

    This fires no event, because no data of the home changes.
    """
    rows = dict(state["local"].get(purpose, {}))
    old = rows.pop(record_id, None)
    if row is not None:
        rows[record_id] = row
    draft = Draft(state)
    if row != old:
        draft.section("local")[purpose] = rows
    return draft.done({})


def leave_list(state: State, item_id: str, uid: str | None) -> Change:
    """Forget the to-do item *uid* of an item, and remember to remove it from its list.

    The caller can know the uid before the link has it. This fires no event.
    """
    draft = Draft(state)
    link = state["local"]["todo"][item_id] | {"uid": uid}
    draft.section("local")["todo"] = state["local"]["todo"] | {item_id: link}
    draft.leave_list(item_id)
    return draft.done({})


# ── Places ───────────────────────────────────────────────────────────────────


def _check_own_places(state: State) -> None:
    if state["shelf_owner"] is not None:
        raise MediaError("places_shared")


def add_place(state: State, section: str, data: Record, ctx: Context) -> Change:
    """Add a room, a bookcase or a shelf."""
    _check_own_places(state)
    record = blank_place(section)
    checks = PLACE_FIELDS[section]
    field, parent = PARENTS.get(section, (None, ""))
    required = {"name": None} | ({field: None} if field else {})
    record |= check_fields(checks, required | data)
    if field:
        get(state, parent, record[field])
    if "order" not in data:
        siblings = record[field] if field else None
        record["order"] = rules.next_order(state[section], field, siblings)
    draft = Draft(state)
    record["id"] = ctx.new_id()
    draft.put(section, record)
    draft.fire(f"{NOUNS[section]}_added", id=record["id"])
    return draft.done(record)


def update_place(state: State, section: str, record_id: str, data: Record) -> Change:
    """Change a room, a bookcase or a shelf. A new parent moves it."""
    _check_own_places(state)
    values = check_fields(PLACE_FIELDS[section], data)
    record, changed = _merge(get(state, section, record_id), values)
    if section in PARENTS:
        field, parent = PARENTS[section]
        get(state, parent, record[field])
    draft = Draft(state)
    if changed:
        draft.put(section, record)
        draft.fire(f"{NOUNS[section]}_updated", id=record_id, changed=changed)
    return draft.done(record)


def remove_place(draft: Draft, section: str, record_id: str) -> None:
    """Remove a place with its children. A copy on a removed shelf has no shelf then."""
    for child, (field, parent) in PARENTS.items():
        if parent == section:
            rows = draft.state[child].items()
            for key in [key for key, row in rows if row[field] == record_id]:
                remove_place(draft, child, key)
    if section == "shelves":
        for copy in list(draft.state["copies"].values()):
            if copy["shelf_id"] == record_id:
                draft.put("copies", copy | {"shelf_id": None})
                draft.fire("copy_moved", id=copy["id"], item_id=copy["item_id"])
    del draft.section(section)[record_id]
    draft.fire(f"{NOUNS[section]}_removed", id=record_id)


def delete_place(
    state: State, section: str, record_id: str, *, force: bool = False
) -> Change:
    """Delete a place. A place that is not empty needs *force*."""
    _check_own_places(state)
    record = get(state, section, record_id)
    count = len(rules.children(state, section, record_id))
    if section == "shelves":
        count = rules.shelf_counts(state).get(record_id, 0)
    if count and not force:
        raise MediaError(f"{NOUNS[section]}_not_empty", count=count)
    draft = Draft(state)
    remove_place(draft, section, record_id)
    return draft.done(record)


# ── Items ────────────────────────────────────────────────────────────────────


def _with_item_data(item: Record, data: Record) -> Record:
    kind, general, sections = check_item(data)
    out = item | general | {"kind": kind or item["kind"]}
    kinds = dict(item["kinds"])
    for name, values in sections.items():
        kinds[name] = (kinds.get(name) or blank_kind(name)) | values
    out["kinds"] = kinds
    if out["kind"] == KIND_OTHER and not rules.label_of(out):
        raise MediaError("field_required", field="other.label")
    marks.check_new_ids(item["refs"], out)
    return out


def add_item(state: State, data: Record, ctx: Context) -> Change:
    """Add an item. Without a kind it is a movie."""
    item = _with_item_data(blank_item(ctx.now), {"title": None} | data)
    item["id"] = ctx.new_id()
    draft = Draft(state)
    draft.put("items", item)
    draft.fire("item_added", id=item["id"], kind=item["kind"])
    return draft.done(item)


def update_item(state: State, item_id: str, data: Record, ctx: Context) -> Change:
    """Change an item. A new kind keeps the fields of the old kind in the document.

    The link belongs to the old kind. So a new kind also does what
    :func:`~.content.unlink_item` does, and what the user typed stays.
    """
    old = get(state, "items", item_id)
    typed = item = _with_item_data(old, data)
    draft = Draft(state)
    gone = []
    if item["kind"] != old["kind"]:
        row = marks.touched(state, old, item) or marks.row_of(state, item_id)
        item = marks.unlinked(item, row, data.get("refs") or ())
        typed = typed | {"refs": item["refs"]}
        gone = [marks.POSTER] if marks.sees_poster_go(old, row) else []
        draft.drop_local(marks.LOCAL, item_id)
    item, changed = _merge(old, item)
    if changed:
        item["updated_at"] = ctx.now
        if item["read"]:
            item["read"] = _typed(item["read"], old, typed)
        draft.put("items", item)
        if new := marks.touched(draft.state, old, typed):
            rows = draft.state["local"].get(marks.LOCAL, {})
            draft.section("local")[marks.LOCAL] = rows | {item_id: new}
        draft.fire(
            "item_updated", id=item_id, kind=item["kind"], changed=changed + gone
        )
    return draft.done(item)


def _typed(read: Record, old: Record, new: Record) -> Record:
    """Mark the fields that the user typed, so a new reading does not replace them."""
    before, after = rules.scan_values(old), rules.scan_values(new)
    typed = {name for name, value in after.items() if value != before[name]}
    return read | {"by_hand": sorted(typed | set(read["by_hand"]))}


def delete_item(state: State, item_id: str) -> Change:
    """Delete an item with its copies, its loans and the status of each person."""
    item = get(state, "items", item_id)
    draft = Draft(state)
    for loan in list(state["loans"].values()):
        if loan["item_id"] == item_id:
            _remove_loan(draft, loan)
    for copy in rules.copies_of(state, item_id):
        _remove_copy(draft, copy)
    for person, rows in state["statuses"].items():
        if item_id in rows:
            _put_rows(draft, person, {k: v for k, v in rows.items() if k != item_id})
    del draft.section("items")[item_id]
    draft.leave_list(item_id)
    draft.drop_local(marks.LOCAL, item_id)
    draft.fire("item_removed", id=item_id, kind=item["kind"])
    return draft.done(item)


def new_photo(
    file: str, ctx: Context, *, side: str = "cover", seen: str = ""
) -> Record:
    """The record of a photo. ``seen`` is the text that the phone read on it."""
    return blank_photo() | {
        "id": ctx.new_id(),
        "file": text(file, "file", MAX_SHORT, required=True),
        "side": choice(side, "side", SIDES),
        "text": seen,
        "added_at": ctx.now,
    }


def add_photo(
    state: State, item_id: str, file: str, ctx: Context, *, side: str = "cover"
) -> Change:
    """Add a photo, such as the picture of a cover from a scan."""
    item = get(state, "items", item_id)
    photo = new_photo(file, ctx, side=side)
    return set_photos(state, item, [*item["photos"], photo], ctx)


def remove_photo(state: State, item_id: str, photo_id: str, ctx: Context) -> Change:
    """Remove a photo from an item. The caller deletes the file."""
    item = get(state, "items", item_id)
    photos = [photo for photo in item["photos"] if photo["id"] != photo_id]
    if len(photos) == len(item["photos"]):
        raise MediaError("photo_not_found", id=photo_id)
    return set_photos(state, item, photos, ctx)


def set_photos(
    state: State, item: Record, photos: list[Record], ctx: Context
) -> Change:
    """Replace the photos of an item."""
    draft = Draft(state)
    record = item | {"photos": photos, "updated_at": ctx.now}
    draft.put("items", record)
    draft.fire("item_updated", id=item["id"], kind=item["kind"], changed=["photos"])
    return draft.done(record)


# ── Copies ───────────────────────────────────────────────────────────────────


def check_copy(state: State, copy: Record) -> None:
    """Refuse a copy that does not fit its shelf or its loan. A new one has no id."""
    if copy["shelf_id"] is not None:
        get(state, "shelves", copy["shelf_id"])
        if copy["format"] == FORMAT_DIGITAL:
            raise MediaError("digital_no_shelf")
    if (
        copy["format"] == FORMAT_DIGITAL
        and "id" in copy
        and rules.open_loan(state, copy["id"])
    ):
        raise MediaError("digital_no_loan")


def add_copy(
    state: State,
    item_id: str,
    data: Record,
    ctx: Context,
    *,
    off_wishlist: bool = False,
) -> Change:
    """Add a copy. The first copy of an item takes it off the wishlist.

    With *off_wishlist*, a later copy does that too.
    """
    item = get(state, "items", item_id)
    copy = blank_copy(ctx.now) | {"item_id": item_id}
    copy["format"] = KINDS[item["kind"]].formats[0]
    copy |= check_input(COPY_FIELDS, data)
    check_copy(state, copy)
    copy["id"] = ctx.new_id()
    draft = Draft(state)
    if item["wishlist"] and (off_wishlist or not rules.copies_of(state, item_id)):
        clear_wishlist(draft, item)
    draft.put("copies", copy)
    draft.fire("copy_added", id=copy["id"], item_id=item_id)
    return draft.done(copy)


def update_copy(state: State, copy_id: str, data: Record) -> Change:
    """Change a copy. A new ``shelf_id`` moves it. A digital copy leaves its shelf."""
    old = get(state, "copies", copy_id)
    values = check_input(COPY_FIELDS, data)
    if values.get("format") == FORMAT_DIGITAL:
        values.setdefault("shelf_id", None)
    copy, changed = _merge(old, values)
    check_copy(state, copy)
    draft = Draft(state)
    if changed:
        draft.put("copies", copy)
        ids = {"id": copy_id, "item_id": copy["item_id"]}
        if "shelf_id" in changed:
            draft.fire("copy_moved", **ids)
        if rest := [name for name in changed if name != "shelf_id"]:
            draft.fire("copy_updated", **ids, changed=rest)
    return draft.done(copy)


def _remove_copy(draft: Draft, copy: Record) -> None:
    del draft.section("copies")[copy["id"]]
    draft.fire("copy_removed", id=copy["id"], item_id=copy["item_id"])


def delete_copy(state: State, copy_id: str) -> Change:
    """Delete a copy with its loans."""
    copy = get(state, "copies", copy_id)
    draft = Draft(state)
    for loan in list(state["loans"].values()):
        if loan["copy_id"] == copy_id:
            _remove_loan(draft, loan)
    _remove_copy(draft, copy)
    return draft.done(copy)


# ── Loans ────────────────────────────────────────────────────────────────────


def check_loan(loan: Record) -> None:
    """Refuse a loan that ends or is due before its start."""
    if loan["due"] is not None and loan["due"] < loan["started"]:
        raise MediaError("due_before_start")
    if loan["returned"] is not None and loan["returned"] < loan["started"]:
        raise MediaError("returned_before_start")


def _start_loan(state: State, base: Record, data: Record, ctx: Context) -> Change:
    loan = blank_loan(ctx.today) | base
    loan |= check_input(LOAN_FIELDS, {"party": None} | data)
    loan["started"] = loan["started"] or ctx.today
    check_loan(loan)
    check_loan_format(get(state, "items", loan["item_id"])["kind"], loan["format"])
    loan["id"] = ctx.new_id()
    draft = Draft(state)
    draft.put("loans", loan)
    draft.fire("loan_started", **_loan_ids(loan))
    return draft.done(loan)


def _loan_ids(loan: Record) -> Record:
    return {name: loan[name] for name in ("id", "item_id", "copy_id", "direction")}


def check_free(state: State, copy: Record) -> None:
    """Refuse a loan of a copy that cannot go out."""
    if copy["format"] == FORMAT_DIGITAL:
        raise MediaError("digital_no_loan")
    if rules.open_loan(state, copy["id"]):
        raise MediaError("copy_already_lent")


def lend(state: State, copy_id: str, data: Record, ctx: Context) -> Change:
    """Lend a copy to *party*. The copy keeps its shelf for the return."""
    copy = get(state, "copies", copy_id)
    check_free(state, copy)
    base = {"direction": "out", "copy_id": copy_id, "item_id": copy["item_id"]}
    return _start_loan(state, base, data, ctx)


def borrow(
    state: State, item_id: str, person_id: str, data: Record, ctx: Context
) -> Change:
    """Record an item that *person_id* borrowed from *party*."""
    get(state, "items", item_id)
    person = text(person_id, "person_id", MAX_SHORT, required=True)
    base = {"direction": "in", "item_id": item_id, "person_id": person}
    return _start_loan(state, base, data, ctx)


def update_loan(state: State, loan_id: str, data: Record) -> Change:
    """Change the party, the dates or the note of a loan.

    A date for ``returned`` ends the loan, and None opens it again.
    """
    old = get(state, "loans", loan_id)
    values = check_input(LOAN_FIELDS | {"returned": iso_date}, data)
    if "started" in values and values["started"] is None:
        raise MediaError("field_required", field="started")
    loan, changed = _merge(old, values)
    check_loan(loan)
    if "format" in changed:
        check_loan_format(state["items"][loan["item_id"]]["kind"], loan["format"])
    draft = Draft(state)
    opens = rules.is_open(loan) and not rules.is_open(old)
    if opens and loan["copy_id"] is not None:
        check_free(state, get(state, "copies", loan["copy_id"]))
    if changed:
        draft.put("loans", loan)
        draft.follow_task(old, loan)
        if rules.is_open(old) and not rules.is_open(loan):
            changed.remove("returned")
            draft.fire("loan_returned", **_loan_ids(loan))
    if changed:
        draft.fire("loan_updated", **_loan_ids(loan), changed=changed)
    return draft.done(loan)


def return_loan(
    state: State, loan_id: str, ctx: Context, *, returned: Any = None
) -> Change:
    """End a loan. Without a date it ends today, or at its start if that is later."""
    old = get(state, "loans", loan_id)
    if not rules.is_open(old):
        raise MediaError("loan_already_returned")
    typed = check_input({"returned": iso_date}, {"returned": returned})["returned"]
    when = typed or max(ctx.today, old["started"])
    loan = old | {"returned": when}
    check_loan(loan)
    draft = Draft(state)
    draft.put("loans", loan)
    draft.follow_task(old, loan)
    draft.fire("loan_returned", **_loan_ids(loan))
    return draft.done(loan)


def _remove_loan(draft: Draft, loan: Record) -> None:
    del draft.section("loans")[loan["id"]]
    draft.drop_local("tasks", loan["id"])
    draft.fire("loan_removed", **_loan_ids(loan))


def delete_loan(state: State, loan_id: str) -> Change:
    """Delete a loan from the history."""
    loan = get(state, "loans", loan_id)
    draft = Draft(state)
    _remove_loan(draft, loan)
    return draft.done(loan)


# ── Status ───────────────────────────────────────────────────────────────────


def _put_rows(draft: Draft, person_id: str, rows: dict[str, Record]) -> None:
    if rows:
        draft.section("statuses")[person_id] = rows
    else:
        draft.section("statuses").pop(person_id, None)


def set_status(
    state: State, item_id: str, person_id: str, data: Record, ctx: Context
) -> Change:
    """Set the status, the rating, the dates or the notes of a person for an item.

    The change to ``done`` sets ``finished`` to today and adds 1 to ``times``. The
    change to ``started`` sets ``started`` to today. A field in *data* wins.
    """
    get(state, "items", item_id)
    person = text(person_id, "person_id", MAX_SHORT, required=True)
    values = check_input(STATUS_FIELDS, data)
    rows = state["statuses"].get(person, {})
    old = rows.get(item_id)
    base = old or blank_status(ctx.now)
    before = old["status"] if old else None
    status = values.get("status", base["status"])
    if status != before and status == "done":
        values = {
            "finished": ctx.today,
            "times": min(base["times"] + 1, MAX_TIMES),
        } | values
    if status != before and status == "started":
        values = {"started": ctx.today} | values
    row, changed = _merge(base, values)
    if old is None and "status" not in changed:
        changed = ["status", *changed]
    draft = Draft(state)
    if changed:
        row["updated_at"] = ctx.now
        _put_rows(draft, person, rows | {item_id: row})
        draft.fire("status_changed", item_id=item_id, person_id=person, changed=changed)
    return draft.done(row)


def clear_status(state: State, item_id: str, person_id: str) -> Change:
    """Remove the status row of a person for an item."""
    rows = state["statuses"].get(person_id, {})
    if item_id not in rows:
        raise MediaError("status_not_found")
    draft = Draft(state)
    _put_rows(draft, person_id, {k: v for k, v in rows.items() if k != item_id})
    draft.fire(
        "status_changed", item_id=item_id, person_id=person_id, changed=["status"]
    )
    return draft.done(rows[item_id])


def unwant(state: State, item_ids: list[str], person_id: str, ctx: Context) -> Change:
    """Take the status ``want`` from each of these items.

    An item that the person finished before is ``done`` again. The rating, the dates and
    the notes stay. A row that has none of them goes away.
    """
    rows = dict(state["statuses"].get(person_id, {}))
    draft = Draft(state)
    for item_id in item_ids:
        row = rows.get(item_id)
        if row is None or row["status"] != "want":
            continue
        blank = blank_status("")
        if any(row[name] != blank[name] for name in STATUS_FIELDS):
            status = "done" if row["times"] else None
            rows[item_id] = row | {"status": status, "updated_at": ctx.now}
        else:
            del rows[item_id]
        draft.fire(
            "status_changed", item_id=item_id, person_id=person_id, changed=["status"]
        )
    if draft.events:
        _put_rows(draft, person_id, rows)
    return draft.done({})


# ── People and wishlist ──────────────────────────────────────────────────────


def set_person(state: State, person_id: str, data: Record) -> Change:
    """Change the settings of a person."""
    person = text(person_id, "person_id", MAX_SHORT, required=True)
    values = check_fields(PERSON_FIELDS, data)
    settings, changed = _merge(rules.settings_of(state, person), values)
    draft = Draft(state)
    if changed:
        draft.section("people")[person] = settings
        draft.fire("person_settings_updated", person_id=person, changed=changed)
    return draft.done(settings)


def wish(
    state: State, item_id: str, person_id: str, ctx: Context, *, buy: bool = False
) -> Change:
    """Put an item on the wishlist of a person, or change its entry."""
    item = get(state, "items", item_id)
    entry = {
        "person_id": text(person_id, "person_id", MAX_SHORT, required=True),
        "buy": boolean(buy, "buy"),
        "added_at": (item["wishlist"] or {}).get("added_at", ctx.now),
    }
    old = item["wishlist"] or {}
    draft = Draft(state)
    if entry != old:
        item = item | {"wishlist": entry}
        draft.put("items", item)
        ids = {"item_id": item_id, "person_id": entry["person_id"]}
        if old.get("person_id") == entry["person_id"]:
            draft.fire("wishlist_updated", **ids, changed=["buy"])
        else:
            draft.leave_list(item_id)
            draft.fire("wishlist_added", **ids)
    return draft.done(item)


def clear_wishlist(draft: Draft, item: Record) -> None:
    """Take *item* off the wishlist and off the to-do list."""
    draft.put("items", item | {"wishlist": None})
    draft.leave_list(item["id"])
    person = item["wishlist"]["person_id"]
    draft.fire("wishlist_removed", item_id=item["id"], person_id=person)


def unwish(state: State, item_id: str) -> Change:
    """Take an item off the wishlist. The item stays."""
    item = get(state, "items", item_id)
    if not item["wishlist"]:
        raise MediaError("not_on_wishlist")
    draft = Draft(state)
    clear_wishlist(draft, item)
    return draft.done(draft.state["items"][item_id])


def rename_list(state: State, old: str, new: str) -> Change:
    """Follow a to-do list that has another entity id now."""
    draft = Draft(state)
    for person, settings in state["people"].items():
        if settings["wishlist_todo"] == old:
            draft.section("people")[person] = settings | {"wishlist_todo": new}
            draft.fire(
                "person_settings_updated", person_id=person, changed=["wishlist_todo"]
            )
    for purpose in ("todo", TODO_REMOVE):
        rows = state["local"].get(purpose, {})
        moved = {
            key: row | {"entity_id": new}
            for key, row in rows.items()
            if row["entity_id"] == old
        }
        if moved:
            kept = {key: row for key, row in rows.items() if key not in moved}
            if purpose == TODO_REMOVE:
                for row in moved.values():
                    kept = with_leaving(kept, row)
                moved = {}
            draft.section("local")[purpose] = kept | moved
    return draft.done({})
