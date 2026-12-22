"""The meters' counters (F-214, D-63): totals with resets and rollovers, flows added up, a month's litres, and
what one run used."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import codec, meter
from sprink_o_matic.core.meter import Meter
from sprink_o_matic.core.water import Measured

T0 = dt.datetime(2026, 12, 5, 1, 0, tzinfo=dt.UTC)
TOTAL, FLOW = "sensor.total", "sensor.flow"


def at(minutes: float) -> dt.datetime:
    return T0 + dt.timedelta(minutes=minutes)


def totals(*readings, m=None, start=0.0, step=1.0):
    for i, v in enumerate(readings):
        m = meter.read(m, at(start + i * step), total=(TOTAL, v))
    return m


def flows(*readings, m=None, start=0.0):
    for i, v in enumerate(readings):
        m = meter.read(m, at(start + i), flow=(FLOW, v))
    return m


# ---- a running total ------------------------------------------------------------------------------

def test_the_first_reading_is_only_where_it_counts_from():
    assert totals(5000).total.litres == 0
    assert totals(5000, 5010, 5025).total.litres == 25


def test_a_reset_counts_from_zero():
    assert totals(5000, 5010, 4, 9).total.litres == 19             # 10 before it, 9 since
    assert totals(99_990, 99_998, 6).total.litres == 14            # a rollover: the last 2 L before it are lost


def test_a_small_dip_is_noise_and_counts_nothing():
    m = totals(5000, 5010, 5009, 5010, 5012)
    assert m.total.litres == 12


def test_a_moment_at_zero_is_not_a_reset():
    """A meter that reads 0 for a moment (its device restarting) and then its real figure again."""
    assert totals(5000, 5010, 0, 5012, 5020).total.litres == 20
    assert totals(5000, 5010, 0, 3, 5012).total.litres == 12


def test_a_reset_long_ago_is_a_real_one():
    """A daily total passes yesterday's figure by the evening: its litres count."""
    m = totals(80, 100, 0)
    m = meter.read(m, at(600), total=(TOTAL, 120))
    assert m.total.litres == 140


def test_a_total_catches_up_after_it_was_unavailable():
    m = totals(5000, None)
    assert not m.total.readable and m.total.litres == 0
    assert totals(5030, m=m, start=2).total.litres == 30


@pytest.mark.parametrize("wrong", [5_060_000, 505_000_000])
def test_a_rise_no_pipe_delivers_counts_nothing(wrong):
    m = totals(505_990, 506_000, wrong)
    assert m.total.litres == 10 and m.total.gaps == 1
    assert totals(506_030, 506_060, m=m, start=3).total.litres == 70        # back: as if it hadn't been
    assert totals(wrong + 30, m=m, start=3).total.litres == 40                 # or that is its figure now


def test_a_long_spell_at_zero_is_no_flood():
    """Past the minutes a moment at 0 may last, the way back up is still no water."""
    for dip in ([0] * 12, [0] * 12 + [3, 0], [0, 3, 0]):
        m = totals(505_990, 506_000, *dip, 506_100)
        assert m.total.litres <= 120, dip


def test_two_dips_go_back_to_the_figure_before_the_first():
    assert totals(505_990, 506_000, 0, 3, 0, 506_010).total.litres == 20


@pytest.mark.parametrize(("litres", "counted"), [(1, 11), (100, 110), (101, 10)])
def test_reports_that_arrive_together_have_some_room(litres, counted):
    m = totals(505_990, 506_000)
    m = meter.read(m, at(1), total=(TOTAL, 506_000 + litres))
    assert m.total.litres == counted and m.total.gaps == (counted == 10)


def test_a_refused_reading_is_forgotten_once_the_total_is_back():
    a = totals(506_000)
    b = totals(5_060_000, 506_060, m=a, start=1)
    assert b.total.litres == 60 and b.total.gaps == 0


def test_a_rise_too_fast_is_forgotten_however_small():
    """800 L in a minute: under what is remembered as a jump, but no pipe delivers it."""
    m = totals(5000, 5800, 5010)
    assert m.total.litres == 10 and m.total.gaps == 0


def test_a_day_at_zero_is_no_flood():
    """So long at 0 that a pipe could have delivered it all: in one reading, back where it was, it didn't."""
    m = meter.read(totals(505_990, 506_000, 0), at(24 * 60), total=(TOTAL, 506_020))
    assert m.total.litres == 30


