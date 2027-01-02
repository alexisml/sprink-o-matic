"""Soil probes make the own dryness better (F-221, D-26, D-41, D-50): one trust, the rest built in."""
import dataclasses
import datetime as dt
import json
import math

import pytest
from sprink_o_matic.core import codec, messages, report
from sprink_o_matic.core import dryness as D
from sprink_o_matic.core import line as L
from sprink_o_matic.core import state as S
from sprink_o_matic.core.model import Settings

from tests.conftest import GENERIC

T0 = dt.datetime(2026, 3, 1, 12, 0, tzinfo=dt.UTC)
H = dt.timedelta(hours=1)
A, B, C = "sensor.probe_a", "sensor.probe_b", "sensor.probe_c"
LA, LB = f"lawn/{A}", f"lawn/{B}"          # what their memory in Lawn goes by
WEEK = 7 * 24 * H


def settings(trust=None, **zone):
    data = {**GENERIC, "zones": [{**GENERIC["zones"][0], **zone}, GENERIC["zones"][1]]}
    if trust is not None:
        data["probes"] = {"trust": trust}
    return Settings.from_dict(data)


def reading(entity, value, now=T0, age_min=5, samples=None, battery_low=False):
    rows = tuple(samples) if samples is not None else ((now - dt.timedelta(minutes=age_min), value),)
    return D.Reading(entity, rows, now - dt.timedelta(minutes=age_min), battery_low)


LAWN = settings(soaked_pct=40, dry_pct=22).zone("lawn")      # due 9 mm, cap 25 mm


# ---- the conversion and the blend ---------------------------------------------------------------------

@pytest.mark.parametrize("theta, mm", [(40, 0.0), (22, 9.0), (31, 4.5), (45, 0.0), (13, 13.5), (0, 20.0)])
def test_a_reading_becomes_mm_between_its_two_points(theta, mm):
    """Soaked is 0 mm, dry is the zone's due mark; wetter than soaked is 0, drier goes on the same line."""
    assert D.to_mm(theta, 40, 22, LAWN) == pytest.approx(mm)


def test_drier_than_dry_stops_at_the_balance_cap():
    assert D.to_mm(-100, 40, 22, LAWN) == LAWN.cap_mm


@pytest.mark.parametrize("trust, used", [(0, 10.0), (80, 4.4), (100, 3.0)])
def test_the_blend_is_trust_times_the_probes_and_the_rest_the_balance(trust, used):
    assert D.blend(10.0, 3.0, trust / 100) == pytest.approx(used)


def test_without_a_probe_value_the_balance_alone():
    assert D.blend(10.0, None, 0.8) == 10.0


# ---- assessing a zone's probes ------------------------------------------------------------------------

def assess(zone=LAWN, trust=80, readings=(), memory=None, model_mm=6.0, now=T0, watch=None):
    return D.assess(zone, trust, list(readings), memory or {}, watch or D.Watch(), model_mm, now)


def test_one_calibrated_probe_is_blended_with_the_balance():
    d = assess(readings=[reading(A, 31)])                 # 4.5 mm by the probe, 6 by the balance
    assert d.probe_mm == pytest.approx(4.5) and d.trust_used == 0.8
    assert d.used_mm == pytest.approx(0.8 * 4.5 + 0.2 * 6.0)
    assert [p.status for p in d.probes] == [D.Status.USED]


def test_several_probes_are_the_median_of_the_usable_ones():
    three = assess(readings=[reading(A, 40), reading(B, 31), reading(C, 22)])
    assert three.probe_mm == pytest.approx(4.5)
    two = assess(readings=[reading(A, 40), reading(B, 22)])
    assert two.probe_mm == pytest.approx(4.5)              # two: their mean


def test_the_value_used_is_the_median_of_the_last_hours_readings():
    rows = [(T0 - dt.timedelta(minutes=m), v) for m, v in ((50, 30), (30, 31), (10, 38))]
    d = assess(readings=[reading(A, 0, samples=rows)])
    assert d.probes[0].value == 31


def line_memory(full=40.0, slope=2.0, to=9.0, step=1.0, soaked=True, **kw):
    """A probe that has dried to `to` mm along reading = full - slope x mm."""
    down = None
    for i in range(41):
        down = L.add(down, T0 - (41 - i) * H, to * i / 40, full - slope * to * i / 40, step, soaked)
    return D.Memory(downs=(down,), **kw)


def test_a_probe_with_no_line_yet_is_shown_learning_and_not_counted():
    zone = settings().zone("lawn")                         # nothing typed, nothing learned
    d = assess(zone=zone, readings=[reading(A, 31)])
    assert d.probes[0].status is D.Status.LEARNING and d.probes[0].value == 31 and not d.probes[0].learned
    assert d.probe_mm is None and d.trust_used == 0 and d.used_mm == 6.0


def test_a_settled_line_says_the_reading_in_mm_with_all_of_the_trust():
    d = assess(zone=settings().zone("lawn"), readings=[reading(A, 31)], memory={A: line_memory()})
    p = d.probes[0]
    assert (p.soaked, p.dry, d.probe_mm, d.trust_used) == pytest.approx((40, 22, 4.5, 0.8)) and p.learned
    assert p.status is D.Status.USED and d.sure == p.sure == 1


@pytest.mark.parametrize("theta, mm", [(45, 0.0), (13, 13.5), (0, 20.0)])
def test_wetter_than_the_line_s_full_is_0_and_drier_goes_on_along_it(theta, mm):
    memory = {A: dataclasses.replace(line_memory(), steady=None)}
    samples = [(T0 - 5 * dt.timedelta(minutes=1), theta or 0.01)]
    d = assess(zone=settings().zone("lawn"), readings=[reading(A, theta, samples=samples)], memory=memory)
    assert d.probe_mm == pytest.approx(mm, abs=0.01)


def test_a_first_line_has_a_part_of_the_trust():
    """3.375 mm of drying is half of what it takes at a due mark of 9 mm."""
    zone = settings().zone("lawn")
    d = assess(zone=zone, readings=[reading(A, 31)], memory={A: line_memory(to=3.375)})
    assert d.sure == pytest.approx(0.5) and d.trust == 0.8 and d.trust_used == pytest.approx(0.4)
    assert d.used_mm == pytest.approx(0.4 * 4.5 + 0.6 * 6.0)
    both = assess(zone=zone, readings=[reading(A, 31), reading(B, 31)], memory={
        A: line_memory(to=3.375), B: line_memory()})
    assert both.sure == pytest.approx(0.75)                # the mean of those that count


@pytest.mark.parametrize("memory, status", [
    (line_memory(slope=0.3), D.Status.FLAT), (line_memory(to=3.0, slope=0.3), D.Status.LEARNING)])
def test_a_flat_probe_is_left_out_and_is_no_fault(memory, status):
    good = reading(B, 31)
    d = assess(zone=settings().zone("lawn"), readings=[reading(A, 38), good], memory={A: memory, B: line_memory()})
    assert d.probes[0].status is status and d.probes[0].mm is None and D.usable(d.probes[0])
    assert d.probe_mm == pytest.approx(4.5) and d.sure == 1


def test_a_probe_far_from_any_line_is_left_out():
    down = None
    for i in range(41):
        down = L.add(down, T0, 9 * i / 40, 40 - 18 * i / 40 + 12 * (-1) ** i, 1.0, True)
    d = assess(zone=settings().zone("lawn"), readings=[reading(A, 31)], memory={A: D.Memory(downs=(down,))})
    assert d.probes[0].status is D.Status.UNSTEADY and d.probe_mm is None and D.usable(d.probes[0])


def test_typed_readings_win_over_the_line():
    for memory in (line_memory(full=50), line_memory(to=3.375), line_memory(slope=0.3)):
        d = assess(readings=[reading(A, 31)], memory={A: memory})       # typed 40 / 22
        assert (d.probes[0].soaked, d.probes[0].dry) == (40, 22) and d.trust_used == 0.8
        assert d.probes[0].status is D.Status.USED


