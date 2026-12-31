"""The simulator: the same core as the integration, driven over many days on recorded or made-up weather."""
import dataclasses
import datetime as dt
import random
import zoneinfo

import pytest
from sprink_o_matic.core import budget, clock, meter, model, rain, sim, tariff, water
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.model import Care, Mode

TZ = dt.timezone(dt.timedelta(hours=-3))
H = dt.timedelta(hours=1)


@pytest.fixture
def settings(settings):
    """The shared made-up settings with a float that refills the tank, so nights aren't all tank waits."""
    return dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, float_band_l=250, fill_lpm=40))


def weather(first: dt.date, days: int, tz=TZ, *, rain=lambda _h: 0.0, wind=10.0, drop=()) -> list[S.Hour]:
    """Made-up summer hours from 30 days before `first` (the spin-up) to the end; hours in `drop` are missing."""
    start = dt.datetime.combine(first, dt.time(), tz).astimezone(dt.UTC) - dt.timedelta(days=31)
    rows = []
    for i in range((days + 32) * 24):
        h = start + i * H
        if h in drop:
            continue
        local = h.astimezone(tz).hour
        rows.append(S.Hour(h, t_c=28.0, rh_pct=45.0, wind_kmh=wind, p_kpa=101.0,
                           solar_wm2=800.0 if 7 <= local <= 18 else 0.0, rain_mm=rain(h)))
    return rows


def inputs(rows, tz=TZ, forecast=sim.no_forecast):
    return sim.Inputs(hours=tuple(rows), minute=sim.minutes_from_hours(rows), forecast=forecast,
                      sun=lambda d: night_mod.Sun(dt.datetime.combine(d, dt.time(6, 30), tz),
                                                  dt.datetime.combine(d, dt.time(20, 0), tz)))


def run(settings, first, days, rows=None, tz=TZ, **kw):
    rows = weather(first, days, tz) if rows is None else rows
    return sim.run(settings, inputs(rows, tz), first=first, days=days, tz=tz, **kw)


FIRST = dt.date(2026, 1, 10)


# ---- what a run gives ----------------------------------------------------------------------------

def test_a_dry_summer_waters_and_the_water_counts(settings):
    r = run(settings, FIRST, 10)
    assert [d.date for d in r.days] == [FIRST + dt.timedelta(days=i) for i in range(10)]
    watered = [d for d in r.days if sum(d.litres.values()) > 0]
    assert watered, "a hot dry spell must water"
    assert r.totals.cost > 0 and r.totals.litres == {
        z: sum(d.litres.get(z, 0.0) for d in r.days) for z in ("lawn", "verge")}
    runs = [x for x in r.state.runs if x.source == "sim"]
    assert sum(x.litres for x in runs) == pytest.approx(sum(r.totals.litres.values()))
    first = watered[0]
    assert first.night.verdicts and first.night.passes and first.night.stopped is None


def test_as_live_credits_the_dryness_and_a_dry_run_does_not(settings):
    live = run(settings, FIRST, 10)
    dry = run(settings, FIRST, 10, accounting=sim.Accounting.DRY_RUN)
    assert sum(live.totals.litres.values()) > 0 and sum(dry.totals.litres.values()) > 0
    assert dry.totals.cost == 0 and all(x.source == "dry_run" for x in dry.state.runs)
    assert sum(d.deficits_mm["lawn"] for d in live.days) < sum(d.deficits_mm["lawn"] for d in dry.days)


def test_each_night_says_why(settings):
    r = run(settings, FIRST, 3)
    night = r.days[0].night
    assert set(night.verdicts) == {"lawn", "verge"} and night.reasons["lawn"] and night.trace.zones["lawn"]


def test_days_past_the_mark_are_counted(settings):
    calm_never = run(settings, FIRST, 4, rows=weather(FIRST, 4, wind=99.0))     # always windy: never waters
    assert sum(calm_never.totals.litres.values()) == 0
    assert calm_never.totals.days_past_due["lawn"] >= 1
    assert all(d.night.waits_min.get("wind") for d in calm_never.days if d.night.short_l)


def test_start_from_a_given_state(settings):
    start = dataclasses.replace(sim.start(settings, FIRST, TZ), deficits={"lawn": 30.0, "verge": 30.0})
    r = sim.run(settings, inputs(weather(FIRST, 1)), first=FIRST, days=1, tz=TZ, state=start)
    assert sum(r.days[0].litres.values()) > 0


