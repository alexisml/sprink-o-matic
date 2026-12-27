"""F-220: the irrigation window of my choice. Each edge a clock time or a sun event plus an offset, with a
clock limit; the night named by its start event's date; the end the first end event after the start event;
never into the next night; an empty night or one with no sun times stops at once."""
import dataclasses
import datetime as dt
import random
import zoneinfo

import pytest
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import model, water
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Settings, Window, WindowEnd, WindowStart
from sprink_o_matic.core.night import NoWindow, Sun

from tests.conftest import GENERIC

SOUTH = dt.timezone(dt.timedelta(hours=-3))          # a made-up site at 30° S
NORTH = dt.timezone(dt.timedelta(hours=2))           # and one at 65° and 70° N
EVENING = Window(start=WindowStart(sun="sunset", offset_min=120), end=WindowEnd(sun="sunrise", offset_min=-30))


def at(d: dt.date, hh: int, mm: int, tz=SOUTH) -> dt.datetime:
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)


def table(rows: dict[dt.date, tuple]) -> night_mod.SunTable:
    """Sun times by date: (sunrise, sunset), each a datetime or None."""
    return lambda d: Sun(*rows.get(d, (None, None)))


def steady(sunrise=(6, 30), sunset=(20, 0), tz=SOUTH) -> night_mod.SunTable:
    return lambda d: Sun(at(d, *sunrise, tz), at(d, *sunset, tz))


def local(t: dt.datetime, tz=SOUTH) -> dt.datetime:
    return t.astimezone(tz).replace(tzinfo=None)


# ---- the worked example (docs/features/planned-night.md, F-220) ------------------------------------

JUN21, JUN22, DEC21, DEC22 = dt.date(2026, 6, 21), dt.date(2026, 6, 22), dt.date(2026, 12, 21), dt.date(2026, 12, 22)
JUN23 = dt.date(2026, 6, 23)


@pytest.mark.parametrize(("tz", "night", "sun", "start", "end", "minutes"), [
    (SOUTH, JUN21, {JUN21: (at(JUN21, 7, 54), at(JUN21, 18, 7)), JUN22: (at(JUN22, 7, 55), at(JUN22, 18, 7))},
     (JUN21, 20, 7), (JUN22, 7, 25), 11 * 60 + 18),
    (SOUTH, DEC21, {DEC21: (at(DEC21, 5, 55), at(DEC21, 20, 0)), DEC22: (at(DEC22, 5, 56), at(DEC22, 20, 0))},
     (DEC21, 22, 0), (DEC22, 5, 26), 7 * 60 + 26),
    (NORTH, DEC21, {DEC21: (at(DEC21, 11, 30, NORTH), at(DEC21, 15, 4, NORTH)),
                    DEC22: (at(DEC22, 11, 31, NORTH), at(DEC22, 15, 4, NORTH))},
     (DEC21, 17, 4), (DEC22, 11, 1), 17 * 60 + 57),
])
def test_the_worked_example(tz, night, sun, start, end, minutes):
    w = night_mod.window(night, EVENING, tz, table(sun))
    assert local(w.start, tz) == dt.datetime(*start[0].timetuple()[:3], *start[1:])
    assert local(w.end, tz) == dt.datetime(*end[0].timetuple()[:3], *end[1:])
    assert w.problem is None and w.minutes == minutes and (w.start_by, w.end_by) == ("event", "event")


def test_a_short_summer_night_in_the_far_north_is_empty():
    """65° N, 21 June: sunset 00:21 the next day, sunrise 02:22: from 02:21 to 01:52, nothing."""
    sun = table({JUN21: (at(JUN21, 2, 20, NORTH), at(JUN22, 0, 21, NORTH)),
                 JUN22: (at(JUN22, 2, 22, NORTH), at(JUN22, 23, 59, NORTH))})
    w = night_mod.window(JUN21, EVENING, NORTH, sun)
    assert w.problem is NoWindow.EMPTY and w.minutes == 0
    assert local(w.start, NORTH) == dt.datetime(2026, 6, 22, 2, 21)
    assert local(w.end, NORTH) == dt.datetime(2026, 6, 22, 1, 52)


