"""The data that a title search and a cover scan give, and the interface of a search.

A :class:`Source` is a service outside the home that has the details of 1 kind of item,
such as TMDB for movies. ``SOURCES`` names the sources of this version. A later kind
adds 1 source here and 1 provider on top, and the services stay the same.

A :class:`LookupProvider` reads 1 source. It searches for a title and gives the
:class:`Content` of 1 record. ``content.py`` puts that content in an item.

A scan turns what it reads into a :class:`RecognizedItem`, and the user confirms it
before :func:`~.transitions.add_item` stores it. A scan can look for its title with
``search`` of the provider of its kind.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from .fields import (
    MAX_LONG,
    MAX_NAME,
    MAX_SHORT,
    MAX_TITLE,
    MediaError,
    barcode,
    choice,
    text,
)
from .models import (
    FORMATS,
    ITEM_FIELDS,
    KIND_MOVIE,
    KIND_OTHER,
    KINDS,
    Record,
    check_kind,
)


@dataclass(frozen=True)
class Source:
    """A service outside the home that has the details of 1 kind of item.

    ``fields`` are the fields of an item that its content fills. A field of a kind has
    the name of the kind in front, such as ``movie.runtime``. The content is read again
    after ``renew_days``, and it goes away after ``keep_days``. ``notice`` is the text
    that the terms of the source require, word for word. It is never translated.
    """

    name: str
    label: str
    kind: str
    fields: tuple[str, ...]
    renew_days: int
    keep_days: int
    url: str
    notice: str


#: TMDB lets an application keep its content for 6 months at most.
TMDB = Source(
    name="tmdb",
    label="TMDB",
    kind=KIND_MOVIE,
    fields=(
        "title",
        "year",
        "description",
        "genres",
        "movie.original_title",
        "movie.runtime",
        "movie.directors",
        "movie.cast",
    ),
    renew_days=150,
    keep_days=175,
    url="https://www.themoviedb.org",
    notice=(
        "This product uses TMDB and the TMDB APIs but is not endorsed, certified, or "
        "otherwise approved by TMDB."
    ),
)
SOURCES: dict[str, Source] = {source.name: source for source in (TMDB,)}


def source_of(kind: Any) -> Source:
    """The source for a kind, or an error for a kind with no search."""
    check_kind(kind)
    for source in SOURCES.values():
        if source.kind == kind:
            return source
    raise MediaError("lookup_kind", kind=kind)


@dataclass(frozen=True)
class Access:
    """Whether the source takes the token of the user.

    ``refused`` is the last token that the source refused. It is a secret, so the text
    of this object does not have it.
    """

    refused: str | None = field(default=None, repr=False)

    def status(self, token: str | None) -> str:
        """``no_key``, ``refused`` or ``ready`` for the token of the entry."""
        if token is None:
            return "no_key"
        return "refused" if token == self.refused else "ready"

    def after(self, used: str | None, token: str | None, error: str | None) -> Access:
        """The access after a read with the token *used* that gave this error key.

        *token* is the one of the entry now. If it is another one, the answer says
        nothing about it. An error such as "offline" says nothing about a token.
        """
        if used is None or used != token:
            return self
        if error == "lookup_refused":
            return Access(used)
        return self if error else Access()


@dataclass(frozen=True)
class Ref:
    """A record at a source."""

    source: str
    id: str


def check_ref(data: Any) -> Ref:
    """A :class:`Ref` from ``{"source": ..., "id": ...}``."""
    if not isinstance(data, dict):
        raise MediaError("invalid_field", field="ref")
    return Ref(
        choice(data.get("source"), "ref.source", tuple(SOURCES)),
        text(data.get("id"), "ref.id", MAX_SHORT, required=True),
    )


def check_ref_kind(ref: Ref, kind: Any) -> None:
    """Refuse an item of a kind that the source does not have."""
    if SOURCES[ref.source].kind != kind:
        raise MediaError("lookup_kind", kind=kind)


@dataclass(frozen=True)
class Found:
    """1 result of a title search. ``ref`` is the id of the record at the source.

    ``poster`` is the name of the picture at the source. ``box_set`` is True for a
    record that has more than 1 movie.
    """

    ref: str
    title: str
    year: int | None = None
    creators: tuple[str, ...] = ()
    overview: str = ""
    poster: str | None = None
    box_set: bool = False


@dataclass(frozen=True)
class Content:
    """The details of 1 record. ``values`` has the input for ``update_item``."""

    values: Record
    poster: str | None = None


class LookupProvider(Protocol):
    """Reads 1 source. Each read raises ``MediaError`` if the source gives no answer.

    The keys are ``lookup_no_key``, ``lookup_refused``, ``lookup_busy`` and
    ``lookup_offline``.
    """

    source: Source

    @property
    def language(self) -> str:
        """The language that the source gets, in its own form."""

    async def search(self, title: str, year: int | None = None) -> list[Found]:
        """The records with this title, the best one first."""

    async def search_barcode(self, code: str) -> list[Found]:
        """The records with this barcode.

        A source with no barcodes raises ``lookup_no_barcode``.
        """

    async def fetch(self, ref: str) -> Content | None:
        """The details of a record, or None if the source does not have it."""

    async def picture(self, name: str) -> bytes | None:
        """The file of a poster, or None if the source does not have it."""

    def picture_url(self, name: str) -> str:
        """The address of a small form of a poster, for the list of results."""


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
