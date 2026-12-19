"""Live's safety paths in the night engine (F-082, F-211, D-53, D-54): another valve during our pass or in the
gap stops the night; a valve that doesn't report closed is asked again every CLOSE_RETRY for CLOSE_RETRY_FOR,
then the night stops; a valve without its own timer is closed by us at the pass's end. Dry run is unchanged."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import codec, night
from sprink_o_matic.core.model import Mode
from sprink_o_matic.core.night import Close, Finished, Open, Phase, Snapshot, Stop
from sprink_o_matic.core.planner import Verdict, Why

from tests.core.test_night import END, FLOWS, MIN, START, of, summary

SEC = dt.timedelta(seconds=1)


class Controller:
    """Valves 1 (lawn) and 2 (verge). Each opens for the minutes asked and its own timer closes it;
    `stuck` valves ignore Close and their timer; `deaf` ones ignore Open; `others(t)` are valves this night
    didn't open (someone else watering)."""

    def __init__(self, stuck=(), deaf=(), others=lambda t: frozenset(), timer=True):
        self.until: dict[int, dt.datetime] = {}
        self.stuck, self.deaf, self.others, self.timer = set(stuck), set(deaf), others, timer
        self.closes: list[tuple[int, dt.datetime]] = []

    def apply(self, actions, now):
        for a in actions:
            if isinstance(a, Open) and not a.dry_run and a.valve not in self.deaf:
                self.until[a.valve] = (now + a.minutes * MIN) if self.timer and a.valve not in self.stuck \
                    else dt.datetime.max.replace(tzinfo=dt.UTC)
            elif isinstance(a, Close):
                self.closes.append((a.valve, now))
                if a.valve not in self.stuck:
                    self.until.pop(a.valve, None)

    def valves(self, now):
        self.until = {v: t for v, t in self.until.items() if now < t}
        return frozenset(self.until) | self.others(now)


def drive(settings, owed, mode=Mode.LIVE, minutes=120, ctl=None, timed=None):
    """Every minute, and at each instant the night asks to be woken (a gap's end, a close to send)."""
    ctl = ctl or Controller()
    verdicts = {k: Verdict(k, Why.WATER, litres=v) for k, v in owed.items()}
    for k in ("lawn", "verge"):
        verdicts.setdefault(k, Verdict(k, Why.NOT_DUE, deficit=6, due_mm=10))
    state, actions, now, last = night.begin(START.date(), END, verdicts, mode), [], START, START + minutes * MIN

    def snap(t):
        return Snapshot(now=t, tank_available_l=5000.0, open_valves=ctl.valves(t), wind_mean_kmh=3.0,
                        gust_kmh=8.0, timed_valves=timed)

    while now < last and state.phase is not Phase.DONE:
        state, acts = night.step(state, snap(now), settings, mode, FLOWS)
        ctl.apply(acts, now)
        actions += [(now, a) for a in acts]
        nxt = now + MIN
        while (at := night.wake_at(state)) is not None and now < at < nxt and state.phase is not Phase.DONE:
            state, acts = night.wake(state, snap(at), settings, mode, FLOWS)
            ctl.apply(acts, at)
            actions += [(at, a) for a in acts]
            now = at
        now = nxt.replace(second=0) if nxt.second else nxt
    return state, actions, ctl


def test_another_valve_during_our_pass_closes_ours_and_stops(settings):
    """F-211: someone opens valve 5 three minutes into our pass: ours is closed, the night stops and says
    why; nothing else opens."""
    ctl = Controller(others=lambda t: frozenset({5}) if t >= START + 3 * MIN else frozenset())
    state, acts, _ = drive(settings, {"lawn": 300}, ctl=ctl)
    assert summary([(0, a) for _, a in acts]).stopped == Stop.ANOTHER_VALVE
    assert [type(a).__name__ for _, a in acts if isinstance(a, (Open, Close))] == ["Open", "Close"]
    assert state.phase is Phase.DONE and state.watering is None


def one_block(settings):
    """Lawn's 12 minutes and Verge's 3 share one 15-minute block, the default 30-second gap between them."""
    return dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, block_max_min=15.0))


def test_another_valve_in_the_gap_stops_the_night(settings):
    """D-53 (Q-65): Lawn's run ends, and in the 30-second gap before Verge someone opens valve 5: the night
    stops (nothing of ours is open), and Verge never opens."""
    settings, gap_from = one_block(settings), START + 12 * MIN

    ctl = Controller(others=lambda t: frozenset({5}) if t > gap_from + 5 * SEC else frozenset())
    state, acts, _ = drive(settings, {"lawn": 300, "verge": 75}, ctl=ctl)
    assert state.passes[0].minutes == 12 and state.phase is Phase.DONE
    assert [a.zone for _, a in acts if isinstance(a, Open)] == ["lawn"]
    assert not [a for _, a in acts if isinstance(a, Close)]                  # nothing of ours was open
    (f,) = [a for _, a in acts if isinstance(a, Finished)]
    assert f.summary.stopped == Stop.ANOTHER_VALVE


def test_in_dry_run_another_valve_only_waits(settings):
    """Dry run is unchanged (F-211): a valve open that the night didn't open is the busy wait."""
    ctl = Controller(others=lambda t: frozenset({5}) if START + 3 * MIN <= t < START + 40 * MIN else frozenset())
    state, acts, _ = drive(settings, {"lawn": 300, "verge": 75}, mode=Mode.DRY_RUN, ctl=ctl)
    (f,) = [a for _, a in acts if isinstance(a, Finished)]
    assert f.summary.stopped is None and f.summary.waits_min.get("busy", 0) > 0


