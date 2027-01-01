"""The people of Home Assistant, and who calls a service or a command.

The id of a person is the ``id`` attribute of the ``person`` entity. It stays when the
person gets a new name.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant

PERSON_DOMAIN = "person"


@dataclass(frozen=True)
class Person:
    """A ``person`` of Home Assistant."""

    id: str
    name: str
    entity_id: str
    user_id: str | None


@dataclass(frozen=True)
class Caller:
    """Who makes a call.

    A call with no user comes from an automation or from Home Assistant. Home Assistant
    trusts it, so it is an admin with no person.
    """

    is_admin: bool
    person_id: str | None


def persons(hass: HomeAssistant) -> list[Person]:
    """Each person, sorted by name."""
    out = [
        Person(
            id=state.attributes["id"],
            name=state.name,
            entity_id=state.entity_id,
            user_id=state.attributes.get("user_id"),
        )
        for state in hass.states.async_all(PERSON_DOMAIN)
        if state.attributes.get("id")
    ]
    return sorted(out, key=lambda person: (person.name.casefold(), person.id))


def find(hass: HomeAssistant, ref: str) -> Person | None:
    """The person with this id or this entity id."""
    return next((p for p in persons(hass) if ref in (p.id, p.entity_id)), None)


async def async_caller(hass: HomeAssistant, user_id: str | None) -> Caller:
    """The caller of a call with this user."""
    if user_id is None:
        return Caller(is_admin=True, person_id=None)
    user = await hass.auth.async_get_user(user_id)
    own = next((p.id for p in persons(hass) if p.user_id == user_id), None)
    return Caller(is_admin=user is not None and user.is_admin, person_id=own)