def test_a_jump_after_a_quiet_night_is_taken_back():
    """Hours without water leave room for a jump: it counts, until the total is back where it was."""
    m = totals(20_000)
    m = meter.read(m, at(600), total=(TOTAL, 200_000))
    assert m.total.litres == 180_000
    assert meter.read(m, at(601), total=(TOTAL, 20_020)).total.litres == 20


def test_a_run_a_total_misread_in_is_not_measured():
    a = totals(506_000)
    b = totals(5_060_000, 5_060_030, m=a, start=1)             # and counted on from there
    span = meter.opened({}, "lawn", at(0), {"": a})["lawn", at(0)]
    assert meter.used(span, {"": b}, "") == Measured(None, silent=True)


def test_a_flow_no_pipe_delivers_is_not_read():
    m = flows(20, 25_000, 20, 20)
    assert m.flow.litres == 40 and m.flow.gaps == 1


# ---- a flow ---------------------------------------------------------------------------------------

def test_a_flow_is_added_up_by_the_time_between_readings():
    assert flows(20, 20, 30, 0, 0).flow.litres == 70               # each reading holds until the next
    m = meter.read(flows(12), at(0.5), flow=(FLOW, 0))
    assert m.flow.litres == 6


def test_a_flow_unavailable_counts_nothing_and_leaves_a_gap():
    m = flows(20, 20, None, None, 20, 20)
    assert m.flow.litres == 60 and m.flow.gaps == 1


def test_a_negative_flow_is_zero():
    assert flows(-5, -5, 10, 0).flow.litres == 10


def test_a_flow_is_not_added_over_a_restart():
    m = meter.resumed({"": flows(20, 20)})[""]
    assert meter.read(m, at(300), flow=(FLOW, 20)).flow.litres == 20


# ---- a meter: either, or both ----------------------------------------------------------------------

def test_nothing_changed_is_the_same_object():
    m = meter.read(None, at(0), total=(TOTAL, 50), flow=(FLOW, 0))
    assert meter.read(m, at(1), total=(TOTAL, 50), flow=(FLOW, 0)) is m


def test_another_entity_starts_anew():
    m = meter.read(totals(5000, 5010), at(5), total=("sensor.new", 90_000))
    assert m.total.litres == 0 and m.total.entity == "sensor.new"
    assert meter.read(m, at(6), flow=(FLOW, 1)).total is None      # taken off


def test_the_month_counts_from_its_turn():
    m = totals(5000, 5100)
    assert m.month_l is None                                       # added within the month: it saw only part of it
    m = meter.turn({"": m})[""]
    assert m.month_l == 0
    assert totals(5160, m=m, start=3).month_l == 60


def test_the_month_is_the_totals_else_the_flows():
    m = meter.turn({"": flows(20, 20)})[""]
    assert flows(20, 20, m=m, start=2).month_l == 40
    both = meter.turn({"": meter.read(None, at(0), total=(TOTAL, 100), flow=(FLOW, 10))})[""]
    assert meter.read(both, at(1), total=(TOTAL, 111), flow=(FLOW, 10)).month_l == 11


def test_the_counters_are_stored():
    m = {"": totals(5000, 5010, 0), "lawn": flows(20, 20)}
    assert codec.load(dict[str, Meter], codec.dump(m), strict=False) == m


# ---- what a run used -------------------------------------------------------------------------------

def run(start: Meter, end: Meter, key: str = "lawn") -> Measured:
    spans = meter.closed(meter.opened({}, "lawn", at(0), {key: start}), "lawn", at(0))
    return meter.used(spans[("lawn", at(0))], {key: end}, key)


def test_a_run_used_the_totals_difference():
    a = totals(5000, 5010)
    assert run(a, totals(5210, m=a, start=10)) == Measured(200)


def test_a_meter_that_resets_mid_run_still_measures_it():
    a = totals(5000, 5010)
    assert run(a, totals(5110, 5, 100, m=a, start=20, step=20)) == Measured(200)


def test_without_a_total_a_run_used_the_flows_sum():
    a = flows(0)
    assert run(a, flows(25, 25, 25, 0, m=a, start=1)) == Measured(75)


