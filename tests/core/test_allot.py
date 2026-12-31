"""Weighted water-filling (F-201, D-29, D-58), on the manual's example zones: Lawn 100 m² at 40 L/min and
Verge 40 m² at 20 L/min, both with a 5-10 mm dose band."""
import math
import time

import pytest
from sprink_o_matic.core import allot
from sprink_o_matic.core.allot import Part


def lawn(d, w=1.0, **kw):
    return Part("lawn", d, min(10.0, max(5.0, d)), 100, 40, w, 5.0, **kw)


def verge(d, w=1.0, **kw):
    return Part("verge", d, min(10.0, max(5.0, d)), 40, 20, w, 5.0, **kw)


def split(parts, room_l, shortest=1):
    return allot.split(parts, room_l, shortest)


def test_enough_for_everyone_gives_each_its_need():                       # H
    s = split([lawn(12), verge(8)], 2000)
    assert s.enough and s.level is None
    assert s.given["lawn"].litres == 1000 and s.given["verge"].litres == 320
    assert {g.bound for g in s.given.values()} == {"need"}


def test_equal_weights_water_the_driest_first_until_level():              # A
    s = split([lawn(12), verge(8)], 400)
    assert s.given["lawn"].litres == 400 and s.given["lawn"].left_mm == pytest.approx(8.0)
    assert s.given["verge"].litres == 0 and s.dropped == ("verge",)


def test_equal_weights_end_equally_dry():                                 # B, before rounding
    level = allot.find_level([lawn(12), verge(8)], 1200)
    assert level == pytest.approx(16 / 7, abs=1e-6)                       # both end 2.29 mm dry
    s = split([lawn(12), verge(8)], 1200)
    assert (s.given["lawn"].minutes, s.given["verge"].minutes) == (24, 12)      # 24.3 and 11.4, rounded


def test_equal_dryness_gives_equal_mm_not_equal_minutes():                # C
    level = allot.find_level([lawn(14), verge(14)], 1000)
    got = {p.zone: allot._at(p, level) / p.area_m2 for p in (lawn(14), verge(14))}
    assert got["lawn"] == pytest.approx(got["verge"])
    s = split([lawn(14), verge(14)], 1000)
    assert s.given["lawn"].minutes != s.given["verge"].minutes


def test_weights_leave_dryness_in_inverse_proportion():                   # D, before rounding: 2 x
    parts = [lawn(14, 2), verge(14, 1)]
    level = allot.find_level(parts, 1000)
    left = {p.zone: p.dryness_mm - allot._at(p, level) / p.area_m2 for p in parts}
    assert left["verge"] == pytest.approx(2 * left["lawn"])


def test_a_much_drier_low_weight_zone_still_gets_water():                 # E
    s = split([lawn(9, 2), verge(14, 1)], 900)
    assert s.given["verge"].mm > 5 and s.given["lawn"].mm > 0


def test_a_part_under_the_minimum_dose_drops_out_and_the_level_is_found_again():   # F
    s = split([lawn(12), verge(8)], 1000)
    assert s.dropped == ("verge",)
    assert s.given["lawn"].litres == 1000 and s.given["lawn"].bound == "need"
    assert s.given["verge"].bound == "dropped" and s.given["verge"].cut


def test_the_last_zone_left_takes_what_there_is_if_at_least_a_minimum_pass():
    s = split([lawn(12)], 120, shortest=3)                # 1.2 mm, under its dose: still 3 minutes
    assert s.thin and s.given["lawn"].minutes == 3
    s = split([lawn(12)], 100, shortest=3)                # 2.5 minutes: under a minimum pass
    assert s.dropped == ("lawn",) and s.level is None