@pytest.mark.parametrize("zone, points", [({"soaked_pct": 45}, (45, 27)), ({"dry_pct": 20}, (38, 20))])
def test_one_typed_reading_sets_the_level_and_the_line_the_rest(zone, points):
    z = settings(**zone).zone("lawn")
    d = assess(zone=z, readings=[reading(A, 31)], memory={A: line_memory(to=3.375)})
    assert (d.probes[0].soaked, d.probes[0].dry) == pytest.approx(points) and d.sure == pytest.approx(0.5)
    assert assess(zone=z, readings=[reading(A, 31)]).probes[0].status is D.Status.LEARNING


@pytest.mark.parametrize("r, memory, status", [
    (reading(A, 31, age_min=181), None, D.Status.STALE),
    (D.Reading(A, (), None), None, D.Status.NO_READING),
    (reading(A, 31, battery_low=True), None, D.Status.BATTERY),
    (reading(A, 0), None, D.Status.STUCK),
    (reading(A, 100), None, D.Status.STUCK),
    (reading(A, 31), D.Memory(steady=31, steady_since=T0 - 25 * H, steady_mm=2.0), D.Status.STUCK),
    (reading(A, 31, samples=[(T0 - dt.timedelta(minutes=20), 20), (T0 - dt.timedelta(minutes=5), 31)]),
     None, D.Status.SPIKE),
])
def test_unusable_readings_are_left_out_and_say_why(r, memory, status):
    d = assess(readings=[r], memory={A: memory} if memory else None)
    assert d.probes[0].status is status and d.probe_mm is None and d.used_mm == 6.0


def test_unchanged_for_a_day_is_not_stuck_while_the_balance_hardly_moved():
    memory = {A: D.Memory(steady=31, steady_since=T0 - 25 * H, steady_mm=5.0)}
    assert assess(readings=[reading(A, 31)], memory=memory).probes[0].status is D.Status.USED


def test_a_jump_after_rain_or_watering_is_not_a_spike():
    rows = [(T0 - dt.timedelta(minutes=20), 20), (T0 - dt.timedelta(minutes=5), 31)]
    d = assess(readings=[reading(A, 31, samples=rows)], watch=D.Watch(wet_at=T0 - dt.timedelta(minutes=30)))
    assert d.probes[0].status is D.Status.USED


@pytest.mark.parametrize("soaked, dry", [(30, 30), (22, 40)])
def test_typed_readings_that_don_t_fit_together_never_count(soaked, dry):
    """The form refuses them; kept from an older release they would divide by zero, or read wet as dry."""
    zone = dataclasses.replace(LAWN, soaked_pct=soaked, dry_pct=dry)
    d = assess(zone, readings=[reading(A, 31)])
    assert d.probes[0].status is D.Status.LEARNING and d.probe_mm is None and d.used_mm == 6.0


def test_the_sensor_gives_the_readings_learned_to_a_tenth():
    d = assess(settings().zone("lawn"), readings=[reading(A, 31)], memory={A: line_memory(full=40.26)})
    row, = report.probe_rows(d)
    assert (row["soaked"], row["dry"]) == (40.3, 22.3) and row["mm"] == 4.6


def test_trust_zero_observes_only():
    d = assess(trust=0, readings=[reading(A, 31)])
    assert d.probe_mm == pytest.approx(4.5) and d.trust_used == 0 and d.used_mm == 6.0


# ---- the hourly step: learning and telling --------------------------------------------------------------

def step(state, s, values, now, rain=(), learn=True, **names):
    readings = {"lawn": [reading(e, v, now) for e, v in values.items()]}
    return S.probes(state, s, readings, now, rain=list(rain), learn=learn, **names)


def fresh(s, now=T0):
    return S.new(s, now)


def _hours(st, s, at, rows):
    """The hourly step for each (rain of the hour, deficit, readings by probe); the state after each."""
    out = []
    for i, (mm, deficit, values) in enumerate(rows):
        st = dataclasses.replace(st, deficits={"lawn": deficit, "verge": 0.0})
        st, _ = step(st, s, values, at + i * H, rain=[(at + (i - 1) * H, mm)])
        out.append(st)
    return out


def soil(days, *, rate=0.15, full=40.0, slope=2.0, drains=20.0, hours=7.0, storm=25.0, at=-3.0):
    """A soil's hours after a storm: (rain, balance, reading), draining by `drains` points that fade in `hours`."""
    rows = [(storm, at, full + drains)]
    for h in range(1, int(days * 24)):
        mm = at + rate * h
        rows.append((0.0, mm, full - slope * max(mm, 0.0) + drains * math.exp(-h / hours)))
    return rows


def learns(rows, s=None, st=None, at=T0):
    s = s or settings()
    return _hours(st or fresh(s), s, at, [(rain, mm, {A: v}) for rain, mm, v in rows])


def line_of(st, zone=None):
    return D.learned_line(st.probe_memory.get(LA), zone or settings().zone("lawn"))


def test_the_line_is_learned_as_the_soil_dries_with_nothing_typed():
    """A storm, a day for it to drain, then 0.15 mm an hour: a first line at 2.25 mm of drying, settled at 6.75."""
    got = learns(soil(4))
    kinds = [line and line.kind for line in map(line_of, got)]
    first, settled = kinds.index(L.Kind.FIRST), kinds.index(L.Kind.SETTLED)
    assert 24 + 15 <= first <= 24 + 17 and settled == first + 30
    end = line_of(got[-1])
    assert (end.full, end.slope) == pytest.approx((40, 2), abs=0.3)
    assert "lawn" not in got[first - 1].probe_now and got[first].probe_sure["lawn"] == pytest.approx(1 / 3, abs=0.02)
    assert got[-1].probe_now["lawn"] == pytest.approx(got[-1].deficits["lawn"], abs=0.3)
    assert got[-1].probe_sure == {"lawn": 1.0}


@pytest.mark.parametrize("drains, hours, off", [(20.0, 4.0, 0.1), (28.0, 7.0, 0.7), (12.0, 16.0, 1.6), (0.0, 1.0, 0.1)])
def test_a_soil_that_drains_fast_or_slowly_isn_t_read_as_dry_while_it_drains(drains, hours, off):
    """Twelve hours after the storm the first two still read far above their line, which the soaked reading of before
    took for full soil."""
    rows = soil(5, drains=drains, hours=hours)
    assert abs(rows[12][2] - 40) >= (0.9 if drains else 0)
    zone = settings().zone("lawn")
    line = line_of(learns(rows)[-1])
    assert abs(D.to_mm(40, line.full, line.full - 9 * line.slope, zone)) <= off
    assert D.to_mm(40 - 18, line.full, line.full - 9 * line.slope, zone) == pytest.approx(9, abs=max(off, 0.2))


def test_the_hours_that_count_are_dry_a_day_after_the_last_water_and_short_of_the_cap():
    zone = settings().zone("lawn")
    w = D.Watch(wet_at=T0)
    day = 24 * H
    assert D.drying(zone, w, 1.0, T0 + day) and not D.drying(zone, w, 1.0, T0 + day - dt.timedelta(minutes=1))
    assert D.drying(zone, w, 0.0, T0 + day) and not D.drying(zone, w, -0.1, T0 + day)
    assert not D.drying(zone, w, zone.cap_mm, T0 + day) and D.drying(zone, w, zone.cap_mm - 0.1, T0 + day)
    assert not D.drying(zone, dataclasses.replace(w, unknown_at=T0), 1.0, T0 + day)
    assert D.drying(zone, D.Watch(watched_since=T0), 1.0, T0 + day) and not D.drying(zone, D.Watch(), 1.0, T0 + day)
    assert not D.drying(zone, D.Watch(watched_since=T0, wet_at=T0 + H), 1.0, T0 + day)


def test_a_probe_just_added_doesn_t_take_the_soil_for_full():
    got = learns([(0.0, 2 + 0.1 * h, 36 - 0.2 * h) for h in range(30)])[-1]
    assert got.probe_memory[LA].now.n > 1 and not got.probe_memory[LA].now.soaked


