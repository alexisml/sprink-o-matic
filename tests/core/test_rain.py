"""F-223 (D-42): rain from a gauge, or from the weather service's forecast when there is none."""
import datetime as dt

import pytest
from sprink_o_matic.core import planner, rain
from sprink_o_matic.core import state as S

TZ = dt.timezone(dt.timedelta(hours=-3))
NOW = dt.datetime(2026, 12, 16, 14, 7, tzinfo=TZ)
H = dt.timedelta(hours=1)


def hour(start, rain_mm=0.0):
    return S.Hour(start, t_c=28.0, rh_pct=45.0, wind_kmh=10.0, solar_wm2=800.0, rain_mm=rain_mm)


@pytest.mark.parametrize(("entities", "src"), [
    ({"rain_daily": "sensor.r"}, rain.Source.GAUGE),
    ({"rain_rate": "sensor.r"}, rain.Source.GAUGE),
    ({"rain_daily": "sensor.r", "forecast": "weather.w"}, rain.Source.GAUGE),    # a gauge is preferred (Q-92)
    ({"forecast": "weather.w"}, rain.Source.FORECAST),
    ({"rain_daily": "", "forecast": "weather.w"}, rain.Source.FORECAST),         # an emptied field is unset
    ({}, None),
    ({"raining": "binary_sensor.r"}, None),                                      # a flag gives no amounts
])
def test_the_rain_source(entities, src):
    assert rain.source(entities) is src


@pytest.mark.parametrize(("daily", "rate", "mm"), [(1.5, None, 1.5), (None, 2.0, 2.0), (1.5, 9.0, 1.5),
                                                   (None, None, None), (-0.4, None, 0.0), (0.0, None, 0.0)])
def test_a_gauge_hour(daily, rate, mm):
    """The daily total's change in the hour, else the rate's mean (mm/h over an hour is mm); never negative
    (a daily total resets at midnight)."""
    assert rain.gauge_hour(daily, rate) == mm


def test_the_forecast_hour_is_the_amount_as_given():
    """Q-91: as given, not weighted by its probability: for the hour it is the service's best estimate."""
    t0 = dt.datetime(2026, 12, 16, 14, tzinfo=TZ)
    rows = [(t0, 1.2, 40.0), (t0 + H, None, 90.0), (t0 + 2 * H, 0.0, None)]
    assert rain.forecast_hour(rows, t0) == 1.2
    assert rain.forecast_hour(rows, t0 + H) == 0.0                 # listed with no amount: none expected
    assert rain.forecast_hour(rows, t0 + 3 * H) is None            # not listed: unknown
    assert rain.forecast_hour(rows, t0.astimezone(dt.UTC)) == 1.2  # the same hour in another zone
    assert rain.forecast_hour([(t0, -1.0, None)], t0) == 0.0


@pytest.mark.parametrize("mm", [0.0, 0.3, 4.0, 25.0])
def test_effective_rain_is_all_of_it_for_now(mm):
    """The one place for an effective-rain rule (an open question): today every mm counts."""
    assert rain.effective(mm, et0_mm=5.0) == mm
    assert rain.effective(mm) == mm


# ---- the forecast's own record ---------------------------------------------------------------------

