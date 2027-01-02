"""The rules that are in Python and in TypeScript.

The frontend needs some lists and names of the backend before it has a connection. This
file has each one, so a change on 1 side fails here. It reads the TypeScript as text.
"""

from __future__ import annotations

import re
from pathlib import Path

from custom_components.home_keeper_media.core import models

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


UTILS = _text(SRC / "utils.ts")
CONST = _text(ROOT / "const.py")


def test_kinds_and_formats() -> None:
    """Each kind has the same formats, with the same first one for a new copy."""
    block = re.search(r"KIND_FORMATS: [^=]+= \{(.*?)\n\};", UTILS, re.S)
    assert block
    rows = re.findall(r"(\w+): \[(.*?)\]", block[1])
    assert {kind: tuple(_words(formats)) for kind, formats in rows} == {
        name: kind.formats for name, kind in models.KINDS.items()
    }


def test_statuses_and_conditions() -> None:
    assert tuple(_words(_const(UTILS, "STATUSES"))) == models.STATUSES
    assert tuple(_words(_const(UTILS, "CONDITIONS"))) == models.CONDITIONS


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
