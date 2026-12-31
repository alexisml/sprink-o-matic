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


# ---- raining now (F-036, D-35) ----

T0 = dt.datetime(2026, 12, 17, 2, 0, tzinfo=dt.UTC)


def _samples(values, every_min=5):
    return [(T0 + dt.timedelta(minutes=i * every_min), v) for i, v in enumerate(values)]


def test_the_flag_alone_with_no_measured_rain_is_ignored():
    wait, says = rain.raining_now(True, True, rain.measured(0.2, 0.0, None))
    assert not wait and "ignored" in says


def test_the_flag_and_a_rate_at_the_minimum_wait():
    assert rain.raining_now(True, True, rain.measured(0.2, 0.2, None))[0]
    assert not rain.raining_now(True, True, rain.measured(0.2, 0.19, None))[0]


def test_a_rise_of_the_daily_total_counts_when_there_is_no_rate():
    rose = rain.rise(_samples([3.0, 3.0, 3.1, 3.2, 3.2]))                 # 0.2 mm, all in the last 15 min
    assert rose == (pytest.approx(0.2), 15)
    assert rain.measured(0.2, None, rose) is True
    assert rain.measured(0.2, None, rain.rise(_samples([3.0, 3.05, 3.05, 3.05, 3.05]))) is False   # 0.15 mm/h


def test_a_midnight_reset_of_the_daily_total_is_not_a_fall():
    assert rain.rise(_samples([5.0, 5.1, 0.0, 0.1, 0.2]))[0] == pytest.approx(0.3)


def test_a_rise_needs_a_quarter_hour_of_readings():
    assert rain.rise(_samples([3.0, 3.5, 4.0])) is None                   # 10 min
    assert rain.rise(_samples([3.0])) is None


def test_a_rise_is_the_last_hours_whatever_else_is_kept():
    kept = [(T0 + dt.timedelta(minutes=5 * i), min(i, 3) / 2) for i in range(16)]     # all of it over an hour ago
    assert rain.rise(kept) == rain.rise(kept[3:]) == (0.0, 60.0)


def test_the_rate_wins_over_the_rise_when_it_can_be_read():
    rose = (1.0, 60)
    assert rain.measured(0.2, 0.0, rose) is False
    assert rain.measured(0.2, None, rose) is True


def test_without_a_measured_input_the_flag_counts_alone():
    """Q-77 (proposed): nothing measured can be read, so the flag isn't checked; the trace says so."""
    wait, says = rain.raining_now(True, True, None)
    assert wait and "counts alone" in says


def test_flag_unknown_or_off_is_no_wait():
    assert rain.raining_now(True, None, True) == (False, "rain flag unknown: no wait")
    assert not rain.raining_now(True, False, True)[0]


def test_measured_rain_without_a_flag_set_waits_by_itself():
    """Q-76 (D-60): with no flag set, measured rain at the minimum is enough; nothing measured, no wait."""
    assert rain.raining_now(False, None, True) == (True, "raining: rain measured (no rain flag set)")
    assert not rain.raining_now(False, None, False)[0] and not rain.raining_now(False, None, None)[0]


def test_forecast_items_are_parsed_to_rows():
    T = "2026-12-17T10:00:00+00:00"
    items = [{"datetime": T, "precipitation": 0.1, "precipitation_probability": 40},
             {"datetime": T, "precipitation": True},                    # a bool isn't an amount
             {"datetime": T},                                           # none listed: kept as None
             {"precipitation": 1.0},                                    # no time: left out
             {"datetime": "not a time", "precipitation": 1.0},
             {"datetime": None, "precipitation": 1.0},
             "not a row"]
    rows = rain.parse_forecast(items, "in")
    t = dt.datetime.fromisoformat(T)
    assert rows == [(t, pytest.approx(2.54), 40), (t, True, None), (t, None, None)]
    assert rain.parse_forecast([], None) == [] and rain.parse_forecast(None, None) == []


# ---- review: the rise as a rate over the minutes it covers; sampled all day ----

def test_the_rise_is_compared_as_a_rate_over_the_minutes_it_covers():
    """0.1 mm in 15 minutes is 0.4 mm/h: twice a 0.2 minimum, not half an hour's amount."""
    assert rain.measured(0.2, None, (0.1, 15.0)) is True
    assert rain.measured(0.2, None, (0.04, 15.0)) is False                 # 0.16 mm/h
    assert rain.measured(0.2, None, (0.2, 60.0)) is True


def test_a_rate_at_the_minimum_counts_whatever_its_unit():
    from sprink_o_matic.core import units
    assert rain.measured(0.2, units.convert("rate", 4.8, "mm/d"), None) is True        # 0.19999999999999998
    assert rain.measured(0.2, 0.19, None) is False


