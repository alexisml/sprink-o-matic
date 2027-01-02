import dataclasses
import datetime as dt
import json
import random
import time
import zoneinfo

import pytest
from sprink_o_matic.core import budget, codec, meter, night, planner, report, tariff, water
from sprink_o_matic.core import state as S
from sprink_o_matic.core.force import Force, Kind
from sprink_o_matic.core.messages import Message, render
from sprink_o_matic.core.model import Care, Mode, Spread, SupplyType, Tariff
from sprink_o_matic.core.night import Stop, Sun
from sprink_o_matic.core.water import Learned, Measured, Rate

TZ = dt.timezone(dt.timedelta(hours=-3))
NOW = dt.datetime(2026, 12, 16, 14, 7, tzinfo=TZ)
H = dt.timedelta(hours=1)
LEARNED = Learned(tuple(Rate(r) for r in (24.0, 25.0, 26.0, 25.0, 25.0)))          # normal: 25 L/min
METER = meter.Meter(meter.Counter("sensor.total", 500.0, 100.0, 9000.0, None, True))

def NO_SUN(_d):
    return Sun()



def hour(start, rain=0.0, **kw):
    base = dict(t_c=28.0, rh_pct=45.0, wind_kmh=10.0, solar_wm2=800.0, rain_mm=rain)
    return S.Hour(start, **(base | kw))


def test_new_install_spins_up_from_history(settings):
    s = S.new(settings, NOW)
    assert s.installed == NOW.date() and s.mode is Mode.OFF and s.deficits == {"lawn": 0.0, "verge": 0.0}
    assert s.last_hour == dt.datetime(2026, 11, 16, 13, tzinfo=TZ)


