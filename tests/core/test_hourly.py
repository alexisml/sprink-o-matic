"""The hourly rows from the recorder's statistics: one builder for the runtime and the simulator."""
import datetime as dt

from sprink_o_matic.core import hourly
from sprink_o_matic.core import rain as rain_mod

T0 = dt.datetime(2026, 12, 17, 10, tzinfo=dt.UTC)
H = dt.timedelta(hours=1)


def test_values_convert_irradiance_from_its_unit_and_keep_the_rest():
    raw = {"solar": [(T0.timestamp(), 100.0), ((T0 + H).timestamp(), None)], "temperature": [(T0.timestamp(), 20.0)]}
    got = hourly.values(raw, {"solar": "BTU/(h⋅ft²)", "temperature": "°F"})
    assert got["solar"] == {T0.timestamp(): 315.459} and got["temperature"] == {T0.timestamp(): 20.0}
    assert hourly.values({"solar": [(T0.timestamp(), 5.0)]}, {"solar": "lux"}) == {"solar": {}}   # unknown unit


def test_rows_one_per_hour_inclusive_with_the_rain_by_its_source():
    v = {"temperature": {T0.timestamp(): 20.0}, "rain_daily": {T0.timestamp(): -3.0, (T0 + H).timestamp(): 1.5},
         "rain_rate": {(T0 + 2 * H).timestamp(): 0.7}}
    rows = hourly.hour_rows(v, T0, T0 + 2 * H, source=rain_mod.Source.GAUGE, forecast_mm=None)
    assert [r.start for r in rows] == [T0, T0 + H, T0 + 2 * H]
    assert [r.rain_mm for r in rows] == [0.0, 1.5, 0.7] and rows[0].t_c == 20.0 and rows[1].t_c is None
    fc = hourly.hour_rows(v, T0, T0 + H, source=rain_mod.Source.FORECAST,
                          forecast_mm=lambda h: 2.0 if h == T0 else None)
    assert [r.rain_mm for r in fc] == [2.0, None]
    assert hourly.hour_rows(v, T0, T0, source=rain_mod.Source.FORECAST, forecast_mm=None)[0].rain_mm is None
    assert hourly.hour_rows(v, T0, T0, source=None, forecast_mm=lambda h: 9.0)[0].rain_mm is None
    assert hourly.hour_rows(v, T0 + H, T0, source=None, forecast_mm=None) == []
