"""The form that a cover scan fills in for Home Keeper Media."""

from __future__ import annotations

from .core.models import FORMATS, KIND_MOVIE, KIND_OTHER
from .scan_kit.extract import Form, Kind

SCAN_FORM = Form(
    kinds=(
        Kind(KIND_MOVIE, "a film or a series on a disc or a tape", "the director"),
        Kind(
            KIND_OTHER,
            "music, a video game or any other item",
            "the artist or the developer",
        ),
    ),
    formats=FORMATS,
    label="For the kind other: what it is, such as Vinyl, CD or PlayStation 5 game.",
)