def test_when_every_part_is_under_its_dose_all_water_with_at_least_a_minimum_pass():
    s = split([lawn(12), verge(10)], 420, shortest=3)
    assert s.thin and not s.dropped
    assert all(g.minutes >= 3 for g in s.given.values())
    assert all(g.mm < 5 for g in s.given.values())
    s = split([lawn(12), verge(5)], 300, shortest=3)       # verge's part under one pass: it drops, lawn takes it
    assert s.dropped == ("verge",) and s.given["lawn"].litres == 280


def test_the_money_left_can_bind_before_tonights_limit():                 # G: the room is the smallest
    s = split([lawn(12), verge(8)], min(2400, 1200))
    assert s.litres <= 1200 and s.given["lawn"].minutes == 24


def test_a_zone_never_gets_more_than_its_need_and_the_rest_goes_to_the_others():
    s = split([lawn(12), verge(8)], 1300)            # lawn stops at its need, 10 mm though 12 mm dry
    assert s.given["lawn"].litres == 1000 and s.given["lawn"].bound == "need"
    assert s.given["verge"].litres == 300 and s.given["verge"].bound == "level"


def test_the_zone_maximum_caps_a_zone():
    s = split([lawn(12, cap_l=600), verge(8)], 1000)
    assert s.given["lawn"].litres == 600 and s.given["lawn"].bound == "zone_max"
    assert s.given["verge"].litres == 320


def test_rounding_gives_spare_minutes_to_the_weighted_driest():
    s = split([lawn(12), verge(8)], 1200)            # 24.29 and 11.43 -> 24 and 11, then 20 L spare: verge's minute
    assert s.given["verge"].minutes == 12 and s.litres == 1200
    s = split([lawn(14, 2), verge(14, 1)], 1000)
    assert s.litres <= 1000 and 1000 - s.litres < 20


@pytest.mark.parametrize("room", [500, 700, 913, 1000, 1200, 1300, 1319])
def test_rounding_never_passes_the_limit_the_money_or_a_need(room):
    s = split([lawn(12), verge(8)], room)
    assert s.litres <= room + 1e-6
    assert all(g.litres <= p.most_l + 1e-6 for p in (lawn(12), verge(8)) if (g := s.given[p.zone]))


def test_spare_minutes_take_turns_and_never_pass_a_need():
    """20 L are left when the fast zone is rounded down: the two slow ones take them in turns, and the driest
    of all, already at its need, takes none."""
    def part(zone, area_m2, lpm, dryness_mm=12):
        return Part(zone, dryness_mm, 10, area_m2, lpm)

    s = split([part("full", 10, 1, dryness_mm=30), part("fast", 100, 60), part("slow", 100, 1),
               part("slow too", 100, 1)], 1600)
    assert {z: v.minutes for z, v in s.given.items()} == {"full": 100, "fast": 8, "slow": 510, "slow too": 510}


def test_a_weight_of_zero_still_stays_inside_what_there_is():
    s = split([lawn(12, 0), verge(8)], 1000)          # the form refuses it; a stored one is next to nothing
    assert s.litres <= 1000 + 1e-6 and s.given["verge"].bound == "need"


def test_rounding_never_leaves_a_part_under_its_minimum_dose():
    s = split([lawn(12), verge(12)], 701)               # Lawn's floor would leave it under 5 mm
    for p in (lawn(12), verge(12)):
        g = s.given[p.zone]
        assert g.bound == "dropped" or g.litres >= p.min_dose_mm * p.area_m2 - 1e-6
    assert s.litres <= 701 + 1e-6


def test_the_last_zone_rounded_under_its_dose_still_takes_what_there_is():
    s = split([lawn(12)], 500)                          # 5 mm = 12.5 min: 12 min, a thin night
    assert s.given["lawn"].minutes == 12 and s.given["lawn"].bound == "level"


def test_a_thin_part_is_at_least_one_whole_shortest_pass():
    s = allot.split([lawn(12), verge(12)], 250, 2.5)    # a pass of 2.5 min is 3 whole minutes
    assert all(g.bound == "dropped" or g.minutes >= 3 for g in s.given.values())


