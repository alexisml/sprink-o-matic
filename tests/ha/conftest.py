"""HA-side tests: need the `ha` dependency group (uv run --group ha pytest tests/ha)."""
import copy

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from tests.conftest import GENERIC  # noqa: E402

ENTITIES = {
    "temperature": "sensor.t", "humidity": "sensor.rh", "wind": "sensor.wind", "gust": "sensor.gust",
    "solar": "sensor.solar", "rain_daily": "sensor.rain_today",
    "zones": {"lawn": {"valve": "switch.valve_1", "last_run_minutes": "sensor.last_run_1"},
              "verge": {"valve": "switch.valve_2"}},
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    yield


@pytest.fixture
def options():
    return {"settings": copy.deepcopy(GENERIC), "entities": copy.deepcopy(ENTITIES)}


from .harness import house, world  # noqa: E402, F401 - the end-to-end fixtures, for every HA test
