import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import tank as T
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


def test_a_cycle_a_valve_was_open_across_teaches_nothing(settings):
    """A refill that ends while a zone runs filled part of a run not booked yet, and the next cycle has the rest."""
    t = T.book(T.full(T.Tank(), NOW - 3 * H, settings.tank), "lawn", 30, 750)
    c, t = T.close_cycle(t, NOW, 1110, settings.tank, running=True)
    assert (c.flow_lpm, c.check) == (None, CycleCheck.VALVE_OPEN)
    c, t = T.close_cycle(T.book(t, "lawn", 30, 750), NOW, 1110, settings.tank)
    assert c.check is CycleCheck.VALVE_OPEN
    c, _ = T.close_cycle(T.book(t, "lawn", 30, 750), NOW, 1110, settings.tank)
    assert c.check is CycleCheck.OK


def test_a_refill_the_fill_flow_saw_closes_its_cycle(settings):
    """The fill flow sensor's 'full' (F-227) is the cycle's end (F-073): its figures stay on the tank."""
    t = T.book(T.full(T.Tank(), NOW, settings.tank), "lawn", 30, 750)
    for i in range(31):
        t = T.minute(t, NOW + dt.timedelta(minutes=i), settings.tank, fill=36.0 if i < 30 else 0.0, fill_set=True)
    assert t.full_at == NOW + dt.timedelta(minutes=30) and t.cycle_minutes == {}
    assert t.cycle.refill_l == pytest.approx(30 * 36) and t.cycle.flow_lpm == pytest.approx((1080 - 10) / 30)
    assert T.minute(t, NOW + dt.timedelta(minutes=31), settings.tank, fill=0.0, fill_set=True).cycle is t.cycle


@pytest.mark.parametrize(("lpm", "minutes", "shared", "full"), [
    (13, 6, True, False), (13, 20, True, False), (40, 9, True, False), (40, 10, True, True), (13, 6, False, True)])
def test_a_supply_meters_small_refill_is_the_houses_use(settings, lpm, minutes, shared, full):
    """750 L were booked out: from a meter that sees the house, under half of that neither fills nor teaches."""
    t = T.book(T.full(T.Tank(), NOW, settings.tank), "lawn", 30, 750)
    for i in range(minutes + 1):
        t = T.minute(t, NOW + i * H / 60, settings.tank, fill=lpm if i < minutes else 0.0, fill_set=True,
                     fill_shared=shared)
    assert (t.cycle is not None) is full and t.estimate_l == pytest.approx(2000 if full else 1250)
    assert t.cycle_booked_l == (0 if full else 750)


def feed(t, s, flows, start=0):
    for i, lpm in enumerate(flows):
        t = T.minute(t, NOW + (start + i) * H / 60, s, fill=lpm, fill_set=True, fill_shared=True)
    return t


def test_a_cycles_refills_are_judged_together(settings):
    """In pieces of 200 L, 750 booked: the second makes over half. No flow is learned from pieces: the first
    may have been the house's, and more may come."""
    t = T.book(T.full(T.Tank(), NOW, settings.tank), "lawn", 30, 750)
    t = feed(t, settings.tank, [20] * 10 + [0])
    assert t.cycle is None and t.refused == 1 and t.estimate_l == 1250
    t = feed(t, settings.tank, [20] * 10 + [0], 11)
    assert t.cycle.check is CycleCheck.IN_PIECES and t.cycle.flow_lpm is None and t.cycle.refill_l == 400
    assert t.estimate_l == 2000 and t.refused == 0


def test_only_one_refusal_counts_in_a_night(settings):
    """Showers after a refill that failed, all in one night, aren't three nights of small refills. And the third
    night's others are still refused: the repair it raises is there a day before a refill is taken."""
    s = settings.tank
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 60, 1500)
    for night in (1, 2, 3):
        for _ in range(4):
            t = feed(t, s, [20] * 6 + [0])
            t = dataclasses.replace(t, cycle_inflow_l=0.0)                 # each as small as the first
            assert (t.refused, t.estimate_l) == (night, 500)
        t = T.new_night(t)
    assert feed(t, s, [20] * 6 + [0]).estimate_l == 2000


def test_a_night_counts_once_though_the_tank_was_full_in_between(settings):
    t = dataclasses.replace(T.full(T.Tank(), NOW, settings.tank), refused=3)              # refills are taken again
    for _ in range(2):
        t = feed(T.book(t, "lawn", 60, 1500), settings.tank, [20] * 6 + [0])
        assert (t.refused, t.estimate_l) == (4, 2000)


