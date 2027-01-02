"""A scanned item in the library: to add it, and to use a new reading of it.

A reading never changes a shelf, a copy, a loan or a note. The queue of the scans is
not here: it is in ``local``, and only the layer on top can read it.
"""

from __future__ import annotations

from . import marks, rules, transitions
from .lookup import RecognizedItem, recognized, scanned_label
from .models import FORMAT_DIGITAL, KIND_OTHER, KINDS, Record, State
from .transitions import Change, Context, Draft

#: The purpose of the rows in ``local``, and their names.
LOCAL = "scan"
QUEUE = "queue"
SETTINGS = "settings"


def photo_files(state: State) -> set[str]:
    """The file of each photo of an item."""
    return {p["file"] for item in state["items"].values() for p in item["photos"]}


def _put(state: State, item: Record) -> Change:
    """Store an item, as a part of a change that has its event."""
    draft = Draft(state)
    draft.put("items", item)
    return draft.done(item)


def add_scanned(
    state: State,
    found: RecognizedItem,
    *,
    photos: list[Record],
    read: Record,
    shelf_id: str | None,
    ctx: Context,
) -> Change:
    """Add the item that the user confirmed, with its photos and 1 copy.

    A shelf that is gone gives a copy on no shelf, so the scan is not lost. A thing
    with a cover is not a digital copy, so that format is an error of the reader.
    """
    change = transitions.add_item(state, found.item_data(), ctx)
    item = change.record | {"photos": photos, "read": read}
    shelf = shelf_id if shelf_id in state["shelves"] else None
    copy = found.copy_data(shelf)
    if copy.get("format") == FORMAT_DIGITAL:
        del copy["format"]
    item_id = str(item["id"])
    return (
        change.then(lambda s, _: _put(s, item))
        .then(lambda s, _: transitions.add_copy(s, item_id, copy, ctx))
        .then(lambda s, _: Change(s, dict(item), ()))
    )


def reading_values(item: Record, fields: Record) -> Record:
    """What a new reading says about an item, for the comparison with the item.

    A kind that this version cannot store is left out. A creator who is already in the
    item changes nothing, because a reading has only the main one.
    """
    found = recognized(fields)
    now = rules.scan_values(item)
    same = found.creator.casefold() in {c.casefold() for c in rules.creators_of(item)}
    out: Record = {
        "title": found.title,
        "creator": now["creator"] if same else found.creator,
        "year": found.year,
        "barcode": found.barcode,
    }
    label = scanned_label(fields)
    kind = fields.get("kind")
    if kind in KINDS and (kind != KIND_OTHER or label):
        out["kind"] = kind
    if out.get("kind", item["kind"]) == KIND_OTHER:
        out["label"] = label
    return out


def _item_data(kind: str, values: Record, creators: list[str]) -> Record:
    """The input of ``update_item`` for the accepted fields of a reading."""
    names = ("title", "kind", "year", "barcode")
    data = {name: values[name] for name in names if name in values}
    if "creator" in values:
        creators = [values["creator"]]
    if "creator" in values or ("kind" in values and creators):
        # Each kind has its own field for them, so a new kind takes them along.
        if field := KINDS[kind].creators:
            data[kind] = {field: creators}
        else:
            data["creators"] = creators
    if "label" in values:
        data[KIND_OTHER] = data.get(KIND_OTHER, {}) | {"label": values["label"]}
    return data


def _creators(state: State, item: Record, kind: str) -> list[str]:
    """The creators that an item takes along to another *kind*.

    The names of a lookup do not come along, because they go away with the link.
    """
    field = f"{item['kind']}.{KINDS[item['kind']].creators}"
    row = marks.row_of(state, item["id"])
    if (
        kind != item["kind"]
        and row["filled"].get(field)
        and marks.is_ours(item, row, field)
    ):
        return list(item["creators"])
    return rules.creators_of(item)


def use_reading(
    state: State,
    item_id: str,
    values: Record,
    *,
    photos: list[Record],
    read: Record,
    ctx: Context,
) -> Change:
    """Change the fields of an item that the user accepted from a new reading.

    ``photos`` replace the photos of the item, if 1 of them is new. If no value
    changes, the item still shows the reading that its values come from.
    """
    old = transitions.get(state, "items", item_id)
    kind = str(values.get("kind", old["kind"]))
    data = _item_data(kind, values, _creators(state, old, kind))
    change = transitions.update_item(state, item_id, data, ctx)
    if change.events:
        before = set((old["read"] or {}).get("by_hand", ()))
        now = read | {"by_hand": sorted((before - set(values)) | set(read["by_hand"]))}
        change = change.then(lambda s, item: _put(s, item | {"read": now}))
    if {p["file"] for p in photos} - {p["file"] for p in old["photos"]}:
        change = change.then(
            lambda s, item: transitions.set_photos(s, item, photos, ctx)
        )
    return change


def delete_photos(state: State) -> Change:
    """Take the photos away from each item. The items stay."""
    draft = Draft(state)
    count = 0
    for item in list(state["items"].values()):
        if item["photos"]:
            draft.put("items", item | {"photos": []})
            count += 1
    if count:
        draft.fire("scan_photos_removed", items=count)
    return draft.done({"items": count})