def test_no_sun_times_use_the_limits_alone_or_have_no_night():
    """70° N, 21 June: the sun never sets. With limits, the limits alone; without, no night."""
    nothing = table({})
    assert night_mod.window(JUN21, EVENING, NORTH, nothing).problem is NoWindow.NO_SUN
    limited = Window(start=WindowStart(sun="sunset", offset_min=120, earliest=dt.time(21, 0)),
                     end=WindowEnd(sun="sunrise", offset_min=-30, latest=dt.time(6, 0)))
    w = night_mod.window(JUN21, limited, NORTH, nothing)
    assert (local(w.start, NORTH), local(w.end, NORTH)) == (dt.datetime(2026, 6, 21, 21), dt.datetime(2026, 6, 22, 6))
    assert (w.start_by, w.end_by, w.problem) == ("limit", "limit", None)
    one_limit = dataclasses.replace(limited, end=WindowEnd(sun="sunrise", offset_min=-30))
    assert night_mod.window(JUN21, one_limit, NORTH, nothing).problem is NoWindow.NO_SUN


# ---- each edge ---------------------------------------------------------------------------------------

def test_the_default_is_the_window_of_2026_12_0_every_night_of_a_year():
    """From 00:05 to the earlier of 07:00 and sunrise − 15, on the same date, in a zone with clock changes."""
    tz = zoneinfo.ZoneInfo("America/Santiago")
    rnd = random.Random(7)
    rise = {}
    first = dt.date(2026, 1, 1)
    for i in range(366):
        d = first + dt.timedelta(days=i)
        rise[d] = dt.datetime.combine(d, dt.time(5, rnd.randrange(0, 60)), tz) + dt.timedelta(
            minutes=rnd.randrange(0, 180))
    sun = lambda d: Sun(rise.get(d), None)  # noqa: E731
    for i in range(365):
        d = first + dt.timedelta(days=i)
        w = night_mod.window(d, Window(), tz, sun)
        old_start = night_mod.clock.at(d, dt.time(0, 5), tz)
        old_end = min(night_mod.clock.at(d, dt.time(7, 0), tz), rise[d] - dt.timedelta(minutes=15))
        assert (w.start, w.end) == (old_start, old_end), d


def test_offsets_of_both_signs_and_a_clock_edge_with_an_offset():
    sun = steady()
    w = night_mod.window(DEC21, Window(start=WindowStart(sun="sunset", offset_min=-30),
                                       end=WindowEnd(at=dt.time(4, 0), offset_min=45)), SOUTH, sun)
    assert (local(w.start), local(w.end)) == (dt.datetime(2026, 12, 21, 19, 30), dt.datetime(2026, 12, 22, 4, 45))


def test_a_clock_window_across_midnight_ends_the_next_morning():
    w = night_mod.window(DEC21, Window(start=WindowStart(at=dt.time(22, 0)), end=WindowEnd(at=dt.time(6, 0))),
                         SOUTH, steady())
    assert (local(w.start), local(w.end)) == (dt.datetime(2026, 12, 21, 22), dt.datetime(2026, 12, 22, 6))
    assert w.minutes == 480


