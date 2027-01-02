"""Checks for the input of a caller. Each one returns the value to store."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

MAX_NAME = 100
MAX_SHORT = 200
MAX_TITLE = 500
MAX_NOTE = 2000
MAX_LONG = 20000
MAX_LIST = 50
MAX_ORDER = 1_000_000
MAX_MONEY = 1_000_000_000
MAX_TIMES = 1000

Check = Callable[[Any, str], Any]


class MediaError(ValueError):
    """Input that the integration refuses.

    ``key`` is a key in ``strings.json`` ``exceptions``, and ``placeholders`` fill its
    message.
    """

    def __init__(self, key: str, **placeholders: Any) -> None:
        super().__init__(key)
        self.key = key
        self.placeholders = {name: str(value) for name, value in placeholders.items()}


def text(value: Any, field: str, max_len: int, *, required: bool = False) -> str:
    """A trimmed string of at most *max_len* characters."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise MediaError("invalid_field", field=field)
    out: str = value.strip()
    if required and not out:
        raise MediaError("field_required", field=field)
    if len(out) > max_len:
        raise MediaError("field_too_long", field=field, max=max_len)
    return out


def str_list(value: Any, field: str) -> list[str]:
    """A list of distinct, trimmed strings in the order of the input."""
    if value is None:
        return []
    if not isinstance(value, list | tuple):
        raise MediaError("invalid_field", field=field)
    entries = [text(entry, field, MAX_SHORT) for entry in value]
    out = list(dict.fromkeys(entry for entry in entries if entry))
    if len(out) > MAX_LIST:
        raise MediaError("field_too_long", field=field, max=MAX_LIST)
    return out


def str_map(value: Any, field: str) -> dict[str, str]:
    """A map of short texts. An entry with an empty value is left out."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise MediaError("invalid_field", field=field)
    if len(value) > MAX_LIST:
        raise MediaError("field_too_long", field=field, max=MAX_LIST)
    out = {
        text(key, field, MAX_SHORT, required=True): text(entry, field, MAX_SHORT)
        for key, entry in value.items()
    }
    return {key: entry for key, entry in out.items() if entry}


def boolean(value: Any, field: str) -> bool:
    """A bool. A string or a number is refused."""
    if not isinstance(value, bool):
        raise MediaError("invalid_field", field=field)
    return value


def integer(value: Any, field: str, *, low: int, high: int) -> int:
    """An int from *low* to *high*."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int):
        raise MediaError("invalid_field", field=field)
    if not low <= value <= high:
        raise MediaError("out_of_range", field=field, low=low, high=high)
    return value


def money(value: Any, field: str) -> float | int | None:
    """A number from 0 up, or None. A whole number is an int."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise MediaError("invalid_field", field=field)
    if not math.isfinite(value):
        raise MediaError("invalid_field", field=field)
    if not 0 <= value <= MAX_MONEY:
        raise MediaError("out_of_range", field=field, low=0, high=MAX_MONEY)
    return int(value) if float(value).is_integer() else value


def iso_date(value: Any, field: str) -> str | None:
    """A ``YYYY-MM-DD`` string from a date or a string, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value.isoformat()[:10]
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            pass
    raise MediaError("invalid_date", field=field)


def timestamp(value: Any, field: str) -> str:
    """An ISO 8601 time with a time zone, in UTC, because the core sorts it as text."""
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            return parsed.astimezone(UTC).isoformat()
    except (TypeError, ValueError, OverflowError) as err:
        raise MediaError("invalid_date", field=field) from err
    raise MediaError("invalid_date", field=field)


def choice(value: Any, field: str, options: tuple[str, ...]) -> str:
    """One of *options*."""
    if not isinstance(value, str) or value not in options:
        raise MediaError("invalid_choice", field=field, options=", ".join(options))
    return value


def barcode(value: Any, field: str) -> str:
    """The digits of an EAN or UPC code, or an empty string.

    Spaces and hyphens are removed. The last digit is a check digit, and it must fit.
    """
    code = re.sub(r"[\s-]", "", text(value, field, MAX_SHORT))
    if not code:
        return ""
    if not re.fullmatch(r"[0-9]{8}|[0-9]{12,14}", code):
        raise MediaError("invalid_barcode")
    digits = [int(digit) for digit in reversed(code)]
    if (sum(digits[0::2]) + 3 * sum(digits[1::2])) % 10:
        raise MediaError("invalid_barcode")
    return code


def name_key(name: str) -> str:
    """The key that compares 2 names. A name with only signs is its own key."""
    return fold(name) or name


def fold(value: Any) -> str:
    """A key for a loose comparison of text: no accents, case or punctuation."""
    if not isinstance(value, str):
        return ""
    # 1 step can make a character that the other step changes, so each one runs 2 times.
    for _ in range(2):
        value = unicodedata.normalize("NFKD", value.casefold())
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(re.findall(r"[^\W_]+", value))


# ── Checks with a limit ──────────────────────────────────────────────────────


def text_of(max_len: int, *, required: bool = False) -> Check:
    """A check for a text field."""
    return lambda value, field: text(value, field, max_len, required=required)


def id_or_none(value: Any, field: str) -> str | None:
    """An id, or None for an empty value."""
    return text(value, field, MAX_SHORT) or None


def int_of(low: int, high: int) -> Check:
    """A check for a number field that can be empty."""
    return lambda value, field: (
        None if value is None else integer(value, field, low=low, high=high)
    )


def count_of(high: int) -> Check:
    """A check for a number from 0 to *high*."""
    return lambda value, field: integer(value, field, low=0, high=high)


def choice_of(options: tuple[str, ...]) -> Check:
    """A check for a field with a fixed list of values."""
    return lambda value, field: choice(value, field, options)


def choice_or_none(options: tuple[str, ...]) -> Check:
    """Like :func:`choice_of`, and an empty value is None."""
    return lambda value, field: (
        None if value in (None, "") else choice(value, field, options)
    )