def test_hours_apply_once_in_order(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    rows = [hour(t0 + i * H) for i in range(3)]
    s1 = S.hours(s, settings, list(reversed(rows)), TZ)
    assert s1.last_hour == t0 + 2 * H and s1.deficits["lawn"] > 0
    assert S.hours(s1, settings, rows, TZ) == s1                 # already applied: nothing changes


def test_gaps_fill_and_flag(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    s = S.hours(s, settings, [hour(t0 + i * H, rain=None, t_c=None) for i in range(3)], TZ)
    assert len(s.filled_hours) == 3 and len(s.rain_gaps) == 3 and not s.rain_known
    s = S.hours(s, settings, [hour(t0 + (3 + i) * H) for i in range(24)], TZ)
    assert s.filled_hours == () and s.rain_known                # only the last 24 h count


def test_gaps_keep_which_input_was_missing(settings):
    """For the alerts (F-224): each gap hour keeps its missing inputs; most often missing first."""
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    rows = [hour(t0, solar_wm2=None), hour(t0 + H, solar_wm2=None, t_c=None), hour(t0 + 2 * H, rain=None)]
    s = S.hours(s, settings, rows, TZ)
    assert S.gap_inputs(s) == ("solar", "temperature") and S.gap_inputs(s, rain=True) == ("rain",)
    s = S.hours(s, settings, [hour(t0 + (3 + i) * H) for i in range(24)], TZ)
    assert S.gap_inputs(s) == () and s.gaps == ()                # only the last 24 h count


def test_tonight_lists_the_inputs_on_their_fallback(settings):
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    s = S.hours(s, settings, [hour(t0 + i * H, solar_wm2=None, rain=None if i < 2 else 0.0) for i in range(3)], TZ)
    t = S.tonight(s, settings, NOW.date(), S.Outlook(forecast_failed=True))
    assert t.fallbacks == {"solar": "3 h of the last 24 from the month's normal",
                           "rain": "2 h of the last 24 unknown (counted as no rain)",
                           "forecast": "unavailable: no rain hold"}
    assert t.forecast_failed
    assert S.tonight(S.new(settings, NOW), settings, NOW.date(), S.Outlook()).fallbacks == {}


def test_a_run_books_estimated_water(settings):
    s = S.tank_full(S.new(settings, NOW), settings, NOW - 3 * H)
    s = dataclasses.replace(s, deficits={"lawn": 10.0, "verge": 0.0})
    s = S.book(s, settings, "lawn", NOW, 14, "manual")
    run = s.runs[-1]
    assert (run.litres, run.estimated, run.source) == (350, True, "manual")
    assert s.water_l == {"lawn": 350} and s.deficits["lawn"] == pytest.approx(10 - 350 / 300)
    assert s.tank.estimate_l == 2000 - 350
    assert "lawn" not in s.memory                              # 350 L is under a minimum dose


def test_a_watering_counts_once_the_day_adds_up_to_a_minimum_dose(settings):
    z = settings.zone("lawn")
    s = S.book(S.new(settings, NOW), settings, "lawn", NOW - H, 2, "manual")     # a test run
    assert "lawn" not in s.memory
    minutes = z.dose_min_mm * z.area_m2 / 25                                    # the rest, same day
    s = S.book(s, settings, "lawn", NOW, minutes, "auto")
    assert s.memory["lawn"].last_watered == NOW.date()


def test_a_zone_without_a_source_counts_minutes_only(settings):
    st = settings.with_zone("lawn", estimate_lpm=None)
    s = S.book(S.new(st, NOW), st, "lawn", NOW, 10, "manual")
    assert s.runs[-1].litres is None and s.water_l == {} and s.deficits["lawn"] == 0
    assert s.tank.cycle_minutes == {"lawn": 10}


def test_dry_run_runs_are_ledger_only(settings):
    s0 = S.new(settings, NOW)
    s = S.book(s0, settings, "lawn", NOW, 14, "dry_run")
    assert len(s.runs) == 1 and s.water_l == {} and s.tank == s0.tank


def test_new_day_closes_the_billing_month(settings):
    s = S.new_day(S.new(settings, NOW), settings, dt.date(2026, 12, 20))
    s = S.book(s, settings, "lawn", dt.datetime(2026, 12, 21, 1, tzinfo=TZ), 40, "auto")
    s = S.new_day(s, settings, dt.date(2027, 1, 1))
    (m,) = s.closed
    assert m.start == dt.date(2026, 12, 1) and m.irrigation_m3 == 1.0 and m.estimated
    assert s.month_start == dt.date(2027, 1, 1)


def test_off_previews_tonight_without_learning(settings):
    s = dataclasses.replace(S.new(settings, NOW), deficits={"lawn": 9.0, "verge": 3.0},
                            skip=frozenset({"verge"}))
    s2 = S.begin_night(s, settings, NOW.date(), NOW + 15 * H, S.Outlook())
    assert s2.night.verdicts == {"lawn": "water", "verge": "skipped"} and s2.night.owed_l == {}
    assert s2.memory == s.memory and s2.skip == frozenset()


def test_the_whole_state_round_trips_through_json(settings):
    s = S.tank_full(S.new(settings, NOW), settings, NOW - 3 * H)
    s = S.hours(s, settings, [hour(s.last_hour + H, rain=None)], TZ)
    s = S.book(s, settings, "lawn", NOW, 14, "manual")
    s = dataclasses.replace(s, care=Care.YOLO, paused=frozenset({"verge"}), learned={"lawn": LEARNED},
                            meters={"": METER, "lawn": METER})
    s = S.begin_night(s, settings, NOW.date(), NOW + 15 * H, S.Outlook(forecast_rain_mm=1.0))
    from sprink_o_matic.core import night as N
    from sprink_o_matic.core.messages import Message
    s = S.remember_night(s, N.Summary(NOW.date(), {"lawn": "water"}, {"verge": Message("why.paused")},
                                      {"lawn": 350.0}, {}, {"wind": 3}, "cut", True, True))
    s = dataclasses.replace(                       # design E's own fields (F-200, F-207)
        s, station_days=((NOW.date(), 5.5, 31.0, 18.0, 22),),
        memory={**s.memory, "lawn": dataclasses.replace(s.memory.get("lawn", S.ZoneMemory()), cut=NOW.date())},
        night=dataclasses.replace(s.night, limit={"limit_l": 4500, "limit_min": 180, "room_by": "budget",
                                                  "reached_max": False}))
    data = json.loads(json.dumps(codec.dump(s)))
    assert codec.load(S.State, data, strict=False) == s


def test_a_plan_is_the_next_night_simulated_and_saves_nothing(settings):
    s = S.tank_full(S.new(settings, NOW), settings, NOW)
    s = dataclasses.replace(s, deficits={"lawn": 9.0, "verge": 5.0})       # 71% of its due: doesn't join
    night = S.next_night(NOW, settings, NOW.tzinfo, NO_SUN).night
    start = dt.datetime.combine(night, settings.window.start.at, NOW.tzinfo)
    p = S.plan(s, settings, NOW, (start, start + dt.timedelta(hours=5)), S.Outlook())
    assert p.summary.night == night and p.summary.verdicts == {"lawn": "water", "verge": "not_due"}
    got = sum(x.litres for x in p.summary.passes)                  # no refill in these settings: the tank ends it
    assert 0 < got < 9 * 300 and p.summary.short_l["lawn"] == pytest.approx(9 * 300 - got) and p.cost > 0
    assert s.memory == {} and S.begin_night(s, settings, night, start, S.Outlook()).plan is None
    with_plan = dataclasses.replace(s, plan=p)
    assert codec.load(S.State, json.loads(json.dumps(codec.dump(with_plan)))) == with_plan     # it is stored
    text = render(report.plan(settings, p, off=True))
    assert text.startswith("Off. If it were on: Plan for tonight (as of ") and "Verge: not needed (5 of 7 mm)" in text


@pytest.mark.parametrize("force", [None, "force", "full"])
@pytest.mark.parametrize("seed", range(20))
def test_a_plan_on_extreme_settings_comes_back_soon_and_is_plain_json(settings, seed, force):
    """No loop of the planning turns more often because two settings are far apart: the split, the runs laid,
    the money, and the night gone through minute by minute (as the simulator and the force figures do)."""
    pick = random.Random(seed).choice
    s = settings
    for z in s.zones:
        s = s.with_zone(z.key, estimate_lpm=pick([1e-9, 1e-6, 1e-3, 25, 1000, 1e6]), area_m2=pick([1e-3, 200, 1e5]),
                        weight=pick([0, 1e-6, 1, 100]), max_night_l=pick([None, 1e-3, 1500]))
    inf = float("inf")
    s = dataclasses.replace(
        s, night=dataclasses.replace(s.night, max_l=pick([1e-3, 3000, 3010, 1e7])),
        supply=dataclasses.replace(s.supply, type=pick(list(SupplyType))),
        waits=dataclasses.replace(s.waits, run_min=pick([0, 3, 60]), block_max_min=pick([60, 120]), soak_min=0),
        tariff=Tariff(0, (), pick([((inf, 0),), ((inf, 1e12),), ((15, 10), (inf, 1e-9)), ()])),
        budget=dataclasses.replace(s.budget, summer=pick([0, 3000, 1e15]), year=1e15, spread=pick(list(Spread))))
    st = dataclasses.replace(S.tank_full(S.new(s, NOW), s, NOW), deficits={"lawn": 25.0, "verge": 12.0})
    began = time.process_time()
    p = S.plan(st, s, NOW, (NOW, NOW + 24 * H), S.Outlook(), force=force and Force(Kind(force)))
    assert time.process_time() - began < 10
    json.dumps([report.force_rows(s, p), p.summary.limit, p.cost], allow_nan=False, default=str)


def test_a_plan_steps_through_two_days_at_most_whatever_its_windows_end(settings):
    """Minute by minute, and this one never gets to water: a window of a year would take a minute to go through."""
    owed = {"lawn": planner.Verdict("lawn", planner.Why.WATER, 9.0, 9.0, litres=500)}
    summary, ended = S.simulate(settings, owed, start=NOW, end=NOW + 365 * 24 * H, tank=S.new(settings, NOW).tank,
                                flows=water.flows(settings, {}), wind=lambda _: 100.0)
    assert ended == NOW + 48 * H and summary.stopped == Stop.WINDOW_CLOSED


def test_a_plan_has_all_the_water_of_a_night_that_waits_almost_two_days(settings):
    owed = {"lawn": planner.Verdict("lawn", planner.Why.WATER, 9.0, 9.0, litres=100)}
    summary, ended = S.simulate(settings, owed, start=NOW, end=NOW + 48 * H,
                                tank=S.tank_full(S.new(settings, NOW), settings, NOW).tank,
                                flows=water.flows(settings, {}), wind=lambda t: 100.0 * (t < NOW + 40 * H))
    assert ended > NOW + 40 * H and summary.delivered_l["lawn"] == pytest.approx(100) and not summary.stopped


def test_only_the_newest_night_keeps_its_trace(settings):
    from sprink_o_matic.core.night import Summary
    from sprink_o_matic.core.trace import NightTrace, step
    traced = NightTrace(inputs=(step("budget", "info"),))
    s = S.new(settings, NOW)
    for day in (1, 2, 3):
        night = Summary(dt.date(2026, 12, day), {}, {}, {}, {}, {}, None, True, False, trace=traced)
        s = S.remember_night(s, night)
    assert [n.trace == traced for n in s.nights] == [False, False, True]
    assert codec.load(S.State, json.loads(json.dumps(codec.dump(s)))) == s


def test_if_watered_says_what_the_night_then_does(settings):
    """The trace's 'if it watered' and the simulated night agree: passes, litres, the dropped remainder, the end."""
    big = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, capacity_l=99_000, reserve_l=0),
                              waits=dataclasses.replace(settings.waits, soak_min=30, soak_factor=2.5))
    s = dataclasses.replace(S.tank_full(S.new(big, NOW), big, NOW), deficits={"lawn": 9.4, "verge": 0.0})
    start = dt.datetime.combine(S.next_night(NOW, big, NOW.tzinfo, NO_SUN).night, big.window.start.at, NOW.tzinfo)
    p = S.plan(s, big, NOW, (start, start + dt.timedelta(hours=6)), S.Outlook())
    would = next(x for x in p.summary.trace.zones["lawn"] if x.check == "if_watered").inputs
    ran = [x for x in p.summary.passes if x.zone == "lawn"]
    assert would["pass_min"] == [x.minutes for x in ran]
    assert would["litres_l"] == pytest.approx(sum(x.litres for x in ran), abs=0.5)
    assert would["night_min"] == (ran[-1].end - ran[0].start).total_seconds() / 60


