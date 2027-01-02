"""When a daily wall-clock time comes, on the days the clock jumps (the window's start, the new day).

Home Assistant's time triggers match the wall clock: a time the clock skips never comes that day, and a
repeated one comes twice. The integration schedules its daily steps at the instants given here instead,
by F-220's rule (D-40): a time the clock skips moves forward by the change (02:30 on a 02:00 -> 03:00 day
comes at 03:30), and a repeated time comes once, at its first occurrence."""
from __future__ import annotations

import datetime as dt

# The day's timings, in one place: the runtime schedules by them, the simulator replays by them.
HOURLY_AT_MINUTE = 12                   # the hourly balance: the recorder has compiled the last hour by then
MINUTE_AT_SECOND = 30                   # each minute's step (the tank, the night)
NEW_DAY_AT = dt.time(0, 0, 10)          # the new day: the extreme counter and the billing month


def at(day: dt.date, time: dt.time, tz: dt.tzinfo) -> dt.datetime:
    """The instant of `time` on `day` in `tz`, in UTC: an instant compares safely (an aware local time in
    a repeated hour never equals one in another zone, by Python's rule for ambiguous times). Fold 0 gives
    both rules: a repeated time's first occurrence, and a skipped time read with the offset before the
    jump, which is the same time moved forward by the change."""
    return dt.datetime.combine(day, time, tzinfo=tz).astimezone(dt.UTC)


def local(t: dt.datetime, tz: dt.tzinfo) -> dt.datetime:
    """`t` as the clocks in `tz` show it, for a moment that is kept, compared or counted from: with its offset fixed.
    Python takes one time from another of the same zone, and adds minutes to one, by their wall clocks: an hour out
    when the clocks change in between, so that a valve would stay open an hour longer."""
    t = t.astimezone(tz)
    return t.replace(tzinfo=dt.timezone(t.utcoffset()))


def hour(t: dt.datetime) -> dt.datetime:
    """The start of the hour `t` is in, as the recorder keeps its hourly statistics: UTC's. A local hour isn't one where
    the clocks are a half or a quarter of an hour off, as in India, Nepal or South Australia."""
    return t.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)


def next_at(now: dt.datetime, time: dt.time, tz: dt.tzinfo) -> dt.datetime:
    """The first instant of `time` strictly after `now`."""
    day = now.astimezone(tz).date() - dt.timedelta(days=1)
    while (x := at(day, time, tz)) <= now:   # ends: each day's instant is about a day later, at most 3 steps
        day += dt.timedelta(days=1)
    return x
