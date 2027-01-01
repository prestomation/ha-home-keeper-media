"""Read the stored document. The reader never loses data that it cannot read.

A document from a newer version, or a document with damage, raises an error. The caller
then starts nothing and writes nothing, so the file stays as it is. Sections and
fields that this version does not know stay in the document.
"""

from __future__ import annotations

from typing import Any

from .fields import MediaError
from .models import FORMAT, KINDS, MAP_SECTIONS, RECORD_SECTIONS, State, empty_state


def load(raw: Any) -> State:
    """The document from its stored form. None is a new installation."""
    if raw is None:
        return empty_state()
    if not isinstance(raw, dict):
        raise MediaError("document_damaged", section="document")
    version = raw.get("format")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise MediaError("document_damaged", section="format")
    if version > FORMAT:
        raise MediaError("document_newer", format=version, known=FORMAT)
    state = empty_state() | raw
    for name in MAP_SECTIONS:
        if not isinstance(state[name], dict):
            raise MediaError("document_damaged", section=name)
    for name in (*RECORD_SECTIONS, "statuses", "people"):
        if not all(isinstance(record, dict) for record in state[name].values()):
            raise MediaError("document_damaged", section=name)
    for item in state["items"].values():
        if item.get("kind") not in KINDS:
            raise MediaError("document_newer", format=item.get("kind"), known=FORMAT)
    return state
