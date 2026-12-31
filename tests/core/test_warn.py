"""The dismissed list (D-62) and the zones' split advice (F-067)."""
import dataclasses
import datetime as dt
import re

from sprink_o_matic.core import uneven, warn
from sprink_o_matic.core.fields import FIELDS, GROUPS
from sprink_o_matic.core.messages import EN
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


def test_each_warning_names_the_settings_page_that_settles_it():
    full = {"window_pct": "100%", "tank_pct": "40%"}
    page = {k.removeprefix("panel.warn."): warn.Warn(k.removeprefix("panel.warn."), full, zone="lawn").settings
            for k in EN if k.startswith("panel.warn.")}
    assert page["refill_small"] == "tank?show=tank_house_lph"                   # an advanced setting: named, so shown
    assert {k for k, p in page.items() if p == "tank"} == {
        *warn.TANK_SENSOR, "tank_ignored", "tank_ignored_flow", "tank_ignored_held", "tank_ignored_again",
        "need_tank", "coverage_short"}
    assert {k for k, p in page.items() if p == "zones/lawn"} == {
        "extreme_suggest", "uneven_weight", "meter_off", "estimate_missing"}
    assert {k for k, p in page.items() if p is None} == {
        "flow_changed", "meter_silent",                                         # nothing to set
        "night_failed", "night_broke",                                          # an error of ours (F-236)
        "settings_held", "settings_held_off", "settings_passed",                # the setting's own page is given (D-93)
        "state_lost", "state_restarted"}
    assert page["price_lost"] == "tariff" and page["budget_gone"] == "budget"
    assert page["need_window"] == "window" and page["need_wind"] == "waits"          # one begins like the other
    assert {re.split("[/?]", p)[0] for p in page.values() if p} <= set(GROUPS)
    assert all(f"panel.page.{re.split('[/?]', p)[0]}_settings" in EN for p in page.values() if p)
    assert all(p.split("=")[1] in {f.key for f in FIELDS} for p in page.values() if p and "=" in p)
    assert warn.Warn("coverage_short", {"window_pct": "80%", "tank_pct": "40%"}).settings == "window"


def test_the_night_that_reached_the_maximum_is_one_per_night_and_the_list_keeps_the_last_five():
    d = {}
    for i in range(7):
        d = warn.dismiss(d, warn.Warn(warn.REACHED, night=dt.date(2027, 1, 1 + i), error=True), NOW)
    assert sorted(k[-2:] for k in d) == ["03", "04", "05", "06", "07"]
    new = warn.Warn(warn.REACHED, night=dt.date(2027, 1, 8), error=True)
    assert warn.sort([new], d, NOW).active == (new,)


def test_the_weekly_slot_comes_once_a_week_at_its_day_and_time():
    mon9 = dt.datetime(2027, 1, 25, 9, 0, tzinfo=dt.UTC)               # a Monday
    at = Notices().weekly_at
    assert (Notices().weekly_day, at) == ("wed", dt.time(9, 0))         # the default, the owner's day
    assert not warn.due(mon9, "mon", at, None)                          # never started: not at once
    assert not warn.due(mon9 - dt.timedelta(minutes=1), "mon", at, mon9 - dt.timedelta(days=3))
    assert warn.due(mon9, "mon", at, mon9 - dt.timedelta(days=3))
    assert not warn.due(mon9 + dt.timedelta(hours=2), "mon", at, mon9)                   # used this week
    assert not warn.due(mon9 + dt.timedelta(days=2), "mon", at, mon9 + dt.timedelta(minutes=1))   # mid-week
    assert warn.due(mon9 + dt.timedelta(days=2), "wed", dt.time(8, 0), mon9)


def test_a_dismissed_entry_unchanged_is_left_as_it_was():
    """No save or push every hour while a dismissed warning holds unchanged; a second dismissal keeps the first
    one's date."""
    d = warn.dismiss({}, W(since="x"), NOW)
    assert warn.sort([W(since="x")], d, NOW + dt.timedelta(hours=5)).dismissed == d
    again = warn.dismiss(d, W(since="y"), NOW + dt.timedelta(days=3))
    assert again["extreme_suggest_lawn"].at == NOW and again["extreme_suggest_lawn"].warn.params == {"since": "y"}


class _Night:
    def __init__(self, parts, split=True, passes=1):
        self.limit = {"split": split, "parts": parts}
        self.passes = passes


