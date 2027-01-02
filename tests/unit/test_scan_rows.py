"""The rules between a scan and an item, and the life of a photo in both."""

from __future__ import annotations

import itertools
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from custom_components.home_keeper_media import scan_rows
from custom_components.home_keeper_media.core import content, marks, rules, scan
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import Content, Ref
from custom_components.home_keeper_media.scan_form import SCAN_FORM
from custom_components.home_keeper_media.scan_kit import queue as q
from custom_components.home_keeper_media.scan_kit import store, view
from custom_components.home_keeper_media.scan_kit.proposal import FIELDS
from custom_components.home_keeper_media.scan_kit.readers import ON_PHONE, Reader

sys.path.insert(0, str(Path(__file__).parent / "core"))
from core_support import NOW, context, small

AI = Reader("ai_task.big", "Big", True)
ON_TEXT = Reader("ai_task.text", "Text", False)
HEAT = {"title": "Heat", "kind": "movie", "creator": "Michael Mann", "year": 1995}


@pytest.fixture
def ctx():
    return context()


@pytest.fixture
def state(ctx):
    return small(ctx)


def scanned(fields=HEAT, item_id=None, by=q.BY_AI, **more: Any) -> q.Row:
    reading = q.Reading(by=by, name="Big", at=1, fields={"certainty": 0.9} | fields)
    data = {
        "id": "s1",
        "user_id": "u",
        "created": 1,
        "changed": 1,
        "target": {"shelf_id": "n3"},
        "photos": (
            q.Photo(file="a.jpg", side="cover"),
            q.Photo(file="b.jpg", side="back"),
        ),
        "texts": {"cover": "HEAT"},
        "reader": AI,
        "state": q.READY,
        "readings": (reading,),
        "shown": 0,
        "item_id": item_id,
    }
    return q.Row(**data | more)


def add(state, ctx, row=None, **data):
    return scan_rows.confirm(state, row or scanned(), data, ctx)


# ── A new item ───────────────────────────────────────────────────────────────


def test_a_scan_becomes_an_item(state, ctx):
    item = add(state, ctx).record
    assert (item["title"], item["year"]) == ("Heat", 1995)
    assert [(p["file"], p["side"], p["text"]) for p in item["photos"]] == [
        ("a.jpg", "cover", "HEAT"),
        ("b.jpg", "back", ""),
    ]
    assert item["read"] == {
        "at": NOW,
        "by": "ai",
        "name": "Big",
        "certainty": 0.9,
        "by_hand": [],
    }


def test_the_shelf_of_a_scan(state, ctx):
    change = add(state, ctx)
    (copy,) = rules.copies_by_item(change.state)[change.record["id"]]
    assert copy["shelf_id"] == "n3"
    change = add(state, ctx, scanned(target={}))
    (copy,) = rules.copies_by_item(change.state)[change.record["id"]]
    assert copy["shelf_id"] is None


def test_another_title_of_the_list(state, ctx):
    row = scanned({"title": "Heat", "titles": ["Ronin"]})
    shown = view.row(SCAN_FORM, row, 5, None)["choices"]
    other = next(c["id"] for c in shown if c["title"] == "Ronin")
    assert add(state, ctx, row, choice=other).record["title"] == "Ronin"


def test_a_typed_title_has_a_mark(state, ctx):
    row = scanned({"title": "Mine", "typed": ["title"]})
    assert scan_rows.typed_fields(row) == {"title"}
    assert add(state, ctx, row).record["read"]["by_hand"] == ["title"]


def test_a_scan_with_no_reading(state, ctx):
    row = scanned(readings=(), shown=-1, state=q.FAILED, item_id="n5")
    assert scan_rows.typed_fields(row) == set()
    assert scan_rows.differences(row, state["items"]["n5"]) == []
    read = scan_rows._read(row, ctx, ())
    assert (read["by"], read["name"], read["certainty"]) == ("", "", 0)
    with pytest.raises(MediaError, match="field_required"):
        add(state, ctx, scanned(readings=(), shown=-1, state=q.FAILED))