@pytest.mark.parametrize("waited", [False, True])
def test_a_night_with_the_tank_overdue_counts_without_a_refill(settings, waited):
    """Counted at its reserve, no zone runs, so nothing refills: the nights count all the same. Overdue after a
    refused refill, or once a night waited for a tank whose float hasn't opened."""
    s = settings.tank
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 60, 1500)
    if not waited:
        t = feed(t, s, [20] * 6 + [0])
    got = []
    for _ in range(4):
        t = T.new_night(t, waited=waited)
        t = feed(t, s, [0] * 30)
        got.append(t.refused)
    assert got == ([1, 2, 3, 4] if waited else [2, 3, 4, 5]) and t.estimate_l == 500      # held, never resumed
    assert T.new_night(T.full(t, NOW, s), waited=waited).refused == t.refused              # Tank full: no more
    level = T.minute(t, NOW, s, level=(800, NOW), level_set=True)
    assert (level.refused, level.overdue) == (0, False)                                    # measured: over


def test_a_night_held_by_the_houses_assumed_use_counts(settings):
    """It draws the count to the reserve with no run booked: `empty` as the next night begins."""
    t = T.full(T.Tank(), NOW, settings.tank)
    assert T.new_night(t, waited=True, empty=True).refused == 1
    assert T.new_night(t, empty=True).refused == 0                                         # nothing was due


def test_a_night_that_didnt_wait_or_drew_nothing_isnt_overdue(settings):
    t = T.full(T.Tank(), NOW, settings.tank)
    assert T.new_night(t, waited=True).refused == 0
    t = T.book(t, "lawn", 30, 750)
    assert T.new_night(t).refused == 0
    assert T.new_night(T.new_night(t, waited=True)).refused == 1                           # a rainy week says nothing


def test_after_three_nights_of_small_refills_the_next_fills(settings):
    """And while they stay small, every one does; one that brings half says that the figures agree again."""
    s = settings.tank
    t = T.full(T.Tank(), NOW, s)
    refused = []
    for _ in range(6):
        t = feed(T.book(T.new_night(t), "lawn", 12, 720), s, [20] * 15 + [0])
        refused.append((t.refused, t.estimate_l))
    assert refused == [(1, 1280), (2, 560), (3, 0), (4, 2000), (5, 2000), (6, 2000)]
    assert t.cycle.flow_lpm == pytest.approx(25)               # and one alone teaches the zone's real flow
    t = feed(T.book(t, "lawn", 12, 480), s, [20] * 15 + [0])
    assert t.refused == 0 and t.estimate_l == 2000


@pytest.mark.parametrize(("estimate", "pieces"), [(60, 1), (55, 1), (120, 1), (25, 3), (60, 3)])
def test_a_right_meter_never_leaves_the_tank_stuck_below(settings, estimate, pieces):
    """Whatever the estimate, and in however many pieces the float refills it: the real tank is full after every run,
    and at most 3 nights go by before the count says so and stays with it. Only an estimate too high is told."""
    t = T.full(T.Tank(), NOW, settings.tank)
    counts, told = [], []
    for _ in range(8):
        t = T.book(T.new_night(t), "lawn", 12, 12 * estimate)                         # 300 L really
        t = feed(t, settings.tank, ([20] * (15 // pieces) + [0, 0]) * pieces)
        counts.append(t.estimate_l)
        told.append(t.refused >= T.REFUSED_MAX)
    assert min(counts[3:]) >= 1800, counts
    assert any(told) is (estimate > 50), told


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


@pytest.mark.parametrize(("rate", "band", "refills", "counted", "replayed_band"), [
    (40, 250, True, True, 250), (40, None, True, True, 1.0), (40, 0, True, True, 0),
    (None, None, False, False, None), (None, 250, False, False, 250), (0, 250, False, False, 250),
])
def test_a_replay_counts_only_a_tank_it_can_refill(settings, rate, band, refills, counted, replayed_band):
    from sprink_o_matic.core import sim
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate, float_band_l=band))
    r = sim.replayed(s)
    assert (s.tank_refills, r.has_tank, r.tank.float_band_l) == (refills, counted, replayed_band)
    assert sim.start(r, NOW.date(), NOW.tzinfo).tank.estimate_l == (2000 if counted else 0)
    none = dataclasses.replace(s, supply=dataclasses.replace(s.supply, type="unlimited"))
    assert sim.replayed(none) is none and not none.tank_refills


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