def test_dry_downs_cut_by_rain_add_up():
    """Three of 3 mm each, none to the due mark: the two readings of before would never have had their dry one."""
    s, st, at = settings(), None, T0
    for _ in range(3):
        rows = soil(1 + 41 / 24)
        st = learns(rows, s, st, at)[-1]
        at += len(rows) * H
    memory = st.probe_memory[LA]
    assert len(memory.downs) == 2 and memory.now is not None
    assert line_of(st).kind is L.Kind.SETTLED and st.probe_sure["lawn"] == 1


def test_rain_or_a_real_watering_ends_the_dry_down_and_a_shower_under_0_2_mm_doesn_t():
    s, st = settings(), learns(soil(3))[-1]
    at = T0 + 72 * H
    assert st.probe_memory[LA].now and not st.probe_memory[LA].downs
    rained = _hours(st, s, at, [(0.2, 5.0, {A: 30})])[-1]
    assert rained.probe_memory[LA].now is None and len(rained.probe_memory[LA].downs) == 1
    assert _hours(st, s, at, [(0.1, 5.0, {A: 30})])[-1].probe_memory[LA].now.n == st.probe_memory[LA].now.n + 1
    ran = S.book(st, s, "lawn", at - dt.timedelta(minutes=10), 20, "manual")
    assert _hours(ran, s, at, [(0.0, 0.0, {A: 38})])[-1].probe_memory[LA].now is None


def test_a_dry_run_s_watering_wets_nothing_and_learning_goes_on():
    """Neither the soil nor the balance gets its water."""
    s, st, at = settings(), learns(soil(3))[-1], T0 + 72 * H
    paper = S.book(st, s, "lawn", at - dt.timedelta(minutes=10), 20, "dry_run")
    assert paper.deficits == st.deficits
    got, = _hours(paper, s, at, [(0.0, 7.8, {A: 24})])
    assert got.probe_memory[LA].now.n == st.probe_memory[LA].now.n + 1
    assert got.probe_watch["lawn"].wet_at == T0


@pytest.mark.parametrize("rain, rain_24, watered, model, before, full", [
    (25.0, 25.0, False, 0.5, False, True), (25.0, 25.0, False, 0.6, False, False),
    (1.0, 20.0, False, 0.0, False, True), (1.0, 19.9, False, 0.0, False, False),
    (1.0, 1.0, False, 0.0, True, True), (1.0, 1.0, False, 2.0, True, False),
    (0.0, 0.0, True, 0.0, True, False), (0.0, 25.0, True, 0.0, False, True), (0.0, 25.0, False, 0.0, False, False)])
def test_only_heavy_rain_says_that_the_soil_was_full(rain, rain_24, watered, model, before, full):
    w = D.soil(D.Watch(full=before), model, T0, rain_mm=rain, rain_24_mm=rain_24, watered=watered, rain_known=True)
    assert w.full is full and (w.wet_at == T0) == (rain > 0 or watered)


@pytest.mark.parametrize("rain, rain_24, watered, model, adrift", [
    (25.0, 25.0, False, 0.0, False), (5.0, 5.0, False, 0.0, True), (0.0, 0.0, True, 0.5, False),
    (0.0, 0.0, True, 0.6, True), (25.0, 25.0, False, 3.0, True), (0.0, 25.0, False, 0.0, True)])
def test_after_rain_went_unknown_only_a_soaking_puts_the_balance_right(rain, rain_24, watered, model, adrift):
    w = D.soil(D.Watch(full=True), 5.0, T0 - H, rain_mm=0.0, rain_24_mm=0.0, watered=False, rain_known=False)
    assert w.unknown_at == T0 - H and not w.full
    got = D.soil(w, model, T0, rain_mm=rain, rain_24_mm=rain_24, watered=watered, rain_known=True)
    assert (got.unknown_at is not None) is adrift


def test_a_week_after_rain_went_unknown_it_no_longer_matters():
    """In a dry run no watering puts the balance right, and a soaking rain can take months."""
    def after(h, known=True):
        return D.soil(D.Watch(unknown_at=T0), 5.0, T0 + h, rain_mm=0.0, rain_24_mm=0.0, watered=False, rain_known=known)
    assert after(WEEK - H).unknown_at == T0 and after(WEEK).unknown_at is None
    assert after(WEEK + 30 * H).unknown_at is None                  # Home Assistant may be off at that hour
    assert after(WEEK, known=False).unknown_at == T0 + WEEK


@pytest.mark.parametrize("gaps, learned", [(0, True), (3, False)])
def test_missing_rain_ends_the_dry_down_and_teaches_nothing(gaps, learned):
    """The balance counts the missing hours as no rain: it says dry over wet soil."""
    s, st, at = settings(), learns(soil(3))[-1], T0 + 72 * H
    st = dataclasses.replace(st, rain_gaps=tuple(at - i * H for i in range(gaps)))
    got = _hours(st, s, at, [(0.0, 7.8, {A: 24}), (0.0, 8.0, {A: 24})])[-1]
    assert (got.probe_memory[LA].now is not None) is learned and (got.probe_watch["lawn"].unknown_at is None) is learned
    assert len(got.probe_memory[LA].downs) == (not learned)          # what it had learned stays


def test_a_reading_that_isn_t_usable_teaches_nothing():
    s, st, at = settings(), learns(soil(3))[-1], T0 + 72 * H
    st = dataclasses.replace(st, deficits={"lawn": 7.8, "verge": 0.0})
    n = st.probe_memory[LA].now.n
    for r in (reading(A, 24, at, battery_low=True), reading(A, 24, at, age_min=181), reading(A, 130, at)):
        assert S.probes(st, s, {"lawn": [r]}, at, rain=[])[0].probe_memory[LA].now.n == n
    assert S.probes(st, s, {"lawn": [reading(A, 24, at)]}, at, rain=[])[0].probe_memory[LA].now.n == n + 1


def test_the_step_of_a_reading_is_seen_between_the_hours_and_inside_them():
    """Its median may fall between two of its steps: that is no finer a probe."""
    s, at = settings(), T0 + 72 * H
    st = learns(soil(3, drains=0.0))[-1]
    last = st.probe_memory[LA].last
    rows = [(at - dt.timedelta(minutes=m), last - d) for m, d in ((40, 3), (10, 4))]
    st = dataclasses.replace(st, deficits={"lawn": 7.8, "verge": 0.0}, probe_memory={
        LA: dataclasses.replace(st.probe_memory[LA], now=None)})
    got, _ = S.probes(st, s, {"lawn": [reading(A, 0, at, samples=rows)]}, at, rain=[])
    m = got.probe_memory[LA]
    assert m.now.step == pytest.approx(1) and m.last == last - 4 and m.now.pct == last - 3.5
    assert D.step_of([5, 5]) is None and D.step_of([5]) is None and D.step_of([5, 8, 6, 6]) == 2
    assert D.step_of([5, 8]) == D.step_of([8, 5]) == 3


def test_a_moved_probe_recovers_by_itself():
    s, st, at = settings(), None, T0
    for full in (40.0,) * 4 + (30.0,) * 7:
        rows = soil(3.5, full=full)
        st = learns(rows, s, st, at)[-1]
        at += len(rows) * H
    assert line_of(st).full == pytest.approx(30, abs=1.8) and line_of(st).kind is L.Kind.SETTLED


def test_the_log_tells_each_thing_about_a_line_once():
    s, st, said, at = settings(), fresh(settings()), [], T0
    for _ in range(2):
        for rain, mm, v in soil(4, full=40.26):
            st = dataclasses.replace(st, deficits={"lawn": mm, "verge": 0.0})
            st, msgs = step(st, s, {A: v}, at, rain=[(at - H, rain)], names={A: "Bed"})
            said, at = said + msgs, at + H
    assert [m.key for m in said] == ["log.probe_line.first", "log.probe_line.settled"]
    text = messages.render(said[0])
    assert text.startswith("Soil probe Bed in Lawn: first calibration, 40.9% with the soil soaked and 20.8% when")
    assert "⟦" not in text and "{" not in text