# ── A scan and a title search ────────────────────────────────────────────────

REF = Ref("tmdb", "7")
FILM = {
    "title": "Night Ferry",
    "year": 1998,
    "description": "A ferry leaves late.",
    "movie": {"runtime": 104, "directors": ["Mira Voss"]},
}
NEWER = {
    "title": "The Night Ferry",
    "year": 1999,
    "description": "New text.",
    "movie": {"runtime": 105, "directors": ["Ada Lund"]},
}


def looked_up(values, poster="tmdb-a.jpg"):
    return content.Reading(REF, Content(values), "en", poster)


def shown_values(item):
    movie = item["kinds"]["movie"]
    return (item["title"], item["year"], movie["directors"], movie["runtime"])


def test_a_search_keeps_the_values_of_a_scan(state, ctx):
    change = add(state, ctx)
    key, photos = change.record["id"], change.record["photos"]
    change = content.fill(change.state, key, looked_up(FILM), ctx, link=True)
    assert shown_values(change.record) == ("Heat", 1995, ["Michael Mann"], 104)
    change = content.fill(change.state, key, looked_up(NEWER), ctx)
    assert shown_values(change.record) == ("Heat", 1995, ["Michael Mann"], 105)
    assert change.record["description"] == "New text."
    assert change.record["photos"] == photos
    assert change.record["read"]["by_hand"] == []


def test_a_renewal_keeps_the_accepted_values_of_a_new_reading(state, ctx):
    change = content.add_item(state, {}, looked_up(FILM), ctx)
    key = change.record["id"]
    row = scanned(HEAT | {"title": "NIGHT FERRY II"}, key)
    change = add(change.state, ctx, row, fields=["year", "creator"])
    assert shown_values(change.record) == ("Night Ferry", 1995, ["Michael Mann"], 104)
    filled = marks.row_of(change.state, key)["filled"]
    assert (filled["year"], filled["movie.directors"]) == ("", "")
    assert filled["title"]
    change = content.fill(change.state, key, looked_up(NEWER, "tmdb-b.jpg"), ctx)
    assert shown_values(change.record) == (
        "The Night Ferry",
        1995,
        ["Michael Mann"],
        105,
    )
    assert content.poster_of(change.state, change.record) == ("tmdb-b.jpg", "tmdb")
    assert len(change.record["photos"]) == 2
    unlinked = content.unlink_item(change.state, key).record
    assert shown_values(unlinked)[1:] == (1995, ["Michael Mann"], None)


# ── What the user saw ────────────────────────────────────────────────────────


def test_each_change_gives_a_new_mark(state, ctx):
    item = add(state, ctx).record
    row = scanned({"title": "Heet"}, item["id"])
    two = scanned({"title": "Heet"}, item["id"], readings=row.readings * 2)
    marks = [
        scan_rows.seen(row, None),
        scan_rows.seen(row, item),
        scan_rows.seen(row, item | {"title": "Other"}),
        scan_rows.seen(scanned({"title": "Heat"}, item["id"]), item),
        scan_rows.seen(q.show(q.Queue(rows=(two,)), "s1", 1, 2).rows[0], item),
        scan_rows.seen(scanned(readings=(), shown=-1), item),
    ]
    assert len(set(marks)) == len(marks)
    assert all(len(mark) == 16 for mark in marks)
    # What the screen does not show changes nothing.
    assert scan_rows.seen(row, item | {"notes": "x"}) == marks[1]
    assert scan_rows.seen(scanned({"title": "Heet"}, texts={}), None) == marks[0]


def test_an_old_screen_changes_nothing(state, ctx):
    row = scanned()
    assert add(state, ctx, row, seen=scan_rows.seen(row, None)).record
    assert add(state, ctx, row, seen=None).record
    with pytest.raises(MediaError, match="scan_changed"):
        add(state, ctx, row, seen="0" * 16)
    # The scan became a proposal for an item in the meantime.
    with pytest.raises(MediaError, match="scan_changed"):
        add(state, ctx, scanned(item_id="n5"), seen=scan_rows.seen(row, None))


