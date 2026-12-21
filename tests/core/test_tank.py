import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import tank as T
from sprink_o_matic.core import water
from sprink_o_matic.core.tank import CycleCheck

NOW = dt.datetime(2026, 12, 17, 2, 0, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
H = dt.timedelta(hours=1)


def test_never_seen_full_is_empty(settings):
    assert T.available_l(T.Tank(estimate_l=2000), NOW, settings.tank) == 0


def test_available_leaves_reserve_and_house_draw(settings):
    t = T.full(T.Tank(), NOW - 3 * H, settings.tank)
    assert T.house_draw_l(t, NOW, settings.tank) == pytest.approx(60)          # 3 h x 20 L/h
    assert T.available_l(t, NOW, settings.tank) == pytest.approx(2000 - 1000 - 60)


def test_irrigation_only_tank(settings):
    s = dataclasses.replace(settings.tank, house_on_tank=False)
    t = T.full(T.Tank(), NOW - 3 * H, s)
    assert T.available_l(t, NOW, s) == 2000


def test_book_and_inflow(settings):
    t = T.full(T.Tank(), NOW, settings.tank)
    t = T.book(t, "lawn", 14, 350)
    t = T.book(t, "lawn", 4, None)                 # flow unknown: minutes count, litres don't
    assert (t.estimate_l, t.cycle_minutes, t.cycle_booked_l) == (1650, {"lawn": 18}, 350)
    t = T.inflow(t, 500, settings.tank)
    assert t.estimate_l == 2000 and t.cycle_inflow_l == 500


def _cycle(settings, minutes, refill, hours=3):
    t = T.full(T.Tank(), NOW - hours * H, settings.tank)
    for zone, m in minutes.items():
        t = T.book(t, zone, m, m * 25)
    return T.close_cycle(t, NOW, refill, settings.tank)


def test_clean_cycle_learns_the_flow(settings):
    c, fresh = _cycle(settings, {"lawn": 30}, 1110)
    assert (c.flow_lpm, c.check, c.zone) == (pytest.approx(35.0), CycleCheck.OK, "lawn")
    assert c.surplus_l == pytest.approx(1110 - 30 * 25 - 60)
    assert not c.suspicious
    assert fresh.estimate_l == 2000 and fresh.cycle_minutes == {} and fresh.full_at == NOW


@pytest.mark.parametrize("minutes,refill,hours,check", [
    ({"lawn": 30}, 150, 3, CycleCheck.HOUSE_SHARE_TOO_BIG),
    ({"lawn": 10, "verge": 10}, 600, 3, CycleCheck.SEVERAL_ZONES_RAN),
    ({"lawn": 6}, 1200, 3, CycleCheck.ABOVE_PUMP_MAX),
    ({"lawn": 4}, 200, 1, CycleCheck.TOO_SHORT),
    ({}, 1200, 3, CycleCheck.NO_ZONE_RAN),
])
def test_unclean_cycles_teach_nothing(settings, minutes, refill, hours, check):
    c, _ = _cycle(settings, minutes, refill, hours)
    assert (c.flow_lpm, c.check) == (None, check)


def test_far_more_than_booked_is_suspicious(settings):
    c, _ = _cycle(settings, {"lawn": 10}, 1500)
    assert c.suspicious


def test_mains_meter_flow_is_the_median_of_the_last_clean_cycles(settings):
    s = dataclasses.replace(settings, supply_meter="mains",
                            zones=tuple(dataclasses.replace(z, estimate_lpm=None) for z in settings.zones))
    t, learned = T.Tank(), {}
    for refill in (1110, 1110, 1410, 1110, 810, 1110, 1110, 1110, 3000):
        t = T.book(T.full(t, NOW - 3 * H, s.tank), "lawn", 30, 750)
        c, t = T.close_cycle(t, NOW, refill, s.tank)
        learned = water.learn(learned, "lawn", c.flow_lpm, s.tank)
    assert len(learned["lawn"]) == 7               # the 3000 L one failed the pump check
    assert water.flow(s, s.zone("lawn"), learned) == water.Flow(pytest.approx(35.0), water.Source.MAINS_METER)


def test_refill_detection(settings):
    w, events, ended = T.RefillWatch(), [], []
    for lpm in [0, 35, 36, 37, 38, 39, 38, 0, 0]:
        w, ev, litres = T.refill_minute(w, lpm, settings.tank)
        events.append(ev)
        if ev == "end":
            ended.append(litres)
    assert events == [None, None, None, None, None, "start", None, "end", None]
    assert ended == [35 + 36 + 37 + 38 + 39 + 38]


def test_a_tap_is_not_a_refill(settings):
    w = T.RefillWatch()
    for lpm in [8, 9, 10, 9, 8, 10, 9]:
        w, ev, _ = T.refill_minute(w, lpm, settings.tank)
        assert ev is None


def test_assumed_fill_follows_the_float(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40, house_on_tank=False)
    t = T.full(T.Tank(), NOW, s)
    t = T.assume_fill(T.book(t, "lawn", 12, 300), NOW, 1, s)
    assert t.estimate_l == 1700 and not t.filling             # 300 L gone: the float stays shut
    t = T.assume_fill(T.book(t, "lawn", 9, 360), NOW, 1, s)
    assert t.filling and t.estimate_l == 1340 + 40             # 660 L gone: it opens
    for i in range(16):
        t = T.assume_fill(t, NOW + (i + 1) * dt.timedelta(minutes=1), 1, s)
    assert not t.filling and t.estimate_l == 2000 and t.full_at == NOW + 16 * dt.timedelta(minutes=1)


def test_no_assumption_without_its_settings(settings):
    t = T.book(T.full(T.Tank(), NOW, settings.tank), "lawn", 40, 1000)
    assert T.assume_fill(t, NOW, 60, settings.tank) == t


# ---- the water supply (F-227, D-60) ------------------------------------------------------------

M = dt.timedelta(minutes=1)


def _unlimited(settings):
    from sprink_o_matic.core.model import Supply, SupplyType
    return dataclasses.replace(settings, supply=Supply(SupplyType.UNLIMITED))


def test_unlimited_supply_never_waits_for_the_tank(settings):
    """No tank: nothing to count, wait for or keep in reserve; tonight's plan waters all that is owed, where the
    same settings with a tank never seen full water nothing, and the trace says there is no tank."""
    from sprink_o_matic.core import state as S

    from tests.core.test_state import NO_SUN
    from tests.core.test_state import NOW as AT
    free = _unlimited(settings)
    assert not free.has_tank and settings.has_tank
    s = dataclasses.replace(S.new(free, AT), deficits={"lawn": 9.0, "verge": 5.0})
    assert S.tank_now(free, s.tank, AT) == (float("inf"), False)
    assert S.tank_minute(s, free, AT, fill=40.0) is s                  # no count, whatever is read
    assert S.tank_full(s, free, AT) is s
    night = S.next_night(AT, free, AT.tzinfo, NO_SUN).night
    start = dt.datetime.combine(night, free.window.start.at, AT.tzinfo)
    planned = {}
    for name, st in (("unlimited", free), ("tank", settings)):
        p = S.plan(s, st, AT, (start, start + dt.timedelta(hours=5)), S.Outlook())
        planned[name] = (sum(x.litres for x in p.summary.passes), p.summary)
    assert planned["tank"][0] == 0                                     # never seen full: empty
    assert planned["unlimited"][0] == pytest.approx(9 * 300)           # all of the lawn's 9 mm x 300 m²
    runs = [st for st in planned["unlimited"][1].trace.run if st.check == "pass"]
    assert runs and all(st.inputs.get("tank") == "no tank" and "no tank" in st.text for st in runs)


def test_the_fill_sensor_marks_a_refill_and_adds_its_litres(settings):
    s = settings.tank                                                    # refill at 12 L/min for 5 minutes
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 40, 1000)               # 1000 L in the tank
    for i in range(4):
        t = T.minute(t, NOW + i * M, s, fill=20.0, fill_set=True)
        assert not t.filling and t.estimate_l == 1000                    # not yet: 5 minutes in a row
    t = T.minute(t, NOW + 4 * M, s, fill=20.0, fill_set=True)
    assert t.filling and t.estimate_l == 1100 and t.source is T.Source.FLOW and t.fill_lpm == 20
    t = T.minute(t, NOW + 5 * M, s, fill=30.0, fill_set=True)
    assert t.estimate_l == 1130 and t.fill_lpm == 30                     # the waits read its rate