def test_a_nights_actions_change_the_state_the_same_way_everywhere(settings):
    """Book books under the given source; Finished keeps the night; Open, Close and Log change nothing."""
    from sprink_o_matic.core import night as night_mod
    s = dataclasses.replace(S.new(settings, NOW), deficits={"lawn": 20.0, "verge": 0.0})
    ns = night_mod.NightState(night=NOW.date())
    summary = night_mod.Summary(NOW.date(), {}, {}, {"lawn": 250.0}, {}, {}, None, True, False)
    acts = [night_mod.Open("lawn", 1, 10, True), night_mod.Book("lawn", NOW, 10, 250.0, True),
            night_mod.Finished(summary)]
    dry = S.apply_night(s, settings, ns, acts, "dry_run")
    real = S.apply_night(s, settings, ns, acts, "sim")
    assert dry.night == real.night == ns and dry.nights[-1] == real.nights[-1] == summary
    assert dry.runs[-1].source == "dry_run" and dry.deficits == s.deficits
    assert real.runs[-1].source == "sim" and real.deficits["lawn"] < 20.0
    assert S.apply_night(s, settings, ns, [night_mod.Log("x")], "dry_run") == dataclasses.replace(s, night=ns)



def test_a_second_start_of_the_same_night_is_ignored(settings):
    """The window's start can fire twice when it falls in the hour that repeats as clocks go back: the night
    (identified by its date) has begun, so the second start changes nothing; the next date's starts."""
    s = dataclasses.replace(S.new(settings, NOW), mode=Mode.DRY_RUN, deficits={"lawn": 20.0, "verge": 20.0})
    s1 = S.begin_night(s, settings, NOW.date(), NOW + 5 * H, S.Outlook())
    assert s1.night.owed_l["lawn"] > 0
    halfway = dataclasses.replace(s1, night=dataclasses.replace(
        s1.night, owed_l={**s1.night.owed_l, "lawn": 10.0}))
    again = S.begin_night(halfway, settings, NOW.date(), NOW + 5 * H, S.Outlook())
    assert again == halfway
    nxt = S.begin_night(halfway, settings, NOW.date() + dt.timedelta(days=1), NOW + 29 * H, S.Outlook())
    assert nxt.night.night == NOW.date() + dt.timedelta(days=1)