def test_a_part_with_no_minimum_dose_is_still_one_whole_pass():
    p = Part("z2", 8, 8, 40, 18, 1.0, 0.0)              # 18 L/min: 1 min is 18 L, under a 2-minute pass
    s = allot.split([lawn(12), p], 1018, 1.58)
    assert s.given["z2"].bound == "dropped" or s.given["z2"].minutes >= 2


def test_rounding_under_the_last_dose_says_the_night_is_thin():
    s = split([Part("lawn", 20, 20, 100, 16.67, 1.0, 5.0)], 490)   # 5 mm needs 30 min; 29 fit
    assert s.thin and s.given["lawn"].minutes == 29


def test_a_dropped_zone_keeps_the_part_it_was_offered():
    s = split([lawn(12), verge(8)], 1080)
    assert s.given["verge"].bound == "dropped" and s.given["verge"].offered_l > 0


def test_the_level_never_gives_a_zone_less_with_more_room():
    """The level alone (before the drops and the rounding, which can take a part away)."""
    parts = [lawn(14, 2), verge(11, 1)]
    before = {"lawn": 0.0, "verge": 0.0}
    for room in range(0, 1500, 25):
        level = allot.find_level(parts, room)
        now = {p.zone: allot._at(p, level) for p in parts}
        assert all(now[k] >= before[k] - 1e-6 for k in now)
        before = now


@pytest.mark.parametrize("room_l", [1800, 3000, 3010, 1e9])
@pytest.mark.parametrize("lpm", [1e-3, 1e-5, 1e-9, 5e-324, 1e6])
def test_a_flow_far_from_the_others_never_takes_longer_to_split(lpm, room_l):
    """The spare is handed out in at most a day of minutes a zone, whatever the flows' ratio."""
    parts = [Part("lawn", 20, 10, 300, 25, 1.0, 5.0)] + [Part(f"z{i}", 20, 10, 200, lpm, 1.0, 5.0) for i in range(63)]
    began = time.process_time()
    s = split(parts, room_l, 3)
    assert time.process_time() - began < 5
    assert s.litres <= room_l + 1e-6 or s.enough
    assert s.enough or all(g.minutes <= 24 * 60 for g in s.given.values())


def test_a_zone_that_would_need_over_a_day_drops_out_and_the_other_takes_its_part():
    s = split([Part("lawn", 20, 10, 300, 25, 1.0, 5.0), Part("verge", 20, 10, 200, 5e-324, 1.0, 5.0)], 3010, 3)
    assert s.dropped == ("verge",) and s.given["lawn"].litres == 3000


def test_mean_flow_is_weighted():
    assert allot.mean_flow([(40, 1), (20, 1)]) == 30
    assert allot.mean_flow([(40, 2), (20, 1)]) == pytest.approx(100 / 3)
    assert allot.mean_flow([]) is None
    assert not math.isnan(allot.mean_flow([(40, 1), (0, 1)]))


# ---- the planner's split (F-200, F-201, F-203, F-207, D-58), on the shared made-up settings ------------

import dataclasses  # noqa: E402
import datetime as dt  # noqa: E402

from sprink_o_matic.core import planner  # noqa: E402
from sprink_o_matic.core.model import Spread  # noqa: E402
from sprink_o_matic.core.planner import Why, ZoneMemory  # noqa: E402

from tests.core.test_planner import NIGHT, decide, tonight  # noqa: E402


def money_left(settings, deficits, litres, days_left=2, **kw):
    t = tonight(settings, deficits, **kw)
    return dataclasses.replace(t, money=dataclasses.replace(t.money, allowance_l=litres, days_left=days_left))


def test_a_zone_at_the_join_threshold_joins(settings):
    v, _ = decide(settings, {"lawn": 9.0, "verge": 5.6})            # 80% of verge's 7 mm
    assert v["verge"].why is Why.WATER and v["verge"].joined
    due = next(s for s in v["verge"].trace if s.check == "due")
    assert "joins the night another zone opened" in due.text


