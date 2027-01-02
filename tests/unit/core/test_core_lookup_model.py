"""Stateful model tests of the lookup: the token, and the content with its posters.

Each machine keeps a simple model beside the code. The model says what must be true
after each step, in another way than the code does it.
"""

from __future__ import annotations

import itertools
import json
from datetime import datetime, timedelta

import hypothesis.strategies as st
import pytest
from core_support import NOW, check_events, examples, hex_context
from hypothesis import settings
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from custom_components.home_keeper_media.core import (
    content,
    document,
    lookup,
    marks,
    models,
    transfer,
)
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.batch import Batch
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import Access, Content, Ref

# ── The token ────────────────────────────────────────────────────────────────

TOKENS = st.sampled_from(["a", "b"])
NO_ANSWER = ["lookup_offline", "lookup_busy", "cancelled"]


class TokenMachine(RuleBasedStateMachine):
    """A user changes the token, TMDB changes its mind, and reads take some time."""

    def __init__(self) -> None:
        super().__init__()
        self.access = Access()
        self.token: str | None = None
        self.good: set[str] = set()
        self.reads: list[str] = []
        #: What the newest answer about the token of the entry said.
        self.last_answer: str | None = None

    @rule(token=TOKENS)
    def save(self, token):
        """A flow stores a token after TMDB accepted it."""
        self.good.add(token)
        self.token, self.access, self.last_answer = token, Access(), "good"

    @rule()
    def remove(self):
        self.token, self.access, self.last_answer = None, Access(), None

    @rule(token=TOKENS)
    def tmdb_stops_to_accept(self, token):
        self.good.discard(token)

    @precondition(lambda self: self.token)
    @rule()
    def start_a_read(self):
        self.reads.append(self.token)

    @precondition(lambda self: self.reads)
    @rule(n=st.integers(0, 9), no_answer=st.none() | st.sampled_from(NO_ANSWER))
    def end_a_read(self, n, no_answer):
        """The reads can end in another order, and after the token changed."""
        self.answer(self.reads.pop(n % len(self.reads)), no_answer)

    @precondition(lambda self: self.token)
    @rule(token=TOKENS, no_answer=st.none() | st.sampled_from(NO_ANSWER))
    def change_the_token_during_a_read(self, token, no_answer):
        """TMDB refuses the new token, and then comes the answer for the old one."""
        old = self.token
        self.save(token)
        self.good.discard(token)
        self.read_at_once()
        self.answer(old, no_answer)

    @precondition(lambda self: self.token)
    @rule()
    def read_at_once(self):
        self.answer(self.token, None)

    def answer(self, used, no_answer):
        error = no_answer or (None if used in self.good else "lookup_refused")
        self.access = self.access.after(used, self.token, error)
        if used == self.token and no_answer is None:
            self.last_answer = "good" if used in self.good else "refused"

    @rule(error=st.none() | st.sampled_from(["lookup_refused", *NO_ANSWER]))
    def a_read_with_no_token_says_nothing(self, error):
        assert self.access.after(None, None, error) == self.access

    @invariant()
    def the_status_is_the_newest_answer(self):
        if self.token is None:
            want = "no_key"
        else:
            want = "refused" if self.last_answer == "refused" else "ready"
        assert self.access.status(self.token) == want

    @invariant()
    def the_token_is_not_in_the_text(self):
        assert repr(self.access) == "Access()"


# ── The content and the posters ──────────────────────────────────────────────

FIELDS = lookup.TMDB.fields
TEXT_FIELDS = ("title", "description", "movie.original_title")
LIST_FIELDS = ("genres", "movie.directors", "movie.cast")
NUMBER_FIELDS = ("year", "movie.runtime")
ITEMS = st.integers(0, 9)
RECORDS = st.sampled_from(["1", "2"])
FOLDER_START = 1_000_000.0