# ---- settings the form now refuses still load, and the core is safe with them -----------------------------

@pytest.mark.parametrize(("change", "ends"), [(dt.datetime(2026, 10, 25, 1, tzinfo=dt.UTC), "03:40"),
                                              (dt.datetime(2027, 3, 28, 1, tzinfo=dt.UTC), "04:40")],
                         ids=["back", "forward"])
def test_a_plans_times_are_the_clocks_own_after_they_change(settings, change, ends):
    """Berlin's clocks change in Verge's pass, and Border follows it after the gap between zones: every later pass is
    shown when the clocks will say so, and none after the window's end."""
    tz = zoneinfo.ZoneInfo("Europe/Berlin")
    lawn, verge = settings.zones
    s = dataclasses.replace(
        settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED),
        waits=dataclasses.replace(settings.waits, zone_gap_s=50),
        zones=(dataclasses.replace(lawn, area_m2=10), dataclasses.replace(verge, area_m2=10),
               dataclasses.replace(lawn, key="border", name="Border", valve=3)))
    window = night.NightWindow(change.date(), change - dt.timedelta(minutes=6), change + dt.timedelta(minutes=100))
    state = dataclasses.replace(S.new(s, change - 6 * H), mode=Mode.DRY_RUN, deficits={z.key: 40.0 for z in s.zones})
    p = S.plan(state, s, change - 6 * H, window, S.Outlook(), tz=tz)
    passes = p.summary.passes
    assert [(x.zone, x.minutes) for x in passes[:3]] == [("lawn", 4), ("verge", 4), ("border", 6)] and len(passes) > 5
    assert passes[1].start < change < passes[1].end and passes[2].start - passes[1].end == dt.timedelta(seconds=50)
    assert [x.start.isoformat() for x in passes] == [x.start.astimezone(tz).isoformat() for x in passes]
    assert passes[-1].end <= window.end and f"{passes[-1].end:%H:%M}" <= ends
    says = render(report.plan(s, p, off=False)).split("Border")[1]
    assert f"{passes[2].start.astimezone(tz):%H:%M}" in says and f"{passes[-1].end.astimezone(tz):%H:%M}" in says


