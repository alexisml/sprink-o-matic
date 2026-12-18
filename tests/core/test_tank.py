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
