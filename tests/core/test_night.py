"""Whole nights through night.step(), minute by minute, against a fake device.

Plan tests covered here: T7 (decide, on paper), T9 (restart mid-watering),
T10 (tank short), T11 (no water: the night ends short), T12 (delays),
T13 (pause while on), T14 (doesn't fit).
"""
import copy
import dataclasses
import datetime as dt
import json
import math
import random

import pytest
from sprink_o_matic.core import blocks, night, report
from sprink_o_matic.core import fields as F
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Book, Close, Finished, Log, Open, Phase, Snapshot, Stop
from sprink_o_matic.core.planner import Verdict, Why
from sprink_o_matic.core.trace import MAX_RUN
from sprink_o_matic.core.water import Flow, Source

from tests.conftest import GENERIC

TZ = dt.timezone(dt.timedelta(hours=-3))
START = dt.datetime(2026, 12, 17, 0, 5, tzinfo=TZ)
END = dt.datetime(2026, 12, 17, 5, 16, tzinfo=TZ)
MIN = dt.timedelta(minutes=1)
FLOWS = {"lawn": Flow(25.0, Source.METER), "verge": Flow(25.0, Source.METER)}


class Device:
    """The controller as the night sees it: opens for the minutes asked, closes on its own."""

    def __init__(self, obeys=True):
        self.until: dict[int, dt.datetime] = {}
        self.obeys = obeys

    def apply(self, actions, now):
        for a in actions:
            if isinstance(a, Open) and not a.dry_run and self.obeys:
                self.until[a.valve] = now + a.minutes * MIN
            elif isinstance(a, Close):
                self.until.pop(a.valve, None)

    def valves(self, now):
        self.until = {v: t for v, t in self.until.items() if now < t}
        return frozenset(self.until)


def begin(owed, mode=Mode.DRY_RUN, end=END):
    verdicts = {k: Verdict(k, Why.WATER, litres=v) for k, v in owed.items()}
    verdicts.setdefault("verge", Verdict("verge", Why.NOT_DUE, deficit=6, due_mm=10))
    return night.begin(START.date(), end, verdicts, mode)


def run(settings, state, mode=Mode.DRY_RUN, minutes=330, at=START, device=None, flows=FLOWS, **world):
    """Tick every minute. `world` values may be callables of the minute index."""
    device = device or Device()
    actions = []
    for i in range(minutes):
        now = at + i * MIN
        kw = {k: (v(i) if callable(v) else v) for k, v in world.items()}
        snap = Snapshot(now=now, tank_available_l=kw.pop("tank", 5000.0), controller_limit_min=kw.pop("limit", 15),
                        open_valves=device.valves(now), wind_mean_kmh=kw.pop("wind", 3.0),
                        gust_kmh=kw.pop("gust", 8.0), **kw)
        state, acts = night.step(state, snap, settings, mode, flows)
        device.apply(acts, now)
        actions += [(i, a) for a in acts]
        gap = state.gap_until                       # a zone gap ending before the next minute: woken then
        if gap is not None and now < gap < now + MIN:
            snap = dataclasses.replace(snap, now=gap, open_valves=device.valves(gap))
            state, acts = night.gap_end(state, snap, settings, mode, flows)
            device.apply(acts, gap)
            actions += [(i, a) for a in acts]
    return state, actions


def of(actions, kind):
    return [a for _, a in actions if isinstance(a, kind)]


def summary(actions):
    (f,) = of(actions, Finished)
    return f.summary


def test_dry_run_night_in_waterings(settings):
    state, acts = run(settings, begin({"lawn": 1740}))
    assert [a.minutes for a in of(acts, Open)] == [14, 14, 14, 14, 13]
    assert all(a.dry_run for a in of(acts, Open))
    assert [b.minutes for b in of(acts, Book)] == [14, 14, 14, 14, 13]
    assert render(of(acts, Log)[0].message) == "would open Lawn (zone 1) 14 min, 350 L"
    assert render(of(acts, Log)[-1].message) == "Lawn: 15 L left, less than the shortest pass"
    s = summary(acts)
    assert s.delivered_l == {"lawn": 1725} and s.short_l == {} and s.dry_run
    assert state.phase is Phase.DONE


def test_the_summary_keeps_each_pass_and_a_row_per_zone(settings):
    _, acts = run(settings, begin({"lawn": 1740}))
    s = summary(acts)
    assert [(p.start.strftime("%H:%M"), p.minutes) for p in s.passes] == \
        [("00:05", 14), ("00:19", 14), ("00:33", 14), ("00:47", 14), ("01:01", 13)]
    rows = report.zone_rows(settings, s)
    assert rows["lawn"] == {"why": "water", "limited_by": "deficit", "passes": 5, "minutes": 69, "litres": 1725,
                            "mm": 5.8, "start": "2026-12-17T00:05-03:00", "end": "2026-12-17T01:14-03:00",
                            "short_l": 0, "outside_l": 0}
    assert rows["verge"]["why"] == "not_due" and rows["verge"]["passes"] == 0 and rows["verge"]["start"] is None


def test_real_night_waits_for_the_valve(settings):
    state, acts = run(settings, begin({"lawn": 1740}, Mode.LIVE), Mode.LIVE)
    opens = of(acts, Open)
    assert [a.minutes for a in opens] == [14, 14, 14, 14, 13] and not any(a.dry_run for a in opens)
    assert of(acts, Book) == []                     # real runs are booked by the valve's own path
    assert summary(acts).delivered_l == {"lawn": pytest.approx(1725)}


def test_valve_that_never_opens_stops_the_night(settings):
    _, acts = run(settings, begin({"lawn": 1740}, Mode.LIVE), Mode.LIVE, device=Device(obeys=False))
    assert summary(acts).stopped == Stop.VALVE_DID_NOT_OPEN
    assert len(of(acts, Open)) == 1


def test_zones_in_order_the_driest_first(settings):
    """Q-52: the zone with the highest remaining dryness first; a zone's runs stay together."""
    verdicts = {"lawn": Verdict("lawn", Why.WATER, deficit=6, litres=400), "verge": Verdict("verge", Why.WATER,
                                                                                         deficit=9, litres=400)}
    _, acts = run(settings, night.begin(START.date(), END, verdicts, Mode.DRY_RUN))
    assert [a.zone for a in of(acts, Open)] == ["verge", "lawn"]           # 14 min each; 2 left: dropped


def test_tank_short_waits_for_the_refill(settings):
    state, acts = run(settings, begin({"lawn": 700}), tank=lambda i: 50 if i < 30 else 2000)
    assert [i for i, a in acts if isinstance(a, Open)][0] == 30
    assert summary(acts).waits_min == {"tank": 30}


def test_no_water_ends_short(settings):
    _, acts = run(settings, begin({"lawn": 700}), tank=0)
    s = summary(acts)
    assert s.delivered_l == {} and s.short_l == {"lawn": 700}
    assert s.waits_min["tank"] > 300


@pytest.mark.parametrize("world,wait", [
    (dict(wind=None), "wind"),
    (dict(wind=14.0), "wind"),
    (dict(gust=30.0), "wind"),
    (dict(hold_on=True), "hold"),
    (dict(raining=True), "rain"),
])
def test_delays(settings, world, wait):
    clear = {"wind": 3.0, "gust": 8.0, "hold_on": False, "raining": False}
    world = {k: (lambda i, k=k, v=v: v if i < 20 else clear[k]) for k, v in world.items()}
    state, acts = run(settings, begin({"lawn": 300}), **world)
    assert summary(acts).waits_min == {wait: 20}
    assert summary(acts).delivered_l == {"lawn": 300}


def test_wind_limits_are_options(settings):
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, wind_mean_kmh=6, gust_kmh=15))
    _, acts = run(s, begin({"lawn": 300}), wind=8.0, minutes=30)
    assert of(acts, Open) == []


@pytest.mark.parametrize("wind, gust, waits", [
    (12.0, 8.0, False), (3.0, 25.0, False), (12.0, 25.0, False), (12.1, 8.0, True), (3.0, 25.1, True)])
def test_only_above_a_wind_limit_waits(settings, wind, gust, waits):
    """D-14: exactly at a limit (12 and 25 km/h) the night waters; just above either, it waits."""
    assert (settings.waits.wind_mean_kmh, settings.waits.gust_kmh) == (12, 25)
    state, acts = run(settings, begin({"lawn": 300}), wind=wind, gust=gust, minutes=5)
    assert (state.reason == "wind") is waits and bool(of(acts, Open)) is not waits


