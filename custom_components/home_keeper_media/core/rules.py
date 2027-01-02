"""Values that the document gives, and the rules that it must obey.

A value that the code can calculate has a function here and no field in the document.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any

from .fields import MAX_ORDER, fold, name_key
from .models import (
    FORMAT_DIGITAL,
    KIND_OTHER,
    KINDS,
    PARENTS,
    RECORD_SECTIONS,
    Record,
    State,
    blank_person,
)

# ── Items ────────────────────────────────────────────────────────────────────


def creators_of(item: Record) -> list[str]:
    """Who made the item: the directors of a movie, else the general creators."""
    section = item["kinds"].get(item["kind"]) or {}
    return list(section.get(KINDS[item["kind"]].creators) or item["creators"])


def label_of(item: Record) -> str:
    """What the user typed for an item of the kind ``other``, else an empty text."""
    if item["kind"] != KIND_OTHER:
        return ""
    return str(item["kinds"].get(KIND_OTHER, {}).get("label", ""))


def scan_values(item: Record) -> Record:
    """The fields of an item that a scan can read, with the names of a reading."""
    return {
        "title": item["title"],
        "kind": item["kind"],
        "label": label_of(item),
        "creator": ", ".join(creators_of(item)),
        "year": item["year"],
        "barcode": item["barcode"],
    }


def group_key(item: Record) -> tuple[str, str]:
    """The group of the item in a list: its kind, and its label in a loose form."""
    return item["kind"], fold(label_of(item))


def item_key(item: Record) -> tuple[str, str, str, int | None]:
    """The key that finds the same title in another set of data."""
    return *group_key(item), name_key(item["title"]), item["year"]


def can_be_same(item: Record, other: Record) -> bool:
    """Whether 2 items with the same key can be the same title.

    2 albums can have the title "Greatest Hits". They are different when both name who
    made them and no name is in both, or when a source knows them by different records.
    """
    for source, ref in item["refs"].items():
        if other["refs"].get(source, ref) != ref:
            return False
    mine, theirs = ({name_key(n) for n in creators_of(i)} for i in (item, other))
    return not mine or not theirs or bool(mine & theirs)


def copies_by_item(state: State) -> dict[str, list[Record]]:
    """The copies of each item that has one, the oldest first. For a list of items."""
    out: dict[str, list[Record]] = {}
    for copy in sorted(
        state["copies"].values(), key=lambda c: (c["created_at"], c["id"])
    ):
        out.setdefault(copy["item_id"], []).append(copy)
    return out


def copies_of(state: State, item_id: str) -> list[Record]:
    """The copies of an item, the oldest first."""
    rows = [c for c in state["copies"].values() if c["item_id"] == item_id]
    return sorted(rows, key=lambda c: (c["created_at"], c["id"]))


# ── Loans ────────────────────────────────────────────────────────────────────


def is_open(loan: Record) -> bool:
    """Whether the loan is not returned."""
    return loan["returned"] is None


def is_refused(link: Record | None) -> bool:
    """Whether a link of ``loan_tasks.py`` says that the user deleted the task."""
    return link is not None and link.get("task_id", "") is None


def wants_task(loan: Record) -> bool:
    """Whether the loan has a task in Home Keeper now."""
    return is_open(loan) and loan["due"] is not None


def is_overdue(loan: Record, today: str) -> bool:
    """Whether the loan is open and its due date is before *today*."""
    return is_open(loan) and loan["due"] is not None and loan["due"] < today


def days_left(loan: Record, today: str) -> int | None:
    """The days to the due date. It is below 0 if the loan is overdue.

    A returned loan and a loan with no due date have None.
    """
    if not is_open(loan) or loan["due"] is None:
        return None
    return (date.fromisoformat(loan["due"]) - date.fromisoformat(today)).days


def open_loan(state: State, copy_id: str) -> Record | None:
    """The open loan of a copy."""
    for loan in state["loans"].values():
        if loan["copy_id"] == copy_id and is_open(loan):
            return dict(loan)
    return None


def open_loans(state: State) -> dict[str, Record]:
    """The open loan of each copy that is out, by copy id. For a list of copies."""
    return {
        loan["copy_id"]: loan
        for loan in state["loans"].values()
        if loan["copy_id"] is not None and is_open(loan)
    }


# ── Places ───────────────────────────────────────────────────────────────────


def children(state: State, section: str, record_id: str) -> list[str]:
    """The ids of the bookcases of a room, or of the shelves of a bookcase."""
    for child, (field, parent) in PARENTS.items():
        if parent == section:
            return [i for i, r in state[child].items() if r[field] == record_id]
    return []


def shelf_counts(state: State) -> dict[str, int]:
    """The number of copies on each shelf that has one. A copy on loan counts."""
    return dict(
        Counter(c["shelf_id"] for c in state["copies"].values() if c["shelf_id"])
    )


def items_on_shelves(state: State) -> dict[str, int]:
    """The number of different items on each shelf that has one."""
    pairs = {
        (c["shelf_id"], c["item_id"]) for c in state["copies"].values() if c["shelf_id"]
    }
    return dict(Counter(shelf_id for shelf_id, _ in pairs))


def place_path(state: State, shelf_id: str | None) -> tuple[str, ...]:
    """The names of the room, the bookcase and the shelf, or an empty tuple."""
    shelf = state["shelves"].get(shelf_id)
    if shelf is None:
        return ()
    bookcase = state["bookcases"][shelf["bookcase_id"]]
    return state["rooms"][bookcase["room_id"]]["name"], bookcase["name"], shelf["name"]


def where_is(
    state: State, copy: Record, loans: dict[str, Record] | None = None
) -> tuple[str, Any]:
    """Where a copy is now: ``loan``, ``shelf``, ``digital`` or ``none``, and the id.

    ``shelf_id`` stays on a copy that is on loan, so a return needs no memory. For many
    copies, the caller gives the result of :func:`open_loans`, which reads the loans 1
    time.
    """
    loan = open_loan(state, copy["id"]) if loans is None else loans.get(copy["id"])
    if loan:
        return "loan", loan["id"]
    if copy["format"] == FORMAT_DIGITAL:
        return "digital", None
    if copy["shelf_id"]:
        return "shelf", copy["shelf_id"]
    return "none", None


def next_order(records: dict[str, Record], field: str | None, parent: Any) -> int:
    """The order after the last record with the same parent."""
    rows = records.values()
    same = [r["order"] for r in rows if field is None or r[field] == parent]
    return min(max(same, default=-1) + 1, MAX_ORDER)


# ── People ───────────────────────────────────────────────────────────────────


def settings_of(state: State, person_id: str) -> Record:
    """The settings of a person, with the default for each missing one."""
    stored: Record = state["people"].get(person_id, {})
    return blank_person() | stored


def with_status(state: State, person_id: str, status: str) -> list[Record]:
    """The items that have this status for a person, the oldest change first."""
    rows = state["statuses"].get(person_id, {})
    found = sorted(
        (row["updated_at"], key) for key, row in rows.items() if row["status"] == status
    )
    return [state["items"][key] for _, key in found]


def done_in_year(state: State, person_id: str, year: int) -> int:
    """The number of items that a person finished in a year."""
    rows = state["statuses"].get(person_id, {}).values()
    return sum(
        row["status"] == "done" and (row["finished"] or "").startswith(f"{year:04d}-")
        for row in rows
    )


def new_names(shown: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """The people of *now* who need new entities: *shown* has another name, or none.

    Both are ``{person id: name}``.
    """
    return {key: name for key, name in now.items() if shown.get(key) != name}


# ── The rules of the document ────────────────────────────────────────────────


def problems(state: State) -> list[str]:
    """Each broken rule as a short text for the log. A correct document gives none."""
    out: list[str] = []

    def rule(ok: bool, what: str) -> None:
        if not ok:
            out.append(what)

    for section in RECORD_SECTIONS:
        for key, record in state[section].items():
            rule(record.get("id") == key, f"{section} {key}: the id is not the key")
    for section, (field, parent) in PARENTS.items():
        for key, record in state[section].items():
            rule(record[field] in state[parent], f"{section} {key}: no {field}")
    for key, item in state["items"].items():
        rule(bool(item["title"]), f"items {key}: no title")
        rule(item["kind"] in KINDS, f"items {key}: unknown kind")
        rule(
            item["kind"] != KIND_OTHER or bool(label_of(item)),
            f"items {key}: no label",
        )
    for key, copy in state["copies"].items():
        shelf = copy["shelf_id"]
        rule(copy["item_id"] in state["items"], f"copies {key}: no item")
        rule(shelf is None or shelf in state["shelves"], f"copies {key}: no shelf")
        rule(
            shelf is None or copy["format"] != FORMAT_DIGITAL,
            f"copies {key}: a digital copy on a shelf",
        )
    lent: Counter[str] = Counter()
    for key, loan in state["loans"].items():
        rule(loan["item_id"] in state["items"], f"loans {key}: no item")
        rule(
            loan["due"] is None or loan["due"] >= loan["started"],
            f"loans {key}: due before the start",
        )
        rule(
            loan["returned"] is None or loan["returned"] >= loan["started"],
            f"loans {key}: returned before the start",
        )
        if loan["direction"] == "in":
            rule(loan["copy_id"] is None, f"loans {key}: a borrowed item with a copy")
            continue
        copy = state["copies"].get(loan["copy_id"])
        rule(
            copy is not None and copy["item_id"] == loan["item_id"],
            f"loans {key}: no copy",
        )
        if is_open(loan):
            lent[loan["copy_id"]] += 1
            rule(
                copy is None or copy["format"] != FORMAT_DIGITAL,
                f"loans {key}: a digital copy on loan",
            )
    for key, count in lent.items():
        rule(count == 1, f"copies {key}: {count} open loans")
    for person, rows in state["statuses"].items():
        for key in rows:
            rule(key in state["items"], f"statuses {person}: no item {key}")
    return out