def test_the_limits_move_an_edge_inward_only():
    sun = steady(sunrise=(5, 0), sunset=(18, 0))
    w = night_mod.window(DEC21, Window(start=WindowStart(sun="sunset", earliest=dt.time(21, 0)),
                                       end=WindowEnd(sun="sunrise", latest=dt.time(4, 0))), SOUTH, sun)
    assert (local(w.start), w.start_by) == (dt.datetime(2026, 12, 21, 21), "earliest")
    assert (local(w.end), w.end_by) == (dt.datetime(2026, 12, 22, 4), "latest")
    w = night_mod.window(DEC21, Window(start=WindowStart(sun="sunset", earliest=dt.time(17, 0)),
                                       end=WindowEnd(sun="sunrise", latest=dt.time(6, 0))), SOUTH, sun)
    assert (local(w.start), local(w.end), w.start_by, w.end_by) == (
        dt.datetime(2026, 12, 21, 18), dt.datetime(2026, 12, 22, 5), "event", "event")


def test_the_end_never_runs_into_the_next_nights_start():
    """Sunset 20:00 to 19:00 + 120 the next day would be 21:00: cut back to the next night's 20:00."""
    w = night_mod.window(DEC21, Window(start=WindowStart(sun="sunset"), end=WindowEnd(at=dt.time(19, 0),
                                                                                       offset_min=120)),
                         SOUTH, steady())
    assert (local(w.end), w.end_by) == (dt.datetime(2026, 12, 22, 20), "next_night")


def test_the_trace_says_how_each_edge_was_set():
    sun = table({DEC21: (at(DEC21, 5, 55), at(DEC21, 20, 0)), DEC22: (at(DEC22, 5, 56), at(DEC22, 20, 0))})
    w = night_mod.window(DEC21, EVENING, SOUTH, sun)
    assert night_mod.window_text(w, EVENING, SOUTH) == \
        "waters from 22:00 (sunset 20:00 + 120) to 05:26 (sunrise 05:56 - 30)"
    d = night_mod.window(DEC21, Window(), SOUTH, sun)
    assert night_mod.window_text(d, Window(), SOUTH) == "waters from 00:05 to 05:40 (sunrise 05:55 - 15)"
    late = dataclasses.replace(Window(), end=WindowEnd(sun="sunrise", offset_min=-15, latest=dt.time(5, 0)))
    w = night_mod.window(DEC21, late, SOUTH, sun)
    assert night_mod.window_text(w, late, SOUTH) == "waters from 00:05 to 05:00 (latest 05:00)"


# ---- the settings -----------------------------------------------------------------------------------

def test_settings_of_2026_12_0_load_as_the_same_window():
    old = {**GENERIC, "window": {"start": "00:05:00", "latest_end": "07:00:00", "before_sunrise_min": 15}}
    assert Settings.from_dict(old).window == Window()
    other = {**GENERIC, "window": {"start": "23:30", "latest_end": "06:00", "before_sunrise_min": 40}}
    w = Settings.from_dict(other).window
    assert w == Window(start=WindowStart(at=dt.time(23, 30)),
                       end=WindowEnd(sun="sunrise", offset_min=-40.0, latest=dt.time(6, 0)))
    assert model.upgrade(GENERIC) is GENERIC                    # today's shape: untouched
    assert Settings.from_dict({**GENERIC, "window": {"start": "21:00"}}).window.start == WindowStart(at=dt.time(21))


@pytest.mark.parametrize("edge", [
    {"at": "21:00", "sun": "sunset"}, {"offset_min": 30}, {"sun": "noon"}, {"sun": "sunset", "offset_min": 721},
])
def test_an_edge_needs_exactly_one_event(edge):
    """The form refuses it; one stored anyway still loads, and its night has no window (nothing waters)."""
    data = {**GENERIC, "window": {"start": edge}}
    s = Settings.from_dict(data)
    assert all(p.path.startswith("window.start") for p in F.check(data)) and F.check(data)
    assert night_mod.window(DEC21, s.window, SOUTH, steady()).problem is not None or edge.get("at")


