import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import alerts
from sprink_o_matic.core import tank as T
from sprink_o_matic.core.model import Mode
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


@pytest.mark.parametrize("band", [None, 0])
def test_no_float_band_refills_as_soon_as_water_is_drawn(settings, band):
    s = dataclasses.replace(settings.tank, float_band_l=band, fill_lpm=40, house_on_tank=False)
    t = T.full(T.Tank(), NOW, s)
    assert T.assume_fill(t, NOW + dt.timedelta(minutes=1), 1, s) is t                    # full: nothing to do
    t = T.assume_fill(T.book(t, "lawn", 4, 100), NOW, 1, s)
    assert t.filling and t.estimate_l == 1940
    for i in range(3):
        t = T.assume_fill(t, NOW + (i + 1) * dt.timedelta(minutes=1), 1, s)
        assert 0 <= t.estimate_l <= 2000
    assert not t.filling and t.estimate_l == 2000
    empty = T.assume_fill(T.book(t, "lawn", 400, 9000), NOW, 1, s)                       # never under 0
    assert empty.estimate_l == 40


def test_no_assumption_without_a_rate(settings):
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


def test_a_silent_fill_sensor_holds_the_count_until_it_failed(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 40, 1000)               # 1000 L: the float is open
    t = T.minute(t, NOW, s, fill=None, fill_set=True)                    # stale or unavailable
    assert t.source is T.Source.NONE and t.calculated and not t.filling and t.estimate_l == 1000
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


def test_a_level_that_doesnt_move_while_a_zone_runs_10_minutes_is_not_trusted_until_it_does(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.Tank()
    for i in range(-20, 1):                                              # one that reports each minute
        t = T.minute(t, NOW + i * M, s, level=(1800.0, NOW + i * M), level_set=True)
    t = T.book(t, "lawn", 9, 225)
    t = T.minute(t, NOW + 9 * M, s, level=(1800.0, NOW + 9 * M), level_set=True)
    assert t.source is T.Source.LEVEL and t.estimate_l == 1800           # 9 minutes: still trusted
    t = T.book(t, "lawn", 1, 25)
    frozen = T.minute(t, NOW + 10 * M, s, level=(1800.0, NOW + 10 * M), level_set=True)
    assert frozen.level_frozen and frozen.source is T.Source.NONE and frozen.calculated
    assert frozen.estimate_l == 1800 - 25                                # holds from the last good reading
    same = T.minute(frozen, NOW + 11 * M, s, level=(1800.0, NOW + 11 * M), level_set=True)
    assert same.level_frozen and same.estimate_l == 1775
    moved = T.minute(same, NOW + 12 * M, s, level=(1700.0, NOW + 12 * M), level_set=True)
    assert moved.source is T.Source.LEVEL and moved.estimate_l == 1700 and moved.ran_min == 0
    night = T.new_night(same)                                    # a new night: its next report, whatever it says
    assert T.minute(night, NOW + 12 * M, s, level=(1800.0, NOW + 11 * M), level_set=True).level_frozen
    again = T.minute(night, NOW + 12 * M, s, level=(1800.0, NOW + 12 * M), level_set=True)
    assert again.source is T.Source.LEVEL and again.estimate_l == 1800 and not again.level_any


@pytest.mark.parametrize(("every", "level", "trusted"), [(1, 2000.0, False), (60, 2000.0, True), (60, 1200.0, False)])
def test_the_same_level_after_a_run_is_believed_only_if_it_may_have_filled_up_in_between(
        settings, every, level, trusted):
    """F-227: a level each hour may read full again after a run; one each minute can't have, nor one that reads low."""
    s = dataclasses.replace(settings.tank, capacity_l=2000, float_band_l=250, fill_lpm=40)
    t = T.Tank()
    for i in range(3):
        t = T.minute(t, NOW + i * every * M, s, level=(level, NOW + i * every * M), level_set=True)
    t = T.book(t, "lawn", 14, 350)
    before = T.minute(t, NOW + (3 * every - 1) * M, s, level=(level, NOW + 2 * every * M), level_set=True)
    assert before.estimate_l == level - 350                              # until its next report: less our run
    got = T.minute(before, NOW + 3 * every * M, s, level=(level, NOW + 3 * every * M), level_set=True)
    assert (got.source is T.Source.LEVEL, got.estimate_l == level) == (trusted, trusted)


def test_a_level_that_was_out_is_believed_whatever_it_says(settings):
    s = dataclasses.replace(settings.tank, capacity_l=2000, float_band_l=250, fill_lpm=40)
    t = T.minute(T.Tank(), NOW, s, level=(1200.0, NOW), level_set=True)
    t = T.minute(T.book(t, "lawn", 14, 350), NOW + M, s, level_set=True, down=True)
    assert t.level_frozen and t.estimate_l == 850
    t = T.minute(t, NOW + 2 * M, s, level=(1200.0, NOW + 2 * M), level_set=True)
    assert (t.source, t.estimate_l, t.ran_min) == (T.Source.LEVEL, 1200, 0)


@pytest.mark.parametrize(("shared", "level_set", "down", "drawn", "full"), [
    (False, False, False, 0, True), (True, False, False, 0, False), (False, True, False, 0, False),
    (False, False, True, 0, False), (False, False, False, 100, False)])
def test_a_flow_that_stopped_and_went_silent_left_the_tank_full(settings, shared, level_set, down, drawn, full):
    """F-227: a refill too small to count, seen since the last run. Not a shared meter's: that may be the house."""
    s = dataclasses.replace(settings.tank, capacity_l=2000, fill_lpm=40, house_lph=0)
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 14, 350, NOW)
    for i, flow in enumerate((5.0, 0.0)):
        t = T.minute(t, NOW + i * M, s, fill=flow, fill_set=True, fill_shared=shared)
    assert t.estimate_l == 1650
    t = T.book(t, "lawn", 4, drawn, NOW + 10 * M)
    t = T.minute(t, NOW + 7 * H, s, fill_set=True, fill_shared=shared, level_set=level_set, down=down)
    assert (t.estimate_l == 2000) is full and t.source is T.Source.NONE
    later = T.minute(t, NOW + 8 * H, dataclasses.replace(s, house_lph=20, house_on_tank=True), fill_set=True,
                     fill_shared=shared, level_set=level_set, down=down)
    assert later.full_at == t.full_at                                        # once: the house's draw comes off after