def test_the_record_keeps_the_latest_figure_for_each_hour(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    s = S.record_forecast(s, {t0: 2.0, t0 + H: 1.0})
    s = S.record_forecast(s, {t0 + H: 0.5, t0 + 2 * H: None})     # fresher; an unknown hour isn't kept
    assert dict(s.forecast_rain) == {t0: 2.0, t0 + H: 0.5}
    assert s.forecast_since == t0


def test_the_record_is_dropped_once_the_balance_has_used_it(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    s = S.record_forecast(s, {t0 + i * H: 1.0 for i in range(3)})
    s = S.hours(s, settings, [hour(t0), hour(t0 + H)], TZ)
    assert [t for t, _ in s.forecast_rain] == [t0 + 2 * H]


def test_rain_for_an_hour_from_the_forecast(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    assert S.forecast_rain(s, t0) == 0.0                            # no record yet: not counted (Q-93)
    s = S.record_forecast(s, {t0 + 2 * H: 3.0})
    assert S.forecast_rain(s, t0 + H) == 0.0                        # before the record began: not counted
    assert S.forecast_rain(s, t0 + 2 * H) == 3.0
    assert S.forecast_rain(s, t0 + 3 * H) is None                   # missed since: a gap (F-008)


def test_a_short_record_is_said(settings):
    s = S.new(settings, NOW)
    assert S.forecast_record_short(s, NOW) is True
    s = S.record_forecast(s, {NOW.replace(minute=0) - 30 * H: 0.0})
    assert S.forecast_record_short(s, NOW) is False


# ---- the balance and the forecast hold use the effective rain -----------------------------------------

def test_the_balance_credits_the_effective_rain(settings, monkeypatch):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    dry = S.hours(s, settings, [hour(t0, rain_mm=0.0)], TZ).deficits["lawn"]
    wet = S.hours(s, settings, [hour(t0, rain_mm=2.0)], TZ).deficits["lawn"]
    monkeypatch.setattr(rain, "effective", lambda mm, et0_mm=None: mm / 2)
    half = S.hours(s, settings, [hour(t0, rain_mm=2.0)], TZ).deficits["lawn"]
    assert wet == pytest.approx(max(dry - 2.0, -3.0)) and half == pytest.approx(max(dry - 1.0, -3.0))


def test_the_rain_ahead_uses_the_effective_rain(monkeypatch):
    t0 = dt.datetime(2026, 12, 16, 14, tzinfo=TZ)
    rows = [(t0 + i * H, 1.0, 50.0) for i in range(48)]
    assert S.rain_ahead(rows, t0) == pytest.approx(24.0)
    monkeypatch.setattr(rain, "effective", lambda mm, et0_mm=None: 0.0)
    assert S.rain_ahead(rows, t0) == 0.0


def test_the_trace_names_the_rain_source(settings):
    s = S.new(settings, NOW)
    t = S.tonight(s, settings, NOW.date(), S.Outlook(rain_source=rain.Source.FORECAST, rain_record_short=True))
    assert t.rain_source is rain.Source.FORECAST and t.rain_record_short
    weather = planner.inputs(settings, t, {})[-1]
    assert weather.inputs["rain_source"] == "forecast" and weather.inputs["rain_record_short"] is True
    assert "from the forecast" in weather.text


def test_the_record_is_stored_and_an_old_store_loads(settings):
    import json

    from sprink_o_matic.core import codec
    s = S.new(settings, NOW)
    s = S.record_forecast(s, {s.last_hour + H: 1.5})
    assert codec.load(S.State, json.loads(json.dumps(codec.dump(s))), strict=False) == s
    old = codec.dump(S.new(settings, NOW))
    del old["forecast_rain"], old["forecast_since"]                     # saved by 2026.12.0
    loaded = codec.load(S.State, old, strict=False)
    assert loaded.forecast_rain == () and loaded.forecast_since is None


@pytest.mark.parametrize("bad", ["2.0", "n/a", float("nan"), float("inf"), True])
def test_a_forecast_figure_that_isnt_a_number_is_unknown(bad):
    t0 = dt.datetime(2026, 12, 16, 14, tzinfo=TZ)
    assert rain.forecast_hour([(t0, bad, None)], t0) is None


def test_the_record_begins_at_the_first_attempt_even_with_nothing_read(settings):
    """Nothing read at the first attempt: later hours without a figure are gaps, not 0 mm."""
    s = S.new(settings, NOW)
    h = s.last_hour + dt.timedelta(hours=1)
    s = S.record_forecast(s, {}, h)
    assert s.forecast_since == h and S.forecast_rain(s, h) is None
    assert S.forecast_rain(s, h - dt.timedelta(hours=1)) == 0.0          # before the record: not counted


def test_offers_hourly():
    assert rain.offers_hourly(3) and rain.offers_hourly(2) and not rain.offers_hourly(1)
    assert rain.offers_hourly(None)                       # not loaded yet: can't tell, let it through