def test_the_year_counts_empty_short_and_cut_nights():
    late_sunset = lambda d: Sun(at(d, 2, 22, NORTH), at(d + dt.timedelta(days=1), 0, 21, NORTH))  # noqa: E731
    y = night_mod.year(EVENING, NORTH, late_sunset, DEC21, 3, days=30)
    assert (y.nights, y.empty, y.short, y.into_next) == (30, 30, 0, 0)
    y = night_mod.year(Window(), SOUTH, steady(sunrise=(0, 15)), DEC21, 3, days=10)
    assert (y.empty, y.short) == (10, 0)                         # 00:05 to 00:00: empty
    y = night_mod.year(Window(), SOUTH, steady(sunrise=(0, 23)), DEC21, 3, days=10)
    assert (y.empty, y.short) == (0, 10)                         # 00:05 to 00:08: under a 3-min pass + 2
    cut = Window(start=WindowStart(sun="sunset"), end=WindowEnd(at=dt.time(19, 0), offset_min=120))
    assert night_mod.year(cut, SOUTH, steady(), DEC21, 3, days=10).into_next == 10


# ---- the night in the state: due, next, the watering night -----------------------------------------

@pytest.fixture
def evening_settings(settings):
    return dataclasses.replace(settings, window=EVENING)


def _state(settings, now):
    return S.tank_full(S.new(settings, now), settings, now)


def test_a_night_is_due_inside_its_window_and_only_once(evening_settings):
    sun = steady()
    s = _state(evening_settings, at(DEC21, 12, 0))
    assert S.night_due(s, evening_settings, at(DEC21, 21, 59), SOUTH, sun) is None
    due = S.night_due(s, evening_settings, at(DEC21, 22, 0), SOUTH, sun)
    assert due.night == DEC21
    late = S.night_due(s, evening_settings, at(DEC22, 3, 0), SOUTH, sun)     # a restart inside the window
    assert late.night == DEC21
    assert S.night_due(s, evening_settings, at(DEC22, 6, 0), SOUTH, sun) is None    # its window is over
    begun = S.begin_night(s, evening_settings, DEC21, due.end, S.Outlook(), window=due, tz=SOUTH)
    assert S.night_due(begun, evening_settings, at(DEC21, 23, 0), SOUTH, sun) is None


def test_an_empty_night_is_due_at_its_start_and_stops_at_once(settings):
    sun = steady(sunrise=(0, 10))
    s = _state(settings, at(DEC21, 0, 0))
    due = S.night_due(s, settings, at(DEC21, 0, 5), SOUTH, sun)
    assert due.problem is NoWindow.EMPTY
    begun = S.begin_night(s, settings, due.night, due.end, S.Outlook(), window=due, tz=SOUTH)
    assert begun.night.no_window == "window_empty" and begun.night.order == ()    # nothing owed
    done, acts = night_mod.step(begun.night, night_mod.Snapshot(now=at(DEC21, 0, 6), tank_available_l=1000.0),
                                settings, begun.mode, {})
    assert done.phase is night_mod.Phase.DONE and done.stopped == "window_empty"
    assert any(isinstance(a, night_mod.Log) and "the window was empty that night" in
               render(a.message) for a in acts)
    after = S.apply_night(begun, settings, done, acts, "dry_run")
    assert S.night_due(after, settings, at(DEC21, 0, 7), SOUTH, sun) is None    # it doesn't begin again


def test_the_next_night_is_the_one_not_yet_over(evening_settings):
    sun = steady()
    assert S.next_night(at(DEC21, 12, 0), evening_settings, SOUTH, sun).night == DEC21
    assert S.next_night(at(DEC22, 3, 0), evening_settings, SOUTH, sun).night == DEC21    # still under way
    s = _state(evening_settings, at(DEC21, 12, 0))
    due = S.night_due(s, evening_settings, at(DEC21, 22, 0), SOUTH, sun)
    begun = S.begin_night(s, evening_settings, DEC21, due.end, S.Outlook(), window=due, tz=SOUTH)
    assert S.next_night(at(DEC22, 3, 0), evening_settings, SOUTH, sun, begun).night == DEC22