def test_a_level_is_not_distrusted_before_its_next_report_is_due(settings):
    """F-227: hourly, and 20 minutes of runs since: it counts, less the runs, until its report is overdue."""
    s = dataclasses.replace(settings.tank, capacity_l=2000, fill_lpm=40, float_band_l=250, house_lph=0)
    t = T.Tank()
    for i in range(4):
        t = T.minute(t, NOW + i * H, s, level=(1990.0 - i, NOW + i * H), level_set=True)
    t = T.book(t, "lawn", 20, 500, NOW + 3 * H + 30 * M)
    last = (1987.0, NOW + 3 * H)
    early = T.minute(t, NOW + 3 * H + 59 * M, s, level=last, level_set=True)
    assert (early.source, early.estimate_l, early.calculated) == (T.Source.LEVEL, 1487, False)
    late = T.minute(t, NOW + 4 * H, s, level=last, level_set=True)
    assert (late.source, late.estimate_l, late.calculated) == (T.Source.NONE, 1487, True)


def test_the_level_wins_then_the_flow_then_the_count_holds(settings):
    s = dataclasses.replace(settings.tank, float_band_l=500, fill_lpm=40)
    t = T.book(T.full(T.Tank(), NOW, s), "lawn", 40, 1000)
    both = dict(level_set=True, fill_set=True)
    by_level = T.minute(t, NOW, s, level=(1200.0, NOW), fill=20.0, **both)
    assert by_level.source is T.Source.LEVEL and by_level.estimate_l == 1200
    by_flow = T.minute(t, NOW, s, level=None, fill=20.0, **both)         # the level stale: the flow counts
    assert by_flow.source is T.Source.FLOW and by_flow.calculated and by_flow.estimate_l == 1000
    none = T.minute(t, NOW, s, level=None, fill=None, **both)          # held, until they failed
    assert none.source is T.Source.NONE and none.calculated and none.estimate_l == 1000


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
    (40, 250, True, True, 250), (40, None, True, True, None), (40, 0, True, True, 0),
    (None, None, False, False, None), (None, 250, False, False, 250), (0, 250, False, False, 250),
])
def test_a_replay_counts_only_a_tank_it_can_refill(settings, rate, band, refills, counted, replayed_band):
    from sprink_o_matic.core import sim
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate, float_band_l=band))
    r = S.replayed(s)
    assert (s.tank_refills, r.has_tank, r.tank.float_band_l) == (refills, counted, replayed_band)
    assert sim.start(r, NOW.date(), NOW.tzinfo).tank.estimate_l == (2000 if counted else 0)
    none = dataclasses.replace(s, supply=dataclasses.replace(s.supply, type="unlimited"))
    assert S.replayed(none) is none and not none.tank_refills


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


@pytest.mark.parametrize(("source", "rate", "band", "refills"), [
    ("level", None, None, True), ("flow", None, None, True), ("level", 40, None, True), ("level", 40, 250, True),
    ("rate", 40, 250, True), ("rate", 40, None, True), ("rate", 40, 0, True),
    ("none", None, None, False),                                 # Live counts it so too: only the button fills it
    ("rate", None, 250, False),
])
def test_paper_waters_like_live_on_the_same_tank(settings, source, rate, band, refills):
    """A dry run's plan and its night, for a tank that holds one pass: with a sensor on the real tank they
    go on, as Live does when it sees the refill; without one, only where Live's own count refills. Live's plan
    refills by the rate, whatever the band and the sensor, and counts on no refill that only a sensor would see."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate, float_band_l=band))
    st = S.new(s, NOW)
    st = dataclasses.replace(st, tank=dataclasses.replace(T.full(st.tank, NOW, s.tank), source=T.Source(source)),
                             deficits={"lawn": 9.0, "verge": 9.0})
    for mode, goes_on in ((Mode.DRY_RUN, refills), (Mode.LIVE, bool(rate))):
        p = S.plan(dataclasses.replace(st, mode=mode), s, NOW, (NOW, NOW + dt.timedelta(hours=8)), S.Outlook())
        assert (sum(p.summary.delivered_l.values()) > 1000) is goes_on
    paper = S.on_paper(s, st.tank)
    assert paper.has_tank is (not (source in ("level", "flow") and rate is None))
    drawn = dataclasses.replace(st, dry_tank=T.book(st.tank, "lawn", 24.0, 600.0))
    for i in range(30):
        drawn = S.tank_minute(drawn, s, NOW + dt.timedelta(minutes=i), level_set=source == "level",
                              fill_set=source == "flow")                         # quiet: it reports only its changes
    assert (S.tank_now(paper, drawn.dry_tank, NOW)[0] >= 1000) is refills


@pytest.mark.parametrize("sensor", ["level", "fill"])
@pytest.mark.parametrize(("rate", "band", "assumed"), [(40, 250, True), (40, 0, True), (40, None, True),
                                                       (None, 250, False), (None, None, False)])
def test_an_unavailable_sensor_leaves_the_tank_to_its_fill_rate_or_holds_the_count(settings, sensor, rate, band,
                                                                                   assumed):
    """F-227: unavailable, the count holds for a quarter of an hour; then it goes on from there by the fill rate,
    whatever the band, or holds with no rate. Either is told from that minute on, until a sensor counts again."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate, float_band_l=band,
                                                               house_on_tank=False))
    st = dataclasses.replace(S.new(s, NOW), mode=Mode.LIVE, deficits={"lawn": 9.0, "verge": 9.0},
                             tank=dataclasses.replace(T.full(T.Tank(), NOW, s.tank), estimate_l=1700.0))
    on = {"level": {"level": (1700.0, NOW), "level_set": True}, "fill": {"fill": 0.0, "fill_set": True}}[sensor]
    st = dataclasses.replace(S.tank_minute(st, s, NOW, **on), dry_tank=st.tank)
    st = dataclasses.replace(st, dry_tank=dataclasses.replace(st.tank, estimate_l=300.0))
    said, kind = [], "tank_assumed" if assumed else "tank_held"
    for i in range(1, 21):
        st = S.tank_minute(st, s, NOW + i * M, **{f"{sensor}_set": True}, down=True)
        said.append(S.tank_failure(st, s))
    assert st.tank.calculated and st.tank.estimate_l == (1900 if assumed else 1700) and T.held(st.tank) is not assumed
    assert st.dry_tank.estimate_l == (1100 if assumed else 300)                     # a copy goes by the rate throughout
    assert said == [None] * 15 + [(kind, NOW + M)] * 5
    assert S.tank_failure(dataclasses.replace(st, mode=Mode.OFF), s) is None
    assert S.on_paper(s, st.tank) is s
    st = S.tank_full(st, s, NOW)                                                    # counted full: still unavailable
    assert S.tank_failure(st, s) == (kind, NOW + M)
    back = S.tank_minute(st, s, NOW + 21 * M, **(on | {"level": (1700.0, NOW + 21 * M)} if sensor == "level" else on))
    assert S.tank_failure(back, s) is None and not back.tank.calculated


