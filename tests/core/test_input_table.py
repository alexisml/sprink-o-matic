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


@pytest.mark.parametrize(("key", "minutes"), [
    ("wind", 15), ("gust", 15), ("raining", 60), ("rain_rate", 15),
    ("device_online", 15), ("valve_stuck", 15), ("daily_cap", 15),
])
def test_a_live_reading_has_its_decided_age_limit(key, minutes):
    """D-42 (Q-44): past its age limit an input counts as unavailable."""
    assert T.spec(key).max_age_min == minutes


def test_soil_may_be_three_hours_old():
    assert T.spec("soil", zone=True).max_age_min == 180


@pytest.mark.parametrize("key", ["temperature", "humidity", "solar", "pressure", "rain_daily", "forecast",
                                 "device_limit", "pause_while_on", "wait_while_on"])
def test_inputs_without_an_age_limit(key):
    """Hourly figures come from the recorder's statistics, where a missing hour
    is already a gap; settings-like entities and switches are read as they are."""
    assert T.spec(key).max_age_min is None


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
