"""What each caller reads: no private note of another person, and the filters."""

from __future__ import annotations

import json

import pytest
from core_support import NOW, context, small
from hypothesis import given, settings
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import models, rules, transfer
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.projections import View, choices, limits

SECRET = "the secret of "
DAY = "2026-10-04"


@pytest.fixture(scope="module")
def home():
    """3 items, 2 people with notes, and 1 loan. Sam does not share."""
    ctx = context()
    state = small(ctx)
    copy = {"price": 12, "value": 30, "acquired_from": "Corner shop", "shelf_id": "n3"}
    state = tr.update_copy(state, "n6", copy).state
    data = {
        "title": "Ámber Sky",
        "kind": "other",
        "other": {"label": "Vinyl"},
        "creators": ["The Lanterns"],
        "barcode": "4006381333931",
        "tags": ["gift"],
        "genres": ["Jazz"],
    }
    state = tr.add_item(state, data, ctx).state  # n7
    movie = {"directors": ["Rin Oda"], "cast": ["Mo Vale"], "original_title": "Kvelden"}
    state = tr.add_item(state, {"title": "Dusk", "movie": movie}, ctx).state  # n8
    state = tr.add_copy(state, "n8", {"format": "digital"}, ctx).state  # n9
    for person, status in (("alex", "done"), ("sam", "want")):
        notes = {"status": status, "private_notes": SECRET + person}
        state = tr.set_status(state, "n5", person, notes, ctx).state
    sam = {"share_status": False, "wishlist_todo": "todo.sam", "yearly_goal": 9}
    state = tr.set_person(state, "sam", sam).state
    state = tr.set_person(state, "alex", {"wishlist_todo": "todo.alex"}).state
    loan = {"party": "Robin", "due": "2026-10-10"}
    state = tr.lend(state, "n6", loan, ctx).state  # n10
    return tr.wish(state, "n7", "alex", ctx, buy=True).state


def view(home, viewer=None, *, admin=False, today=DAY):
    return View(home, viewer, is_admin=admin, today=today)


def everything(shown, home):
    """Each reply that a caller can get."""
    return [
        shown.items({}),
        [shown.item_detail(key) for key in home["items"]],
        shown.loans(),
        shown.places({}),
        [shown.settings(person) for person in ("alex", "sam")],
    ]


@pytest.mark.parametrize("admin", [True, False])
@pytest.mark.parametrize("viewer", [None, "alex", "sam", "lee"])
def test_private_notes_go_only_to_their_person(home, viewer, admin):
    shown = view(home, viewer, admin=admin)
    text = json.dumps([everything(shown, home), shown.export()[0]])
    for person in ("alex", "sam"):
        assert (SECRET + person in text) == (person == viewer)


def test_a_user_reads_no_price_and_no_party(home):
    text = json.dumps(everything(view(home, "alex"), home))
    for word in ("price", "value", "acquired_from", "party", "Robin", "todo.sam"):
        assert word not in text
    full = json.dumps(everything(view(home, "alex", admin=True), home))
    for word in ("price", "value", "acquired_from", "party", "Robin", "todo.sam"):
        assert word in full


def test_statuses(home):
    def people(shown):
        return set(shown.item_detail("n5")["statuses"])

    assert people(view(home, "alex")) == {"alex"}
    assert people(view(home, "sam")) == {"alex", "sam"}
    assert people(view(home, "lee")) == {"alex"}
    assert people(view(home, admin=True)) == {"alex", "sam"}
    row = view(home, "lee").item_detail("n5")["statuses"]["alex"]
    assert row["status"] == "done"
    assert "private_notes" not in row


def test_settings(home):
    # Sam does not share, so also the goal is hidden.
    assert view(home, "lee").settings("sam") == {"share_status": False}
    shares = tr.set_person(home, "sam", {"share_status": True}).state
    assert view(shares, "lee").settings("sam") == {
        "share_status": True,
        "yearly_goal": 9,
        "scan_auto": True,
    }
    assert view(home, "sam").settings("sam")["yearly_goal"] == 9
    assert view(home, admin=True).settings("sam")["yearly_goal"] == 9
    assert view(home, "sam").settings("sam")["wishlist_todo"] == "todo.sam"
    assert view(home, admin=True).settings("sam")["wishlist_todo"] == "todo.sam"


