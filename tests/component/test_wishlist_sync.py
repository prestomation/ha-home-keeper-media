"""The things to buy on the to-do list of a person, with 2 lists in memory."""

from __future__ import annotations

import asyncio
import itertools
from datetime import timedelta
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import async_fire_time_changed
from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.file import WriteError

from custom_components.home_keeper_media import runner, wishlist_sync
from custom_components.home_keeper_media.const import (
    DOMAIN,
    ISSUE_TODO_LIST_MISSING,
    SIGNAL_CHANGED,
)
from custom_components.home_keeper_media.wishlist_sync import START_TIME, SWEEP

WARNING = "Cannot update the to-do lists"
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
        self._attr_unique_id = entity_id
        self._attr_todo_items: list[TodoItem] = []
        self.adds = 0
        self.refuses = False
        self.prefix = ""
        self.is_fast = asyncio.Event()
        self.is_fast.set()

    async def async_create_todo_item(self, item: TodoItem) -> None:
        self.adds += 1
        if self.refuses:
            raise HomeAssistantError("The list is full")
        await self.is_fast.wait()
        item.summary = f"{self.prefix}{item.summary}"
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


class Clock:
    """The time that the wishlist link sees."""

    now = 1000.0

    async def sweep(self, hass, times: int = 1, seconds: float = 0) -> None:
        """Wait for the next sweeps, or for some seconds, and let the link run."""
        for _ in range(times):
            self.now += seconds or SWEEP.total_seconds()
            async_fire_time_changed(hass, dt_util.utcnow() + SWEEP)
            await settle(hass)


@pytest.fixture
def clock(monkeypatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(wishlist_sync, "monotonic", lambda: clock.now)
    return clock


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


def buys(media, home) -> bool:
    return media.store.state["items"][home["item"]]["wishlist"]["buy"]


async def test_a_deleted_item_turns_buy_off(
    hass, shop, home, media, alex, call, clock
) -> None:
    await wish(hass, home, call, alex)
    await change(hass, "remove_item", item="Night Ferry")
    await settle(hass)
    assert buys(media, home) is True
    await clock.sweep(hass, seconds=SWEEP.total_seconds() - 1)
    assert buys(media, home) is True
    await clock.sweep(hass, seconds=1)
    assert buys(media, home) is False
    assert await rows(hass) == []


async def test_a_list_that_loads_its_items_late(
    hass, shop, home, media, alex, call, clock
) -> None:
    await wish(hass, home, call, alex)
    items = shop._attr_todo_items
    for late in (None, []):
        # The state is unknown, and then the list is empty for 1 read.
        shop._attr_todo_items = late
        shop.async_write_ha_state()
        await settle(hass)
        if late is None:
            await clock.sweep(hass, 3)
        shop._attr_todo_items = items
        shop.async_write_ha_state()
        await settle(hass)
        # The time starts again after the to-do item is back.
        await clock.sweep(hass)
    shop._attr_todo_items = []
    await clock.sweep(hass)
    assert buys(media, home) is True
    assert media.store.state["local"]["todo"][home["item"]]["uid"] == items[0].uid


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


async def test_a_reload_right_after_an_item_leaves(
    hass, shop, home, media_entry, alex, call
) -> None:
    await wish(hass, home, call, alex)
    await call("remove_from_wishlist", item_id=home["item"])
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await settle(hass)
    assert await rows(hass) == []
    assert media_entry.runtime_data.store.state["local"]["todo_remove"] == {}


async def test_an_item_that_is_bought_at_once(hass, shop, home, alex, call) -> None:
    await call("set_person_settings", alex, wishlist_todo=LIST)
    await call("add_to_wishlist", item_id=home["item"], person_id="alex", buy=True)
    await settle(hass, 1)
    await change(hass, "update_item", item="Night Ferry", status="completed")
    await settle(hass)
    item = (await call("get_item", item_id=home["item"]))["item"]
    assert item["wishlist"]["bought"] is True


async def test_an_old_done_item_is_not_bought(hass, shop, home, alex, call) -> None:
    await change(hass, "add_item", item="Night Ferry")
    await change(hass, "update_item", item="Night Ferry", status="completed")
    await wish(hass, home, call, alex)
    item = (await call("get_item", item_id=home["item"]))["item"]
    assert item["wishlist"]["bought"] is False
    assert [row["status"] for row in await rows(hass)] == ["completed", "needs_action"]


def issue(hass) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_TODO_LIST_MISSING)


