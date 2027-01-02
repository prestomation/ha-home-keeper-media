"""The replies of TMDB as data for an item. Each movie here is invented."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import tmdb
from custom_components.home_keeper_media.core.fields import MAX_LONG, MAX_TITLE
from custom_components.home_keeper_media.core.lookup import Content, Found
from custom_components.home_keeper_media.core.models import check_item

MOVIE = {
    "id": 900001,
    "title": "Die Nachtfähre",
    "original_title": "Night Ferry",
    "release_date": "1998-03-12",
    "overview": " A ferry leaves late. ",
    "genres": [{"id": 1, "name": "Drama"}, {"id": 2, "name": "Mystery"}],
    "runtime": 104,
    "poster_path": "/nightferry.jpg",
    "credits": {
        "cast": [{"name": "Ada Lund"}, {"name": "Ada Lund"}, {"name": "Ben Ost"}],
        "crew": [
            {"name": "Mira Voss", "job": "Director"},
            {"name": "Tom Reed", "job": "Writer"},
        ],
    },
}
COLLECTION = {
    "id": 910001,
    "name": "The Lantern Trilogy",
    "overview": "3 movies.",
    "poster_path": "/lantern.png",
    "parts": [
        {"title": "Lantern 3"},
        {"title": "Lantern 2", "release_date": "2004-01-01"},
        {"title": "Lantern 1", "release_date": "2001-01-01"},
    ],
}


def test_a_movie():
    assert tmdb.content(MOVIE) == Content(
        {
            "title": "Die Nachtfähre",
            "year": 1998,
            "description": "A ferry leaves late.",
            "genres": ["Drama", "Mystery"],
            "movie": {
                "original_title": "Night Ferry",
                "runtime": 104,
                "directors": ["Mira Voss"],
                "cast": ["Ada Lund", "Ben Ost"],
            },
        },
        "/nightferry.jpg",
    )


def test_a_collection_is_1_item_with_the_list_of_its_movies():
    content = tmdb.content(COLLECTION)
    assert content.poster == "/lantern.png"
    assert content.values == {
        "title": "The Lantern Trilogy",
        "year": None,
        "description": "3 movies.\n\nLantern 1 (2001)\nLantern 2 (2004)\nLantern 3",
        "genres": [],
        "movie": {"original_title": "", "runtime": None, "directors": [], "cast": []},
    }
    bare = tmdb.content(COLLECTION | {"overview": None})
    assert bare.values["description"].startswith("Lantern 1 (2001)")


@pytest.mark.parametrize("lost", ["", None, 3])
def test_the_original_title_is_used_if_there_is_no_other(lost):
    assert tmdb.content(MOVIE | {"title": lost}).values["title"] == "Night Ferry"
    row = {"id": 1, "name": lost, "original_name": "Serie"}
    assert tmdb.results({"results": [row]}, box_set=True)[0].title == "Serie"


def test_a_long_text_is_cut():
    long = {
        "title": "x" * 900,
        "overview": "y" * 30000,
        "genres": [{"name": f"{n}" * 300} for n in range(1, 40)],
        "credits": {"cast": [{"name": f"Actor {n}"} for n in range(30)]},
    }
    values = tmdb.content(long).values
    assert (len(values["title"]), len(values["description"])) == (MAX_TITLE, MAX_LONG)
    assert len(values["genres"]) == tmdb.MAX_NAMES
    assert len(values["genres"][0]) == 200
    assert values["movie"]["cast"][-1] == "Actor 11"


def test_results():
    row = {
        "id": 7,
        "title": "Night Ferry",
        "release_date": "1998-03-12",
        "overview": "A ferry.",
        "poster_path": "/a.jpg",
    }
    assert tmdb.results({"results": [row]}, box_set=False) == [
        Found("7", "Night Ferry", 1998, (), "A ferry.", "/a.jpg")
    ]
    (found,) = tmdb.results({"results": [row]}, box_set=True)
    assert (found.ref, found.box_set) == ("collection-7", True)
    (found,) = tmdb.results(
        {"results": [3, {}, row | {"id": 10**10 - 1}]}, box_set=False
    )
    assert found.ref == "9999999999"
    rows = [row | {"id": n} for n in range(1, 21)]
    found = tmdb.results({"results": rows}, box_set=False)
    assert [f.ref for f in found] == [str(n) for n in range(1, 11)]


@pytest.mark.parametrize("number", [0, -1, True, "7", 1.5, 10**10, None])
def test_a_result_with_no_usable_id_is_left_out(number):
    row = {"id": number, "title": "A"}
    assert tmdb.results({"results": [row, {"id": 2}, 3]}, box_set=False) == []


@pytest.mark.parametrize("reply", [None, [], "x", {}, {"results": None}, {"title": ""}])
def test_a_reply_of_another_shape(reply):
    assert tmdb.results(reply, box_set=False) == []
    assert tmdb.content(reply) is None


def test_odd_values_are_left_out():
    odd = MOVIE | {
        "runtime": 0,
        "release_date": "soon",
        "credits": [],
        "genres": [{"name": 3}, 4],
        "poster_path": "/../secret.jpg",
    }
    content = tmdb.content(odd)
    assert content.poster is None
    assert content.values["year"] is None
    assert content.values["genres"] == []
    assert content.values["movie"]["runtime"] is None
    assert content.values["movie"]["cast"] == []


_json = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=5),
    lambda inner: (
        st.lists(inner, max_size=3)
        | st.dictionaries(
            st.sampled_from([*MOVIE, *COLLECTION, "name", "job", "cast", "crew"]),
            inner,
            max_size=6,
        )
    ),
    max_leaves=20,
)


@given(_json)
def test_each_reply_gives_a_valid_item_or_nothing(reply):
    if (content := tmdb.content(reply)) is not None:
        check_item(content.values)
        json.dumps(content.values)
    for found in tmdb.results(reply, box_set=True):
        assert tmdb.record_path(found.ref)


@pytest.mark.parametrize(
    ("ref", "path"),
    [
        ("42", "movie/42"),
        ("collection-42", "collection/42"),
        ("0", None),
        ("", None),
        ("42/../account", None),
        ("42?x=1", None),
        ("42\n", None),
        ("٤٢", None),
        ("tt0042", None),
    ],
)
def test_record_path(ref, path):
    assert tmdb.record_path(ref) == path


@pytest.mark.parametrize(
    ("value", "good"),
    [
        ("/a-B_9.jpg", True),
        ("/a.webp", True),
        ("/a.svg", False),
        ("a.jpg", False),
        ("//evil.example/a.jpg", False),
        ("/a.jpg\n", False),
        (None, False),
    ],
)
def test_picture(value, good):
    assert tmdb.picture(value) == (value if good else None)


@pytest.mark.parametrize(
    ("language", "tag"),
    [
        ("de", "de"),
        ("pt-BR", "pt-BR"),
        ("zh-Hans", "zh-CN"),
        ("zh-Hant", "zh-TW"),
        ("nb", "no"),
        ("nn", "no"),
        ("es-419", "es-MX"),
        ("sr-Latn", "sr"),
        ("gsw", "gs"),
        ("", "en"),
        ("DE", "en"),
    ],
)
def test_language_tag(language, tag):
    assert tmdb.language_tag(language) == tag


def test_token_error():
    assert tmdb.token_error("0123456789abcdef0123456789ABCDEF") == "use_read_token"
    for bad in ("", "a" * 39, "a" * 2001, "a" * 40 + "\n", "a" * 39 + " ", "ü" * 50):
        assert tmdb.token_error(bad) == "invalid_token"
    assert tmdb.token_error("aB3._-" * 8) is None
    assert tmdb.token_error("a" * 40) is tmdb.token_error("a" * 2000) is None


# ── The answer to a request ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "with_token", "key"),
    [
        (200, True, None),
        (404, True, None),
        (404, False, None),
        (429, True, "lookup_busy"),
        (429, False, "lookup_busy"),
        (401, True, "lookup_refused"),
        (403, True, "lookup_refused"),
        (401, False, "lookup_bad_reply"),
        (403, False, "lookup_bad_reply"),
        (302, True, "lookup_bad_reply"),
        (500, True, "lookup_bad_reply"),
    ],
)
def test_what_a_status_means(status, with_token, key):
    assert tmdb.status_error(status, with_token=with_token) == key


@given(st.integers(100, 999), st.booleans())
def test_only_2_answers_ask_for_a_new_token(status, with_token):
    """A wrong "refused" would stop the background and ask the user for no reason."""
    key = tmdb.status_error(status, with_token=with_token)
    assert (key == "lookup_refused") == (with_token and status in (401, 403))
    assert (key is None) == (status in (200, 404))


@pytest.mark.parametrize(
    ("header", "seconds"),
    [
        ("30", 30),
        ("0", 1),
        ("000000000030", 30),
        ("600", 600),
        ("601", 600),
        ("9" * 9000, 600),
        ("", 10),
        ("-5", 10),
        ("soon", 10),
        ("٣", 10),
        ("Wed, 21 Oct 2026 07:28:00 GMT", 10),
    ],
)
def test_how_long_to_wait(header, seconds):
    assert tmdb.busy_seconds(header) == seconds


@given(st.text() | st.integers().map(str))
def test_each_header_gives_a_wait_within_the_limits(header):
    assert 1 <= tmdb.busy_seconds(header) <= tmdb.MAX_BUSY


@pytest.mark.parametrize(
    ("date", "year"),
    [
        ("2200-01-01", 2200),
        ("2201-01-01", None),
        ("2999-01-01", None),
        ("1000-01-01", 1000),
        ("0999-01-01", None),
        ("1998", None),
        ("", None),
    ],
)
def test_a_year_has_the_range_of_an_item(date, year):
    record = {"id": 1, "title": "A", "release_date": date}
    assert tmdb.content(record).values["year"] == year
    (found,) = tmdb.results({"results": [record]}, box_set=False)
    assert found.year == year


@given(st.dates().map(str), st.integers() | st.booleans() | st.floats())
def test_each_date_and_runtime_gives_a_valid_item(date, runtime):
    record = {"title": "A", "release_date": date, "runtime": runtime}
    check_item(tmdb.content(record).values)