def test_a_metered_state_replays_on_the_flows_it_learned(settings):
    """F-214: the runs go by the measured flow, no longer estimated, and never teach it; the meters' counters,
    which nothing reads here, don't stand in for the house's month."""
    learned = {"lawn": water.Learned((water.Rate(30.0),))}
    seen = meter.Meter(meter.Counter("sensor.supply", litres=500_000.0, month_from=0.0, readable=True))
    start = dataclasses.replace(sim.start(settings, FIRST, TZ), deficits={"lawn": 30.0, "verge": 30.0},
                                learned=learned, meters={meter.SUPPLY: seen})
    r = sim.run(settings, inputs(weather(FIRST, 2)), first=FIRST, days=2, tz=TZ, state=start)
    lawn = [x for x in r.state.runs if x.zone == "lawn"]
    assert lawn and all(x.litres == pytest.approx(x.minutes * 30) and not x.estimated for x in lawn)
    assert r.state.learned == learned and r.state.meters == {}


def test_someone_elses_run_is_booked_when_it_ends_and_is_no_water_of_the_reports(settings):
    """D-66: off the dryness, off what tonight still owes and out of the tank, at no cost and in no day's litres."""
    first = dt.date(2027, 1, 10)
    st = dataclasses.replace(sim.start(settings, first, TZ), deficits={"lawn": 12.0, "verge": 0.0})
    alone = run(settings, first, 1, state=st)
    began = min(r.when for r in alone.state.runs)
    theirs = Run(began - dt.timedelta(minutes=10), "lawn", 20, 1000.0, "manual")          # ends in the night
    got = run(settings, first, 1, state=st, outside=(theirs,))
    n = got.days[0].night
    assert n.outside_l == {"lawn": 1000.0} and theirs in got.state.runs
    ours, before = (sum(sum(d.litres.values()) for d in x.days) for x in (got, alone))
    assert before - ours == pytest.approx(1000, abs=60)
    assert got.days[0].deficits_mm["lawn"] == pytest.approx(alone.days[0].deficits_mm["lawn"], abs=0.3)
    assert got.days[0].cost < alone.days[0].cost
    later = dataclasses.replace(theirs, when=theirs.when + dt.timedelta(hours=9), litres=10.0)
    assert run(settings, first, 1, state=st, outside=(later, theirs)).days[0].night.outside_l == n.outside_l
    assert run(settings, first, 1, state=st, outside=(dataclasses.replace(
        theirs, when=theirs.when + dt.timedelta(days=2)),)) == alone                       # not ended yet


def test_no_days_is_no_result_and_backwards_is_refused(settings):
    assert run(settings, FIRST, 0).days == ()
    with pytest.raises(ValueError):
        run(settings, FIRST, -1)


def test_a_fresh_start_catches_up_and_a_given_state_just_continues(settings):
    """A fresh start is Home Assistant starting at midnight: it applies the station's hours at once. A
    given state is the integration already running: its next hours come at :12, as they would."""
    fresh = run(settings, FIRST, 0)
    assert fresh.state.last_hour == dt.datetime.combine(FIRST, dt.time(), TZ) - H
    given = sim.start(settings, FIRST, TZ)
    assert run(settings, FIRST, 0, state=given).state == given


# ---- gaps are shown, not papered over -----------------------------------------------------------------

def test_input_gaps_are_reported_per_day(settings):
    day = dt.datetime.combine(FIRST + dt.timedelta(days=1), dt.time(), TZ).astimezone(dt.UTC)
    rows = weather(FIRST, 3, drop={day + i * H for i in range(5)})
    rows = [dataclasses.replace(h, solar_wm2=None) if day + 10 * H <= h.start < day + 12 * H else h for h in rows]
    r = run(settings, FIRST, 3, rows=rows)
    g = r.days[1].gaps
    assert (g.missing, g.et0_filled, g.rain_unknown, g.solar_missing) == (5, 7, 5, 2)
    assert r.days[0].gaps == r.days[2].gaps == sim.Gaps()


def test_a_missing_solar_reading_at_night_is_no_gap(settings):
    """F-224, by the balance's own rule (state.missing): with the sun down a solar reading is 0 anyway, so a
    sensor unavailable overnight leaves no gap; by day the hour's ET0 comes from the month's normal."""
    day = dt.datetime.combine(FIRST + dt.timedelta(days=1), dt.time(), TZ).astimezone(dt.UTC)
    dark = {day + i * H for i in (1, 2, 3)}                                   # 01:00 to 04:00 local
    rows = [dataclasses.replace(h, solar_wm2=None) if h.start in dark else h for h in weather(FIRST, 3)]
    assert run(settings, FIRST, 3, rows=rows).days[1].gaps == sim.Gaps()


