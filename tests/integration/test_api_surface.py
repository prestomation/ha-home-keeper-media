"""Home Assistant has the services that ``api_surface.py`` declares, and no other."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from ha_client import DOMAIN, Client

_PATH = (
    Path(__file__).resolve().parents[2]
    / "custom_components"
    / DOMAIN
    / "api_surface.py"
)


def _declared() -> set[str]:
    spec = importlib.util.spec_from_file_location("api_surface", _PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["api_surface"] = module
    spec.loader.exec_module(module)
    return {service.name for service in module.SERVICES}


def test_the_running_services_are_the_declared_ones(ha: Client) -> None:
    found = {
        name
        for row in ha.get("/api/services").json()
        if row["domain"] == DOMAIN
        for name in row["services"]
    }
    assert found == _declared()


def test_the_services_have_their_texts(ha: Client) -> None:
    """Home Assistant reads services.yaml and the translations."""
    (row,) = [r for r in ha.get("/api/services").json() if r["domain"] == DOMAIN]
    texts = ha.ws(
        "frontend/get_translations",
        language="de",
        category="services",
        integration=[DOMAIN],
    )["resources"]
    for name, service in row["services"].items():
        prefix = f"component.{DOMAIN}.services.{name}"
        assert texts[f"{prefix}.name"] and texts[f"{prefix}.description"]
        for key in service["fields"]:
            assert texts[f"{prefix}.fields.{key}.name"]