def test_pause_cuts_a_running_watering_and_holds(settings):
    def paused(i):
        return 5 <= i < 8

    _, acts = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, pause_on=paused)
    assert isinstance(next(a for i, a in acts if i == 5 and not isinstance(a, Log)), Close)
    opens = [i for i, a in acts if isinstance(a, Open)]
    assert opens[1] >= 7 + 10                       # 10 min after the pause entity went off
    s = summary(acts)
    assert s.waits_min["pause"] >= 10
    assert s.delivered_l["lawn"] == pytest.approx(700)


def test_pause_on_paper_too(settings):
    _, acts = run(settings, begin({"lawn": 350}), pause_on=lambda i: i == 4)
    assert of(acts, Book)[0].minutes == 4


def test_doesnt_fit_before_sunrise(settings):
    _, acts = run(settings, begin({"lawn": 700}), at=END - 4 * MIN, minutes=10)
    assert summary(acts).stopped == Stop.NO_TIME


def test_window_end_shortens_the_last_watering(settings):
    _, acts = run(settings, begin({"lawn": 700}), at=END - 9 * MIN, minutes=20)
    assert of(acts, Open)[0].minutes == 7


def test_window_closes_with_water_still_owed(settings):
    _, acts = run(settings, begin({"lawn": 1740}), at=END - 20 * MIN, minutes=30)
    s = summary(acts)
    assert s.short_l["lawn"] > 0 and s.stopped in (Stop.WINDOW_CLOSED, Stop.NO_TIME)


@pytest.mark.parametrize("fault,stop", [
    (dict(valve_stuck=True), Stop.VALVE_STUCK), (dict(daily_cap=True), Stop.DAILY_CAP)])
def test_faults_stop_the_night(settings, fault, stop):
    _, acts = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE,
                  **{k: (lambda i, v=v: v if i >= 3 else not v) for k, v in fault.items()})
    assert summary(acts).stopped == stop


def test_restart_mid_watering(settings):
    device = Device()
    state, acts = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, minutes=5, device=device)
    assert state.watering and state.watering.seen_open
    saved = copy.deepcopy(state)                    # what the store holds; HA is down 20 minutes
    state, acts = run(settings, saved, Mode.LIVE, at=START + 25 * MIN, minutes=5, device=device)
    s = summary(acts)
    assert s.delivered_l == {"lawn": pytest.approx(350)}    # capped at the watering's 14 minutes


def test_off_owes_nothing(settings):
    state = begin({"lawn": 1740}, Mode.OFF)
    assert state.owed_l == {} and state.verdicts["lawn"] == "water"
    state, acts = run(settings, state, Mode.OFF)
    assert acts == []


def test_switching_off_mid_watering_closes_ours(settings):
    device = Device()
    state, _ = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, minutes=3, device=device)
    state, acts = run(settings, state, Mode.OFF, at=START + 3 * MIN, minutes=2, device=device)
    assert of(acts, Close) == [Close("lawn", 1)]
    assert state.phase is Phase.DONE


def test_cut(settings):
    state, _ = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, minutes=3)
    state, acts = night.cut(state, START + 3 * MIN)
    assert of([(0, a) for a in acts], Close) == [Close("lawn", 1)]
    assert summary([(0, a) for a in acts]).stopped == Stop.CUT


@pytest.mark.parametrize("fault", [dict(valve_stuck=True), dict(daily_cap=True)])
def test_a_fault_books_the_running_pass_as_a_cut_does(settings, fault):
    """A dry-run pass running when a fault stops the night is booked, as 'End tonight' books it: three
    minutes at 25 L/min."""
    state, _ = run(settings, begin({"lawn": 700}), minutes=4)
    assert state.watering
    stopped, acts = night.step(state, Snapshot(now=START + 4 * MIN, tank_available_l=5000.0, controller_limit_min=15,
                                               open_valves=frozenset(), wind_mean_kmh=3.0, gust_kmh=8.0, **fault),
                               settings, Mode.DRY_RUN, FLOWS)
    cut, cut_acts = night.cut(state, START + 4 * MIN)
    assert of([(0, a) for a in acts], Book) == of([(0, a) for a in cut_acts], Book) != []
    assert summary([(0, a) for a in acts]).passes == summary([(0, a) for a in cut_acts]).passes != ()
    assert stopped.delivered_l == cut.delivered_l


def test_a_fault_in_live_closes_ours_and_counts_the_pass_booked_by_the_controller(settings):
    """In Live the ledger books what the controller reports ran (the valve closing, as for manual runs):
    the night only records the pass, as a cut does."""
    device = Device()
    state, _ = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, minutes=4, device=device)
    state, acts = run(settings, state, Mode.LIVE, at=START + 4 * MIN, minutes=1, device=device, valve_stuck=True)
    assert of(acts, Close) == [Close("lawn", 1)] and of(acts, Book) == []
    assert summary(acts).stopped == Stop.VALVE_STUCK and summary(acts).passes != ()


def test_unknown_flow_is_dropped_not_guessed(settings):
    _, acts = run(settings, begin({"lawn": 700}), flows={"lawn": None, "verge": None})
    assert of(acts, Open) == []
    assert render(of(acts, Log)[0].message) == "Lawn: no flow known, not watered"


def test_mode_change_mid_night_ends_it(settings):
    device = Device()
    state, _ = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, minutes=3, device=device)
    state, acts = run(settings, state, Mode.DRY_RUN, at=START + 3 * MIN, minutes=3, device=device)
    assert of(acts, Close) == [Close("lawn", 1)] and of(acts, Open) == []
    assert summary(acts).stopped == Stop.MODE_CHANGED
    state, acts = run(settings, begin({"lawn": 700}), Mode.LIVE, minutes=3)
    assert of(acts, Open) == [] and summary(acts).stopped == Stop.MODE_CHANGED     # paper night never turns real


def test_a_fault_closes_our_open_valve(settings):
    _, acts = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, daily_cap=lambda i: i >= 3)
    assert of(acts, Close) == [Close("lawn", 1)]


class Deaf(Device):
    """Ignores the first Close."""

    def __init__(self):
        super().__init__()
        self.ignored = False

    def apply(self, actions, now):
        if any(isinstance(a, Close) for a in actions) and not self.ignored:
            self.ignored = True
            actions = [a for a in actions if not isinstance(a, Close)]
        super().apply(actions, now)


def test_close_is_asked_again_while_the_valve_stays_open(settings):
    _, acts = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, device=Deaf(), minutes=20,
                  pause_on=lambda i: i == 5)
    closes = [i for i, a in acts if isinstance(a, Close)]
    assert closes[:2] == [5, 6]


def test_an_estimated_flow_waters_and_says_so(settings):
    flows = {"lawn": Flow(25.0, Source.ESTIMATE), "verge": None}
    _, acts = run(settings, begin({"lawn": 365}), flows=flows)
    said = [render(a.message) for a in of(acts, Log)]
    assert said[0] == "would open Lawn (zone 1) 14 min, about 350 L"
    assert said[-1] == "Lawn: about 15 L left, less than the shortest pass"
    assert of(acts, Book)[0].estimated and summary(acts).estimated


def test_a_stop_is_logged_in_words(settings):
    _, acts = run(settings, begin({"lawn": 700}), at=END - 4 * MIN, minutes=10)
    assert render(of(acts, Log)[0].message) == "night stopped: no time left in the window"


def test_windy_all_night_ends_with_the_reason(settings):
    _, acts = run(settings, begin({"lawn": 700}), gust=30.0)
    s = summary(acts)
    assert of(acts, Open) == [] and s.short_l == {"lawn": 700}
    assert s.stopped == Stop.WINDOW_CLOSED and s.waits_min == {"wind": 311}
    assert render(of(acts, Log)[0].message) == "night stopped: the window closed with water still owed"
    assert report.zone_rows(settings, s)["lawn"]["limited_by"] == "window_closed"


def test_a_low_tank_still_gives_a_shorter_pass(settings):
    _, acts = run(settings, begin({"lawn": 700}), tank=lambda i: 200 if i < 30 else 2000)
    assert [(i, a.minutes) for i, a in acts if isinstance(a, Open)][0] == (0, 8)     # 200 L at 25 L/min