def _all_steps(settings):
    s = dataclasses.replace(S.new(settings, NOW), mode=Mode.DRY_RUN)
    t0 = s.last_hour + H
    s = S.hours(s, settings, [hour(t0 + i * H) for i in range(30)], TZ)
    for z in settings.zones:
        s = S.book(s, settings, z.key, NOW, 10, "manual")
    s = S.new_day(s, settings, NOW.date())
    s = S.begin_night(s, settings, NOW.date(), NOW + 5 * H, S.Outlook(forecast_rain_mm=1.0))
    S.money(s, settings, NOW.date())
    return s


def test_a_zone_with_no_area_loads_and_is_safe(settings):
    from sprink_o_matic.core.model import Settings
    flat = settings.with_zone("lawn", area_m2=0)
    assert Settings.from_dict(__import__("sprink_o_matic.core.codec", fromlist=["dump"]).dump(flat)) == flat
    s = _all_steps(flat)
    assert s.night.owed_l.get("lawn", 0) == 0                      # no area: nothing to water


def test_settings_with_no_zones_load_and_are_safe(settings):
    empty = dataclasses.replace(settings, zones=())
    s = _all_steps(empty)
    assert s.extreme == S.new(empty, NOW).extreme and s.night.owed_l == {}


def test_a_missing_solar_reading_at_night_is_dark_not_a_gap(settings):
    """F-224: with the sun down a solar reading is 0 anyway: a sensor unavailable overnight isn't filled
    from the normal and doesn't count towards the station alert."""
    s = dataclasses.replace(S.new(settings, NOW), last_hour=dt.datetime(2026, 12, 16, 0, 0, tzinfo=TZ))
    night = [hour(dt.datetime(2026, 12, 16, 1 + i, 0, tzinfo=TZ), solar_wm2=None) for i in range(3)]
    dark = [hour(dt.datetime(2026, 12, 16, 1 + i, 0, tzinfo=TZ), solar_wm2=0.0) for i in range(3)]
    missing, zero = S.hours(s, settings, night, TZ), S.hours(s, settings, dark, TZ)
    assert missing.filled_hours == () and missing.gaps == ()
    assert missing.deficits == zero.deficits


def test_a_missing_solar_reading_fills_the_hour_from_the_normal(settings):
    """F-224: a daytime hour with no solar reading isn't dark; it is filled from the month's normal
    like any missing station input, and counts as a filled hour."""
    from sprink_o_matic.core import et0
    s = S.new(settings, NOW)
    t0 = s.last_hour + H
    noon = [hour(t0 + i * H, solar_wm2=None) for i in range(3)]
    filled = S.hours(s, settings, noon, TZ)
    normal = 3 * et0.normal_hour(settings.budget.et0_normal, (t0 + H).astimezone(TZ).month)
    lawn = settings.zone("lawn")
    assert len(filled.filled_hours) == 3 and filled.rain_known
    assert filled.deficits["lawn"] == pytest.approx(normal * lawn.kc)


def test_a_zone_removed_from_the_settings_is_dropped_from_the_state(settings):
    """A zone gone from the settings (removed, or its key renamed) mustn't crash the night: its part of
    tonight, its dryness, memory, pause and skip and its learned flow go; the money spent on it stays."""
    from sprink_o_matic.core import night as night_mod
    from sprink_o_matic.core.budget import Run
    from sprink_o_matic.core.planner import ZoneMemory
    s = S.new(settings, NOW)
    w = night_mod.Watering("gone", 7, NOW, 10, 20.0)
    s = dataclasses.replace(
        s, deficits={**s.deficits, "gone": 9.0}, memory={"gone": ZoneMemory(), "lawn": ZoneMemory()},
        paused=frozenset({"gone"}), skip=frozenset({"gone", "lawn"}), learned={"gone": LEARNED},
        meters={"": METER, "gone": METER},
        runs=(Run(NOW, "gone", 10.0, 100.0, "auto"),),
        night=dataclasses.replace(s.night, night=NOW.date(), phase=night_mod.Phase.WATERING, watering=w,
                                  owed_l={"gone": 300.0, "lawn": 100.0}, delivered_l={"gone": 50.0},
                                  verdicts={"gone": "water", "lawn": "water"}))
    out = S.without_removed_zones(s, settings)
    assert "gone" not in out.deficits and set(out.memory) == {"lawn"} and out.paused == frozenset()
    assert out.skip == frozenset({"lawn"}) and "gone" not in out.learned and set(out.meters) == {""}
    assert out.runs == s.runs and out.night.delivered_l == {"gone": 50.0}         # what happened stays
    assert out.night.owed_l == {"lawn": 100.0} and out.night.watering is None
    assert out.night.phase is night_mod.Phase.WAITING and "gone" not in out.night.verdicts
    assert any(st.check == "zone_removed" for st in out.night.trace.run)
    assert S.without_removed_zones(out, settings) is out                          # nothing to do: same state