def test_a_run_counts_for_the_night_whose_window_began_last(evening_settings, settings):
    sun = steady()
    assert S.watering_night(at(DEC22, 3, 0), evening_settings, SOUTH, sun) == DEC21
    assert S.watering_night(at(DEC22, 21, 0), evening_settings, SOUTH, sun) == DEC21     # a manual evening run
    assert S.watering_night(at(DEC22, 22, 30), evening_settings, SOUTH, sun) == DEC22
    for hh in (0, 6, 12, 21):                                    # the default: the calendar date, from 00:05
        assert S.watering_night(at(DEC22, hh, 30), settings, SOUTH, sun) == DEC22
    assert S.watering_night(at(DEC22, 0, 1), settings, SOUTH, sun) == DEC21


# ---- from the review of F-220 -----------------------------------------------------------------------

def test_a_pass_across_the_months_turn_is_billed_to_the_month_it_started_in(settings):
    """M1: a pass from 23:55 on the last day to 00:09, booked at its close after the month closed at
    00:00:10, counts in the closed month (a run belongs to its start's date) and in the 12 months."""
    s = dataclasses.replace(settings, window=Window(start=WindowStart(at=dt.time(22, 0)),
                                                    end=WindowEnd(at=dt.time(5, 0))))
    jan1 = dt.date(2027, 1, 1)
    st = _state(s, at(dt.date(2026, 12, 20), 12, 0))
    st = S.new_day(st, s, dt.date(2026, 12, 20))
    st = S.new_day(st, s, jan1)                                    # December closes at 00:00:10
    dec = next(m for m in st.closed if m.start.month == 12)
    assert dec.irrigation_m3 == 0
    st = S.book(st, s, "lawn", at(jan1, 0, 9), 14, "auto", night=dt.date(2026, 12, 31))
    dec = next(m for m in st.closed if m.start.month == 12)
    litres = st.runs[-1].litres
    assert litres and dec.irrigation_m3 == pytest.approx(litres / 1000) and dec.cost > 0
    money = S.money(st, s, jan1)
    assert money.irrigation_m3 == 0 and money.spent_12 == pytest.approx(dec.cost)   # not this month, but the 12


def test_tonight_without_sun_times_doesnt_take_the_place_of_last_night_still_open():
    """M2: last night's window runs 01:30-04:30 today; today has no sunset. Last night begins, not today's."""
    may20, may21 = dt.date(2027, 5, 20), dt.date(2027, 5, 21)
    sun = table({may20: (at(may20, 5, 0, NORTH), at(may20, 23, 30, NORTH)), may21: (at(may21, 5, 0, NORTH), None)})
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=EVENING)
    st = _state(s, at(may20, 12, 0, NORTH))
    due = S.night_due(st, s, at(may21, 1, 31, NORTH), NORTH, sun)
    assert due.night == may20 and due.problem is None
    begun = S.begin_night(st, s, due.night, due.end, S.Outlook(), window=due, tz=NORTH)
    assert S.night_due(begun, s, at(may21, 2, 0, NORTH), NORTH, sun) is None       # under way


def test_an_empty_night_that_starts_after_midnight_still_stops_with_its_reason():
    """C1: 65° N, 21 June: the empty window resolves to 02:21-01:52 on the 22nd; it stops at its start."""
    sun = table({JUN21: (at(JUN21, 2, 20, NORTH), at(JUN22, 0, 21, NORTH)),
                 JUN22: (at(JUN22, 2, 22, NORTH), at(JUN22, 23, 59, NORTH)),
                 JUN23: (at(JUN23, 2, 24, NORTH), at(JUN23, 23, 58, NORTH))})
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=EVENING)
    st = _state(s, at(JUN21, 12, 0, NORTH))
    due = S.night_due(st, s, at(JUN22, 2, 22, NORTH), NORTH, sun)
    assert due.night == JUN21 and due.problem is NoWindow.EMPTY


