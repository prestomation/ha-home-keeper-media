"""The services ``home_keeper_media.*``.

``api_surface.SERVICES`` is the table of the services, :data:`FIELDS` has their fields,
and :data:`HANDLERS` has the code. :func:`async_run` is the only way to a handler, for a
service and for its websocket twin, so both have the same gate and the same reply.

A schema here only converts a value to the correct type, such as a title "1917" from a
template. The core checks the value, because its errors are in the language of the user.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

import voluptuous as vol
from homeassistant.components.todo import DOMAIN as TODO_DOMAIN
from homeassistant.core import (
    Context,
    HomeAssistant,
    ServiceCall,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from . import people, scan_calls
from .api_surface import SERVICES, Call
from .const import DOMAIN, LIBRARY_DOMAIN, PANEL_VERSION
from .core import content, models, transitions
from .core.fields import MAX_TITLE, MediaError, barcode, text
from .core.lookup import Found, check_ref, source_of
from .core.models import Record, State
from .core.projections import View
from .core.transitions import NOUNS, Change
from .runtime import MediaData, loaded
from .scan_kit.queue import QueueError
from .store import Step, today
from .texts import async_text

# ── Fields ───────────────────────────────────────────────────────────────────

_TEXT = vol.Any(None, cv.string)
_NUMBER = vol.Any(None, vol.Coerce(float))
_LIST = vol.All(cv.ensure_list, [cv.string])
_BOOL = cv.boolean
#: The type of each field that is not a text.
_TYPES: dict[str, Any] = {
    **dict.fromkeys(("creators", "genres", "tags", "directors", "cast"), _LIST),
    **dict.fromkeys(("order", "year", "runtime", "price", "value"), _NUMBER),
    **dict.fromkeys(("rating", "times", "yearly_goal"), _NUMBER),
    "share_status": _BOOL,
    "scan_auto": _BOOL,
    "refs": vol.Any(None, {cv.string: _TEXT}),
}


def _fields(names: Any) -> dict[Any, Any]:
    return {vol.Optional(name): _TYPES.get(name, _TEXT) for name in names}


def _ids(*names: str) -> dict[Any, Any]:
    return {vol.Required(name): cv.string for name in names}


_ITEM = (
    _fields(models.ITEM_FIELDS)
    | _fields(["kind"])
    | {vol.Optional(k): _fields(kind.fields) for k, kind in models.KINDS.items()}
)
_COPY = _fields(models.COPY_FIELDS)
_LOAN = _fields(models.LOAN_FIELDS)
_PERSON = _fields(["person_id"])
#: The core checks what is in it.
_REF = vol.Any(None, dict)
_FORCE = {vol.Optional("force", default=False): _BOOL}

FIELDS: dict[str, dict[Any, Any]] = {
    "add_item": _ITEM | {vol.Optional("copy"): _COPY, vol.Optional("ref"): _REF},
    "update_item": _ids("item_id") | _ITEM,
    "delete_item": _ids("item_id"),
    "add_copy": _ids("item_id")
    | _COPY
    | {vol.Optional("off_wishlist", default=False): _BOOL},
    "update_copy": _ids("copy_id") | _COPY,
    "move_copy": _ids("copy_id") | {vol.Required("shelf_id"): _TEXT},
    "delete_copy": _ids("copy_id"),
    "lend_copy": _ids("copy_id") | _LOAN,
    "borrow_item": _ids("item_id") | _PERSON | _LOAN,
    "return_loan": _ids("loan_id") | _fields(["returned"]),
    "update_loan": _ids("loan_id") | _LOAN | _fields(["returned"]),
    "delete_loan": _ids("loan_id"),
    "add_to_wishlist": _ids("item_id") | _PERSON | {vol.Optional("buy"): _BOOL},
    "remove_from_wishlist": _ids("item_id"),
    "set_status": _ids("item_id") | _PERSON | _fields(models.STATUS_FIELDS),
    "clear_status": _ids("item_id") | _PERSON,
    "set_person_settings": _PERSON | _fields(models.PERSON_FIELDS),
    "lookup": _ids("kind") | _fields(["query", "year", "barcode"]),
    "refresh_item": _ids("item_id") | {vol.Optional("ref"): _REF},
    "unlink_item": _ids("item_id"),
    "remove_poster": _ids("item_id"),
    "export_data": {},
    "import_data": {
        vol.Required("document"): dict,
        vol.Optional("dry_run", default=False): _BOOL,
    },
    "list_items": _fields(
        ["query", "kind", "barcode", "room_id", "shelf_id", "format", "status"]
    )
    | _PERSON
    | {
        vol.Optional("owned"): _BOOL,
        vol.Optional("wishlist"): _BOOL,
        vol.Optional("limit"): vol.All(vol.Coerce(int), vol.Range(min=1)),
    },
    "get_item": _ids("item_id"),
    "list_places": {},
    "list_loans": {
        vol.Optional("open"): _BOOL,
        vol.Optional("direction"): vol.In(models.DIRECTIONS),
    },
    "list_people": {},
    **scan_calls.FIELDS,
}


# ── Handlers ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Request:
    """1 call, after the gate."""

    hass: HomeAssistant
    media: MediaData
    caller: people.Caller
    context: Context | None
    data: Record

    @property
    def view(self) -> View:
        """The document as the caller can read it."""
        return View(
            self.media.store.state,
            self.caller.person_id,
            is_admin=self.caller.is_admin,
            today=today(),
        )

    async def apply(self, step: Step) -> Change:
        """Change the document for this caller."""
        return await self.media.store.async_apply(step, context=self.context)

    def without(self, *names: str) -> Record:
        """The data without these fields."""
        return {k: v for k, v in self.data.items() if k not in names}

    def person(self, left: str | None = None) -> str:
        """The person of the call: the one in the data, or else the caller.

        A user who is not an admin can name only themselves. An admin can also name a
        person who is not in Home Assistant now, but is in the section *left*.
        """
        ref = self.data.get("person_id")
        if ref is None:
            if self.caller.person_id is None:
                raise MediaError("no_person")
            return self.caller.person_id
        found = people.find(self.hass, ref)
        own = found is not None and found.id == self.caller.person_id
        if not (own or self.caller.is_admin):
            raise Unauthorized(context=self.context)
        if found is None and left and ref in self.media.store.state[left]:
            return str(ref)
        if found is None:
            raise MediaError("person_not_found", id=ref)
        return found.id


#: For a step that only checks.
_NO_CONTEXT = transitions.Context("", "", str)

type Handler = Callable[[Request], Awaitable[Record]]


async def _change_place(verb: str, section: str, req: Request) -> Record:
    """Change a place here, or in the library while it owns the places."""
    store, noun = req.media.store, NOUNS[section]
    key = f"{noun}_id" if verb != "add" else ""
    place_id, data = req.data.get(key, ""), req.without(key)

    def step(state: State, ctx: transitions.Context) -> Change:
        match verb:
            case "add":
                return transitions.add_place(state, section, data, ctx)
            case "update":
                return transitions.update_place(state, section, place_id, data)
        return transitions.delete_place(state, section, place_id, **data)

    if req.media.library.status == "shared":
        # The library does not know the copies here, so this checks the change first.
        step(store.state | {"shelf_owner": None}, _NO_CONTEXT)
        reply = await req.media.library.async_change(
            f"{verb}_{noun}", req.data, req.context
        )
        place_id = reply[noun]["id"]
    else:
        place_id = (await req.apply(step)).record["id"]
    if verb == "delete":
        return {"deleted": place_id}
    return {noun: dict(store.state[section].get(place_id, {"id": place_id}))}


async def _add_item(req: Request) -> Record:
    data, lookups, reading = req.without("copy", "ref"), req.media.lookups, None
    if req.data.get("ref"):
        ref = check_ref(req.data["ref"])
        content.input_for(data, ref)
        reading = await lookups.async_read(ref)

    def step(state: State, ctx: transitions.Context) -> Change:
        if reading:
            change = content.add_item(state, data, reading, ctx)
        else:
            change = transitions.add_item(state, data, ctx)
        if "copy" not in req.data:
            return change
        item_id = change.record["id"]
        with_copy = change.then(
            lambda s, item: transitions.add_copy(s, item["id"], req.data["copy"], ctx)
        )
        return with_copy.then(
            lambda s, _: Change(s, transitions.get(s, "items", item_id), ())
        )

    if reading:
        added = await lookups.async_use([reading], step, req.context)
    else:
        added = await req.apply(step)
    return _item(req, added.record["id"])


def _item(req: Request, item_id: str) -> Record:
    return {"item": req.view.item_detail(item_id)}


async def _update_item(req: Request) -> Record:
    item_id, data = req.data["item_id"], req.without("item_id")
    await req.apply(lambda s, ctx: transitions.update_item(s, item_id, data, ctx))
    return _item(req, item_id)


async def _delete_item(req: Request) -> Record:
    item_id = req.data["item_id"]
    await req.apply(lambda s, _: transitions.delete_item(s, item_id))
    return {"deleted": item_id}


async def _copy(req: Request, step: Step) -> Record:
    return {"copy": req.view.copy((await req.apply(step)).record)}


async def _add_copy(req: Request) -> Record:
    item_id, off = req.data["item_id"], req.data["off_wishlist"]
    data = req.without("item_id", "off_wishlist")
    return await _copy(
        req,
        lambda s, ctx: transitions.add_copy(s, item_id, data, ctx, off_wishlist=off),
    )


async def _update_copy(req: Request) -> Record:
    copy_id, data = req.data["copy_id"], req.without("copy_id")
    return await _copy(req, lambda s, _: transitions.update_copy(s, copy_id, data))


async def _delete_copy(req: Request) -> Record:
    copy_id = req.data["copy_id"]
    await req.apply(lambda s, _: transitions.delete_copy(s, copy_id))
    return {"deleted": copy_id}


async def _loan(req: Request, step: Step) -> Record:
    return {"loan": req.view.loan((await req.apply(step)).record)}


async def _lend_copy(req: Request) -> Record:
    copy_id, data = req.data["copy_id"], req.without("copy_id")
    return await _loan(req, lambda s, ctx: transitions.lend(s, copy_id, data, ctx))


async def _borrow_item(req: Request) -> Record:
    item_id, person = req.data["item_id"], req.person()
    data = req.without("item_id", "person_id")
    return await _loan(
        req, lambda s, ctx: transitions.borrow(s, item_id, person, data, ctx)
    )


async def _return_loan(req: Request) -> Record:
    loan_id, returned = req.data["loan_id"], req.data.get("returned")
    return await _loan(
        req,
        lambda s, ctx: transitions.return_loan(s, loan_id, ctx, returned=returned),
    )


async def _update_loan(req: Request) -> Record:
    loan_id, data = req.data["loan_id"], req.without("loan_id")
    return await _loan(req, lambda s, _: transitions.update_loan(s, loan_id, data))


async def _delete_loan(req: Request) -> Record:
    loan_id = req.data["loan_id"]
    await req.apply(lambda s, _: transitions.delete_loan(s, loan_id))
    return {"deleted": loan_id}


async def _add_to_wishlist(req: Request) -> Record:
    item_id, person = req.data["item_id"], req.person()

    def step(state: State, ctx: transitions.Context) -> Change:
        old = transitions.get(state, "items", item_id)["wishlist"] or {}
        buy = req.data.get("buy", old.get("buy", False))
        return transitions.wish(state, item_id, person, ctx, buy=buy)

    await req.apply(step)
    return _item(req, item_id)


async def _remove_from_wishlist(req: Request) -> Record:
    item_id = req.data["item_id"]
    await req.apply(lambda s, _: transitions.unwish(s, item_id))
    return _item(req, item_id)


async def _set_status(req: Request) -> Record:
    item_id, person = req.data["item_id"], req.person()
    data = req.without("item_id", "person_id")
    change = await req.apply(
        lambda s, ctx: transitions.set_status(s, item_id, person, data, ctx)
    )
    return {
        "item_id": item_id,
        "person_id": person,
        "status": req.view.status(person, change.record),
    }


async def _clear_status(req: Request) -> Record:
    item_id, person = req.data["item_id"], req.person(left="statuses")
    await req.apply(lambda s, _: transitions.clear_status(s, item_id, person))
    return {"item_id": item_id, "person_id": person, "status": None}


async def _set_person_settings(req: Request) -> Record:
    person, data = req.person(left="people"), req.without("person_id")
    if "wishlist_todo" in data:
        # The integration writes to this list, so an admin chooses it.
        if not req.caller.is_admin:
            raise Unauthorized(context=req.context)
        if data["wishlist_todo"] and data["wishlist_todo"] not in todo_lists(req.hass):
            raise MediaError("todo_entity_not_found", entity_id=data["wishlist_todo"])
    await req.apply(lambda s, _: transitions.set_person(s, person, data))
    return {"person_id": person, "settings": req.view.settings(person)}


@callback
def todo_lists(hass: HomeAssistant) -> dict[str, str]:
    """``{entity id: name}`` of each to-do list that can be the one of a wishlist.

    A new to-do item in a list of Home Keeper Library adds a book. A list of this
    integration would send each change back.
    """
    registry = er.async_get(hass)
    out = {}
    for state in hass.states.async_all(TODO_DOMAIN):
        entry = registry.async_get(state.entity_id)
        if entry is None or entry.platform not in (DOMAIN, LIBRARY_DOMAIN):
            out[state.entity_id] = state.name
    return out


async def _lookup(req: Request) -> Record:
    kind = req.data["kind"]
    source, lookups = source_of(kind), req.media.lookups
    if code := barcode(req.data.get("barcode"), "barcode"):
        found = await lookups.async_search_barcode(kind, code)
    else:
        query = text(req.data.get("query"), "query", MAX_TITLE, required=True)
        year = models.ITEM_FIELDS["year"](req.data.get("year"), "year")
        found = await lookups.async_search(kind, query, year)

    def row(result: Found) -> Record:
        return {
            "ref": {"source": source.name, "id": result.ref},
            "title": result.title,
            "year": result.year,
            "overview": result.overview,
            "poster": lookups.picture_url(kind, result),
            "box_set": result.box_set,
        }

    return {"results": [row(result) for result in found], "attribution": source.name}


async def _refresh_item(req: Request) -> Record:
    item_id, ref = req.data["item_id"], req.data.get("ref")
    await req.media.lookups.async_refresh(
        item_id, check_ref(ref) if ref else None, req.context
    )
    return _item(req, item_id)


async def _unlink_item(req: Request) -> Record:
    item_id = req.data["item_id"]
    await req.apply(lambda s, _: content.unlink_item(s, item_id))
    return _item(req, item_id)


async def _remove_poster(req: Request) -> Record:
    item_id = req.data["item_id"]
    await req.apply(lambda s, _: content.remove_poster(s, item_id))
    return _item(req, item_id)


async def async_take_poster(
    hass: HomeAssistant, item_id: str, data: bytes, context: Context
) -> Record:
    """Store a picture as the own poster of an item. The caller checks the gate."""
    media = loaded(hass)
    transitions.get(media.store.state, "items", item_id)
    caller = await people.async_caller(hass, context.user_id)
    req = Request(hass, media, caller, context, {})
    file = await media.posters.async_save_own(data)
    try:
        await req.apply(lambda s, _: content.set_poster(s, item_id, file))
    except (MediaError, HomeAssistantError):
        # No change comes, so nothing will use the file.
        await media.posters.async_delete([file])
        raise
    return _item(req, item_id)


async def _export_data(req: Request) -> Record:
    data, left_out = await req.hass.async_add_executor_job(req.view.export)
    return {
        "format": models.FORMAT,
        "version": PANEL_VERSION,
        "data": data,
        "skipped": left_out,
    }


async def _import_data(req: Request) -> Record:
    document, dry_run = req.data["document"], req.data["dry_run"]
    if "data" in document:
        # The full reply of ``export_data``.
        document = document["data"]
    plan = await req.media.store.async_import(
        document, dry_run=dry_run, lists=todo_lists(req.hass), context=req.context
    )
    problems = [
        {
            "level": "warning",
            "path": f"{problem.section}[{problem.index}]",
            "key": problem.error.key,
            "message": await async_text(
                req.hass,
                f"exceptions.{problem.error.key}.message",
                **problem.error.placeholders,
            ),
        }
        for problem in plan.problems + plan.kept
    ]
    dropped = Counter(problem.section for problem in plan.problems)
    counts = {
        section: {
            "created": plan.created.get(section, 0),
            "updated": plan.updated.get(section, 0),
            "dropped": dropped[section],
        }
        for section in sorted({*plan.created, *plan.updated, *dropped})
    }
    # A document that cannot be read raises, so this reply is always ok. The names are
    # those of the import contract of Home Keeper.
    return {"ok": True, "dry_run": dry_run, "counts": counts, "problems": problems}


async def _list_items(req: Request) -> Record:
    filters = dict(req.data)
    if "person_id" in filters:
        found = people.find(req.hass, filters["person_id"] or "")
        if found is None:
            raise MediaError("person_not_found", id=filters["person_id"])
        filters["person_id"] = found.id
    view = req.view
    return {"items": await req.hass.async_add_executor_job(view.items, filters)}


async def _get_item(req: Request) -> Record:
    return _item(req, req.data["item_id"])


async def _list_places(req: Request) -> Record:
    return req.view.places(req.media.library.books) | {
        "status": req.media.library.status
    }


async def _list_loans(req: Request) -> Record:
    rows = req.view.loans(
        is_open=req.data.get("open"), direction=req.data.get("direction")
    )
    return {"loans": rows}


def people_rows(hass: HomeAssistant, view: View) -> list[Record]:
    """Each person with the settings that the caller can read."""
    return [
        {"person_id": person.id, "name": person.name, "entity_id": person.entity_id}
        | view.settings(person.id)
        for person in people.persons(hass)
    ]


async def _list_people(req: Request) -> Record:
    return {"people": people_rows(req.hass, req.view)}


HANDLERS: dict[str, Handler] = {
    "add_item": _add_item,
    "update_item": _update_item,
    "delete_item": _delete_item,
    "add_copy": _add_copy,
    "update_copy": _update_copy,
    "move_copy": _update_copy,
    "delete_copy": _delete_copy,
    "lend_copy": _lend_copy,
    "borrow_item": _borrow_item,
    "return_loan": _return_loan,
    "update_loan": _update_loan,
    "delete_loan": _delete_loan,
    "add_to_wishlist": _add_to_wishlist,
    "remove_from_wishlist": _remove_from_wishlist,
    "set_status": _set_status,
    "clear_status": _clear_status,
    "set_person_settings": _set_person_settings,
    "lookup": _lookup,
    "refresh_item": _refresh_item,
    "unlink_item": _unlink_item,
    "remove_poster": _remove_poster,
    "export_data": _export_data,
    "import_data": _import_data,
    "list_items": _list_items,
    "get_item": _get_item,
    "list_places": _list_places,
    "list_loans": _list_loans,
    "list_people": _list_people,
    **scan_calls.HANDLERS,
}
for _section in models.PLACE_SECTIONS:
    _noun = NOUNS[_section]
    _place = _fields(models.PLACE_FIELDS[_section])
    FIELDS[f"add_{_noun}"] = _place
    FIELDS[f"update_{_noun}"] = _ids(f"{_noun}_id") | _place
    FIELDS[f"delete_{_noun}"] = _ids(f"{_noun}_id") | _FORCE
    for _verb in ("add", "update", "delete"):
        HANDLERS[f"{_verb}_{_noun}"] = partial(_change_place, _verb, _section)


# ── The gate, and the registration ───────────────────────────────────────────


def error_of(err: MediaError) -> ServiceValidationError:
    """The localized error for an input that the core refuses."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=err.key,
        translation_placeholders=err.placeholders,
    )


async def async_run(
    hass: HomeAssistant,
    call: Call,
    data: Record,
    context: Context | None,
    user_id: str | None,
) -> Record:
    """Check the gate of a call, and do it."""
    caller = await people.async_caller(hass, user_id)
    if call.admin_only and not caller.is_admin:
        raise Unauthorized(context=context)
    request = Request(hass, loaded(hass), caller, context, data)
    try:
        return await HANDLERS[call.name](request)
    except MediaError as err:
        raise error_of(err) from err
    except QueueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key=err.key
        ) from err


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register each service of the table."""
    for spec in SERVICES:
        hass.services.async_register(
            DOMAIN,
            spec.name,
            partial(_async_serve, hass, spec),
            schema=vol.Schema(FIELDS[spec.name]),
            supports_response=(
                SupportsResponse.ONLY if spec.only_reply else SupportsResponse.OPTIONAL
            ),
        )


async def _async_serve(hass: HomeAssistant, spec: Call, call: ServiceCall) -> Record:
    return await async_run(
        hass, spec, dict(call.data), call.context, call.context.user_id
    )