def test_missing_names_an_hours_gaps_by_the_balances_rule(settings):
    """S.missing: what an hour lacks, as the balance counts it: solar missing at night isn't a gap."""
    tz = dt.timezone.utc
    full = dict(t_c=20.0, rh_pct=50.0, wind_kmh=5.0, solar_wm2=300.0, rain_mm=0.0)
    day = dt.datetime(2026, 12, 17, 15, tzinfo=tz)
    night = _a_dark_hour(settings, tz)
    assert S.missing(settings, S.Hour(day, **full), tz) == ()
    assert S.missing(settings, S.Hour(day, **full | {"solar_wm2": None, "rain_mm": None}), tz) == ("solar", "rain")
    assert S.missing(settings, S.Hour(night, **full | {"solar_wm2": None}), tz) == ()
    assert S.missing(settings, S.Hour(day), tz) == ("temperature", "humidity", "wind", "solar", "rain")


def _a_dark_hour(settings, tz):
    from sprink_o_matic.core import et0
    h = dt.datetime(2026, 12, 17, 0, tzinfo=tz)
    while et0.ra_hour(settings.site, h + dt.timedelta(minutes=30)) != 0:
        h += dt.timedelta(hours=1)
    return h


def test_the_hours_due_and_the_catch_up_cap():
    """Due: from the hour after the last applied to the last complete one. Older than CATCH_UP_DAYS they
    come empty (the month's normal), and only the rest is read from the recorder."""
    now = dt.datetime(2026, 3, 10, 14, 7, tzinfo=dt.UTC)
    top = now.replace(minute=0)
    assert S.hours_due(top - H, now) is None                                     # 13:00 is not complete
    assert S.hours_due(top - 2 * H, now) == ([], (top - H, top - H))
    assert S.hours_due(top - 1.5 * H, now) == ([], (top - H, top - H))             # one left between two hours
    long_ago = top - dt.timedelta(days=40)
    older, (first, last) = S.hours_due(long_ago, now)
    assert last == top - H and last - first == dt.timedelta(days=30)                    # CATCH_UP_DAYS, pinned
    assert [h.start for h in older] == [long_ago + (i + 1) * H for i in range(round((first - long_ago) / H) - 1)]
    assert all(h.t_c is None and h.rain_mm is None for h in older)


def test_a_second_budget_gone_needs_litres_added_not_a_dearer_extra(settings):
    """F-230: after the first notice, more watering moves the month up the tariff's steps, so the forced night's
    extra litres cost more with no money added. No second notice: the check counts the extra in litres."""
    from sprink_o_matic.core import budget
    from sprink_o_matic.core.budget import Run
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, summer=5, winter=5))
    t0 = dt.datetime(2026, 12, 2, 1, 0, tzinfo=TZ)
    forced = Run(t0, "lawn", 40, 1000.0, "auto", night=t0.date(), extra_l=1000.0)        # past the budget
    state = dataclasses.replace(S.new(s, t0), mode=Mode.DRY_RUN, deficits={"lawn": 20.0, "verge": 20.0},
                                runs=(forced,))
    first = S.begin_night(state, s, dt.date(2026, 12, 10), None, S.Outlook())
    assert first.gone.sent == 1
    t1 = dt.datetime(2026, 12, 10, 1, 0, tzinfo=TZ)
    more = dataclasses.replace(first, runs=first.runs + (Run(t1, "verge", 600, 15000.0, "auto", night=t1.date()),))
    start, nxt = budget.billing_month(dt.date(2026, 12, 11), 1)
    before, after = budget.extra(first.runs, start, nxt, s), budget.extra(more.runs, start, nxt, s)
    assert after[0] > before[0] and after[1] == before[1]          # the extra dearer, its litres the same
    second = S.begin_night(more, s, dt.date(2026, 12, 11), None, S.Outlook())
    assert second.gone.sent == 1                                   # no money added: no second notice


# ---- water meters (F-214, D-63) -------------------------------------------------------------------

def read(s, minutes, total=None, flow=None, key=""):
    """A reading of the meter `key`, `minutes` after NOW."""
    return dataclasses.replace(s, meters=meter.read_all(s.meters, NOW + dt.timedelta(minutes=minutes), {
        key: (total if total is None else ("sensor.total", total), flow if flow is None else ("sensor.flow", flow))}))


