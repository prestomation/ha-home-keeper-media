"""A config flow for the fake, so its config entry can load."""

from __future__ import annotations

from homeassistant.config_entries import ConfigFlow


class FakeFlow(ConfigFlow, domain="home_keeper"):
    """The flow handler of the fake."""