async def test_a_list_that_is_gone(
    hass, shop, home, media, media_entry, alex, call, clock, caplog
) -> None:
    await wish(hass, home, call, alex)
    component = hass.data["entity_components"]["todo"]
    await shop.async_remove(force_remove=True)
    caplog.clear()
    await settle(hass)
    assert issue(hass) is None
    await clock.sweep(hass, seconds=START_TIME - 1)
    assert issue(hass) is None
    await clock.sweep(hass, seconds=1)
    assert issue(hass).translation_placeholders == {"lists": LIST}
    await clock.sweep(hass, 3)
    assert buys(media, home) is True
    assert "missing" not in caplog.text
    back = FakeList(LIST)
    back._attr_todo_items = shop._attr_todo_items
    await component.async_add_entities([back])
    await settle(hass)
    assert issue(hass) is None
    assert buys(media, home) is True
    # It also goes away with another list, and with the integration.
    for stop in ("list", "unload"):
        await call("set_person_settings", alex, wishlist_todo=LIST)
        await back.async_remove(force_remove=True)
        await settle(hass)
        await clock.sweep(hass)
        assert issue(hass) is not None
        if stop == "list":
            await call("set_person_settings", alex, wishlist_todo=OTHER)
            await settle(hass)
            assert issue(hass) is None
            back = FakeList(LIST)
            await component.async_add_entities([back])
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    assert issue(hass) is None


@pytest.mark.parametrize("why", ["bought", "person"])
async def test_a_list_that_nobody_needs_now(
    hass, shop, home, alex, call, clock, why
) -> None:
    await wish(hass, home, call, alex)
    if why == "bought":
        await change(hass, "update_item", item="Night Ferry", status="completed")
        await settle(hass)
    else:
        hass.states.async_remove("person.alex")
    hass.states.async_remove(LIST)
    await clock.sweep(hass, 3)
    assert issue(hass) is None


async def test_a_list_gets_another_entity_id(hass, shop, home, media, alex, call):
    await wish(hass, home, call, alex)
    er.async_get(hass).async_update_entity(LIST, new_entity_id="todo.market")
    await settle(hass)
    state = media.store.state
    assert state["people"]["alex"]["wishlist_todo"] == "todo.market"
    assert state["local"]["todo"][home["item"]]["entity_id"] == "todo.market"
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    assert await rows(hass, "todo.market") == []


async def test_another_list(hass, shop, home, alex, call) -> None:
    await wish(hass, home, call, alex)
    await call("set_person_settings", alex, wishlist_todo=OTHER)
    await settle(hass)
    assert await rows(hass) == []
    assert await texts(hass, OTHER) == ["Night Ferry"]


async def test_another_list_while_the_old_one_is_away(
    hass, shop, home, media, alex, call
) -> None:
    await wish(hass, home, call, alex)
    shop.go(away=True)
    await call("set_person_settings", alex, wishlist_todo=OTHER)
    await settle(hass)
    assert await texts(hass, OTHER) == ["Night Ferry"]
    shop.go(away=False)
    await settle(hass)
    assert await rows(hass) == []
    assert media.store.state["local"]["todo_remove"] == {}


async def test_the_sweep_reads_a_list_that_says_nothing(
    hass, shop, home, alex, call, clock
) -> None:
    await wish(hass, home, call, alex)
    # No state change tells about this one.
    shop.drop([row["uid"] for row in await rows(hass)])
    await clock.sweep(hass, 2)
    reply = (await call("get_item", item_id=home["item"]))["item"]
    assert reply["wishlist"]["buy"] is False