def test_an_item(home):
    row = view(home, admin=True).item_detail("n5")
    assert "kinds" not in row
    photo = tr.new_photo("p.jpg", context("p"), side="spine", seen="SECRET")
    with_photo = tr.set_photos(home, home["items"]["n5"], [photo], context()).state
    (shown,) = view(with_photo).item_detail("n5")["photos"]
    assert shown == {"id": "p1", "file": "p.jpg", "side": "spine", "added_at": NOW}
    assert row["movie"]["directors"] == []
    assert view(home).item_detail("n8")["movie"]["directors"] == ["Rin Oda"]
    assert view(home).item_detail("n7")["other"] == {"label": "Vinyl"}
    read = models.blank_read(NOW) | {"name": "AI at home"}
    item = home["items"]["n5"] | {"read": read}
    with_read = home | {"items": home["items"] | {"n5": item}}
    assert view(with_read, admin=True).item_detail("n5")["read"] == read
    assert view(with_read).item_detail("n5")["read"].keys() == read.keys() - {"name"}
    (copy,) = row["copies"]
    assert (copy["where"], copy["loan_id"]) == ("loan", "n10")
    assert copy["place"] == ["Den", "Case", "Top"]
    (loan,) = row["loans"]
    assert (loan["title"], loan["overdue"], loan["party"]) == (
        "Night Ferry",
        False,
        "Robin",
    )
    assert loan["days_left"] == 6
    late = view(home, admin=True, today="2026-10-11").loans()
    assert (late[0]["overdue"], late[0]["days_left"]) == (True, -1)
    assert view(home).item_detail("n8")["made_by"] == ["Rin Oda"]
    assert view(home).item_detail("n7")["made_by"] == ["The Lanterns"]
    digital = view(home).item_detail("n8")["copies"][0]
    assert (digital["where"], digital["loan_id"]) == ("digital", None)
    assert digital["place"] == []
    assert view(home).item_detail("n7")["loans"] == []
    with pytest.raises(MediaError, match="item_not_found"):
        view(home).item_detail("n99")


def test_progress(home):
    done = {"finished": "2026-02-01"}
    state = tr.set_status(home, "n5", "alex", done, context()).state
    state = tr.set_status(
        state, "n5", "sam", done | {"status": "done"}, context()
    ).state
    assert view(state, "lee").progress("alex") == {"done_this_year": 1}
    assert view(state, today="2027-01-01").progress("alex") == {"done_this_year": 0}
    # Sam does not share.
    assert view(state, "lee").progress("sam") == {}
    for shown in (view(state, "sam"), view(state, admin=True)):
        assert shown.progress("sam") == {"done_this_year": 1}
    # A person with no status shares by default.
    assert view(state, "lee").progress("kim") == {"done_this_year": 0}


def test_choices_and_limits():
    assert choices() == {
        "kinds": {name: list(kind.formats) for name, kind in models.KINDS.items()},
        "statuses": ["want", "started", "done", "dropped"],
        "conditions": ["new", "fine", "good", "fair", "poor"],
    }
    assert limits() == {
        "name": 100,
        "short": 200,
        "title": 500,
        "note": 2000,
        "long": 20000,
        "year": {"min": 1000, "max": 2200},
        "runtime": {"min": 1, "max": 100_000},
        "times": {"min": 0, "max": 1000},
        "yearly_goal": {"min": 1, "max": 10_000},
    }


def test_each_range_is_the_range_of_its_check():
    checks = models.ITEM_FIELDS | models.STATUS_FIELDS | models.PERSON_FIELDS
    checks |= models.KINDS["movie"].fields
    for name, (low, high) in models.RANGES.items():
        assert [checks[name](n, name) for n in (low, high)] == [low, high]
        for n in (low - 1, high + 1):
            with pytest.raises(MediaError, match="out_of_range"):
                checks[name](n, name)


def test_bought(home):
    def bought(state):
        return view(state).item_detail("n7")["wishlist"]["bought"]

    assert bought(home) is False
    for value in (True, False):
        link = {"entity_id": "todo.alex", "uid": "u", "bought": value}
        assert bought(tr.remember(home, "todo", "n7", link).state) is value
    assert view(home).item_detail("n5")["wishlist"] is None