# ── A proposal ───────────────────────────────────────────────────────────────


def proposal(state, ctx, fields, accepted, **more):
    first = add(state, ctx)
    row = scanned(fields, first.record["id"], **more)
    return first.record, add(first.state, ctx, row, fields=accepted).record


def test_only_the_accepted_fields_change(state, ctx):
    new = HEAT | {"title": "Heat 2", "year": 2027}
    old, item = proposal(state, ctx, new, ["year"])
    assert (item["title"], item["year"]) == ("Heat", 2027)
    assert item["read"]["by_hand"] == []
    for accepted in (None, []):
        old, item = proposal(state, ctx, new, accepted)
        assert item == old
    with pytest.raises(MediaError, match="scan_changed"):
        proposal(state, ctx, new, ["creator"])


def test_an_accepted_title_that_the_user_typed(state, ctx):
    fields = HEAT | {"title": "Mine", "year": 2027, "typed": ["title"]}
    _, item = proposal(state, ctx, fields, ["title"])
    assert item["read"]["by_hand"] == ["title"]
    _, item = proposal(state, ctx, fields, ["year"])
    assert item["read"]["by_hand"] == []


@pytest.mark.parametrize(
    "field", list(rules.scan_values(small(context())["items"]["n5"]))
)
def test_each_field_that_the_user_accepts_is_used(state, ctx, field):
    """1 list of fields is in the core, and 1 is in the kit."""
    other = {
        "title": "Kite",
        "kind": "other",
        "label": "Vinyl",
        "creator": "Ana",
        "year": 1999,
        "barcode": "4006381333931",
    }
    assert set(other) <= set(FIELDS)
    _, item = proposal(state, ctx, other, [field])
    assert rules.scan_values(item)[field] == other[field]


@pytest.mark.parametrize("field", ["kind", "label"])
def test_a_kind_and_its_label_go_together(state, ctx, field):
    fields = HEAT | {"kind": "other", "label": "Vinyl"}
    _, item = proposal(state, ctx, fields, [field])
    assert (item["kind"], rules.label_of(item)) == ("other", "Vinyl")
    assert rules.creators_of(item) == ["Michael Mann"]
    # An item that has a label already keeps its kind.
    first = add(state, ctx, scanned(fields))
    row = scanned(fields | {"label": "CD"}, first.record["id"])
    item = add(first.state, ctx, row, fields=["label"]).record
    assert (item["kind"], rules.label_of(item)) == ("other", "CD")


def test_a_field_that_the_user_typed_is_marked(state, ctx):
    first = add(state, ctx)
    item = tr.update_item(first.state, first.record["id"], {"title": "Me"}, ctx).record
    row = scanned(HEAT | {"year": 2000}, item["id"])
    shown = scan_rows.differences(row, item)
    assert [(d.field, d.by_hand) for d in shown] == [("title", True), ("year", False)]
    # An item that no reading made has no marks.
    assert all(not d.by_hand for d in scan_rows.differences(row, state["items"]["n5"]))


# ── Read again ───────────────────────────────────────────────────────────────


def again(state, queue, item_ids, reader=AI):
    ids = itertools.count(1)
    return scan_rows.read_again(
        state,
        queue,
        item_ids,
        reader=reader,
        user_id="other",
        now=9,
        new_id=lambda: f"again{next(ids)}",
    )


def test_read_items_again(state, ctx):
    change = add(state, ctx)
    item_id = change.record["id"]
    ids = ["gone", item_id, "n5"]
    queue, scans, skipped = again(change.state, q.Queue(), ids)
    assert (scans, skipped) == (["again1"], ["gone", "n5"])
    (row,) = queue.rows
    assert (row.item_id, row.user_id, row.reader) == (item_id, "other", AI)
    assert (row.created, row.changed, row.state) == (9, 9, q.WAITING)
    assert row.photos == scanned().photos
    assert row.texts == {"cover": "HEAT"}
    assert q.problems(queue) == []
    # The same item again keeps its 1 scan.
    queue, scans, skipped = again(change.state, queue, [item_id])
    assert (len(queue.rows), scans, skipped) == (1, ["again1"], [])