def test_while_refilling_it_waits_for_a_whole_pass(settings):
    _, acts = run(settings, begin({"lawn": 700}), tank=lambda i: 200 if i < 30 else 2000,
                  tank_filling=lambda i: i < 30)
    assert [(i, a.minutes) for i, a in acts if isinstance(a, Open)][0] == (30, 14)


def test_the_trace_follows_the_night(settings):
    _, acts = run(settings, begin({"lawn": 1000}), gust=lambda i: 30.0 if 10 <= i < 40 else 8.0,
                  tank=lambda i: 200 if 40 <= i < 70 else 5000, tank_filling=lambda i: 40 <= i < 70)
    run_ = summary(acts).trace.run
    assert [(s.at.strftime("%H:%M"), s.check, s.outcome, s.effect) for s in run_] == [
        ("00:05", "pass", "run", "lawn time 14, water 350 (set by block_max)"),
        ("00:19", "wind", "wait", ""),                                   # one step per stretch, not per minute
        ("00:45", "tank", "wait", ""),
        ("01:15", "pass", "run", "lawn time 14, water 350 (set by block_max)"),
        ("01:29", "pass", "run", "lawn time 12, water 300 (set by owed)"),
        ("01:41", "end", "pass", "done")]
    assert [s.text for s in run_[:3]] == [
        "Lawn: time 14, water 350, flow 25, set by block_max (owed 1000, tank 5000, window left 309)",
        "waits: wind 3 (limit 12), gust 30 (limit 25)",
        "waits: the tank has 200 above its reserve, the pass needs 350 and it is refilling"]
    assert run_[1].inputs == {"wind_kmh": 3.0, "wind_limit_kmh": 12.0, "gust_kmh": 30.0, "gust_limit_kmh": 25.0}
    assert run_[2].inputs == {"need_l": 350.0, "min_pass_l": 75.0, "tank_l": 200, "filling": True}
    assert run_[0].inputs["source"] == "meter" and run_[0].inputs["block_max_min"] == 14
    assert run_[0].inputs["controller_limit_min"] == 15


def test_the_trace_keeps_a_bounded_run(settings):
    flaky = lambda i: 30.0 if i % 2 else 8.0                                    # noqa: E731 - gusts on and off
    _, acts = run(settings, begin({"lawn": 5000}), gust=flaky, tank=0.0)
    t = summary(acts).trace
    assert len(t.run) == MAX_RUN + 1 and t.run[-1].check == "end"          # the end is always kept
    assert t.dropped > 0 and t.compact()["run_dropped"] == t.dropped
    assert len(json.dumps(t.compact())) < 8_000          # with ~7 KB of objectives and zone checks, under 16 KB


def soaking(settings, minutes=30):
    return dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, soak_min=minutes))


def test_every_block_is_followed_by_the_soak(settings):
    """Lawn's last 6 min leave 8 of the 14-min block: Verge follows after the gap, then the soak."""
    _, acts = run(soaking(settings), begin({"lawn": 500, "verge": 300}))
    s = summary(acts)
    assert [(p.zone, p.start.strftime("%H:%M:%S"), p.minutes) for p in s.passes] == [
        ("lawn", "00:05:00", 14), ("lawn", "00:49:00", 6), ("verge", "00:55:30", 8), ("verge", "01:34:00", 4)]
    assert s.waits_min == {"soak": 60} and s.stopped is None          # none after the last block
    soak = next(x for x in s.trace.run if x.check == "soak")
    assert soak.outcome == "wait" and soak.inputs == {"until": "2026-12-17T00:49-03:00", "soak_min": 30,
                                                      "soak_factor": 0.0}
    assert soak.text == "waits: resting until 00:49 (set by the minimum, 30)"
    assert "(in a pass, 6 of 14 used; owed 300," in " ".join(x.text for x in s.trace.run)


def test_the_pause_grows_with_the_pass_it_follows(settings):
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, soak_min=10, soak_factor=2.5))
    _, acts = run(s, begin({"lawn": 500}))
    sm = summary(acts)
    assert [(p.start.strftime("%H:%M"), p.minutes) for p in sm.passes] == [("00:05", 14), ("00:54", 6)]
    assert sm.waits_min == {"soak": 35}                                  # 2.5 x 14 beats the 10-min minimum
    assert next(x for x in sm.trace.run if x.check == "soak").text.endswith("(set by 2.5 x the pass, 14)")
    assert s.waits.pause_after(3) == (10, "the minimum, 10")


def test_the_soak_and_the_tank_overlap_rather_than_add(settings):
    _, acts = run(soaking(settings, 20), begin({"lawn": 700}), tank=lambda i: 5000 if i < 14 or i >= 44 else 0,
                  tank_filling=lambda i: 14 <= i < 44)
    s = summary(acts)
    assert [p.start.strftime("%H:%M") for p in s.passes][:2] == ["00:05", "00:49"]   # tank back at 00:49
    assert s.waits_min == {"soak": 20, "tank": 10}                    # soak to 00:39, the tank 10 min more


def test_the_soak_is_an_option_from_0_to_120_minutes():
    from sprink_o_matic.core.model import Waits
    assert Waits().soak_min == 30 and Waits(soak_min=0).soak_min == 0     # an entry without it gets 30
    for bad in (-1, 121):
        assert [p.path for p in F.check({**GENERIC, "waits": {"soak_min": bad}})] == ["waits.soak_min"]


# ---- our own run maximum (F-204's block maximum, D-42) ---------------------------------------

def test_an_unknown_controller_limit_no_longer_holds_the_night(settings):
    """D-42: the controller's limit is information only; an unset or unreadable one changes nothing."""
    _, acts = run(settings, begin({"lawn": 300}), limit=None, minutes=20)
    assert [(i, a.minutes) for i, a in acts if isinstance(a, Open)] == [(0, 12)]
    assert "no_limit" not in summary(run(settings, begin({"lawn": 300}), limit=None)[1]).waits_min


def test_each_pass_is_bounded_by_our_own_maximum_not_the_controllers(settings):
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, block_max_min=10))
    _, acts = run(s, begin({"lawn": 1000}), limit=40)
    assert [a.minutes for a in of(acts, Open)][:3] == [10, 10, 10]
    assert summary(acts).trace.run[0].effect == "lawn time 10, water 250 (set by block_max)"


def test_with_no_shortest_run_no_pass_is_under_a_minute(settings):
    """run_min 0: the 10 L left after a 12-minute pass at 25 L/min is under a minute; that zone is done."""
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, run_min=0))
    _, acts = run(s, begin({"lawn": 310}), minutes=60)
    assert [a.minutes for a in of(acts, Open)] == [12]
    assert [s.check for s in summary(acts).trace.run][-2:] == ["remainder", "end"]      # done, not reopened


# ---- a controller that can't be reached (F-050, D-42) ------------------------------------------
# Waits up to UNREACHABLE_WAIT_MIN, once a night; then, or at a second outage, the night stops.

def down(*spans):
    """`controller_down` by minute: the controller can't be reached in each [start, end) span."""
    return lambda i: ("device_online",) if any(a <= i < b for a, b in spans) else ()


def test_an_unreachable_controller_before_a_run_waits_and_resumes(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((0, 10)))
    s = summary(acts)
    assert s.waits_min == {"unreachable": 10} and s.delivered_l == {"lawn": 300} and s.stopped is None
    assert "the controller is back after 10" in [x.text for x in s.trace.run]
    assert [(i, a.minutes) for i, a in acts if isinstance(a, Open)] == [(10, 12)]


def test_back_on_the_15th_minute_is_in_time(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((0, 14)))
    assert summary(acts).stopped is None and summary(acts).delivered_l == {"lawn": 300}


def test_an_unreachable_controller_for_15_minutes_stops_the_night(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((0, 60)))
    s = summary(acts)
    assert s.stopped == Stop.DEVICE_UNREACHABLE and s.delivered_l == {} and s.waits_min == {"unreachable": 15}
    assert [i for i, a in acts if isinstance(a, Finished)] == [15]


