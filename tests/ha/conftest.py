"""HA-side tests: need the `ha` dependency group (uv run --group ha pytest tests/ha)."""
import asyncio.constants
import copy
import logging

import pytest

pytest.importorskip("pytest_homeassistant")

from homeassistant.core import HomeAssistant, ServiceCall  # noqa: E402

from tests.conftest import GENERIC  # noqa: E402

ENTITIES = {
    "temperature": "sensor.t", "humidity": "sensor.rh", "wind": "sensor.wind", "gust": "sensor.gust",
    "solar": "sensor.solar", "rain_daily": "sensor.rain_today",
    "zones": {"lawn": {"valve": "switch.valve_1", "last_run_minutes": "sensor.last_run_1"},
              "verge": {"valve": "switch.valve_2"}},
}


# What a simulated minute costs. The world's nights run minute by minute, and most of each minute went to
# what no test reads:
# - the test plugin logs every SQL statement of the recorder;
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
# - it runs the event loop in debug mode, which keeps 10 frames of stack for every callback. The mode stays
#   on (it refuses a call from another thread); only where a callback was made is cut to its own line.
asyncio.constants.DEBUG_STACK_DEPTH = 1


@pytest.fixture
def recorder_config() -> dict:
    """The recorder runs, but writes no entity's states: the world answers for its statistics (harness.py).
    A test that reads recorded states back asks for them: parametrize `recorder_config` with {}."""
    return {"exclude": {"entity_globs": ["*"]}}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    yield


@pytest.fixture
def freezer(freezer):
    """Every test that steps the clock starts at the same time, on a whole minute, by day and far from midnight.
    `async_fire_time_changed` fires what is due up to half a second ahead. From the real clock, a test begun in the
    half second before the minute's step (clock.MINUTE_AT_SECOND) ran it while the clock was still short of it, and
    the steps no longer went one to a minute. The world and the tests that need another time set their own."""
    freezer.move_to("2027-01-20 20:00:00+00:00")
    return freezer


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Each test gets its own config folder, a copy of the test plugin's, as the plugin offers. Its own is one
    folder in site-packages, shared by every test and, under pytest-xdist, by every worker at once: a defaults
    file written there by one test was seen, or deleted, by another."""
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
def no_built_panel(monkeypatch, tmp_path_factory):
    """Every test starts as a checkout does, with no built panel, whatever `npm run build` left in the working
    tree: the test server's router is frozen once it runs, unlike Home Assistant's own, so registering the
    panel's files late fails there only. A test that wants the panel builds its own (test_panel.py)."""
    from custom_components.sprink_o_matic import panel
    monkeypatch.setattr(panel, "FILES", tmp_path_factory.mktemp("no_panel"))


@pytest.fixture(autouse=True)
def no_need(request, monkeypatch):
    """Budget versus need (F-228) replays a month in seconds, after every night and at midday. The tests that
    aren't about it do without: `@pytest.mark.need` keeps it (test_need.py)."""
    if request.node.get_closest_marker("need"):
        return
    from custom_components.sprink_o_matic.runtime import Runtime

    async def nothing(_self) -> None:
        pass
    monkeypatch.setattr(Runtime, "async_refresh_need", nothing)


@pytest.fixture
def options():
    """An entry's options: the made-up site, its tank counted by a fixed fill rate (F-227: a tank needs a way to
    be counted, and the forms refuse one without)."""
    settings = copy.deepcopy(GENERIC)
    settings["tank"]["fill_lpm"] = 40
    return {"settings": settings, "entities": copy.deepcopy(ENTITIES)}


from .harness import house, world  # noqa: E402, F401 - the end-to-end fixtures, for every HA test


@pytest.fixture
def sent(hass: HomeAssistant) -> list[dict]:
    """The safety message's notify action (notify.sprinklers_test), and what it was sent."""
    out: list[dict] = []

    async def handle(call: ServiceCall) -> None:
        out.append(dict(call.data))

    hass.services.async_register("notify", "sprinklers_test", handle)
    return out
