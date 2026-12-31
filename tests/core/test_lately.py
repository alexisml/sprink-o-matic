"""The last rain and the last watering on the panel's Home (D-95): when, how much, and whose."""
import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import codec, fields, home, rain, stored
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Home, Settings
from sprink_o_matic.core.night import Pass, Summary

from tests.conftest import GENERIC
from tests.core.test_sim import TZ
from tests.core.test_view import _everyday, _table

NOW = dt.datetime(2026, 1, 20, 14, 30, tzinfo=TZ)
H, MIN = dt.timedelta(hours=1), dt.timedelta(minutes=1)
TODAY = NOW.date()
DRY = rain.Now()


def _at(hours: float) -> dt.datetime:
    return NOW.replace(minute=0) - hours * H


# ---- the rains kept ----

def test_hours_of_rain_close_to_each_other_are_one_rain():
    got = ()
    for back, mm in ((20, 3.0), (19, 2.0), (14, 1.0)):                   # 4 dry hours between: the same rain
        got = rain.add(got, _at(back), _at(back - 1), mm)
    assert got == ((_at(13), 6.0),)
    assert rain.APART == 6 * H
    assert rain.add(got, _at(13) + rain.APART, _at(6), 2.0) == ((_at(13), 6.0), (_at(6), 2.0))
    assert rain.add(got, _at(13) + rain.APART - MIN, _at(6), 2.0) == ((_at(6), 8.0),)


def test_a_few_drops_dont_take_the_place_of_the_last_rain():
    real, drops = (_at(90), 12.0), (_at(40), 0.4)
    got = rain.add((real,), _at(41), _at(40), 0.4)
    assert got == (real, drops)
    assert rain.add(got, _at(2), _at(1), 0.2) == (real, (_at(1), 0.2))                   # nor do the next ones
    assert rain.add(got, _at(2), _at(1), 5.0) == (real, (_at(1), 5.0))
    assert rain.add(got, _at(38), _at(37), 0.8) == (real, (_at(37), pytest.approx(1.2)))   # it goes on: the drops' rain
    assert rain.add((real, (_at(40), 1.0)), _at(2), _at(1), 5.0) == ((_at(40), 1.0), (_at(1), 5.0))   # two at most


def test_the_balances_hours_make_the_rains_and_a_restart_keeps_them(settings):
    state = dataclasses.replace(S.new(settings, NOW), last_hour=_at(30))
    fell = {25: 2.0, 24: 1.5, 3: 0.3}
    rows = [S.Hour(_at(b), 20.0, 50.0, 5.0, 0.0, None, None if b == 10 else fell.get(b, 0.0))
            for b in range(29, 0, -1)]
    got = S.hours(state, settings, rows, TZ)
    assert got.rains == ((_at(23), 3.5), (_at(2), 0.3))
    assert S.hours(got, settings, rows, TZ).rains == got.rains                           # an hour counts once
    kept = json.loads(json.dumps(stored.dump(got)))
    assert stored.load(kept, S.new(settings, NOW)) == (got, ())
    before = {k: v for k, v in kept.items() if k != "rains"}                             # 2026.12.9's store
    assert stored.load(before, S.new(settings, NOW)) == (dataclasses.replace(got, rains=()), ())


def test_an_hour_the_gauge_was_read_in_ends_its_rain_when_the_gauge_did(settings):
    """Its first rise says how long it had been dry, and its last when it ended; else the whole hour does."""
    def after(first, last):
        row = S.Hour(_at(7), 20.0, 50.0, 5.0, 0.0, None, 2.0, rained=(first, last))
        return S.hours(state, settings, [row], TZ).rains
    state = dataclasses.replace(S.new(settings, NOW), last_hour=_at(8), rains=((_at(12.5), 3.0),))
    assert after(_at(6.5), _at(6.25)) == ((_at(12.5), 3.0), (_at(6.25), 2.0))              # 6 dry hours before it
    assert after(_at(6.5) - MIN, _at(6.25)) == ((_at(6.25), 5.0),)


def test_the_gauges_first_and_last_rise_in_an_hour_are_its_rains():
    """The reading on the hour has the rain of the hour before."""
    got = _samples((90, 1.0), (89, 1.5), (60, 2.0), (59, 2.5), (40, 3.0), (30, 3.0), (0, 3.5))
    assert rain.span(got, NOW - H, NOW - 30 * MIN) == (NOW - 59 * MIN, NOW - 40 * MIN)
    assert rain.span(got, NOW - H, NOW) == (NOW - 59 * MIN, NOW)
    assert rain.span(got, NOW - 2 * H, NOW - H) == (NOW - 89 * MIN, NOW - 60 * MIN)
    assert rain.span(got, NOW - 40 * MIN, NOW - MIN) is None and rain.span([], NOW - H, NOW) is None