def test_a_reply_is_a_copy(home):
    before = json.dumps(home)
    shown = view(home, admin=True)
    row = shown.item_detail("n7")
    row["creators"].append("x")
    row["other"]["label"] = "x"
    row["wishlist"]["buy"] = None
    data, _ = shown.export()
    data["items"][1]["tags"].append("x")
    data["items"][1]["other"]["label"] = "x"
    assert json.dumps(home) == before


FILTERS = [
    ({}, ["n7", "n8", "n5"]),
    ({"query": None, "room_id": "", "owned": None}, ["n7", "n8", "n5"]),
    ({"query": "amber"}, ["n7"]),
    ({"query": "LANTERNS"}, ["n7"]),
    ({"query": "vinyl"}, ["n7"]),
    ({"query": "jazz"}, ["n7"]),
    ({"query": "gift"}, ["n7"]),
    ({"query": "rin oda"}, ["n8"]),
    ({"query": "vale"}, ["n8"]),
    ({"query": "kvelden"}, ["n8"]),
    ({"query": "zzz"}, []),
    ({"kind": "movie"}, ["n8", "n5"]),
    ({"barcode": "4006381-333931"}, ["n7"]),
    ({"owned": True}, ["n8", "n5"]),
    ({"owned": False}, ["n7"]),
    ({"wishlist": True}, ["n7"]),
    ({"wishlist": False}, ["n8", "n5"]),
    ({"format": "digital"}, ["n8"]),
    ({"shelf_id": "n3"}, ["n5"]),
    ({"shelf_id": "n4"}, []),
    ({"room_id": "n1"}, ["n5"]),
    ({"room_id": "n99"}, []),
    ({"status": "done"}, ["n5"]),
    ({"status": "done", "person_id": "sam"}, []),
    ({"status": "want", "person_id": "sam"}, ["n5"]),
    ({"status": "dropped"}, []),
    ({"limit": 1}, ["n7"]),
    ({"kind": "movie", "query": "night"}, ["n5"]),
]


@pytest.mark.parametrize(("filters", "ids"), FILTERS)
def test_filters(home, filters, ids):
    assert [row["id"] for row in view(home, admin=True).items(filters)] == ids


def test_the_status_filter_uses_the_caller_and_hides_what_is_not_shared(home):
    def found(viewer, **filters):
        return [row["id"] for row in view(home, viewer).items(filters)]

    assert found("alex", status="done") == ["n5"]
    assert found("sam", status="done") == []
    assert found("sam", status="want") == ["n5"]
    assert found("alex", status="want", person_id="sam") == []
    assert found(None, status="want") == []
    assert found(None, status="done") == ["n5"]


def test_a_person_without_a_status_in_the_filter(home):
    def found(viewer, person, state=home):
        filters = {"person_id": person}
        return [row["id"] for row in view(state, viewer).items(filters)]

    assert found("lee", "alex") == ["n5"]
    assert found("sam", "sam") == ["n5"]
    assert found("lee", "sam") == []
    assert found("lee", "lee") == []
    none = tr.set_status(home, "n5", "alex", {"status": None}, context()).state
    assert found("alex", "alex", none) == []


@pytest.mark.parametrize(
    ("filters", "key", "placeholders"),
    [
        ({"kind": "book"}, "unknown_kind", {"kind": "book", "kinds": "movie, other"}),
        ({"barcode": "12"}, "invalid_barcode", {}),
        ({"format": "x"}, "invalid_choice", {"field": "format"}),
        ({"status": "x"}, "invalid_choice", {"field": "status"}),
    ],
)
def test_a_wrong_filter_is_refused(home, filters, key, placeholders):
    with pytest.raises(MediaError) as caught:
        view(home).items(filters)
    assert caught.value.key == key
    assert placeholders.items() <= caught.value.placeholders.items()


def test_loans(home):
    ctx = context("b")
    state = tr.borrow(
        home, "n7", "alex", {"party": "Kim", "started": "2026-01-02"}, ctx
    )
    shown = view(state.state, admin=True)
    assert [row["id"] for row in shown.loans()] == ["b1", "n10"]
    assert [row["id"] for row in shown.loans(direction="out")] == ["n10"]
    back = view(tr.return_loan(state.state, "b1", ctx).state)
    assert [row["id"] for row in back.loans(is_open=True)] == ["n10"]
    assert [row["id"] for row in back.loans(is_open=False)] == ["b1"]


