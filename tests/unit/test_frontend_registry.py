"""The rules that are in Python and in TypeScript.

The frontend needs some lists and names of the backend before it has a connection. This
file has each one, so a change on 1 side fails here. It reads the TypeScript as text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from custom_components.home_keeper_media import api_surface
from custom_components.home_keeper_media.core import tmdb, transfer
from custom_components.home_keeper_media.core.projections import (
    POSTERS_URL,
    choices,
    limits,
)

ROOT = Path(__file__).parents[2] / "custom_components" / "home_keeper_media"
SRC = ROOT / "frontend" / "src"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _const(source: str, name: str) -> str:
    """The rest of the line after ``NAME =``."""
    match = re.search(rf"^(?:export const )?{name}\b[^=\n]*= *(.+)$", source, re.M)
    assert match, name
    return match[1]


def _words(text: str) -> list[str]:
    return re.findall(r"""['"]([^'"]+)['"]""", text)


TYPES = _text(SRC / "types.ts")
UTILS = _text(SRC / "utils.ts")
CONST = _text(ROOT / "const.py")


def _union(name: str) -> tuple[str, ...]:
    """The texts of a TypeScript type such as ``'a' | 'b'``."""
    return tuple(_words(_const(TYPES, f"export type {name}")))


def test_types_and_labels() -> None:
    """The frontend knows each value that ``get_state`` sends, and has its label."""
    labels = json.loads(_text(SRC / "locales" / "en.json"))
    values = choices()
    formats = dict.fromkeys(f for kind in values["kinds"].values() for f in kind)
    for name, backend in (
        ("Kind", values["kinds"]),
        ("Format", formats),
        ("Status", values["statuses"]),
        ("Condition", values["conditions"]),
    ):
        assert set(_union(name)) == set(backend)
        for value in backend:
            assert labels[f"{name.lower()}.{value}"]


def test_limits() -> None:
    """The frontend has the name of each limit: a length of a text, or a range."""
    names = {}
    for name in ("TextLimits", "Ranges"):
        match = re.search(rf"type {name} = Record<([^,]+),", TYPES)
        assert match
        names[name] = set(_words(match[1]))
    lengths = {name for name, value in limits().items() if isinstance(value, int)}
    assert names == {"TextLimits": lengths, "Ranges": set(limits()) - lengths}


def test_sections_of_an_import() -> None:
    """The result of an import has a row, with its label, for each section."""
    labels = json.loads(_text(SRC / "locales" / "en.json"))
    sections = _words(_const(_text(SRC / "tab-import.ts"), "SECTIONS"))
    assert sorted(sections) == sorted(transfer._ORDER)
    for name in sections:
        assert labels[f"import.section_{name}"]


def test_names_and_addresses() -> None:
    """The element names, the domain and the address of the tab."""
    tag = _words(_const(_text(SRC / "tab-index.ts"), "TAB_TAG"))
    assert tag == _words(_const(CONST, "TAB_ELEMENT"))
    assert _words(_const(_text(SRC / "api.ts"), "DOMAIN")) == _words(
        _const(CONST, "DOMAIN")
    )
    base = _words(_const(_text(SRC / "markup.ts"), "TAB_BASE"))[0]
    assert base == f"/home-keeper/{_words(_const(CONST, 'TAB_ID'))[0]}"
    path = _words(_const(_text(ROOT / "shelf_items.py"), "SHELF_PATH"))[0]
    assert path.startswith(f"{base}/items;shelf=")
    shelf = re.search(r"items: \[([^\]]*)\]", UTILS)
    assert shelf
    assert "shelf" in _words(shelf[1])


def test_address_of_a_poster() -> None:
    """The tab, the state and the view use the same address."""
    address = _words(_const(CONST, "DOMAIN"))[0]
    assert "const POSTER_URL = `/api/${DOMAIN}/posters`" in _text(SRC / "api.ts")
    assert f"/api/{address}/posters/" == POSTERS_URL
    assert api_surface.POSTER_PATH == POSTERS_URL + "{name}"


def test_id_of_a_collection() -> None:
    """The link to TMDB reads the id that the lookup gives for a set of movies."""
    source = _text(SRC / "tmdb.ts")
    match = re.search(r"const set = /(.+)/\.exec\(ref\.id\)", source)
    assert match
    for ref, number in (("collection-77", "77"), ("77", None)):
        backend = tmdb._ID.fullmatch(ref)
        assert backend
        assert bool(backend[1]) == (number is not None)
        found = re.fullmatch(match[1], ref)
        assert (found and found[1]) == number


def test_bundles() -> None:
    """Rollup writes the 2 files that the backend serves."""
    config = _text(ROOT / "frontend" / "rollup.config.mjs")
    for name in ("TAB_JS_FILENAME", "CARD_JS_FILENAME"):
        file = _words(_const(CONST, name))[0]
        assert f"bundle('{file.removesuffix('.js')}'" in config