def test_a_clock_start_in_the_skipped_hour_doesnt_stretch_the_window_to_a_day():
    """C2: 02:30 to 03:15 on the night clocks go forward at 02:00: 02:30 is skipped, so the start moves to
    03:30, after the end: an empty night, not 03:30 to 03:15 the next day."""
    tz = zoneinfo.ZoneInfo("Europe/Berlin")
    w = Window(start=WindowStart(at=dt.time(2, 30)), end=WindowEnd(at=dt.time(3, 15)))
    night = night_mod.window(dt.date(2026, 3, 29), w, tz, lambda _d: Sun())
    assert night.problem is NoWindow.EMPTY and night.minutes == 0
    usual = night_mod.window(dt.date(2026, 3, 30), w, tz, lambda _d: Sun())
    assert usual.minutes == 45
    assert night_mod.year(w, tz, lambda _d: Sun(), dt.date(2026, 1, 1), 3).into_next == 0


def test_a_start_moved_to_the_evening_before_begins_on_time(settings):
    """C3: {at: 01:00, offset -120} starts at 23:00 on the evening before its date: it begins then."""
    w = Window(start=WindowStart(at=dt.time(1, 0), offset_min=-120), end=WindowEnd(at=dt.time(5, 0)))
    s = dataclasses.replace(settings, window=w)
    st = _state(s, at(DEC21, 12, 0))
    due = S.night_due(st, s, at(DEC21, 23, 0), SOUTH, steady())
    assert due is not None and due.night == DEC22 and local(due.start) == dt.datetime(2026, 12, 21, 23)


def test_the_year_counts_nights_too_long_to_be_a_night():
    """C4: start = end gives a 24-hour window; the form warns of windows over 16 hours."""
    w = Window(start=WindowStart(at=dt.time(22, 0)), end=WindowEnd(at=dt.time(22, 0)))
    y = night_mod.year(w, SOUTH, steady(), DEC21, 3, days=10)
    assert y.long == 10
    assert night_mod.year(EVENING, SOUTH, steady(), DEC21, 3, days=10).long == 0


def test_a_save_writes_the_window_as_2026_12_0_reads_it_wherever_it_can():
    """Downgrade: a clock start with no offset or limit is saved as "HH:MM:SS"; a sunrise end with a latest
    and an offset of 0 or less as `latest_end` and `before_sunrise_min`. The rest can't be (said in the docs)."""
    from sprink_o_matic.core import fields as F
    old_shape = {**GENERIC, "window": {"start": {"at": "23:30:00"},
                                      "end": {"sun": "sunrise", "offset_min": -40, "latest": "06:00:00"}}}
    out = F.minimal(old_shape)
    assert out["window"] == {"start": "23:30:00", "latest_end": "06:00:00", "before_sunrise_min": 40}
    assert Settings.from_dict(out) == Settings.from_dict(old_shape) and F.minimal(out) == out
    only_latest = {**GENERIC, "window": {"end": {"sun": "sunrise", "offset_min": -15, "latest": "06:00:00"}}}
    assert F.minimal(only_latest)["window"] == {"latest_end": "06:00:00"}
    new_only = {**GENERIC, "window": {"start": {"sun": "sunset", "offset_min": 120},
                                      "end": {"sun": "sunrise", "offset_min": 30, "latest": "06:00:00"}}}
    assert F.minimal(new_only)["window"] == new_only["window"]          # after sunrise: not 2026.12.0's


# ---- stepping the clock: each night begins once (re-review of F-220) ---------------------------------