def test_no_weather_at_all_waits_for_wind_and_says_so(settings):
    r = run(settings, FIRST, 2, rows=[])
    assert all(d.gaps.missing == 24 for d in r.days)
    assert sum(r.totals.litres.values()) == 0
    assert all(d.night is None or not d.night.delivered_l for d in r.days)


def test_gust_from_the_hour_is_an_estimate(settings):
    rows = weather(FIRST, 1)
    m = sim.minutes_from_hours(rows)(rows[-5].start + dt.timedelta(minutes=17))
    assert m == sim.Minute(wind_kmh=10.0, gust_kmh=10.0, raining=False, rain_mmh=0.0)
    assert sim.minutes_from_hours([])(rows[0].start) == sim.Minute()


def test_a_recorded_gust_is_the_hours_maximum(settings):
    """With the gust entity's hourly maximum from the recorder (C-4), each minute of that hour reads it;
    an hour without one falls back to the hour's mean wind."""
    rows = weather(FIRST, 1)
    gusts = {rows[-5].start: 31.0}
    minute = sim.minutes_from_hours(rows, gusts)
    assert minute(rows[-5].start + dt.timedelta(minutes=17)) == sim.Minute(10.0, 31.0, False, 0.0)
    assert minute(rows[-4].start) == sim.Minute(10.0, 10.0, False, 0.0)


def test_a_run_can_start_in_any_care(settings):
    assert run(settings, FIRST, 1, care=Care.YOLO).state.care is Care.YOLO
    assert run(settings, FIRST, 1).state.care is Care.NORMAL


def test_a_rainy_hour_is_raining_every_minute(settings):
    rows = weather(FIRST, 1, rain=lambda h: 1.0 if h.astimezone(TZ).hour == 1 else 0.0)
    at = dt.datetime.combine(FIRST, dt.time(1, 40), TZ)
    assert sim.minutes_from_hours(rows)(at).raining is True


# ---- the rain rule (D-35) and the wind inside the hour: modelled where the hours allow, counted where not --

def rain_night(settings, rain_mmh: float, *, raining_set: bool = True):
    """Dry hours (the zones are due); the window's minutes read the flag on and `rain_mmh` measured."""
    rows = weather(FIRST, 1)
    hourly = sim.minutes_from_hours(rows)
    minute = lambda t: dataclasses.replace(hourly(t), raining=True, rain_mmh=rain_mmh)      # noqa: E731
    i = dataclasses.replace(inputs(rows), minute=minute, raining_set=raining_set)
    return sim.run(settings, i, first=FIRST, days=1, tz=TZ, traces=True).days[0]


def rain_says(day) -> list[str]:
    return [s.text for s in day.night.trace.run if s.check == "rain"]


def test_an_hour_with_rain_at_the_minimum_holds_the_night_as_measured(settings):
    """The hour's rain, as a steady rate, is the rain measured: at or above `rain_min_mmh` with the flag on,
    the night waits, and the trace says rain was measured (not that no gauge could be read)."""
    day = rain_night(settings, settings.waits.rain_min_mmh)
    assert not day.night.passes and day.night.waits_min["rain"] > 0
    assert rain_says(day) and all("rain measured" in t and "no rain gauge" not in t for t in rain_says(day))


def test_an_hour_with_less_rain_than_the_minimum_is_spray_and_waters(settings):
    """Under the minimum the flag is ignored, as the integration ignores a sprinkler's spray (D-35)."""
    day = rain_night(settings, settings.waits.rain_min_mmh / 2)
    assert day.night.passes and "rain" not in day.night.waits_min
    assert any("ignored" in t for t in rain_says(day))


def test_without_a_raining_flag_measured_rain_holds_the_night(settings):
    """No flag set: measured rain alone waits (Q-76, D-60), in the replay too; rain under the minimum doesn't."""
    day = rain_night(settings, 5.0, raining_set=False)
    assert day.night.waits_min.get("rain")
    light = rain_night(settings, settings.waits.rain_min_mmh / 2, raining_set=False)
    assert light.night.passes and "rain" not in light.night.waits_min


def test_rain_measured_holds_the_night_its_minutes_after_the_hour_ends(settings):
    """The 15-minute hold (rain.HOLD_MIN) lives in the night's state, so the replay keeps it too: rain at the
    minimum until 02:00, then the flag still on and nothing measured: the first pass waits for the hold."""
    rows = weather(FIRST, 1)
    hourly = sim.minutes_from_hours(rows)
    dry_from = dt.datetime.combine(FIRST, dt.time(2), TZ)
    minute = lambda t: dataclasses.replace(                                              # noqa: E731
        hourly(t), raining=True, rain_mmh=settings.waits.rain_min_mmh if t < dry_from else 0.0)
    day = sim.run(settings, dataclasses.replace(inputs(rows), minute=minute), first=FIRST, days=1, tz=TZ).days[0]
    first = day.night.passes[0].start.astimezone(TZ)
    last_measured = dry_from - dt.timedelta(seconds=60 - clock.MINUTE_AT_SECOND)        # the 01:59 step
    assert first == last_measured + dt.timedelta(minutes=rain.HOLD_MIN)


