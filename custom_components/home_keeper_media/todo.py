"""The to-do list of each person: the items with the status ``want``.

* A to-do item that is done sets the status ``done``.
* A new to-do item gives the status ``want`` to the item with that title. If there is
  none, it adds the item.
* A deleted to-do item removes the status. The rating, the dates and the notes stay.

Home Assistant lets each user change each to-do list. So for a service call, each method
here checks that the user is the person or an admin. Assist calls the methods with no
service call and gives no user, so it can change each list.
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
from typing import Any

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import Context as HAContext
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import people
from .const import DOMAIN
from .core import rules, transitions, up_next, wishlist
from .core.fields import MediaError
from .entity import PersonEntity, async_add_for_people
from .runtime import MediaConfigEntry
from .services import error_of
from .store import Step

PARALLEL_UPDATES = 0

#: The context of the service call in this task, until a method takes it. The entity has
#: only 1 context, which stays after the call, and a second call replaces it. It is in a
#: list, so a task that got a copy of this variable sees that it is taken. The task is
#: the one that made the call, and Home Assistant calls the method in a new one.
_CALL: ContextVar[list[tuple[HAContext, asyncio.Task[Any] | None]]] = ContextVar(
    f"{DOMAIN}_todo_call"
)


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

    @callback
    def async_set_context(self, context: HAContext) -> None:
        """Keep the context also for the service call of this task.

        Home Assistant calls the method in the same step of the event loop. A read calls
        no method, so the context goes away after that step, and the caller of the read
        cannot use it before.
        """
        super().async_set_context(context)
        call = [(context, asyncio.current_task())]
        _CALL.set(call)
        self.hass.loop.call_soon(call.clear)

    async def _async_change(self, step: Step) -> None:
        """Change the document, if the caller can do that.

        Call it before any other ``await``.
        """
        context = self._take_context()
        if not await self._async_may_change(context):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="todo_not_allowed",
                translation_placeholders={"person": self.person.name},
            )
        # The first read of many titles takes some time.
        await self.hass.async_add_executor_job(self._store.titles.update, self.document)
        try:
            await self._store.async_apply(step, context=context)
        except MediaError as err:
            raise error_of(err) from err

    @callback
    def _take_context(self) -> HAContext | None:
        """The context of the service call that runs now, or None without a call.

        The events of the store get this context. The entity forgets its own one,
        because the state change could come from another call.
        """
        self._context = None
        if not (call := _CALL.get(None)):
            return None
        context, task = call.pop()
        return None if task is asyncio.current_task() else context

    async def _async_may_change(self, context: HAContext | None) -> bool:
        if context is None:
            return up_next.may_change("unknown", is_admin=False, is_own=False)
        caller = await people.async_caller(self.hass, context.user_id)
        return up_next.may_change(
            "user" if context.user_id else "automation",
            is_admin=caller.is_admin,
            is_own=caller.person_id == self.person.id,
        )

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Give the status ``want`` to the item with this title."""
        titles, title = self._store.titles, item.summary or ""
        person_id = self.person.id
        await self._async_change(
            lambda state, ctx: up_next.add(state, titles, title, person_id, ctx)
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Set the status ``done`` when the to-do item is done."""
        uid, person_id = item.uid or "", self.person.id
        is_done = item.status == TodoItemStatus.COMPLETED
        await self._async_change(
            lambda state, ctx: up_next.update(
                state, uid, person_id, ctx, is_done=is_done
            )
        )

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Take the status ``want`` from each item."""
        person_id = self.person.id
        await self._async_change(
            lambda state, ctx: transitions.unwant(state, uids, person_id, ctx)
        )
