"""The data that a title search and a cover scan give, and the interface of a search.

A lookup provider knows 1 kind. This version has no provider: the search for movies
comes with the tab. A scan turns what it reads into a :class:`RecognizedItem`, and
the user confirms it before :func:`~.transitions.add_item` stores it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from .fields import MAX_LONG, MAX_NAME, MAX_SHORT, MAX_TITLE, MediaError, barcode, text
from .models import (
    FORMATS,
    ITEM_FIELDS,
    KIND_MOVIE,
    KIND_OTHER,
    KINDS,
    Record,
)


@dataclass(frozen=True)
class Found:
    """1 result of a title search. ``ref`` names the record at the provider."""

    ref: str
    title: str
    year: int | None = None
    creators: tuple[str, ...] = ()


class LookupProvider(Protocol):
    """A source of titles for 1 kind."""

    kind: str

    async def search(self, title: str, year: int | None = None) -> list[Found]:
        """The records with this title."""

    async def fetch(self, ref: str) -> Record:
        """The fields of a record, as input for ``add_item`` or ``update_item``.

        The input has ``refs``, which is ``{name of the source: ref}``.
        """


@dataclass(frozen=True)
class RecognizedItem:
    """What a scan read from a cover or a spine.

    ``certainty`` is a number from 0 to 1.
    """

    title: str
    kind: str = KIND_MOVIE
    label: str = ""
    creator: str = ""
    year: int | None = None
    format: str | None = None
    edition: str = ""
    barcode: str = ""
    certainty: float = 0.0

    def item_data(self) -> Record:
        """The input for ``add_item``."""
        data: Record = {
            "kind": self.kind,
            "title": self.title,
            "year": self.year,
            "barcode": self.barcode,
        }
        people = [self.creator] if self.creator else []
        if self.kind == KIND_OTHER:
            data[KIND_OTHER] = {"label": self.label}
        if field := KINDS[self.kind].creators:
            return data | {self.kind: {field: people}}
        return data | {"creators": people}

    def copy_data(self, shelf_id: str | None = None) -> Record:
        """The input for ``add_copy``, with the shelf that the user scans."""
        data: Record = {"edition": self.edition, "shelf_id": shelf_id}
        return data | ({"format": self.format} if self.format else {})


def _or(default: Any, check: Any, *args: Any) -> Any:
    try:
        return check(*args)
    except MediaError:
        return default


def scanned_label(raw: Record) -> str:
    """What a reading says that an item is. The end of a long one goes away."""
    label: str = _or("", text, raw.get("label"), "label", MAX_LONG)
    return label[:MAX_NAME].strip()


def recognized(raw: Record) -> RecognizedItem:
    """Make a :class:`RecognizedItem` from the output of a text reader or an AI task.

    The title is required. Each other value that is not correct is left out, because a
    reader makes errors and the user can add the value. A kind that this version does
    not know becomes ``other``, with that word as the label.
    """
    title = text(raw.get("title"), "title", MAX_TITLE, required=True)
    word = _or("", text, raw.get("kind"), "kind", MAX_NAME)
    kind = KIND_OTHER if word else KIND_MOVIE
    if word.casefold() in KINDS:
        kind = word.casefold()
    label = scanned_label(raw)
    if kind == KIND_OTHER and not label:
        label = word
    certainty = raw.get("certainty")
    if isinstance(certainty, bool) or not isinstance(certainty, int | float):
        certainty = 0.0
    return RecognizedItem(
        title=title,
        kind=kind,
        label=label if kind == KIND_OTHER else "",
        creator=_or("", text, raw.get("creator"), "creator", MAX_SHORT),
        year=_or(None, ITEM_FIELDS["year"], raw.get("year"), "year"),
        format=raw["format"] if raw.get("format") in FORMATS else None,
        edition=_or("", text, raw.get("edition"), "edition", MAX_SHORT),
        barcode=_or("", barcode, raw.get("barcode"), "barcode"),
        certainty=min(1.0, max(0.0, float(certainty)))
        if certainty == certainty
        else 0.0,
    )
