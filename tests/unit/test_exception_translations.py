"""Drift guard for the ``exception-translations`` quality-scale rule (no HA).

Platinum integrations raise *localizable* exceptions: every user-facing
``ServiceValidationError`` / ``HomeAssistantError`` must be constructed with a
``translation_key`` (plus ``translation_domain``) rather than a bare English
string, and that key must exist under ``exceptions`` in ``strings.json``.

This pure-AST check fails the build if someone adds a bare-string raise or a
``translation_key`` with no matching strings.json entry, so the rule can't
silently regress.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

_COMPONENT = (
    Path(__file__).resolve().parents[2] / "custom_components" / "home_keeper_media"
)
# Exception types that surface to the user and therefore must be translatable.
_TRANSLATABLE = {"ServiceValidationError", "HomeAssistantError"}


def _raise_calls() -> list[tuple[str, int, ast.Call]]:
    """Every ``raise <TranslatableError>(...)`` call in the component source."""
    found: list[tuple[str, int, ast.Call]] = []
    for path in sorted(_COMPONENT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                continue
            func = node.exc.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if name in _TRANSLATABLE:
                found.append((path.name, node.lineno, node.exc))
    return found


def _kwarg(call: ast.Call, name: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def test_user_facing_raises_use_translation_keys() -> None:
    """No bare-string raises: each must pass translation_domain + translation_key."""
    offenders = [
        f"{file}:{line}"
        for file, line, call in _raise_calls()
        if _kwarg(call, "translation_key") is None
        or _kwarg(call, "translation_domain") is None
    ]
    assert not offenders, (
        "User-facing exceptions must use translation_domain + translation_key "
        f"(exception-translations rule); offenders: {offenders}"
    )


def test_translation_keys_exist_in_strings() -> None:
    """Every translation_key raised must have an entry under strings.json exceptions."""
    strings = json.loads((_COMPONENT / "strings.json").read_text(encoding="utf-8"))
    defined = set(strings.get("exceptions", {}))
    missing = sorted(
        {
            key.value
            for _, _, call in _raise_calls()
            if isinstance((key := _kwarg(call, "translation_key")), ast.Constant)
            and key.value not in defined
        }
    )
    assert not missing, (
        f"translation_key(s) missing from strings.json exceptions: {missing}"
    )


def _media_errors() -> list[tuple[str, set[str]]]:
    """``(key, placeholders)`` of each ``MediaError(...)`` in the source."""
    nouns = ("room", "bookcase", "shelf", "item", "copy", "loan")
    found: list[tuple[str, set[str]]] = []
    for path in sorted(_COMPONENT.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or ast.unparse(node.func) != "MediaError":
                continue
            names = {str(kw.arg) for kw in node.keywords}
            key = node.args[0]
            if isinstance(key, ast.Constant):
                found.append((key.value, names))
                continue
            text = ast.unparse(key)
            assert text.startswith("f'{NOUNS[section]}_"), text
            tail = text.removeprefix("f'{NOUNS[section]}").removesuffix("'")
            some = nouns if tail == "_not_found" else nouns[:3]
            found += [(f"{noun}{tail}", names) for noun in some]
    return found


@pytest.mark.skipif(
    "mutants" in Path(__file__).parts, reason="mutmut rewrites the source of the core"
)
def test_each_media_error_has_a_text_with_its_placeholders() -> None:
    texts = json.loads((_COMPONENT / "strings.json").read_text(encoding="utf-8"))[
        "exceptions"
    ]
    errors = _media_errors()
    assert {"import_double", "document_unknown_kind", "copy_not_found"} <= {
        key for key, _ in errors
    }
    for key, names in errors:
        assert set(re.findall(r"{(\w+)}", texts[key]["message"])) == names, key


@pytest.mark.skipif(
    "mutants" in Path(__file__).parts, reason="mutmut rewrites the source of the core"
)
def test_each_text_has_a_use() -> None:
    source = "".join(p.read_text(encoding="utf-8") for p in _COMPONENT.rglob("*.py"))
    used = {key for key, _ in _media_errors()}
    texts = json.loads((_COMPONENT / "strings.json").read_text(encoding="utf-8"))
    unused = [
        k for k in texts["exceptions"] if k not in used and f'"{k}"' not in source
    ]
    assert unused == []
