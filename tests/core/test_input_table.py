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


@pytest.mark.parametrize("key", ["temperature", "humidity", "solar", "pressure", "rain_daily"])
def test_hourly_figures_have_no_age_limit(key):
    """They come from the recorder's statistics, where a missing hour is already a gap."""
    assert T.spec(key).max_age_min is None


def test_no_state_input_has_an_age_limit():
    """An on/off or setting entity reports only when it changes: silence means unchanged."""
    states = {i.key for i in T.GLOBAL + T.ZONE if i.kind is T.Kind.STATE}
    assert states == {"raining", "forecast", "device_online", "valve_stuck", "daily_cap", "device_limit",
                      "pause_while_on", "wait_while_on", "valve"}
    assert all(T.spec(k, k == "valve").max_age_min is None for k in states)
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
