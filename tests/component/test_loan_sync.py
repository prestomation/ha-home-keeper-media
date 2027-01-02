"""The loans as tasks in Home Keeper, with the fake Home Keeper."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import MockConfigEntry, async_fire_time_changed
from homeassistant.core import HomeAssistant, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media import loan_sync, runner
from custom_components.home_keeper_media.const import DOMAIN, SIGNAL_CHANGED
from custom_components.home_keeper_media.runner import RETRY_DELAY

HK = "home_keeper"
WARNING = "loan tasks in Home Keeper"


def tasks(hass: HomeAssistant) -> dict:
    return hass.data["home_keeper_fake"]["tasks"]


def calls(hass: HomeAssistant) -> list[str]:
    return [name for name, _ in hass.data["home_keeper_fake"]["calls"]]


async def hk(hass, service: str, **data) -> None:
    await hass.services.async_call(HK, service, data, blocking=True)


@pytest.fixture
async def loan(hass, home, call) -> dict:
    """A loan with a due date, and its task."""
    data = {"party": "Robin", "due": "2030-05-01"}
    reply = await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    return reply["loan"]


async def test_a_loan_is_a_task(hass, media, loan, media_entry) -> None:
    (task,) = tasks(hass).values()
    assert task["name"] == "Get Night Ferry back from Robin"
    assert (day(task), task["recurrence_type"]) == ("2030-05-01", "one-off")
    assert task["source"] == {DOMAIN: {"loan_id": loan["id"]}}
    managed = task["managed_by"]
    assert managed["integration"] == DOMAIN
    assert managed["config_entry_id"] == media_entry.entry_id
    assert managed["completion_prompt"]
    link = {"task_id": task["id"], "due": "2030-05-01"}
    assert media.store.state["local"]["tasks"] == {loan["id"]: link}
    assert calls(hass) == ["add_task"]


async def test_a_loan_without_a_due_date_has_no_task(hass, home, call, alex) -> None:
    lent = await call("lend_copy", copy_id=home["copy"], party="Robin")
    await settle(hass)
    assert tasks(hass) == {}
    await call("update_loan", loan_id=lent["loan"]["id"], due="2030-01-01")
    await settle(hass)
    assert len(tasks(hass)) == 1
    await call("update_loan", loan_id=lent["loan"]["id"], due=None)
    await settle(hass)
    assert tasks(hass) == {}
    # No task is not the wish of the user here.
    await call("update_loan", loan_id=lent["loan"]["id"], due="2030-01-02")
    await settle(hass)
    assert len(tasks(hass)) == 1


async def test_a_borrowed_item_is_a_task(hass, home, alex, call) -> None:
    data = {"item_id": home["item"], "party": "Kim", "due": "2030-01-01"}
    await call("borrow_item", alex, **data)
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["name"] == "Return Night Ferry to Kim"


async def test_a_new_due_date_goes_to_the_task(hass, loan, call) -> None:
    await call("update_loan", loan_id=loan["id"], due="2030-06-01")
    await settle(hass)
    (task,) = tasks(hass).values()
    assert day(task) == "2030-06-01"
    assert calls(hass) == ["add_task", "update_task"]


async def test_a_returned_loan_completes_the_task(hass, media, loan, call) -> None:
    await call("return_loan", loan_id=loan["id"])
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["last_completed"]
    assert calls(hass) == ["add_task", "complete_task"]
    assert media.store.state["local"]["tasks"] == {}


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_a_task_that_home_keeper_does_not_complete(
    hass, media, loan, call
) -> None:
    """The link stays until the task is done, so the next pass tries again."""
    fails = [True]

    async def fail(_call) -> None:
        if fails:
            fails.clear()
            raise HomeAssistantError("busy")

    service(hass, "complete_task", before=fail)
    await call("return_loan", loan_id=loan["id"])
    await settle(hass, 1)
    (task,) = tasks(hass).values()
    assert (fails, task["last_completed"]) == ([], None)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=RETRY_DELAY + 1))
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["last_completed"]
    assert media.store.state["local"]["tasks"] == {}


async def test_a_completed_task_returns_the_loan(hass, media, loan) -> None:
    await hk(hass, "complete_task", task_id=next(iter(tasks(hass))))
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["returned"] is not None
    assert calls(hass) == ["add_task", "complete_task"]
    assert media.store.state["local"]["tasks"] == {}


async def test_a_deleted_loan_deletes_its_task(hass, media, loan, call) -> None:
    await call("delete_loan", loan_id=loan["id"])
    await settle(hass)
    assert tasks(hass) == {}
    assert media.store.state["local"].get("tasks", {}) == {}


async def test_a_task_that_the_user_deletes_does_not_come_back(
    hass, media, media_entry, loan, call
) -> None:
    await hk(hass, "delete_task", task_id=next(iter(tasks(hass))))
    await settle(hass)
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    await settle(hass)
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await settle(hass)
    assert tasks(hass) == {}
    assert media_entry.runtime_data.store.state["loans"][loan["id"]]["returned"] is None


async def test_a_change_during_the_stop_comes_later(hass, media_entry, loan) -> None:
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    await hk(hass, "complete_task", task_id=next(iter(tasks(hass))))
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await settle(hass)
    state = media_entry.runtime_data.store.state
    assert state["loans"][loan["id"]]["returned"] is not None


async def test_home_keeper_comes_later(hass, hk_entry, media_entry, home, call) -> None:
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    assert calls(hass) == []
    assert await hass.config_entries.async_setup(hk_entry.entry_id)
    await settle(hass)
    assert len(tasks(hass)) == 1


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_an_error_of_home_keeper_stops_no_loan(hass, media, home, call) -> None:
    async def fail(_call):
        raise HomeAssistantError("busy")

    hass.services.async_register(HK, "list_tasks", fail, supports_response="only")
    data = {"party": "Robin", "due": "2030-05-01"}
    reply = await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    assert reply["loan"]["id"] in media.store.state["loans"]


def day(task) -> str:
    """The due date of a task that this integration sent."""
    return datetime.fromisoformat(task["due"]).date().isoformat()


async def second_copy(call, home) -> str:
    copy = {"shelf_id": home["shelf"]}
    item = (await call("add_item", title="Dusk", copy=copy))["item"]
    return item["copies"][0]["id"]


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_1_step_that_fails_stops_no_other_step(
    hass, loan, home, call, caplog
) -> None:
    """Such as a task that Home Keeper completes only with the scan of a tag."""

    async def fail(_call):
        raise HomeAssistantError("scan the tag")

    hass.services.async_register(HK, "complete_task", fail)
    await call("return_loan", loan_id=loan["id"])
    data = {"party": "Kim", "due": "2030-05-01"}
    await call("lend_copy", copy_id=await second_copy(call, home), **data)
    await settle(hass)
    assert "Get Dusk back from Kim" in {task["name"] for task in tasks(hass).values()}
    assert caplog.text.count(WARNING) == 1


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_a_step_that_fails_gets_a_new_try(hass, home, call, caplog) -> None:
    good = hass.services.async_services_internal()[HK]["add_task"].job.target
    count = 0

    async def fail(_call):
        nonlocal count
        count += 1
        raise HomeAssistantError("busy")

    async def later() -> None:
        when = dt_util.utcnow() + timedelta(seconds=RETRY_DELAY + 1)
        async_fire_time_changed(hass, when)
        await hass.async_block_till_done(wait_background_tasks=True)

    optional = SupportsResponse.OPTIONAL
    hass.services.async_register(HK, "add_task", fail, supports_response=optional)
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass, 1)
    assert count == 1
    await later()
    assert count == 2
    assert caplog.text.count(WARNING) == 1
    hass.services.async_register(HK, "add_task", good, supports_response=optional)
    await later()
    assert len(tasks(hass)) == 1


async def test_a_task_that_goes_before_home_assistant_starts(
    hass, media_entry, loan, home, call
) -> None:
    """No event tells who deleted it, so it comes back, and the user decides again."""
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    tasks(hass).clear()
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await settle(hass)
    (task,) = tasks(hass).values()
    await hk(hass, "delete_task", task_id=task["id"])
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    await settle(hass)
    assert tasks(hass) == {}


@pytest.mark.parametrize("other", [False, True])
async def test_a_new_home_keeper_gets_the_tasks_again(
    hass, hk_entry, media_entry, loan, home, call, other
) -> None:
    data = {"party": "Kim", "due": "2030-05-01"}
    await call("lend_copy", copy_id=await second_copy(call, home), **data)
    await settle(hass)
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    tasks(hass).clear()
    if other:
        await hk(hass, "add_task", name="Water the plants", due="2030-01-01")
    assert await hass.config_entries.async_setup(hk_entry.entry_id)
    await settle(hass)
    assert len(tasks(hass)) == 2 + other


async def test_a_pass_while_the_refusal_is_saved(hass, media, loan) -> None:
    (key,) = tasks(hass)
    save, gate = Store.async_save, asyncio.Event()

    async def slow(self, data):
        await gate.wait()
        await save(self, data)

    with patch.object(Store, "async_save", slow):
        await hk(hass, "delete_task", task_id=key)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
        hass.config_entries.async_update_entry(
            hass.config_entries.async_entries(HK)[0], title="Changed"
        )
        await asyncio.sleep(0)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
        for _ in range(20):
            await asyncio.sleep(0)
        gate.set()
        await settle(hass)
    assert tasks(hass) == {}


@pytest.mark.parametrize(
    ("zone", "picked"),
    [
        ("Europe/Berlin", "2030-06-14T22:00:00.000Z"),
        ("America/New_York", "2030-06-16T01:30:00.000Z"),
    ],
)
async def test_a_due_date_from_the_panel_of_home_keeper(
    hass, media, loan, call, zone, picked
) -> None:
    """The panel sends the selected local time, here on June 15, as UTC."""
    await hass.config.async_set_time_zone(zone)
    await call("update_loan", loan_id=loan["id"], due="2030-06-01")
    await settle(hass)
    (task,) = tasks(hass).values()
    await hk(hass, "update_task", task_id=task["id"], due=picked)
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["due"] == "2030-06-15"
    assert task["due"] == picked.replace(".000Z", "+00:00")


async def test_a_new_due_date_of_the_task_goes_to_the_loan(
    hass, media, loan, call
) -> None:
    (task,) = tasks(hass).values()
    await hk(hass, "update_task", task_id=task["id"], due="2030-09-09")
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["due"] == "2030-09-09"
    await call("update_loan", loan_id=loan["id"], note="x")
    await settle(hass)
    assert day(tasks(hass)[task["id"]]) == "2030-09-09"
    # A day before the loan is no due date for it.
    await hk(hass, "update_task", task_id=task["id"], due="2020-01-01")
    await settle(hass)
    assert day(tasks(hass)[task["id"]]) == "2030-09-09"


@pytest.mark.parametrize("due", ["2030-05-01", None])
async def test_only_the_linked_task_ends_the_loan(hass, media, loan, call, due) -> None:
    """Each user can add a task to Home Keeper with each source."""
    await call("update_loan", loan_id=loan["id"], due=due)
    await settle(hass)
    source = {DOMAIN: {"loan_id": loan["id"]}}
    await hk(hass, "add_task", name="Fake", due="2030-01-01", source=source)
    (fake,) = [key for key, task in tasks(hass).items() if task["name"] == "Fake"]
    await hk(hass, "complete_task", task_id=fake)
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["returned"] is None


async def test_a_loan_that_opens_again_has_a_new_task(hass, media, loan, call) -> None:
    await hk(hass, "complete_task", task_id=next(iter(tasks(hass))))
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["returned"] is not None
    reply = await call("update_loan", loan_id=loan["id"], returned=None)
    assert reply["loan"]["returned"] is None
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["returned"] is None
    assert [bool(task["last_completed"]) for task in tasks(hass).values()] == [
        True,
        False,
    ]


async def test_remove_deletes_the_tasks(hass, media_entry, loan, caplog) -> None:
    await hk(hass, "add_task", name="Water the plants", due="2030-01-01")
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    await settle(hass)
    ((task_id, task),) = tasks(hass).items()
    assert task["name"] == "Water the plants"
    await hk(hass, "delete_task", task_id=task_id)
    await settle(hass)
    assert [r.getMessage() for r in caplog.records if r.levelname == "ERROR"] == []


@pytest.mark.parametrize("passes", [0, 1])
async def test_a_removal_is_no_refusal(
    hass, media_entry, loan, home, call, passes
) -> None:
    """The loans get their tasks after a new installation and an import."""
    copy_id = await second_copy(call, home)
    await call("lend_copy", copy_id=copy_id, party="Kim", due="2030-06-01")
    await settle(hass)
    document = await call("export_data")
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    assert tasks(hass) == {}
    entry = MockConfigEntry(domain=DOMAIN, title="Home Keeper Media")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass, passes)
    store = entry.runtime_data.store
    assert not store.state["local"].get("tasks")
    assert (await call("import_data", document=document))["ok"]
    await settle(hass)
    assert sorted(day(task) for task in tasks(hass).values()) == [
        "2030-05-01",
        "2030-06-01",
    ]


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_remove_works_when_home_keeper_fails(hass, media_entry, loan) -> None:
    async def fail(_call):
        raise HomeAssistantError("busy")

    hass.services.async_register(HK, "list_tasks", fail, supports_response="only")
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    assert hass.config_entries.async_entries(DOMAIN) == []


async def test_a_loan_that_changes_during_a_pass(hass, media, home, call) -> None:
    """The user deletes the loan while Home Keeper adds the task."""
    data = {"party": "Robin", "due": "2030-05-01"}
    loan_id = (await call("lend_copy", copy_id=home["copy"], **data))["loan"]["id"]
    real = loan_sync._async_call

    async def slow(hass_, service, payload, **kwargs):
        if service == "add_task" and loan_id in media.store.state["loans"]:
            await call("delete_loan", loan_id=loan_id)
        return await real(hass_, service, payload, **kwargs)

    with patch.object(loan_sync, "_async_call", slow):
        await settle(hass)
    assert tasks(hass) == {}
    assert media.store.state["local"].get("tasks", {}) == {}


async def reopen_and_return(hass, call, loan) -> None:
    """The user does both before the next pass."""
    await call("update_loan", loan_id=loan["id"], returned=None)
    await call("return_loan", loan_id=loan["id"])


async def test_a_loan_that_ends_2_times_while_home_keeper_is_off(
    hass, hk_entry, media, loan, call
) -> None:
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    await call("return_loan", loan_id=loan["id"])
    await settle(hass)
    await reopen_and_return(hass, call, loan)
    await settle(hass)
    assert await hass.config_entries.async_setup(hk_entry.entry_id)
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["last_completed"]
    assert media.store.state["local"]["tasks"] == {}


def service(hass, name: str, before=None, after=None) -> None:
    """Do something before or after a service of Home Keeper does its work."""
    old = hass.services.async_services_internal()[HK][name]

    async def handler(call_):
        if before:
            await before(call_)
        reply = await old.job.target(call_)
        if after:
            await after(call_, reply)
        return reply

    hass.services.async_register(
        HK, name, handler, supports_response=old.supports_response
    )


async def test_an_unload_after_the_task_is_there(
    hass, media_entry, media, home, call
) -> None:
    """The reply with the id of the task never comes, and then the loan ends."""
    added = asyncio.Event()

    async def hang(*_) -> None:
        added.set()
        await asyncio.Event().wait()

    old = hass.services.async_services_internal()[HK]["add_task"]
    service(hass, "add_task", after=hang)
    data = {"party": "Robin", "due": "2030-05-01"}
    loan = (await call("lend_copy", copy_id=home["copy"], **data))["loan"]
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    async with asyncio.timeout(5):
        await added.wait()
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    optional = SupportsResponse.OPTIONAL
    hass.services.async_register(
        HK, "add_task", old.job.target, supports_response=optional
    )
    await call("return_loan", loan_id=loan["id"])
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["last_completed"]


async def test_the_user_deletes_a_new_task_at_once(
    hass, media, home, call, media_entry
) -> None:
    """The event comes before the reply with the id of the task."""

    async def delete(_call, reply) -> None:
        await hk(hass, "delete_task", task_id=reply["task_id"])

    service(hass, "add_task", after=delete)
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    assert calls(hass).count("add_task") == 1
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await settle(hass)
    assert calls(hass).count("add_task") == 1


async def test_a_refusal_between_the_plan_and_the_step(
    hass, media, loan, home, call
) -> None:
    """A pass plans 2 tasks, and the document has the refusal after the first one."""
    data = {"party": "Kim", "due": "2030-05-01"}
    await call("lend_copy", copy_id=await second_copy(call, home), **data)
    await settle(hass)
    first, second = tasks(hass)
    assert tasks(hass)[first]["source"] == {DOMAIN: {"loan_id": loan["id"]}}

    async def delete(_call) -> None:
        if second in tasks(hass):
            del tasks(hass)[first]
            slow.start()
            hass.loop.call_later(0.05, gate.set)
            await hk(hass, "delete_task", task_id=second)

    async def go_on(_call) -> None:
        async with asyncio.timeout(5):
            await refused.wait()

    @callback
    def changed(change) -> None:
        if {"task_id": None} in change.state["local"]["tasks"].values():
            refused.set()

    save, gate, refused = Store.async_save, asyncio.Event(), asyncio.Event()
    async_dispatcher_connect(hass, SIGNAL_CHANGED, changed)

    async def wait_and_save(self, data) -> None:
        await gate.wait()
        await save(self, data)

    slow = patch.object(Store, "async_save", wait_and_save)
    service(hass, "list_tasks", before=delete)
    service(hass, "add_task", before=go_on)
    await call("update_loan", loan_id=loan["id"], note="x")
    await settle(hass)
    slow.stop()
    (task,) = tasks(hass).values()
    assert task["source"] == {DOMAIN: {"loan_id": loan["id"]}}


async def test_a_new_due_date_while_the_task_goes(hass, media, loan, call) -> None:
    """This integration deletes the task, so the event is no refusal of the user."""

    async def set_due(_call) -> None:
        if media.store.state["loans"][loan["id"]]["due"] is None:
            await call("update_loan", loan_id=loan["id"], due="2030-08-01")

    service(hass, "delete_task", before=set_due)
    await call("update_loan", loan_id=loan["id"], due=None)
    await settle(hass)
    (task,) = tasks(hass).values()
    assert day(task) == "2030-08-01"


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that hangs is the case")
async def test_a_home_keeper_that_hangs(hass, media, home, call) -> None:
    good = hass.services.async_services_internal()[HK]["list_tasks"]

    async def hang(_call) -> None:
        await asyncio.Event().wait()

    service(hass, "list_tasks", before=hang)
    data = {"party": "Robin", "due": "2030-05-01"}
    with patch.object(runner, "CALL_TIMEOUT", 0.01):
        await call("lend_copy", copy_id=home["copy"], **data)
        await settle(hass, 1)
    assert tasks(hass) == {}
    only = SupportsResponse.ONLY
    hass.services.async_register(
        HK, "list_tasks", good.job.target, supports_response=only
    )
    when = dt_util.utcnow() + timedelta(seconds=RETRY_DELAY + 1)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(tasks(hass)) == 1


async def test_the_number_of_writes_of_a_loan(hass, media, home, call) -> None:
    """1 write for the change of the user, and 1 for the link."""
    writes, save = [], Store.async_save

    async def count(self, data) -> None:
        writes.append(data)
        await save(self, data)

    with patch.object(Store, "async_save", count):
        data = {"party": "Robin", "due": "2030-05-01"}
        loan = (await call("lend_copy", copy_id=home["copy"], **data))["loan"]
        await settle(hass)
        assert len(writes) == 2
        await call("update_loan", loan_id=loan["id"], due="2030-06-01")
        await settle(hass)
        assert len(writes) == 4
        await call("return_loan", loan_id=loan["id"])
        await settle(hass)
        assert len(writes) == 6
        # An equal value is no change.
        await call("update_loan", loan_id=loan["id"], party="Robin")
        await settle(hass)
    assert len(writes) == 6
    (task,) = tasks(hass).values()
    assert task["last_completed"]


async def test_a_loan_that_changes_after_the_plan(
    hass, media, loan, home, call
) -> None:
    """A pass plans the deletion of 2 tasks. Then the second loan needs its task."""
    data = {"party": "Kim", "due": "2030-05-01"}
    copy_id = await second_copy(call, home)
    other = (await call("lend_copy", copy_id=copy_id, **data))["loan"]
    await settle(hass)
    _, second = tasks(hass)

    async def set_due(_call) -> None:
        if media.store.state["loans"][other["id"]]["due"] is None:
            await call("update_loan", loan_id=other["id"], due="2030-08-01")

    service(hass, "delete_task", before=set_due)
    for row in (loan, other):
        await call("update_loan", loan_id=row["id"], due=None)
    await settle(hass)
    assert {key: day(task) for key, task in tasks(hass).items()} == {
        second: "2030-08-01"
    }


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_a_refusal_that_waits_for_the_disk(hass, media, home, call) -> None:
    """The user deletes a task that has no link, and the next pass plans an add."""

    async def fail(_call, _reply) -> None:
        raise HomeAssistantError("the answer is lost")

    async def wait_and_save(self, data) -> None:
        await gate.wait()
        await save(self, data)

    save, gate = Store.async_save, asyncio.Event()
    service(hass, "add_task", after=fail)
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass, 1)
    (task_id,) = tasks(hass)
    with patch.object(Store, "async_save", wait_and_save):
        await hk(hass, "delete_task", task_id=task_id)
        run = hass.async_create_background_task(media_pass(hass), "pass")
        await asyncio.sleep(0.05)
        gate.set()
        await run
    await settle(hass)
    assert tasks(hass) == {}
    assert calls(hass).count("add_task") == 1


async def media_pass(hass) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done(wait_background_tasks=False)


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_the_own_deletion_of_a_task_is_no_refusal(
    hass, media, loan, call
) -> None:
    """The loan gets a due date at that moment, and the answer is lost."""

    async def set_due(_call) -> None:
        if media.store.state["loans"][loan["id"]]["due"] is None:
            await call("update_loan", loan_id=loan["id"], due="2030-08-01")

    async def fail(_call, _reply) -> None:
        raise HomeAssistantError("the answer is lost")

    service(hass, "delete_task", before=set_due, after=fail)
    await call("update_loan", loan_id=loan["id"], due=None)
    await settle(hass)
    (task,) = tasks(hass).values()
    assert day(task) == "2030-08-01"


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
async def test_the_user_deletes_a_task_that_has_no_link(
    hass, media, loan, call
) -> None:
    """Home Keeper is new, so the link has the task from before."""
    tasks(hass).clear()

    async def fail(_call, _reply) -> None:
        raise HomeAssistantError("the answer is lost")

    service(hass, "add_task", after=fail)
    await call("update_loan", loan_id=loan["id"], note="x")
    await settle(hass, 1)
    (task_id,) = tasks(hass)
    await hk(hass, "delete_task", task_id=task_id)
    await settle(hass)
    assert tasks(hass) == {}


def source(loan) -> dict:
    return {"source": {DOMAIN: {"loan_id": loan["id"]}}}


@pytest.fixture
async def old_task(hass, loan, call) -> str:
    """The done task of a loan that is open again and has a new task."""
    (task_id,) = tasks(hass)
    await hk(hass, "complete_task", task_id=task_id)
    await settle(hass)
    await call("update_loan", loan_id=loan["id"], returned=None)
    return task_id


def is_open(hass) -> list[bool]:
    return [task["next_due"] is not None for task in tasks(hass).values()]


async def test_a_done_task_goes_before_the_first_pass(
    hass, media_entry, old_task
) -> None:
    await settle(hass)
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await hk(hass, "delete_task", task_id=old_task)
    await settle(hass)
    assert is_open(hass) == [True]


async def test_a_done_task_goes_before_the_loan_has_a_new_one(hass, old_task) -> None:
    await hk(hass, "delete_task", task_id=old_task)
    await settle(hass)
    assert is_open(hass) == [True]


@pytest.mark.allowed_log(WARNING, reason="a Home Keeper that fails is the case")
@pytest.mark.parametrize("fails", [False, True])
async def test_a_done_task_goes_while_a_call_adds_one(hass, old_task, fails) -> None:
    async def delete(_call, _reply) -> None:
        if old_task in tasks(hass):
            if not fails:
                await hk(hass, "delete_task", task_id=old_task)
            else:
                raise HomeAssistantError("the answer is lost")

    service(hass, "add_task", after=delete)
    await settle(hass, 1)
    if fails:
        await hk(hass, "delete_task", task_id=old_task)
    await settle(hass)
    assert is_open(hass) == [True]


@pytest.mark.parametrize("passes", [1, 2])
async def test_only_the_linked_task_is_a_refusal_after_a_pass(
    hass, home, call, passes
) -> None:
    """A user can add a task with the same source, and delete it again."""
    data = {"party": "Robin", "due": "2030-05-01"}
    loan = (await call("lend_copy", copy_id=home["copy"], **data))["loan"]
    for _ in range(passes):
        await media_pass(hass)
    (task_id,) = tasks(hass)
    other = {"name": "Call Robin", "due": "2030-04-01"} | source(loan)
    await hk(hass, "add_task", **other)
    await hk(hass, "delete_task", task_id=list(tasks(hass))[-1])
    await settle(hass)
    assert list(tasks(hass)) == [task_id]


async def test_an_old_task_that_the_user_opens_again(hass, loan, old_task) -> None:
    """The pass saw that it was done, so its deletion is no refusal."""
    await settle(hass)
    tasks(hass)[old_task]["next_due"] = "2030-01-01T00:00:00+00:00"
    await hk(hass, "delete_task", task_id=old_task)
    await settle(hass)
    assert is_open(hass) == [True]


@pytest.fixture
def slow_delete(hass):
    """Home Keeper needs long for its file, and its event comes only after that."""
    saved = hass.data["home_keeper_fake"]["is_saved"] = asyncio.Event()

    async def delete(task_id: str) -> asyncio.Task:
        job = hass.loop.create_task(hk(hass, "delete_task", task_id=task_id))
        await asyncio.sleep(0)
        assert task_id not in tasks(hass)
        return job

    return delete, saved


@pytest.mark.parametrize("has_reload", [False, True])
async def test_a_pass_comes_before_the_event_of_a_deletion(
    hass, media_entry, loan, call, slow_delete, has_reload
) -> None:
    delete, saved = slow_delete
    job = await delete(next(iter(tasks(hass))))
    if has_reload:
        assert await hass.config_entries.async_reload(media_entry.entry_id)
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    await settle(hass)
    saved.set()
    await job
    await settle(hass)
    assert tasks(hass) == {}


async def test_the_event_of_a_deletion_comes_during_a_reload(
    hass, media_entry, loan, call, slow_delete
) -> None:
    delete, saved = slow_delete
    job = await delete(next(iter(tasks(hass))))
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    saved.set()
    await job
    await settle(hass)
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    await settle(hass)
    assert tasks(hass) == {}


async def test_the_event_of_a_deletion_comes_before_the_next_task(
    hass, loan, call, slow_delete
) -> None:
    """The pass has planned the task already, and the disk needs long."""

    async def event_and_data(self, loan) -> dict:
        saved.set()
        await job
        hass.loop.call_later(0.05, gate.set)
        return await data(self, loan)

    async def wait_and_save(self, document) -> None:
        await gate.wait()
        await save(self, document)

    save, gate = Store.async_save, asyncio.Event()
    data = loan_sync.LoanSync._async_task_data
    delete, saved = slow_delete
    job = await delete(next(iter(tasks(hass))))
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    with (
        patch.object(Store, "async_save", wait_and_save),
        patch.object(loan_sync.LoanSync, "_async_task_data", event_and_data),
    ):
        await settle(hass)
    assert tasks(hass) == {}
    assert calls(hass).count("add_task") == 1


async def test_a_loan_opens_again_before_the_first_pass(
    hass, media_entry, loan, call, slow_delete
) -> None:
    """The refusal during the reload ends with the loan."""
    delete, saved = slow_delete
    job = await delete(next(iter(tasks(hass))))
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    saved.set()
    await job
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await call("return_loan", loan_id=loan["id"])
    await call("update_loan", loan_id=loan["id"], returned=None)
    await settle(hass)
    assert len(tasks(hass)) == 1


async def test_a_reload_while_the_link_goes_to_the_disk(
    hass, media_entry, home, call
) -> None:
    """The user deletes the task at that time, so the refusal waits for the link."""
    save, gate = Store.async_save, asyncio.Event()

    async def wait_and_save(self, data) -> None:
        if tasks(hass):
            await gate.wait()
        await save(self, data)

    data = {"party": "Robin", "due": "2030-05-01"}
    loan = (await call("lend_copy", copy_id=home["copy"], **data))["loan"]
    with patch.object(Store, "async_save", wait_and_save):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
        await asyncio.sleep(0.05)
        await hk(hass, "delete_task", task_id=next(iter(tasks(hass))))
        job = hass.loop.create_task(
            hass.config_entries.async_reload(media_entry.entry_id)
        )
        await asyncio.sleep(0.05)
        gate.set()
        assert await job
    await call("update_loan", loan_id=loan["id"], due="2030-07-01")
    await settle(hass)
    assert tasks(hass) == {}


async def test_a_refusal_is_saved_at_once(hass, media, loan) -> None:
    """Home Assistant can stop before the next pass."""
    await hk(hass, "delete_task", task_id=next(iter(tasks(hass))))
    await hass.async_block_till_done()
    assert media.store.state["local"]["tasks"] == {loan["id"]: {"task_id": None}}


async def test_a_refusal_of_a_loan_that_is_newer_than_the_last_reload(
    hass, media_entry, media, home, call
) -> None:
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    await hk(hass, "delete_task", task_id=next(iter(tasks(hass))))
    await settle(hass)
    assert tasks(hass) == {}
