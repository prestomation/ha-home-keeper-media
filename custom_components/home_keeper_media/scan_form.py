"""The form that a scan fills in for Home Keeper Media. It imports no Home Assistant."""

from __future__ import annotations

from .core.models import FORMAT_DIGITAL, FORMATS, KIND_MOVIE, KIND_OTHER
from .scan_kit.extract import Form, Kind

SCAN_FORM = Form(
    kinds=(
        Kind(KIND_MOVIE, "a film or a series on a disc or a tape", "the director"),
        Kind(
            KIND_OTHER,
            "music, a video game or any other item",
            "the artist or the developer",
        ),
        Kind("book", "a book with pages", "the author", home="Home Keeper Library"),
    ),
    # A digital copy has no cover to scan.
    formats=tuple(name for name in FORMATS if name != FORMAT_DIGITAL),
    label="For the kind other: what it is, such as Vinyl, CD or PlayStation 5 game. "
    "Else empty.",
)