def test_the_flow_stopping_is_full_only_after_a_refill_while_available(settings):
    s = settings.tank
    low = T.book(T.full(T.Tank(), NOW - H, s), "lawn", 40, 1500)         # 500 L left
    t = T.minute(low, NOW, s, fill=0.0, fill_set=True)                   # no refill flowed: not full
    assert t.estimate_l == 500 and t.full_at == NOW - H
    for i in range(6):
        t = T.minute(t, NOW + i * M, s, fill=20.0, fill_set=True)
    gone = T.minute(t, NOW + 6 * M, s, fill=None, fill_set=True)         # a mains cut: unavailable
    assert gone.estimate_l == t.estimate_l and gone.full_at == NOW - H and not gone.filling
    assert gone.calculated and gone.source is T.Source.NONE              # no fixed rate to carry on with
    back = T.minute(gone, NOW + 7 * M, s, fill=0.0, fill_set=True)       # back, at 0: no refill under way
    assert back.full_at == NOW - H
    stopped = T.minute(t, NOW + 6 * M, s, fill=0.0, fill_set=True)      # stopped while available: full
    assert stopped.full_at == NOW + 6 * M and stopped.estimate_l == 2000 and not stopped.filling


def test_a_stale_fill_sensor_falls_back_to_the_fixed_rate(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 40, 1000)               # 1000 L: the float is open
    t = T.minute(t, NOW, s, fill=None, fill_set=True)                    # stale or unavailable
    assert t.source is T.Source.RATE and t.calculated and t.filling and t.estimate_l == 1040
    assert T.minute(t, NOW + M, s).calculated is False                   # no sensor set: plainly the rate