def test_a_zone_under_the_threshold_stays_out(settings):
    v, _ = decide(settings, {"lawn": 9.0, "verge": 5.5})
    assert v["verge"].why is Why.NOT_DUE


def test_a_nearly_due_zone_alone_doesnt_water(settings):
    v, _ = decide(settings, {"lawn": 8.5, "verge": 6.0})
    assert {x.why for x in v.values()} == {Why.NOT_DUE}


def test_join_100_turns_joining_off(settings):
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, join_pct=100))
    v, _ = decide(s, {"lawn": 9.0, "verge": 6.5})
    assert v["verge"].why is Why.NOT_DUE


def test_a_joining_zone_too_small_to_count_drops_out(settings):
    t = money_left(settings, {"lawn": 12.0, "verge": 6.0}, 3200)        # the lawn's 3000 L and 200 to spare
    v, _ = planner.decide(settings, t, {})
    assert v["verge"].why is Why.TOO_SMALL and v["lawn"].why is Why.WATER
    assert v["verge"].text.params["litres"] == f"{v['verge'].part.offered_l:.0f}" != "0"


def test_joining_is_off_under_pacing(settings):
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=Spread.PACING))
    v, _ = decide(s, {"lawn": 9.0, "verge": 5.6})
    assert not v["verge"].joined and v["verge"].why is not Why.WATER


def test_a_heavy_joiner_never_cancels_the_due_zones_night(settings):
    s = settings.with_zone("verge", weight=50)
    t = money_left(s, {"lawn": 9.0, "verge": 6.5}, 2100)       # with verge, lawn's part drops under 5 mm
    v, _ = planner.decide(s, t, {})
    assert v["lawn"].why is Why.WATER and v["lawn"].litres > 0
    assert v["verge"].why is Why.NOT_DUE and not v["verge"].joined and v["verge"].litres == 0
    assert "verge" not in v["lawn"].night.split.given and v["verge"].trace[-1].check == "join"


def test_a_weight_of_zero_never_passes_the_absolute_maximum(settings):
    s = dataclasses.replace(settings.with_zone("verge", weight=0),
                            night=dataclasses.replace(settings.night, max_l=3000))
    v, _ = decide(s, {"lawn": 12.0, "verge": 10.0})
    assert sum(x.litres for x in v.values() if x.owes) <= 3000


def test_tonights_limit_splits_a_short_night(settings):
    t = money_left(settings, {"lawn": 12.0, "verge": 10.0}, 8000, days_left=2)   # even 4000, limit 4500
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=Spread.CALENDAR))
    v, mem = planner.decide(s, t, {})
    assert v["lawn"].why is Why.WATER and v["verge"].why is Why.WATER
    assert v["lawn"].litres + v["verge"].litres <= 4500
    assert v["lawn"].limit == "limit" and v["lawn"].cut and mem["lawn"].cut == NIGHT
    assert any(st.check == "part" for st in v["lawn"].trace)
    night = v["lawn"].night
    assert night.room_by == "budget" and night.summary()["limit_l"] == 4500 and night.summary()["limit_min"] == 180


def test_the_absolute_maximum_is_always_set_and_caps_the_night(settings):
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=3000))
    v, _ = decide(s, {"lawn": 12.0, "verge": 10.0})
    assert sum(x.litres for x in v.values() if x.owes) <= 3000 and v["lawn"].limit == "absolute_max"
    assert v["verge"].why is Why.TOO_SMALL


