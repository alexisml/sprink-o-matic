"""F-094: the one alert, by priority. Pure: everything it reads is passed in."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import alerts
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import render

NOW = dt.datetime(2026, 12, 16, 14, 7, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
HOUR = dt.timedelta(hours=1)


@pytest.fixture
def quiet(settings):
    s = S.new(settings, NOW)
    return dataclasses.replace(s, rain_gaps=(), filled_hours=())


def text(state, settings, **kw):
    msg = alerts.current(state, settings, **kw)
    return render(msg) if msg else None


def stopped(state, why):
    return dataclasses.replace(state, night=dataclasses.replace(state.night, stopped=why))


def test_nothing_to_say(quiet, settings):
    assert text(quiet, settings) is None


@pytest.mark.parametrize("why", ["device_unreachable", "valve_stuck", "daily_cap"])
def test_a_night_stopped_by_the_controller_comes_first(quiet, settings, why):
    s = dataclasses.replace(stopped(quiet, why), rain_gaps=tuple(NOW - i * HOUR for i in range(5)))
    assert text(s, settings).startswith("Tonight's watering stopped: ")


@pytest.mark.parametrize("why", ["window_closed", "cut", "device_offline", None])
def test_other_stops_raise_nothing(quiet, settings, why):
    assert text(stopped(quiet, why), settings) is None


def test_rain_unknown_then_station_gaps(quiet, settings):
    gaps = dataclasses.replace(quiet, filled_hours=tuple(NOW - i * HOUR for i in range(7)))
    assert "missing data: 7" in text(gaps, settings)
    assert text(dataclasses.replace(quiet, filled_hours=tuple(NOW - i * HOUR for i in range(6))), settings) is None
    both = dataclasses.replace(gaps, rain_gaps=tuple(NOW - i * HOUR for i in range(3)))
    assert text(both, settings).startswith("No rain data")


@pytest.mark.parametrize(("limit", "pending", "says"), [(14, False, True), (15, False, False),
                                                        (None, False, False), (0, True, False)])
def test_the_controller_limit_alert_waits_for_the_update_step(quiet, settings, limit, pending, says):
    t = text(quiet, settings, controller_limit_min=limit, block_max_pending=pending)
    assert (t is not None and "block_max_min" in t) is says