# ---- the rain now ----

def _samples(*rows):
    """The daily total by the minutes ago it was read."""
    return [(NOW - m * MIN, v) for m, v in rows]


def _now(samples=(), since=30, rate=None):
    return rain.now(samples, NOW - since * MIN, NOW, min_mmh=0.5, rate_mmh=rate, rose=rain.rise(samples))


def test_the_gauges_rise_since_the_last_hour_counted_is_the_rain_now():
    got = _now(_samples((59, 1.0), (40, 2.0), (30, 3.0), (20, 4.0), (5, 4.6), (0, 4.6)))
    assert (got.raining, got.start, got.at, got.forecast) == (True, NOW - 20 * MIN, NOW - 5 * MIN, False)
    assert got.mm == pytest.approx(1.6)                                    # the 2 mm up to it are counted already
    over = _samples((59, 1.0), (50, 5.0), (31, 5.0), (0, 5.0))             # its rate over the hour is high still
    assert _now(over) == DRY


def test_a_rise_is_rain_now_for_half_an_hour_unless_a_rate_says_otherwise():
    def fell(ago):
        return _now(_samples((59, 1.0), (ago + 1, 1.0), (ago, 3.0), (0, 3.0)), since=59)
    last = rain.STILL_MIN
    assert last == 30
    assert [fell(a).raining for a in (last - 1, last, last + 1)] == [True, True, False]
    assert fell(last + 1).mm == 2.0                                         # over, and not counted yet
    risen = _samples((59, 1.0), (4, 3.0), (0, 3.0))
    assert _now(risen, rate=0.0).raining is False and _now(risen, rate=0.5).raining is True
    assert _now(rate=2.0) == rain.Now(raining=True) and _now() == DRY
    assert _now(_samples((59, 1.0), (4, 1.1), (0, 1.1))).raining is False   # under the least that counts as rain


def test_with_no_least_at_all_a_dry_gauge_is_still_dry():
    flat = _samples((59, 1.0), (0, 1.0))
    for rate in (None, 0.0):
        assert not rain.now(flat, NOW - H, NOW, min_mmh=0.0, rate_mmh=rate, rose=rain.rise(flat)).raining


def test_a_total_put_right_downwards_is_no_rain_now():
    """Put back by less than half, it isn't a new day's: what it rises after is unknown until it passes the old one."""
    got = _now(_samples((59, 10.0), (30, 6.0), (15, 6.0), (5, 7.0), (0, 7.0)), since=59)
    assert got == DRY


def test_the_rain_so_far_doesnt_fall_while_its_first_hour_waits_to_be_counted():
    """The balance has an hour minutes after it ends: what fell as it began is still in the readings then."""
    samples = []
    for m in range(80, -1, -1):                                                          # 0.1 mm a minute from 72 on
        samples = rain.sample(samples, NOW - m * MIN, max(0.0, (72 - m) / 10))
    assert _now(samples, since=72).mm == pytest.approx(7.2)


# ---- what is said of the last rain ----

def _rain(settings, fell=DRY, now=NOW, lang=None, **state):
    got = home.last_rain(dataclasses.replace(S.new(settings, NOW), **state), fell, now)
    return tuple(render(got[k], lang and _table(lang)) for k in ("value", "under"))


def test_the_last_rain_is_how_much_fell_and_when_it_ended(settings):
    ended = (_at(23).astimezone(dt.UTC), 12.4)
    assert _rain(settings, rains=(ended,)) == ("12.4 mm", "ended 2026-01-19 15:00")
    assert _rain(settings, rains=(ended,), lang="es") == ("12.4 mm", "terminó 2026-01-19 15:00")
    assert _rain(settings, rains=(ended, (_at(2), 0.9)))[0] == "12.4 mm"                 # a few drops since
    assert _rain(settings, rains=(ended, (_at(2), 1.0))) == ("1 mm", "ended 2026-01-20 12:00")
    assert _rain(settings, rain.Now(forecast=True), rains=(ended,))[1] == "ended 2026-01-19 15:00 · by the forecast"


def test_what_the_gauge_has_and_the_balance_hasnt_counted_is_in_it(settings):
    now = rain.Now(mm=2.0, start=NOW - 25 * MIN, at=NOW - 20 * MIN)
    assert _rain(settings, now, rains=((_at(0), 3.0),)) == ("5 mm", "ended 2026-01-20 14:10")
    assert _rain(settings, now, rains=((_at(40), 3.0),)) == ("2 mm", "ended 2026-01-20 14:10")
    dry = now.start - rain.APART                                           # another by when it began, not by now
    assert [_rain(settings, now, rains=((d, 3.0),))[0] for d in (dry, dry + MIN)] == ["2 mm", "5 mm"]


