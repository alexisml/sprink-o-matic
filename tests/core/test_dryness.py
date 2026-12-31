"""Soil probes make the own dryness better (F-221, D-26, D-41, D-50): one trust, the rest built in."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import dryness as D
from sprink_o_matic.core import messages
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

def step(state, s, values, now, rain=(), learn=True, **names):
    readings = {"lawn": [reading(e, v, now) for e, v in values.items()]}
    return S.probes(state, s, readings, now, rain=list(rain), learn=learn, **names)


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
    assert st.probe_memory[A].soaked == (40,)
    assert [messages.render(m) for m in msgs] == [f"Soil probe {A} in Lawn: soaked point learned, 40 %."]
    st = dataclasses.replace(st, deficits={"lawn": 8.0, "verge": 0.0})
    st, msgs = step(st, s, {A: 25}, T0 + 60 * H)
    assert st.probe_memory[A].dry is None
    st = dataclasses.replace(st, deficits={"lawn": 9.0, "verge": 0.0})
    st, msgs = step(st, s, {A: 22}, T0 + 72 * H, names={A: "Bed probe"})
    assert st.probe_memory[A].dry == 22
    assert [messages.render(m) for m in msgs] == ["Soil probe Bed probe in Lawn: dry point learned, 22 %."]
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
    assert st.probe_memory[A].soaked == () and st.probe_memory[A].dry is None
    assert set(st.probe_memory[B].soaked) == {40.0} and st.probe_memory[B].dry == 28.0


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


@pytest.mark.parametrize("gaps, dry", [(0, 38.0), (3, None)])
def test_missing_rain_teaches_no_dry_point(gaps, dry):
    """Through the hourly step: the balance counts the missing hours as no rain, so it can say 'due' over wet
    soil. No point is learned then; with the rain known, the same hour teaches one."""
    s = settings()
    st = no_rain(dataclasses.replace(fresh(s), deficits={"lawn": 9.0, "verge": 0.0}, probe_watch={
        "lawn": D.Watch(drying=True, soak_mm=0.0, watched_since=T0 - 24 * H)}), gaps)
    st, said = S.probes(st, s, {"lawn": [reading(A, 38)]}, T0, rain=[(T0 - H, None if gaps else 0.0)])
    assert st.probe_memory[A].dry == dry and len(said) == (dry is not None)
    assert not st.probe_watch["lawn"].drying
