"""A small fake of Home Keeper for the component tier: entry, tasks and tabs.

It has the service names, the fields and the events that Home Keeper documents, and it
keeps the tasks in memory. The real Home Keeper has its own storage, frontend and entity
platforms, which make each test slower. The Docker tier runs the integration beside the
real one.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

DOMAIN = "home_keeper"
DATA = "home_keeper_fake"


def _data(hass: HomeAssistant) -> dict[str, Any]:
    return hass.data.setdefault(DATA, {"tasks": {}, "companions": {}, "calls": []})


def _tasks(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    return _data(hass)["tasks"]


def _due(text: str) -> str:
    """The form that Home Keeper stores: each time has a zone, and UTC stays UTC."""
    due = datetime.fromisoformat(text)
    if due.tzinfo is None:
        due = due.replace(tzinfo=dt_util.get_default_time_zone())
    return due.isoformat()


def _event_data(task: dict[str, Any], origin: str | None = None) -> dict[str, Any]:
    return {
        "task_id": task["id"],
        "name": task["name"],
        "next_due": task["next_due"],
        "source": task.get("source") or {},
        "managed_by": task.get("managed_by"),
        "origin": origin,
    }


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the fake services."""
    data = _data(hass)

    def _record(name: str, call: ServiceCall) -> None:
        data["calls"].append((name, dict(call.data)))

    async def add_task(call: ServiceCall) -> dict[str, Any]:
        _record("add_task", call)
        task = {
            "id": uuid.uuid4().hex,
            "name": call.data["name"],
            "recurrence_type": call.data.get("recurrence_type"),
            "due": _due(call.data["due"]),
            "next_due": _due(call.data["due"]),
            "last_completed": None,
            "source": dict(call.data.get("source") or {}),
            "managed_by": call.data.get("managed_by"),
        }
        _tasks(hass)[task["id"]] = task
        hass.bus.async_fire("home_keeper_task_created", _event_data(task))
        return {"task_id": task["id"]}

    async def update_task(call: ServiceCall) -> None:
        _record("update_task", call)
        task = _tasks(hass)[call.data["task_id"]]
        if "due" in call.data:
            task["due"] = task["next_due"] = _due(call.data["due"])
            hass.bus.async_fire("home_keeper_task_updated", _event_data(task))

    async def complete_task(call: ServiceCall) -> None:
        _record("complete_task", call)
        task = _tasks(hass)[call.data["task_id"]]
        task["last_completed"] = "2026-10-05T12:00:00+00:00"
        task["next_due"] = None
        hass.bus.async_fire(
            "home_keeper_task_completed", _event_data(task, call.data.get("origin"))
        )

    async def delete_task(call: ServiceCall) -> None:
        _record("delete_task", call)
        task = _tasks(hass).pop(call.data["task_id"], None)
        if task is not None:
            # The real one saves its file before the event.
            if is_saved := data.get("is_saved"):
                await is_saved.wait()
            hass.bus.async_fire("home_keeper_task_deleted", _event_data(task))

    async def list_tasks(call: ServiceCall) -> dict[str, Any]:
        return {"tasks": [dict(t) for t in _tasks(hass).values()]}

    async def register_companion(call: ServiceCall) -> None:
        data["companions"][call.data["domain"]] = dict(call.data)

    for name, handler, response in (
        ("add_task", add_task, SupportsResponse.OPTIONAL),
        ("update_task", update_task, SupportsResponse.NONE),
        ("complete_task", complete_task, SupportsResponse.NONE),
        ("delete_task", delete_task, SupportsResponse.NONE),
        ("list_tasks", list_tasks, SupportsResponse.ONLY),
        ("register_companion", register_companion, SupportsResponse.NONE),
    ):
        hass.services.async_register(DOMAIN, name, handler, supports_response=response)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Any) -> bool:
    """Load the config entry. The services exist without it, as in Home Keeper."""
    hass.bus.async_fire("home_keeper_register_companions")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Any) -> bool:
    """Unload the config entry."""
    return True
