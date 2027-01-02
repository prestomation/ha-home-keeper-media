"""The replies of TMDB as data for an item, and the form of a token.

``tmdb_client.py`` reads TMDB, and this module reads the JSON. A reply can have any
shape, so a value that is not correct is left out, and a text that is too long is cut.

A record is a movie or a collection, such as a trilogy. The id of a movie is its
number, and the id of a collection is ``collection-<number>``. A collection is 1 item,
as a box set is. TMDB gives no year, no directors and no runtime for it. Its
description has the list of its movies.
"""

from __future__ import annotations

import re
from http import HTTPStatus
from typing import Any

from .fields import MAX_LONG, MAX_SHORT, MAX_TITLE, Check, MediaError
from .lookup import Content, Found
from .models import ITEM_FIELDS, KIND_MOVIE, KINDS, Record

MAX_RESULTS = 10
_MOVIE = KINDS[KIND_MOVIE].fields
MAX_CAST = 12
MAX_NAMES = 20
#: The seconds to wait if the answer "too many requests" gives no time, and the most.
BUSY = 10
MAX_BUSY = 600
_ID = re.compile(r"(collection-)?([1-9][0-9]{0,9})")
_PICTURE = re.compile(r"/[A-Za-z0-9_-]{1,100}\.(?:jpg|jpeg|png|webp)")
#: A key of the old interface has 32 hexadecimal digits. The client needs the token.
_API_KEY = re.compile(r"[0-9a-fA-F]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9_.-]{40,2000}")
_TAG = re.compile(r"([a-z]{2})(?:-([A-Z]{2}))?")
#: The languages that TMDB names in another way.
_LANGUAGES = {
    "zh-Hans": "zh-CN",
    "zh-Hant": "zh-TW",
    "nb": "no",
    "nn": "no",
    "es-419": "es-MX",
}


def language_tag(language: str) -> str:
    """The language of TMDB for a language of Home Assistant."""
    tag = _LANGUAGES.get(language, language)
    if _TAG.fullmatch(tag):
        return tag
    short = tag[:2]
    return short if _TAG.fullmatch(short) else "en"


def token_error(token: str) -> str | None:
    """The form error of a token, or None. It looks only at the form of the text."""
    if _API_KEY.fullmatch(token):
        return "use_read_token"
    return None if _TOKEN.fullmatch(token) else "invalid_token"


def record_path(ref: str) -> str | None:
    """The path of a record below ``/3/``, or None for an id that TMDB cannot have."""
    found = _ID.fullmatch(ref)
    if found is None:
        return None
    return f"{'collection' if found[1] else 'movie'}/{found[2]}"


def picture(value: Any) -> str | None:
    """The name of a picture that is safe in an address."""
    good = isinstance(value, str) and _PICTURE.fullmatch(value)
    return value if good else None


# ── The answer to a request ──────────────────────────────────────────────────


def status_error(status: int, *, with_token: bool) -> str | None:
    """The key of the error for a status, or None for a reply that says something.

    None is for a good reply, and for a record that TMDB does not have. Only a request
    *with_token* can have a wrong token.
    """
    if status in (HTTPStatus.OK, HTTPStatus.NOT_FOUND):
        return None
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        return "lookup_busy"
    if with_token and status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        return "lookup_refused"
    return "lookup_bad_reply"


def busy_seconds(retry_after: str) -> int:
    """How long no request goes out after the answer "too many requests".

    *retry_after* is the text of that header. It can be empty, a date or damaged.
    """
    if not re.fullmatch("[0-9]+", retry_after):
        return BUSY
    # Python refuses to read a number with thousands of digits.
    digits = retry_after.lstrip("0")[:9] or "1"
    return min(int(digits), MAX_BUSY)


# ── Values of a reply ────────────────────────────────────────────────────────


def _text(value: Any, limit: int = MAX_TITLE) -> str:
    return value.strip()[:limit].strip() if isinstance(value, str) else ""


def _checked(check: Check, value: Any) -> Any:
    """A value that an item can have, or None."""
    try:
        return check(value, "")
    except MediaError:
        return None


def _year(value: Any) -> int | None:
    found = re.match("[0-9]{4}(?=-)", value) if isinstance(value, str) else None
    year: int | None = _checked(ITEM_FIELDS["year"], int(found[0]) if found else None)
    return year


def _records(value: Any) -> list[Record]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _names(value: Any, limit: int = MAX_NAMES) -> list[str]:
    names = [_text(record.get("name"), MAX_SHORT) for record in _records(value)]
    return list(dict.fromkeys(name for name in names if name))[:limit]


def _title(record: Record) -> str:
    """The title, or the original title if there is none in the language."""
    names = ("title", "name", "original_title", "original_name")
    return next((text for name in names if (text := _text(record.get(name)))), "")


# ── Replies ──────────────────────────────────────────────────────────────────


def results(reply: Any, *, box_set: bool) -> list[Found]:
    """The results in a reply of ``/search/movie`` or ``/search/collection``."""
    found = []
    for record in _records(reply.get("results") if isinstance(reply, dict) else None):
        number = record.get("id")
        title = _title(record)
        if type(number) is not int or not 0 < number < 10**10 or not title:
            continue
        found.append(
            Found(
                ref=f"collection-{number}" if box_set else str(number),
                title=title,
                year=_year(record.get("release_date")),
                overview=_text(record.get("overview"), MAX_LONG),
                poster=picture(record.get("poster_path")),
                box_set=box_set,
            )
        )
    return found[:MAX_RESULTS]


def content(reply: Any) -> Content | None:
    """The details in a reply of ``/movie/<id>`` or ``/collection/<id>``.

    The reply of a movie has its credits too. None is a reply that cannot be read.
    """
    if not isinstance(reply, dict) or not (title := _title(reply)):
        return None
    credits_ = reply.get("credits")
    credits_ = credits_ if isinstance(credits_, dict) else {}
    crew = [r for r in _records(credits_.get("crew")) if r.get("job") == "Director"]
    overview = _text(reply.get("overview"), MAX_LONG)
    movies = _movies(reply.get("parts"))
    return Content(
        values={
            "title": title,
            "year": _year(reply.get("release_date")),
            "description": _text(
                "\n\n".join(filter(None, (overview, movies))), MAX_LONG
            ),
            "genres": _names(reply.get("genres")),
            KIND_MOVIE: {
                "original_title": _text(reply.get("original_title")),
                "runtime": _checked(_MOVIE["runtime"], reply.get("runtime")),
                "directors": _names(crew),
                "cast": _names(credits_.get("cast"), MAX_CAST),
            },
        },
        poster=picture(reply.get("poster_path")),
    )


def _movies(parts: Any) -> str:
    """The movies of a collection, 1 on each line, the oldest first."""
    rows = []
    for record in _records(parts):
        if title := _title(record):
            year = _year(record.get("release_date"))
            rows.append((year or 9999, title, f"{title} ({year})" if year else title))
    return "\n".join(line for _, _, line in sorted(rows))
