"""The things to buy on the to-do list of a person, with 2 lists in memory."""

from __future__ import annotations

import itertools

import pytest
from conftest import settle
from ha_harness import async_fire_time_changed
from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media.wishlist_sync import SWEEP

LIST, OTHER = "todo.shop", "todo.gifts"


class FakeList(TodoListEntity):
    """A to-do list in memory."""

    _attr_should_poll = False
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
    )
    _ids = itertools.count(1)

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self._attr_todo_items: list[TodoItem] = []

    async def async_create_todo_item(self, item: TodoItem) -> None:
        item.uid = f"uid{next(self._ids)}"
        item.status = TodoItemStatus.NEEDS_ACTION
        self._attr_todo_items = [*self._attr_todo_items, item]
        self.async_write_ha_state()

    async def async_update_todo_item(self, item: TodoItem) -> None:
        self._attr_todo_items = [
            item if row.uid == item.uid else row for row in self._attr_todo_items
        ]
        self.async_write_ha_state()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        self.drop(uids)
        self.async_write_ha_state()

    def drop(self, uids: list[str]) -> None:
        self._attr_todo_items = [r for r in self._attr_todo_items if r.uid not in uids]

    def go(self, *, away: bool) -> None:
        self._attr_available = not away
        self.async_write_ha_state()


@pytest.fixture
async def shop(hass, home, media, alex, call) -> FakeList:
    """2 to-do lists. The first one is the list of Alex."""
    lists = [FakeList(LIST), FakeList(OTHER)]
    await hass.data["entity_components"]["todo"].async_add_entities(lists)
    await call("set_person_settings", alex, wishlist_todo=LIST)
    await settle(hass)
    return lists[0]


async def rows(hass, entity_id: str = LIST) -> list[dict]:
    reply = await hass.services.async_call(
        "todo",
        "get_items",
        {"entity_id": entity_id},
        blocking=True,
        return_response=True,
    )
    return reply[entity_id]["items"]


async def texts(hass, entity_id: str = LIST) -> list[str]:
    return [row["summary"] for row in await rows(hass, entity_id)]


async def change(hass, service: str, **data) -> None:
    data["entity_id"] = LIST
    await hass.services.async_call("todo", service, data, blocking=True)


async def wish(hass, home, call, alex, **data) -> None:
    await call("add_to_wishlist", alex, item_id=home["item"], **({"buy": True} | data))
    await settle(hass)


async def test_a_thing_to_buy_is_on_the_list(hass, shop, home, media, alex, call):
    await wish(hass, home, call, alex, buy=False)
    assert await rows(hass) == []
    await wish(hass, home, call, alex)
    assert await texts(hass) == ["Night Ferry"]
    link = media.store.state["local"]["todo"][home["item"]]
    assert link == {
        "entity_id": LIST,
        "uid": (await rows(hass))[0]["uid"],
        "bought": False,
    }
    await wish(hass, home, call, alex, buy=False)
    assert await rows(hass) == []
    assert media.store.state["local"]["todo"] == {}


async def test_an_item_that_is_there_already(hass, shop, home, alex, call) -> None:
    await change(hass, "add_item", item="night ferry")
    await wish(hass, home, call, alex)
    assert await texts(hass) == ["night ferry"]


async def test_a_done_item_is_bought(hass, shop, home, alex, call) -> None:
    await wish(hass, home, call, alex)
    await change(hass, "update_item", item="Night Ferry", status="completed")
    await settle(hass)
    item = (await call("get_item", item_id=home["item"]))["item"]
    assert (item["wishlist"]["buy"], item["wishlist"]["bought"]) == (True, True)
    # The done to-do item stays on the list of the user.
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    assert len(await rows(hass)) == 1


async def test_a_deleted_item_turns_buy_off(hass, shop, home, media, alex, call):
    await wish(hass, home, call, alex)
    await change(hass, "remove_item", item="Night Ferry")
    await settle(hass)
    entry = media.store.state["items"][home["item"]]["wishlist"]
    assert entry["buy"] is False
    assert await rows(hass) == []


@pytest.mark.parametrize("service", ["remove_from_wishlist", "delete_item"])
async def test_an_item_that_leaves_the_wishlist(
    hass, shop, home, media, alex, call, service
) -> None:
    await wish(hass, home, call, alex)
    await call(service, item_id=home["item"])
    await settle(hass)
    assert await rows(hass) == []
    assert media.store.state["local"]["todo"] == {}


async def test_an_item_that_leaves_while_the_list_is_away(
    hass, shop, home, media_entry, alex, call
) -> None:
    """The link survives a restart, and the list loses the item when it is back."""
    await wish(hass, home, call, alex)
    shop.go(away=True)
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await settle(hass)
    shop.go(away=False)
    await settle(hass)
    assert await rows(hass) == []


async def test_another_list(hass, shop, home, alex, call) -> None:
    await wish(hass, home, call, alex)
    await call("set_person_settings", alex, wishlist_todo=OTHER)
    await settle(hass)
    assert await rows(hass) == []
    assert await texts(hass, OTHER) == ["Night Ferry"]


async def test_the_sweep_reads_a_list_that_says_nothing(hass, shop, home, alex, call):
    await wish(hass, home, call, alex)
    # No state change tells about this one.
    shop.drop([row["uid"] for row in await rows(hass)])
    async_fire_time_changed(hass, dt_util.utcnow() + SWEEP)
    await settle(hass)
    reply = (await call("get_item", item_id=home["item"]))["item"]
    assert reply["wishlist"]["buy"] is False


async def test_an_unload_stops_the_link(hass, shop, home, media_entry, alex, call):
    await wish(hass, home, call, alex)
    store = media_entry.runtime_data.store
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    await change(hass, "remove_item", item="Night Ferry")
    await settle(hass)
    assert store.state["items"][home["item"]]["wishlist"]["buy"] is True