def _replay(settings, sun, tz, a: dt.datetime, b: dt.datetime, step: dt.timedelta, extra=()):
    """Ask `night_due` at each step from a to b (and at the `extra` instants), as the minute's step and
    the start's timer do, beginning what it gives; a night with a window stays under way to its end, one
    without stops at once. {night: when it began}; a night given twice fails."""
    st = _state(settings, a)
    begun: dict[dt.date, dt.datetime] = {}
    under_way = None
    times = sorted({a + i * step for i in range(int((b - a) / step))} | {t for t in extra if a <= t < b})
    for now in times:
        if under_way is not None and now >= under_way:
            st = dataclasses.replace(st, night=dataclasses.replace(st.night, phase=night_mod.Phase.DONE))
            under_way = None
        if (due := S.night_due(st, settings, now, tz, sun)) is not None:
            assert due.night not in begun, f"{due.night} begun twice"
            begun[due.night] = now
            phase = night_mod.Phase.DONE if due.problem else night_mod.Phase.WAITING
            under_way = None if due.problem else due.end
            st = dataclasses.replace(st, night=dataclasses.replace(st.night, night=due.night, phase=phase))
    return begun


def test_last_night_still_to_come_holds_back_tonight_without_sun_times():
    """M2: night 20 May waters 01:30-04:30 on the 21st, which has no sunset. Stepping each minute from
    noon on the 20th, the 00:00:30 step must not begin night 21 (its no-sun stop) before night 20."""
    may20, may21 = dt.date(2027, 5, 20), dt.date(2027, 5, 21)
    sun = table({may20: (at(may20, 5, 0, NORTH), at(may20, 23, 30, NORTH)),
                 may21: (at(may21, 5, 0, NORTH), None),
                 dt.date(2027, 5, 22): (at(dt.date(2027, 5, 22), 5, 0, NORTH), None)})
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=EVENING)
    begun = _replay(s, sun, NORTH, at(may20, 12, 0, NORTH), at(may21, 12, 0, NORTH), dt.timedelta(minutes=1))
    begun = {n: local(t, NORTH) for n, t in begun.items()}
    assert begun[may20] == dt.datetime(2027, 5, 21, 1, 30) and list(begun)[0] == may20   # first, on time
    assert begun[may21] == dt.datetime(2027, 5, 21, 4, 30)          # then its stop, once last night ended


def test_a_night_without_sun_times_after_a_window_over_a_day_still_stops_with_its_reason():
    """Night 20 May's window runs from 22:00 to 04:30 on the 22nd (over 24 h); night 21 has no start and no
    sun to end it. It can't begin on its date (night 20 is under way all day): it begins, and stops with its
    reason, as soon as night 20 ends, before night 22."""
    may20, may21, may22 = dt.date(2027, 5, 20), dt.date(2027, 5, 21), dt.date(2027, 5, 22)
    sun = table({may20: (at(may20, 5, 0, NORTH), at(may20, 20, 0, NORTH)),
                 may21: (at(may22, 5, 0, NORTH), None),
                 may22: (at(may22, 5, 0, NORTH), at(may22, 20, 0, NORTH)),
                 dt.date(2027, 5, 23): (at(dt.date(2027, 5, 23), 5, 0, NORTH), None)})
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=EVENING)
    w20 = night_mod.window(may20, EVENING, NORTH, sun)
    assert w20.end - w20.start > dt.timedelta(hours=24)
    begun = _replay(s, sun, NORTH, at(may20, 12, 0, NORTH), at(may22, 23, 0, NORTH), dt.timedelta(minutes=10),
                    extra=[w20.start, w20.end])
    begun = {n: local(t, NORTH) for n, t in begun.items()}
    assert list(begun) == [may20, may21, may22]
    assert begun[may21] == dt.datetime(2027, 5, 22, 4, 30)                          # its stop, once 20 ended


