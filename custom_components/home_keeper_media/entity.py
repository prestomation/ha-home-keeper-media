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
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_added_domain,
    async_track_state_change_event,
    async_track_time_change,
)

from . import people
from .const import DOMAIN, NAME, SIGNAL_CHANGED
from .core import rules
from .core.models import State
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

    async def async_added_to_hass(self) -> None:
        """Follow the person too, because Home Assistant can remove it."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_state_change_event(
                self.hass, self.person.entity_id, self._async_person_changed
            )
        )

    @callback
    def _async_person_changed(self, event: Event[EventStateChangedData]) -> None:
        # A person who goes from room to room changes their state often.
        if event.data["new_state"] is None or event.data["old_state"] is None:
            self.async_write_ha_state()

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
    """Add the entities of each person now, and of each new person later."""
    known: set[str] = set()

    @callback
    def add(_event: Any = None) -> None:
        new = [person for person in people.persons(hass) if person.id not in known]
        known.update(person.id for person in new)
        if entities := [entity for person in new for entity in build(person)]:
            async_add_entities(entities)

    entry.async_on_unload(
        async_track_state_added_domain(hass, people.PERSON_DOMAIN, add)
    )
    add()
