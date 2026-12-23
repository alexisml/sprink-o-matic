"""F-223, F-224: one table says, for every input, whether it is required,
how it is read, how old it may be, and what happens without it."""
import pytest

from custom_components.sprink_o_matic.core import input_table as T


def test_every_key_is_listed_once():
    for group in (T.GLOBAL, T.ZONE):
        keys = [i.key for i in group]
        assert len(keys) == len(set(keys))


def test_the_required_inputs_are_todays():
    assert {i.key for i in T.GLOBAL if i.required} == {"temperature", "humidity", "wind", "gust", "solar"}
    assert {i.key for i in T.ZONE if i.required} == {"valve"}


@pytest.mark.parametrize(("key", "minutes"), [("wind", 15), ("gust", 15), ("rain_rate", 15)])
def test_a_measurement_read_now_has_its_decided_age_limit(key, minutes):
    """D-42 (Q-44): past its age limit a measurement counts as unavailable."""
    assert T.spec(key).max_age_min == minutes


def test_soil_may_be_three_hours_old():
    assert T.spec("soil", zone=True).max_age_min == 180


@pytest.mark.parametrize("key", ["temperature", "humidity", "solar", "pressure"])
def test_hourly_figures_have_no_age_limit(key):
    """They come from the recorder's statistics, where a missing hour is already a gap. The rain rate and
    the daily total have one for the night's live 'raining now' check only (D-35)."""
    assert T.spec(key).max_age_min is None


def test_no_state_input_has_an_age_limit():
    """An on/off or setting entity reports only when it changes: silence means unchanged."""
    states = {i.key for i in T.GLOBAL + T.ZONE if i.kind is T.Kind.STATE}
    assert states == {"raining", "forecast", "et0_forecast", "device_online", "valve_stuck", "daily_cap",
                      "device_limit", "pause_while_on", "wait_while_on", "valve", "run_time"}
    assert all(T.spec(k, k in ("valve", "run_time")).max_age_min is None for k in states)
    with pytest.raises(ValueError, match="only on change"):
        T.Input("x", ("binary_sensor",), T.Kind.STATE, max_age_min=15)


def test_the_hourly_statistics_and_their_units():
    assert {i.key: (i.statistic, i.units) for i in T.GLOBAL if i.statistic} == {
        "temperature": ("mean", {"temperature": "°C"}),
        "humidity": ("mean", None),
        "wind": ("mean", {"speed": "km/h"}),
        "solar": ("mean", None),
        "pressure": ("mean", {"pressure": "kPa"}),
        "rain_daily": ("change", {"distance": "mm"}),
        "rain_rate": ("mean", {"speed": "mm/h"}),
    }


def test_each_optional_input_names_its_fallback():
    for i in T.GLOBAL + T.ZONE:
        assert bool(i.fallback) is not i.required, i.key


def test_an_unknown_key_is_an_error():
    with pytest.raises(KeyError):
        T.spec("nope")


ENTITIES = {"temperature": "sensor.t", "solar": "sensor.solar", "rain_daily": "sensor.rain", "forecast": None,
            "daily_cap": ["binary_sensor.cap_1", "binary_sensor.cap_2"],
            "zones": {"lawn": {"valve": "switch.valve_1", "soil": "sensor.soil"}}}


def test_repairs_name_a_missing_entity_and_a_sensor_without_statistics():
    """F-224 (Q-45): an entity that no longer exists, and an hourly input whose sensor keeps no statistics."""
    present = {"sensor.t", "sensor.solar", "sensor.rain", "binary_sensor.cap_1", "switch.valve_1"}
    with_stats = {"sensor.t", "sensor.rain"}
    assert T.issues(ENTITIES, present, with_stats) == [
        T.Issue("no_statistics", "solar", "sensor.solar"),
        T.Issue("missing_entity", "daily_cap", "binary_sensor.cap_2"),
        T.Issue("missing_entity", "lawn.soil", "sensor.soil"),
    ]


def test_the_chosen_entities_are_one_row_each_lists_and_zones_included():
    entities = ENTITIES | {"notify": {"action": "notify.phone"},                     # not an entity: no row
                           "zones": {"lawn": {"valve": "switch.valve_1", "probes": ["sensor.a", "sensor.b"]},
                                     "verge": {"valve": "switch.valve_2", "probes": [], "soil": None}}}
    assert [(key, e) for key, _, e in T.chosen(entities)] == [
        ("temperature", "sensor.t"), ("solar", "sensor.solar"), ("rain_daily", "sensor.rain"),
        ("daily_cap", "binary_sensor.cap_1"), ("daily_cap", "binary_sensor.cap_2"),
        ("lawn.valve", "switch.valve_1"), ("lawn.probes", "sensor.a"), ("lawn.probes", "sensor.b"),
        ("verge.valve", "switch.valve_2")]


def test_unknown_names_are_listed_the_zones_too():
    assert T.unknown(ENTITIES | {"notify": {"action": "notify.phone"}}) == [] and T.unknown({}) == []
    assert T.unknown({"humidty": "sensor.rh", "zones": {"lawn": {"valve": "switch.v", "probe": "sensor.p"}}}) == [
        "humidty", "lawn.probe"]


def test_no_repairs_when_all_is_there():
    every = {"sensor.t", "sensor.solar", "sensor.rain", "binary_sensor.cap_1", "binary_sensor.cap_2",
             "switch.valve_1", "sensor.soil"}
    assert T.issues(ENTITIES, every, every) == []
    assert T.issues({}, set(), set()) == []


def test_a_weather_entity_without_an_hourly_forecast_raises_a_repair():
    """F-223: the form refuses one; an install made before the check gets a repair."""
    entities = {"forecast": "weather.daily"}
    assert T.issues(entities, {"weather.daily"}, set(), no_hourly={"weather.daily"}) == [
        T.Issue("no_hourly_forecast", "forecast", "weather.daily")]
    assert T.issues(entities, {"weather.daily"}, set()) == []


def test_a_disabled_entity_is_its_own_repair_and_one_still_loading_none():
    """A disabled entity has no state, so no statistics: saying so would send the owner to the wrong fix.
    One in the registry with no state yet (its integration still loading) raises nothing until it has one."""
    every = {"sensor.t", "sensor.solar", "sensor.rain", "binary_sensor.cap_1", "binary_sensor.cap_2",
             "switch.valve_1", "sensor.soil"}
    stateless = {"sensor.solar", "sensor.t"}
    assert T.issues(ENTITIES, every, every - stateless, stateless=stateless, disabled={"sensor.solar"}) == [
        T.Issue("disabled_entity", "solar", "sensor.solar")]


def test_fresh_is_within_the_age_limit():
    import datetime as dt
    now = dt.datetime(2026, 12, 17, 12, tzinfo=dt.UTC)
    wind = T.spec("wind")
    assert T.fresh(wind, now - dt.timedelta(minutes=15), now)
    assert not T.fresh(wind, now - dt.timedelta(minutes=15, seconds=1), now)
    assert T.fresh(T.spec("temperature"), now - dt.timedelta(days=9), now) is (
        T.spec("temperature").max_age_min is None)


def test_an_input_added_moved_or_only_taken_away_is_a_changed_one():
    one, other = {"wind": "sensor.a", "gust": "sensor.g"}, {"wind": "sensor.b", "gust": "sensor.g"}
    without = {"gust": "sensor.g"}
    for before, after in ((one, other), (one, without), (without, one)):
        assert T.changed(before, after) == {"wind"}
    assert not T.changed(one, one)