def test_places(home):
    ctx = context("p")
    state = tr.add_place(home, "rooms", {"name": "attic", "order": 0}, ctx).state
    state = tr.add_copy(state, "n7", {}, ctx).state
    places = view(state).places({})
    assert [room["name"] for room in places["rooms"]] == ["attic", "Den"]
    (case,) = places["rooms"][1]["bookcases"]
    assert [(s["name"], s["copies"]) for s in case["shelves"]] == [
        ("Top", 1),
        ("Low", 0),
    ]
    assert places["rooms"][0]["bookcases"] == []
    # The digital copy has no shelf, and needs none.
    assert places["no_shelf"] == 1


def test_export(home):
    data, left_out = view(home, "alex", admin=True).export()
    assert left_out == {"private_notes": 1, "lookup_content": 0, "own_posters": 0}
    notes = {row["person_id"]: row.get("private_notes") for row in data["statuses"]}
    assert notes == {"alex": SECRET + "alex", "sam": None}
    assert view(home, admin=True).export()[1]["private_notes"] == 2
    # The import of this export keeps the notes that it lacks.
    plan = transfer.plan_import(home, data, context("i"))
    assert plan.state == home
    assert plan.problems == []


def test_the_index_gives_the_same_place(home):
    loans = rules.open_loans(home)
    assert loans == {"n6": home["loans"]["n10"]}
    for copy in home["copies"].values():
        assert rules.where_is(home, copy, loans) == rules.where_is(home, copy)
    assert rules.copies_by_item(home) == {
        key: rules.copies_of(home, key) for key in ("n5", "n8")
    }


class Counted(dict):
    """A section that counts how often a caller reads all of it."""

    scans = 0

    def values(self):
        self.scans += 1
        return super().values()


@settings(max_examples=5)
@given(st.integers(1, 40))
def test_a_list_reads_the_copies_and_the_loans_1_time(count):
    ctx = context("c")
    state = small(context())
    for n in range(count):
        state = tr.add_copy(state, "n5", {}, ctx).state
        if n % 2:
            state = tr.lend(state, f"c{1}", {"party": "P"}, context(f"l{n}")).state
            state = tr.return_loan(state, f"l{n}1", ctx).state
    state = state | {name: Counted(state[name]) for name in ("copies", "loans")}
    view(state).items({})
    assert (state["copies"].scans, state["loans"].scans) == (1, 1)


def test_people_counts(home):
    assert [i["id"] for i in rules.with_status(home, "alex", "done")] == ["n5"]
    assert rules.with_status(home, "alex", "want") == []
    assert rules.with_status(home, "nobody", "want") == []
    assert rules.done_in_year(home, "alex", 2026) == 1
    assert rules.done_in_year(home, "alex", 2025) == 0
    assert rules.done_in_year(home, "sam", 2026) == 0
    assert rules.done_in_year(home, "nobody", 2026) == 0
    later = context("z", now="2026-12-01T00:00:00+00:00")
    state = tr.set_status(home, "n8", "alex", {"status": "want"}, later).state
    state = tr.set_status(state, "n7", "alex", {"status": "want"}, context()).state
    assert [i["id"] for i in rules.with_status(state, "alex", "want")] == ["n7", "n8"]
    state = tr.set_status(state, "n5", "alex", {"finished": None}, context()).state
    assert rules.done_in_year(state, "alex", 2026) == 0


def test_the_books_on_a_shelf(home):
    def books(given):
        ((case,),) = [r["bookcases"] for r in view(home).places(given)["rooms"]]
        return {s["id"]: s.get("library_books") for s in case["shelves"]}

    assert books({"n3": 7, "gone": 1}) == {"n3": 7, "n4": None}
    assert books({"n3": 0}) == {"n3": 0, "n4": None}
    assert "library_books" not in json.dumps(view(home).places({}))


def test_items_on_shelves(home):
    ctx = context("s")
    state = tr.add_copy(home, "n5", {"shelf_id": "n3"}, ctx).state
    assert rules.items_on_shelves(state) == {"n3": 1}
    state = tr.add_copy(state, "n7", {"shelf_id": "n3"}, ctx).state
    state = tr.add_copy(state, "n7", {"shelf_id": "n4"}, ctx).state
    assert rules.items_on_shelves(state) == {"n3": 2, "n4": 1}
