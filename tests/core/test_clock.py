"""When a daily time comes, by wall clock, on days the clock jumps (D-25's window start, the new day)."""
import datetime as dt
import zoneinfo

import pytest
from sprink_o_matic.core import clock

SANTIAGO = zoneinfo.ZoneInfo("America/Santiago")   # 2026-09-06: 00:00 -> 01:00; 2026-04-04: 24:00 -> 23:00
BERLIN = zoneinfo.ZoneInfo("Europe/Berlin")         # 2026-03-29: 02:00 -> 03:00; 2026-10-25: 03:00 -> 02:00
FIXED = dt.timezone(dt.timedelta(hours=-3))


def local(x, tz):
    return x.astimezone(tz).replace(tzinfo=None)


def test_an_ordinary_day():
    assert local(clock.at(dt.date(2026, 1, 10), dt.time(0, 5), FIXED), FIXED) == dt.datetime(2026, 1, 10, 0, 5)


@pytest.mark.parametrize(("tz", "day", "time", "fires"), [
    (SANTIAGO, dt.date(2026, 9, 6), dt.time(0, 5), dt.datetime(2026, 9, 6, 1, 5)),
    (SANTIAGO, dt.date(2026, 9, 6), dt.time(0, 0, 10), dt.datetime(2026, 9, 6, 1, 0, 10)),
    (BERLIN, dt.date(2026, 3, 29), dt.time(2, 30), dt.datetime(2026, 3, 29, 3, 30)),
])
def test_a_time_the_clock_skips_moves_forward_by_the_change(tz, day, time, fires):
    """F-220 (D-40): a clock time that doesn't exist that day moves forward by the change."""
    assert local(clock.at(day, time, tz), tz) == fires


def test_a_repeated_time_comes_once_at_its_first_occurrence():
    x = clock.at(dt.date(2026, 10, 25), dt.time(2, 30), BERLIN)
    assert x.astimezone(dt.UTC) == dt.datetime(2026, 10, 25, 0, 30, tzinfo=dt.UTC)       # CEST, not CET


def test_the_next_time_from_now():
    t = dt.time(0, 5)
    before = dt.datetime(2026, 9, 5, 23, 0, tzinfo=SANTIAGO)
    assert local(clock.next_at(before, t, SANTIAGO), SANTIAGO) == dt.datetime(2026, 9, 6, 1, 5)
    fired = clock.next_at(before, t, SANTIAGO)
    assert local(clock.next_at(fired, t, SANTIAGO), SANTIAGO) == dt.datetime(2026, 9, 7, 0, 5)   # not twice
    late = dt.datetime(2026, 10, 25, 2, 45, tzinfo=BERLIN)                                 # first 02:45
    assert local(clock.next_at(late, dt.time(2, 30), BERLIN), BERLIN) == dt.datetime(2026, 10, 26, 2, 30)


@pytest.mark.parametrize(("change", "shown"), [(dt.datetime(2026, 10, 25, 1, tzinfo=dt.UTC), "02:00"),
                                               (dt.datetime(2026, 3, 29, 1, tzinfo=dt.UTC), "03:00")])
def test_the_minutes_between_two_moments_are_real_ones_across_a_change(change, shown):
    """Two times of one zone are taken from each other by their wall clocks in Python: an hour out across a change."""
    ten = dt.timedelta(minutes=10)
    before, after = clock.local(change - ten, BERLIN), clock.local(change, BERLIN)
    assert after - before == ten and before + ten == after and before + ten <= after
    assert (f"{after:%H:%M}", after.isoformat()) == (shown, change.astimezone(BERLIN).isoformat())


@pytest.mark.parametrize("zone, at, hour", [
    ("UTC", "12:59", "12:00"), ("Asia/Kolkata", "12:10", "11:30"), ("Asia/Kathmandu", "12:50", "12:45"),
    ("Australia/Adelaide", "00:10", "23:30")])
def test_an_hour_is_the_recorder_s_whatever_the_clocks_are_off_by(zone, at, hour):
    got = clock.hour(dt.datetime.combine(dt.date(2026, 7, 2), dt.time.fromisoformat(at), zoneinfo.ZoneInfo(zone)))
    assert got.tzinfo is dt.UTC and got.minute == 0 and f"{got.astimezone(zoneinfo.ZoneInfo(zone)):%H:%M}" == hour