def test_while_it_rains_it_is_the_rain_so_far(settings):
    now = rain.Now(raining=True, mm=0.4, start=NOW - 3 * MIN, at=NOW - 2 * MIN)
    assert _rain(settings, now, rains=((_at(0), 3.0),)) == ("3.4 mm", "raining now, so far")
    assert _rain(settings, now, rains=((_at(40), 9.0),), lang="es") == ("0.4 mm", "está lloviendo, hasta ahora")
    none = rain.Now(raining=True)                                          # a rate alone: no hour of it counted yet
    assert _rain(settings, none, rains=((NOW - rain.APART, 9.0),)) == ("—", "raining now")
    assert _rain(settings, none, rains=((NOW - rain.APART + MIN, 9.0),)) == ("9 mm", "raining now, so far")
    assert _rain(settings, none) == _rain(settings, none, rains=((_at(90), 9.0),)) == ("—", "raining now")
    assert _rain(settings, rain.Now(raining=True, forecast=True))[1] == "raining now · by the forecast"


def test_until_a_rain_is_kept_the_days_marks_say_the_day(settings):
    """After an update, or a rain that no hour was kept of."""
    days = tuple((TODAY - dt.timedelta(days=ago), mm) for ago, mm in ((7, 9.0), (5, 7.0), (3, 4.0), (0, 0.2)))
    assert _rain(settings, rain_days=days) == ("4 mm", "2026-01-17")
    assert _rain(settings) == ("—", "none of 1 mm or more recorded")
    assert _rain(settings, rains=((_at(2), 0.9),), lang="es") == ("—", "ninguna de 1 mm o más registrada")


# ---- the last watering ----

LAST = TODAY - dt.timedelta(days=1)


def _run(hour, zone="lawn", source="auto", litres=600.0, day=LAST, minutes=20, **kw):
    when = dt.datetime.combine(day, dt.time(hour), TZ)
    return Run(when, zone, minutes, litres, source, **{"night": None if source == "manual" else day, **kw})


def _night(day=LAST, passes=(), **kw):
    return Summary(day, {}, {}, {}, {}, {}, None, **{"dry_run": False, "estimated": False, **kw}, passes=tuple(
        Pass(r.zone, r.when + MIN, r.minutes, r.litres or 0.0) for r in passes))


def _watering(settings, *runs, nights=(), lang=None):
    """The figure's two lines, and Lawn's own."""
    state = dataclasses.replace(S.new(settings, NOW), runs=runs, nights=tuple(nights))
    got, table = home.last_watering(settings, state, NOW), lang and _table(lang)
    lawn = home.zone_watering(settings, state, "lawn", NOW)
    return tuple(render(x, table) for x in (got["value"], got["under"], lawn))


def test_the_last_watering_is_the_nights_passes_added_up(settings):
    before = LAST - dt.timedelta(days=3)
    runs = (_run(1, day=before), _run(1), _run(2, "verge", litres=400.0), _run(3))
    assert _watering(settings, *runs, nights=[_night(before), _night()]) == (
        "1600 L", "2026-01-19 01:00 · regular night",
        "Last watering: 2026-01-19 01:00 · 1200 L (4 mm) · regular night")
    assert _watering(settings, *runs, nights=[_night()], lang="es")[2] == (
        "Último riego: 2026-01-19 01:00 · 1200 L (4 mm) · noche normal")


def test_a_forced_watering_says_so_also_beside_a_regular_night_of_the_same_date(settings):
    regular, forced = _run(1), _run(20, litres=300.0)
    nights = [_night(passes=[regular]), _night(passes=[forced], force="full")]
    assert _watering(settings, regular, forced, nights=nights)[2] == (
        "Last watering: 2026-01-19 20:00 · 300 L (1 mm) · forced watering")
    assert _watering(settings, regular, nights=nights)[1] == "2026-01-19 01:00 · regular night"
    assert _watering(settings, forced, nights=nights, lang="es")[1] == "2026-01-19 20:00 · riego forzado"
    def by(zone, back):                                 # a forced watering's pass, `back` minutes before the run
        return dataclasses.replace(_night(force="full"), passes=(Pass(zone, forced.when - back * MIN, 20, 300.0),))
    for night in (by("verge", 0), by("lawn", -20), by("lawn", 20), by("lawn", 60)):    # not its own; after; before
        assert _watering(settings, forced, nights=[night])[1] == "2026-01-19 20:00 · regular night"
    assert _watering(settings, _run(20, "verge"), nights=[by("lawn", 0)])[1] == "2026-01-19 20:00 · regular night"


