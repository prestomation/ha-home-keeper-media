"""The reads in the background: what comes next, and what stops them."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from core_support import NOW, context
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import batch, content, marks, models
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.lookup import SOURCES, Content, Ref

EN = {"tmdb": "en"}


def linked(count: int):
    """The items ``n1``, ``n2`` and so on with the links ``1``, ``2`` and so on."""
    state, ctx = models.empty_state(), context()
    for n in range(1, count + 1):
        data = {"title": f"Film {n}", "refs": {"tmdb": str(n)}}
        state = tr.add_item(state, data, ctx).state
    return state


def due(state, now=NOW):
    return list(content.plan(state, now, EN).read)


def reading(ref: Ref, **values):
    return content.Reading(ref, Content({"title": "A"} | values), "en")


def read_all(state, answers, now=NOW):
    """Read a batch. *answers* has the error key or the values for a link."""
    reads = batch.Batch(state, due(state, now))
    asked = []
    while read := reads.next(state):
        asked.append(read.ref.id)
        answer = answers.get(read.ref.id, {})
        if isinstance(answer, str):
            reads.fail(answer)
        else:
            reads.took(reading(read.ref, **answer))
    return asked, reads, reads.step(state, context(now=now)).state


@pytest.mark.parametrize("key", ["lookup_bad_reply", "lookup_not_found"])
def test_a_record_that_always_fails_stops_no_other_one(key):
    state = linked(3)
    asked, reads, state = read_all(state, {"1": key})
    assert (asked, reads.stopped) == (["1", "2", "3"], False)
    assert due(state) == []
    assert [marks.row_of(state, f"n{n}")["at"] for n in (1, 2, 3)] == ["", NOW, NOW]
    assert marks.row_of(state, "n1")["fails"] == 1


@pytest.mark.parametrize(
    "key", ["lookup_offline", "lookup_busy", "lookup_refused", "lookup_no_key", "x"]
)
def test_an_error_of_the_source_stops_the_batch(key):
    state = linked(3)
    asked, reads, state = read_all(state, {"2": key})
    assert (asked, reads.stopped, reads.failed) == (["1", "2"], True, {})
    assert reads.pause() == batch.RETRY
    # The record is not guilty, so it has no pause.
    assert due(state) == ["n2", "n3"]


def test_3_bad_replies_in_a_row_are_a_source_that_is_down():
    bad = "lookup_bad_reply"
    asked, reads, state = read_all(linked(5), dict.fromkeys("1234", bad))
    assert (asked, reads.stopped) == (["1", "2", "3"], True)
    # They wait now, so the next batch comes to the other ones.
    asked, _, state = read_all(state, dict.fromkeys("1234", bad))
    assert asked == ["4", "5"]
    assert marks.row_of(state, "n5")["at"] == NOW
    # An answer between them shows that the source works.
    for answer in ("lookup_not_found", {}):
        answers = dict.fromkeys("1245", bad) | {"3": answer}
        asked, reads, _ = read_all(linked(5), answers)
        assert (asked, reads.stopped) == (["1", "2", "3", "4", "5"], False)


def test_a_bad_value_drops_only_its_own_reading():
    state = linked(3)
    _, _, state = read_all(state, {"2": {"year": 2999}})
    assert [marks.row_of(state, f"n{n}")["at"] for n in (1, 2, 3)] == [NOW, "", NOW]
    assert marks.row_of(state, "n2")["fails"] == 1
    assert due(state) == []


def test_the_size_and_the_pace():
    for count, left, pause in ((20, 0, batch.QUICK), (21, 1, batch.PACE)):
        asked, reads, state = read_all(linked(count), {})
        assert (len(asked), len(due(state))) == (batch.BATCH, left)
        assert reads.pause() == pause


def test_an_item_that_a_user_changed_is_left_out():
    """A change during the reads, before the own read of an item or after it."""
    start = linked(4)
    reads = batch.Batch(start, due(start))
    read = reads.next(start)
    assert read.item_id == "n1"
    reads.took(reading(read.ref, description="Old"))
    read = reads.next(start)
    reads.fail("lookup_not_found")
    newer = reading(Ref("tmdb", "1"), description="New")
    state = content.fill(start, "n1", newer, context(), link=True).state
    data = {"refs": {"tmdb": "2"}, "genres": ["Mine"]}
    state = tr.update_item(state, "n2", data, context()).state
    state = tr.delete_item(state, "n3").state
    read = reads.next(state)
    assert read.item_id == "n4"
    state = tr.update_item(state, "n4", {"refs": {}}, context()).state
    reads.took(reading(read.ref))
    assert reads.next(state) is None
    after = reads.step(state, context())
    assert (after.state, after.events) == (state, ())


def test_an_item_with_no_link_gets_no_read():
    start = linked(1)
    state = tr.update_item(start, "n1", {"refs": {}}, context()).state
    assert batch.Batch(start, ["n1", "gone"]).next(state) is None


def test_the_read_says_if_the_poster_comes_too():
    state = linked(2)
    file = content.Reading(Ref("tmdb", "1"), Content({"title": "A"}), "en", "f.jpg")
    state = content.fill(state, "n1", file, context()).state
    state = content.remove_poster(state, "n1").state
    reads = batch.Batch(state, ["n1", "n2"])
    got = [reads.next(state), reads.next(state)]
    assert [(read.poster, read.row) for read in got] == [
        (False, marks.row_of(state, "n1")),
        (True, marks.row_of(state, "n2")),
    ]


def test_a_renewal_that_fails_has_some_tries_before_the_removal():
    """The content goes only if the record gives a bad reply for 25 days."""
    source = SOURCES["tmdb"]
    _, _, state = read_all(linked(1), {})
    start, tries = datetime.fromisoformat(NOW), 0
    for hour in range(source.renew_days * 24, source.keep_days * 24):
        now = (start + timedelta(hours=hour)).isoformat()
        assert content.plan(state, now, EN).remove == ()
        if due(state, now):
            tries += 1
            _, _, state = read_all(state, {"1": "lookup_bad_reply"}, now)
    assert tries == 7


# ── The pace ─────────────────────────────────────────────────────────────────


def test_the_time_of_the_next_batch():
    pace = batch.Pace()
    assert pace.left(0.0) == 0
    number = pace.start(100.0)
    # A batch that never ends, such as with a full disk, leaves the long wait.
    assert pace.left(100.0) == batch.RETRY
    pace.end(number, 130.0)
    assert (pace.left(100.0), pace.left(130.0), pace.left(140.0)) == (30.0, 0, 0)


def test_a_new_token_starts_at_once():
    pace = batch.Pace()
    number = pace.start(100.0)
    pace.restart()
    assert pace.left(100.0) == 0
    # The batch with the old token ends after that.
    pace.end(number, 1000.0)
    assert pace.left(100.0) == 0
    pace.end(pace.start(100.0), 300.0)
    assert pace.left(100.0) == 200


@given(st.lists(st.sampled_from(["start", "end", "restart"]), max_size=12))
def test_a_restart_is_never_lost(steps):
    """After a restart there is no wait, until a later batch starts."""
    pace, numbers, is_new = batch.Pace(), [], False
    for step in steps:
        if step == "start":
            numbers.append(pace.start(0.0))
            is_new = False
        elif step == "restart":
            pace.restart()
            is_new = True
        elif numbers:
            pace.end(numbers.pop(0), 50.0)
        if is_new:
            assert pace.left(0.0) == 0