def test_a_second_outage_in_one_night_stops_it(settings):
    """It counts once it has lasted OUTAGE_MIN_MIN; the second one that does stops the night."""
    _, acts = run(settings, begin({"lawn": 700}), controller_down=down((0, 3), (20, 30)))
    s = summary(acts)
    assert s.stopped == Stop.DEVICE_UNREACHABLE and [i for i, a in acts if isinstance(a, Finished)] == [22]


def test_down_14_up_1_down_again_stops_at_the_second(settings):
    _, acts = run(settings, begin({"lawn": 700}), controller_down=down((0, 14), (15, 60)))
    assert summary(acts).stopped == Stop.DEVICE_UNREACHABLE
    assert [i for i, a in acts if isinstance(a, Finished)] == [17]


@pytest.mark.parametrize(("blip", "real"), [((0, 1), (15, 25)), ((0, 2), (16, 26))])
def test_a_blip_doesnt_use_up_the_nights_outage(settings, blip, real):
    """Back within OUTAGE_MIN_MIN: the night waited, but a later real 10-minute outage (after the first
    pass) is still its one, so it waits and resumes."""
    _, acts = run(settings, begin({"lawn": 1000}), controller_down=down(blip, real))
    s = summary(acts)
    assert s.stopped is None and s.delivered_l == {"lawn": pytest.approx(1000)}
    assert s.waits_min["unreachable"] == (blip[1] - blip[0]) + 10


def test_an_outage_at_the_windows_end_ends_the_night_as_usual(settings):
    """A wait never carries a night past its window: it closes as it would have, with no controller stop."""
    _, acts = run(settings, begin({"lawn": 2000}, end=START + 30 * MIN), controller_down=down((20, 60)))
    s = summary(acts)
    assert s.stopped == Stop.WINDOW_CLOSED
    assert [i for i, a in acts if isinstance(a, Finished)] == [30]


def test_an_outage_in_the_last_pass_with_nothing_owed_after_finishes_the_night(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((5, 60)))
    s = summary(acts)
    assert s.stopped is None and s.delivered_l == {"lawn": pytest.approx(300)}
    assert [i for i, a in acts if isinstance(a, Finished)] == [12]


def test_unknown_at_start_up_isnt_an_outage(settings):
    """A restart mid-night leaves the controller's entities unknown for a moment: the night waits, but that
    isn't the night's outage, so a real one later still waits and resumes."""
    _, acts = run(settings, begin({"lawn": 700}), controller_down=down((0, 4), (18, 28)), started_at=START)
    s = summary(acts)
    assert s.stopped is None and s.delivered_l == {"lawn": pytest.approx(700)}
    assert s.waits_min == {"unreachable": 14}


def test_still_down_after_the_start_up_grace_is_an_outage_from_then(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((0, 60)), started_at=START)
    s = summary(acts)
    assert s.stopped == Stop.DEVICE_UNREACHABLE
    assert [i for i, a in acts if isinstance(a, Finished)] == [night.START_GRACE_MIN + 15]
    assert s.trace.run[-1].inputs["since"] == "2026-12-17T00:10-03:00"


def test_unreadable_valve_stuck_or_daily_limit_waits_like_offline(settings):
    _, acts = run(settings, begin({"lawn": 300}),
                  controller_down=lambda i: ("valve_stuck", "daily_cap") if i < 5 else ())
    assert summary(acts).waits_min == {"unreachable": 5} and summary(acts).stopped is None


def test_an_outage_during_a_run_is_the_nights_one_and_the_pass_goes_on(settings):
    """Q-97 (proposed): nothing can be done while it can't be reached; the pass runs its course."""
    device = Device()
    _, acts = run(settings, begin({"lawn": 2000}, Mode.LIVE), Mode.LIVE, device=device,
                  controller_down=down((3, 8), (40, 50)))
    s = summary(acts)
    assert s.passes[0].minutes == 14                                   # not ended early by the outage
    assert s.stopped == Stop.DEVICE_UNREACHABLE                       # the second outage stops it


def test_an_outage_during_a_dry_run_pass_past_15_minutes_books_what_ran(settings):
    _, acts = run(settings, begin({"lawn": 700}), controller_down=down((5, 60)))
    s = summary(acts)
    assert s.stopped == Stop.DEVICE_UNREACHABLE
    assert s.delivered_l == {"lawn": pytest.approx(14 * 25)}         # the pass ended by the clock at 00:19


def test_a_live_pass_cut_by_the_outage_stop_is_asked_to_close(settings):
    _, acts = run(settings, begin({"lawn": 2000}, Mode.LIVE), Mode.LIVE, device=Device(),
                  controller_down=down((2, 60)))
    assert any(isinstance(a, Close) for i, a in acts if i == 17)


def test_a_restart_during_an_outage_keeps_its_start(settings):
    state, _ = run(settings, begin({"lawn": 300}), minutes=10, controller_down=down((0, 60)))
    saved = copy.deepcopy(state)                    # HA down 3 minutes; the controller still away after
    _, acts = run(settings, saved, at=START + 13 * MIN, minutes=20, controller_down=lambda i: ("device_online",),
                  started_at=START + 13 * MIN)        # the start-up grace doesn't touch an outage already running
    assert summary(acts).stopped == Stop.DEVICE_UNREACHABLE
    assert [i for i, a in acts if isinstance(a, Finished)] == [2]     # 15 min after 00:05, not after 00:18


def test_an_unreachable_stop_is_traced_with_what_was_down(settings):
    _, acts = run(settings, begin({"lawn": 300}), controller_down=down((0, 60)))
    end = summary(acts).trace.run[-1]
    assert end.check == "end" and list(end.inputs["controller_down"]) == ["device_online"]
    assert end.inputs["since"] == "2026-12-17T00:05-03:00" and end.inputs["outages"] == 1


@pytest.mark.parametrize("lpm", [0.0, -5.0])
def test_a_flow_of_zero_or_less_drops_the_zone_and_never_divides_by_it(settings, lpm):
    """The core is safe on its own: a Flow of 0 or less, however it got here, is no flow."""
    flows = {**FLOWS, "lawn": Flow(lpm, Source.ESTIMATE)}
    _, acts = run(settings, begin({"lawn": 300}), flows=flows, minutes=5)
    assert of(acts, Open) == [] and summary(acts).trace.run[-2].check == "no_flow"



@pytest.mark.parametrize(("read", "down"), [
    ({}, ()),                                                                  # nothing set: fine
    ({"device_online": (True,), "valve_stuck": (False,), "daily_cap": (False, False)}, ()),
    ({"device_online": (False,)}, ("device_online",)),
    ({"device_online": (None,)}, ("device_online",)),                          # unknown, unavailable, missing
    ({"valve_stuck": (True,)}, ()),                                            # on is a fault, not an outage
    ({"valve_stuck": (None,)}, ("valve_stuck",)),
    ({"daily_cap": (False, None)}, ("daily_cap",)),
    ({"daily_cap": ()}, ()),
    ({"device_online": (None,), "valve_stuck": (None,), "daily_cap": (None,)},
     ("device_online", "valve_stuck", "daily_cap")),
    ({"valve.lawn": (False,), "valve.verge": (True,)}, ()),                    # a zone valve, open or closed
    ({"valve.lawn": (None,)}, ("valve.lawn",)),                                # can't be read (F-224)
])
def test_what_says_the_controller_cant_be_reached(read, down):
    """The rule, from what each set input reads (None = can't be read); unset inputs are left out."""
    assert night.controller_down(read) == down


def test_the_wind_mean_keeps_the_last_ten_minutes():
    samples = [(START + i * MIN, float(i)) for i in range(15)]
    now = START + 14 * MIN
    kept = night.wind_window(samples, now)
    assert [v for _, v in kept] == [5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0]
    assert night.wind_mean(kept) == 9.5
    assert night.wind_mean([]) is None


@pytest.mark.parametrize(("reported", "elapsed", "booked"), [(12.0, 12.4, 12.0), (12.0, 15.0, 15.0),
                                                              (None, 7.5, 7.5), (0.0, 0.0, 0.0)])
def test_a_valve_run_takes_the_controllers_count_unless_it_is_stale(reported, elapsed, booked):
    """The controller's 'last run minutes', unless it is absent or more than 2 minutes off our own count."""
    assert night.run_minutes(reported, elapsed) == booked


