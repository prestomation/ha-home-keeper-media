"""The config flow: 1 form, 1 entry, and a stop when Home Keeper is not ready."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.loader import IntegrationNotFound

from custom_components.home_keeper_media.const import DOMAIN, HOME_KEEPER_INSTALL_URL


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
