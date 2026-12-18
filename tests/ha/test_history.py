"""The recorder read shared by the runtime and the simulator."""
import datetime as dt
from unittest.mock import patch

from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic import history
from custom_components.sprink_o_matic.core import rain

T0 = dt.datetime(2026, 12, 17, 10, tzinfo=dt.UTC)


async def test_values_read_once_per_set_of_units_and_convert_irradiance(hass: HomeAssistant):
    calls = []

    def stats(_hass, start, end, ids, _period, units, types):
        calls.append((set(ids), units, set(types)))
        return {e: [{"start": T0.timestamp(), "mean": 100.0, "change": 1.0}] for e in ids}

    hass.states.async_set("sensor.solar", "100", {"unit_of_measurement": "BTU/(h⋅ft²)"})
    entities = {"solar": "sensor.solar", "temperature": "sensor.t", "humidity": "sensor.rh",
                "rain_daily": "sensor.rain", "pause_while_on": ["switch.x"]}
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=stats), \
            patch("custom_components.sprink_o_matic.history.get_instance") as rec:
        async def run(f, *a):
            return f(*a)
        rec.return_value.async_add_executor_job = run
        v = await history.values(hass, entities, T0, T0)
    assert sorted(v) == ["humidity", "rain_daily", "solar", "temperature"]
    assert v["solar"] == {T0.timestamp(): 315.459} and v["temperature"] == {T0.timestamp(): 100.0}
    assert v["rain_daily"] == {T0.timestamp(): 1.0}
    assert len(calls) < 4 and set().union(*(c[0] for c in calls)) == {"sensor.solar", "sensor.t", "sensor.rh",
                                                                       "sensor.rain"}
    rows = history.hour_rows(v, T0, T0, source=rain.Source.GAUGE, forecast_mm=None)
    assert rows[0].solar_wm2 == 315.459 and rows[0].rain_mm == 1.0