def test_a_measured_run_books_what_the_meter_said_and_teaches_the_flow(settings):
    s = S.book(S.new(settings, NOW), settings, "lawn", NOW, 10, "auto", measured=Measured(300))
    r = s.runs[-1]
    assert (r.litres, r.metered_l, r.estimated) == (300, 300, False)
    assert s.learned["lawn"].normal == 30 and s.water_l == {"lawn": 300}


def test_an_outlier_credits_the_zone_and_bills_the_meter(settings):
    s = dataclasses.replace(S.tank_full(S.new(settings, NOW), settings, NOW), learned={"lawn": LEARNED},
                            deficits={"lawn": 9.0, "verge": 9.0})
    s = S.book(s, settings, "lawn", NOW, 10, "auto", measured=Measured(400))
    assert s.water_l == {"lawn": 250} and s.deficits["lawn"] == pytest.approx(9 - 250 / 300)
    assert S.money(s, settings, NOW.date()).irrigation_m3 == pytest.approx(0.4)
    assert s.tank.estimate_l == 1600                            # the tank gave it all
    assert s.learned["lawn"].normal == 25


def test_a_dry_run_and_an_unmeasured_run_learn_nothing(settings):
    s0 = dataclasses.replace(S.new(settings, NOW), learned={"lawn": LEARNED})
    for source in ("dry_run", "manual"):
        s = S.book(s0, settings, "lawn", NOW, 10, source)
        assert s.runs[-1].litres == 250 and s.runs[-1].metered_l is None and s.learned == s0.learned


def test_the_month_closes_with_the_supply_meters_total(settings):
    s = S.new_day(S.new(settings, NOW), settings, dt.date(2026, 11, 20))
    s = S.new_day(read(s, 0, total=1000), settings, dt.date(2026, 12, 1))
    assert s.closed[-1].estimated                                # the month it was added in: only part of it
    s = read(s, 60, total=1000 + 16_000)
    s = S.book(s, settings, "lawn", NOW, 40, "auto", measured=Measured(1000))
    m = S.money(s, settings, dt.date(2026, 12, 20))
    assert m.house_m3 == 15 and m.irrigation_m3 == 1 and not m.estimated
    s = S.new_day(s, settings, dt.date(2027, 1, 1))
    c = s.closed[-1]
    assert (c.total_m3, c.irrigation_m3, c.estimated) == (16, 1, False)
    assert c.cost == tariff.extra(16, 1, settings.tariff)
    assert s.meters[""].month_l == 0
    # a run begun before the turn and booked after it: December's, and the meter's December stays
    s = S.book(s, settings, "lawn", dt.datetime(2027, 1, 1, 0, 5, tzinfo=TZ), 20, "auto", measured=Measured(500))
    c = s.closed[-1]
    assert (c.total_m3, c.irrigation_m3, c.estimated) == (16, 1.5, False)
    # a run that its meter didn't measure makes its month one, though the house's was metered
    for by_flow in (False, True):
        run = budget.Run(dt.datetime(2027, 1, 9, 1, tzinfo=TZ), "lawn", 20, 500, "auto", estimated=by_flow)
        month = S.new_day(dataclasses.replace(s, runs=(run,)), settings, dt.date(2027, 2, 1)).closed[-1]
        assert month.estimated is by_flow


def test_a_low_outlier_never_makes_the_tank_look_fuller(settings):
    """The zone is credited its normal 25 L/min and billed the 18 measured; the tank gives the more of the two."""
    s = dataclasses.replace(S.new(settings, NOW, fill_sensor=True), learned={"lawn": LEARNED})
    s = S.book(s, settings, "lawn", NOW, 10, "auto", measured=Measured(180))
    assert (s.runs[-1].litres, s.runs[-1].billed_l, s.tank.estimate_l) == (250, 180, 1750)


def test_a_metered_month_closed_again_keeps_its_house(settings):
    """A forced run across the turn: its extra comes off the house once, however often the month is worked out."""
    s = S.new_day(read(S.new(settings, NOW), 0, total=0), settings, dt.date(2026, 11, 20))
    s = S.new_day(s, settings, dt.date(2026, 12, 1))
    s = dataclasses.replace(read(s, 600, total=30_000), runs=(budget.Run(
        dt.datetime(2026, 12, 5, 1, tzinfo=TZ), "lawn", 100, 10_000, "auto", metered_l=10_000, extra_l=6_000),))
    s = S.new_day(s, settings, dt.date(2027, 1, 1))
    assert (s.closed[-1].total_m3, s.closed[-1].irrigation_m3) == (24, 4)            # the house 20
    s = S.book(s, settings, "lawn", dt.datetime(2027, 1, 1, 0, 5, tzinfo=TZ), 20, "auto", measured=Measured(500))
    assert (s.closed[-1].total_m3, s.closed[-1].irrigation_m3) == (24, 4.5)