def test_a_valve_that_never_reports_closed_is_asked_again_then_the_night_stops(settings):
    """D-54 (Q-66): the lawn's valve ignores its timer and Close. Two minutes past its end (its controller has
    a timer) it is switched off, then again every 30 seconds for 2 minutes; still open, the night stops with
    its reason and opens nothing more."""
    state, acts, ctl = drive(settings, {"lawn": 300, "verge": 75}, ctl=Controller(stuck={1}))
    end = START + 12 * MIN
    first = end + night.CLOSE_GRACE
    assert [t for v, t in ctl.closes if v == 1] == [first + i * night.CLOSE_RETRY for i in range(5)]
    (f,) = [a for _, a in acts if isinstance(a, Finished)]
    assert f.summary.stopped == Stop.VALVE_DID_NOT_CLOSE
    assert [a.zone for _, a in acts if isinstance(a, Open)] == ["lawn"]
    assert state.phase is Phase.DONE


def test_a_valve_that_closes_on_the_second_ask_lets_the_night_go_on(settings):
    class Late(Controller):
        def apply(self, actions, now):
            super().apply(actions, now)
            if sum(1 for v, _ in self.closes if v == 1) >= 2:
                self.stuck.discard(1)
                self.until.pop(1, None)

    state, acts, ctl = drive(settings, {"lawn": 300, "verge": 75}, ctl=Late(stuck={1}))
    (f,) = [a for _, a in acts if isinstance(a, Finished)]
    assert f.summary.stopped is None and [a.zone for _, a in acts if isinstance(a, Open)] == ["lawn", "verge"]
    assert sum(1 for v, _ in ctl.closes if v == 1) == 2


def test_a_valve_without_its_own_timer_is_closed_by_us_at_its_end(settings):
    """A zone with no run-time number (`timed_valves` without it): the pass is switched off at its end,
    not two minutes later."""
    state, acts, ctl = drive(settings, {"lawn": 300}, ctl=Controller(timer=False), timed=frozenset())
    assert [t for v, t in ctl.closes if v == 1][0] == START + 12 * MIN
    (f,) = [a for _, a in acts if isinstance(a, Finished)]
    assert f.summary.stopped is None and f.summary.delivered_l == {"lawn": pytest.approx(300)}


def test_a_night_closing_its_valve_survives_a_restart(settings):
    """A night stored while asking a valve to close (an older build stored no close times) goes on asking
    after a restart, and still stops 2 minutes after the first ask it knows of."""
    state, _, _ = drive(settings, {"lawn": 300}, ctl=Controller(stuck={1}), minutes=15)
    assert state.watering and state.watering.closing
    data = codec.dump(state)
    data["watering"].pop("closing_since")
    data["watering"].pop("close_sent")
    back = codec.load(night.NightState, data, strict=False)
    at = START + 20 * MIN
    snap = Snapshot(now=at, tank_available_l=5000.0, open_valves=frozenset({1}), wind_mean_kmh=3.0, gust_kmh=8.0)
    again, acts = night.step(back, snap, settings, Mode.LIVE, FLOWS)
    assert of([(0, a) for a in acts], Close) and again.watering.closing_since == at
    later = dataclasses.replace(snap, now=at + night.CLOSE_RETRY_FOR)
    done, acts = night.step(again, later, settings, Mode.LIVE, FLOWS)
    assert done.phase is Phase.DONE and done.stopped == Stop.VALVE_DID_NOT_CLOSE


def test_a_close_is_not_sent_again_sooner_than_its_interval(settings):
    """D-54: between two asks, a step (the minute's, or any other) sends nothing more."""
    first = START + 12 * MIN + night.CLOSE_GRACE
    state, acts, ctl = drive(settings, {"lawn": 300}, ctl=Controller(stuck={1}), minutes=15)
    w = state.watering
    assert w is not None and w.closing and w.close_sent is not None and w.close_sent >= first
    snap = Snapshot(now=w.close_sent + night.CLOSE_RETRY / 3, tank_available_l=5000.0, open_valves=frozenset({1}),
                    wind_mean_kmh=3.0, gust_kmh=8.0)
    again, more = night.step(state, snap, settings, Mode.LIVE, FLOWS)
    assert more == [] and again.watering == w


def test_a_pass_ending_between_minutes_is_closed_at_its_end_not_the_next_minute(settings):
    """The pass-end wake (`wake_at` returns the pass's end in Live): the second zone of a block opens at the
    gap's end, between the minute's steps, so its end is too; without a run-time number (Verge: valve 2 isn't
    timed) it is switched off then, not up to a minute late."""
    ctl = Controller()
    apply = ctl.apply

    def lawn_timed_only(actions, now):                  # valve 2 has no timer of its own: it runs until closed
        apply(actions, now)
        if 2 in ctl.until and any(isinstance(a, Open) and a.valve == 2 for a in actions):
            ctl.until[2] = dt.datetime.max.replace(tzinfo=dt.UTC)
    ctl.apply = lawn_timed_only
    state, acts, ctl = drive(one_block(settings), {"lawn": 300, "verge": 75}, ctl=ctl, timed=frozenset({1}))
    mid = [(t, a) for t, a in acts if isinstance(a, Open) and t.second != 0]
    assert mid, "no pass opened between minute steps"
    t0, o = mid[0]
    ends = t0 + o.minutes * MIN
    assert ends.second != 0
    assert [t for v, t in ctl.closes if v == o.valve and t >= t0][0] == ends
