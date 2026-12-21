"""The dismissed list (D-62) and the zones' split advice (F-067)."""
import dataclasses
import datetime as dt

from sprink_o_matic.core import uneven, warn
from sprink_o_matic.core.model import Notices

NOW = dt.datetime(2027, 1, 20, 12, 0, tzinfo=dt.UTC)


def W(kind="extreme_suggest", zone="lawn", **params):
    return warn.Warn(kind, params, zone=zone)


def test_a_dismissed_warning_stays_dismissed_and_its_entry_keeps_the_latest():
    d = warn.dismiss({}, W(since="2027-01-10"), NOW)
    got = warn.sort([W(since="2027-02-02"), W("uneven_weight", zone="verge")], d, NOW + dt.timedelta(days=20))
    assert [w.key for w in got.active] == ["uneven_weight_verge"]
    e = got.dismissed["extreme_suggest_lawn"]
    assert e.warn.params == {"since": "2027-02-02"} and e.at == NOW and e.holds
    gone = warn.sort([], got.dismissed, NOW)
    assert not gone.dismissed["extreme_suggest_lawn"].holds          # kept, not holding
    assert warn.restore(gone.dismissed, "extreme_suggest_lawn") == {}


def test_another_zone_or_kind_is_another_warning():
    d = warn.dismiss({}, W(), NOW)
    assert [w.key for w in warn.sort([W(zone="verge")], d, NOW).active] == ["extreme_suggest_verge"]


def test_the_night_that_reached_the_maximum_is_one_per_night_and_the_list_keeps_the_last_five():
    d = {}
    for i in range(7):
        d = warn.dismiss(d, warn.Warn(warn.REACHED, night=dt.date(2027, 1, 1 + i), error=True), NOW)
    assert sorted(k[-2:] for k in d) == ["03", "04", "05", "06", "07"]
    new = warn.Warn(warn.REACHED, night=dt.date(2027, 1, 8), error=True)
    assert warn.sort([new], d, NOW).active == (new,)


def test_the_weekly_reminder_is_due_once_a_week_after_its_day_and_time():
    mon9 = dt.datetime(2027, 1, 25, 9, 0, tzinfo=dt.UTC)               # a Monday
    n = Notices()
    assert not warn.due(mon9, n.weekly_day, n.weekly_at, None, 1)       # never started: not at once
    assert not warn.due(mon9 - dt.timedelta(minutes=1), "mon", n.weekly_at, mon9 - dt.timedelta(days=3), 1)
    assert warn.due(mon9, "mon", n.weekly_at, mon9 - dt.timedelta(days=3), 1)
    assert not warn.due(mon9 + dt.timedelta(hours=2), "mon", n.weekly_at, mon9, 1)          # sent this week
    assert warn.due(mon9 + dt.timedelta(days=3), "mon", n.weekly_at, mon9 - dt.timedelta(days=8), 1)   # late
    assert not warn.due(mon9, "mon", n.weekly_at, mon9 - dt.timedelta(days=3), 0)          # nothing up
    assert warn.due(mon9 + dt.timedelta(days=2), "wed", dt.time(8, 0), mon9, 1)


class _Night:
    def __init__(self, parts, split=True, passes=1):
        self.limit = {"split": split, "parts": parts}
        self.passes = passes


def _parts(lawn_left, verge_left, lawn_w=1.0, verge_w=1.0):
    return {"lawn": {"weight": lawn_w, "left_mm": lawn_left}, "verge": {"weight": verge_w, "left_mm": verge_left}}


def test_a_zone_left_drier_by_weight_on_6_of_10_short_nights_gets_a_higher_weight(settings):
    """Verge (weight 1 here) left twice as dry as Lawn by weight on 6 nights: weight 2 suggested."""
    s = settings.with_zone("verge", weight=1.0)
    nights = [_Night(_parts(4, 8))] * 6 + [_Night(_parts(4, 4))] * 4
    (w,) = uneven.advice(s, nights)
    assert w.key == "uneven_weight_verge" and w.params | {"zone": "Verge"} == {
        "zone": "Verge", "weight": "1", "suggested": "2", "nights": "6", "of": "10"}


def test_five_uneven_nights_or_full_nights_say_nothing(settings):
    s = settings.with_zone("verge", weight=1.0)
    assert uneven.advice(s, [_Night(_parts(4, 8))] * 5 + [_Night(_parts(4, 4))] * 5) == []
    assert uneven.advice(s, [_Night(_parts(4, 8), split=False)] * 10) == []          # full nights
    assert uneven.advice(s, [_Night(_parts(4, 8), passes=0)] * 10) == []             # no pass ran


def test_only_the_last_10_short_nights_count(settings):
    s = settings.with_zone("verge", weight=1.0)
    assert uneven.advice(s, [_Night(_parts(4, 8))] * 6 + [_Night(_parts(4, 4))] * 10) == []


def test_25_percent_is_not_enough_and_the_suggestion_is_at_least_half_a_point_higher(settings):
    s = settings.with_zone("verge", weight=1.0)
    assert uneven.advice(s, [_Night(_parts(4, 5))] * 10) == []                         # exactly 25% above
    (w,) = uneven.advice(s, [_Night(_parts(4, 5.2))] * 10)
    assert w.params["suggested"] == "1.5"


def test_the_others_fully_watered_double_the_weight(settings):
    s = settings.with_zone("verge", weight=1.5)
    (w,) = uneven.advice(s, [_Night(_parts(0, 8, verge_w=1.5))] * 6)
    assert w.params["suggested"] == "3"


def test_a_weight_the_owner_chose_is_judged_too(settings):
    """D-62 drops D-58's exception: every weight is judged."""
    s = settings.with_zone("verge", weight=3.0)
    assert uneven.advice(s, [_Night(_parts(4, 4, verge_w=3.0))] * 6)


def test_the_codec_keeps_the_dismissed_list(settings):
    from sprink_o_matic.core import codec
    from sprink_o_matic.core import state as S
    st = dataclasses.replace(S.new(settings, NOW), dismissed=warn.dismiss({}, W(since="x"), NOW), weekly_last=NOW)
    assert codec.load(S.State, codec.dump(st)) == st
