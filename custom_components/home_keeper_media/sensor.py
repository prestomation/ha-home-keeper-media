"""The sensors: the counts of the home, and the progress of each person."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .core import rules
from .core.models import State
from .entity import MediaEntity, PersonEntity, async_add_for_people
from .people import Person
from .runtime import MediaConfigEntry
from .store import today

PARALLEL_UPDATES = 0

#: An attribute is in each state change of the sensor, so the list has a limit.
MAX_TITLES = 10


@dataclass(frozen=True, kw_only=True)
class CountDescription(SensorEntityDescription):
    """A count of the home."""

    count: Callable[[State], int]


def _overdue(state: State) -> int:
    day = today()
    return sum(rules.is_overdue(loan, day) for loan in state["loans"].values())


COUNTS = (
    CountDescription(
        key="items",
        icon="mdi:movie-open",
        count=lambda state: len({c["item_id"] for c in state["copies"].values()}),
    ),
    CountDescription(
        key="loans_out",
        icon="mdi:account-arrow-right",
        count=lambda state: len(rules.open_loans(state)),
    ),
    CountDescription(key="loans_overdue", icon="mdi:calendar-clock", count=_overdue),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MediaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(CountSensor(entry, count) for count in COUNTS)

    def build(person: Person) -> list[PersonEntity]:
        return [FinishedSensor(entry, person), InProgressSensor(entry, person)]

    async_add_for_people(hass, entry, async_add_entities, build)


class CountSensor(MediaEntity, SensorEntity):
    """1 count of the home."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    entity_description: CountDescription

    def __init__(self, entry: MediaConfigEntry, description: CountDescription) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int:
        """The count."""
        return self.entity_description.count(self.document)


class FinishedSensor(PersonEntity, SensorEntity):
    """The items that a person finished this year."""

    _attr_icon = "mdi:check-all"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, entry: MediaConfigEntry, person: Person) -> None:
        super().__init__(entry, "finished_this_year", person)

    @property
    def native_value(self) -> int:
        """The count."""
        year = dt_util.now().year
        return rules.done_in_year(self.document, self.person.id, year)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The goal of the person, and the year of the count."""
        settings = rules.settings_of(self.document, self.person.id)
        return {"goal": settings["yearly_goal"], "year": dt_util.now().year}


class InProgressSensor(PersonEntity, SensorEntity):
    """The items that a person started."""

    _attr_icon = "mdi:play-circle"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: MediaConfigEntry, person: Person) -> None:
        super().__init__(entry, "in_progress", person)

    def _titles(self) -> list[str]:
        rows = rules.with_status(self.document, self.person.id, "started")
        return [item["title"] for item in rows]

    @property
    def native_value(self) -> int:
        """The count."""
        return len(self._titles())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The titles, at most :data:`MAX_TITLES`."""
        return {"titles": self._titles()[:MAX_TITLES]}