def test_a_flat_probe_is_told_and_typed_readings_have_nothing_to_tell():
    rows = soil(4, slope=0.3, drains=3.0)
    rows = [(r, mm, float(round(v))) for r, mm, v in rows]

    def said(s):
        st, out = fresh(s), []
        for i, (rain, mm, v) in enumerate(rows):
            st = dataclasses.replace(st, deficits={"lawn": mm, "verge": 0.0})
            st, msgs = step(st, s, {A: v}, T0 + i * H, rain=[(T0 + (i - 1) * H, rain)])
            out += [m.key for m in msgs]
        return out, st
    keys, st = said(settings())
    assert keys == ["log.probe_line.flat"] and "lawn" not in st.probe_now and not st.probe_watch["lawn"].lost
    assert said(settings(soaked_pct=40, dry_pct=22))[0] == []


def test_points_and_soakings_stored_before_the_line_are_dropped_and_the_rest_loads():
    """They were read while the soil drained, or short of the due mark: a line starts from nothing instead."""
    st = learns(soil(1))[-1]
    old = json.loads(json.dumps(codec.dump(st)))
    old["probe_memory"][A] = {"soaked": [44.0, 41.0], "dry": 30.0, "steady": 38.0, "steady_since": T0.isoformat(),
                              "steady_mm": 1.0}
    old["probe_watch"]["lawn"] = {"soaking": T0.isoformat(), "soak_mm": -3.0, "drying": True, "cut": "rain",
                                  "wet_at": T0.isoformat()}
    del old["probe_sure"]
    got = codec.load(S.State, old, strict=False)
    assert got.probe_memory[A] == D.Memory(steady=38.0, steady_since=T0, steady_mm=1.0)
    assert got.probe_watch["lawn"] == D.Watch(wet_at=T0) and got.probe_sure == {}


def test_a_memory_stored_by_the_probe_alone_goes_to_each_zone_that_has_it():
    """As up to 2026.12.11: how long its value has stood still goes on."""
    st = dataclasses.replace(fresh(settings()), probe_memory={A: D.Memory(steady=38.0, steady_since=T0), B: D.Memory()})
    got = S.without_unused_probes(st, {"lawn": [A], "verge": [A]})
    assert got.probe_memory == {LA: st.probe_memory[A], f"verge/{A}": st.probe_memory[A]}
    assert S.without_unused_probes(got, {"lawn": [A], "verge": [A]}) is got


def test_a_probe_in_two_zones_has_a_line_in_each():
    """Each is fitted to its zone's own balance, so a crop coefficient of their own isn't a change of the other's."""
    s, st, rows, readings, start = past()
    s, both = s.with_zone("verge", kc=s.zone("lawn").kc / 2), {"lawn": [A], "verge": [A]}
    got = S.probes_past(st, s, both, rows, {A: readings}, start, dt.UTC)
    assert S.unread(got, s, both) == {}
    lawn, verge = (D.learned_line(S.probe_memories(got, z)[A], s.zone(z)) for z in both)
    assert (lawn.slope, verge.slope) == pytest.approx((2, 4), abs=0.1)
    rd = reading(A, 28.0)
    stepped = S.probes(got, s, {"lawn": [rd], "verge": [rd]}, T0, rain=[(T0 - H, 0.0)])[0]
    assert [D.learned_line(S.probe_memories(stepped, z)[A], s.zone(z)).slope for z in both] == pytest.approx(
        [2, 4], abs=0.1)
    assert S.dryness(stepped, s, {"verge": [rd]}, T0)["verge"].probes[0].mm == pytest.approx(1.5, abs=0.2)


def test_what_is_learned_is_stored_and_loads_the_same():
    st = learns([*soil(3), (5.0, 2.0, 44.0), *soil(3)])[-1]
    assert st.probe_memory[LA].downs and st.probe_memory[LA].now and st.probe_sure
    assert codec.load(S.State, json.loads(json.dumps(codec.dump(st)))) == st


# ---- a line from the recorder's past ------------------------------------------------------------------------

def past(days=12, storms=(0, 5), full=40.0, slope=2.0, installed=40, gaps=(), **run):
    """A made-up station and a probe in Lawn: (settings, state, weather rows, its readings, the first hour learned)."""
    s = settings()
    zone, start = s.zone("lawn"), T0 - days * 24 * H
    st = dataclasses.replace(fresh(s), installed=(T0 - dt.timedelta(days=installed)).date())
    rows, readings, mm = [], {}, 0.0
    for i in range(-30 * 24, days * 24):
        at = start + i * H
        rain = 30.0 if i >= 0 and i in [d * 24 for d in storms] else 0.0
        rows.append(S.Hour(at, rain_mm=None if i in gaps else rain))
        mm = S.balance.hour(mm, zone, et0_mm=S.et0.normal_hour(s.budget.et0_normal, at.month), rain_mm=rain)
        if i >= 0:
            v = full - slope * max(mm, 0.0)
            readings[at] = (v, math.floor(v), math.floor(v))
    return s, st, rows, readings, start


def read_past(s, st, rows, readings, start):
    return S.probes_past(st, s, {"lawn": [A]}, rows, {A: readings}, start, dt.UTC)


def test_the_past_gives_a_line_at_once():
    s, st, rows, readings, start = past()
    got = read_past(s, st, rows, readings, start)
    line = line_of(got)
    assert line.kind is L.Kind.SETTLED and (line.full, line.slope) == pytest.approx((40, 2), abs=0.05)
    assert got.probe_memory[LA].past_kc == s.zone("lawn").kc and got.probe_memory[LA].downs[-1].step == 1
    w = got.probe_watch["lawn"]
    assert w.wet_at == start + 5 * 24 * H + H and w.full and w.unknown_at is None and w.watched_since is None
    assert got.deficits == st.deficits and got.probe_now == {}


def test_the_past_goes_by_the_real_waterings_and_not_by_those_on_paper():
    s, st, rows, readings, start = past(storms=(0,))
    plain = read_past(s, st, rows, readings, start)
    at = start + 6 * 24 * H + dt.timedelta(minutes=30)
    paper = S.book(st, s, "lawn", at, 20, "dry_run")
    assert read_past(s, paper, rows, readings, start).probe_memory == plain.probe_memory
    ran = read_past(s, S.book(st, s, "lawn", at, 20, "manual"), rows, readings, start)
    assert len(ran.probe_memory[LA].downs) == 1 and ran.probe_watch["lawn"].wet_at == at.replace(minute=0) + H
    other = S.book(st, s, "verge", at, 20, "manual")
    assert read_past(s, other, rows, readings, start).probe_memory == plain.probe_memory


def test_hours_of_the_past_without_rain_figures_teach_nothing_until_a_soaking():
    s, st, rows, readings, start = past(days=8, storms=(0,), gaps=range(30, 36))
    got = read_past(s, st, rows, readings, start)
    assert got.probe_watch["lawn"].unknown_at == start + 57 * H and line_of(got) is None
    s, st, rows, readings, start = past(gaps=range(30, 36))
    assert line_of(read_past(s, st, rows, readings, start)).kind is L.Kind.SETTLED         # the second storm


def test_an_old_gap_in_the_rain_is_over_after_a_week():
    """It neither stops what the past has after it nor what is learned from now on."""
    s, st, rows, readings, start = past(days=25, storms=(0, 15), gaps=range(30, 36))
    rows[(30 + 15) * 24] = dataclasses.replace(rows[(30 + 15) * 24], rain_mm=10.0)          # short of a soaking
    got = read_past(s, st, rows, readings, start)
    assert got.probe_watch["lawn"].unknown_at is None and got.probe_memory[LA].now.at > start + 16 * 24 * H


def test_a_gauge_younger_than_the_past_holds_nothing_up():
    """Its first figures come some days in: the hours before it are unknown, and it is forgotten a week later."""
    s, st, rows, readings, start = past(days=25, storms=(15,), gaps=range(-30 * 24, 4 * 24))
    got = read_past(s, st, rows, readings, start)
    assert got.probe_watch["lawn"].unknown_at is None and line_of(got).kind is L.Kind.SETTLED


def test_no_past_changes_nothing_but_that_it_was_looked_for():
    s, st, *_, start = past()
    got = read_past(s, st, [], {}, start)
    assert got.probe_memory[LA] == D.Memory(past_kc=s.zone("lawn").kc) and got.probe_watch == {}
    assert S.unread(st, s, {"lawn": [A], "gone": [B]}) == {"lawn": [A]}
    assert S.unread(got, s, {"lawn": [A]}) == {} and S.unread(got, s, {"lawn": [A, B]}) == {"lawn": [B]}