def test_a_small_drop_is_jitter_not_a_reset():
    t0 = dt.datetime(2026, 12, 17, 23, 0, tzinfo=dt.UTC)
    m = dt.timedelta(minutes=10)
    assert rain.rise([(t0, 5.3), (t0 + m, 5.2), (t0 + 2 * m, 5.2)]) == (0.0, 20.0)
    assert rain.rise([(t0, 5.3), (t0 + m, 5.2), (t0 + 2 * m, 5.3)]) == (0.0, 20.0)     # from the running maximum
    assert rain.rise([(t0, 5.3), (t0 + m, 5.2), (t0 + 2 * m, 5.4)])[0] == pytest.approx(0.1)
    reset = rain.rise([(t0, 5.0), (t0 + m, 5.3), (t0 + 2 * m, 0.1), (t0 + 3 * m, 0.4)])
    assert reset is not None and reset[0] == pytest.approx(0.7)
    assert rain.rise([(t0, 0.3), (t0 + m, 0.0), (t0 + 2 * m, 0.0)]) == (0.0, 20.0)   # a quiet midnight reset


def test_samples_are_kept_until_their_hour_is_counted():
    t0 = dt.datetime(2026, 12, 17, 22, 0, tzinfo=dt.UTC)
    s: list = []
    for i in range(180):
        s = rain.sample(s, t0 + dt.timedelta(minutes=i), None if i == 120 else float(i) / 100)
    first = t0 + dt.timedelta(minutes=179 - rain.KEPT_MIN)
    assert len(s) == rain.KEPT_MIN and s[0][0] == first and all(v is not None for _, v in s)


def test_a_gauge_set_but_not_known_yet_says_so_and_the_flag_counts_alone():
    wait, says = rain.raining_now(True, True, None, gauge_set=True)
    assert wait and "not known yet" in says and "no rain gauge" not in says
    wait, says = rain.raining_now(True, True, None, gauge_set=False)
    assert wait and "no rain gauge" in says


def test_a_frozen_daily_total_is_not_known():
    """The daily total has the measurements' age limit: no reading within it, and the rise is unknown
    (the flag then counts alone), not 'no rain'."""
    from sprink_o_matic.core import input_table
    assert input_table.spec("rain_daily").max_age_min == 15
    t0 = dt.datetime(2026, 12, 17, 23, 0, tzinfo=dt.UTC)
    s = [(t0 + dt.timedelta(minutes=i), 3.0) for i in range(30)]
    last = s[-1][0]
    assert rain.rise(s, last + dt.timedelta(minutes=15), 15) == (0.0, 29.0)
    assert rain.rise(s, last + dt.timedelta(minutes=16), 15) is None


# ---- review of e572f08: rain that starts in the hour; a reading near the minimum ----

def _minutes(first: dt.datetime, last: dt.datetime, total):
    out, t = [], first
    while t <= last:
        out.append((t, total(t)))
        t += dt.timedelta(minutes=1)
    return out


def test_rain_that_starts_in_the_hour_isnt_diluted_by_the_dry_minutes_before():
    """0.4 mm/h from 00:00 after a dry hour: the last 15 minutes show it at 00:15, where the whole hour
    reads 0.1 mm/h."""
    t0 = dt.datetime(2027, 1, 21, 0, 0, tzinfo=dt.UTC)
    total = lambda t: max((t - t0).total_seconds(), 0) / 3600 * 0.4          # noqa: E731
    now = t0 + dt.timedelta(minutes=15)
    got = rain.rise(_minutes(t0 - dt.timedelta(minutes=45), now, total), now)
    assert got == (pytest.approx(0.1), 15.0)
    assert rain.measured(0.2, None, got)


def test_the_largest_rate_of_the_trailing_windows_counts_each_over_its_own_span():
    t0 = dt.datetime(2027, 1, 21, 0, 0, tzinfo=dt.UTC)
    m = dt.timedelta(minutes=1)
    tips = [(t0 + i * m, 0.0 if i < 31 else 0.2) for i in range(61)]          # one 0.2 mm tip at 00:31
    assert rain.rise(tips, t0 + 60 * m) == (pytest.approx(0.2), 30.0)         # the last 30 min: 0.4 mm/h
    assert rain.rise(tips[:45], t0 + 44 * m) == (pytest.approx(0.2), 15.0)    # the last 15: 0.8 mm/h
    sparse = [(t0, 1.0), (t0 + 16 * m, 1.1), (t0 + 32 * m, 1.2)]              # every 16 minutes
    assert rain.rise(sparse, t0 + 32 * m) == (pytest.approx(0.2), 32.0)       # 15 has one reading: unknown


def test_rain_measured_is_held_for_a_quarter_of_an_hour():
    now = dt.datetime(2027, 1, 21, 1, 0, tzinfo=dt.UTC)
    assert rain.HOLD_MIN == 15
    assert rain.held(True, None, now) is True
    assert rain.held(False, now - dt.timedelta(minutes=14), now) is True
    assert rain.held(None, now - dt.timedelta(minutes=14), now) is True
    assert rain.held(False, now - dt.timedelta(minutes=15), now) is False
    assert rain.held(None, now - dt.timedelta(minutes=15), now) is None
    assert rain.held(False, None, now) is False


def test_a_total_that_reports_only_when_it_changes_is_named_in_the_trace():
    """A daily total that reports only on change (MQTT, utility_meter) is silent on a dry day: the flag
    counts alone, and the trace says why and what the total must do, not 'doesn't cover 15 minutes'."""
    wait, says = rain.raining_now(True, True, None, gauge_set=True, silent_min=95)
    assert wait and "hasn't reported for 95 min" in says and "every 15 minutes" in says
    assert "cover" not in says
    wait, says = rain.raining_now(True, True, None, gauge_set=True)
    assert wait and "cover" in says