async def test_an_unload_stops_the_link(hass, shop, home, media_entry, alex, call):
    await wish(hass, home, call, alex)
    store = media_entry.runtime_data.store
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    await change(hass, "remove_item", item="Night Ferry")
    await settle(hass)
    assert store.state["items"][home["item"]]["wishlist"]["buy"] is True


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
@pytest.mark.parametrize("too_long", [False, True])
async def test_an_add_that_needs_long(
    hass, shop, home, media, alex, call, clock, monkeypatch, too_long
) -> None:
    """The passes that the user asks for in that time do not add the item again."""
    if too_long:
        monkeypatch.setattr(runner, "CALL_TIMEOUT", 0.01)
    shop.is_fast.clear()
    await call("add_to_wishlist", alex, item_id=home["item"], buy=True)
    for number in range(4):
        await call("update_item", item_id=home["item"], description=f"{number}")
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
        await asyncio.sleep(0.05)
    assert shop.adds == 1
    shop.is_fast.set()
    if too_long:
        # The list got the to-do item after the time-out.
        await change(hass, "add_item", item="Night Ferry")
        shop.adds = 1
    await settle(hass)
    await clock.sweep(hass, 2)
    assert shop.adds == 1
    assert await texts(hass) == ["Night Ferry"]
    link = media.store.state["local"]["todo"][home["item"]]
    assert link["uid"] == (await rows(hass))[0]["uid"]
    assert "is_late" not in link


def full_disk():
    """Each write of a storage file fails."""
    name = "homeassistant.helpers.storage.Store._async_write_data"
    return patch(name, side_effect=WriteError("disk full"))


