"""What a lookup fills in an item, and what belongs to the user."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest
from core_support import NOW, check_events, context, item_fields
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import (
    content,
    document,
    lookup,
    marks,
    models,
    transfer,
)
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import Content, Ref
from custom_components.home_keeper_media.core.projections import View

REF = Ref("tmdb", "7")
OTHER = Ref("tmdb", "8")
FILE = "tmdb-" + "a" * 32 + ".jpg"
FILE_2 = "tmdb-" + "b" * 32 + ".jpg"
OWN = "own-" + "c" * 32 + ".jpg"
VALUES = {
    "title": "Night Ferry",
    "year": 1998,
    "description": "A ferry leaves late.",
    "genres": ["Drama"],
    "movie": {
        "original_title": "Nattfergen",
        "runtime": 104,
        "directors": ["Mira Voss"],
        "cast": ["Ada Lund"],
    },
}
NEWER = {
    "title": "The Night Ferry",
    "year": 1999,
    "description": "New text.",
    "genres": [],
    "movie": {"original_title": "", "runtime": 105, "directors": [], "cast": ["Ben"]},
}


def reading(values=VALUES, ref=REF, poster=FILE, due=False, language="en"):
    return content.Reading(ref, Content(values), language, poster, due)


def later(days: float) -> str:
    return (datetime.fromisoformat(NOW) + timedelta(days=days)).isoformat()


def refused(call, *args, **kwargs):
    with pytest.raises(MediaError) as info:
        call(*args, **kwargs)
    return info.value.key, info.value.placeholders


def checked(change):
    """Each change can be saved and read again, and its events are declared."""
    check_events(change)
    assert document.load(json.loads(json.dumps(change.state))) == change.state
    return change


def added(data=None, **kwargs):
    empty = models.empty_state()
    change = content.add_item(empty, data or {}, reading(**kwargs), context())
    return checked(change)


def item(state, key="n1"):
    return state["items"][key]


def row(state, key="n1"):
    return state["local"]["lookup"][key]


def same(new, old):
    """Whether the store has nothing to save."""
    return all(new[name] is old[name] for name in old)


def changed(change):
    return [event.data["changed"] for event in change.events]


# ── Add ──────────────────────────────────────────────────────────────────────


def test_add_an_item_with_all_its_content():
    change = added()
    got = item(change.state)
    assert change.record == got
    assert [e.name for e in change.events] == ["item_added"]
    assert got["refs"] == {"tmdb": "7"}
    assert got["kinds"] == {"movie": VALUES["movie"]}
    for name in ("title", "year", "description", "genres"):
        assert got[name] == VALUES[name]
    kept = row(change.state)
    assert set(kept["filled"]) == set(lookup.TMDB.fields)
    assert all(len(value) == 16 for value in kept["filled"].values())
    assert {k: v for k, v in kept.items() if k != "filled"} == {
        "source": "tmdb",
        "id": "7",
        "language": "en",
        "at": NOW,
        "tried": "",
        "fails": 0,
        "poster": FILE,
        "poster_due": False,
    }


def test_no_text_of_the_source_is_beside_the_item():
    text = json.dumps(row(added().state))
    for word in ("Ferry", "Drama", "Mira"):
        assert word not in text


def test_the_values_of_the_caller_win():
    data = {"title": "My title", "genres": ["Sea"], "movie": {"cast": ["Me"]}}
    state = added(data | {"year": None, "description": ""}).state
    got = item(state)
    assert (got["title"], got["genres"]) == ("My title", ["Sea"])
    assert got["kinds"]["movie"] == VALUES["movie"] | {"cast": ["Me"]}
    # An empty value is no value.
    assert (got["year"], got["description"]) == (1998, VALUES["description"])
    mine = {name for name, mark in row(state)["filled"].items() if mark == ""}
    assert mine == {"title", "genres", "movie.cast"}
    state = content.fill(state, "n1", reading(NEWER), context()).state
    got = item(state)
    assert (got["title"], got["genres"]) == ("My title", ["Sea"])
    assert got["kinds"]["movie"]["cast"] == ["Me"]
    assert got["year"] == 1999


def test_a_title_of_the_source_follows_the_source():
    state = content.fill(added().state, "n1", reading(NEWER), context()).state
    assert item(state)["title"] == "The Night Ferry"


def test_an_item_of_another_kind_is_refused():
    data = {"kind": "other", "other": {"label": "Vinyl"}}
    args = (models.empty_state(), data, reading(), context())
    assert refused(content.add_item, *args) == ("lookup_kind", {"kind": "other"})


def test_add_checks_the_data_of_the_caller():
    args = (models.empty_state(), {"nope": 1}, reading(), context())
    assert refused(content.add_item, *args) == ("unknown_field", {"field": "nope"})


# ── Fill ─────────────────────────────────────────────────────────────────────


def typed(data):
    return tr.add_item(models.empty_state(), data, context()).state


def test_link_an_item_that_the_user_typed():
    state = typed({"title": "night ferry", "year": 1997})
    change = checked(content.fill(state, "n1", reading(), context(), link=True))
    got = item(change.state)
    assert (got["title"], got["year"]) == ("night ferry", 1997)
    assert got["description"] == VALUES["description"]
    assert changed(change) == [["description", "genres", "refs", "kinds", "poster"]]
    assert change.record == got
    (event,) = change.events
    assert (event.name, event.data["id"], event.data["kind"]) == (
        "item_updated",
        "n1",
        "movie",
    )


def test_a_renewal_changes_only_the_values_of_the_lookup():
    state = added().state
    state = tr.update_item(
        state, "n1", {"description": "Mine", "genres": []}, context(now=later(1))
    ).state
    newer = reading(NEWER | {"genres": ["Sea"]}, poster=FILE_2)
    now = context(now=later(150))
    change = checked(content.fill(state, "n1", newer, now))
    got = item(change.state)
    assert got["description"] == "Mine"
    # The user emptied this field, so it stays empty.
    assert got["genres"] == []
    assert got["year"] == 1999
    assert got["kinds"]["movie"]["runtime"] == 105
    assert got["kinds"]["movie"]["original_title"] == ""
    assert got["updated_at"] == item(state)["updated_at"]
    assert row(change.state)["at"] == later(150)
    assert row(change.state)["poster"] == FILE_2
    # An empty field of the source can get a value later.
    assert "movie.directors" not in row(change.state)["filled"]
    again = reading(VALUES, poster=FILE_2)
    got = item(content.fill(change.state, "n1", again, now).state)
    assert got["kinds"]["movie"]["directors"] == ["Mira Voss"]
    assert (got["description"], got["genres"]) == ("Mine", [])


def test_a_renewal_with_the_same_content_has_no_event():
    change = content.fill(added().state, "n1", reading(), context(now=later(150)))
    assert change.events == ()
    assert row(change.state)["at"] == later(150)


def test_a_new_poster_is_in_the_event():
    state = added().state
    change = content.fill(state, "n1", reading(poster=FILE_2), context())
    assert changed(change) == [["poster"]]
    state = content.set_poster(state, "n1", OWN).state
    assert content.fill(state, "n1", reading(poster=FILE_2), context()).events == ()


def test_the_old_record_does_not_replace_a_new_link():
    state = added().state
    state = tr.update_item(state, "n1", {"refs": {"tmdb": "8"}}, context()).state
    change = content.fill(state, "n1", reading(NEWER), context())
    assert same(change.state, state)
    assert (change.events, change.record) == ((), item(state))


def test_a_new_link_gives_an_empty_field_a_value_again():
    state = added().state
    state = tr.update_item(state, "n1", {"genres": []}, context()).state
    state = content.remove_poster(state, "n1").state
    newer = reading(NEWER | {"genres": ["Sea"]}, ref=OTHER, poster=FILE_2)
    got = content.fill(state, "n1", newer, context(), link=True).state
    assert item(got)["genres"] == ["Sea"]
    assert item(got)["refs"] == {"tmdb": "8"}
    assert row(got)["poster"] == FILE_2
    assert "poster" not in row(got)["filled"]


def test_a_poster_that_did_not_come_is_asked_for_later():
    state = content.fill(
        added().state, "n1", reading(poster="", due=True), context(now=later(1))
    ).state
    assert row(state)["tried"] == later(1)
    langs = {"tmdb": "en"}
    hour = 1 / 24
    assert content.plan(state, later(1 + 0.9 * hour), langs).read == ()
    assert content.plan(state, later(1 + hour), langs).read == ("n1",)
    # The poster does not come again, so the next pause is longer.
    again = reading(poster="", due=True)
    state = content.fill(state, "n1", again, context(now=later(2))).state
    assert content.plan(state, later(2 + 3.9 * hour), langs).read == ()
    assert content.plan(state, later(2 + 4 * hour), langs).read == ("n1",)
    state = content.fill(state, "n1", reading(), context(now=later(3))).state
    assert (row(state)["tried"], row(state)["fails"]) == ("", 0)


# ── Another kind ─────────────────────────────────────────────────────────────

VHS = {"kind": "other", "other": {"label": "VHS"}}


def other_kind(state, data=None):
    """Change the kind, and check that no second change is necessary."""
    change = checked(tr.update_item(state, "n1", VHS | (data or {}), context()))
    assert content.plan(change.state, NOW, EN) == content.Plan((), (), ())
    return change


def old_document(state=None):
    """What 0.1.0b2 to b5 stored after a change of the kind: all of the movie stays."""
    state = json.loads(json.dumps(state or added().state))
    state["items"]["n1"]["kind"] = "other"
    state["items"]["n1"]["kinds"]["other"] = {"label": "VHS"}
    return document.load(state)


def no_content(got):
    assert (got["kind"], got["refs"], got["year"]) == ("other", {}, None)
    assert (got["title"], got["description"], got["genres"]) == ("Night Ferry", "", [])
    assert got["kinds"]["movie"] == models.blank_kind("movie")
    assert got["kinds"]["other"] == {"label": "VHS"}


def test_a_new_kind_removes_the_link_and_its_content():
    change = other_kind(added().state)
    assert change.record == item(change.state)
    no_content(change.record)
    assert change.state["local"]["lookup"] == {}
    assert content.poster_files(change.state) == set()
    ((name, data),) = [(e.name, e.data) for e in change.events]
    assert (name, data["kind"]) == ("item_updated", "other")
    want = ["kind", "refs", "year", "description", "genres", "kinds", "poster"]
    assert sorted(data["changed"]) == sorted(want)
    # It is the same as to remove the link first.
    first = content.unlink_item(added().state, "n1").state
    assert tr.update_item(first, "n1", VHS, context()).state == change.state


def test_a_new_kind_keeps_what_the_user_typed():
    typed = {"description": "Mine", "movie": {"cast": ["Mine"]}}
    state = added({"refs": {"x": "1"}}).state
    state = tr.update_item(state, "n1", typed, context())
    state = content.set_poster(state.state, "n1", OWN).state
    change = other_kind(state, {"year": 1950})
    got = item(change.state)
    assert (got["refs"], got["year"], got["description"]) == ({"x": "1"}, 1950, "Mine")
    assert got["kinds"]["movie"]["cast"] == ["Mine"]
    assert (got["kinds"]["movie"]["runtime"], got["genres"]) == (None, [])
    assert content.poster_of(change.state, got) == (OWN, "own")
    assert content.poster_files(change.state) == {OWN}
    assert "poster" not in changed(change)[0]
    # The change back has no link either.
    back = tr.update_item(change.state, "n1", {"kind": "movie"}, context()).state
    assert marks.ref_of(item(back)) is None
    assert content.plan(back, NOW, EN) == content.Plan((), (), ())


def test_a_new_kind_for_an_item_with_no_link():
    state = tr.add_item(models.empty_state(), {"title": "A", "year": 1950}, context())
    change = other_kind(state.state)
    assert changed(change) == [["kind", "kinds"]]
    assert item(change.state)["year"] == 1950
    assert "lookup" not in change.state["local"]


@pytest.mark.parametrize("refs", [{"tmdb": "7"}, {"tmdb": "7", "x": "1"}])
def test_a_link_for_another_kind_is_refused(refs):
    wrong = ("lookup_kind", {"kind": "other"})
    empty = models.empty_state()
    data = VHS | {"title": "A", "refs": refs}
    assert refused(tr.add_item, empty, data, context()) == wrong
    assert refused(content.add_item, empty, VHS, reading(), context()) == wrong
    state = other_kind(added().state).state
    assert refused(tr.update_item, state, "n1", {"refs": refs}, context()) == wrong
    call = (content.fill, state, "n1", reading(), context())
    assert refused(*call, link=True) == wrong
    # A new record in the call that changes the kind.
    data = VHS | {"refs": {"tmdb": "8"}}
    assert refused(tr.update_item, added().state, "n1", data, context()) == wrong


def test_the_full_item_with_a_new_kind_is_no_error():
    """A caller can read an item, change the kind and send all of it."""
    change = other_kind(added().state, {"refs": {"tmdb": "7"}})
    no_content(item(change.state))


def test_a_new_kind_with_a_link_in_the_same_call():
    state = other_kind(added().state).state
    data = {"kind": "movie", "refs": {"tmdb": "8"}, "description": "Mine"}
    state = checked(tr.update_item(state, "n1", data, context())).state
    assert marks.ref_of(item(state)) == OTHER
    assert row(state)["filled"] == {"description": ""}
    assert content.plan(state, NOW, EN).read == ("n1",)
    got = item(content.fill(state, "n1", reading(NEWER, OTHER), context()).state)
    assert (got["description"], got["year"]) == ("Mine", 1999)


def test_a_late_reply_for_the_old_kind_writes_nothing():
    start = added().state
    state = other_kind(start).state
    change = content.fill(state, "n1", reading(NEWER), context())
    assert same(change.state, state)
    assert change.events == ()
    assert same(content.missed(state, {"n1": REF}, context()).state, state)
    for link in (True, False):
        call = (content.refresh, state, start, "n1", reading(), context())
        assert refused(*call, link=link)[0] == "lookup_changed"
    # An item with no link gets its first one, and the kind changes during the read.
    start = content.unlink_item(start, "n1").state
    state = other_kind(start).state
    call = (content.refresh, state, start, "n1", reading(), context())
    assert refused(*call, link=True)[0] == "lookup_kind"


@pytest.mark.parametrize("has_row", [True, False])
def test_an_old_document_loses_the_wrong_link_1_time(has_row):
    state = old_document()
    if not has_row:
        state["local"] = {}
    assert marks.ref_of(item(state)) is None
    assert (
        View(state, None, is_admin=True, today="2026-10-04").item(item(state))["ref"]
        is None
    )
    assert content.plan(state, NOW, EN) == content.Plan(("n1",), (), ())
    change = checked(content.tidy(state, NOW, EN))
    assert len(change.events) == 1
    assert change.record == {"read": []}
    assert item(change.state)["refs"] == {}
    if has_row:
        no_content(item(change.state))
    again = content.tidy(change.state, NOW, EN)
    assert (again.events, same(again.state, change.state)) == ((), True)


def test_the_wrong_link_of_an_old_document_does_not_come_back():
    """The kind changes back before the first pass."""
    change = tr.update_item(old_document(), "n1", {"kind": "movie"}, context())
    got = item(checked(change).state)
    assert (got["refs"], got["year"]) == ({}, None)
    assert got["kinds"]["movie"] == models.blank_kind("movie")
    assert not change.state["local"]["lookup"]


def old_file(**more):
    """The export of an old version, with the marks and the link of a wrong kind."""
    data = json.loads(json.dumps(transfer.build_export(old_document())))
    (exported,) = data["items"]
    assert (exported["refs"], exported["year"]) == ({"tmdb": "7"}, 1998)
    assert exported["lookup_marks"]
    data["items"] = [exported | more]
    return data


def imported_2_times(state, data):
    """The plan of the import. The second import of the same file changes nothing."""
    plan = transfer.plan_import(state, data, context("z"))
    assert plan.problems == []
    assert document.load(json.loads(json.dumps(plan.state))) == plan.state
    again = transfer.plan_import(plan.state, data, context("y", now=later(9)))
    assert (again.state, again.created, again.updated) == (plan.state, {}, {})
    return plan


def test_an_import_drops_a_link_for_another_kind():
    data = old_file(refs={"tmdb": "7", "x": "1"})
    plan = imported_2_times(models.empty_state(), data)
    got = item(plan.state)
    assert plan.created == {"items": 1}
    assert (got["title"], got["refs"], got["year"]) == ("Night Ferry", {"x": "1"}, None)
    assert not plan.state["local"].get("lookup")
    # The user changed the year after the lookup, so it stays.
    plan = imported_2_times(models.empty_state(), old_file(year=1950))
    assert item(plan.state)["year"] == 1950


def test_an_import_that_finds_the_item_without_its_wrong_link():
    here = tr.add_item(
        models.empty_state(), VHS | {"title": "Night Ferry"}, context("h")
    )
    plan = imported_2_times(here.state, old_file())
    assert list(plan.state["items"]) == ["h1"]
    assert plan.created == {}
    assert item(plan.state, "h1")["refs"] == {}


@pytest.mark.parametrize("refs", [{}, {"refs": {}}, {"refs": {"tmdb": "7"}}])
def test_an_import_that_changes_the_kind(refs):
    """It does the same as the service, and each value of the file is of the user."""
    data = VHS | {"id": "n1", "title": "Night Ferry", "genres": ["Drama"]} | refs
    data = {"format": 1, "items": [data | {"movie": {"runtime": 104}}]}
    plan = imported_2_times(added().state, data)
    got = item(plan.state)
    assert plan.updated == {"items": 1}
    assert (got["refs"], got["genres"], got["year"]) == ({}, ["Drama"], None)
    assert got["kinds"]["movie"] == models.blank_kind("movie") | {"runtime": 104}
    assert plan.state["local"]["lookup"] == {}
    assert content.poster_files(plan.state) == set()


def test_an_import_that_makes_a_movie_with_a_link():
    state = other_kind(added().state).state
    data = transfer.build_export(added().state)
    plan = imported_2_times(state, data)
    assert marks.ref_of(item(plan.state)) == REF
    assert set(row(plan.state)["filled"]) == {"title", "year"}
    assert marks.is_ours(item(plan.state), row(plan.state), "year")
    got = item(content.fill(plan.state, "n1", reading(NEWER), context()).state)
    assert (got["year"], got["description"]) == (1999, "New text.")


# ── Posters ──────────────────────────────────────────────────────────────────


def test_the_own_poster_wins_and_the_other_one_comes_back():
    state = added().state
    assert content.poster_of(state, item(state)) == (FILE, "tmdb")
    change = checked(content.set_poster(state, "n1", OWN))
    assert changed(change) == [["poster"]]
    state = change.state
    assert content.poster_of(state, item(state)) == (OWN, "own")
    assert content.poster_files(state) == {FILE, OWN}
    change = checked(content.remove_poster(state, "n1"))
    assert changed(change) == [["poster"]]
    state = change.state
    assert content.poster_of(state, item(state)) == (FILE, "tmdb")
    change = checked(content.remove_poster(state, "n1"))
    assert changed(change) == [["poster"]]
    state = change.state
    assert content.poster_of(state, item(state)) is None
    assert content.poster_files(state) == set()
    assert not marks.wants_poster(row(state), link=False)
    # It was the choice of the user, so a renewal does not bring it back.
    change = content.fill(state, "n1", reading(due=True), context())
    assert row(change.state)["poster"] == ""
    assert row(change.state)["poster_due"] is False
    assert change.events == ()
    change = content.remove_poster(state, "n1")
    assert same(change.state, state)
    assert (change.events, change.record) == ((), item(state))


def test_a_poster_for_an_item_with_no_link():
    state = typed({"title": "A"})
    assert same(content.remove_poster(state, "n1").state, state)
    change = checked(content.set_poster(state, "n1", OWN))
    assert not change.state["local"].get("lookup")
    assert refused(content.set_poster, state, "x", OWN)[0] == "item_not_found"
    assert refused(content.remove_poster, state, "x")[0] == "item_not_found"
    assert refused(content.set_poster, state, "n1", "")[1] == {"field": "poster"}


def test_lost_posters_are_asked_for_again():
    state = content.add_item(
        added().state, {}, reading(poster=FILE_2), context("m")
    ).state
    change = checked(content.lost_posters(state, {FILE, OWN}))
    assert (row(change.state)["poster"], row(change.state)["poster_due"]) == ("", True)
    assert row(change.state, "m1") == row(state, "m1")
    assert content.plan(change.state, NOW, {"tmdb": "en"}).read == ("n1",)
    # An earlier try does not delay it.
    late = content.missed(state, {"n1": REF}, context()).state
    late = content.lost_posters(late, {FILE}).state
    assert content.plan(late, NOW, {"tmdb": "en"}).read == ("n1",)
    assert same(content.lost_posters(state, {OWN}).state, state)
    empty = models.empty_state()
    assert same(content.lost_posters(empty, {FILE}).state, empty)


# ── Take the content out ─────────────────────────────────────────────────────


def test_unlink_removes_all_but_the_title_and_the_work_of_the_user():
    state = tr.update_item(added().state, "n1", {"genres": ["Mine"]}, context()).state
    state = content.set_poster(state, "n1", OWN).state
    refs = {"refs": {"tmdb": "7", "other": "x"}}
    state = tr.update_item(state, "n1", refs, context()).state
    change = checked(content.unlink_item(state, "n1"))
    got = item(change.state)
    assert got["title"] == "Night Ferry"
    assert (got["year"], got["description"]) == (None, "")
    assert got["genres"] == ["Mine"]
    assert got["kinds"]["movie"] == models.blank_kind("movie")
    assert got["refs"] == {"other": "x"}
    assert got["poster"] == OWN
    assert not change.state["local"].get("lookup")
    assert changed(change) == [["year", "description", "refs", "kinds"]]


def test_unlink_tells_that_the_poster_is_gone():
    change = content.unlink_item(added().state, "n1")
    assert changed(change)[0][-1] == "poster"
    state = typed({"title": "A"})
    change = content.unlink_item(state, "n1")
    assert same(change.state, state)
    assert change.events == ()


def test_remove_the_content_of_many_items():
    state = content.add_item(added().state, {}, reading(), context("m")).state
    state = tr.update_item(state, "n1", {"genres": ["Mine"]}, context()).state
    change = checked(content.remove_content(state, ["n1", "m1"]))
    assert [(e.name, e.data) for e in change.events] == [
        ("lookup_data_removed", {"items": 2})
    ]
    assert change.record == {"items": 2}
    got = item(change.state)
    assert (got["title"], got["year"], got["refs"]) == (
        "Night Ferry",
        1998,
        {"tmdb": "7"},
    )
    assert (got["description"], got["genres"]) == ("", ["Mine"])
    assert got["kinds"]["movie"] == models.blank_kind("movie")
    left = row(change.state)
    assert (left["at"], left["poster"], left["language"]) == ("", "", "")
    assert set(left["filled"]) == {"title", "year", "genres"}
    assert same(content.remove_content(state, []).state, state)
    # The content comes back after a new token, and the value of the user stays.
    got = item(content.fill(change.state, "n1", reading(NEWER), context()).state)
    assert (got["title"], got["year"], got["genres"]) == (
        "The Night Ferry",
        1999,
        ["Mine"],
    )


def test_a_removed_poster_stays_removed_after_the_content_goes():
    state = content.remove_poster(added().state, "n1").state
    state = content.remove_content(state, ["n1"]).state
    assert not marks.wants_poster(row(state), link=False)


def test_a_deleted_item_leaves_nothing():
    state = tr.delete_item(added().state, "n1").state
    assert state["local"] == {"lookup": {}}


# ── The plan ─────────────────────────────────────────────────────────────────

EN = {"tmdb": "en"}


@pytest.mark.parametrize(
    ("days", "languages", "remove", "read"),
    [
        (0, EN, False, False),
        (149.9, EN, False, False),
        (150, EN, False, True),
        (174.9, EN, False, True),
        (175, EN, True, True),
        (0, {"tmdb": "de"}, False, True),
        (0, {}, True, False),
        (175, {}, True, False),
        # The clock was wrong: nothing goes away, but the content is read again.
        (-0.9, EN, False, False),
        (-1, EN, False, True),
        (-400, EN, False, True),
    ],
)
def test_plan_by_age_language_and_key(days, languages, remove, read):
    plan = content.plan(added().state, later(days), languages)
    assert plan == content.Plan((), ("n1",) if remove else (), ("n1",) if read else ())


def test_plan_after_a_change_of_the_links():
    state = added().state
    other = tr.update_item(state, "n1", {"refs": {"tmdb": "8"}}, context()).state
    assert content.plan(other, NOW, EN) == content.Plan((), ("n1",), ("n1",))
    none = tr.update_item(state, "n1", {"refs": {}}, context()).state
    assert content.plan(none, NOW, EN) == content.Plan(("n1",), (), ())
    bare = typed({"title": "A", "refs": {"tmdb": "7"}})
    assert content.plan(bare, NOW, EN) == content.Plan((), (), ("n1",))
    assert content.plan(bare, NOW, {}) == content.Plan((), (), ())
    assert content.plan(typed({"title": "A"}), NOW, EN) == content.Plan((), (), ())


def test_plan_reads_the_items_with_no_content_first():
    state = added().state
    newer = context("m", now=later(-1))
    state = content.add_item(state, {}, reading(), newer).state
    data = {"title": "A", "refs": {"tmdb": "9"}}
    state = tr.add_item(state, data, context("z")).state
    assert content.plan(state, later(160), EN).read == ("z1", "m1", "n1")


def test_a_record_that_fails_waits():
    state = typed({"title": "A", "refs": {"tmdb": "7"}})
    missing = {"n1": REF, "gone": REF}
    change = checked(content.missed(state, missing, context()))
    assert change.events == ()
    assert row(change.state)["tried"] == NOW
    assert content.plan(change.state, later(0.9 / 24), EN).read == ()
    assert content.plan(change.state, later(1 / 24), EN).read == ("n1",)
    assert content.plan(change.state, later(-1), EN).read == ("n1",)
    twice = content.missed(change.state, missing, context()).state
    assert content.plan(twice, later(3.9 / 24), EN).read == ()
    assert content.plan(twice, later(4 / 24), EN).read == ("n1",)
    assert same(content.missed(state, {"n1": OTHER}, context()).state, state)
    # Another link does not wait.
    data = {"refs": {"tmdb": "8"}}
    other = tr.update_item(change.state, "n1", data, context()).state
    assert content.plan(other, NOW, EN).read == ("n1",)
    # It is another record, so the pause starts from the first one again.
    other = content.missed(other, {"n1": OTHER}, context()).state
    assert row(other)["fails"] == 1


def test_the_pauses():
    """There are some tries in the 25 days between the renewal and the removal."""
    hours = [content.pause_after(n) / timedelta(hours=1) for n in range(8)]
    assert hours == [1, 1, 4, 16, 64, 192, 192, 192]


def test_2_records_that_are_not_there():
    state = typed({"title": "A", "refs": {"tmdb": "7"}})
    data = {"title": "B", "refs": {"tmdb": "8"}}
    state = tr.add_item(state, data, context("m")).state
    for key, ref in (("n1", REF), ("m1", OTHER)):
        state = content.missed(state, {key: ref}, context()).state
    assert content.plan(state, NOW, EN).read == ()


def test_a_damaged_row_is_an_error():
    state = json.loads(json.dumps(added().state))
    row(state)["filled"]["title"] = 3
    assert refused(document.load, state) == (
        "document_damaged",
        {"section": "local.lookup.filled"},
    )


def test_a_row_from_another_version():
    state = json.loads(json.dumps(added().state))
    del row(state)["poster_due"]
    row(state)["new"] = 1
    state["local"]["lookup"]["gone"] = {}
    loaded = document.load(state)["local"]["lookup"]
    assert set(loaded) == {"n1"}
    assert (loaded["n1"]["poster_due"], loaded["n1"]["new"]) == (False, 1)


def test_tidy():
    state = content.add_item(added().state, {}, reading(), context("m")).state
    state = tr.update_item(state, "n1", {"refs": {}}, context()).state
    change = checked(content.tidy(state, later(175), EN))
    assert change.record == {"read": ["m1"]}
    assert [e.name for e in change.events] == ["item_updated", "lookup_data_removed"]
    assert set(change.state["local"]["lookup"]) == {"m1"}
    assert same(content.tidy(change.state, later(175), EN).state, change.state)
    empty = models.empty_state()
    assert same(content.tidy(empty, NOW, EN).state, empty)


# ── Export, import and replies ───────────────────────────────────────────────


def test_an_export_has_the_link_and_not_the_content():
    state = tr.update_item(added().state, "n1", {"genres": ["Mine"]}, context()).state
    state = content.set_poster(state, "n1", OWN).state
    data, left_out = View(state, None, is_admin=True, today="2026-10-04").export()
    (out,) = data["items"]
    assert out["refs"] == {"tmdb": "7"}
    assert (out["title"], out["year"], out["genres"]) == ("Night Ferry", 1998, ["Mine"])
    assert "description" not in out
    assert out["movie"] == {}
    assert "poster" not in out
    assert left_out == {"private_notes": 0, "lookup_content": 1, "own_posters": 1}
    # In the same home, the import takes nothing away.
    plan = transfer.plan_import(state, data, context("i"), ())
    assert (plan.state, plan.problems) == (state, [])
    # In another home, the link gives the content back.
    new = transfer.plan_import(models.empty_state(), data, context("i"), ()).state
    (key,) = new["items"]
    assert content.plan(new, NOW, EN).read == (key,)
    full = content.fill(new, key, reading(), context()).state["items"][key]
    assert full["description"] == VALUES["description"]
    assert full["genres"] == ["Mine"]


def test_the_reply_has_the_link_and_the_poster():
    state = added().state

    def shown():
        view = View(state, None, is_admin=False, today="2026-10-04")
        return view.item_detail("n1")

    url = "/api/home_keeper_media/posters/"
    assert shown()["ref"] == {"source": "tmdb", "id": "7"}
    assert (shown()["poster"], shown()["poster_source"]) == (url + FILE, "tmdb")
    state = content.set_poster(state, "n1", OWN).state
    assert (shown()["poster"], shown()["poster_source"]) == (url + OWN, "own")
    state = typed({"title": "A"})
    assert [shown()[k] for k in ("ref", "poster", "poster_source")] == [None] * 3


# ── The interface ────────────────────────────────────────────────────────────


def test_source_of():
    assert lookup.source_of("movie") is lookup.TMDB
    assert refused(lookup.source_of, "other") == ("lookup_kind", {"kind": "other"})
    assert refused(lookup.source_of, "game")[0] == "unknown_kind"


def test_the_source_fills_only_fields_that_an_item_has():
    for source in lookup.SOURCES.values():
        for name in source.fields:
            section, _, field = name.rpartition(".")
            values = models.blank_kind(section) if section else models.blank_item("")
            assert field in values
        # The terms of TMDB permit 6 months, and the shortest 6 months have 181 days.
        assert source.renew_days < source.keep_days < 181


def test_check_ref():
    good = {"source": "tmdb", "id": " 7 "}
    assert lookup.check_ref(good) == REF
    for bad, field in (
        (None, "ref"),
        ("7", "ref"),
        ({}, "ref.source"),
        ({"source": "imdb", "id": "7"}, "ref.source"),
        ({"source": "tmdb"}, "ref.id"),
        ({"source": "tmdb", "id": 7}, "ref.id"),
        ({"source": "tmdb", "id": "7" * 201}, "ref.id"),
    ):
        assert refused(lookup.check_ref, bad)[1]["field"] == field


# ── Rules for all cases ──────────────────────────────────────────────────────

_steps = st.lists(
    st.tuples(
        st.sampled_from(["fill", "link", "remove", "user", "poster", "own"]),
        item_fields,
        st.sampled_from([VALUES, NEWER]),
    ),
    max_size=6,
)


@given(item_fields, _steps)
def test_a_value_of_the_user_never_changes(first, steps):
    """After each step, each value that the user gave last is still there."""
    first = {"title": "A"} | first | {"kind": "movie"}
    first.pop("refs", None)
    state = tr.add_item(models.empty_state(), first, context()).state
    mine = {k: item(state)[k] for k in VALUES if k != "movie" and item(state)[k]}
    state = content.fill(state, "n1", reading(), context(), link=True).state
    for what, data, values in steps:
        if what == "user":
            data = {k: v for k, v in data.items() if k in ("description", "genres")}
            old = item(state)
            state = tr.update_item(state, "n1", data, context()).state
            new = item(state)
            for name in data:
                if new[name] != old[name]:
                    mine[name] = new[name]
                # A new link fills a field that the user emptied.
                if not new[name]:
                    mine.pop(name, None)
        elif what == "remove":
            state = content.remove_content(state, ["n1"]).state
        elif what == "poster":
            state = content.remove_poster(state, "n1").state
        elif what == "own":
            state = content.set_poster(state, "n1", OWN).state
        else:
            link = what == "link"
            got = reading(values)
            state = content.fill(state, "n1", got, context(), link=link).state
        assert {k: item(state)[k] for k in mine} == mine
        assert document.load(json.loads(json.dumps(state))) == state


# ── The pace and the files ───────────────────────────────────────────────────


def test_sweep():
    state = content.set_poster(added().state, "n1", OWN).state
    hour = content.KEEP_SECONDS
    files = {FILE: 0.0, FILE_2: 0.0, "x.tmp": 1000.0, "new.jpg": 1000.5}
    assert content.sweep(state, files, 1000.0 + hour) == ({FILE_2}, {OWN})
    assert content.sweep(state, files, 1000.5 + hour) == ({FILE_2, "x.tmp"}, {OWN})


_files = st.dictionaries(
    st.sampled_from([FILE, FILE_2, OWN, "x.tmp"]), st.floats(0, 10_000)
)


@given(_files, st.floats(0, 20_000), st.booleans())
def test_sweep_never_deletes_a_file_in_use(files, now, own):
    state = added().state
    if own:
        state = content.set_poster(state, "n1", OWN).state
    named = {FILE, OWN} if own else {FILE}
    delete, missing = content.sweep(state, files, now)
    assert delete <= set(files) - named
    assert missing == named - set(files)
    assert all(now - files[name] > content.KEEP_SECONDS for name in delete)


def test_an_own_file():
    assert content.is_own(OWN)
    assert not content.is_own(FILE)
    assert not content.is_own("owner.jpg")


@given(st.floats(-400, 400), st.sampled_from(["en", "sv"]), st.booleans())
def test_plan_keeps_the_terms_at_each_age(days, language, has_key):
    """The content is never there after 175 days, and never without a key."""
    languages = {"tmdb": language} if has_key else {}
    plan = content.plan(added().state, later(days), languages)
    assert bool(plan.remove) == (not has_key or days >= 175)
    new = -1 < days < 150 and language == "en"
    assert bool(plan.read) == (has_key and not new)
    assert plan.unlink == ()


# ── What the user emptied ────────────────────────────────────────────────────


def test_a_value_that_the_user_typed_and_emptied_stays_empty():
    """The source had no value for the field, and it has one now."""
    state = added(values={"title": "A"}).state
    for value in ("Mine", ""):
        state = tr.update_item(state, "n1", {"description": value}, context()).state
    state = tr.update_item(state, "n1", {"movie": {"cast": ["X"]}}, context()).state
    state = tr.update_item(state, "n1", {"movie": {"cast": []}}, context()).state
    assert row(state)["filled"]["movie.cast"] == ""
    state = checked(content.fill(state, "n1", reading(), context())).state
    got = item(state)
    assert (got["description"], got["kinds"]["movie"]["cast"]) == ("", [])
    assert got["genres"] == ["Drama"]
    # A new link fills each empty field.
    state = content.fill(state, "n1", reading(), context(), link=True).state
    assert item(state)["description"] == VALUES["description"]


def test_a_change_of_the_user_before_the_first_read():
    state = typed({"title": "A", "refs": {"tmdb": "7"}, "genres": ["Mine"]})
    state = tr.update_item(state, "n1", {"genres": []}, context()).state
    assert content.plan(state, NOW, EN).read == ("n1",)
    state = content.fill(state, "n1", reading(), context()).state
    assert item(state)["genres"] == []


def test_an_item_with_no_link_gets_no_row():
    state = tr.update_item(typed({"title": "A"}), "n1", {"year": 2000}, context()).state
    assert marks.LOCAL not in state["local"]
    linked = added().state
    other = tr.update_item(linked, "n1", {"notes": "Mine"}, context()).state
    assert other["local"] is linked["local"]


def test_unlink_an_item_before_its_first_read():
    """The document before the change is never changed in place."""
    state = typed({"title": "A", "refs": {"tmdb": "7", "x": "1"}})
    before = json.loads(json.dumps(state))
    change = checked(content.unlink_item(state, "n1"))
    assert state == before
    assert item(change.state)["refs"] == {"x": "1"}
    assert changed(change) == [["refs"]]


def emptied():
    """An item whose description, genres and poster the user removed."""
    data = {"description": "", "genres": [], "movie": {"cast": ["Mine"]}}
    state = tr.update_item(added().state, "n1", data, context()).state
    return content.remove_poster(state, "n1").state


def test_an_export_keeps_what_the_user_emptied():
    old = emptied()
    data = json.loads(json.dumps(transfer.build_export(old)))
    (exported,) = data["items"]
    assert exported["lookup_marks"] == {
        "title": marks.mark("Night Ferry"),
        "year": marks.mark(1998),
        "description": "",
        "genres": "",
        "movie.cast": "",
        "poster": "",
    }
    state = transfer.plan_import(models.empty_state(), data, context()).state
    assert document.load(json.loads(json.dumps(state))) == state
    assert content.plan(state, NOW, EN).read == ("n1",)
    assert not marks.wants_poster(row(state), link=False)
    got = item(content.fill(state, "n1", reading(NEWER), context()).state)
    assert (got["description"], got["genres"]) == ("", [])
    assert got["kinds"]["movie"]["cast"] == ["Mine"]
    # The title and the year belong to the source, so they are renewed.
    assert (got["title"], got["year"]) == (NEWER["title"], NEWER["year"])
    assert got["kinds"]["movie"]["runtime"] == 105
    # The same import into the home that it comes from changes nothing.
    again = transfer.plan_import(old, data, context())
    assert (again.state, again.updated, again.problems) == (old, {}, [])


def test_an_import_over_an_item_that_is_here():
    """A value of the file is the value of the user, also an empty one."""
    data = json.loads(json.dumps(transfer.build_export(emptied())))
    data["items"][0]["year"] = 1950
    state = transfer.plan_import(added().state, data, context()).state
    kept = row(state)
    assert (kept["poster"], "poster" in kept["filled"]) == (FILE, False)
    assert {kept["filled"][n] for n in ("description", "genres")} == {""}
    assert not marks.is_ours(item(state), kept, "year")
    got = item(content.fill(state, "n1", reading(), context()).state)
    assert (got["description"], got["genres"], got["year"]) == ("", [], 1950)
    assert got["title"] == VALUES["title"]


def test_an_import_finds_an_item_by_its_title():
    """The title is the one that the user typed here, so it stays."""
    data = json.loads(json.dumps(transfer.build_export(emptied())))
    here = {"title": "Night Ferry", "year": 1998, "description": "Here"}
    here = tr.add_item(models.empty_state(), here, context("h")).state
    plan = transfer.plan_import(here, data, context())
    assert list(plan.state["items"]) == ["h1"]
    got = content.fill(plan.state, "h1", reading(NEWER), context()).state
    got = item(got, "h1")
    assert (got["title"], got["year"]) == ("Night Ferry", 1998)
    assert (got["description"], got["genres"]) == ("Here", [])


@pytest.mark.parametrize(
    "bad", ["x", ["title"], {"title": 3}, {"title": "abc"}, {"title": "g" * 16}]
)
def test_damaged_marks_are_a_problem(bad):
    data = transfer.build_export(added().state)
    data["items"][0]["lookup_marks"] = bad
    (problem,) = transfer.plan_import(models.empty_state(), data, context()).problems
    assert (problem.error.key, problem.error.placeholders) == (
        "invalid_field",
        {"field": "lookup_marks"},
    )


def test_marks_that_this_version_does_not_know():
    data = transfer.build_export(added().state)
    data["items"][0]["lookup_marks"] |= {"game.studio": ""}
    state = transfer.plan_import(models.empty_state(), data, context()).state
    assert set(row(state)["filled"]) == {"title", "year"}
    # An item with no link has no marks.
    data["items"][0]["refs"] = {}
    state = transfer.plan_import(models.empty_state(), data, context()).state
    assert not state["local"].get("lookup")


def test_an_export_of_an_item_with_no_link_has_no_marks():
    state = tr.update_item(added().state, "n1", {"refs": {}}, context()).state
    assert "lookup_marks" not in transfer.build_export(state)["items"][0]


# ── A poster that does not come, and a refresh ───────────────────────────────


def test_a_poster_that_does_not_come_leaves_the_one_of_the_same_record():
    kept, found = row(added().state), Content(VALUES)
    for ref, file in ((REF, FILE), (OTHER, "")):
        for answer in (content.NoPoster.FAILED, content.NoPoster.NOT_A_PICTURE):
            got = content.reading(ref, found, "en", kept, answer)
            assert got == content.Reading(ref, found, "en", file, poster_due=True)
        # The source has no poster now, so the old one goes and no pass asks again.
        got = content.reading(ref, found, "en", kept, content.NoPoster.NONE)
        assert got == content.Reading(ref, found, "en", "", poster_due=False)
        got = content.reading(ref, found, "en", kept, FILE_2)
        assert got == content.Reading(ref, found, "en", FILE_2, poster_due=False)


def test_who_gets_a_poster():
    removed = content.remove_poster(added().state, "n1").state
    assert marks.wants_poster(row(added().state), link=False)
    assert not marks.wants_poster(row(removed), link=False)
    assert marks.wants_poster(row(removed), link=True)
    state = content.fill(removed, "n1", reading(), context(), link=True).state
    assert row(state)["poster"] == FILE


@pytest.mark.parametrize("link", [True, False])
@pytest.mark.parametrize("refs", [{}, {"tmdb": "8"}])
def test_a_link_that_changed_during_a_refresh_wins(link, refs):
    start = added().state
    state = tr.update_item(start, "n1", {"refs": refs}, context()).state
    call = (state, start, "n1", reading(), context())
    assert refused(content.refresh, *call, link=link)[0] == "lookup_changed"
    gone = tr.delete_item(start, "n1").state
    call = (gone, *call[1:])
    assert refused(content.refresh, *call, link=link)[0] == "item_not_found"


def test_the_kind_of_a_new_item_comes_from_the_source():
    assert content.input_for({"title": "", "kind": None}, REF) == {"kind": "movie"}
    assert refused(content.input_for, {"kind": "other"}, REF)[0] == "lookup_kind"