def test_the_level_sensor_sets_the_count(settings):
    s = settings.tank
    t = T.minute(T.Tank(), NOW, s, level=(1500.0, NOW), level_set=True)  # never full: the reading is enough
    assert t.estimate_l == 1500 and t.source is T.Source.LEVEL and T.available_l(t, NOW, s) == 500
    assert T.house_draw_l(t, NOW + H, s) == pytest.approx(20)            # the house's draw counts from it
    t = T.book(t, "lawn", 4, 100)                                        # a run between two reports
    same = T.minute(t, NOW + M, s, level=(1500.0, NOW), level_set=True)  # the same report: the run stays off
    assert same.estimate_l == 1400
    new = T.minute(same, NOW + 2 * M, s, level=(1390.0, NOW + 2 * M), level_set=True)
    assert new.estimate_l == 1390 and new.known_at == NOW + 2 * M


def test_a_level_or_a_flow_in_another_unit_is_converted():
    """A level in m³ or a flow in m³/h reads in litres and L/min; % is not a volume (inputs.py takes it as a share
    of `capacity_l`: `ha/test_integration.py::test_a_tank_level_in_percent_sets_the_count_and_says_so`)."""
    from sprink_o_matic.core import units
    assert units.convert("volume", 1.5, "m³") == 1500 and units.convert("volume", 1, "%") is None
    assert units.convert("flow", 1.2, "m³/h") == pytest.approx(20) and units.convert("flow", 20, "L/min") == 20


def test_a_level_silent_for_6_hours_is_stale():
    from sprink_o_matic.core import input_table
    spec = input_table.spec("tank_level")
    assert input_table.fresh(spec, NOW - 6 * H, NOW) and not input_table.fresh(spec, NOW - 6 * H - M, NOW)