def test_a_rainy_hour_reads_its_total_as_the_rate(settings):
    rows = weather(FIRST, 1, rain=lambda h: 1.3 if h.astimezone(TZ).hour == 1 else 0.0)
    minute = sim.minutes_from_hours(rows)
    assert minute(dt.datetime.combine(FIRST, dt.time(1, 40), TZ)).rain_mmh == pytest.approx(1.3)
    assert minute(dt.datetime.combine(FIRST, dt.time(2, 40), TZ)).rain_mmh == 0.0


def test_nights_whose_rain_was_decided_inside_an_hour_are_counted(settings):
    """Inside an hour the real rule reads the rain of the last minutes (and the flag, when set), which hours
    don't keep: a night that met rain in its window, or in the hour before, is marked as assumed; dry nights
    aren't. With no flag set too, since measured rain alone decides (Q-76)."""
    wet = dt.datetime.combine(FIRST + dt.timedelta(days=2), dt.time(1), TZ).astimezone(dt.UTC)   # night 2 rests
    rows = weather(FIRST, 3, rain=lambda h: 0.05 if h == wet else 0.0)
    r = run(settings, FIRST, 3, rows=rows)
    assert [("rain" in d.assumed) for d in r.days] == [False, False, True]
    before = wet - 2 * H                                                       # 23:00, before the 00:05 start
    r = run(settings, FIRST, 3, rows=weather(FIRST, 3, rain=lambda h: 0.05 if h == before else 0.0))
    assert [("rain" in d.assumed) for d in r.days] == [False, False, True]
    no_flag = sim.run(settings, dataclasses.replace(inputs(rows), raining_set=False), first=FIRST, days=3, tz=TZ)
    assert [("rain" in d.assumed) for d in no_flag.days] == [False, False, True]   # no flag: rain alone decides


def test_nights_whose_wind_was_decided_inside_an_hour_are_counted(settings):
    """The hour's mean stands for every minute. When the hour's recorded lowest and highest readings both
    fall on one side of the limit, every 10-minute mean did too and the replay decided as the night would;
    when they straddle it, or aren't known, the night is marked as assumed."""
    rows = weather(FIRST, 3)
    limit = settings.waits.wind_mean_kmh
    straddle = dt.datetime.combine(FIRST + dt.timedelta(days=2), dt.time(1), TZ).astimezone(dt.UTC)
    ranges = {h.start: (limit - 4, limit + 4) if h.start == straddle else (limit - 6, limit - 1) for h in rows}
    r = sim.run(settings, dataclasses.replace(inputs(rows), minute=sim.minutes_from_hours(rows, winds=ranges)),
                first=FIRST, days=3, tz=TZ)
    assert [("wind" in d.assumed) for d in r.days] == [False, False, True]
    unknown = run(settings, FIRST, 3, rows=rows)
    assert [("wind" in d.assumed) for d in unknown.days] == [True, False, True]      # night 2 waters nothing
    own = settings.with_zone("lawn", wind_mean_kmh=limit - 3)                        # inside every hour's range
    r = sim.run(own, dataclasses.replace(inputs(rows), minute=sim.minutes_from_hours(rows, winds=ranges)),
                first=FIRST, days=1, tz=TZ)
    assert ["wind" in d.assumed for d in r.days] == [True]


def test_a_replay_heeds_each_zones_own_wind_limits(settings):
    """F-035: 10 km/h all along, over the lawn's own limit: it never waters, the verge does."""
    r = run(settings.with_zone("lawn", wind_mean_kmh=6), FIRST, 6)
    litres = {z: sum(d.night.delivered_l.get(z, 0) for d in r.days) for z in ("lawn", "verge")}
    assert litres["lawn"] == 0 and litres["verge"] > 0


def test_perfect_forecast_reads_the_rain_ahead():
    t0 = dt.datetime(2026, 1, 10, tzinfo=dt.UTC)
    rows = [S.Hour(t0 + i * H, rain_mm=1.0 if i == 3 else 0.0) for i in range(60)]
    f = sim.perfect_forecast(rows)
    assert f(t0) == pytest.approx(1.0) and f(t0 + 40 * H) is None          # not 48 h of rows ahead: no forecast