def test_a_new_crop_coefficient_reads_the_past_again():
    """It changes what every hour dried: the cure for a wrong balance has to reach the probes."""
    s, st, rows, readings, start = past()
    got = read_past(s, st, rows, readings, start)
    got = dataclasses.replace(got, probe_memory={LA: dataclasses.replace(got.probe_memory[LA], told=(L.Kind.SETTLED,),
                                                                        steady=33.0)})
    half = s.with_zone("lawn", kc=s.zone("lawn").kc / 2)
    assert S.unread(got, half, {"lawn": [A]}) == {"lawn": [A]}
    again = read_past(half, got, rows, readings, start)
    assert line_of(again).slope == pytest.approx(4, abs=0.1)
    assert again.probe_memory[LA].told == () and again.probe_memory[LA].steady == 33.0


def test_readings_at_the_ends_of_the_scale_are_no_part_of_the_past():
    s, st, rows, readings, start = past()
    def learned(row):
        return read_past(s, st, rows, {t: row for t in readings}, start).probe_memory[LA].now is not None
    assert not any(map(learned, ((20.0, 0.0, 40.0), (20.0, -1.0, 40.0), (70.0, 40.0, 100.0), (70.0, 40.0, 101.0))))
    assert learned((20.0, 0.5, 40.0)) and learned((70.0, 40.0, 99.5))


def test_the_past_s_balance_takes_what_each_watering_gave():
    """A probe that follows the soil, watered in between, is exactly on its line; the other zone's runs are not its."""
    s, st, rows, _, start = past(storms=(0,))
    at = start + 3 * 24 * H
    st = S.book(S.book(st, s, "verge", at + 20 * H, 20, "manual"), s, "lawn", at, 20, "manual")
    for z in ("lawn", "verge"):
        run, mm, readings = next(r for r in st.runs if r.zone == z), 0.0, {}
        for h in rows:
            mm = S.balance.hour(mm, s.zone(z), et0_mm=S.et0.normal_hour(s.budget.et0_normal, h.start.month),
                                rain_mm=h.rain_mm)
            if h.start < run.end <= h.start + H:
                mm = S.balance.credit({z: mm}, s, z, run.litres)[z]
            readings[h.start] = (v := 80 - 2 * mm, v, v)
        got = S.probes_past(st, s, {z: [A]}, rows, {A: readings}, start, dt.UTC)
        line = D.learned_line(got.probe_memory[S.probe_key(z, A)], s.zone(z))
        memory = got.probe_memory[S.probe_key(z, A)]
        assert len(memory.downs) == 1 and memory.now.high == pytest.approx(
            min(mm, s.zone(z).cap_mm), abs=0.3)
        assert (line.full, line.slope, line.off_mm) == pytest.approx((80, 2, 0), abs=1e-6)


@pytest.mark.parametrize("apart, adrift", [(23, False), (24, True)])
def test_the_past_s_soaking_is_the_rain_of_24_hours(apart, adrift):
    s, st, rows, readings, start = past(storms=(0,), gaps=range(30, 36))
    first = 30 * 24 + 100
    for i in (first, first + apart):
        rows[i] = dataclasses.replace(rows[i], rain_mm=12.0)
    assert read_past(s, st, rows, readings, start).probe_watch["lawn"].full is not adrift


@pytest.mark.parametrize("gaps, adrift", [(2, False), (3, True)])
def test_two_hours_of_the_past_may_lack_their_rain(gaps, adrift):
    s, st, rows, readings, start = past(days=8, storms=(0,), gaps=range(30, 30 + gaps))
    assert (read_past(s, st, rows, readings, start).probe_watch["lawn"].unknown_at is not None) is adrift


@pytest.mark.parametrize("wide, step", [(3.0, 1.0), (0.5, 0.5)])
def test_the_past_s_step_is_seen_inside_the_hours_and_between_them(wide, step):
    s, st, rows, readings, start = past()
    got = read_past(s, st, rows, {t: (v, low, low + wide) for t, (v, low, _) in readings.items()}, start)
    assert got.probe_memory[LA].downs[-1].step == step


@pytest.mark.parametrize("row", [lambda v, x: (v, 5.0, x), lambda v, x: (v, x, 95.0)])
def test_the_past_s_step_is_seen_in_the_lowest_and_in_the_highest(row):
    s, st, rows, readings, start = past()
    got = read_past(s, st, rows, {t: row(v, x) for t, (v, x, _) in readings.items()}, start)
    assert got.probe_memory[LA].downs[-1].step == 1.0


def test_readings_from_before_the_first_hour_are_not_learned_from():
    s, st, rows, readings, start = past()
    got = read_past(s, st, rows, readings, start + 5 * 24 * H).probe_memory[LA]
    assert got.downs == () and got.now is not None


def test_the_past_goes_back_90_days_and_never_before_the_install():
    s = settings()
    long = dataclasses.replace(fresh(s), installed=dt.date(2025, 1, 1))
    now = T0 + dt.timedelta(minutes=7)
    assert S.probes_past_from(long, now) == T0 - dt.timedelta(days=90)
    new = dataclasses.replace(long, installed=dt.date(2026, 2, 20))
    assert S.probes_past_from(new, now) == dt.datetime(2026, 2, 21, tzinfo=dt.UTC)
    kolkata = now.astimezone(dt.timezone(dt.timedelta(hours=5.5)))                  # midnight is 18:30: the next hour
    assert S.probes_past_from(new, kolkata) == dt.datetime(2026, 2, 20, 19, tzinfo=dt.UTC)


def test_the_step_without_learning_changes_no_memory():
    s = settings()
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    after, msgs = step(st, s, {A: 42}, T0, rain=[(T0 - H, 25.0)], learn=False)
    assert after.probe_memory == st.probe_memory and after.probe_watch == st.probe_watch and not msgs


def test_no_usable_probe_for_a_day_tells_the_user_and_the_balance_carries_on():
    s = settings(soaked_pct=40, dry_pct=22)
    st, _ = step(fresh(s), s, {A: 31}, T0)
    for h in (4, 23):
        st, _ = S.probes(st, s, {"lawn": [reading(A, 31, T0 + h * H, age_min=60 * h + 5)]}, T0 + h * H, rain=[])
        assert not st.probe_watch["lawn"].lost
    st, _ = S.probes(st, s, {"lawn": [reading(A, 31, T0 + 24 * H, age_min=24 * 60 + 5)]}, T0 + 24 * H, rain=[])
    assert st.probe_watch["lawn"].lost and "lawn" not in st.probe_now
    assert S.used(st, s, "lawn") == st.deficits["lawn"]


def test_a_probe_never_heard_from_is_told_a_day_after_it_was_added():
    s, st, told = settings(), fresh(settings()), []
    for h in range(26):
        st, _ = S.probes(st, s, {"lawn": [D.Reading(A, (), None)]}, T0 + h * H, rain=[])
        told.append(st.probe_watch["lawn"].lost)
    assert told.index(True) == 24


def test_probe_and_balance_far_apart_for_three_days_tells_the_user_and_stops_nothing():
    s = settings(soaked_pct=40, dry_pct=22)                     # 40 % = 0 mm; the balance says 12
    st = dataclasses.replace(fresh(s), deficits={"lawn": 12.0, "verge": 0.0})
    for h in range(0, 72, 6):
        st, _ = step(st, s, {A: 40}, T0 + h * H)
        assert not st.probe_watch["lawn"].apart
    st, _ = step(st, s, {A: 40}, T0 + 72 * H)
    assert st.probe_watch["lawn"].apart
    assert S.used(st, s, "lawn") == pytest.approx(0.2 * 12.0)    # nothing stops: the trust stands
    st, _ = step(st, s, {A: 31}, T0 + 73 * H)                       # 4.5 against 12: 7.5 apart, not more than 8
    assert not st.probe_watch["lawn"].apart