def test_read_again_keeps_the_newest_photo_of_each_side(state, ctx):
    change = add(state, ctx)
    item_id = change.record["id"]
    queue = again(change.state, q.Queue(), [item_id], ON_PHONE)[0]
    new = q.Photo(file="new.jpg", side="cover")
    queue, _ = q.add_photo(queue, "again1", new, "HEAT 2", ON_PHONE, 6, "u")
    queue = again(change.state, queue, [item_id])[0]
    (row,) = queue.rows
    assert {p.side: p.file for p in row.photos} == {"cover": "new.jpg", "back": "b.jpg"}
    assert row.texts == {"cover": "HEAT 2"}
    # The scan has only 1 side, and no text for it. The item has the other side.
    short = replace(row, photos=(new,), texts={})
    (row,) = again(change.state, q.Queue(rows=[short]), [item_id])[0].rows
    assert {p.side: p.file for p in row.photos} == {"cover": "new.jpg", "back": "b.jpg"}
    assert row.texts.get("cover", "") == ""
    # Another item has no part of it, and an item with no photo can have a new one.
    bare = scan.delete_photos(change.state).state
    assert again(bare, queue, [item_id])[1:] == (["again1"], [])
    assert again(bare, queue, ["n5"])[1:] == ([], ["n5"])


def test_an_event_for_each_scan_that_the_ai_ended(state):
    def row(row_id, **more):
        return replace(scanned(), id=row_id, reader=AI, **more)

    def told(before, after):
        old = scan_rows.keep(state, q.Queue(rows=before)).state
        events = scan_rows.keep(old, q.Queue(rows=after)).events
        assert {e.name for e in events} <= {"scan_reading_finished"}
        return [e.data for e in events]

    request = q.Request(id="r", started=1, reader=AI)
    waiting = row("s1", state=q.WAITING)
    reading = row("s1", state=q.READING, request=request)
    done = row("s1", state=q.DONE, request=request, item_id="n5")
    for before in (waiting, reading, done):
        for item_id in (None, "n5"):
            ready = {"id": "s1", "item_id": item_id, "state": "ready"}
            assert told([before], [row("s1", item_id=item_id)]) == [ready]
        # A scan that the user deleted has no event, but a confirmed one always has it.
        ended = {"id": "s1", "item_id": "n5", "state": "failed"}
        assert told([before], []) == ([ended] if before is done else [])
        assert told([before], [replace(before, changed=9)]) == []
        # The user reads it on the phone, and the AI still works.
        assert told([before], [row("s1", request=request)]) == []
    # Its item is gone too, so nobody waits for the answer.
    assert told([replace(done, item_id="gone")], []) == []
    assert told([row("s1")], [row("s1", changed=9)]) == []
    assert told([], [row("s1")]) == []
    assert scan_rows.keep(state, q.Queue()).state == state


def test_a_confirm_uses_the_scan_that_the_user_saw(state, ctx):
    two = (*scanned().readings, *scanned({"title": "Ronin"}).readings)
    row = scanned(readings=two)
    queue = q.show(q.Queue(rows=(row,)), "s1", 1, 2)
    data = {"seen": scan_rows.seen(row, None)}
    change = scan_rows.confirm_and_keep(state, queue, row, data, ctx, 3)
    assert change.record["title"] == "Heat"
    # A second tap adds no second item.
    request = q.Request(id="r", started=1, reader=AI)
    done = scanned(state=q.DONE, request=request, item_id="n5")
    with pytest.raises(q.QueueError, match="scan_already_added"):
        scan_rows.confirm_and_keep(state, q.Queue(rows=(done,)), done, {}, ctx, 3)