def test_the_night_remembers_what_couldnt_be_read(settings):
    """For the alert: every input that was down tonight, in the order first seen."""
    seen = lambda i: ("valve.lawn",) if i < 3 else ("device_online", "valve.lawn") if i < 30 else ()  # noqa: E731
    state, acts = run(settings, begin({"lawn": 300}), controller_down=seen, minutes=40)
    assert summary(acts).stopped == Stop.DEVICE_UNREACHABLE
    assert state.down == ("valve.lawn", "device_online")


def test_a_wind_reading_that_cant_be_read_says_so(settings):
    """F-224: unknown wind counts as windy, and the wait says the reading is missing."""
    state, _ = run(settings, begin({"lawn": 300}), minutes=2, wind=None)
    assert state.reason == "wind"
    assert state.trace.run[-1].text.startswith("waits: wind unknown (no reading counts as windy)")



# ---- the rain flag needs rain measured (F-036, D-35) ----

def test_the_flag_with_no_rain_measured_doesnt_wait_and_the_trace_says_so(settings):
    state, acts = run(settings, begin({"lawn": 300}), raining=True, rain_rate_mmh=0.0, minutes=30)
    assert of(acts, Open) and "rain" not in state.waits_min
    (note,) = [s for s in state.trace.run if s.check == "rain"]          # once, when it began
    assert "ignored" in note.text and note.inputs["rate_mmh"] == 0.0


def test_the_flag_and_rain_measured_wait(settings):
    measured = {"raining": True, "rain_rise": (0.4, 60.0)}
    world = {k: (lambda i, v=v: v if i < 20 else None) for k, v in measured.items()}
    _, acts = run(settings, begin({"lawn": 300}), **world)
    assert summary(acts).waits_min == {"rain": 20}


def test_with_no_rain_flag_set_measured_rain_waits_by_itself(settings):
    """Q-76 (D-60): an install with a gauge and no flag waits for measured rain at the minimum."""
    _, acts = run(settings, begin({"lawn": 300}), raining_set=False, raining=None, rain_rate_mmh=5.0, minutes=30)
    assert not of(acts, Open)
    _, acts = run(settings, begin({"lawn": 300}), raining_set=False, raining=None, rain_rate_mmh=0.1, minutes=30)
    assert of(acts, Open)                               # under the minimum: no wait


def test_the_rain_minimum_is_a_setting(settings):
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, rain_min_mmh=1.0))
    _, acts = run(s, begin({"lawn": 300}), raining=True, rain_rate_mmh=0.5, minutes=30)
    assert of(acts, Open)


def test_rain_never_cuts_a_running_pass(settings):
    _, acts = run(settings, begin({"lawn": 700}, Mode.LIVE), Mode.LIVE, raining=lambda i: 5 <= i < 8,
                  rain_rate_mmh=2.0, minutes=60)
    assert not [a for i, a in acts if 5 <= i < 8 and isinstance(a, Close)]


# ---- rules moved out of the Home Assistant layer ----

def test_needs_names_the_zones_tonight_still_waters_or_owes():
    T = dt.datetime(2026, 12, 17, 0, 5, tzinfo=dt.UTC)
    n = night.NightState(night=T.date(), phase=Phase.WAITING, owed_l={"lawn": 100.0, "verge": 0.0})
    assert night.needs(n) == {"lawn"}
    w = night.Watering("verge", 2, T, 5, 10.0)
    assert night.needs(dataclasses.replace(n, phase=Phase.WATERING, watering=w)) == {"lawn", "verge"}
    assert night.needs(dataclasses.replace(n, phase=Phase.DONE)) == set()
    assert night.needs(night.NightState()) == set()


@pytest.mark.parametrize(("read", "fault"), [(True, True), (False, False), (None, False)])
def test_a_fault_sensor_is_a_fault_only_when_on(read, fault):
    """Unknown isn't a fault: it is an outage, which controller_down counts."""
    assert night.fault(read) is fault
    if read is None:
        assert night.controller_down({"valve_stuck": (read,)}) == ("valve_stuck",)


# ---- blocks (F-204, D-32, D-43, Q-52, Q-61-Q-64) ----

def _blocks(settings, **waits):
    w = {"block_max_min": 15, "zone_gap_s": 30, "soak_min": 30} | waits
    return dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, **w))


def _both(lawn_min, verge_min, lawn_dry=12.0, verge_dry=8.0, **kw):
    verdicts = {"lawn": Verdict("lawn", Why.WATER, deficit=lawn_dry, litres=lawn_min * 25.0),
                "verge": Verdict("verge", Why.WATER, deficit=verge_dry, litres=verge_min * 25.0)}
    return night.begin(START.date(), END, verdicts, Mode.DRY_RUN, **kw)


def _passes(state):
    return [(p.zone, p.minutes, f"{p.start:%H:%M:%S}") for p in state.passes]


def test_the_worked_example_blocks_full_first_a_short_gap_inside_the_long_wait_after(settings):
    """F-204: Lawn owes 25 min, Verge 12, a 15-min block, a 30-s gap, a 30-min soak."""
    state, acts = run(_blocks(settings), _both(25, 12), minutes=120)
    assert _passes(state) == [("lawn", 15, "00:05:00"), ("lawn", 10, "00:50:00"), ("verge", 5, "01:00:30"),
                              ("verge", 7, "01:36:00")]                 # the soak ends 01:35:30; the next minute
    s = summary(acts)
    assert s.stopped is None and not s.short_l


def test_the_gap_is_set_in_seconds_and_zero_chains_at_once(settings):
    state, _ = run(_blocks(settings, zone_gap_s=0), _both(10, 5), minutes=60)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:15:00")]
    state, _ = run(_blocks(settings, zone_gap_s=90), _both(10, 5), minutes=60)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:16:30")]


def test_the_driest_zone_goes_first_and_the_order_is_in_the_trace(settings):
    """Q-52 as proposed: weighted remaining dryness first (every weight 1 until design E)."""
    state, _ = run(_blocks(settings), _both(5, 5, lawn_dry=6.0, verge_dry=9.0), minutes=30)
    assert [p.zone for p in state.passes] == ["verge", "lawn"]
    (step,) = [s for s in state.trace.inputs if s.check == "order"]
    assert list(step.inputs["order"]) == ["verge", "lawn"]
    assert step.text == "zone order tonight, the driest first: verge 9, lawn 6"


def test_a_wait_at_the_zone_change_ends_the_block_and_the_soak_counts_from_the_last_close(settings):
    """Q-64: wind at the gap's end: the block ends there; the soak runs from Lawn's close at 00:15."""
    windy = lambda i: 30.0 if 10 <= i <= 11 else 3.0                      # noqa: E731  00:15-00:16
    state, _ = run(_blocks(settings), _both(10, 5), minutes=90, wind=windy)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:45:00")]
    assert any(s.check == "block" and "ends" in s.text for s in state.trace.run)


def _exposed(settings, *zones, **waits):
    """The zones named wait above 6 km/h of wind or a gust of 15; the others follow the general 12 and 25."""
    s = _blocks(settings, **waits)
    for z in zones:
        s = s.with_zone(z, wind_mean_kmh=6, gust_kmh=15)
    return s


@pytest.mark.parametrize("wind, gust", [(9.0, 8.0), (3.0, 20.0)])
def test_a_zone_over_its_own_wind_limits_lets_the_next_go_first(settings, wind, gust):
    """F-035, D-50: Lawn is the driest, but only Verge may run; Lawn waters once it is calm for it."""
    gets_calm = lambda v: lambda i: v if i < 60 else 3.0                   # noqa: E731  until 01:05
    state, acts = run(_exposed(settings, "lawn"), _both(10, 5), minutes=120, wind=gets_calm(wind), gust=gets_calm(gust))
    assert _passes(state) == [("verge", 5, "00:05:00"), ("lawn", 10, "01:05:00")]
    (over,) = [s for s in state.trace.run if s.check == "wind" and s.outcome == "info"]
    assert over.inputs["waiting"] == ["lawn"] and "lawn" in over.text and "verge goes first" in over.text
    assert not summary(acts).short_l


