"""A model test of the requests, the timer and the runs of a job."""

from __future__ import annotations

from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from custom_components.home_keeper_media.core.schedule import Schedule, Waiting

DELAYS = st.sampled_from([0, 1, 1, 60])


class ScheduleMachine(RuleBasedStateMachine):
    """The work of ``runner.py``: a clock, a timer, a lock and the runs."""

    def __init__(self) -> None:
        super().__init__()
        self.schedule = Schedule()
        self.now = 0
        self.timer: int | None = None
        #: The number of changes, and how many of them a run saw.
        self.changes = 0
        self.seen = 0
        #: The runs that wait for the lock, and whether a run has it.
        self.timed = 0
        self.direct = 0
        self.is_running = False

    @rule(delay=DELAYS)
    def request(self, delay):
        """Something changes, and a link asks for a run."""
        self.changes += 1
        due = self.now + delay
        before = self.timer
        if self.schedule.request(due):
            self.timer = due
        assert self.timer == (due if before is None else min(before, due))
        assert self.schedule.due == self.timer

    @precondition(lambda self: self.timer is not None)
    @rule()
    def the_timer_fires(self):
        self.now, self.timer = max(self.now, self.timer), None
        self.timed += self.schedule.fire()

    @rule()
    def run_directly(self):
        """A link also runs its job after an own change."""
        self.direct += 1

    def begin(self):
        self.schedule.begin()
        self.seen = self.changes
        self.is_running = True

    @precondition(lambda self: not self.is_running and self.timed)
    @rule()
    def a_timed_run_begins(self):
        self.timed -= 1
        self.begin()

    @precondition(lambda self: not self.is_running and self.direct)
    @rule()
    def a_direct_run_begins(self):
        self.direct -= 1
        self.begin()

    @precondition(lambda self: self.is_running)
    @rule()
    def a_run_ends(self):
        self.is_running = False

    @invariant()
    def no_change_is_lost(self):
        """A run sees each change, or the timer or a waiting run will."""
        waits = self.timer is not None or self.timed or self.direct
        assert self.seen == self.changes or waits


TestSchedule = ScheduleMachine.TestCase


def test_requests_close_together_give_1_run():
    schedule = Schedule()
    assert [schedule.request(due) for due in (5, 6, 5, 4)] == [True, False, False, True]
    assert schedule.due == 4
    assert schedule.fire() is True
    # The run waits for the one before, and it sees this change too.
    assert schedule.request(8) is True
    assert schedule.fire() is False
    schedule.begin()
    assert schedule.request(9) is True
    assert schedule.fire() is True


def test_only_the_first_failure_is_a_warning():
    schedule = Schedule()
    assert [schedule.fail(), schedule.fail()] == [True, False]
    schedule.work()
    assert [schedule.fail(), schedule.fail()] == [True, False]


def test_each_thing_waits_for_its_own_time():
    waiting = Waiting(600)
    assert waiting.left(["a"], 100) == {"a": 600}
    assert waiting.left(["a", "b"], 699) == {"a": 1, "b": 600}
    assert waiting.left(iter(["a", "b"]), 700) == {"a": 0, "b": 599}
    assert waiting.left(["b"], 9000) == {"b": 0}
    # The time of a thing that was not so starts again.
    assert waiting.left(["a"], 9000) == {"a": 600}
    waiting.again("a")
    waiting.again("z")
    assert waiting.left(["a"], 9100) == {"a": 600}
