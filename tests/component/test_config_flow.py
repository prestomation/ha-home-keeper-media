"""The config flow: 1 form, 1 entry, and a stop when Home Keeper is not ready."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from conftest import settle
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.loader import IntegrationNotFound

from custom_components.home_keeper_media.const import (
    CONF_TMDB_TOKEN,
    DOMAIN,
    HOME_KEEPER_INSTALL_URL,
    TMDB_TOKEN_URL,
)
from custom_components.home_keeper_media.core.lookup import Access


async def _start(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_the_user_confirms_and_gets_an_entry(hass, hk_entry) -> None:
    form = await _start(hass)
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "user"
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    assert done["title"] == "Home Keeper Media"
    assert done["data"] == {}
    await hass.async_block_till_done()
    (entry,) = hass.config_entries.async_loaded_entries(DOMAIN)
    assert entry.runtime_data.home_keeper.reason is None


async def test_a_second_entry_is_refused(hass, hk_entry, media_entry) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_home_keeper_without_an_entry_stops_the_flow(hass) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "home_keeper_not_set_up"


async def test_a_missing_home_keeper_stops_the_flow_with_the_link(hass) -> None:
    with patch(
        "custom_components.home_keeper_media.home_keeper.async_get_integration",
        side_effect=IntegrationNotFound("home_keeper"),
    ):
        result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "home_keeper_missing"
    assert result["description_placeholders"] == {"url": HOME_KEEPER_INSTALL_URL}


async def test_home_keeper_that_stops_during_the_flow_ends_it(hass, hk_entry) -> None:
    form = await _start(hass)
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "home_keeper_not_set_up"


@pytest.mark.parametrize("key", ["home_keeper_missing", "home_keeper_not_set_up"])
async def test_each_reason_has_an_abort_text_and_an_issue_text(hass, key) -> None:
    from homeassistant.helpers.translation import async_get_translations

    for category, suffix in (("config", "abort"), ("issues", "")):
        texts = await async_get_translations(hass, "en", category, {DOMAIN})
        start = f"component.{DOMAIN}.{category}."
        middle = f"{suffix}.{key}" if suffix else f"{key}.title"
        assert texts[start + middle]


# ── The token of TMDB ────────────────────────────────────────────────────────


async def _reconfigure(hass, entry, source=SOURCE_RECONFIGURE):
    return await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": source, "entry_id": entry.entry_id},
        data=dict(entry.data),
    )


async def _enter(hass, flow, token):
    return await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TMDB_TOKEN: token}
    )


async def test_add_a_first_token(hass, hk_entry, media_entry, tmdb, call) -> None:
    await call("add_item", title="A", refs={"tmdb": "900001"})
    await settle(hass)
    data = media_entry.runtime_data
    flow = await _reconfigure(hass, media_entry)
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "token")
    assert flow["description_placeholders"] == {"url": TMDB_TOKEN_URL}
    done = await _enter(hass, flow, f" {tmdb.token}\n")
    assert (done["type"], done["reason"]) == (FlowResultType.ABORT, "token_saved")
    assert tmdb.token not in str(done)
    assert media_entry.data[CONF_TMDB_TOKEN] == tmdb.token
    assert media_entry.data["has_document"] is True
    await settle(hass)
    # The entry did not load again, and the links got their content.
    assert media_entry.runtime_data is data
    (item,) = (await call("list_items"))["items"]
    assert item["description"]


@pytest.mark.parametrize(
    ("token", "answer", "error"),
    [
        ("0123456789abcdef" * 2, None, "use_read_token"),
        ("short", None, "invalid_token"),
        ("a" * 50, None, "lookup_refused"),
        ("a" * 50, (403, b""), "lookup_refused"),
        ("a" * 50, (404, b""), "lookup_bad_reply"),
        ("a" * 50, (200, b"<html>"), "lookup_bad_reply"),
        ("a" * 50, (429, b""), "lookup_busy"),
        ("a" * 50, TimeoutError(), "lookup_offline"),
    ],
)
async def test_a_token_that_does_not_work_is_not_stored(
    hass, hk_entry, media_entry, tmdb, token, answer, error
) -> None:
    if answer:
        tmdb.answer = {"configuration": answer}
    flow = await _reconfigure(hass, media_entry)
    again = await _enter(hass, flow, token)
    assert again["type"] is FlowResultType.FORM
    assert again["errors"] == {CONF_TMDB_TOKEN: error}
    # The form does not show what the user typed.
    assert token not in str({k: v for k, v in again.items() if k != "flow_id"})
    assert CONF_TMDB_TOKEN not in media_entry.data
    if len(token) < 40:
        assert tmdb.calls == []
    tmdb.answer = {}
    done = await _enter(hass, again, tmdb.token)
    assert done["reason"] == "token_saved"


async def test_remove_the_token_and_its_content(hass, keyed, tmdb, call) -> None:
    await call("add_item", ref={"source": "tmdb", "id": "900001"}, genres=["Mine"])
    menu = await _reconfigure(hass, keyed)
    assert menu["type"] is FlowResultType.MENU
    assert menu["menu_options"] == ["token", "remove_token"]
    configure = hass.config_entries.flow.async_configure
    form = await configure(menu["flow_id"], {"next_step_id": "remove_token"})
    assert (form["type"], form["step_id"]) == (FlowResultType.FORM, "remove_token")
    assert CONF_TMDB_TOKEN in keyed.data
    done = await configure(form["flow_id"], {})
    assert done["reason"] == "token_removed"
    assert CONF_TMDB_TOKEN not in keyed.data
    await settle(hass)
    (item,) = (await call("list_items"))["items"]
    assert (item["description"], item["poster"]) == ("", None)
    assert (item["title"], item["genres"]) == ("The Glass Harbor", ["Mine"])
    assert item["ref"] == {"source": "tmdb", "id": "900001"}


async def test_another_token_from_the_menu(hass, keyed, tmdb) -> None:
    menu = await _reconfigure(hass, keyed)
    form = await hass.config_entries.flow.async_configure(
        menu["flow_id"], {"next_step_id": "token"}
    )
    assert tmdb.token not in str(form["data_schema"].schema)
    assert (await _enter(hass, form, tmdb.token))["reason"] == "token_saved"


async def test_a_new_token_after_the_source_refused_the_old_one(
    hass, keyed, tmdb
) -> None:
    lookups = keyed.runtime_data.lookups
    lookups._access = Access(tmdb.token)
    flow = await _reconfigure(hass, keyed, SOURCE_REAUTH)
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "reauth_confirm")
    # A token from the other flow is an answer for this one too.
    menu = await _reconfigure(hass, keyed)
    form = await hass.config_entries.flow.async_configure(
        menu["flow_id"], {"next_step_id": "token"}
    )
    await _enter(hass, form, tmdb.token)
    assert hass.config_entries.flow.async_progress() == []
    assert lookups.ready
    lookups._access = Access(tmdb.token)
    flow = await _reconfigure(hass, keyed, SOURCE_REAUTH)
    # The same token can work again.
    assert (await _enter(hass, flow, tmdb.token))["reason"] == "token_saved"
    assert lookups.ready


async def test_a_token_for_an_entry_that_is_not_loaded(
    hass, hk_entry, media_entry, tmdb
) -> None:
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    flow = await _reconfigure(hass, media_entry)
    assert (await _enter(hass, flow, tmdb.token))["reason"] == "token_saved"
    assert media_entry.data[CONF_TMDB_TOKEN] == tmdb.token