def watered_days(settings, sensor, *, band=250.0, real_band=250.0, rate=40.0, house=0.0, over=1.0, every=0, step=1,
                 fails=None, fail_h=None, back_h=None, days=5, runs=6, reserve=1000,
                 count=None):
    """Live, `days` days of a real 2000 L tank, its float opening `real_band` L down (`rate` L/min), its house drawing
    `house` L/h, and each night, an hour in, `runs` runs of 14 min (less when the count holds less, 3 at least), booked
    at 25 L/min, really 25 / `over`. The sensor reports every `every` minutes (0: only its changes), a level in steps
    of `step` L. At hour `fail_h` the float sticks shut, and the sensor goes `quiet` (still available), is `stuck` (the
    same report over and over) or still `works`; from hour `back_h` on it works again.
    `count`: called each minute with the state and what the sensor shows. Yields each minute: its number, the
    state's failure, the real litres.
    """
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(
        settings.tank, capacity_l=2000, reserve_l=reserve, fill_lpm=rate, float_band_l=band, house_on_tank=True,
        house_lph=house))
    st = dataclasses.replace(S.tank_full(S.new(s, NOW), s, NOW), mode=Mode.LIVE)
    real, opened, shown, at, ends, minutes = 2000.0, False, None, NOW, None, 0
    for i in range(days * 1440):
        now, failed = NOW + i * M, fails is not None and i >= fail_h * 60
        real = max(real - house / 60 - (25 / over if ends else 0), 0.0)
        opened = not failed and (opened or real <= 2000 - real_band)
        came = min(rate * opened, 2000 - real)
        real += came
        reads = min(round(real / step) * step, 2000) if sensor == "level" else round(came, 1)
        opened = opened and real < 2000
        broken = failed and (back_h is None or i < back_h * 60)
        if not (broken and fails == "quiet") and (i % every == 0 if every else
                                                  reads != shown or i == (back_h or -1) * 60):
            shown, at = shown if broken and fails == "stuck" else reads, now
        fresh = now - at < dt.timedelta(hours=6)
        st = S.tank_minute(st, s, now, running=ends is not None, **(
            {"level": (float(shown), at) if fresh else None, "level_set": True} if sensor == "level"
            else {"fill": shown if fresh else None, "fill_at": at, "fill_set": True}))
        if ends and i >= ends:
            st = dataclasses.replace(st, tank=T.book(st.tank, "lawn", minutes, 25.0 * minutes, now))
            ends = None
        elif not ends and i % 1440 == 60:
            st = dataclasses.replace(st, tank=T.new_night(st.tank))
        if not ends and i % 1440 >= 60 and (i % 1440 - 60) % 45 == 0 and (i % 1440 - 60) // 45 < runs \
                and (minutes := min(int(S.night_water(st, s, now)[0] // 25), 14)) >= 3:
            ends = i + minutes
        if count:
            count(st, shown, at == now)
        yield i, S.tank_failure(st, s), real


@pytest.mark.parametrize("sensor", ["level", "fill"])
@pytest.mark.parametrize(("house", "over", "band", "runs"), [
    (0, 1, 250, 0), (20, 1, 250, 0), (0, 1, 250, 6), (20, 1, 250, 6),      # nobody waters; and five nights
    (0, 2, 250, 1), (0, 2, 250, 6), (20, 1, 250, 1),                       # estimates twice the real flow; one run
    *((house, over, None, runs) for house in (0, 20) for over in (1, 2) for runs in (0, 1, 6)),   # no band: a band of 0
])
def test_a_working_sensor_that_reports_only_changes_is_never_a_failure(settings, sensor, house, over, band, runs):
    """F-227: silent for days on a full tank, or between refills: it has nothing to say, and no minute warns."""
    days = list(watered_days(settings, sensor, house=house, over=over, band=band, runs=runs))
    assert [i for i, told, _ in days if told] == [] and min(real for *_, real in days) > 0


@pytest.mark.parametrize("house", [0, 20])
@pytest.mark.parametrize(("sensor", "how"), [
    *(("level", {"every": m}) for m in (1, 5, 15, 30, 60)), *(("fill", {"every": m}) for m in (1, 15, 60)),
    ("level", {"step": 200}), ("level", {"step": 200, "every": 1}), ("level", {"step": 200, "every": 60}),
    ("level", {"step": 500, "band": 550, "real_band": 550}),
    ("level", {"every": 15, "rate": 10}), ("level", {"every": 60, "rate": 10}), ("level", {"rate": 10}),
    ("fill", {"band": 0, "real_band": 50}), ("fill", {"band": 0, "real_band": 0.5}),
    ("level", {"band": 0, "real_band": 50}),
    *(("level", {"every": m, "rate": 10, "band": 0, "real_band": 50}) for m in (60, 90)),
    ("level", {"every": 30, "rate": 10, "band": 400, "real_band": 400}),             # falls for hours, slower to fill
    ("fill", {"rate": 10, "over": 2, "band": 0, "real_band": 50}),                   # under the refill rate all along
    *(("level", {"every": m, "band": None, "real_band": 50}) for m in (1, 15, 60)),        # no band: a band of 0
    ("fill", {"every": 60, "band": None, "real_band": 50}),
    ("level", {"every": 90, "rate": 10, "band": None, "real_band": 50}),
])
def test_a_working_sensor_that_reports_seldom_or_in_big_steps_is_never_a_failure(settings, sensor, how, house):
    """F-227: a refill can come and go between two reports, or never move a level that shows only big steps."""
    days = list(watered_days(settings, sensor, house=house, **how))
    assert [i for i, told, _ in days if told] == [] and min(real for *_, real in days) > 0


@pytest.mark.parametrize("sensor", ["level", "fill"])
@pytest.mark.parametrize(("band", "kind"), [(250, "tank_assumed"), (0, "tank_assumed"), (None, "tank_assumed")])
@pytest.mark.parametrize("fail_h", [20, 26.5])                              # by day, on a full tank; amid the night
def test_a_sensor_that_stops_reporting_is_told_once_the_runs_should_have_shown_a_refill(settings, sensor, band, kind,
                                                                                       fail_h):
    """F-227: still available, but the zones draw and it shows no refill: told in the first night it is silent."""
    days = list(watered_days(settings, sensor, band=band, house=20, fails="quiet", fail_h=fail_h))
    first = next(i for i, told, _ in days if told)
    assert all(told and told[0] == kind for i, told, _ in days if i >= first)
    assert fail_h * 60 < first <= (24 + 24 * (fail_h > 24)) * 60 + 60 + 4 * 45


@pytest.mark.parametrize("fail_h", [20, 48])
@pytest.mark.parametrize(("sensor", "fails", "how"), [
    *(("level", "quiet", {"every": m}) for m in (1, 15, 60)), ("level", "quiet", {"step": 200}),
    ("level", "quiet", {"step": 200, "every": 1}), ("level", "quiet", {"rate": 10}), ("fill", "quiet", {"every": 60}),
    ("level", "stuck", {"every": 1}), ("level", "stuck", {"every": 1, "step": 200}),      # reports, and never moves
])
def test_a_sensor_that_reports_seldom_or_in_big_steps_is_told_too_when_it_fails(settings, sensor, fails, how, fail_h):
    """F-227: the night it matters, whatever the sensor's habits."""
    first = next(i for i, told, _ in watered_days(settings, sensor, fails=fails, fail_h=fail_h, **how) if told)
    night = 24 * 60 if fail_h == 20 else 48 * 60
    assert night + 60 < first <= night + 60 + 6 * 45


@pytest.mark.parametrize(("level", "band", "told"), [(1400, 250, True), (1600, 250, False), (1400, None, True),
                                                     (1550, None, False), (1550, 0, True), (1700, 0, False)])
def test_a_level_that_went_quiet_on_a_low_tank_is_told_before_anything_is_drawn(settings, level, band, told):
    """F-227: twice the band down (or a level's own unknown step, a tenth of the tank): it was filling, and the sensor
    didn't show it. Told as soon as the last report is past its age limit."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(
        settings.tank, capacity_l=2000, reserve_l=1000, fill_lpm=40, float_band_l=band, house_lph=0))
    st = dataclasses.replace(S.new(s, NOW), mode=Mode.LIVE)
    for i in range(6 * 60 + 17):
        st = S.tank_minute(st, s, NOW + i * M, level=(float(level), NOW) if i <= 360 else None, level_set=True)
        assert i < 360 + 16 or bool(S.tank_failure(st, s)) is told
        assert i >= 360 + 16 or S.tank_failure(st, s) is None


def test_how_a_sensor_reports_is_learnt_from_its_reports(settings):
    s = dataclasses.replace(settings.tank, capacity_l=2000, fill_lpm=40, float_band_l=250)
    h = T.hear(T.Heard(), 2000.0, NOW)
    assert (h.every_min, T.step_l(h, s)) == (360, 200)                                 # heard once: seldom, coarse
    for i in range(1, 12):
        h = T.hear(h, 2000.0 - 30 * (i % 2), NOW + i * 30 * M)
    h = T.hear(h, 2000.0, NOW + 11 * 30 * M + M)                                       # a reconnection's extra report
    assert (h.every_min, T.step_l(h, s)) == (30, 30)
    assert T.hear(h, 2000.0, h.at) == h                                                # the same report again
    for i in range(1, 60):                                                             # its habits changed: relearnt
        h = T.hear(h, 2000.0 - 100 * (i % 2), h.at + H)
    assert (h.every_min, T.step_l(h, s)) == (60, 100) and len(h.gaps) == len(h.steps) == T.HEARD_KEPT


def test_a_flow_is_heard_when_it_was_reported_not_when_it_is_read(settings):
    """A flow that reports each hour is read every minute: one gap of an hour, not 60 of a minute."""
    from sprink_o_matic.core import state as S
    st = S.new(settings, NOW)
    for i in range(121):
        st = S.tank_minute(st, settings, NOW + i * M, fill=0.0, fill_at=NOW + i // 60 * H, fill_set=True)
    assert st.tank.fill_heard.gaps == (60, 60) and st.tank.fill_heard.at == NOW + 2 * H


@pytest.mark.parametrize(("sensor", "every", "value", "drawn"), [
    ("level", 1, 1900.0, 600), ("level", 60, 1900.0, 0),       # unchanged: only one that can miss a refill has answered
    ("level", 1, 1800.0, 0),                                   # it moved
    ("fill", 1, 0.0, 600), ("fill", 60, 0.0, 0), ("fill", 1, 5.0, 0),
])
def test_what_a_report_answers_for(settings, sensor, every, value, drawn):
    """F-227: 600 L drawn since it last answered, then one more report."""
    s = dataclasses.replace(settings.tank, capacity_l=2000, fill_lpm=40, float_band_l=250)
    last = T.Heard(1900.0 if sensor == "level" else 0.0, NOW, (float(every),) * 5, (10.0,))
    t = dataclasses.replace(T.full(T.Tank(), NOW, s), drawn_l=600.0, **{f"{sensor}_heard": last})
    now = NOW + every * M
    got = T.listen(t, now, s, level=(value, now) if sensor == "level" else None,
                   fill=(value, now) if sensor == "fill" else None)
    assert got.drawn_l == drawn


def test_the_failures_clocks_are_kept_by_what_failed(settings):
    """A sensor silent since noon that then goes unavailable has failed since then: another failure, another time."""
    s = dataclasses.replace(settings.tank, fill_lpm=40, float_band_l=250)
    t = dataclasses.replace(T.full(T.Tank(), NOW, s), drawn_l=499.0)
    for i in range(20):
        t = T.minute(t, NOW + i * M, s, fill_set=True)
    assert t.silence == T.Silence(since=NOW)                                  # 499 L booked may be under 250 real
    t = dataclasses.replace(t, drawn_l=500.0)
    for i in range(20, 60):
        t = T.minute(t, NOW + i * M, s, fill_set=True, down=i >= 40)
        assert t.silence.told == (None if i < 35 else NOW if i < 55 else NOW + 40 * M)
    assert T.minute(t, NOW + 60 * M, s, fill=0.0, fill_set=True).silence == T.Silence()
    assert T.minute(t, NOW + 60 * M, s, fill=s.refill_lpm, fill_set=True).silence == T.Silence()


def test_only_the_part_of_a_run_after_the_refill_showed_is_unanswered(settings):
    """A run is booked once it ends, and the refill it caused may have shown, and even ended, during it."""
    t = T.answered(T.full(T.Tank(), NOW, settings.tank), NOW + 10 * M)
    assert T.book(t, "lawn", 14, 350, NOW + 14 * M).drawn_l == 100
    assert T.book(t, "lawn", 14, 350, NOW + 10 * M).drawn_l == 0


@pytest.mark.parametrize(("over_l", "told"), [(74, True), (76, False)])
def test_a_held_count_that_no_longer_holds_the_shortest_run_is_told(settings, over_l, told):
    """F-227: a night never draws the last litres above the reserve, so under a run of `run_min` (3 min at 25 L/min)
    the watering has stopped. The sensor is only silent, not unavailable, and there is no rate to go on by."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=None, float_band_l=None,
                                                               house_lph=0))
    st = dataclasses.replace(S.new(s, NOW), mode=Mode.LIVE, tank=dataclasses.replace(
        T.full(T.Tank(), NOW, s.tank), estimate_l=s.tank.reserve_l + over_l))
    for i in range(16):
        st = S.tank_minute(st, s, NOW + i * M, fill_set=True)
    assert S.tank_failure(st, s) == (("tank_held", NOW) if told else None)


@pytest.mark.parametrize("house", [0, 20])
@pytest.mark.parametrize("how", [{"every": 60}, {"step": 200}, {"step": 500, "every": 15}])
def test_with_an_empty_band_a_coarse_level_that_fails_is_told_before_the_tank_is_dry(settings, how, house):
    """F-071: its steps say nothing of a small refill, so what tells is that the zones drew all the water above the
    reserve since it last showed anything: what a held count, which stopped the watering there, was told by."""
    told = dry = None
    for i, failed, real in watered_days(settings, "level", band=None, fails="quiet", fail_h=20, house=house, days=2,
                                        **how):
        told, dry = told or (failed and i), dry or (real <= 0 and i)
    assert told and dry and told < dry


@pytest.mark.parametrize(("sensor", "fails"), [("level", "quiet"), ("fill", "quiet"), ("level", "stuck")])
def test_an_empty_float_band_is_a_band_of_0_with_a_sensor_too(settings, sensor, fails):
    """F-071: the tank and the nights are the same minute by minute, before and after the sensor fails. Only the proof
    that it failed may take longer: what the float needs isn't known."""
    how = dict(house=20, real_band=50, every=1 if fails == "stuck" else 0, fails=fails, fail_h=20, days=3)
    empty, zero = (list(watered_days(settings, sensor, band=b, **how)) for b in (None, 0))
    assert [real for *_, real in empty] == [real for *_, real in zero]
    told = [next(i for i, failed, _ in days if failed) for days in (empty, zero)]
    assert told[0] >= told[1] and empty[-1][1] == zero[-1][1]


def test_the_fallback_starts_from_the_last_reading_and_never_passes_the_tanks_size(settings):
    """F-071: 1500 L read, then nothing: held for a quarter of an hour, then it fills from there at 40 L/min, up to the
    2000 L it holds, and a reading that comes back counts at once, however far under."""
    s = dataclasses.replace(settings.tank, fill_lpm=40, float_band_l=None, house_lph=0)
    t = T.minute(T.full(T.Tank(), NOW, s), NOW, s, level=(1500.0, NOW), level_set=True)
    got = []
    for i in range(1, 31):
        t = T.minute(t, NOW + i * M, s, level_set=True, down=True)
        got.append(t.estimate_l)
    assert got == [min(1500 + 40 * max(i - 15, 0), 2000) for i in range(1, 31)] and t.silence.told == NOW + M
    t = T.minute(t, NOW + 31 * M, s, level=(700.0, NOW + 31 * M), level_set=True)
    assert (t.estimate_l, T.available_l(t, NOW + 31 * M, s)) == (700, 0)
    assert (t.source, t.silence) == (T.Source.LEVEL, T.Silence())


@pytest.mark.parametrize(("rate", "under_way", "named"), [(40, True, True), (40, False, False), (None, True, False)])
def test_a_night_keeps_that_its_tank_was_in_fallback_though_the_sensor_came_back(settings, rate, under_way, named):
    from sprink_o_matic.core import night as N
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate, float_band_l=None))
    st = dataclasses.replace(S.tank_full(S.new(s, NOW), s, NOW), mode=Mode.LIVE, night=N.NightState(
        NOW.date(), NOW + 5 * H, phase=N.Phase.WAITING if under_way else N.Phase.DONE))
    for i in range(20):
        assert not st.night.tank_fallback or i > 15
        st = S.tank_minute(st, s, NOW + i * M, level_set=True, down=True)
    st = S.tank_minute(st, s, NOW + H, level=(1500.0, NOW + H), level_set=True)
    assert S.tank_failure(st, s) is None and st.night.tank_fallback is named
    done, acts = N.cut(st.night, NOW + H, N.Stop.MODE_CHANGED) if under_way else (None, ())
    assert [a.summary.tank_fallback for a in acts if isinstance(a, N.Finished)] == [named] * under_way


