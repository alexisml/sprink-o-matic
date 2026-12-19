"""HA-side tests: need the `ha` dependency group (uv run --group ha pytest tests/ha)."""
import copy
import pathlib

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402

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


@pytest.fixture(autouse=True)
def no_defaults_file(hass):
    """The defaults file lives in the shared test config folder: no test may see another's."""
    from custom_components.sprink_o_matic.const import DEFAULTS_FILE
    path = pathlib.Path(hass.config.path(DEFAULTS_FILE))
    path.unlink(missing_ok=True)
    yield
    path.unlink(missing_ok=True)


@pytest.fixture
def options():
    return {"settings": copy.deepcopy(GENERIC), "entities": copy.deepcopy(ENTITIES)}


from .harness import house, world  # noqa: E402, F401 - the end-to-end fixtures, for every HA test


@pytest.fixture
def sent(hass: HomeAssistant) -> list[dict]:
    """The safety message's notify action (notify.sprinklers_test), and what it was sent."""
    out: list[dict] = []

    async def handle(call: ServiceCall) -> None:
        out.append(dict(call.data))

    hass.services.async_register("notify", "sprinklers_test", handle)
    return out