def test_the_trace_says_once_that_a_zone_waits_for_calm(settings):
    """Not before every run, or a windy night fills the steps kept; again when it is held anew."""
    said = lambda st: [s.inputs["waiting"] for s in st.trace.run                                  # noqa: E731
                       if s.check == "wind" and s.outcome == "info"]
    s = _exposed(settings, "lawn", soak_min=5)
    state, _ = run(s, _both(10, 60), minutes=100, wind=9.0)
    assert [p.zone for p in state.passes] == ["verge"] * 4 and said(state) == [["lawn"]]
    state, _ = run(s, _both(40, 60), minutes=200, wind=lambda i: 3.0 if 30 <= i < 45 else 9.0)
    assert "lawn" in [p.zone for p in state.passes] and said(state) == [["lawn"]] * 2


def test_the_trace_says_it_again_when_the_wind_holds_another_zone_too(settings):
    s = _exposed(settings, "lawn", "verge", soak_min=5)
    s = dataclasses.replace(s, zones=(*s.zones, dataclasses.replace(s.zones[1], key="beds", name="Beds", valve=3,
                                                                    wind_mean_kmh=None, gust_kmh=None)))
    s = s.with_zone("verge", wind_mean_kmh=9)
    owed = {z: Verdict(z, Why.WATER, deficit=12.0, litres=1000.0) for z in ("lawn", "verge", "beds")}
    state, _ = run(s, night.begin(START.date(), END, owed, Mode.DRY_RUN), minutes=60, flows=FLOWS | {
        "beds": FLOWS["verge"]}, wind=lambda i: 7.0 if i < 10 else 11.0)
    assert [st.inputs["waiting"] for st in state.trace.run if st.check == "wind" and st.outcome == "info"] == [
        ["lawn"], ["lawn", "verge"]]


def test_a_zone_that_waited_for_wind_is_tried_again_at_the_zone_change(settings):
    """Calm again while Verge runs: Lawn goes on in the same block, after the gap."""
    state, _ = run(_exposed(settings, "lawn"), _both(10, 5), minutes=60, wind=lambda i: 9.0 if i < 3 else 3.0)
    assert _passes(state) == [("verge", 5, "00:05:00"), ("lawn", 10, "00:10:30")]


def test_a_block_with_only_windy_zones_left_ends_and_the_calm_zone_gets_its_rest_after_the_soak(settings):
    """Verge owes more than a block's 15 min gives it once Lawn is passed over: nobody waits for Lawn."""
    state, acts = run(_exposed(settings, "lawn"), _both(10, 25), wind=9.0)
    assert [(z, m) for z, m, _ in _passes(state)] == [("verge", 15), ("verge", 10)]
    s = summary(acts)
    assert s.stopped == Stop.WINDOW_CLOSED and s.short_l == {"lawn": 250.0}


def test_the_night_waits_for_wind_when_no_owed_zone_may_run_and_names_each_limit(settings):
    s = _exposed(settings, "lawn")
    state, acts = run(s, _both(10, 5), minutes=5, wind=14.0)
    assert state.reason == "wind" and not of(acts, Open)
    assert "lawn 6 and 15" in state.trace.run[-1].text and "verge 12 and 25" in state.trace.run[-1].text
    assert state.trace.run[-1].inputs["limits_kmh"] == {"lawn": [6, 15], "verge": [12.0, 25.0]}
    state, _ = run(s, _both(10, 0), minutes=5, wind=9.0)                  # Verge may run, but is owed nothing
    assert state.reason == "wind" and state.trace.run[-1].inputs["wind_limit_kmh"] == 6


def test_a_zones_own_wind_limits_may_be_higher_and_unknown_wind_stops_every_zone(settings):
    s = settings.with_zone("lawn", wind_mean_kmh=40)                      # its gust limit: the general one
    assert _passes(run(s, begin({"lawn": 300}), minutes=30, wind=30.0)[0])
    assert run(s, begin({"lawn": 300}), minutes=5, wind=30.0, gust=26.0)[0].reason == "wind"
    assert run(s, begin({"lawn": 300}), minutes=5, wind=None)[0].reason == "wind"


def test_a_forced_night_heeds_no_zones_wind_limits(settings):
    state = dataclasses.replace(_both(10, 5), force="force")
    state, _ = run(_exposed(settings, "lawn"), state, minutes=30, wind=50.0)
    assert [p.zone for p in state.passes] == ["lawn", "verge"]


def test_a_tail_too_short_ends_the_block_early(settings):
    """Q-62: Lawn's 13 min leave 2 of the block, under the 3-min run: Verge opens the next block."""
    state, _ = run(_blocks(settings), _both(13, 6), minutes=90)
    assert _passes(state) == [("lawn", 13, "00:05:00"), ("verge", 6, "00:48:00")]


def test_a_refilling_tank_waits_for_the_whole_block(settings):
    """Q-63: while the tank refills, a block starts only when all its runs fit (here 10 + 5 min = 375 L)."""
    tank = lambda i: 300.0 if i < 20 else 5000.0                          # noqa: E731
    state, _ = run(_blocks(settings), _both(10, 5), minutes=90, tank=tank, tank_filling=True)
    assert _passes(state)[0] == ("lawn", 10, "00:25:00")
    assert state.passes[1].zone == "verge" and state.passes[1].start == START + 30 * MIN + dt.timedelta(seconds=30)


def test_the_tank_that_cant_hold_the_next_zone_ends_the_block(settings):
    """At the zone change the next run must fit; if not, the block ends and the soak comes first."""
    tank = lambda i: 5000.0 if i < 5 else 100.0 if i < 60 else 5000.0     # noqa: E731
    state, _ = run(_blocks(settings), _both(10, 5), minutes=120, tank=tank, tank_filling=lambda i: 5 <= i < 60)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "01:05:00")]
    assert any(s.check == "block" and "tank" in s.text for s in state.trace.run)


def test_the_soak_after_a_block_counts_its_watering_minutes(settings):
    """Q-60: the soak factor applies to the block's minutes (10 + 5), not to the last run's 5."""
    state, _ = run(_blocks(settings, soak_min=0, soak_factor=2), _both(10, 5), minutes=30)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:15:30")]
    assert state.soak_until == START + 45 * MIN + dt.timedelta(seconds=30)
    assert state.soak_by == "2 x the pass, 15"


def test_a_restart_in_the_gap_goes_on_where_it_was(settings):
    """The gap is stored: a restart mid-gap opens the next zone when it ends, no soak."""
    from sprink_o_matic.core import codec
    s = _blocks(settings, zone_gap_s=90)
    state, _ = run(s, _both(10, 5), minutes=11)                             # 00:05-00:15: Lawn closed
    assert state.gap_until == START + 11 * MIN + dt.timedelta(seconds=30)
    state = codec.load(night.NightState, json.loads(json.dumps(codec.dump(state))))
    state, _ = run(s, state, minutes=30, at=START + 11 * MIN)
    assert _passes(state)[1] == ("verge", 5, "00:16:30")


def test_a_gap_step_only_opens_the_next_zone(settings):
    """gap_end, between the minute's ticks, changes nothing unless it opens the next zone."""
    s = _blocks(settings, zone_gap_s=90)
    state, _ = run(s, _both(10, 5), minutes=11)
    at = state.gap_until
    snap = Snapshot(now=at, tank_available_l=5000.0, wind_mean_kmh=30.0, gust_kmh=40.0)
    assert night.gap_end(state, snap, s, Mode.DRY_RUN, FLOWS) == (state, [])          # windy: left to the tick
    early = dataclasses.replace(snap, now=at - dt.timedelta(seconds=1), wind_mean_kmh=3.0, gust_kmh=8.0)
    assert night.gap_end(state, early, s, Mode.DRY_RUN, FLOWS) == (state, [])
    calm = dataclasses.replace(snap, wind_mean_kmh=3.0, gust_kmh=8.0)
    opened, acts = night.gap_end(state, calm, s, Mode.DRY_RUN, FLOWS)
    assert opened.watering.zone == "verge" and opened.watering.start == at and any(isinstance(a, Open) for a in acts)


def test_live_waits_for_the_close_report_before_the_gap(settings):
    """Q-66 as proposed: in Live the gap starts when our valve reports closed (here at the tick after the
    controller closed it), and the next zone opens 30 s later."""
    verdicts = {"lawn": Verdict("lawn", Why.WATER, deficit=9, litres=250.0),
                "verge": Verdict("verge", Why.WATER, deficit=8, litres=125.0)}
    state, acts = run(_blocks(settings), night.begin(START.date(), END, verdicts, Mode.LIVE), mode=Mode.LIVE,
                      minutes=60)
    opens = [a.zone for _, a in acts if isinstance(a, Open)]
    assert opens == ["lawn", "verge"]
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:15:30")]