@pytest.mark.parametrize("fail_h", [16, 25 + 40 / 60])                                 # the day before; amid the night
@pytest.mark.parametrize("band", [None, 0, 250])
@pytest.mark.parametrize("every", [0, 1, 5, 10, 15, 30, 60, 120, 240])
def test_a_working_level_never_lets_the_pump_run_dry_when_the_mains_fail(settings, every, band, fail_h):
    """F-227: whatever its pace, its reading beats the assumed refill, and between two reports nothing is assumed."""
    days = watered_days(settings, "level", every=every, band=band, reserve=500, fails="works", fail_h=fail_h)
    assert min(real for *_, real in days) > 0


@pytest.mark.parametrize("every", [0, 1, 15, 60])
def test_a_level_that_comes_back_counts_at_once(settings, every):
    """F-071: quiet amid a night whose mains failed, then back: its first report is the count, and ends the fallback."""
    seen = []
    for _ in watered_days(settings, "level", every=every, band=None, reserve=500, fails="quiet", fail_h=25 + 40 / 60,
                          back_h=29, days=2, count=lambda st, shown, new: seen.append((st, shown, new))):
        pass
    i = next(i for i, (*_, new) in enumerate(seen) if new and i >= 29 * 60)
    st, shown, _ = seen[i]
    assert st.tank.source is T.Source.LEVEL and st.tank.silence == T.Silence()
    assert T.level_l(st.tank, NOW + i * M, settings.tank) <= shown < 1400