def test_the_wind_wait_reads_the_ten_minute_mean_as_the_integration_does(settings):
    """A minute gives the wind as read; the night waits on the mean of the readings of its last 10 minutes
    (night.wind_window / wind_mean), so a calm reading after a windy spell doesn't water at once."""
    rows = weather(FIRST, 1)
    calm = sim.minutes_from_hours(rows)
    gusty_until = dt.datetime.combine(FIRST, dt.time(0, 30), TZ)
    minute = lambda t: sim.Minute(40.0, 10.0, False) if t < gusty_until else calm(t)       # noqa: E731
    r = sim.run(settings, dataclasses.replace(inputs(rows), minute=minute), first=FIRST, days=1, tz=TZ)
    night = r.days[0].night
    first = night.passes[0].start.astimezone(TZ).time()
    assert dt.time(0, 34) < first < dt.time(0, 40) and night.waits_min["wind"] >= 25


def test_a_night_that_runs_into_the_windows_end_stops_there(settings):
    """A window that closes at 01:00: the night stops with water still owed (no room for another pass, or
    the window closed), and no pass ends inside the window's last two minutes."""
    s = dataclasses.replace(settings, window=dataclasses.replace(
        settings.window, end=dataclasses.replace(settings.window.end, latest=dt.time(1, 0))))
    r = run(s, FIRST, 1)
    night = r.days[0].night
    end = dt.datetime.combine(FIRST, dt.time(1, 0), TZ)
    assert night.stopped in ("no_time", "window_closed") and night.short_l
    assert max(p.start + dt.timedelta(minutes=p.minutes) for p in night.passes) <= end - dt.timedelta(
        minutes=night_mod.WINDOW_MARGIN_MIN)


def test_a_long_run_can_keep_the_summaries_only(settings):
    r = run(settings, FIRST, 5, traces=False)
    assert all(d.night.trace == night_mod.NightTrace() for d in r.days)
    assert all(n.trace == night_mod.NightTrace() for n in r.state.nights)
    assert all(d.night.passes for d in r.days[::2])                 # the rest of each night is kept


def test_a_run_checks_its_stop_once_a_day(settings):
    """The HA layer can't cancel a job in its executor: the run asks each simulated day whether to stop."""
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 3
    with pytest.raises(sim.Stopped):
        run(settings, FIRST, 10, stop=stop)
    assert len(asked) == 4
    assert run(settings, FIRST, 2, stop=lambda: False).days


# ---- the same clock as Home Assistant ---------------------------------------------------------------

def test_the_day_runs_in_home_assistants_order():
    tz = TZ
    opens = dt.datetime(2026, 1, 10, 0, 5, tzinfo=tz)
    ev = list(sim.events(dt.datetime(2026, 1, 10, tzinfo=tz), dt.datetime(2026, 1, 11, tzinfo=tz),
                         [opens, opens + dt.timedelta(days=1)]))           # the second is past the range
    kinds = [k for _, k in ev]
    assert kinds.count(sim.Event.MINUTE) == 1440 and kinds.count(sim.Event.HOURLY) == 24
    assert kinds.count(sim.Event.NEW_DAY) == 1 and [t for t, k in ev if k is sim.Event.WINDOW] == [opens]
    at = [t.astimezone(tz).time() for t, _ in ev]
    assert at[at.index(dt.time(0, 5)) + 1] == dt.time(0, 5, 30)          # the night begins, then its first step
    assert [t for t, _ in ev] == sorted(t for t, _ in ev)
    first = [(t.astimezone(tz).time(), k) for t, k in ev[:2]]
    assert first == [(dt.time(0, 0, 10), sim.Event.NEW_DAY), (dt.time(0, 0, 30), sim.Event.MINUTE)]


def test_a_skipped_midnight_moves_the_window_forward_by_the_change(settings):
    """Clocks jump from 00:00 to 01:00: 00:05 doesn't exist that day, so the window opens at 01:05 and the
    night begins at that minute's step (and the new day comes at 01:00:10), as the integration does
    (core/clock.py, F-220)."""
    tz = zoneinfo.ZoneInfo("America/Santiago")
    first = dt.date(2026, 9, 4)                     # the jump is on 6 September 2026
    r = run(settings, first, 4, rows=weather(first, 4, tz), tz=tz, state=dataclasses.replace(
        sim.start(settings, first, tz), deficits={"lawn": 40.0, "verge": 40.0}))
    by = {d.date: d for d in r.days}
    assert all(by[dt.date(2026, 9, d)].night is not None for d in (5, 6, 7))
    ev = list(sim.events(dt.datetime(2026, 9, 6, tzinfo=tz), dt.datetime(2026, 9, 7, tzinfo=tz)))
    assert [t.astimezone(tz).time() for t, k in ev if k is sim.Event.NEW_DAY] == [dt.time(1, 0, 10)]
    w = night_mod.window(dt.date(2026, 9, 6), settings.window, tz, inputs([], tz).sun)
    assert w.start.astimezone(tz).replace(tzinfo=None) == dt.datetime(2026, 9, 6, 1, 5)
    assert all(p.start >= w.start for p in by[dt.date(2026, 9, 6)].night.passes)