def test_read_again_with_no_text(state, ctx):
    change = add(state, ctx, scanned(texts={}))
    ids = [change.record["id"], "n5"]
    queue, scans, skipped = again(change.state, q.Queue(), ids, ON_TEXT)
    assert (queue, scans, skipped) == (q.Queue(), [], ids)


def test_the_photos_that_must_stay():
    queue = q.add(q.Queue(), scanned())
    used = scan_rows.used_files(queue, {"i.jpg"}, [{"old.jpg"}, {"x.jpg", "a.jpg"}])
    assert used == {"a.jpg", "b.jpg", "i.jpg", "old.jpg", "x.jpg"}


def test_read_again_on_the_phone_needs_a_photo(state):
    queue, scans, skipped = again(state, q.Queue(), ["n5"], ON_PHONE)
    assert (queue, scans, skipped) == (q.Queue(), [], ["n5"])


# ── All steps ────────────────────────────────────────────────────────────────


#: Few values, so that a reading often says the same as the item.
READING = st.fixed_dictionaries(
    {"title": st.sampled_from(["Heat", "Ronin"])},
    optional={
        "kind": st.sampled_from(["movie", "other", "other", "book"]),
        "label": st.sampled_from(["CD", "x" * 120]),
        "creator": st.sampled_from(["Ann", "Ben"]),
        "year": st.sampled_from([1995, 2027]),
    },
)


#: When the AI ends its request: during the save of a confirm, while that save waits for
#: another one, or also with its own save before it.
WHEN = st.sampled_from(["during", "waits", "saved"])
LATE = {"title": "Heat", "kind": "movie", "certainty": 0.9}


