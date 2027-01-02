"""The rules that are in Python and in TypeScript.

The frontend needs some lists and names of the backend before it has a connection. This
file has each one, so a change on 1 side fails here. It reads the TypeScript as text.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from custom_components.home_keeper_media.core.projections import choices, limits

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
    limit = re.search(r"type Limits = Record<([^,]+),", TYPES)
    assert limit
    assert set(_words(limit[1])) == set(limits())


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


def test_bundles() -> None:
    """Rollup writes the 2 files that the backend serves."""
    config = _text(ROOT / "frontend" / "rollup.config.mjs")
    for name in ("TAB_JS_FILENAME", "CARD_JS_FILENAME"):
        file = _words(_const(CONST, name))[0]
        assert f"bundle('{file.removesuffix('.js')}'" in config
