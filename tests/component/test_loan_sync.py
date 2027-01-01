"""The loans as tasks in Home Keeper, with the fake Home Keeper."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import async_fire_time_changed
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media import loan_sync
from custom_components.home_keeper_media.const import DOMAIN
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
    assert (task["due"], task["recurrence_type"]) == ("2030-05-01", "one-off")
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
    assert task["due"] == "2030-06-01"
    assert calls(hass) == ["add_task", "update_task"]


async def test_a_returned_loan_completes_the_task(hass, media, loan, call) -> None:
    await call("return_loan", loan_id=loan["id"])
    await settle(hass)
    (task,) = tasks(hass).values()
    assert task["last_completed"]
    assert calls(hass) == ["add_task", "complete_task"]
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


async def test_a_task_that_goes_while_this_integration_is_off(
    hass, media_entry, loan, home, call
) -> None:
    await hk(hass, "add_task", name="Water the plants")
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    await hk(hass, "delete_task", task_id=next(iter(tasks(hass))))
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await settle(hass)
    assert [task["name"] for task in tasks(hass).values()] == ["Water the plants"]


async def test_a_new_home_keeper_gets_the_tasks_again(
    hass, hk_entry, media_entry, loan, home, call
) -> None:
    data = {"party": "Kim", "due": "2030-05-01"}
    await call("lend_copy", copy_id=await second_copy(call, home), **data)
    await settle(hass)
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    tasks(hass).clear()
    assert await hass.config_entries.async_setup(hk_entry.entry_id)
    await settle(hass)
    assert len(tasks(hass)) == 2


async def test_a_new_due_date_of_the_task_goes_to_the_loan(
    hass, media, loan, call
) -> None:
    (task,) = tasks(hass).values()
    await hk(hass, "update_task", task_id=task["id"], due="2030-09-09")
    await settle(hass)
    assert media.store.state["loans"][loan["id"]]["due"] == "2030-09-09"
    await call("update_loan", loan_id=loan["id"], note="x")
    await settle(hass)
    assert tasks(hass)[task["id"]]["due"] == "2030-09-09"
    # A day before the loan is no due date for it.
    await hk(hass, "update_task", task_id=task["id"], due="2020-01-01")
    await settle(hass)
    assert tasks(hass)[task["id"]]["due"] == "2030-09-09"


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


async def test_remove_deletes_the_tasks(hass, media_entry, loan) -> None:
    await hk(hass, "add_task", name="Water the plants")
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    await settle(hass)
    assert [task["name"] for task in tasks(hass).values()] == ["Water the plants"]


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