def test_a_window_too_short_for_a_pass_ends_with_no_time():
    """A 30-second window (as a night near the polar circle can be) with water owed: the night begins and
    stops at its first step, with no pass and its reason, no time for one."""
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=Window(
        start=WindowStart(at=dt.time(1, 0)), end=WindowEnd(at=dt.time(1, 0, 30))))
    st = dataclasses.replace(_state(s, at(DEC21, 0, 0)), deficits={"lawn": 20.0, "verge": 20.0},
                             mode=model.Mode.DRY_RUN)
    due = S.night_due(st, s, at(DEC22, 1, 0), SOUTH, steady())
    assert due is not None and due.problem is None
    begun = S.begin_night(st, s, due.night, due.end, S.Outlook(), window=due, tz=SOUTH)
    assert begun.night.order                                                   # something was owed
    n, acts = night_mod.step(begun.night, night_mod.Snapshot(now=due.start, tank_available_l=1000.0,
                                                             wind_mean_kmh=1.0, gust_kmh=2.0),
                             s, begun.mode, water.flows(s, begun.learned))
    assert n.phase is night_mod.Phase.DONE and not n.passes and n.stopped == "no_time"
    assert any(isinstance(a, night_mod.Log) and "no time left in the window" in render(a.message) for a in acts)


def _astral(lat: float, lon: float):
    """Sun times at a site as Home Assistant's `get_astral_event_date` gives them (the events of
    that UTC date), None for a day the sun doesn't rise or set (polar day or night)."""
    import functools

    from astral import Observer
    from astral.sun import sunrise, sunset
    obs = Observer(lat, lon)

    @functools.cache
    def sun(d: dt.date) -> Sun:
        def ev(f):
            try:
                return f(obs, d)
            except ValueError:
                return None
        return Sun(ev(sunrise), ev(sunset))
    return sun


@pytest.mark.parametrize("lat, lon, offset_h", [
    (66.5, 25.7, 3), (66.6, 20.0, 2), (69.6, 19.0, 2), (78.2, 15.6, 2),
    (-66.6, -60.0, -3), (-70.0, 2.5, 2), (-70.0, -60.0, -3),
], ids=["66.5N", "66.6N", "69.6N", "78N", "66.6S", "70S+2", "70S-3"])
@pytest.mark.parametrize("window", [
    EVENING,
    Window(start=WindowStart(sun="sunset", offset_min=120, earliest=dt.time(21, 0)),
           end=WindowEnd(sun="sunrise", offset_min=-30, latest=dt.time(7, 0))),
    Window(),
], ids=["evening", "evening-limits", "default"])
def test_over_a_year_at_high_latitudes_each_night_with_a_window_begins_once_inside_it(lat, lon, offset_h, window):
    """Sites near and inside the polar circles, a year stepped every 10 minutes at :30 plus each
    window's start (the timer): every night with a window begins exactly once, inside its window, and no
    night is begun twice. Nights with no time begin at most once."""
    tz = dt.timezone(dt.timedelta(hours=offset_h))
    sun = _astral(lat, lon)
    s = dataclasses.replace(Settings.from_dict(GENERIC), window=window)
    first, days = dt.date(2026, 1, 1), 365
    nights = {first + dt.timedelta(days=i): night_mod.window(first + dt.timedelta(days=i), window, tz, sun)
              for i in range(-1, days + 2)}
    a = dt.datetime.combine(first, dt.time(0, 0, 30), tz)
    b = a + dt.timedelta(days=days)
    begun = _replay(s, sun, tz, a, b, dt.timedelta(minutes=10),
                    extra=[x for w in nights.values() for x in (w.start, w.end) if x is not None])
    inside = [n for n in nights if first < n < first + dt.timedelta(days=days - 2)]
    missed = [(n, nights[n].problem) for n in inside if n not in begun]
    assert not missed, f"never begun: {missed[:5]}"
    valid = [n for n in inside if nights[n].problem is None]
    late = [n for n in valid if not nights[n].start <= begun[n] < nights[n].end]
    assert not late, f"begun outside the window: {late[:5]}"
    assert list(begun) == sorted(begun)                         # in order
    if window == EVENING and abs(lat) >= 67:                    # the replay does pass nights with no time
        assert any(nights[n].problem for n in inside)