def value_for(field: str, text: str, number: int, *, empty: bool):
    """A value of the type of the field. A text says who wrote it."""
    if field in LIST_FIELDS:
        return [] if empty else [text]
    if field in NUMBER_FIELDS:
        return None if empty else number
    return "" if empty else text


def read(item, field):
    section, _, name = field.rpartition(".")
    return item["kinds"].get(section, {}).get(name) if section else item[name]


class ContentMachine(RuleBasedStateMachine):
    """Items with links, a source that changes, a folder with posters, and the time.

    Each text of the source starts with ``tmdb``, and each one of the user with
    ``user``. The numbers of the source are odd, and the ones of the user are even.
    ``typed`` has the last value that the user gave each field.
    """

    def __init__(self) -> None:
        super().__init__()
        self.state = models.empty_state()
        self.ctx = hex_context()
        self.now = datetime.fromisoformat(NOW)
        self.numbers = itertools.count(1)
        self.typed: dict[tuple[str, str], object] = {}
        #: The records that TMDB has, with a number that changes with the record.
        self.source = {"1": 1, "2": 2}
        self.has_token = True
        self.language = "en"
        #: The folder: the time of each file.
        self.files: dict[str, float] = {}
        self.known: set[str] = set()
        #: The items whose poster of TMDB the user removed.
        self.no_poster: set[str] = set()
        #: A read that takes some time, with the document from before it.
        self.batch: tuple[models.State, Batch] | None = None
        #: The records that always give a bad reply, or a bad value.
        self.bad: dict[str, str] = {}

    # ── Help ─────────────────────────────────────────────────────────────────

    @property
    def context(self) -> tr.Context:
        return tr.Context(self.now.isoformat(), "2026-10-04", self.ctx.new_id)

    @property
    def clock(self) -> float:
        passed = self.now - datetime.fromisoformat(NOW)
        return FOLDER_START + passed.total_seconds()

    @property
    def languages(self) -> dict[str, str]:
        return {"tmdb": self.language} if self.has_token else {}

    def pick(self, n: int) -> str | None:
        keys = list(self.state["items"])
        return keys[n % len(keys)] if keys else None

    def apply(self, change) -> None:
        """Store a change, and delete the posters that it drops, as the integration."""
        check_events(change)
        self.state = change.state
        now = content.poster_files(self.state)
        for file in content.unused(self.state, self.known - now):
            self.files.pop(file, None)
        self.known = now

    def save_poster(self, source: str) -> str:
        name = f"{source}-{next(self.numbers):032x}.jpg"
        self.files[name] = self.clock
        return name

    def read_record(self, record: str, *, poster: bool, comes: bool):
        version = self.source[record]
        values: dict = {"movie": {}}
        for n, field in enumerate(FIELDS):
            # Each version of a record lacks another field, but never the title.
            empty = field != "title" and (version + n) % 5 == 0
            value = value_for(
                field, f"tmdb {record} {version}", 1001 + 2 * version, empty=empty
            )
            section, _, name = field.rpartition(".")
            (values[section] if section else values)[name] = value
        file = self.save_poster("tmdb") if poster and comes else ""
        due = poster and not comes
        return content.Reading(
            Ref("tmdb", record), Content(values), self.language, file, due
        )

    def drop_unused(self, reading) -> None:
        """What the integration does after a change that can have left a file."""
        for file in content.unused(self.state, [reading.poster]):
            self.files.pop(file, None)

    def is_movie(self, key: str) -> bool:
        return self.state["items"][key]["kind"] == "movie"

    def forget_the_emptied_fields(self, key: str) -> None:
        """A later link starts new, so it fills each field that is empty."""
        for field in FIELDS:
            if not self.typed.get((key, field), "-"):
                del self.typed[key, field]
        self.no_poster.discard(key)

    def forget_the_link(self, key: str, *stays: str) -> None:
        """The item has no link, so each value that is left belongs to the user."""
        self.forget_the_emptied_fields(key)
        for field in stays:
            if value := read(self.state["items"][key], field):
                self.typed[key, field] = value

    # ── The user ─────────────────────────────────────────────────────────────

    @initialize(record=RECORDS)
    def start(self, record):
        self.add_from_the_search(record, False, True)

    @precondition(lambda self: self.has_token)
    @rule(record=RECORDS, own_title=st.booleans(), comes=st.booleans())
    def add_from_the_search(self, record, own_title, comes):
        if record not in self.source or len(self.state["items"]) > 4:
            return
        reading = self.read_record(record, poster=True, comes=comes)
        data = {"title": "user title"} if own_title else {}
        change = content.add_item(self.state, data, reading, self.context)
        self.apply(change)
        if own_title:
            self.typed[change.record["id"], "title"] = "user title"

    @rule(link=st.none() | RECORDS)
    def add_by_hand(self, link):
        """A user types an item, or an import brings one with a link."""
        if len(self.state["items"]) > 4:
            return
        data = {"title": "user title", "refs": {"tmdb": link} if link else {}}
        change = tr.add_item(self.state, data, self.context)
        self.apply(change)
        self.typed[change.record["id"], "title"] = "user title"

    @rule(n=ITEMS, field=st.sampled_from(FIELDS), empty=st.booleans())
    def type_a_value(self, n, field, empty):
        if (key := self.pick(n)) is None:
            return
        empty = empty and field != "title"
        number = 1000 + 2 * next(self.numbers) % 1000
        value = value_for(field, f"user {number}", number, empty=empty)
        before = read(self.state["items"][key], field)
        if before == value or (empty and not before):
            # The user changed nothing.
            return
        section, _, name = field.rpartition(".")
        data = {section: {name: value}} if section else {name: value}
        self.apply(tr.update_item(self.state, key, data, self.context))
        self.typed[key, field] = value
        has_link = marks.ref_of(self.state["items"][key])
        if empty and not has_link and key not in self.state["local"].get("lookup", {}):
            # A later link fills each field that is empty.
            del self.typed[key, field]

    @rule(link=RECORDS, field=st.sampled_from(FIELDS[1:]))
    def type_and_empty_before_the_first_read(self, link, field):
        """The field had no value, so only the mark says that a user emptied it."""
        self.add_by_hand(link)
        for empty in (False, True):
            self.type_a_value(len(self.state["items"]) - 1, field, empty)

    @precondition(lambda self: self.has_token)
    @rule(
        n=ITEMS,
        record=st.none() | RECORDS,
        comes=st.booleans(),
        meanwhile=st.sampled_from(["nothing", "no poster", "no link", "kind"]),
    )
    def refresh(self, n, record, comes, meanwhile):
        """A refresh. With *record*, the user selects another record.

        *meanwhile* is what the user does on another screen during the read.
        """
        if (key := self.pick(n)) is None:
            return
        start = self.state
        link = marks.ref_of(start["items"][key])
        wanted = record or (link and link.id)
        if wanted not in self.source:
            return
        poster = marks.wants_poster(marks.row_of(self.state, key), link=bool(record))
        reading = self.read_record(wanted, poster=poster, comes=comes)
        if meanwhile == "no poster":
            self.remove_the_poster(n)
        elif meanwhile == "no link":
            self.unlink(n)
        elif meanwhile == "kind":
            self.change_the_kind(n)
        is_link = bool(record)
        if marks.ref_of(self.state["items"][key]) != link:
            # The user who removed the link was later, so the item has no link.
            with pytest.raises(MediaError, match="lookup_changed"):
                content.refresh(
                    self.state, start, key, reading, self.context, link=is_link
                )
            self.drop_unused(reading)
            return
        if not self.is_movie(key):
            with pytest.raises(MediaError, match="lookup_kind"):
                content.refresh(
                    self.state, start, key, reading, self.context, link=is_link
                )
            self.drop_unused(reading)
            return
        self.apply(
            content.refresh(self.state, start, key, reading, self.context, link=is_link)
        )
        self.drop_unused(reading)
        if record:
            # A new link fills each empty field, also one that the user emptied.
            self.forget_the_emptied_fields(key)
            assert self.poster(key) or not comes
        assert self.state["items"][key]["refs"] == {"tmdb": wanted}

    @rule(n=ITEMS)
    def unlink(self, n):
        if (key := self.pick(n)) is None:
            return
        self.apply(content.unlink_item(self.state, key))
        self.assert_no_content(key, title_stays=("title",))
        assert key not in self.state["local"].get("lookup", {})
        self.forget_the_link(key, "title")

    @rule(n=ITEMS, link=st.none() | RECORDS)
    def change_the_refs_with_a_service(self, n, link):
        if (key := self.pick(n)) is None:
            return
        data = {"refs": {"tmdb": link} if link else {}}
        if link and not self.is_movie(key):
            with pytest.raises(MediaError, match="lookup_kind"):
                tr.update_item(self.state, key, data, self.context)
            return
        self.apply(tr.update_item(self.state, key, data, self.context))

    @rule(n=ITEMS)
    def change_the_kind(self, n):
        """The link and its content go, and the values of the user stay."""
        if (key := self.pick(n)) is None:
            return
        data = {"kind": "movie"}
        if self.is_movie(key):
            data = {"kind": "other", "other": {"label": "user label"}}
        own = self.state["items"][key]["poster"]
        change = tr.update_item(self.state, key, data, self.context)
        assert len(change.events) == 1
        self.apply(change)
        assert self.state["items"][key]["poster"] == own
        self.assert_no_content(key, title_stays=("title",))
        self.forget_the_link(key, "title")

    @rule(n=ITEMS)
    def load_a_document_of_an_old_version(self, n):
        """0.1.0b2 to b5 changed only the kind, and the link stayed."""
        if (key := self.pick(n)) is None or not self.is_movie(key):
            return
        item = self.state["items"][key]
        kinds = item["kinds"] | {"other": {"label": "user label"}}
        items = self.state["items"] | {key: item | {"kind": "other", "kinds": kinds}}
        old = json.dumps(self.state | {"items": items})
        self.state = document.load(json.loads(old))
        self.tidy()
        self.forget_the_link(key, "title")

    @rule(n=ITEMS)
    def delete(self, n):
        if (key := self.pick(n)) is None:
            return
        self.apply(tr.delete_item(self.state, key))
        self.typed = {k: v for k, v in self.typed.items() if k[0] != key}
        self.no_poster.discard(key)

    @rule(n=ITEMS)
    def use_an_own_poster(self, n):
        if (key := self.pick(n)) is None:
            return
        file = self.save_poster("own")
        self.apply(content.set_poster(self.state, key, file))
        assert self.poster(key) == (file, "own")

    @rule(n=ITEMS)
    def remove_the_poster(self, n):
        if (key := self.pick(n)) is None:
            return
        before = self.poster(key)
        self.apply(content.remove_poster(self.state, key))
        if before is None or before[1] == "tmdb":
            assert self.poster(key) is None
            if before:
                self.no_poster.add(key)
        else:
            assert self.poster(key) != before

    def poster(self, key):
        return content.poster_of(self.state, self.state["items"][key])

    # ── The world ────────────────────────────────────────────────────────────

    @rule(on=st.booleans())
    def change_the_token(self, on):
        self.has_token = on

    @rule(language=st.sampled_from(["en", "sv"]))
    def change_the_language(self, language):
        self.language = language

    @rule(record=RECORDS, there=st.booleans())
    def change_the_source(self, record, there):
        self.source.pop(record, None)
        if there:
            self.source[record] = next(self.numbers)

    @rule(record=RECORDS, how=st.sampled_from(["", "bad reply", "bad value"]))
    def break_a_record(self, record, how):
        self.bad = {k: v for k, v in self.bad.items() if k != record}
        if how:
            self.bad[record] = how

    @rule(hours=st.sampled_from([1, 20, 24 * 40, 24 * 160, 24 * 400]))
    def wait(self, hours):
        self.now += timedelta(hours=hours)

    @precondition(lambda self: self.files)
    @rule(n=ITEMS)
    def lose_a_file(self, n):
        del self.files[sorted(self.files)[n % len(self.files)]]

    @rule()
    def stop_during_a_save(self):
        """A file is there, and its change never comes."""
        self.save_poster("tmdb")

    # ── The background ───────────────────────────────────────────────────────

    def tidy(self) -> list[str]:
        """The first part of a pass, with its rules."""
        change = content.tidy(self.state, self.now.isoformat(), self.languages)
        self.apply(change)
        for key, item in self.state["items"].items():
            row = marks.row_of(self.state, key)
            link = marks.ref_of(item)
            if link is None:
                self.assert_no_content(key, title_stays=marks.NAME_FIELDS)
                self.forget_the_link(key, "title")
            if not self.has_token or link != Ref(row["source"], row["id"]):
                self.assert_no_content(key, title_stays=marks.NAME_FIELDS)
            if row["at"]:
                age = self.now - datetime.fromisoformat(row["at"])
                assert age < timedelta(days=lookup.TMDB.keep_days)
        # A second pass has nothing to take out, so a pass cannot call itself forever.
        again = content.tidy(self.state, self.now.isoformat(), self.languages)
        # Only the order can be another one: an item with no content comes first.
        assert again.events == ()
        assert set(again.record["read"]) == set(change.record["read"])
        assert all(again.state[k] is self.state[k] for k in self.state)
        assert self.has_token or change.record["read"] == []
        return change.record["read"]

    @rule()
    def start_a_batch(self):
        due = self.tidy()
        self.drop_batch()
        batch = Batch(self.state, due)
        while read := batch.next(self.state):
            record = read.ref.id
            how = self.bad.get(record)
            if record not in self.source:
                batch.fail("lookup_not_found")
            elif how == "bad reply":
                batch.fail("lookup_bad_reply")
            else:
                reading = self.read_record(record, poster=read.poster, comes=True)
                if how:
                    reading.content.values["year"] = 2999
                batch.took(reading)
        self.batch = (self.state, batch)

    def drop_batch(self):
        if self.batch:
            for reading in self.batch[1].readings.values():
                self.drop_unused(reading)
        self.batch = None

    @precondition(lambda self: self.batch)
    @rule()
    def end_the_batch(self):
        """The user can have done anything since the start of the batch."""
        start, batch = self.batch
        before = self.state
        change = batch.step(self.state, self.context)
        self.apply(change)
        self.drop_batch()
        for key, item in before["items"].items():
            assert self.state["items"][key]["refs"] == item["refs"]
            row = marks.row_of(before, key)
            if row != marks.row_of(start, key):
                assert self.state["items"][key] == item
                assert marks.row_of(self.state, key) == row

    @precondition(lambda self: self.has_token)
    @rule(n=ITEMS, record=RECORDS, comes=st.booleans())
    def refresh_during_a_batch(self, n, record, comes):
        """An item with a new link is due, and the user does not wait for the batch."""
        self.change_the_refs_with_a_service(n, record)
        self.start_a_batch()
        self.refresh(n, None, comes, "nothing")
        self.end_the_batch()

    @rule()
    def work_until_nothing_is_due(self):
        """A bad record stops no other one, and each good one has its newest content."""
        self.drop_batch()
        new: dict[str, content.Reading] = {}
        for _ in range(4):
            self.start_a_batch()
            new |= self.batch[1].readings
            if not self.batch[1].readings and not self.batch[1].failed:
                break
            self.end_the_batch()
        else:
            raise AssertionError("the background never stops")
        if not self.has_token:
            return
        for key, item in self.state["items"].items():
            row, ref = marks.row_of(self.state, key), marks.ref_of(item)
            if key not in new or self.bad.get(ref.id):
                continue
            assert (row["id"], row["language"]) == (ref.id, self.language)
            values = new[key].content.values
            for field in FIELDS:
                section, _, name = field.rpartition(".")
                want = (values[section] if section else values)[name]
                if (key, field) not in self.typed:
                    assert read(item, field) == want, field

    @rule(days=st.sampled_from([1, 30]), bad=RECORDS)
    def a_bad_record_stops_no_other_one(self, days, bad):
        """After its pause at the latest, each good link has content."""
        self.break_a_record(bad, "bad reply")
        for link in (bad, *{"1", "2"} - {bad}):
            self.add_by_hand(link)
        self.has_token = True
        self.now += timedelta(days=days)
        self.work_until_nothing_is_due()
        for key, item in self.state["items"].items():
            ref, row = marks.ref_of(item), marks.row_of(self.state, key)
            if ref and ref.id in self.source and ref.id not in self.bad:
                pause = content.pause_after(row["fails"])
                is_waiting = row["tried"] and self.now < pause + (
                    datetime.fromisoformat(row["tried"])
                )
                assert row["at"] or is_waiting

    @rule()
    def move_to_a_new_home(self):
        """The export goes into an empty document. The files do not come with it."""
        self.drop_batch()
        data = json.loads(json.dumps(transfer.build_export(self.state)))
        for key in self.state["items"]:
            if marks.ref_of(self.state["items"][key]) is None:
                self.forget_the_link(key, *marks.NAME_FIELDS)
        plan = transfer.plan_import(models.empty_state(), data, self.context)
        assert plan.problems == []
        again = transfer.plan_import(self.state, data, self.context)
        assert all(again.state[name] == self.state[name] for name in self.state)
        self.state, self.files, self.known = plan.state, {}, set()
        for key in self.state["items"]:
            self.assert_no_content(key, title_stays=marks.NAME_FIELDS)

    @rule()
    def clean_up(self):
        """The daily check. It asks for a lost poster again."""
        named = content.poster_files(self.state)
        delete, missing = content.sweep(self.state, self.files, self.clock)
        assert not delete & named
        for file in delete:
            assert self.clock - self.files[file] > content.KEEP_SECONDS
            del self.files[file]
        for file, time in self.files.items():
            fresh = self.clock - time <= content.KEEP_SECONDS
            assert file in named or fresh, file
        self.apply(content.lost_posters(self.state, missing))
        for key, item in self.state["items"].items():
            file = marks.row_of(self.state, key)["poster"]
            assert not file or file in self.files
            # The picture of a user cannot come back, so its name stays.
            assert item["poster"] is None or content.is_own(item["poster"])

    @rule()
    def reload(self):
        loaded = document.load(json.loads(json.dumps(self.state)))
        assert loaded == self.state
        self.state = loaded

    # ── What is always true ──────────────────────────────────────────────────

    def assert_no_content(self, key, title_stays):
        for field in FIELDS:
            if field in title_stays or (key, field) in self.typed:
                continue
            value = read(self.state["items"][key], field)
            assert "tmdb" not in str(value), (field, value)
            if field in NUMBER_FIELDS:
                assert value is None or value % 2 == 0, (field, value)
        poster = self.poster(key)
        assert poster is None or poster[1] == "own"

    @invariant()
    def only_a_movie_has_a_link_and_content(self):
        for key, item in self.state["items"].items():
            if item["kind"] != "movie":
                assert item["refs"] == {}
                assert key not in self.state["local"].get("lookup", {})
                self.assert_no_content(key, title_stays=("title",))

    @invariant()
    def each_value_of_the_user_stays(self):
        for (key, field), value in self.typed.items():
            assert read(self.state["items"][key], field) == value, field

    @invariant()
    def a_removed_poster_stays_away(self):
        for key in self.no_poster:
            poster = self.poster(key)
            assert poster is None or poster[1] == "own"


for machine in (TokenMachine, ContentMachine):
    machine.TestCase.settings = settings(
        max_examples=examples(500), stateful_step_count=40
    )
TestToken = TokenMachine.TestCase
TestContent = ContentMachine.TestCase