def test_a_window_start_in_the_repeated_hour_opens_once(settings):
    """Clocks go back at 24:00 on 4 April 2026: 23:30 comes twice; the window opens once, at the first, and
    the night isn't begun again (it would owe its water again)."""
    tz = zoneinfo.ZoneInfo("America/Santiago")
    s = dataclasses.replace(settings, window=dataclasses.replace(
        settings.window, start=model.WindowStart(at=dt.time(23, 30))))
    first = dt.date(2026, 4, 3)
    w = night_mod.window(dt.date(2026, 4, 4), s.window, tz, inputs([], tz).sun)
    assert w.start == clock.at(dt.date(2026, 4, 4), dt.time(23, 30), tz)          # the first 23:30
    r = run(s, first, 3, rows=weather(first, 3, tz), tz=tz, state=dataclasses.replace(
        sim.start(s, first, tz), deficits={"lawn": 40.0, "verge": 40.0}))
    assert [n.night for n in r.state.nights].count(dt.date(2026, 4, 4)) == 1


def test_a_repeated_hour_runs_twice_and_nothing_breaks(settings):
    tz = zoneinfo.ZoneInfo("America/Santiago")
    ev = list(sim.events(dt.datetime(2026, 4, 4, tzinfo=tz), dt.datetime(2026, 4, 5, tzinfo=tz)))
    assert [k for _, k in ev].count(sim.Event.MINUTE) == 1500 and [k for _, k in ev].count(sim.Event.HOURLY) == 25
    first = dt.date(2026, 4, 3)
    r = run(settings, first, 3, rows=weather(first, 3, tz), tz=tz)
    assert [d.date for d in r.days] == [first + dt.timedelta(days=i) for i in range(3)]


@pytest.mark.parametrize("day", [dt.date(2026, 10, 25), dt.date(2026, 3, 29)], ids=["back", "forward"])
def test_a_pass_across_a_clock_change_has_its_own_minutes(settings, day):
    """Berlin's clocks change at 01:00 UTC, inside the night's first pass: the next one comes when its minutes are
    over, not an hour later nor at once."""
    tz = zoneinfo.ZoneInfo("Europe/Berlin")
    at = dt.time(2, 50) if day.month == 10 else dt.time(1, 50)
    s = dataclasses.replace(settings, supply=model.Supply(),
                            window=model.Window(start=model.WindowStart(at=at), end=model.WindowEnd(at=dt.time(7))))
    r = run(s, day, 1, rows=weather(day, 1, tz), tz=tz, state=dataclasses.replace(
        sim.start(s, day, tz), deficits={"lawn": 40.0, "verge": 40.0}))
    night = r.days[0].night
    assert night.passes[0].minutes == 14 and max(p.minutes for p in night.passes) == 14
    starts = [p.start.astimezone(dt.UTC) for p in night.passes]
    waits = [b - a - dt.timedelta(minutes=p.minutes) for a, b, p in zip(starts, starts[1:], night.passes)]
    assert dt.timedelta(0) <= min(waits) and max(waits) <= dt.timedelta(minutes=1)          # only the gap between zones


def test_the_year_turns(settings):
    first = dt.date(2026, 12, 25)
    r = run(settings, first, 12)
    assert r.days[-1].date == dt.date(2027, 1, 5)
    assert [m.start for m in r.state.closed][-1:] == [dt.date(2026, 12, 1)]