def test_reaching_the_absolute_maximum_raises_an_error(settings):
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=3000))
    v, _ = decide(s, {"lawn": 12.0, "verge": 10.0})
    night = v["lawn"].night
    assert night.reached_max and night.summary()["reached_max"]
    t = tonight(s, {"lawn": 12.0, "verge": 10.0})
    limit_step = planner.inputs(s, t, v)[1]
    assert limit_step.outcome == "stop" and "absolute maximum was reached" in limit_step.text
    v, _ = decide(settings, {"lawn": 12.0, "verge": 10.0})
    assert not v["lawn"].night.reached_max


def test_a_zone_maximum_caps_that_zone_when_set(settings):
    s = settings.with_zone("lawn", max_night_l=1000)
    v, _ = decide(s, {"lawn": 12.0, "verge": 10.0})
    assert v["lawn"].litres == 1000 and v["lawn"].limit == "zone_max" and v["verge"].litres == 2000
    assert [st.text for st in v["lawn"].trace if st.check == "part"] == [
        "its own maximum for the night, water 1000 of a need of 3000"]
    assert not [st for st in v["verge"].trace if st.check == "part"]


def test_no_brakes_has_no_calculated_limit_but_keeps_the_month(settings):
    t = money_left(settings, {"lawn": 12.0, "verge": 10.0}, 8000, days_left=2, care=planner.Care.NO_BRAKES)
    v, _ = planner.decide(settings, t, {})
    assert v["lawn"].night.limit.off == "no_brakes" and v["lawn"].litres + v["verge"].litres == 5000
    t = money_left(settings, {"lawn": 12.0, "verge": 10.0}, 4000, days_left=2, care=planner.Care.NO_BRAKES)
    v, _ = planner.decide(settings, t, {})
    assert v["lawn"].litres + v["verge"].litres <= 4000 and v["lawn"].night.room_by == "money"


def test_yolo_has_no_calculated_limit(settings):
    t = money_left(settings, {"lawn": 12.0, "verge": 10.0}, 10, days_left=2, care=planner.Care.YOLO)
    v, _ = planner.decide(settings, t, {})
    assert v["lawn"].litres + v["verge"].litres == 5000 and v["lawn"].night.room_by == "absolute_max"


def test_the_last_night_of_the_month_never_spends_more_than_is_left(settings):
    t = money_left(settings, {"lawn": 12.0, "verge": 10.0}, 4000, days_left=1)
    v, _ = planner.decide(settings, t, {})
    assert v["lawn"].litres + v["verge"].litres <= 4000 and v["lawn"].night.room_by == "money"


def test_a_zone_cut_short_does_not_rest_the_next_night(settings):
    yesterday = NIGHT - dt.timedelta(days=1)
    mem = {"lawn": ZoneMemory(last_watered=yesterday, cut=yesterday)}
    v, _ = decide(settings, {"lawn": 12.0, "verge": 0.0}, mem)
    assert v["lawn"].why is Why.WATER
    rest = next(s for s in v["lawn"].trace if s.check == "last_night")
    assert "cut short of its need: no rest (F-207)" in rest.text


def test_a_zone_given_its_need_rests(settings):
    yesterday = NIGHT - dt.timedelta(days=1)
    v, mem = decide(settings, {"lawn": 12.0, "verge": 0.0},
                       {"lawn": ZoneMemory(last_watered=yesterday, cut=yesterday - dt.timedelta(days=3))})
    assert v["lawn"].why is Why.WATERED_LAST_NIGHT
    v, mem = decide(settings, {"lawn": 12.0, "verge": 0.0})
    assert v["lawn"].owes and mem["lawn"].cut is None


def test_the_trace_shows_the_level_and_what_bound_each_zone(settings):
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=4000))
    t = tonight(s, {"lawn": 12.0, "verge": 10.0})
    v, _ = planner.decide(s, t, {})
    allot_step = planner.inputs(s, t, v)[2]
    assert allot_step.check == "allot" and allot_step.inputs["level"] > 0
    assert {r["bound"] for r in allot_step.inputs["zones"].values()} == {"level"}
    assert allot_step.text.startswith("short night: water 4000 (time about 160) shared at level ")
