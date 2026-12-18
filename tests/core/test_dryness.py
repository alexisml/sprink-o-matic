"""Soil probes make the own dryness better (F-221, D-26, D-41, D-50): one trust, the rest built in."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import dryness as D
from sprink_o_matic.core import state as S
from sprink_o_matic.core.model import Settings

from tests.conftest import GENERIC

T0 = dt.datetime(2026, 3, 1, 12, 0, tzinfo=dt.UTC)
H = dt.timedelta(hours=1)
A, B, C = "sensor.probe_a", "sensor.probe_b", "sensor.probe_c"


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


def test_a_probe_without_both_points_is_shown_learning_and_not_counted():
    zone = settings().zone("lawn")                         # nothing typed, nothing learned
    d = assess(zone=zone, readings=[reading(A, 31)])
    assert d.probes[0].status is D.Status.LEARNING and d.probes[0].value == 31
    assert d.probe_mm is None and d.trust_used == 0 and d.used_mm == 6.0
    learned = {A: D.Memory(soaked=(41, 39, 40), dry=22)}
    d = assess(zone=zone, readings=[reading(A, 31)], memory=learned)
    assert d.probes[0].soaked == 40 and d.probes[0].dry == 22 and d.probe_mm == pytest.approx(4.5)


def test_typed_points_win_over_learned_ones():
    learned = {A: D.Memory(soaked=(50,), dry=30)}
    d = assess(readings=[reading(A, 31)], memory=learned)  # typed 40 / 22
    assert (d.probes[0].soaked, d.probes[0].dry) == (40, 22)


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


def test_trust_zero_observes_only():
    d = assess(trust=0, readings=[reading(A, 31)])
    assert d.probe_mm == pytest.approx(4.5) and d.trust_used == 0 and d.used_mm == 6.0


# ---- the hourly step: learning and telling --------------------------------------------------------------

def step(state, s, values, now, rain=(), learn=True):
    readings = {"lawn": [reading(e, v, now) for e, v in values.items()]}
    return S.probes(state, s, readings, now, rain=list(rain), learn=learn)


def fresh(s, now=T0):
    return S.new(s, now)


def test_the_two_points_are_learned_from_a_soaking_and_the_dry_days_after():
    """25 mm of rain fills the zone; 12 h with nothing more settles it: soaked. The balance then dries by the
    due mark (9 mm) with no rain or watering: dry. Each logs that it was learned; the probe then counts."""
    s = settings(trust=80)
    st = fresh(s)
    st = dataclasses.replace(st, deficits={"lawn": 0.0, "verge": 0.0})
    st, msgs = step(st, s, {A: 42}, T0, rain=[(T0 - H, 25.0)])
    assert st.probe_watch["lawn"].soaking == T0 and not msgs
    st, msgs = step(st, s, {A: 41}, T0 + 11 * H)
    assert not st.probe_memory[A].soaked                           # not settled yet
    st, msgs = step(st, s, {A: 40}, T0 + 12 * H)
    assert st.probe_memory[A].soaked == (40,) and [m.key for m in msgs] == ["log.probe_point_learned"]
    st = dataclasses.replace(st, deficits={"lawn": 8.0, "verge": 0.0})
    st, msgs = step(st, s, {A: 25}, T0 + 60 * H)
    assert st.probe_memory[A].dry is None
    st = dataclasses.replace(st, deficits={"lawn": 9.0, "verge": 0.0})
    st, msgs = step(st, s, {A: 22}, T0 + 72 * H)
    assert st.probe_memory[A].dry == 22 and [m.key for m in msgs] == ["log.probe_point_learned"]
    assert st.probe_now["lawn"] == pytest.approx(9.0)                # 22 = dry = the due mark
    assert S.used(st, s, "lawn") == pytest.approx(9.0)


def test_rain_or_any_watering_while_drying_is_no_dry_point():
    s = settings()
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 42}, T0, rain=[(T0 - H, 25.0)])
    st, _ = step(st, s, {A: 40}, T0 + 12 * H)
    st = dataclasses.replace(st, deficits={"lawn": 9.0, "verge": 0.0})
    st, _ = step(st, s, {A: 30}, T0 + 40 * H, rain=[(T0 + 39 * H, 1.0)])
    assert st.probe_memory[A].dry is None and not st.probe_watch["lawn"].drying


def test_a_paper_watering_never_teaches_a_point():
    """Dry run: a paper watering that fills the balance is no soaking; it only interrupts."""
    s = settings()
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    st = S.book(st, s, "lawn", T0 - dt.timedelta(minutes=10), 20, "dry_run")
    st = dataclasses.replace(st, deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 42}, T0)
    assert st.probe_watch["lawn"].soaking is None and st.probe_watch["lawn"].wet_at == T0
    st, _ = step(st, s, {A: 40}, T0 + 13 * H)
    assert not st.probe_memory[A].soaked


def test_a_real_watering_that_fills_the_zone_is_a_soaking():
    s = settings()
    st = dataclasses.replace(fresh(s), deficits={"lawn": 0.0, "verge": 0.0})
    st = S.book(st, s, "lawn", T0 - dt.timedelta(minutes=10), 20, "manual")
    st = dataclasses.replace(st, deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 42}, T0)
    assert st.probe_watch["lawn"].soaking == T0


def test_the_soaked_point_is_the_median_of_the_last_five():
    s = settings()
    st = dataclasses.replace(fresh(s), probe_memory={A: D.Memory(soaked=(30, 50, 41, 39, 40))})
    st = dataclasses.replace(st, deficits={"lawn": 0.0, "verge": 0.0})
    st, _ = step(st, s, {A: 42}, T0, rain=[(T0 - H, 25.0)])
    st, _ = step(st, s, {A: 44}, T0 + 12 * H)
    assert st.probe_memory[A].soaked == (50, 41, 39, 40, 44)
    assert D.points(s.zone("lawn"), st.probe_memory[A]) == (41, None)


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
    verdicts, _, _ = S.planner.decide(s, t, st.memory)
    steps = {x.check: x for x in verdicts["lawn"].trace}
    assert "dryness" in steps and "balance 2 mm" in steps["dryness"].text and "probes 9 mm" in steps["dryness"].text
    assert steps["dryness"].inputs["used_mm"] == pytest.approx(9.0)
    assert "dryness" not in {x.check for x in verdicts["verge"].trace}      # no probes there: as before


def test_the_dry_spell_count_reads_the_dryness_used():
    s = Settings.from_dict({**GENERIC, "probes": {"trust": 100}, "extreme": {"mm": 8, "days_in": 1},
                            "zones": [{**GENERIC["zones"][0], "soaked_pct": 40, "dry_pct": 22},
                                      GENERIC["zones"][1]]})
    st = calibrated_state(s, model=2.0, probe=22)                # 9 mm used, over the 8 mm mark
    assert S.new_day(st, s, dt.date(2026, 3, 2)).extreme.on


def test_the_alerts_say_probes_lost_and_probes_apart():
    from sprink_o_matic.core import alerts
    s = settings(soaked_pct=40, dry_pct=22)
    st = fresh(s)
    lost = dataclasses.replace(st, probe_watch={"lawn": D.Watch(lost=True)})
    assert alerts.current(lost, s) == S.Message("alert.probes_lost", {"zones": "Lawn"})
    apart = dataclasses.replace(st, deficits={"lawn": 12.0, "verge": 0.0}, probe_now={"lawn": 0.0},
                                probe_watch={"lawn": D.Watch(apart=True)})
    assert alerts.current(apart, s) == S.Message("alert.probe_disagrees",
                                                 {"zone": "Lawn", "probe_mm": "0", "model_mm": "12"})


def test_the_new_sentences_exist_in_every_table():
    from sprink_o_matic.core import messages
    for key in ("log.probe_point_learned", "probe_point.soaked", "probe_point.dry", "alert.probes_lost",
                "alert.probe_disagrees"):
        assert key in messages.EN
    text = messages.render(S.Message("log.probe_point_learned", {"zone": "Lawn", "probe": A,
                                                                 "point": S.Message("probe_point.soaked"),
                                                                 "value": "40"}))
    assert "Lawn" in text and "40" in text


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