async def add_slowly(hass, shop, home, alex, call) -> None:
    """Start a pass that waits for the list to add the item."""
    shop.is_fast.clear()
    await call("add_to_wishlist", alex, item_id=home["item"], buy=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await asyncio.sleep(0.02)
    assert shop.adds == 1


async def check_1_item(hass, shop, home, call, clock) -> None:
    """A pass comes before the to-do item, and each later one finds it."""
    shop.is_fast.set()
    await call("update_item", item_id=home["item"], description="x")
    await settle(hass)
    assert shop.adds == 1
    await change(hass, "add_item", item="Night Ferry")
    await settle(hass)
    await clock.sweep(hass, 2)
    assert await texts(hass) == ["Night Ferry"]


async def test_a_reload_while_the_list_adds_an_item(
    hass, shop, home, media_entry, alex, call, clock
) -> None:
    await add_slowly(hass, shop, home, alex, call)
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await check_1_item(hass, shop, home, call, clock)


@pytest.mark.allowed_log(f"disk full|{WARNING}", reason="a failed write is the case")
async def test_the_disk_fails_after_an_add_that_needs_long(
    hass, shop, home, alex, call, clock, monkeypatch
) -> None:
    monkeypatch.setattr(runner, "CALL_TIMEOUT", 0.05)
    await add_slowly(hass, shop, home, alex, call)
    with full_disk():
        await asyncio.sleep(0.1)
    await check_1_item(hass, shop, home, call, clock)


@pytest.mark.allowed_log(f"disk full|{WARNING}", reason="a failed write is the case")
async def test_the_disk_fails_before_an_add(
    hass, shop, home, alex, call, clock
) -> None:
    """The list gets the item only after the document can say so."""
    await call("add_to_wishlist", alex, item_id=home["item"], buy=True)
    with full_disk():
        await settle(hass)
    assert shop.adds == 0
    await clock.sweep(hass)
    assert await texts(hass) == ["Night Ferry"]


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_a_second_add_that_needs_long(
    hass, shop, home, alex, call, clock, monkeypatch
) -> None:
    """Each try has its own 10 minutes for the to-do item."""
    monkeypatch.setattr(runner, "CALL_TIMEOUT", 0.01)
    await add_slowly(hass, shop, home, alex, call)
    await settle(hass)
    await clock.sweep(hass)
    assert shop.adds == 2
    await call("update_item", item_id=home["item"], description="x")
    await settle(hass)
    assert shop.adds == 2


@pytest.mark.parametrize("reloads", [False, True])
async def test_a_new_title_while_the_list_adds_the_item(
    hass, shop, home, media_entry, alex, call, clock, reloads
) -> None:
    """The list has the title of that day, and that is the to-do item."""
    await add_slowly(hass, shop, home, alex, call)
    store = media_entry.runtime_data.store
    assert store.state["local"]["todo"][home["item"]]["text"] == "Night Ferry"
    await call("update_item", item_id=home["item"], title="Dawn")
    if reloads:
        assert await hass.config_entries.async_reload(media_entry.entry_id)
    shop.is_fast.set()
    if reloads:
        await change(hass, "add_item", item="Night Ferry")
    await settle(hass)
    await clock.sweep(hass, 2)
    assert await texts(hass) == ["Night Ferry"]
    store = media_entry.runtime_data.store
    assert store.state["local"]["todo"][home["item"]] == {
        "entity_id": LIST,
        "uid": (await rows(hass))[0]["uid"],
        "bought": False,
    }


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_a_list_that_refuses_each_try_gives_1_warning(
    hass, shop, home, alex, call, clock, caplog
) -> None:
    shop.refuses = True
    await wish(hass, home, call, alex)
    await clock.sweep(hass, 3)
    assert shop.adds > 2
    assert caplog.text.count(WARNING) == 1


async def test_a_list_that_changes_the_text(
    hass, shop, home, media, alex, call, clock
) -> None:
    """The answer of the list is the only sign that it has the to-do item."""
    shop.prefix = "Shop: "
    await wish(hass, home, call, alex)
    await clock.sweep(hass, 3)
    assert await texts(hass) == ["Shop: Night Ferry"]


@pytest.fixture
async def late(hass, shop, home, alex, call, monkeypatch) -> str:
    """The text of a to-do item that is still on its way after the time-out."""
    monkeypatch.setattr(runner, "CALL_TIMEOUT", 0.01)
    await add_slowly(hass, shop, home, alex, call)
    await settle(hass)
    shop.is_fast.set()
    return "Night Ferry"


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
@pytest.mark.parametrize("service", ["remove_from_wishlist", "delete_item"])
@pytest.mark.parametrize("reloads", [False, True])
async def test_an_item_leaves_before_its_to_do_item_comes(
    hass, shop, home, media_entry, call, clock, late, service, reloads
) -> None:
    await call(service, item_id=home["item"])
    await settle(hass)
    if reloads:
        assert await hass.config_entries.async_reload(media_entry.entry_id)
    store = media_entry.runtime_data.store
    assert list(store.state["local"]["todo_remove"].values()) == [
        {"entity_id": LIST, "uid": None, "text": late}
    ]
    await change(hass, "add_item", item=late)
    await settle(hass)
    assert await rows(hass) == []
    assert store.state["local"]["todo_remove"] == {}
    # The next one is from the user.
    await change(hass, "add_item", item=late)
    await clock.sweep(hass, 3)
    assert await texts(hass) == [late]


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_a_to_do_item_that_never_comes(
    hass, shop, home, media, call, clock, late
) -> None:
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    await clock.sweep(hass)
    assert media.store.state["local"]["todo_remove"] == {}
    await change(hass, "add_item", item=late)
    await clock.sweep(hass, 2)
    assert await texts(hass) == [late]


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_an_item_is_back_before_its_to_do_item_comes(
    hass, shop, home, media, alex, call, clock, late
) -> None:
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    await wish(hass, home, call, alex)
    assert (shop.adds, media.store.state["local"]["todo_remove"]) == (1, {})
    await change(hass, "add_item", item=late)
    await settle(hass)
    await clock.sweep(hass, 2)
    assert await texts(hass) == [late]


async def test_an_item_that_leaves_while_the_list_adds_it(
    hass, shop, home, alex, call
) -> None:
    await add_slowly(hass, shop, home, alex, call)
    await call("remove_from_wishlist", item_id=home["item"])
    shop.is_fast.set()
    await settle(hass)
    assert (shop.adds, await rows(hass)) == (1, [])
    # Nothing is on its way now, so this one is from the user.
    await change(hass, "add_item", item="Night Ferry")
    await settle(hass)
    assert await texts(hass) == ["Night Ferry"]


async def test_an_item_that_goes_while_its_link_is_saved(
    hass, shop, home, alex, call
) -> None:
    async def delete_and_save(self, data) -> None:
        if data["local"].get("todo") and not jobs:
            job = call("delete_item", item_id=home["item"])
            jobs.append(hass.loop.create_task(job))
        # The disk needs some time for each write, also for the one of the deletion.
        await asyncio.sleep(0.02)
        await save(self, data)

    jobs, save = [], Store.async_save
    await call("add_to_wishlist", alex, item_id=home["item"], buy=True)
    with patch.object(Store, "async_save", delete_and_save):
        await settle(hass)
        await jobs[0]
    await settle(hass)
    assert (shop.adds, await rows(hass)) == (0, [])
    # No call was made, so this one is from the user.
    await change(hass, "add_item", item="Night Ferry")
    await settle(hass)
    assert await texts(hass) == ["Night Ferry"]


async def soon(hass) -> None:
    """Let the time of a new try pass."""
    later = dt_util.utcnow() + timedelta(seconds=runner.RETRY_DELAY + 1)
    async_fire_time_changed(hass, later)
    await settle(hass)


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_a_step_that_fails_gets_a_new_try(
    hass, shop, home, alex, call, caplog
) -> None:
    """The user hears of it 1 time."""
    await wish(hass, home, call, alex)
    with patch.object(
        FakeList, "async_delete_todo_items", side_effect=HomeAssistantError("busy")
    ) as delete:
        await call("remove_from_wishlist", item_id=home["item"])
        await settle(hass, 1)
        await soon(hass)
        assert delete.call_count >= 2
    assert caplog.text.count(WARNING) == 1
    await soon(hass)
    assert await rows(hass) == []


@pytest.mark.allowed_log(f"disk full|{WARNING}", reason="a failed write is the case")
async def test_the_disk_fails_while_a_list_gets_another_entity_id(
    hass, shop, home, media, alex, call
) -> None:
    await wish(hass, home, call, alex)
    with full_disk():
        er.async_get(hass).async_update_entity(LIST, new_entity_id="todo.market")
        await settle(hass, 1)
    await soon(hass)
    state = media.store.state
    assert state["people"]["alex"]["wishlist_todo"] == "todo.market"
    assert state["local"]["todo"][home["item"]]["entity_id"] == "todo.market"
    assert await texts(hass, "todo.market") == ["Night Ferry"]


@pytest.mark.allowed_log(WARNING, reason="a list that fails is the case")
async def test_a_list_that_refuses_an_item(
    hass, shop, home, alex, sam, call, clock
) -> None:
    """The other list gets its item, and the next try comes after some time."""
    other = (await call("add_item", title="Dusk"))["item"]["id"]
    await call("set_person_settings", person_id="sam", wishlist_todo=OTHER)
    shop.refuses = True
    await wish(hass, home, call, alex)
    await call("add_to_wishlist", item_id=other, person_id="sam", buy=True)
    await settle(hass)
    assert shop.adds == 1
    assert await texts(hass, OTHER) == ["Dusk"]
    shop.refuses = False
    await clock.sweep(hass)
    assert await texts(hass) == ["Night Ferry"]


async def test_an_item_leaves_while_the_list_loads_late(
    hass, shop, home, media, alex, call, clock
) -> None:
    await wish(hass, home, call, alex)
    items, shop._attr_todo_items = shop._attr_todo_items, []
    shop.async_write_ha_state()
    await call("remove_from_wishlist", item_id=home["item"])
    await settle(hass)
    assert media.store.state["local"]["todo_remove"]
    shop._attr_todo_items = items
    shop.async_write_ha_state()
    await settle(hass)
    assert await rows(hass) == []
    assert media.store.state["local"]["todo_remove"] == {}


async def test_an_item_that_leaves_after_the_plan(
    hass, shop, home, media, alex, call
) -> None:
    """A pass plans 2 new to-do items. Then the second item leaves the wishlist."""
    other = (await call("add_item", title="Dusk"))["item"]["id"]
    shop.is_fast.clear()
    for item_id in (home["item"], other):
        await call("add_to_wishlist", alex, item_id=item_id, buy=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await asyncio.sleep(0.05)
    assert shop.adds == 1
    links = []
    async_dispatcher_connect(
        hass, SIGNAL_CHANGED, lambda c: links.extend(c.state["local"]["todo"])
    )
    first = min(home["item"], other)
    await call("remove_from_wishlist", item_id=max(home["item"], other))
    shop.is_fast.set()
    await settle(hass)
    assert shop.adds == 1
    assert set(links) == set(media.store.state["local"]["todo"]) == {first}