# ---- properties over random weather -------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(6))
def test_properties_hold_on_random_weather(settings, seed):
    rnd = random.Random(seed)
    first = dt.date(2026, 1, 1) + dt.timedelta(days=rnd.randrange(365))
    days = rnd.randrange(5, 25)
    wet = {d: rnd.random() < 0.25 for d in range(-40, days + 2)}
    rows = weather(first, days, wind=rnd.choice([3.0, 10.0, 18.0, 30.0]),
                   rain=lambda h: rnd.choice([0.5, 2.0, 8.0]) if wet[(h.date() - first).days] and rnd.random() < .2
                   else 0.0)
    rows = [h for h in rows if rnd.random() > 0.05]                  # some hours missing
    r = run(settings, first, days, rows=rows, state=dataclasses.replace(
        sim.start(settings, first, TZ), deficits={z.key: rnd.uniform(-5, 60) for z in settings.zones}))
    assert len(r.days) == days                                      # always ends, one result a day
    booked = [x for x in r.state.runs if x.source == "sim"]
    passes = [p for d in r.days if d.night for p in d.night.passes]
    # water is conserved: what the nights delivered is what was booked, pass by pass
    assert sum(x.litres for x in booked) == pytest.approx(sum(p.litres for p in passes))
    assert sum(r.totals.litres.values()) == pytest.approx(sum(p.litres for p in passes))
    # money is conserved: the days' costs add up to the tariff on each billing month's irrigation
    house = settings.budget.expected_house_m3
    months = {budget.billing_month(x.when.date(), settings.budget.reading_day)[0] for x in booked}
    bill = sum(tariff.extra(house + (m3 := sum(x.litres for x in booked if budget.billing_month(
        x.when.date(), settings.budget.reading_day)[0] == m) / 1000), m3, settings.tariff) for m in months)
    assert r.totals.cost == pytest.approx(bill) and all(d.cost >= 0 for d in r.days)
    # never past a limit: the run maximum, the window, the zone's clamp
    for d in r.days:
        if d.night is None:
            continue
        w = night_mod.window(d.date, settings.window, TZ, inputs([]).sun)
        start, end = w.start, w.end
        for p in d.night.passes:
            assert p.minutes <= settings.waits.block_max_min
            assert start <= p.start and p.start + dt.timedelta(minutes=p.minutes) <= end
        for z in settings.zones:
            assert -z.surplus_mm <= d.deficits_mm[z.key] <= z.cap_mm


def test_a_run_longer_than_what_is_kept_has_every_night_and_keeps_the_last_ones(settings):
    """Its state stops growing, so a year takes as long as its days: no clock is needed to say so."""
    first, days = dt.date(2026, 1, 1), 2 * S.NIGHTS_KEPT
    rows = weather(first, days, rain=lambda h: 6.0 if h.day % 9 == 0 and h.hour == 20 else 0.0)
    r = run(settings, first, days, rows=rows)
    assert [d.date for d in r.days] == [first + dt.timedelta(days=i) for i in range(days)]
    assert [n.night for n in r.state.nights] == [d.date for d in r.days[-S.NIGHTS_KEPT:]]
    assert r.state.mode is Mode.DRY_RUN
    assert all(d.night for d in r.days) and sum(r.totals.litres.values()) > 0


class _JumpAcrossMidnight(dt.tzinfo):
    """-03 until 9 October 2026 23:30, then -02: 23:30-00:30 doesn't exist. No real zone does this
    between 2000 and 2030, but nothing forbids it."""

    JUMP = dt.datetime(2026, 10, 10, 2, 30)          # UTC
    GAP = (dt.datetime(2026, 10, 9, 23, 30), dt.datetime(2026, 10, 10, 0, 30))

    def utcoffset(self, d):
        wall = d.replace(tzinfo=None)
        later = wall >= self.GAP[1] or (wall >= self.GAP[0] and d.fold)
        return dt.timedelta(hours=-2 if later else -3)

    def dst(self, d):
        return dt.timedelta(0)

    def fromutc(self, d):
        u = d.replace(tzinfo=None)
        return (u + dt.timedelta(hours=-3 if u < self.JUMP else -2)).replace(tzinfo=self)


def test_a_window_start_moved_forward_past_midnight_still_opens():
    """23:45 on 9 October doesn't exist: night 9 opens at 00:45 on the 10th (moved forward by the change),
    then night 10 at 23:45 on the 10th as usual."""
    tz = _JumpAcrossMidnight()
    w = model.Window(start=model.WindowStart(at=dt.time(23, 45)),
                               end=model.WindowEnd(at=dt.time(6, 0)))
    nights = [night_mod.window(dt.date(2026, 10, d), w, tz, lambda _d: night_mod.Sun()) for d in (9, 10)]
    assert [n.start.astimezone(tz).replace(tzinfo=None) for n in nights] == [
        dt.datetime(2026, 10, 10, 0, 45), dt.datetime(2026, 10, 10, 23, 45)]
    assert nights[0].end.astimezone(tz).replace(tzinfo=None) == dt.datetime(2026, 10, 10, 6, 0)


