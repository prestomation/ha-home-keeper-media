"""The base of the entities, and the entities of each person.

An entity has no poll. It reads the document again after a change, and at midnight,
because the overdue loans and the year depend on the date.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    async_get_current_platform,
)
from homeassistant.helpers.event import (
    EventStateChangedData,
    TrackStates,
    async_track_state_change_filtered,
    async_track_time_change,
)

from . import people
from .const import DOMAIN, NAME, SIGNAL_CHANGED
from .core import rules
from .core.models import State
from .runner import Runner
from .runtime import MediaConfigEntry


class MediaEntity(Entity):
    """An entity on the 1 device of the integration."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: MediaConfigEntry, key: str) -> None:
        self._store = entry.runtime_data.store
        self._attr_translation_key = key
        self._attr_unique_id = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def document(self) -> State:
        """The document now."""
        return self._store.state

    async def async_added_to_hass(self) -> None:
        """Follow the document and the date."""
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_CHANGED, self._async_changed)
        )
        self.async_on_remove(
            async_track_time_change(
                self.hass, self._async_changed, hour=0, minute=0, second=0
            )
        )

    @callback
    def _async_changed(self, _: Any) -> None:
        self.async_write_ha_state()


class PersonEntity(MediaEntity):
    """An entity of 1 person.

    Home Assistant shows each entity to each user. So the entity is unavailable while
    the person does not share their status.
    """

    def __init__(
        self, entry: MediaConfigEntry, key: str, person: people.Person
    ) -> None:
        super().__init__(entry, key)
        self.person = person
        self._attr_unique_id = f"{person.id}_{key}"
        self._attr_translation_placeholders = {"person": person.name}

    @property
    def available(self) -> bool:
        """Whether the person is there, and shares their status."""
        shares = rules.settings_of(self.document, self.person.id)["share_status"]
        return shares and people.find(self.hass, self.person.id) is not None


@callback
def async_add_for_people(
    hass: HomeAssistant,
    entry: MediaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    build: Callable[[people.Person], Sequence[PersonEntity]],
) -> None:
    """Add the entities of each person now, and follow the people.

    A person can come, go, or get another name or another entity id. Home Assistant
    reads the name of an entity only when it is new, so a new name needs new entities.
    They have the same unique ids, so the settings of the user stay.
    """
    platform = async_get_current_platform()
    #: The name of each person with entities, by the id of the person.
    names: dict[str, str] = {}

    def renamed() -> dict[str, str]:
        return rules.new_names(names, {p.id: p.name for p in people.persons(hass)})

    @callback
    def add() -> None:
        present = {person.id: person for person in people.persons(hass)}
        new = renamed()
        names.update(new)
        if entities := [entity for key in new for entity in build(present[key])]:
            async_add_entities(entities)

    async def follow_people() -> None:
        new = renamed()
        for entity in list(platform.entities.values()):
            if not isinstance(entity, PersonEntity):
                continue
            if entity.person.id in new:
                await entity.async_remove()
            else:
                entity.async_write_ha_state()
        add()

    runner = Runner(hass, entry, follow_people)

    @callback
    def changed(event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        # A person who goes from room to room changes their state often.
        if old is None or new is None or old.name != new.name:
            runner.async_request()

    tracker = async_track_state_change_filtered(
        hass, TrackStates(False, set(), {people.PERSON_DOMAIN}), changed
    )
    entry.async_on_unload(tracker.async_remove)
    add()