def test_a_remainder_that_floors_under_a_run_is_dropped_not_left_owed(settings):
    """2.5-min runs: 2.7 min owed is whole-minute 2, under a run: dropped like any remainder, and the
    other zone still waters (not 'no time')."""
    s = _blocks(settings, run_min=2.5)
    flows = {"lawn": Flow(10.0, Source.METER), "verge": Flow(10.0, Source.METER)}
    verdicts = {"lawn": Verdict("lawn", Why.WATER, deficit=9, litres=27.0),
                "verge": Verdict("verge", Why.WATER, deficit=8, litres=100.0)}
    state, acts = run(s, night.begin(START.date(), END, verdicts, Mode.DRY_RUN), minutes=30, flows=flows)
    assert _passes(state) == [("verge", 10, "00:05:00")]
    assert summary(acts).stopped is None


def test_a_zone_the_tank_cut_short_ends_the_block_at_once(settings):
    """Lawn's run is cut by the tank and Lawn still owes: its minutes come next (they stay together), and
    it can't run twice in a block, so the block ends at the close: no gap, the soak from then; Verge
    doesn't jump ahead of it."""
    tank = lambda i: 130.0 if i < 1 else 5000.0                           # noqa: E731
    state, _ = run(_blocks(settings), _both(10, 5), minutes=120, tank=tank)
    assert _passes(state)[:2] == [("lawn", 5, "00:05:00"), ("lawn", 5, "00:40:00")]
    assert not any(s.check == "block" for s in state.trace.run)


def test_a_rounding_remainder_doesnt_stop_the_block_going_on(settings):
    """Lawn owes 10.4 min: it runs 10 and leaves 10 L, under a run (dropped): Verge follows after the gap."""
    verdicts = {"lawn": Verdict("lawn", Why.WATER, deficit=9, litres=260.0),
                "verge": Verdict("verge", Why.WATER, deficit=8, litres=125.0)}
    state, _ = run(_blocks(settings), night.begin(START.date(), END, verdicts, Mode.DRY_RUN), minutes=60)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:15:30")]


def test_a_night_stored_by_the_release_before_blocks_goes_on_after_the_update(settings):
    """Updated mid-watering: the stored night has none of the block's fields. It loads (the store isn't
    strict), the zone's run ends as it was, the block counts that run, and the next zone follows the gap;
    the order is the settings' (none was stored)."""
    from sprink_o_matic.core import codec
    s = _blocks(settings)
    state, _ = run(s, _both(10, 5, lawn_dry=1.0, verge_dry=9.0), minutes=3)          # Verge is the driest
    old = codec.dump(state)
    for k in ("order", "block_min", "block_zones", "gap_until", "last_close", "watering_pause"):
        old.pop(k)
    state = codec.load(night.NightState, json.loads(json.dumps(old)), strict=False)
    assert state.order == () and state.watering is not None
    state, _ = run(s, state, minutes=60, at=START + 3 * MIN)
    assert [z for z, _, _ in _passes(state)][:2] == ["verge", "lawn"]
    assert _passes(state)[1][2] == "00:10:30"                    # Verge ran 00:05–00:10, the gap, then Lawn


def test_rain_measured_during_a_zone_gap_ends_the_block(settings):
    """Rain is read on every minute step of a gap, not only at its end: flag on from 00:16, 2 mm/h measured
    00:16-00:23, inside Lawn's 10-min gap. Verge doesn't open at the gap's end (00:25) as if the flag were
    spray: the block ends for the rain, and Verge waits out the 15-min hold from the last measured minute."""
    s = _blocks(settings, zone_gap_s=600, soak_min=0)
    state, _ = run(s, _both(10, 5), minutes=60, raining=lambda i: 11 <= i <= 40,
                   rain_rate_mmh=lambda i: 2.0 if 11 <= i <= 18 else 0.0)
    assert _passes(state) == [("lawn", 10, "00:05:00"), ("verge", 5, "00:38:00")]
    assert any(s.check == "block" and "rain" in s.text for s in state.trace.run)
    ignored = [s.at for s in state.trace.run if s.check == "rain" and "ignored" in s.text]
    assert ignored == [START + 33 * MIN]                 # spray only once the hold is over (flag on to 00:45)


def _zones(settings, n):
    """`n` zones z1..zn, made up from Lawn."""
    lawn = settings.zones[0]
    return dataclasses.replace(settings, zones=tuple(
        dataclasses.replace(lawn, key=f"z{i}", name=f"Z{i}", valve=i) for i in range(1, n + 1)))


def _plan_and_night(settings, owed, dry, flows):
    """The runs as the night's plan lays them out at its start, and the runs the night then makes."""
    verdicts = {k: Verdict(k, Why.WATER, deficit=dry[k], litres=v) for k, v in owed.items()}
    state = night.begin(START.date(), END, verdicts, Mode.DRY_RUN)
    w = settings.waits
    plan = [(r.zone, r.minutes) for b in blocks.lay([(k, owed[k], flows[k].lpm) for k in state.order],
                                                    w.block_max_min, w.run_min) for r in b]
    state, acts = run(settings, state, flows=flows)
    return plan, [(p.zone, p.minutes) for p in state.passes], summary(acts)


def test_a_remainder_under_a_run_in_whole_minutes_doesnt_end_the_block(settings):
    """A run minimum of 2.5 min: Z2's 2.7 min can only be run as 2, under it, so the night drops it, and the
    plan does too: Z3 follows Z1 in the same block (it isn't pushed to the next one)."""
    s = _blocks(_zones(settings, 3), run_min=2.5, block_max_min=14)
    flows = {k: Flow(25.0, Source.METER) for k in ("z1", "z2", "z3")}
    plan, ran, _ = _plan_and_night(s, {"z1": 250.0, "z2": 67.5, "z3": 250.0}, {"z1": 9, "z2": 8, "z3": 7}, flows)
    assert plan == ran == [("z1", 10), ("z3", 4), ("z3", 6)]


def test_the_plan_and_the_night_make_the_same_runs_in_random_nights(settings):
    """1-4 zones, flows of 7-32 L/min, run minimums whole and not, any block maximum, gap and soak, a tank
    that never stops it: whenever the night ends with nothing owed, it made the runs the plan laid out."""
    rnd, compared = random.Random(204), 0
    for _ in range(1500):
        run_min = rnd.choice([0, 1, 2, 3, 5, 2.5, 3.2, 4.7])
        n = rnd.randint(1, 4)
        s = _blocks(_zones(settings, n), run_min=run_min, zone_gap_s=rnd.choice([0, 30, 90, 600]),
                    soak_min=rnd.choice([0, 5]), block_max_min=rnd.choice([math.ceil(run_min) or 1, 7, 10, 14,
                                                                             14.5, 20, 30]))
        keys = [z.key for z in s.zones]
        flows = {k: Flow(round(rnd.uniform(7.3, 31.7), 1), Source.METER) for k in keys}
        short = max(run_min, 1.0)                # some zones owe just over a run minimum that isn't whole
        owed = {k: round((rnd.uniform(short, math.ceil(short)) if rnd.random() < 0.3 else rnd.uniform(0.5, 40))
                         * flows[k].lpm, 1) for k in keys}
        plan, ran, done = _plan_and_night(s, owed, {k: rnd.uniform(1, 20) for k in keys}, flows)
        if done.stopped is None:                 # a night the window cut short made fewer runs
            compared += 1
            assert plan == ran, (run_min, s.waits.block_max_min, owed, flows)
    assert compared > 1000


class CappedDevice(Device):
    """A controller whose own per-run limit is lower than ours: it closes every run after `cap` minutes."""

    def __init__(self, cap):
        super().__init__()
        self.cap = cap

    def apply(self, actions, now):
        super().apply(actions, now)
        for a in actions:
            if isinstance(a, Open) and not a.dry_run:
                self.until[a.valve] = now + min(a.minutes, self.cap) * MIN


