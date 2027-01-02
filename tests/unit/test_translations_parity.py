"""Backend translation parity gates (no HA harness required).

``strings.json`` is the source of truth. Every ``translations/<lang>.json`` must:
  * have identical key structure (no missing/extra keys),
  * use the same ``{token}`` placeholder set per key, and
  * have no value that is the same as the English one, except for a short list.

``translations/en.json`` must equal ``strings.json`` exactly (HA convention).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

_COMPONENT = (
    Path(__file__).resolve().parents[2] / "custom_components" / "home_keeper_media"
)
_STRINGS = _COMPONENT / "strings.json"
_TRANSLATIONS = _COMPONENT / "translations"

# A value that is the same in English on purpose: the name of the product.
_INTENTIONALLY_IDENTICAL = {"config.step.user.title"}
#: The words that the language also has.
_SAME_WORD = {
    "ca": {"Document", "Format", "Notes"},
    "cs": {"Limit"},
    "da": {"Format", "Note", "Person", "Status"},
    "de": {"Barcode", "Format", "Genres", "Name", "Person", "Status"},
    "fi": {"Media"},
    "fr": {"Document", "Format", "Genres", "Note", "Notes"},
    "it": {"Area", "Media"},
    "nb": {"Format", "Person", "Status"},
    "nl": {"Genres", "Media", "Status"},
    "pl": {"Format", "Limit", "Media", "Status"},
    "pt-BR": {"Status"},
    "sv": {"Format", "Person", "Status"},
}

#: The languages of Home Keeper, and English.
LANGUAGES = {
    *("ca", "cs", "da", "de", "en", "es", "fi", "fr", "it"),
    *("nb", "nl", "pl", "pt-BR", "ru", "sv", "uk", "zh-Hans"),
}


def _flatten(obj, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.update(_flatten(value, f"{prefix}.{key}" if prefix else key))
    elif isinstance(obj, str):
        out[prefix] = obj
    return out


def _placeholders(value: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", value))


def _load(path: Path) -> dict[str, str]:
    return _flatten(json.loads(path.read_text(encoding="utf-8")))


_SOURCE = _load(_STRINGS)
_LOCALE_FILES = sorted(p for p in _TRANSLATIONS.glob("*.json"))
_NON_EN = [p for p in _LOCALE_FILES if p.stem != "en"]


def test_every_language_has_a_file():
    assert {path.stem for path in _LOCALE_FILES} == LANGUAGES


def test_strings_and_en_are_identical():
    assert json.loads(_STRINGS.read_text(encoding="utf-8")) == json.loads(
        (_TRANSLATIONS / "en.json").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("path", _NON_EN, ids=lambda p: p.stem)
def test_key_parity(path: Path):
    locale = _load(path)
    assert set(locale) == set(_SOURCE), (
        f"{path.stem}: key mismatch "
        f"(missing={set(_SOURCE) - set(locale)}, extra={set(locale) - set(_SOURCE)})"
    )


@pytest.mark.parametrize("path", _NON_EN, ids=lambda p: p.stem)
def test_placeholder_parity(path: Path):
    locale = _load(path)
    for key, src_value in _SOURCE.items():
        assert _placeholders(locale[key]) == _placeholders(src_value), (
            f"{path.stem}: placeholder mismatch for '{key}'"
        )


@pytest.mark.parametrize("path", _NON_EN, ids=lambda p: p.stem)
def test_no_untranslated_leaks(path: Path):
    locale = _load(path)
    leaks = [
        key
        for key, src_value in _SOURCE.items()
        if locale[key] == src_value
        and key not in _INTENTIONALLY_IDENTICAL
        and src_value not in _SAME_WORD.get(path.stem, ())
    ]
    assert not leaks, f"{path.stem}: untranslated (identical to English): {leaks}"