def test_a_zone_override_of_the_trust():
    s = Settings.from_dict({**GENERIC, "probes": {"trust": 80},
                            "zones": [{**GENERIC["zones"][0], "soaked_pct": 40, "dry_pct": 22, "trust": 50},
                                      GENERIC["zones"][1]]})
    st = dataclasses.replace(fresh(s), deficits={"lawn": 6.0, "verge": 0.0})
    st, _ = step(st, s, {A: 31}, T0)
    assert S.used(st, s, "lawn") == pytest.approx(0.5 * 4.5 + 0.5 * 6.0)


def test_without_probes_nothing_changes():
    s = settings()
    st = dataclasses.replace(fresh(s), deficits={"lawn": 6.0, "verge": 2.0})
    after, msgs = S.probes(st, s, {}, T0, rain=[(T0 - H, 30.0)])
    assert after == st and not msgs
    assert S.used(st, s, "lawn") == 6.0


# ---- what reads the dryness used ---------------------------------------------------------------------

def calibrated_state(s, model=6.0, probe=31):
    st = dataclasses.replace(fresh(s), deficits={"lawn": model, "verge": 2.0})
    st, _ = step(st, s, {A: probe}, T0)
    return st


def test_tonight_decides_on_the_dryness_used_and_the_trace_shows_the_blend():
    s = settings(trust=100, soaked_pct=40, dry_pct=22)
    st = calibrated_state(s, model=2.0, probe=22)                # the balance says 2 mm, the probe 9 (due)
    t = S.tonight(st, s, dt.date(2026, 3, 2), S.Outlook())
    assert t.deficits["lawn"] == pytest.approx(9.0) and t.deficits["verge"] == 2.0
    verdicts, _ = S.planner.decide(s, t, st.memory)
    steps = {x.check: x for x in verdicts["lawn"].trace}
    assert "dryness" in steps and "balance 2," in steps["dryness"].text and "probes 9," in steps["dryness"].text
    assert steps["dryness"].inputs["used_mm"] == pytest.approx(9.0)
    assert "dryness" not in {x.check for x in verdicts["verge"].trace}      # no probes there: as before


def test_the_dry_spell_count_reads_the_dryness_used():
    s = Settings.from_dict({**GENERIC, "probes": {"trust": 100}, "extreme": {"mm": 8, "days_in": 1},
                            "zones": [{**GENERIC["zones"][0], "soaked_pct": 40, "dry_pct": 22},
                                      GENERIC["zones"][1]]})
    st = calibrated_state(s, model=2.0, probe=22)                # 9 mm used, over the 8 mm mark
    assert S.new_day(st, s, dt.date(2026, 3, 2)).extreme.on


def test_the_alerts_say_probes_lost_and_probes_apart():
    from sprink_o_matic.core import alerts, messages
    s = settings(soaked_pct=40, dry_pct=22)
    st = fresh(s)
    lost = dataclasses.replace(st, probe_watch={"lawn": D.Watch(lost=True)})
    assert alerts.current(lost, s) == S.Message("alert.probes_lost", {"zones": "Lawn"})
    apart = dataclasses.replace(st, deficits={"lawn": 12.0, "verge": 0.0}, probe_now={"lawn": 0.0},
                                probe_watch={"lawn": D.Watch(apart=True)})
    assert messages.render(alerts.current(apart, s)).startswith(
        "Soil probes and the balance disagree in Lawn: probes 0 mm, balance 12 mm, for 3 days.")
    wet = dataclasses.replace(apart, deficits={"lawn": -3.0}, probe_now={"lawn": 9.0})
    assert "probes 9 mm, balance 3 mm to spare, for 3 days." in messages.render(alerts.current(wet, s))


def test_the_new_sentences_exist_in_every_table():
    for key in (*(f"log.probe_line.{k}" for k in L.Kind if k is not L.Kind.UNCLEAR), "alert.probes_lost",
                "alert.probe_disagrees"):
        assert key in messages.EN


# ---- after the gate: out-of-range readings, probes removed ---------------------------------------------------

@pytest.mark.parametrize("v", [-5, -0.1, 100.5, 150, 1e9])
def test_a_reading_outside_0_to_100_is_no_reading(v):
    """P2: only a percentage can be a soil moisture; anything outside 0–100 is set aside, as unread."""
    d = assess(readings=[reading(A, v)])
    assert d.probes[0].status is D.Status.NO_READING and d.probe_mm is None and d.used_mm == 6.0


def test_a_zone_whose_probes_are_removed_goes_back_to_the_balance_at_once():
    """P1: the probes' last value doesn't stay in the blend once the zone has none."""
    s = settings(soaked_pct=40, dry_pct=22)
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 22}, T0)                                    # dry: 9 mm
    assert S.used(st, s, "lawn") > 0
    st, _ = S.probes(st, s, {}, T0 + H, rain=[])
    assert st.probe_now == {} and st.probe_watch == {} and S.used(st, s, "lawn") == 0.0


def test_only_the_zones_with_probes_keep_a_probe_value():
    s = settings(soaked_pct=40, dry_pct=22)
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0},
                             probe_now={"verge": 7.0}, probe_watch={"verge": D.Watch(lost=True)})
    st, _ = step(st, s, {A: 22}, T0)
    assert set(st.probe_now) == {"lawn"} and set(st.probe_watch) == {"lawn"}
    st, _ = step(st, s, {A: 22}, T0 + H, learn=False)
    assert set(st.probe_now) == {"lawn"}


def test_probe_state_goes_with_a_removed_zone_and_a_removed_probe():
    """P1: a zone removed, or a probe taken off, leaves nothing behind: re-added, it starts from zero."""
    s = settings(soaked_pct=40, dry_pct=22)
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 22}, T0)
    assert st.probe_now and st.probe_memory
    only_verge = Settings.from_dict({**GENERIC, "zones": [GENERIC["zones"][1]]})
    gone = S.without_removed_zones(st, only_verge)
    assert gone.probe_now == {} and gone.probe_watch == {}
    kept = S.without_unused_probes(st, {"lawn": [A]})
    assert kept == st
    pruned = S.without_unused_probes(st, {})
    assert pruned.probe_now == {} and pruned.probe_watch == {} and pruned.probe_memory == {}


# ---- another integration's water balance as a probe (Q-37) -----------------------------------------------

def balance(entity, mm, **kw):
    return dataclasses.replace(reading(entity, mm, **kw), kind=D.Kind.BALANCE)


@pytest.mark.parametrize("negative_dry, v, mm", [
    (False, 6.0, 6.0), (False, -4.0, 0.0), (False, 0.0, 0.0), (False, 900.0, 25.0),
    (True, -6.0, 6.0), (True, 4.0, 0.0), (True, -900.0, 25.0)])
def test_a_water_balance_is_mm_already_within_the_own_balance_s_range(negative_dry, v, mm):
    zone = settings(balance_negative_dry=negative_dry).zone("lawn")
    d = assess(zone=zone, trust=100, readings=[balance(A, v)])
    p = d.probes[0]
    assert (p.status, p.mm, d.used_mm) == (D.Status.USED, mm, mm)
    assert (p.soaked, p.dry, p.learned) == (None, None, True)


def test_a_balance_and_a_moisture_probe_share_the_zone():
    d = assess(readings=[balance(A, 7.5), reading(B, 31)])
    assert d.probe_mm == pytest.approx(6.0)                                 # the median of 7.5 and 4.5


def test_a_balance_shows_no_points_though_the_zone_has_them_typed():
    assert (assess(readings=[balance(A, 7.5)]).probes[0].soaked) is None


@pytest.mark.parametrize("hours, status", [(20, D.Status.USED), (27, D.Status.STALE)])
def test_a_balance_worked_out_once_a_day_is_not_stale(hours, status):
    assert assess(readings=[balance(A, 5.0, age_min=hours * 60)]).probes[0].status is status


@pytest.mark.parametrize("hours, status", [(30, D.Status.USED), (48, D.Status.STUCK)])
def test_a_balance_that_never_moves_while_ours_does_is_stuck(hours, status):
    memory = {A: D.Memory(steady=5.0, steady_since=T0 - hours * H, steady_mm=1.0)}
    assert assess(readings=[balance(A, 5.0)], memory=memory).probes[0].status is status