def test_a_level_that_doesnt_move_while_a_zone_runs_10_minutes_is_not_trusted_that_night(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.minute(T.Tank(), NOW, s, level=(1800.0, NOW), level_set=True)
    t = T.book(t, "lawn", 9, 225)
    t = T.minute(t, NOW + 9 * M, s, level=(1800.0, NOW + 9 * M), level_set=True)
    assert t.source is T.Source.LEVEL and t.estimate_l == 1800           # 9 minutes: still trusted
    t = T.book(t, "lawn", 1, 25)
    frozen = T.minute(t, NOW + 10 * M, s, level=(1800.0, NOW + 10 * M), level_set=True)
    assert frozen.level_frozen and frozen.source is T.Source.RATE and frozen.calculated
    assert frozen.estimate_l == 1800 - 25                               # carries on from the last good reading
    later = T.minute(frozen, NOW + 11 * M, s, level=(1700.0, NOW + 11 * M), level_set=True)
    assert later.source is T.Source.RATE                                 # not trusted for the rest of the night
    trusted = T.minute(T.new_night(later), NOW + 12 * M, s, level=(1700.0, NOW + 12 * M), level_set=True)
    assert trusted.source is T.Source.LEVEL and trusted.estimate_l == 1700
    moved = T.book(T.minute(T.Tank(), NOW, s, level=(1800.0, NOW), level_set=True), "lawn", 12, 300)
    assert not T.minute(moved, NOW + 12 * M, s, level=(1500.0, NOW + 12 * M), level_set=True).level_frozen


def test_the_level_wins_then_the_flow_then_the_rate(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 40, 1000)
    both = dict(level_set=True, fill_set=True)
    by_level = T.minute(t, NOW, s, level=(1200.0, NOW), fill=20.0, **both)
    assert by_level.source is T.Source.LEVEL and by_level.estimate_l == 1200
    by_flow = T.minute(t, NOW, s, level=None, fill=20.0, **both)         # the level stale: the flow counts
    assert by_flow.source is T.Source.FLOW and by_flow.calculated and by_flow.estimate_l == 1000
    by_rate = T.minute(t, NOW, s, level=None, fill=None, **both)
    assert by_rate.source is T.Source.RATE and by_rate.calculated and by_rate.estimate_l == 1040


def test_a_level_that_moves_during_a_run_stays_trusted_and_the_run_is_not_taken_off_twice(settings):
    """The run is booked when it ends: the reports during it already took its litres off, and the level moved."""
    s = settings.tank
    t = T.minute(T.Tank(), NOW, s, level=(1500.0, NOW), level_set=True)
    for i in range(1, 16):                                              # 10 L a minute, a report each minute
        t = T.minute(t, NOW + i * M, s, level=(1500.0 - 10 * i, NOW + i * M), level_set=True)
    t = T.book(t, "lawn", 15, 150, end=NOW + 15 * M)
    assert t.estimate_l == 1350 and t.ran_min == 0
    t = T.minute(t, NOW + 16 * M, s, level=(1350.0, NOW + 15 * M), level_set=True)
    assert t.source is T.Source.LEVEL and not t.level_frozen and t.estimate_l == 1350
    late = T.book(t, "lawn", 10, 100, end=NOW + 25 * M)                  # no report during this one
    assert late.estimate_l == 1250 and late.ran_min == 10


def test_a_tank_added_to_an_unlimited_supply_starts_full_like_a_new_install(settings):
    """Configure can turn an unlimited supply into a tank: a tank never known starts full when a fixed rate or a
    fill flow sensor counts it, as a new install does; with a level sensor alone, its first report sets it."""
    from sprink_o_matic.core import state as S
    free = _unlimited(settings)
    s = S.new(free, NOW)
    assert T.known(s.tank) is None
    with_sensor = S.tank_minute(s, settings, NOW, fill=0.0, fill_set=True)
    assert with_sensor.tank.full_at == NOW and S.tank_now(settings, with_sensor.tank, NOW)[0] == 1000
    assert T.known(S.tank_minute(s, settings, NOW).tank) is None        # no way to count it: waits to be told
    rate = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=40))
    assert S.tank_minute(s, rate, NOW).tank.full_at == NOW


def test_the_simulator_starts_a_tank_counted_by_a_sensor_full(settings):
    from sprink_o_matic.core import sim
    tz = NOW.tzinfo
    assert T.known(sim.start(settings, NOW.date(), tz).tank) is None
    assert sim.start(settings, NOW.date(), tz, tank_sensor=True).tank.estimate_l == 2000


def test_a_stuck_level_that_keeps_reporting_has_the_run_taken_off_then_is_not_trusted(settings):
    """A level that reports every minute but never moves saw none of the run: all of it comes off, and the
    count carries on from there once the level is not trusted."""
    s = settings.tank
    t = T.minute(T.Tank(), NOW, s, level=(1500.0, NOW), level_set=True)
    for i in range(1, 16):
        t = T.minute(t, NOW + i * M, s, level=(1500.0, NOW + i * M), level_set=True)
    t = T.book(t, "lawn", 15, 150, end=NOW + 15 * M)
    assert t.estimate_l == 1350 and t.ran_min == 15
    t = T.minute(t, NOW + 16 * M, s, level=(1500.0, NOW + 16 * M), level_set=True)
    assert t.level_frozen and t.estimate_l == 1350 and t.calculated