@pytest.mark.parametrize("how", [
    *({"every": m, "fails": f} for m in (0, 1, 15, 60, 240) for f in ("quiet", "stuck", "works", None)), {"step": 500}])
@pytest.mark.parametrize("sensor", ["level", "fill"])
def test_the_rate_counts_exactly_while_the_warning_shows(settings, sensor, how):
    """F-071: never a refill assumed with nothing said, and never the warning gone while it still is."""
    seen = []
    for _, told, _ in watered_days(settings, sensor, band=None, fail_h=25 + 40 / 60 if how.get("fails") else None,
                                   back_h=80, **how, count=lambda st, *_: seen.append(st.tank)):
        assert (seen[-1].source is T.Source.RATE) is (told is not None and told[0] == "tank_assumed")
        assert T.held(seen[-1]) or told is None or told[0] == "tank_assumed"


@pytest.mark.parametrize("every", [0, 1, 15, 30, 60, 90, 120, 150, 240])
@pytest.mark.parametrize("band", [None, 250])
def test_a_healthy_level_keeps_all_its_litres_whatever_its_pace(settings, every, band):
    """Each night's four runs of 14 minutes are watered whole, and there is never a warning."""
    ran = []
    for i, told, _ in watered_days(settings, "level", every=every, band=band, reserve=500, runs=4, days=4,
                                   count=lambda st, *_: ran.append(sum(st.tank.cycle_minutes.values()))):
        assert told is None
        assert i % 1440 != 1439 or ran[-1] == (i // 1440 + 1) * 4 * 14


@pytest.mark.parametrize("how", [{"step": 200, "band": 0, "real_band": 120},
                                 {"every": 10, "rate": 10, "band": 400, "real_band": 400, "step": 400}])
def test_a_level_coarser_than_the_refills_can_be_warned_about_and_never_runs_the_pump_dry(settings, how):
    """A known limit (F-071): its steps show neither the refill nor its lack, so its count sinks to the reserve."""
    days = list(watered_days(settings, "level", **how))
    assert any(told for _, told, _ in days) and min(real for *_, real in days) > 0


@pytest.mark.parametrize(("level", "band", "full_since", "kind"), [
    (1400, None, False, "tank_held_low"), (1450, None, False, "tank_assumed"), (1400, None, True, "tank_assumed"),
    (550, 1000, False, "tank_held_low")])                              # by the reserve, though that float opens late
@pytest.mark.parametrize("mode", [Mode.LIVE, Mode.DRY_RUN])
def test_a_tank_last_seen_low_is_held_not_assumed(settings, level, band, full_since, kind, mode):
    """F-071: the one exception to going on by the rate: what the sensor last said is that the tank wasn't filling. Its
    plan doesn't refill either."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(
        settings.tank, capacity_l=2000, reserve_l=500, fill_lpm=40, float_band_l=band, house_lph=0, house_on_tank=True))
    st = dataclasses.replace(S.new(s, NOW), mode=mode, deficits={"lawn": 30.0, "verge": 30.0})
    st = S.tank_minute(st, s, NOW, level=(float(level), NOW), level_set=True)
    if full_since:
        st = S.tank_full(st, s, NOW + M)
    count = st.tank.estimate_l
    for i in range(2, 60):
        st = S.tank_minute(st, s, NOW + i * M, level_set=True, down=True)
    assert S.tank_failure(st, s)[0] == kind and (st.tank.estimate_l == count or kind == "tank_assumed")
    assert dict(alerts.tank_warnings(st, s, None))[kind].get("read") == (
        f"{level}" if kind == "tank_held_low" else None)
    got = S.plan(st, s, NOW + H, (NOW + H, NOW + 9 * H), S.Outlook()).summary.delivered_l
    assert (sum(got.values()) <= max(count - 500, 0)) is (kind == "tank_held_low")


# ---- Tank full against a sensor (F-071) --------------------------------------------------------------

def _pressed(settings, reads=1000.0, every=10, *, step=1, rate=40, band=250, fill_set=False, silent=False, quiet_min=0):
    """A 2000 L tank whose level reports each `every` minutes and reads about `reads`, and Tank full pressed
    `quiet_min` minutes after its last report. Gives the settings, the state, the press, and the last report."""
    from sprink_o_matic.core import state as S
    s = dataclasses.replace(settings, tank=dataclasses.replace(
        settings.tank, capacity_l=2000, reserve_l=500, fill_lpm=rate, float_band_l=band, house_lph=0))
    st = dataclasses.replace(S.new(s, NOW), mode=Mode.LIVE)
    for i in range(5):
        at = NOW + i * every * M
        last = (reads + i % 2 * step, at)
        st = S.tank_minute(st, s, at, level=last, level_set=True)
    press = at + quiet_min * M
    st = S.tank_full(st, s, press, level=None if silent else last, fill_set=fill_set)
    return s, st, press, last


@pytest.mark.parametrize(("how", "kind", "source"), [
    ({}, "tank_ignored", T.Source.RATE), ({"rate": None}, "tank_ignored_held", T.Source.NONE),
    ({"rate": None, "fill_set": True}, "tank_ignored_flow", T.Source.FLOW)])
def test_tank_full_against_a_low_reading_ignores_the_sensor_until_it_is_heeded(settings, how, kind, source):
    """F-071, the owner's: the count is his full tank and goes on as if no level were set, whatever it says next."""
    from sprink_o_matic.core import state as S
    s, st, press, last = _pressed(settings, **how)
    assert st.tank.ignored.since == press and st.tank.ignored.read_l == last[0]
    fill = {"fill": 0.0, "fill_at": press, "fill_set": True} if how.get("fill_set") else {}
    for i in range(1, 60):
        now = press + i * M
        last = (1000.0 + i % 3, now) if i % 10 == 0 else last
        st = S.tank_minute(st, s, now, level=last, level_set=True, **fill)
        assert S.tank_ignored(st, s) == kind and S.tank_failure(st, s) is None
    assert (st.tank.source, st.tank.estimate_l) == (source, 2000)
    st = dataclasses.replace(st, tank=T.book(st.tank, "lawn", 20, 500, now))
    after = S.tank_minute(st, s, now + M, level=last, level_set=True, **fill)
    assert after.tank.estimate_l == (1540 if source is T.Source.RATE else 1500)
    assert S.tank_ignored(dataclasses.replace(after, mode=Mode.OFF), s) == kind          # how the install stands
    used = S.tank_minute(dataclasses.replace(after, tank=T.heed(after.tank)), s, now + 2 * M, level=last,
                         level_set=True)
    assert (used.tank.source, used.tank.estimate_l, used.tank.ignored) == (T.Source.LEVEL, last[0], None)
    gone = S.tank_minute(after, s, now + 2 * M, level=None, level_set=False)             # the sensor removed
    assert gone.tank.ignored is None


@pytest.mark.parametrize(("how", "why"), [
    ({"reads": 1990.0}, "agrees"), ({"reads": 1755.0}, "within the float's band and its step"),
    ({"silent": True}, "unavailable")])
def test_tank_full_ignores_no_sensor_that_agrees_or_is_silent(settings, how, why):
    s, st, press, last = _pressed(settings, **how)
    assert st.tank.ignored is None and st.tank.estimate_l == 2000, why


def test_a_reading_past_the_band_and_the_step_contradicts_tank_full(settings):
    assert _pressed(settings, reads=1747.0)[1].tank.ignored and not _pressed(settings, reads=1750.0)[1].tank.ignored
    assert not _pressed(settings, reads=1705.0, band=None)[1].tank.ignored     # the float's need isn't known: 15%


def test_a_coarse_sensor_contradicts_tank_full_only_past_its_step(settings):
    assert not _pressed(settings, reads=1600.0, step=200)[1].tank.ignored
    assert _pressed(settings, reads=1500.0, step=200)[1].tank.ignored


def test_a_sensor_quiet_at_a_low_value_or_stuck_at_one_is_ignored_while_it_still_counts_or_reports(settings):
    """One that reports only its changes counts the tank for hours without a word; a stuck one reports, not trusted."""
    from sprink_o_matic.core import state as S
    assert _pressed(settings, quiet_min=180)[1].tank.ignored
    s, st, press, last = _pressed(settings, reads=1700.0, every=5)
    st = dataclasses.replace(st, tank=T.book(T.heed(st.tank), "lawn", 14, 350, press + 15 * M))
    st = dataclasses.replace(st, tank=dataclasses.replace(st.tank, level_any=False))
    for i in (20, 30):
        st = S.tank_minute(st, s, press + i * M, level=(1700.0, press + i * M), level_set=True)
    assert T.held(st.tank)
    assert S.tank_full(st, s, press + 31 * M, level=(1700.0, press + 30 * M)).tank.ignored


def test_an_ignored_sensor_stuck_where_the_count_comes_to_doesnt_seem_to_work(settings):
    from sprink_o_matic.core import state as S
    s, st, press, last = _pressed(settings, rate=None)
    st = dataclasses.replace(st, tank=T.book(st.tank, "lawn", 40, 1000, press + 40 * M))
    st = S.tank_minute(st, s, press + H, level=(1001.0, press + H), level_set=True)
    assert st.tank.estimate_l == 1000 and S.tank_ignored(st, s) == "tank_ignored_held"


def test_tank_full_after_a_low_reading_and_silence_goes_on_by_the_rate_until_the_next_report(settings):
    """F-071: the way out of the hold (`tank_held_low`): fallback mode, and the sensor isn't ignored."""
    from sprink_o_matic.core import state as S
    s, st, press, last = _pressed(settings, reads=1000.0)
    st = dataclasses.replace(st, tank=T.heed(st.tank))                                     # as if it was never pressed
    st = S.tank_minute(st, s, press, level=(1000.0, press), level_set=True)
    st = dataclasses.replace(st, tank=T.book(st.tank, "lawn", 12, 300, press + 12 * M))
    for i in range(12, 60):
        st = S.tank_minute(st, s, press + i * M, level=(1000.0, press), level_set=True)
    assert S.tank_failure(st, s)[0] == "tank_held_low" and st.tank.estimate_l == 700
    st = S.tank_full(st, s, press + H, level=(1000.0, press))
    assert st.tank.ignored is None
    st = S.tank_minute(st, s, press + H + M, level=(1000.0, press), level_set=True)
    assert S.tank_failure(st, s)[0] == "tank_assumed" and st.tank.source is T.Source.RATE
    st = S.tank_minute(st, s, press + H + 2 * M, level=(990.0, press + H + 2 * M), level_set=True)
    assert (st.tank.source, st.tank.estimate_l) == (T.Source.LEVEL, 990) and S.tank_failure(st, s) is None


@pytest.mark.parametrize(("after_min", "reads", "kind"), [
    (10, 1995.0, None),                       # full with its next report: it was only late to say so
    (24, 1995.0, None), (26, 1995.0, "tank_ignored_again"),     # past its usual time: only the settings end it
    (10, 1100.0, "tank_ignored"), (300, 1100.0, "tank_ignored")])
def test_a_sensor_that_agrees_with_its_next_report_was_fine_a_later_one_only_seems_to_work(
        settings, after_min, reads, kind):
    from sprink_o_matic.core import state as S
    s, st, press, last = _pressed(settings)
    at = press + after_min * M
    st = S.tank_minute(st, s, at, level=(reads, at), level_set=True)
    assert S.tank_ignored(st, s) == kind
    assert (st.tank.source, st.tank.estimate_l) == ((T.Source.RATE, 2000) if kind else (T.Source.LEVEL, 1995))
    st = S.tank_minute(st, s, at + 7 * H, level=None, level_set=True, down=True)
    assert S.tank_ignored(st, s) == (kind and "tank_ignored")                               # gone, it says nothing
    assert S.tank_failure(st, s) is None


def test_a_second_press_keeps_what_the_first_said_and_a_failed_flow_is_still_told(settings):
    from sprink_o_matic.core import state as S
    s, st, press, last = _pressed(settings, fill_set=True)
    again = S.tank_full(st, s, press + H, level=(1200.0, press + H), fill_set=True)
    assert again.tank.ignored == st.tank.ignored and again.tank.full_at == press + H
    for i in range(1, 20):                          # the level still reads: only the flow is unavailable
        st = S.tank_minute(st, s, press + i * M, level=last, level_set=True, fill_set=True, fill_down=True)
    assert S.tank_failure(st, s)[0] == "tank_assumed" and S.tank_ignored(st, s) == "tank_ignored_flow"
