"""The to-do list of each person: the items with the status ``want``.

* A to-do item that is done sets the status ``done``.
* A new to-do item gives the status ``want`` to the item with that title. If there is
  none, it adds the item.
* A deleted to-do item removes the status. The rating, the dates and the notes stay.

Home Assistant lets each user change each to-do list. So each method here checks that
the caller is the person or an admin.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import people
from .const import DOMAIN
from .core import rules, transitions, wishlist
from .core.fields import MediaError
from .core.models import Record, State
from .core.transitions import Change, Context
from .entity import PersonEntity, async_add_for_people
from .runtime import MediaConfigEntry
from .services import error_of
from .store import Step

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MediaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the list of each person."""
    async_add_for_people(
        hass, entry, async_add_entities, lambda person: [UpNextList(entry, person)]
    )


class UpNextList(PersonEntity, TodoListEntity):
    """What a person wants to watch, hear or play."""

    _attr_icon = "mdi:playlist-star"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
    )

    def __init__(self, entry: MediaConfigEntry, person: people.Person) -> None:
        super().__init__(entry, "up_next", person)
        #: The sections that :attr:`todo_items` read, and the result.
        self._read: tuple[Any, Any, list[TodoItem]] | None = None

    @property
    def todo_items(self) -> list[TodoItem] | None:
        """The items, the oldest wish first.

        Home Assistant shows them to each user, also while the entity is unavailable. It
        asks for them again for each to-do item that a call removes.
        """
        if not self.available:
            return None
        items, statuses = self.document["items"], self.document["statuses"]
        if (
            self._read is None
            or self._read[0] is not items
            or self._read[1] is not statuses
        ):
            self._read = items, statuses, self._build_items()
        return self._read[2]

    def _build_items(self) -> list[TodoItem]:
        return [
            TodoItem(
                uid=item["id"],
                summary=wishlist.text_of(item),
                status=TodoItemStatus.NEEDS_ACTION,
            )
            for item in rules.with_status(self.document, self.person.id, "want")
        ]

    async def _async_change(self, step: Step) -> None:
        """Change the document, if the caller is the person or an admin."""
        # Home Assistant puts the context of the call on the entity first.
        user_id = self._context.user_id if self._context else None
        caller = await people.async_caller(self.hass, user_id)
        if not caller.is_admin and caller.person_id != self.person.id:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="todo_not_allowed",
                translation_placeholders={"person": self.person.name},
            )
        try:
            await self._store.async_apply(step, context=self._context)
        except MediaError as err:
            raise error_of(err) from err

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Give the status ``want`` to the item with this title."""
        title = item.summary or ""

        def step(state: State, ctx: Context) -> Change:
            found = self._store.titles.find(state, title)
            change = (
                Change(state, found, ())
                if found
                else transitions.add_item(state, {"title": title}, ctx)
            )
            want = {"status": "want"}
            return change.then(lambda s, record: self._set(s, record["id"], want, ctx))

        # The first read of many titles takes some time.
        await self.hass.async_add_executor_job(self._store.titles.update, self.document)
        await self._async_change(step)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Set the status ``done`` when the to-do item is done."""
        if item.uid is None or item.status != TodoItemStatus.COMPLETED:
            return
        uid, done = item.uid, {"status": "done"}
        await self._async_change(lambda state, ctx: self._set(state, uid, done, ctx))

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Take the status ``want`` from each item."""
        person_id = self.person.id
        await self._async_change(
            lambda state, ctx: transitions.unwant(state, uids, person_id, ctx)
        )

    def _set(self, state: State, item_id: str, data: Record, ctx: Context) -> Change:
        return transitions.set_status(state, item_id, self.person.id, data, ctx)