def test_someone_elses_watering_says_so_and_isnt_added_to_ours(settings):
    runs = (_run(1), _run(10, source="manual", litres=150.0), _run(11, source="manual", litres=150.0))
    assert _watering(settings, *runs, nights=[_night()]) == (
        "300 L", "2026-01-19 10:00 · by someone else",
        "Last watering: 2026-01-19 10:00 · 300 L (1 mm) · by someone else")
    assert _watering(settings, *runs, nights=[_night()], lang="es")[1].endswith(" · de alguien más")


def test_a_night_no_longer_kept_says_no_kind_but_for_what_the_run_has(settings):
    assert _watering(settings, _run(1))[1] == "2026-01-19 01:00"
    past = _run(1, extra_l=50.0)
    assert _watering(settings, past)[1] == "2026-01-19 01:00 · forced watering"


def test_a_night_no_longer_kept_keeps_all_its_litres(settings):
    """Only the runs past the money say that they were forced: the others of that night are added all the same."""
    within, past = _run(20, litres=300.0), _run(21, litres=200.0, extra_l=200.0)
    kept = _night(passes=[within, past], force="full")
    assert _watering(settings, within, past, nights=[kept])[:2] == ("500 L", "2026-01-19 20:00 · forced watering")
    theirs, paper = _run(22, source="manual", litres=70.0), _run(22, source="dry_run")
    old = _run(3, day=LAST - dt.timedelta(days=1))
    assert _watering(settings, old, within, past, paper) == (
        "500 L", "2026-01-19 20:00", "Last watering: 2026-01-19 20:00 · 500 L (1.7 mm)")
    assert _watering(settings, within, theirs)[:2] == ("70 L", "2026-01-19 22:00 · by someone else")
    beside = [_run(19, source="manual", litres=70.0), old, paper]                       # none of them of its kind
    assert _watering(settings, *beside, past)[:2] == ("200 L", "2026-01-19 21:00 · forced watering")


def test_a_dry_runs_night_is_no_watering(settings):
    paper = _run(1, source="dry_run")
    none = ("—", "none recorded", "Last watering: none recorded")
    assert _watering(settings, paper, nights=[_night(dry_run=True, passes=[paper])]) == none
    assert _watering(settings) == none and _watering(settings, _run(1, minutes=0)) == none
    assert _watering(settings, lang="es") == ("—", "ninguno registrado", "Último riego: ninguno registrado")
    assert _watering(settings, _run(1, minutes=0.5))[0] == "600 L"
    real = _run(1, day=LAST - dt.timedelta(days=9))
    said = _watering(settings, real, paper, nights=[_night(dry_run=True, force="full", passes=[real, paper])])
    assert said[1] == "2026-01-10 01:00"                                # not the dry run's kind


def test_litres_that_arent_known_or_are_worked_out_are_said_so(settings):
    unknown = _run(1, litres=None)
    assert _watering(settings, unknown)[2] == "Last watering: 2026-01-19 01:00 · 20 min of unknown litres"
    assert _watering(settings, _run(1), unknown)[2].endswith(" · 600 L and 20 min of unknown litres")
    assert _watering(settings, _run(1, estimated=True))[2].endswith(" · about 600 L (2 mm)")
    bare = settings.with_zone("lawn", area_m2=0.0)
    assert _watering(bare, _run(1))[2].endswith(" · 600 L")


def test_a_removed_zones_water_isnt_the_gardens_last(settings):
    assert _watering(settings, _run(1), _run(5, "gone"))[0] == "600 L"


# ---- on Home ----

def test_home_shows_them_unless_others_are_chosen_and_stores_nothing_for_it(settings):
    state = dataclasses.replace(S.new(settings, NOW), runs=(_run(1),), rains=((_at(9), 6.0),))
    got = _everyday(settings, state, NOW, rain=rain.Now(raining=True, mm=1.0, start=NOW, at=NOW))
    assert got["cards"] == ["limit", "water", "last_rain", "last_watering"]
    assert render(got["last"]["last_rain"]["value"]) == "1 mm"
    assert render(got["last"]["last_watering"]["value"]) == "600 L"
    assert [render(z["last_watering"]).split(" · ")[0] for z in got["zones"]] == [
        "Last watering: 2026-01-19 01:00", "Last watering: none recorded"]
    asked = GENERIC | {"home": {"card_3": "last_rain", "card_4": None}}
    assert Settings.from_dict(GENERIC).home == Home() and fields.minimal(asked)["home"] == {"card_4": None}
    none = dataclasses.replace(settings, home=Home(card_3=None, card_4=None))
    assert _everyday(none, state, NOW)["cards"] == ["limit", "water"]


def test_a_state_with_them_is_plain_data(settings):
    state = dataclasses.replace(S.new(settings, NOW), rains=((_at(9), 6.0),))
    assert codec.dump(state)["rains"] == [[_at(9).isoformat(), 6.0]]