class PhotosModel(RuleBasedStateMachine):
    """A photo is in an item or in a scan as long as the user did not delete it."""

    @initialize()
    def start(self) -> None:
        self.ctx = context()
        self.state = small(self.ctx)
        self._queue = q.Queue()
        self.due: dict[str, tuple[str | None, str]] = {}
        """The item and the state of each event that the next save must fire."""
        self.told: list[tuple[str, tuple[str | None, str]]] = []
        """The events since the last check."""
        self.late = False
        """True if the save of an AI step waits, because the store is busy. An action of
        the user always waits for its save."""
        self.now = 0.0
        self.ids = itertools.count(1)
        self.disk: set[str] = set()
        self.reading: dict[str, set[str]] = {}
        """The photos that the AI has open, by request."""
        self.kept: dict[str, set[str]] = {}
        """The photos of each item that must be there."""
        self.added: list[q.Row] = []
        """Each scan as the client sent it, to send it again."""

    @property
    def queue(self) -> q.Queue:
        return self._queue

    @queue.setter
    def queue(self, queue: q.Queue) -> None:
        """Use the new queue, and note which scans the AI does not have any more."""
        now = {r.id: r for r in queue.rows}
        for old in self._queue.rows:
            row = now.get(old.id)
            if row is None or self.busy(row):
                self.due.pop(old.id, None)
            if row is None and old.id in self.confirmed() and not self.busy(old):
                # The proposal was deleted before its save, so nothing comes.
                self.due[old.id] = (old.item_id, "failed")
            if row and old.id in self.due:
                # An event has the values at the save.
                self.due[old.id] = (row.item_id, row.state)
            if not self.busy(old) or (row and self.busy(row)):
                continue
            if row:
                self.due[old.id] = (row.item_id, row.state)
            elif old.state == q.DONE and old.item_id in self.state["items"]:
                self.due[old.id] = (old.item_id, "failed")
        self._queue = queue

    def confirmed(self) -> set[str]:
        """The scans in the document that wait for the AI after the confirm."""
        row = self.state["local"].get(scan.LOCAL, {}).get(scan.QUEUE)
        return {
            r.id
            for r in store.load(row).rows
            if r.state == q.DONE and r.item_id in self.state["items"]
        }

    def busy(self, row: q.Row) -> bool:
        return row.state == q.WAITING or row.request is not None

    def tell(self, change: tr.Change) -> None:
        self.state = change.state
        for event in change.events:
            if event.name == "scan_reading_finished":
                data = event.data
                self.told.append((data["id"], (data["item_id"], data["state"])))

    def save(self) -> None:
        """Save the queue. Each scan that the AI ended has exactly 1 event."""
        self.late = False
        self.tell(scan_rows.keep(self.state, self.queue))
        assert sorted(self.told, key=str) == sorted(self.due.items(), key=str)
        self.told, self.due = [], {}

    def new(self, name: str) -> str:
        return f"{name}{next(self.ids)}"

    def pick(self, items: list[Any], number: int) -> Any:
        return items[number % len(items)]

    def ready(self) -> list[q.Row]:
        return [r for r in self.queue.rows if r.state == q.READY]

    def open_rows(self) -> list[q.Row]:
        return [r for r in self.queue.rows if r.state != q.DONE]

    @rule(reader=st.sampled_from([AI, ON_TEXT, ON_PHONE]), text=st.booleans())
    def scan(self, reader: Reader, text: bool) -> None:
        self.now += 1
        row_id = self.new("s")
        photo = q.Photo(file=f"{row_id}.jpg", side="cover")
        self.disk.add(photo.file)
        row = q.Row(
            id=row_id,
            user_id="u",
            created=self.now,
            changed=self.now,
            photos=(photo,),
            reader=reader,
        )
        self.added.append(row)
        self.queue = self.sent(row, "HEAT" if text else "")
        self.save()

    def sent(self, row: q.Row, text: str) -> q.Queue:
        return q.scan(
            self.queue,
            row,
            text=text,
            fields={"title": "Heat", "certainty": 0.5} if text else None,
            title="",
            auto=False,
            now=self.now,
        )

    @precondition(lambda self: self.added)
    @rule(number=st.integers(0, 9))
    def scan_again(self, number: int) -> None:
        """A late copy changes nothing, also after the scan is confirmed or deleted."""
        assert self.sent(self.pick(self.added, number), "HEAT") == self.queue

    @precondition(lambda self: self.open_rows())
    @rule(
        number=st.integers(0, 9),
        what=st.sampled_from(["title", "phone", "nothing", "older", "wait", "go"]),
    )
    def update_scan(self, number: int, what: str) -> None:
        row = self.pick(self.open_rows(), number)
        if what == "title":
            self.queue = q.type_title(self.queue, row.id, "Mine", self.now)
        elif what in ("phone", "nothing"):
            fields = {"title": "Haet", "certainty": 0.5} if what == "phone" else None
            self.queue = q.read_on_phone(self.queue, row.id, {}, fields, self.now)
        elif what in ("wait", "go"):
            self.queue = q.wait_for_back(self.queue, row.id, what == "wait", self.now)
        elif row.state == q.READY:
            self.queue = q.show(self.queue, row.id, 0, self.now)
        if what == "title":
            (now,) = [r for r in self.queue.rows if r.id == row.id]
            assert scan_rows.typed_fields(now) == {"title"}

    @rule()
    def restart(self) -> None:
        """The document comes from the file, and nobody waits for the AI now."""
        self.save()
        self.state = json.loads(json.dumps(self.state))
        stored = store.load(self.state["local"].get(scan.LOCAL, {}).get(scan.QUEUE))
        assert stored == self.queue
        self.queue = q.restart(stored, self.now)
        self.reading.clear()

    @precondition(lambda self: self.open_rows())
    @rule(number=st.integers(0, 9))
    def add_the_back(self, number: int) -> None:
        row = self.pick(self.open_rows(), number)
        photo = q.Photo(file=f"{self.new('b')}.jpg", side="back")
        self.disk.add(photo.file)
        self.queue = q.add_photo(self.queue, row.id, photo, "", AI, self.now, "u")[0]

    @rule(fields=READING, late=st.booleans())
    def answer(self, fields: dict[str, Any], late: bool = False) -> None:
        """The AI answers the open request, or else the next one."""
        self.now += 1
        self.late = late
        if not self.reading:
            self.start_request()
        if self.reading:
            request = next(iter(self.reading))
            del self.reading[request]
            self.queue = q.answer(self.queue, request, fields, self.now)

    @precondition(lambda self: not self.reading)
    @rule()
    def start_request(self) -> None:
        request = self.new("r")
        self.queue, row = q.start(self.queue, request, self.now)
        # The runner saves the request before it sends the photos.
        self.save()
        if row is not None:
            self.reading[request] = {p.file for p in row.photos}

    @precondition(lambda self: self.reading)
    @rule(late=st.booleans())
    def stop_request(self, late: bool) -> None:
        self.late = late
        request = self.reading.popitem()[0]
        self.queue = q.fail(self.queue, request, "scan_stopped", self.now)

    @precondition(lambda self: self.open_rows())
    @rule(number=st.integers(0, 9))
    def delete_scan(self, number: int) -> None:
        row = self.pick(self.open_rows(), number)
        self.queue, _ = q.remove(self.queue, row.id)

    @rule(days=st.sampled_from([1, 40]))
    def clean_up(self, days: int) -> None:
        self.now += days * 86400
        self.queue, _ = q.expire(self.queue, self.now)

    @rule()
    def on_this_phone(self) -> None:
        self.queue = q.phone_only(self.queue, self.now)

    @precondition(lambda self: self.ready())
    @rule(
        number=st.integers(0, 9),
        part=st.integers(0, 255),
        end=st.sampled_from(["", "answer", "error"]),
        when=WHEN,
    )
    def confirm(self, number: int, part: int, end: str, when: str = "during") -> None:
        """``part`` has 1 bit for each field that the user accepts. The AI can end its
        request with ``end``."""
        row = self.pick(self.ready(), number)
        old = self.state["items"].get(row.item_id or "")
        shown = scan_rows.differences(row, old) if old else []
        fields = [d.field for i, d in enumerate(shown) if part >> i & 1]
        before = self.state
        data = {"seen": scan_rows.seen(row, old), "fields": fields}
        end = end if row.request else ""
        if when != "during":
            self.end_request(row, end)
        if when == "saved":
            self.tell(scan_rows.keep(self.state, self._queue))
        change = scan_rows.confirm_and_keep(
            self.state, self._queue, row, data, self.ctx, self.now
        )
        self.tell(change)
        item = change.record
        if when == "during":
            self.end_request(row, end)
        assert rules.problems(self.state) == []
        if old:
            for section in ("copies", "loans", "statuses", "shelves"):
                assert self.state[section] == before[section]
            if "creator" not in fields:
                assert rules.creators_of(item) == rules.creators_of(old)
            left = {d.field for d in scan_rows.differences(row, item)}
            assert not left & set(fields), "an accepted field did not change"
        self.kept[item["id"]] = {p.file for p in row.photos}
        if end:
            # For the user, the request ended after the tap.
            self.due[row.id] = (item["id"], "ready" if end == "answer" else "failed")
            if when == "saved":
                # The item was not there yet, and the row had the title of the user.
                self.due[row.id] = (row.item_id, "ready")
        self._queue = q.confirmed(
            self._queue, row.id, item["id"], self.now, len(row.readings)
        )
        left = [r for r in self.queue.rows if r.id == row.id]
        if row.request and end != "error":
            # The answer is a proposal for the item, now or later.
            assert [(r.state, r.item_id) for r in left] == [
                (q.READY if end else q.DONE, item["id"])
            ]
        else:
            assert left == []

    def end_request(self, row: q.Row, end: str) -> None:
        if not end:
            return
        assert row.request
        del self.reading[row.request.id]
        if end == "answer":
            self._queue = q.answer(self._queue, row.request.id, LATE, self.now)
        else:
            self._queue = q.fail(self._queue, row.request.id, "no", self.now)

    @precondition(lambda self: self.kept)
    @rule(number=st.integers(0, 9))
    def read_again(self, number: int) -> None:
        item_id = self.pick(sorted(self.kept), number)
        before = [r for r in self.queue.rows if r.item_id == item_id]
        own = {p.side: p for r in before for p in r.photos}
        self.queue, scans, skipped = scan_rows.read_again(
            self.state,
            self.queue,
            [item_id],
            reader=AI,
            user_id="u",
            now=self.now,
            new_id=lambda: self.new("s"),
        )
        self.save()
        assert len(scans) + len(skipped) == 1
        assert bool(skipped) == (not self.kept[item_id] and not own)
        for row in self.queue.rows:
            if row.item_id == item_id:
                # The user took these after the photos of the item.
                assert own.items() <= {p.side: p for p in row.photos}.items()

    @rule(first=READING, second=READING)
    def a_new_item_and_a_second_reading(
        self, first: dict[str, Any], second: dict[str, Any]
    ) -> None:
        """Each step in order, because random steps seldom come so far."""
        known = set(self.kept)
        self.scan(AI, True)
        for fields in (first, second):
            row_id = self.queue.rows[-1].id
            while q.find(self.queue, row_id).state == q.WAITING:
                self.answer(fields)
            self.confirm([r.id for r in self.ready()].index(row_id), 255, "")
            if fields is first:
                (item_id,) = set(self.kept) - known
                self.read_again(sorted(self.kept).index(item_id))

    @rule(end=st.sampled_from(["", "answer", "error"]), when=WHEN)
    def a_confirm_while_the_ai_reads(self, end: str, when: str) -> None:
        """Each step in order, because random steps seldom come so far."""
        self.scan(AI, False)
        row_id = self.queue.rows[-1].id
        while q.find(self.queue, row_id).request is None:
            if self.reading:
                self.answer(LATE)
            else:
                self.start_request()
        self.queue = q.type_title(self.queue, row_id, "Mine", self.now)
        self.save()
        self.confirm([r.id for r in self.ready()].index(row_id), 255, end, when)

    @precondition(lambda self: self.kept)
    @rule(number=st.integers(0, 9))
    def delete_item(self, number: int) -> None:
        item_id = self.pick(sorted(self.kept), number)
        self.state = tr.delete_item(self.state, item_id).state
        del self.kept[item_id]
        # Nobody waits for the answer of an item that is gone.
        self.due = {k: due for k, due in self.due.items() if due[0] != item_id}
        for lost in scan_rows.lost_items(self.state, self.queue):
            assert lost == item_id
            self.queue = q.item_deleted(self.queue, lost)

    @rule()
    def delete_photos(self) -> None:
        self.state = scan.delete_photos(self.state).state
        self.queue = scan_rows.without_item_photos(self.queue)
        self.kept = {item_id: set() for item_id in self.kept}
        assert all(r.item_id is None or not r.photos for r in self.queue.rows)

    @invariant()
    def each_end_of_a_request_has_1_event(self) -> None:
        if not hasattr(self, "kept"):
            return
        if self.late:
            self.late = False
        else:
            self.save()

    @invariant()
    def the_photos_are_there(self) -> None:
        if not hasattr(self, "kept"):
            return
        # As `Scans._async_tidy`: a file that nothing uses goes away.
        of_items = scan.photo_files(self.state)
        sent = self.reading.values()
        self.disk &= scan_rows.used_files(self.queue, of_items, sent)
        rows = {p.file for row in self.queue.rows for p in row.photos}
        assert self.disk >= rows | of_items | set().union(*sent)
        assert q.problems(self.queue) == []
        assert scan_rows.lost_items(self.state, self.queue) == set()
        for item_id, files in self.kept.items():
            item = self.state["items"][item_id]
            assert {p["file"] for p in item["photos"]} == files
        for row in self.open_rows():
            # A scan of the camera always has its photos.
            assert row.item_id is not None or row.photos


TestPhotosModel = PhotosModel.TestCase
TestPhotosModel.settings = settings(
    max_examples=8 * settings().max_examples, stateful_step_count=40, deadline=None
)