def test_a_balance_may_step_by_a_day_s_worth():
    rows = [(T0 - 30 * H / 60, 0.0), (T0 - 20 * H / 60, 14.0), (T0 - 10 * H / 60, 14.0)]
    assert assess(readings=[balance(A, 0, samples=rows)]).probes[0].status is D.Status.USED


def test_a_low_battery_sets_a_balance_aside_too():
    assert assess(readings=[balance(A, 5.0, battery_low=True)]).probes[0].status is D.Status.BATTERY


def test_a_balance_learns_no_points():
    """A soaking, the settling and the dry days after teach the moisture probe beside it, not the balance."""
    s = settings()
    st, now = fresh(s), T0
    for i in range(60):
        now = T0 + i * H
        model = 0.0 if i < 20 else 12.0
        st = dataclasses.replace(st, deficits=st.deficits | {"lawn": model})
        st, _ = S.probes(st, s, {"lawn": [balance(A, model, now=now), reading(B, 40 - model, now=now)]}, now,
                         rain=[(now, 30.0 if i == 0 else 0.0)])
    assert st.probe_memory[LA].now is None and st.probe_memory[LA].downs == () and st.probe_memory[LB].now is not None


# ---- probes carry a zone through missing rain figures (Q-90) --------------------------------------

def no_rain(state, hours=3):
    return dataclasses.replace(state, rain_gaps=tuple(T0 - i * H for i in range(hours)))


def blind(s, readings, model=12.0):
    """Rain unknown, both balances at `model`, Lawn's probes read by the step itself."""
    st = dataclasses.replace(no_rain(fresh(s)), deficits={"lawn": model, "verge": model}, filled_hours=())
    return S.probes(st, s, {"lawn": readings}, T0, rain=[], learn=False)[0]


def verdicts(state, s, extreme=False, force=None, **outlook):
    from sprink_o_matic.core import planner
    t = dataclasses.replace(S.tonight(state, s, T0.date(), S.Outlook(**outlook), force), extreme=extreme)
    return planner.decide(s, t, state.memory)[0]


def gate(verdict):
    return next(x for x in verdict.trace if x.check == "rain_known")


def test_without_rain_figures_the_zone_with_probes_waters_and_the_other_is_held():
    s = settings(trust=80, soaked_pct=40, dry_pct=22)
    v = verdicts(blind(s, [reading(A, 20)]), s)                             # the probe: 10 mm, due at 9
    assert v["lawn"].why.value == "water" and v["verge"].why.value == "rain_unknown"
    assert v["lawn"].deficit == pytest.approx(0.8 * 10 + 0.2 * 12)          # the blend still sets the amount
    assert v["lawn"].dose_mm <= s.zone("lawn").dose_max_mm
    assert gate(v["lawn"]).inputs["probes_alone_mm"] == 10 and "alone say 10 of 9, due" in gate(v["lawn"]).text


@pytest.mark.parametrize("trust", [1, 10, 50, 70, 100])
@pytest.mark.parametrize("extreme", [False, True])
@pytest.mark.parametrize("theta", [40, 23])
def test_probes_that_say_not_due_hold_the_zone_at_every_trust(trust, extreme, theta):
    """The balance is at its cap over soil the probe finds wet, or not yet due: it waits, a dry spell or not."""
    s = settings(trust=trust, soaked_pct=40, dry_pct=22, watch_extreme=True)
    v = verdicts(blind(s, [reading(A, theta)], model=25.0), s, extreme=extreme)["lawn"]
    assert v.why.value == "rain_unknown" and "not due: the zone waits" in gate(v).text


def test_probes_that_say_due_never_water_a_zone_the_blend_does_not():
    s = settings(trust=50, soaked_pct=40, dry_pct=22)
    assert verdicts(blind(s, [reading(A, 22)], model=2.0), s)["lawn"].why.value == "not_due"


@pytest.mark.parametrize("trust, readings", [
    (0, [reading(A, 20)]), (0, [balance(A, 20.0)]), (80, [reading(A, 20, battery_low=True)]),
    (100, [balance(A, 20.0, age_min=27 * 60)])])
def test_probes_only_observing_or_unusable_carry_nothing(trust, readings):
    s = settings(trust=trust, soaked_pct=40, dry_pct=22)
    st = blind(s, readings)
    v = verdicts(st, s)["lawn"]
    assert v.why.value == "rain_unknown" and gate(v).text.endswith("rain totals unknown")
    assert S.rain_held(st, s) == ["lawn", "verge"]


@pytest.mark.parametrize("mm, why", [(9.0, "water"), (8.9, "rain_unknown"), (0.0, "rain_unknown")])
def test_a_water_balance_carries_a_zone_by_the_same_rule(mm, why):
    """The owner's decision (Q-90): any kind of probe. One that saw the rain holds its zone; a blind one can't."""
    s = settings(trust=80)
    v = verdicts(blind(s, [balance(A, mm)], model=25.0), s)
    assert v["lawn"].why.value == why and v["verge"].why.value == "rain_unknown"
    assert v["lawn"].dose_mm <= s.zone("lawn").dose_max_mm


def test_a_balance_and_a_moisture_probe_speak_for_the_rain_together():
    """Their median, as in the blend: of two, the mean."""
    s = settings(trust=100, soaked_pct=40, dry_pct=22)
    assert verdicts(blind(s, [balance(A, 25.0), reading(B, 40)]), s)["lawn"].why.value == "water"      # 12.5 mm
    assert verdicts(blind(s, [balance(A, 16.0), reading(B, 40)]), s)["lawn"].why.value == "rain_unknown"


def test_an_extreme_day_still_waters_the_watched_zone_when_no_probe_carries_it():
    s = settings(trust=100, soaked_pct=40, dry_pct=22, watch_extreme=True)
    v = verdicts(blind(s, [reading(A, 40, battery_low=True)]), s, extreme=True)
    assert v["lawn"].why.value == "water"


def test_a_probe_taken_off_carries_nothing_from_then_on():
    s = settings(soaked_pct=40, dry_pct=22)
    st = blind(s, [reading(A, 20)])
    assert set(S.carried(st, s)) == {"lawn"} and S.rain_held(st, s) == ["verge"]
    off = S.without_unused_probes(st, {})
    assert S.carried(off, s) == {} and S.rain_held(off, s) == ["lawn", "verge"]
    assert verdicts(off, s)["lawn"].why.value == "rain_unknown"


@pytest.mark.parametrize("theta, why", [(20, "water"), (30, "rain_unknown")])
def test_a_forced_night_without_rain_figures_follows_the_same_rule(theta, why):
    from sprink_o_matic.core import force as F
    s = settings(trust=50, soaked_pct=40, dry_pct=22)
    v = verdicts(blind(s, [reading(A, theta)]), s, force=F.Force(F.Kind.FULL))
    assert v["lawn"].why.value == why and v["verge"].why.value == "rain_unknown"


def test_forecast_rain_still_holds_a_zone_its_probes_carry():
    s = settings(trust=100, soaked_pct=40, dry_pct=22)
    v = verdicts(blind(s, [reading(A, 22)]), s, forecast_rain_mm=8.0)       # just due: 9 mm
    assert v["lawn"].why.value == "rain_forecast"


def test_the_rain_alert_names_only_the_zones_held():
    from sprink_o_matic.core import alerts
    s = settings(trust=80, soaked_pct=40, dry_pct=22)
    st = blind(s, [reading(A, 20)])
    assert alerts.current(st, s).key == "alert.rain_unknown_some"
    assert alerts.current(st, s).params["zones"] == "Verge"
    both = dataclasses.replace(st, probe_now={"lawn": 5.0, "verge": 5.0})
    assert S.rain_held(both, s) == [] and alerts.current(both, s).key == "alert.rain_unknown_probes"
    none = dataclasses.replace(st, probe_now={})
    assert alerts.current(none, s).key == "alert.rain_unknown"
    assert S.rain_held(dataclasses.replace(none, rain_gaps=()), s) == []