def test_the_simulator_keeps_the_runtimes_timers():
    """Over a day, the hourly step at clock.HOURLY_AT_MINUTE, every minute's step at its second, and the new
    day at clock.NEW_DAY_AT: the instants the runtime schedules (core/clock.py)."""
    start = dt.datetime(2027, 1, 10, 0, 0, tzinfo=TZ)
    got = list(sim.events(start, start + dt.timedelta(days=1)))
    hourly = [t for t, e in got if e is sim.Event.HOURLY]
    minutes = [t for t, e in got if e is sim.Event.MINUTE]
    new_day = [t for t, e in got if e is sim.Event.NEW_DAY]
    assert len(hourly) == 24 and {t.astimezone(TZ).minute for t in hourly} == {clock.HOURLY_AT_MINUTE}
    assert len(minutes) == 24 * 60 and {t.second for t in minutes} == {clock.MINUTE_AT_SECOND}
    assert new_day == [clock.at(start.date(), clock.NEW_DAY_AT, TZ)]


def test_a_snapshot_reads_the_weather_of_its_own_instant(settings):
    """A step between the minute's ticks (a zone gap's end, on the hour) reads that instant's weather, as Home
    Assistant does, not the tick's before it."""
    rows = weather(FIRST, 1)
    hour = dt.datetime.combine(FIRST, dt.time(3), TZ)
    gust = lambda t: sim.Minute(5.0, 80.0 if t >= hour else 6.0, False)           # noqa: E731
    st = S.new(settings, hour - dt.timedelta(hours=1))
    snap = sim.snapshot(dataclasses.replace(inputs(rows), minute=gust), settings, st, hour, [])
    assert (snap.now, snap.gust_kmh) == (hour, 80.0)
    assert sim.snapshot(dataclasses.replace(inputs(rows), minute=gust), settings, st,
                        hour - dt.timedelta(seconds=30), []).gust_kmh == 6.0


def test_a_fresh_run_with_an_evening_window_has_no_night_before_its_first_day(settings):
    """M3: from 00:00 on the first day, last night's window is still open; the run doesn't begin it (Home
    Assistant ran it, or not, before the range). Nothing waters before the first night's start, and each
    day's litres and cost are its runs' (by their start's date), as the money counts them."""
    evening = model.Window(start=model.WindowStart(sun="sunset", offset_min=120),
                           end=model.WindowEnd(sun="sunrise", offset_min=-30))
    s = dataclasses.replace(settings, window=evening)
    r = run(s, FIRST, 3)                                               # a fresh start
    first_start = night_mod.window(FIRST, evening, TZ, inputs([]).sun).start
    assert all(n.night >= FIRST for n in r.state.nights)
    assert all(x.when >= first_start for x in r.state.runs)
    by_date: dict = {}
    for x in r.state.runs:
        if x.litres:
            d = x.when.astimezone(TZ).date()
            by_date.setdefault(d, {})
            by_date[d][x.zone] = by_date[d].get(x.zone, 0.0) + x.litres
    for d in r.days:
        assert d.litres == pytest.approx(by_date.get(d.date, {}))
    assert any(x.when.astimezone(TZ).date() != x.night for x in r.state.runs if x.night)   # nights cross midnight


def test_a_fresh_run_shows_its_first_night_when_it_began_the_evening_before(settings):
    """Q-119: with {at: 01:00, offset -120} night D waters from 23:00 on D-1. A fresh run from D's midnight
    finds night D under way: it is a night of the range, so it is caught up at once and shown in D's row,
    not dropped. Night D-1 (ended at 05:00 on D-1) isn't run."""
    w = model.Window(start=model.WindowStart(at=dt.time(1, 0), offset_min=-120),
                     end=model.WindowEnd(at=dt.time(5, 0)))
    s = dataclasses.replace(settings, window=w)
    r = run(s, FIRST, 3)
    assert [n.night for n in r.state.nights][:1] == [FIRST]
    first = r.state.nights[0]
    assert first.passes and first.passes[0].start.astimezone(TZ) < dt.datetime.combine(FIRST, dt.time(0, 5), TZ)
    assert sum(r.days[0].litres.values()) > 0                     # in the first day's row


def test_probe_values_in_a_given_state_carry_nothing_in_a_replay(settings):
    """F-221, Q-90: the simulator has no probe readings, so a value left in the state must not lift the hold for
    missing rain (nor blend): the replay is the one without probes."""
    st = run(settings, FIRST, 1).state
    st = dataclasses.replace(st, rain_gaps=tuple(st.last_hour - dt.timedelta(hours=i) for i in range(20)))
    probed = dataclasses.replace(st, probe_now={"lawn": 20.0})
    assert set(S.carried(probed, settings)) == {"lawn"}
    day = FIRST + dt.timedelta(days=1)
    with_it, without = run(settings, day, 1, state=probed), run(settings, day, 1, state=st)
    assert with_it.state == without.state and with_it.state.probe_now == {}