def test_a_run_the_controller_ends_early_is_booked_shown_and_the_block_goes_on(settings):
    """Q-96 (D-60): the minutes it was open are booked, the trace and the logbook say so, an alert shows (the
    night keeps it until the next begins), and the block goes on with the next zone after the gap."""
    state, acts = run(settings, begin({"lawn": 350, "verge": 350}, Mode.LIVE), Mode.LIVE, device=CappedDevice(5),
                      minutes=120)
    opens = of(acts, Open)
    assert [(o.zone, o.minutes) for o in opens[:2]] == [("lawn", 14), ("verge", 9)]   # the block's 9 min left
    assert state.ended_early[0] == ("lawn", 5.0, 14)
    lawn = state.passes[0]
    assert (lawn.zone, lawn.minutes, lawn.litres) == ("lawn", 5.0, 125.0)       # booked as open: 5 min
    assert opens[1].zone == "verge"                     # the next zone, same block, after the gap
    assert ("lawn", 9) in [(o.zone, o.minutes) for o in opens[2:]]   # its rest in a later block
    assert any("closed before its end: open 5 of 14 min" in render(a.message) for a in of(acts, Log))
    assert "ended_early" in json.dumps(state.trace.compact())


def test_a_run_closed_on_time_is_not_early(settings):
    state, _ = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, minutes=60)
    assert state.ended_early == () and state.passes


class LateDevice(Device):
    """Closes every run `early` before its end (seconds; negative: after)."""

    def __init__(self, early_s):
        super().__init__()
        self.early_s = early_s

    def apply(self, actions, now):
        super().apply(actions, now)
        for a in actions:
            if isinstance(a, Open) and not a.dry_run:
                self.until[a.valve] = now + a.minutes * MIN - dt.timedelta(seconds=self.early_s)


@pytest.mark.parametrize(("early_s", "flagged"), [(0, False), (30, False), (59, False), (61, False), (120, True)])
def test_a_close_is_early_only_more_than_a_minute_before_its_end(settings, early_s, flagged):
    """EARLY_MARGIN: the night steps on the minute, so a close up to a minute before the end is seen at the
    end's own step (not early); 61 s before is seen a step earlier, at exactly a minute before (not more); 2
    minutes before is early."""
    state, _ = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, device=LateDevice(early_s), minutes=60)
    assert bool(state.ended_early) is flagged


def test_a_pause_entity_closing_the_valve_itself_is_not_early(settings):
    """A pause entity may close the valve itself in the same minute the night sees it on: that close is the
    pause's (F-037), not the controller's limit."""
    class Paused(Device):
        def apply(self, actions, now):
            super().apply(actions, now)
            if now >= START + 5 * MIN:
                self.until.clear()
    state, _ = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, device=Paused(), minutes=8,
                   pause_on=lambda i: i >= 6)
    assert state.ended_early == ()


def test_a_valve_unread_just_after_a_restart_is_not_an_early_close(settings):
    """In the first minutes after Home Assistant starts, a valve may not be read yet: missing from the open
    valves then is not the controller ending the run early."""
    state, _ = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, minutes=3)
    assert state.watering is not None and state.watering.seen_open
    later = START + 3 * MIN
    snap = Snapshot(now=later, tank_available_l=5000.0, open_valves=frozenset(), wind_mean_kmh=3.0, gust_kmh=8.0,
                    started_at=later - MIN)
    after, _ = night.step(state, snap, settings, Mode.LIVE, FLOWS)
    assert after.ended_early == ()
    snap = dataclasses.replace(snap, started_at=None)
    after, _ = night.step(state, snap, settings, Mode.LIVE, FLOWS)
    assert after.ended_early == () and after.watering is not None       # long after a start: once may be a report off
    back, _ = night.step(after, dataclasses.replace(snap, now=later + MIN, open_valves=frozenset({1})), settings,
                         Mode.LIVE, FLOWS)
    assert back.watering == state.watering                              # for a moment: the pass goes on
    after, _ = night.step(after, dataclasses.replace(snap, now=later + MIN), settings, Mode.LIVE, FLOWS)
    assert after.ended_early == (("lawn", 3.0, 14),)                    # twice: early, and closed at the first


def test_a_pass_a_pause_ends_ended_when_its_valve_first_read_off(settings):
    state, _ = run(settings, begin({"lawn": 350}, Mode.LIVE), Mode.LIVE, minutes=3)
    snap = Snapshot(now=START + 3 * MIN, tank_available_l=5000.0, open_valves=frozenset(), wind_mean_kmh=3.0,
                    gust_kmh=8.0)
    state, _ = night.step(state, snap, settings, Mode.LIVE, FLOWS)
    snap = dataclasses.replace(snap, now=START + 4 * MIN, pause_on=True)
    state, _ = night.step(state, snap, settings, Mode.LIVE, FLOWS)
    assert state.ended_early == () and state.passes[0].minutes == 3 and state.last_close == START + 3 * MIN


# ---- the tank as the last run leaves it ---------------------------------------------------------------------

@pytest.mark.parametrize("waits", [{"soak_min": 0}, {"soak_min": 0, "zone_gap_s": 0}, {"soak_min": 30}])
def test_a_paper_night_never_draws_the_tank_under_its_reserve(settings, waits):
    """The next run may open in the step that ends the last, or at the gap's end half a minute on: either way it is
    sized from the tank with the last one drawn."""
    from sprink_o_matic.core import state as S
    from sprink_o_matic.core import tank as T
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, block_max_min=20, **waits),
                            tank=dataclasses.replace(settings.tank, house_lph=0, reserve_l=1200))
    at = dt.datetime(2026, 12, 5, 0, 5, tzinfo=dt.UTC)
    owed = {"lawn": 650.0, "verge": 900.0}
    summary, _ = S.simulate(s, {k: Verdict(k, Why.WATER, 9.0, 9.0, litres=v) for k, v in owed.items()}, start=at,
                            end=at + dt.timedelta(hours=5), tank=T.full(T.Tank(), at, s.tank),
                            flows=FLOWS)
    assert sum(p.litres for p in summary.passes) == 800, summary.passes


def test_a_block_whose_other_zones_were_watered_by_someone_else_in_the_gap_just_ends(settings):
    """F-213: Verge's water came from outside during the gap; only Lawn, already in the block, is still owed."""
    s = _blocks(settings, block_max_min=10)
    state, _ = run(s, _both(20, 5), minutes=8)
    state = dataclasses.replace(state, watering=None, gap_until=START + 10 * MIN, block_min=5.0, block_zones=("lawn",),
                                last_close=START + 9 * MIN, phase=Phase.WAITING, reason="",
                                owed_l={"lawn": 250.0, "verge": 0.0})
    state, acts = run(s, state, minutes=1, at=START + 11 * MIN)
    assert state.gap_until is None and state.block_zones == () and not of(acts, Open)


def test_a_pass_closed_by_the_watch_is_booked_by_the_next_step(settings):
    """F-236: only a real pass, and once: the retries go on from the first ask."""
    now = START + dt.timedelta(minutes=3)
    w = night.Watering("lawn", 1, START, 10, 25.0)
    real = dataclasses.replace(begin({"lawn": 500}, Mode.LIVE), watering=w)
    closing = night.closing(real, now)
    assert closing.watering.closing and closing.watering.closing_since == closing.watering.close_sent == now
    again = night.closing(closing, now + night.CLOSE_RETRY).watering
    assert again.closing_since == now and again.close_sent == now + night.CLOSE_RETRY
    for other in (dataclasses.replace(real, dry_run=True), dataclasses.replace(real, watering=None)):
        assert night.closing(other, now) is other


def test_the_soak_never_holds_a_night_up():
    """One rule for what held a short night: the zones' rows, Home's last days and budget versus need all use it."""
    assert night.held_min({"soak": 78, "wind": 25, "of_an_older_release": 3}) == {"wind": 25, "of_an_older_release": 3}
    assert night.HOLDS == set(night.Wait) - {night.Wait.SOAK}


def test_a_zone_left_short_blames_the_wind_not_the_longer_rests(settings):
    """The rests between passes are part of the watering, however long: a wait held it."""
    s = night.Summary(dt.date(2027, 1, 1), {}, {}, {"lawn": 900.0}, {"lawn": 600.0}, {"soak": 78, "wind": 25}, None,
                      dry_run=False, estimated=False)
    assert report.zone_rows(settings, s)["lawn"]["limited_by"] == "wind"