def test_with_both_the_total_wins_and_the_flow_stands_in():
    a = meter.read(None, at(0), total=(TOTAL, 100), flow=(FLOW, 20))
    assert run(a, meter.read(a, at(10), total=(TOTAL, 190), flow=(FLOW, 20))) == Measured(90)
    assert run(a, meter.read(a, at(10), total=(TOTAL, None), flow=(FLOW, 20))) == Measured(200)
    assert run(a, meter.read(a, at(10), total=(TOTAL, 100), flow=(FLOW, 20))) == Measured(200)      # it stood still


@pytest.mark.parametrize("a, b", [
    (totals(5000), totals(5000, 5000)),                           # it didn't move
    (totals(5000), totals(5000, 5100, None)),                     # unavailable at the end
    (totals(5000, None), totals(5000, None, 5200)),               # ... or at the start: what came before is in it
    (flows(20), flows(20, 20, None, 20, 20)),                     # a flow with a gap
])
def test_a_silent_meter(a, b):
    assert run(a, b) == Measured(None, silent=True)


def test_a_run_begun_before_a_restart_is_not_measured_and_no_fault():
    assert meter.used(None, {"lawn": totals(1, 2)}, "lawn") == Measured(None)


def test_zones_open_at_once_cant_share_a_supply_meter():
    s = meter.opened({}, "lawn", at(0), {"": totals(0)})
    s = meter.opened(s, "verge", at(1), {"": totals(0, 20)})
    end = {"": totals(0, 20, 60)}
    assert meter.used(s[("lawn", at(0))], end, "") == Measured(None)
    assert meter.used(s[("verge", at(1))], end, "") == Measured(None)


def test_their_own_meters_measure_them_even_so():
    s = meter.opened({}, "lawn", at(0), {"lawn": totals(0)})
    s = meter.opened(s, "verge", at(1), {"lawn": totals(0, 20)})
    assert meter.used(s[("lawn", at(0))], {"lawn": totals(0, 20, 60)}, "lawn") == Measured(60)


def test_the_next_zone_opening_ends_the_reading_of_the_one_just_closed():
    """A closed run is read a few seconds later; a zone that opens meanwhile isn't counted in it."""
    s = meter.opened({}, "lawn", at(0), {"": totals(0)})
    s = meter.closed(s, "lawn", at(0))
    s = meter.opened(s, "verge", at(10), {"": totals(0, 200)})
    late = {"": totals(0, 200, 230)}
    assert meter.used(s[("lawn", at(0))], late, "") == Measured(200)
    assert meter.used(s[("verge", at(10))], late, "") == Measured(30)


# ---- which meter measures a zone's run -------------------------------------------------------------

def test_which_meter_measures_a_run(settings):
    supply, own = {"": Meter()}, {"": Meter(), "lawn": Meter()}
    unlimited = dataclasses.replace(settings, supply=type(settings.supply)())
    pump = dataclasses.replace(settings, supply_meter="pump")
    mains = dataclasses.replace(settings, supply_meter="mains")
    assert meter.measures(unlimited, own, "lawn") == "lawn"
    assert meter.measures(unlimited, own, "verge") == ""           # no meter of its own: the supply's
    assert meter.measures(unlimited, {}, "lawn") is None
    assert meter.measures(pump, supply, "lawn") == ""
    assert meter.measures(mains, supply, "lawn") is None           # the tank refills in between
    assert meter.measures(settings, supply, "lawn") is None        # a tank, and its place not given
    assert meter.measures(mains, own, "lawn") == "lawn"


def test_what_the_entities_set(settings):
    e = {"supply_flow": "sensor.f", "zones": {"lawn": {"valve": "switch.a", "meter_total": "sensor.t"}, "verge": {}}}
    assert meter.entities_of(e) == {"": (None, "sensor.f"), "lawn": ("sensor.t", None)}
    assert meter.entities_of({"zones": {}}) == {}


def test_which_flow_fills_the_tank(settings):
    mains, pump = (dataclasses.replace(settings, supply_meter=x) for x in ("mains", "pump"))
    e = {"supply_flow": "sensor.f"}
    assert meter.fill_inputs(mains, e) == ("supply_flow",)
    assert meter.fill_inputs(pump, e) == () == meter.fill_inputs(settings, e)
    assert meter.fill_inputs(mains, e | {"tank_fill": "sensor.x"}) == ("tank_fill", "supply_flow")
