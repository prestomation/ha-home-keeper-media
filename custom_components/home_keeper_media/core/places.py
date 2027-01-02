"""The rooms and shelves that Home Keeper Library and this integration share.

Only 1 integration owns the places at a time. With no library, the places of the
document are the own places. When the library is ready, :func:`plan_merge` finds which
places it lacks, the caller sends these to the library, and :func:`adopt` then makes
the places of the document a copy of the places of the library, with the same ids.
:func:`mirror` renews the copy. :func:`release` makes the copy the own places again, so
each place stays when the library goes away.

``shelf_owner`` in the document is the config entry of the library that the copy comes
from. When another entry owns the library, such as after a new install, the document
does not take the empty places of that library: :func:`next_step` asks for a merge.
:func:`is_lost` finds the same case with an equal entry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from .fields import MAX_NAME, fold, name_key
from .models import PARENTS, PLACE_SECTIONS, Record, State, blank_place
from .transitions import NOUNS, Change, Draft, remove_place

Places = dict[str, dict[str, Record]]
Step = Literal["own", "wait", "merge", "mirror", "release"]


@dataclass(frozen=True)
class Library:
    """What the caller sees of Home Keeper Library now."""

    status: Literal["absent", "too_old", "loading", "ready"]
    entry_id: str | None = None


def next_step(state: State, library: Library) -> Step:
    """What the caller must do for this library."""
    owner = state["shelf_owner"]
    if library.status == "ready":
        return "mirror" if owner == library.entry_id else "merge"
    if owner is None:
        return "own"
    return "wait" if library.status == "loading" else "release"


def is_lost(state: State, library: Places, owner: str, was_emptied: bool) -> bool:
    """Whether the library *owner* of the copy here lost its places.

    Home Assistant starts an integration with no data after damage to its file. With
    *was_emptied*, the library told that a place is gone, so an empty one is right.
    """
    is_empty = bool(state["rooms"]) and not library["rooms"]
    return state["shelf_owner"] == owner and is_empty and not was_emptied


def places_of(state: State) -> Places:
    """The 3 sections with places."""
    return {section: state[section] for section in PLACE_SECTIONS}


def clean(places: Any) -> Places:
    """The places of the library with only the fields that this integration keeps."""
    out: Places = {}
    for section in PLACE_SECTIONS:
        blank = blank_place(section)
        out[section] = {
            key: {"id": key} | {name: row.get(name, blank[name]) for name in blank}
            for key, row in places[section].items()
        }
    return out


@dataclass(frozen=True)
class MergePlan:
    """``ids`` maps each own id to the id in the library: ``{section: {own: id}}``.

    ``missing`` is the input for ``import_data`` of the library: ``{section: [row]}``.
    """

    ids: dict[str, dict[str, str]]
    missing: dict[str, list[Record]]

    @property
    def complete(self) -> bool:
        """Whether the library has each place."""
        return not any(self.missing.values())


def _free_name(name: str, taken: set[str]) -> str:
    """*name*, or *name* with a number if a place beside it has the same name."""
    new, number = name, 1
    while fold(new) in taken:
        number += 1
        tail = f" ({number})"
        new = name[: MAX_NAME - len(tail)] + tail
    return new


def plan_merge(state: State, library: Places) -> MergePlan:
    """Find each own place in the library: by its id, else by its name.

    A name counts only below the same parent, and 1 place of the library stands for
    only 1 own place. The library joins 2 places with the same name in an import, so a
    missing place with a name that is in use gets a number. For the library all names
    with only signs are the same name, and here they are not.
    """
    ids: dict[str, dict[str, str]] = {}
    missing: dict[str, list[Record]] = {}
    for section in PLACE_SECTIONS:
        own, other = state[section], library[section]
        field, parent = PARENTS.get(section, (None, ""))
        ids[section] = {key: key for key in own if key in other}
        missing[section] = []
        used = set(ids[section])
        names: dict[str | None, set[str]] = {}
        for row in other.values():
            above = row[field] if field else None
            names.setdefault(above, set()).add(fold(row["name"]))
        for key in sorted(own, key=lambda k: (own[k]["order"], k)):
            if key in other:
                continue
            row = own[key]
            above = ids[parent][row[field]] if field else None
            found = [
                i
                for i in sorted(other)
                if i not in used
                and name_key(other[i]["name"]) == name_key(row["name"])
                and (field is None or other[i][field] == above)
            ]
            if found:
                ids[section][key] = found[0]
                used.add(found[0])
                continue
            taken = names.setdefault(above, set())
            name = _free_name(row["name"], taken)
            taken.add(fold(name))
            new = {k: v for k, v in row.items() if k != "order"} | {"name": name}
            missing[section].append(new | ({field: above} if field else {}))
            ids[section][key] = key
    return MergePlan(ids, missing)


def _replace(state: State, library: Places, owner: str | None) -> Draft:
    """Make the places of the document equal to *library*."""
    new = clean(library)
    draft = Draft(state)
    for section in PLACE_SECTIONS:
        for key, row in new[section].items():
            old = state[section].get(key)
            if old is None:
                draft.put(section, row)
                draft.fire(f"{NOUNS[section]}_added", id=key)
                continue
            changed = [name for name in row if old.get(name) != row[name]]
            if changed:
                # A field of a newer version stays.
                draft.put(section, old | row)
                draft.fire(f"{NOUNS[section]}_updated", id=key, changed=changed)
    for section in reversed(PLACE_SECTIONS):
        for key in state[section]:
            if key not in new[section]:
                remove_place(draft, section, key)
    if owner != state["shelf_owner"]:
        draft.state["shelf_owner"] = owner
        draft.fire("places_owner_changed", shared=owner is not None)
    return draft


def adopt(state: State, library: Places, owner: str, plan: MergePlan) -> Change:
    """Use the places of the library, and move each copy to the shelf that *plan* gives.

    Call it after the library has each place of the plan.
    """
    lost = [
        key
        for section in PLACE_SECTIONS
        for key in plan.ids[section].values()
        if key not in library[section]
    ]
    if lost:
        raise LookupError(f"the library has no place for {lost}")
    draft = Draft(state)
    draft.state["shelves"] = clean(library)["shelves"]
    for copy in list(state["copies"].values()):
        shelf = plan.ids["shelves"].get(copy["shelf_id"])
        if shelf and shelf != copy["shelf_id"]:
            draft.put("copies", copy | {"shelf_id": shelf})
    moved = draft.state | places_of(state)
    # Each old shelf is empty now, so no copy loses its shelf here.
    result = _replace(moved, library, owner)
    return result.done({})


def mirror(state: State, library: Places) -> Change:
    """Renew the copy. A copy on a shelf that the library deleted has no shelf then."""
    return _replace(state, library, state["shelf_owner"]).done({})


def share(
    library: Places, owner: str, was_emptied: bool, state: State, _ctx: Any = None
) -> Change:
    """Use the places of the library *owner*, or give what it lacks as the record.

    The caller sends these places to the library and then asks again.
    """
    lost = is_lost(state, library, owner, was_emptied)
    if state["shelf_owner"] == owner and not lost:
        return mirror(state, library)
    plan = plan_merge(state, library)
    if plan.complete:
        return adopt(state, library, owner, plan)
    return Change(state, plan.missing, ())


def release(state: State) -> Change:
    """Keep the copy as the own places."""
    return _replace(state, places_of(state), None).done({})
