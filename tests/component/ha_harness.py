"""The names that the component tier imports from the Home Assistant test harness.

The oldest Home Assistant lane (ci/oldest-ha.env) runs the community package, because
pytest-homeassistant has no release for a Home Assistant before 2026.11.
"""

try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        MockModule,
        async_capture_events,
        async_fire_time_changed,
        mock_config_flow,
        mock_integration,
        mock_platform,
    )
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse
except ModuleNotFoundError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        MockModule,
        async_capture_events,
        async_fire_time_changed,
        mock_config_flow,
        mock_integration,
        mock_platform,
    )
    from pytest_homeassistant_custom_component.test_util.aiohttp import (
        AiohttpClientMockResponse,
    )

__all__ = [
    "AiohttpClientMockResponse",
    "MockConfigEntry",
    "MockModule",
    "async_capture_events",
    "async_fire_time_changed",
    "mock_config_flow",
    "mock_integration",
    "mock_platform",
]
