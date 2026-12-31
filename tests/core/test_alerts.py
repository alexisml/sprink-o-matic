"""F-094: the one alert, by priority. Pure: everything it reads is passed in."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import alerts
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import Join, Message, render
from sprink_o_matic.core.model import Mode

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


@pytest.mark.parametrize("why", ["device_unreachable", "valve_stuck", "daily_cap", "valve_did_not_open"])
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
    assert (t is not None and "the longest pass without a rest" in t) is says


NAMES = {"solar": "Station solar", "temperature": "Station temperature", "rain": "Garden gauge",
         "device_online": "Controller online", "valve.lawn": "Lawn valve"}


def test_the_alerts_name_the_input(quiet, settings):
    """F-224: the alert says which input failed, by its entity's name (the key when none is given)."""
    h = [NOW - i * HOUR for i in range(7)]
    gaps = dataclasses.replace(quiet, filled_hours=tuple(h), gaps=tuple((x, "solar") for x in h))
    assert text(gaps, settings, names=NAMES).endswith("(missing: Station solar).")
    assert text(gaps, settings).endswith("(missing: solar).")
    rain = dataclasses.replace(quiet, rain_gaps=tuple(h[:3]), gaps=tuple((x, "rain") for x in h[:3]))
    assert "from Garden gauge for more than 2" in text(rain, settings, names=NAMES)
    assert "from no rain sensor or forecast set" in text(rain, settings, names={})
    s = stopped(quiet, "device_unreachable")
    s = dataclasses.replace(s, night=dataclasses.replace(s.night, down=("device_online", "valve.lawn")))
    assert text(s, settings, names=NAMES) == ("Tonight's watering stopped: Controller online, Lawn valve couldn't "
                                              "be read for 15 minutes, or dropped out twice.")


def test_names_come_from_the_entities(settings):
    entities = {"solar": "sensor.solar", "rain_daily": "sensor.rain_today", "forecast": "weather.home",
                "daily_cap": ["binary_sensor.cap_1", "binary_sensor.cap_2"],
                "zones": {"lawn": {"valve": "switch.valve_1"}}}
    friendly = {"sensor.solar": "Station solar", "switch.valve_1": "Lawn valve"}
    names = alerts.names(entities, friendly)
    assert names["solar"] == "Station solar" and names["valve.lawn"] == "Lawn valve"
    assert names["rain"] == "sensor.rain_today"                                   # the gauge, not the forecast
    assert names["daily_cap"] == "binary_sensor.cap_1, binary_sensor.cap_2"
    assert "rain" not in alerts.names({"solar": "sensor.solar"}, {})              # no rain source set
    assert alerts.names({"forecast": "weather.home"}, {})["rain"] == "weather.home"


def test_station_gaps_from_before_the_named_gaps_say_no_empty_list(quiet, settings):
    """An install updated from a release without `gaps` carries its filled hours but no named gaps
    until the next day fills in: the alert leaves the list out rather than "(missing: )"."""
    gaps = dataclasses.replace(quiet, filled_hours=tuple(NOW - i * HOUR for i in range(7)), gaps=())
    says = text(gaps, settings)
    assert "missing data: 7" in says and "missing:" not in says and says.endswith("normal.")


def test_a_run_closed_early_shows_until_the_next_night_begins(quiet, settings):
    """Q-96: the last run closed before its end, named, after a stopped night but before the rain alerts; not
    in Off; gone when the next night begins (a new night state has none)."""
    from sprink_o_matic.core import night
    from sprink_o_matic.core.model import Mode
    early = dataclasses.replace(quiet, mode=Mode.DRY_RUN, night=dataclasses.replace(
        quiet.night, ended_early=(("lawn", 5.0, 14), ("verge", 6.0, 9))))
    assert text(early, settings) == ("Verge's run closed before its end: open 6 of 9 min. If the controller has its "
                                     "own run limit, raise it, or lower the longest pass without a "
                                     "rest (Configure → Waits).")
    gaps = dataclasses.replace(early, rain_gaps=tuple(NOW - i * HOUR for i in range(5)))
    assert text(gaps, settings).startswith("Verge's run closed")                  # before rain unknown
    assert text(stopped(gaps, "valve_stuck"), settings).startswith("Tonight's watering stopped: ")
    assert text(dataclasses.replace(early, mode=Mode.OFF), settings) is None
    nxt = dataclasses.replace(early, night=night.begin(NOW.date(), None, {}, Mode.DRY_RUN))
    assert text(nxt, settings) is None


@pytest.mark.parametrize(("source", "says"), [
    ("rate", "The tank is in fallback mode: no sensor has counted it since 2026-12-16 14:07, so its fill rate counts "
             "it. That count is assumed: if the tank isn't really filling, the pump can run dry."),
    ("none", "No sensor has counted the tank since 2026-12-16 14:07: only the water counted until then is "
             "used, down to the reserve.")])
def test_a_tank_whose_sensor_failed_is_told_after_the_rain(quiet, settings, source, says):
    """F-227: with the time in the install's own zone; never in place of the rain's alert, which stops every
    watering; before the station's gaps; not in Off (S.tank_failure)."""
    from sprink_o_matic.core import tank
    from sprink_o_matic.core.model import Mode
    s = dataclasses.replace(quiet, mode=Mode.LIVE, filled_hours=tuple(NOW - i * HOUR for i in range(7)),
                            tank=dataclasses.replace(quiet.tank, source=tank.Source(source), calculated=True,
                                                     silence=tank.Silence(told=NOW.astimezone(dt.UTC))))
    assert text(s, settings, tz=NOW.tzinfo) == says
    rainless = dataclasses.replace(s, rain_gaps=tuple(NOW - i * HOUR for i in range(5)))
    assert text(rainless, settings, tz=NOW.tzinfo).startswith("No rain data")
    assert "tank" not in text(dataclasses.replace(s, mode=Mode.OFF), settings)


def test_something_stored_that_cant_be_used_comes_before_a_night_that_failed(quiet, settings):
    """D-93: what holds the watering is told first, the state before the settings."""
    held = dataclasses.replace(quiet, held=Mode.LIVE)
    why = Join((Message("stored.tank"),), "comma")
    assert text(held, settings, unusable=why).endswith("and save: then the mode you had comes back.")
    chosen = dataclasses.replace(quiet, mode=Mode.OFF)
    assert text(chosen, settings, unusable=why).endswith("Set them in Settings and save. The mode stays Off.")
    lost = dataclasses.replace(held, lost=("night", "tank"))
    got = text(lost, settings, unusable=why)
    assert got.startswith("Nothing is watered: a part of what was saved") and "the last nights" in got


def test_a_part_no_watering_rests_on_raises_no_alert(quiet, settings):
    assert text(dataclasses.replace(quiet, lost=("weather", "notices")), settings) is None


def test_the_nights_maximum_reached_says_its_figure(quiet, settings):
    night = dataclasses.replace(quiet.night, limit={"reached_max": True, "absolute_l": 1240.0})
    said = alerts.current(dataclasses.replace(quiet, night=night, mode=Mode.LIVE), settings)
    assert said and said.key == "alert.night_max_reached" and "1240 L" in render(said)
