"""Fixtures for the Docker tier: the integration beside the real Home Keeper.

The tests talk to a running container. Start it with ``bash ci/ha.sh up`` and run
``bash ci/test-python-integration.sh``.
"""

from __future__ import annotations

import pytest
from ha_client import Client


@pytest.fixture(scope="session")
def ha() -> Client:
    return Client()