def test_the_tank_gives_the_more_of_the_two(settings):
    """A meter that reads low must not make the tank look fuller than it is."""
    s = S.tank_full(S.new(settings, NOW), settings, NOW)
    s = S.book(s, settings, "lawn", NOW, 30, "manual", measured=Measured(75))
    assert s.runs[-1].metered_l == 75 and s.tank.estimate_l == pytest.approx(2000 - 30 * 25 / 1.5)


def test_a_mains_meter_teaches_from_the_refills(settings):
    """Before a tank (F-073): a refill after a cycle where one zone ran teaches that zone's flow."""
    mains = dataclasses.replace(settings, supply_meter="mains")

    def refilled(s, settings, running=False):
        s = S.tank_full(s if s.meters else read(s, 0, flow=0), settings, NOW)
        s = S.book(s, settings, "lawn", NOW, 30, "manual")
        for i in range(31):
            s = S.tank_minute(s, settings, NOW + dt.timedelta(minutes=i), fill=36.0 if i < 30 else 0.0,
                              fill_set=True, running=running)
        return s
    s = refilled(S.new(mains, NOW), mains)
    assert s.learned["lawn"].normal == pytest.approx((1080 - 10) / 30) and s.tank.full_at > NOW
    assert refilled(S.new(mains, NOW), mains, running=True).learned == {}
    assert refilled(S.new(settings, NOW), settings).learned == {}          # its place not given: a fill sensor only
    own = dataclasses.replace(S.new(mains, NOW), meters={"": METER, "lawn": METER})
    assert refilled(own, mains).learned.get("lawn") is None                 # its own meter measures it


def test_meters_taken_off_are_forgotten(settings):
    s = dataclasses.replace(S.new(settings, NOW), learned={"lawn": LEARNED, "verge": LEARNED},
                            meters={"": METER, "lawn": METER})
    own = {"zones": {"lawn": {"meter_total": "sensor.total"}}}
    out = S.without_unused_meters(s, settings, own)
    assert set(out.meters) == {"lawn"} and set(out.learned) == {"lawn"}
    assert S.without_unused_meters(out, settings, own) is out
    mains = dataclasses.replace(settings, supply_meter="mains")            # the refills teach every zone
    assert S.without_unused_meters(s, mains, {"supply_flow": "sensor.f"}).learned == s.learned


@pytest.mark.parametrize(("dry_run", "counted"), [(False, 1), (True, 0)])
def test_a_night_that_waited_on_paper_says_nothing_of_the_real_tank(settings, dry_run, counted):
    """F-073: a dry run waits for its own tank, drawn on paper."""
    d = dt.date(2026, 12, 16)
    before = dataclasses.replace(
        S.new(settings, NOW), tank=S.tank_mod.Tank(cycle_booked_l=700.0),
        night=S.night_mod.NightState(night=d, dry_run=dry_run, waits_min={"tank": 5}))
    after = S.begin_night(before, settings, d + dt.timedelta(days=1), None, S.Outlook())
    assert after.tank.refused == counted


@pytest.mark.parametrize(("hours", "counted"), [(10, 0), (30, 1)])
def test_a_night_the_houses_assumed_use_still_holds_counts(settings, hours, counted):
    """F-073: 40 L/h from 2000 L, 1000 of them the reserve: used up after 25 hours, with no run booked."""
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, house_on_tank=True, house_lph=40,
                                                               reserve_l=1000))
    night = NOW.date()
    before = dataclasses.replace(S.new(s, NOW), tank=S.tank_mod.full(S.tank_mod.Tank(), NOW - hours * H, s.tank),
                                 night=S.night_mod.NightState(night=night - dt.timedelta(days=1),
                                                              waits_min={"tank": 5}))
    after = S.begin_night(before, s, night, NOW + 5 * H, S.Outlook(),
                             window=S.night_mod.NightWindow(night, NOW, NOW + 5 * H))
    assert after.tank.refused == counted


def test_a_removed_zones_name_is_kept(settings):
    """D-92: the last it had, and said to be removed; one that comes back is itself again."""
    first = S.with_names(S.new(settings, NOW), settings)
    fewer = dataclasses.replace(settings, zones=tuple(
        dataclasses.replace(z, name="Front") for z in settings.zones if z.key == "lawn"))
    then = S.with_names(first, fewer)
    assert then.names == {"lawn": "Front", "verge": "Verge"}
    assert S.zone_names(then, fewer) == {"lawn": "Front", "verge": Message("zone.removed", {"zone": "Verge"})}
    assert list(S.zone_names(then, settings).values()) == ["Lawn", "Verge"]