@pytest.mark.parametrize("sure, carried", [(1.0, ["lawn"]), (0.99, [])])
def test_only_a_settled_line_carries_a_zone_through_missing_rain(sure, carried):
    """There the probes decide alone, and a first line may still be some mm off."""
    s = settings(soaked_pct=40, dry_pct=22)
    st = dataclasses.replace(blind(s, [reading(A, 20)]), probe_sure={"lawn": sure})
    assert list(S.carried(st, s)) == carried


def test_the_part_of_the_trust_is_what_the_night_and_its_trace_go_by():
    s = settings(trust=80, soaked_pct=40, dry_pct=22)
    st = dataclasses.replace(calibrated_state(s, model=2.0, probe=22), probe_sure={"lawn": 0.5})
    assert S.trust_used(st, s, "lawn") == 40 and S.trust_used(st, s, "verge") == 0
    assert S.used(st, s, "lawn") == pytest.approx(0.4 * 9 + 0.6 * 2)
    t = S.tonight(st, s, dt.date(2026, 3, 2), S.Outlook())
    assert t.probes["lawn"] == (2.0, pytest.approx(9.0), 40.0)
    st = dataclasses.replace(st, probe_sure={})
    assert S.used(st, s, "lawn") == pytest.approx(0.8 * 9 + 0.2 * 2)      # stored before there was one: all of it


# ---- what a probe still waits for ------------------------------------------------------------------------

STAGE = D.Stage
BARE = settings().zone("lawn")


def wait(memory=None, model_mm=6.0, loss=lambda _day: 0.0, now=T0, zone=BARE, **watch):
    watch = {"wet_at": T0 - 30 * H} | watch
    return D.wait(zone, D.learned_line(memory, zone), memory, D.Watch(**watch), model_mm, now, loss)


def drying_to(mm, start=0.0, step=1.0, slope=2.0):
    down = None
    for i in range(21):
        x = start + (mm - start) * i / 20
        down = L.add(down, T0, x, 40 - slope * x, step, True)
    return D.Memory(now=down)


def test_a_probe_with_both_readings_typed_or_a_settled_line_waits_for_nothing():
    assert wait(zone=LAWN) is None and wait(zone=LAWN, unknown_at=T0) is None
    assert wait(line_memory()) is None and wait(line_memory(), unknown_at=T0) is None


@pytest.mark.parametrize("soaked, dry", [(30, 30), (20, 30)])
def test_typed_readings_that_are_equal_or_the_wrong_way_round_are_their_own_case(soaked, dry):
    zone = dataclasses.replace(LAWN, soaked_pct=soaked, dry_pct=dry)
    assert wait(line_memory(), zone=zone) == D.Wait(STAGE.ORDER)


def test_the_day_of_a_drying_not_begun_counts_from_the_balance_now():
    """2.25 mm at 1 mm a day from noon: half today, one tomorrow, the rest the day after."""
    day = lambda _d: 1.0                                                                     # noqa: E731
    assert wait(model_mm=0.0, loss=day).by == T0.date() + dt.timedelta(days=2)
    assert wait(model_mm=BARE.cap_mm - 1, loss=day).by is None              # past the cap: it never gets there


@pytest.mark.parametrize("wet_h, left", [(0, 24), (0.5, 24), (1, 23), (23.5, 1), (23.99, 1)])
def test_the_soil_drains_for_a_day(wet_h, left):
    assert wait(wet_at=T0 - wet_h * H) == D.Wait(STAGE.DRAINING, hours=left, of_mm=2.25)


def test_with_no_water_seen_the_day_counts_from_when_the_probes_were_first_read():
    assert wait(wet_at=None, watched_since=T0 - 4 * H).hours == 20
    assert wait(wet_at=None).hours == 24
    assert wait(wet_at=None, watched_since=T0 - 24 * H).stage is STAGE.DRYING


def test_after_missing_rain_it_waits_for_a_soaking_however_dry():
    got = D.Wait(STAGE.SOAKING, by=(T0 + dt.timedelta(days=5)).date())
    assert wait(unknown_at=T0 - 48 * H) == got == wait(unknown_at=T0 - 48 * H, wet_at=T0)


def test_at_the_cap_the_balance_can_t_say_more():
    assert wait(model_mm=BARE.cap_mm) == D.Wait(STAGE.CAP) and wait(model_mm=BARE.cap_mm - 0.1).stage is STAGE.DRYING


@pytest.mark.parametrize("memory, model, dried, days", [
    (None, 0.0, 0.0, 1), (None, -3.0, 0.0, 2), (drying_to(1.5), 1.5, 1.5, 0), (drying_to(5.5, 4.0), 5.5, 1.5, 0)])
def test_drying_counts_towards_a_first_line(memory, model, dried, days):
    """2.25 mm of it, at 3 mm a day from noon, after what is past full."""
    got = wait(memory, model, lambda _d: 3.0)
    assert got.stage is STAGE.DRYING and (got.dried_mm, got.of_mm) == pytest.approx((dried, 2.25))
    assert got.by == T0.date() + dt.timedelta(days=days)


def test_no_day_is_given_when_the_cap_comes_first():
    zone = dataclasses.replace(BARE, cap_mm=10.0)
    assert wait(None, 7.7, lambda _d: 4.0, zone=zone).by is not None
    assert wait(None, 7.75, lambda _d: 4.0, zone=zone).by is None


def test_a_young_a_flat_and_an_unsteady_line_say_what_they_are():
    got = wait(drying_to(3.375))
    assert (got.stage, got.of_mm) == (STAGE.FIRST, 6.75) and (got.sure, got.dried_mm) == pytest.approx((0.5, 3.375))
    got = wait(drying_to(3.0, slope=0.3))
    assert (got.stage, got.dried_mm, got.of_mm) == (STAGE.UNCLEAR, pytest.approx(3), 6.75)
    assert wait(drying_to(8.0, slope=0.4)) == D.Wait(STAGE.FLAT, step_mm=pytest.approx(2.5))
    assert wait(drying_to(8.0, slope=0.0)) == D.Wait(STAGE.FLAT)
    down = None
    for i in range(41):
        down = L.add(down, T0, 9 * i / 40, 40 - 18 * i / 40 + 12 * (-1) ** i, 1.0, True)
    got = wait(D.Memory(now=down), unknown_at=T0)
    assert got.stage is STAGE.UNSTEADY and got.off_mm == pytest.approx(6, abs=0.3)


def test_the_day_it_gets_there_adds_the_days_to_come():
    """At noon, half of today is left: 2 mm of its 4, then 4 a day; 8 mm is reached on the third."""
    at = lambda left, loss: D.dry_on(left, T0, loss)                                 # noqa: E731
    assert at(8.0, lambda _d: 4.0) == T0.date() + dt.timedelta(days=2)
    assert at(6.0, lambda _d: 4.0) == T0.date() + dt.timedelta(days=1)
    assert at(2.0, lambda _d: 4.0) == T0.date() == at(0.0, lambda _d: 0.0)
    heat = {T0.date() + dt.timedelta(days=1): 9.0}
    assert at(8.0, lambda d: heat.get(d, 1.0)) == T0.date() + dt.timedelta(days=1)


@pytest.mark.parametrize("left, days", [(5.5, 0), (5.505, 1), (29.5, 1), (29.6, 2)])
def test_today_counts_for_the_hours_and_minutes_left_of_it(left, days):
    """At 18:30, at 1 mm an hour: 5.5 mm more today."""
    at = dt.datetime(2026, 3, 1, 18, 30, tzinfo=dt.timezone.utc)
    assert D.dry_on(left, at, lambda _d: 24.0) == at.date() + dt.timedelta(days=days)


def test_no_day_is_given_when_it_is_too_far_or_never():
    assert D.DRY_DAYS_MOST == 30
    day = dt.timedelta(days=1)
    assert D.dry_on(D.DRY_DAYS_MOST + 0.5, T0, lambda _d: 1.0) == T0.date() + D.DRY_DAYS_MOST * day
    assert D.dry_on(D.DRY_DAYS_MOST + 0.6, T0, lambda _d: 1.0) is None
    assert D.dry_on(1.0, T0, lambda _d: 0.0) is None
