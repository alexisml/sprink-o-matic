"""Whole nights through night.step(), minute by minute, against a fake device.

Plan tests covered here: T7 (decide, on paper), T9 (restart mid-watering),
T10 (tank short), T11 (no water: the night ends short), T12 (delays),
T13 (pause while on), T14 (doesn't fit).
"""
import copy
import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import night, report
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Book, Close, Finished, Log, Open, Phase, Snapshot, Stop
from sprink_o_matic.core.planner import Verdict, Why
from sprink_o_matic.core.trace import MAX_RUN
from sprink_o_matic.core.water import Flow, Source

TZ = dt.timezone(dt.timedelta(hours=-3))
START = dt.datetime(2026, 12, 17, 0, 5, tzinfo=TZ)
END = dt.datetime(2026, 12, 17, 5, 16, tzinfo=TZ)
MIN = dt.timedelta(minutes=1)
FLOWS = {"lawn": Flow(25.0, Source.ZONE_METER), "verge": Flow(25.0, Source.ZONE_METER)}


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
    assert render(of(acts, Log)[0].message) == "would open Lawn (zone 1) 14 min, about 350 L"
    assert render(of(acts, Log)[-1].message) == "Lawn: 15 L left, less than a minimum run"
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
                            "short_l": 0}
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


def test_zones_in_order(settings):
    _, acts = run(settings, begin({"verge": 400, "lawn": 400}))
    assert [a.zone for a in of(acts, Open)] == ["lawn", "verge"]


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
    _, acts = run(settings, begin({"lawn": 350}), flows=flows)
    assert render(of(acts, Log)[0].message) == "would open Lawn (zone 1) 14 min, about 350 L (estimated)"
    assert of(acts, Book)[0].estimated and summary(acts).estimated


def test_a_stop_is_logged_in_words(settings):
    _, acts = run(settings, begin({"lawn": 700}), at=END - 4 * MIN, minutes=10)
    assert render(of(acts, Log)[0].message) == "night stopped: no time left before sunrise"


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
        ("00:05", "pass", "run", "lawn 14 min, 350 L (set by block_max)"),
        ("00:19", "wind", "wait", ""),                                   # one step per stretch, not per minute
        ("00:45", "tank", "wait", ""),
        ("01:15", "pass", "run", "lawn 14 min, 350 L (set by block_max)"),
        ("01:29", "pass", "run", "lawn 12 min, 300 L (set by owed)"),
        ("01:41", "end", "pass", "done")]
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


def test_every_pass_of_any_zone_is_followed_by_the_soak(settings):
    _, acts = run(soaking(settings), begin({"lawn": 500, "verge": 300}))
    s = summary(acts)
    assert [(p.zone, p.start.strftime("%H:%M"), p.minutes) for p in s.passes] == [
        ("lawn", "00:05", 14), ("lawn", "00:49", 6), ("verge", "01:25", 12)]
    assert s.waits_min == {"soak": 60} and s.stopped is None          # none after the last pass
    soak = next(x for x in s.trace.run if x.check == "soak")
    assert soak.outcome == "wait" and soak.inputs == {"until": "2026-12-17T00:49-03:00", "soak_min": 30,
                                                      "soak_factor": 0.0}
    assert soak.text == "waits: soaking in until 00:49 (set by the 30-min minimum)"


def test_the_pause_grows_with_the_pass_it_follows(settings):
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, soak_min=10, soak_factor=2.5))
    _, acts = run(s, begin({"lawn": 500}))
    sm = summary(acts)
    assert [(p.start.strftime("%H:%M"), p.minutes) for p in sm.passes] == [("00:05", 14), ("00:54", 6)]
    assert sm.waits_min == {"soak": 35}                                  # 2.5 x 14 beats the 10-min minimum
    assert next(x for x in sm.trace.run if x.check == "soak").text.endswith("(set by 2.5 x the 14-min pass)")
    assert s.waits.pause_after(3) == (10, "the 10-min minimum")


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
        with pytest.raises(ValueError, match="soak_min"):
            Waits(soak_min=bad)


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
    assert summary(acts).trace.run[0].effect == "lawn 10 min, 250 L (set by block_max)"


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


def test_with_no_rain_flag_set_measured_rain_doesnt_wait(settings):
    """Q-76 open: an install with a gauge and no flag has no rain wait, as before."""
    _, acts = run(settings, begin({"lawn": 300}), raining_set=False, raining=None, rain_rate_mmh=5.0, minutes=30)
    assert of(acts, Open) and "rain" not in summary(acts).waits_min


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