def _parts(lawn_left, verge_left, lawn_w=1.0, verge_w=1.0, dropped=True):
    """Verge dropped out of the split (its part under its minimum dose), unless `dropped` is False."""
    return {"lawn": {"weight": lawn_w, "left_mm": lawn_left, "dropped": False},
            "verge": {"weight": verge_w, "left_mm": verge_left, "dropped": dropped}}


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


def test_25_percent_is_not_enough(settings):
    s = settings.with_zone("verge", weight=1.0)
    assert uneven.advice(s, [_Night(_parts(4, 5))] * 10) == []                         # exactly 25% above
    (w,) = uneven.advice(s, [_Night(_parts(4, 6))] * 10)
    assert w.params["suggested"] == "1.5"


def test_a_zone_given_its_dose_or_held_by_its_own_maximum_is_not_uneven(settings):
    """Left drier, but not dropped: its whole dose, or its own maximum, held it; a weight changes nothing."""
    s = settings.with_zone("verge", weight=1.0)
    assert uneven.advice(s, [_Night(_parts(4, 12, dropped=False))] * 10) == []


def test_the_suggestion_taken_ends_it_though_the_old_nights_remain(settings):
    """Suggested from each night's own weight: weight 2 taken, the same nights suggest 2, which is no more."""
    nights = [_Night(_parts(4, 8))] * 6
    (w,) = uneven.advice(settings.with_zone("verge", weight=1.0), nights)
    assert w.params["suggested"] == "2"
    assert uneven.advice(settings.with_zone("verge", weight=2.0), nights) == []


def test_the_others_fully_watered_double_the_weight(settings):
    s = settings.with_zone("verge", weight=1.5)
    (w,) = uneven.advice(s, [_Night(_parts(0, 8, verge_w=1.5))] * 6)
    assert w.params["suggested"] == "3"


def test_a_weight_the_owner_chose_is_judged_too(settings):
    """D-62 drops D-58's exception: every weight is judged."""
    s = settings.with_zone("verge", weight=3.0)
    (w,) = uneven.advice(s, [_Night(_parts(4, 4, verge_w=3.0))] * 6)
    assert w.params["suggested"] == "9"


def test_the_codec_keeps_the_dismissed_list(settings):
    from sprink_o_matic.core import codec
    from sprink_o_matic.core import state as S
    st = dataclasses.replace(S.new(settings, NOW), dismissed=warn.dismiss({}, W(since="x"), NOW), weekly_last=NOW)
    assert codec.load(S.State, codec.dump(st)) == st


def test_a_low_weight_still_gets_a_higher_suggestion(settings):
    """Rounded up: weight 0.5, left 30% drier by weight, gets 1."""
    s = settings.with_zone("verge", weight=0.5)
    (w,) = uneven.advice(s, [_Night(_parts(4, 10.4, verge_w=0.5))] * 6)
    assert w.params["suggested"] == "1"


def test_a_new_lost_price_warns_again_though_an_earlier_one_was_dismissed():
    def lost(*names):
        return [W("price_lost", "", prices=", ".join(names))]

    was = warn.dismiss({}, lost("flat 5", "blocks inf")[0], NOW)
    assert warn.still_lost(was, lost("flat 5", "blocks inf")) == was
    assert warn.still_lost(was, lost("flat 5")) == was                    # one of them typed again: nothing new
    assert warn.still_lost(was, lost("flat 5", "fixed")) == {}            # another one lost
    assert warn.still_lost(was, []) == {}                                 # typed again: the next loss is new


def test_the_tanks_sensor_dismissed_warns_again_at_its_next_failure():
    """F-227: the entry leaves the list once a sensor counts again, or when it failed since another time; the same
    failure, or Off (nothing holds, still silent), changes nothing. Another warning's entry is left alone."""
    failed = lambda since, kind="tank_assumed": [W(kind, "", since=since)]          # noqa: E731
    other = warn.dismiss({}, W("extreme_suggest", "lawn"), NOW)
    was = warn.dismiss(other, failed("10:00")[0], NOW)
    for holding in (failed("10:00"), []):
        assert warn.same_silence(was, holding, silent=True) == was
    assert warn.same_silence(was, failed("16:00"), silent=True) == other             # silent, then unavailable
    assert warn.same_silence(was, [], silent=False) == other


def test_the_button_goes_to_the_page_given_else_to_the_kinds_own():
    assert warn.Warn("settings_held", {}, page="tank").settings == "tank"
    assert warn.Warn("settings_held", {}).settings is None
    assert warn.Warn("budget_gone", {}, page="tank").settings == "tank"                    # the page given goes first
    assert warn.Warn("budget_gone", {}).settings == "budget"
