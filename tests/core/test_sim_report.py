"""The simulator's report: what a run says, as plain data for the action and the panel."""
import copy
import dataclasses
import datetime as dt
import itertools
import json
import zoneinfo

import pytest
from sprink_o_matic.core import budget, codec, fine, messages, planner, sim, sim_report, tariff
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.model import Settings

from tests.conftest import GENERIC

from .test_sim import FIRST, TZ, run, weather


@pytest.fixture
def settings(settings):
    return dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, float_band_l=250, fill_lpm=40))


AS_OF = dt.datetime(2026, 3, 1, 9, 0, tzinfo=TZ)


def request(**kw):
    return sim_report.Request(**({"start": FIRST, "days": 6} | kw))


def _tried(tried, **stored):
    """The settings a run named as changed, trying `tried` on the made-up settings with `stored`."""
    base = GENERIC | stored
    own, ran = (Settings.from_dict(d) for d in (base, F.override(base, tried)))
    return sim_report.changed(own, ran, tried)


def test_the_settings_changed_are_the_ones_the_run_had_otherwise():
    """However each is written; one not stored has its default, which None puts back."""
    summer = GENERIC["budget"]["summer"]
    zones = [{**z, "kc": 0.55} for z in GENERIC["zones"][:1]] + GENERIC["zones"][1:]
    first, second = (z["key"] for z in zones[:2])
    assert _tried({"budget.summer": str(summer), f"zones.{first}.kc": None, f"zones.{second}.due_mm": 3.21},
                  zones=zones) == (f"zones.{first}.kc", f"zones.{second}.due_mm")
    assert _tried({"budget.summer": summer + 1, "budget.winter": GENERIC["budget"]["winter"]}) == ("budget.summer",)
    assert _tried({}) == _tried({"waits.rest_nights": None}, waits={}) == ()
    assert F.default(F.field("waits.rest_nights")) == 1
    assert _tried({"waits.rest_nights": 1}, waits={}) == ()
    assert _tried({"waits.rest_nights": 2}, waits={}) == ("waits.rest_nights",)


@pytest.mark.parametrize(("end", "tried", "named"), [
    ({"at": "06:00"}, {"window.end.offset_min": -15}, True),        # stored whole: what it leaves out is empty
    ({"at": "06:00"}, {"window.end.offset_min": 0}, False),
    ({"at": "06:00"}, {"window.end.latest": "05:45"}, True),
    ({"at": "06:00"}, {"window.end.at": "06:00"}, False),
    (None, {"window.end.offset_min": -15}, False),                  # none stored: the default edge's own value
    (None, {"window.end.offset_min": -20}, True),
])
def test_a_window_edge_stored_is_whole_and_one_that_isnt_has_the_defaults(end, tried, named):
    assert _tried(tried, window={"end": end} if end else {}) == (tuple(tried) if named else ())


@pytest.mark.parametrize(("end", "tried", "named"), [
    ({"sun": "sunrise"}, {"window.end.sun": None}, ["window.end.sun"]),          # the sun is the same, the rest isn't
    ({"sun": "sunrise"}, {"window.end.sun": None, "window.end.latest": "06:00"}, ["window.end.latest"]),
    ({"sun": "sunrise", "offset_min": -15, "latest": "07:00"}, {"window.end.sun": None}, []),       # as the default
    ({"at": "06:00"}, {"window.end.at": "05:00", "window.end.sun": None}, ["window.end.at"]),       # empty already
    ({"sun": "sunrise"}, {"window.end.sun": None, "window.start.earliest": None}, ["window.end.sun"]),  # the other edge
    ({"at": "05:00"}, {"window.end.at": None, "window.end.offset_min": 0}, ["window.end.at"]),  # the offset stays
    ({"sun": "sunrise"}, {"window.end.sun": None, "window.end.at": "05:00", "window.end.offset_min": 0},
     ["window.end.at", "window.end.sun"]),
])
def test_emptying_part_of_an_edge_is_named_when_the_default_edge_comes_in_its_place(end, tried, named):
    """Whichever part of it is another; not for a part that the run asked for itself."""
    assert _tried(tried, window={"end": end}) == tuple(named)


def test_a_booking_costs_what_it_adds_to_its_month(settings):
    """One rule for the simulator's bookings and the live ledger alike."""
    t0 = dt.datetime(2026, 1, 10, 1, tzinfo=TZ)
    runs = [Run(t0, "lawn", 10, 1300.0, "auto"), Run(t0 + dt.timedelta(days=40), "lawn", 10, 1300.0, "auto")]
    first = budget.booking_cost(runs[:0], runs[0], settings)
    assert first > 0 and budget.booking_cost(runs[:1], runs[1], settings) == pytest.approx(first)  # new month
    house = settings.budget.expected_house_m3
    assert first == tariff.added(house, 0, 1300, settings.tariff)
    assert budget.booking_cost(runs[:1], dataclasses.replace(runs[0], when=t0 + dt.timedelta(days=1)),
                               settings) == tariff.added(house, 1.3, 1300, settings.tariff)   # after the first
    assert budget.booking_cost([], dataclasses.replace(runs[0], source="dry_run"), settings) == 0


def test_the_report_adds_up_the_run(settings):
    r = run(settings, FIRST, 6)
    rep = sim_report.build(r, request(), settings=settings, as_of=AS_OF)
    assert rep.period == (FIRST, FIRST + dt.timedelta(days=5), 6)
    assert rep.totals.litres == r.totals.litres and rep.totals.cost == pytest.approx(r.totals.cost)
    assert rep.totals.nights_watered == sum(1 for d in r.days if sum(d.litres.values()) > 0)
    assert rep.totals.stops == {} and rep.totals.days_past_due == r.totals.days_past_due
    row = rep.days[0]
    assert row.date == FIRST and row.verdicts == {"lawn": "water", "verge": "water"}
    assert row.litres == r.days[0].litres


def test_the_report_sets_the_replay_beside_what_was_booked(settings):
    t = dt.datetime.combine(FIRST, dt.time(1), TZ)
    live = (Run(t - dt.timedelta(days=3), "lawn", 10, 999.0, "auto"),             # before the period
            Run(t, "lawn", 10, 250.0, "manual"), Run(t + dt.timedelta(days=2), "verge", 4, 100.0, "auto"))
    rep = sim_report.build(run(settings, FIRST, 6), request(), settings=settings, as_of=AS_OF, real_runs=live)
    assert rep.real.litres == {"lawn": 250.0, "verge": 100.0} and rep.real.days_watered == 2
    assert rep.real.outside_l == {"lawn": 250.0}                                  # of those, by someone else: no cost
    assert rep.real.cost == budget.booking_cost(live[:2], live[2], settings) > 0
    assert rep.real.dry_run_l == {} and rep.real.kind == "watered"
    assert not {"ledger_dry_run", "ledger_mixed"} & set(rep.notes)


def test_a_ledger_in_dry_run_is_labelled_so(settings):
    """A dry run books on paper: beside the replay it is 'dry run booked', never what was watered."""
    t = dt.datetime.combine(FIRST, dt.time(1), TZ)
    dry = (Run(t, "lawn", 10, 250.0, "dry_run"),)
    rep = sim_report.build(run(settings, FIRST, 3), request(days=3), settings=settings, as_of=AS_OF, real_runs=dry)
    assert rep.real.kind == "dry_run" and rep.real.litres == {} and rep.real.dry_run_l == {"lawn": 250.0}
    assert "ledger_dry_run" in rep.notes
    mixed = dry + (Run(t + dt.timedelta(days=1), "lawn", 10, 250.0, "auto"),)
    rep = sim_report.build(run(settings, FIRST, 3), request(days=3), settings=settings, as_of=AS_OF,
                           real_runs=mixed)
    assert rep.real.kind == "mixed" and "ledger_mixed" in rep.notes
    rep = sim_report.build(run(settings, FIRST, 3), request(days=3), settings=settings, as_of=AS_OF, real_runs=())
    assert rep.real.kind == "none"


def test_the_report_says_what_it_assumed_and_where_data_was_missing(settings):
    day = dt.datetime.combine(FIRST + dt.timedelta(days=1), dt.time(), TZ).astimezone(dt.UTC)
    rows = weather(FIRST, 3, drop={day + i * dt.timedelta(hours=1) for i in range(3)})
    noon = day + 12 * dt.timedelta(hours=1)
    rows = [dataclasses.replace(h, solar_wm2=None) if h.start == noon else h for h in rows]
    r = run(settings, FIRST, 3, rows=rows, accounting=sim.Accounting.DRY_RUN)
    rep = sim_report.build(r, request(days=3, accounting=sim.Accounting.DRY_RUN, forecast="perfect"),
                           settings=settings, as_of=AS_OF)
    assert rep.gaps.missing == 3 and rep.gaps.days == (FIRST + dt.timedelta(days=1),)
    assert rep.gaps.months == {"2026-01": sim.Gaps(3, 4, 3, 1)}
    assert rep.spin_up_from == FIRST - dt.timedelta(days=30)
    assert set(rep.notes) == {"settings_now", "cost_estimated", "start_fresh", "start_mid_month", "wind_hour_mean",
                              "gust_estimated", "forecast_perfect", "dry_run_books_nothing", "station_gaps",
                              "solar_by_normal"}


def test_without_gaps_or_a_forecast_the_notes_say_so(settings):
    rep = sim_report.build(run(settings, FIRST, 2), request(days=2, gust="recorded"), settings=settings,
                           as_of=AS_OF)
    assert set(rep.notes) == {"settings_now", "cost_estimated", "start_fresh", "start_mid_month", "wind_hour_mean",
                              "gust_recorded", "forecast_none"}
    assert rep.gaps == sim_report.Gaps() and rep.gaps.months == {}


def test_a_stopped_night_counts_by_its_reason(settings):
    s = dataclasses.replace(settings, window=dataclasses.replace(
        settings.window, end=dataclasses.replace(settings.window.end, latest=dt.time(1, 0))))
    rep = sim_report.build(run(s, FIRST, 2), request(days=2), settings=s, as_of=AS_OF)
    assert sum(rep.totals.stops.values()) >= 1 and set(rep.totals.stops) <= {"no_time", "window_closed"}
    assert rep.days[0].stopped in rep.totals.stops


def test_a_year_s_report_stays_small(settings):
    """Script and automation traces keep an action's response."""
    year = sim_report.build(run(settings, FIRST, 365, traces=False), request(days=365), settings=settings,
                            as_of=AS_OF)
    assert len(json.dumps(codec.dump(year))) < 400_000


def test_the_report_is_plain_json_and_loads_back(settings):
    rep = sim_report.build(run(settings, FIRST, 3), request(days=3), settings=settings, as_of=AS_OF,
                           real_runs=(Run(dt.datetime.combine(FIRST, dt.time(1), TZ), "lawn", 5, 125.0, "auto"),))
    data = json.loads(json.dumps(codec.dump(rep)))
    assert codec.load(sim_report.Report, data, strict=False) == rep


def test_every_note_reads_in_both_languages(settings):
    """Each note key the report can give has its sentence in English and Spanish, with the same blanks."""
    import pathlib
    es = json.loads((pathlib.Path(sim_report.__file__).parents[1] / "messages" / "es.json").read_text())
    keys = {"settings_now", "wind_hour_mean", "cost_estimated", "gust_recorded", "gust_estimated", "forecast_none",
            "forecast_perfect", "start_fresh", "dry_run_books_nothing", "station_gaps", "solar_by_normal",
            "ledger_dry_run", "ledger_mixed", "rain_in_hour"}
    for k in keys:
        assert messages.placeholders(messages.EN[f"sim.note.{k}"]) == messages.placeholders(es[f"sim.note.{k}"])
    rep = sim_report.build(run(settings, FIRST, 1), request(days=1), settings=settings, as_of=AS_OF)
    said = [messages.render(m) for m in sim_report.note_messages(rep)]
    assert len(said) == len(rep.notes) and f"from {FIRST - dt.timedelta(days=30)}" in " ".join(said)


TODAY = dt.date(2027, 3, 10)


def test_a_request_defaults_to_the_last_30_days_ending_yesterday():
    r = sim_report.request({}, TODAY, "normal")
    assert (r.start, r.days, r.care, r.accounting, r.forecast, r.settings) == \
        (TODAY - dt.timedelta(days=30), 30, "normal", sim.Accounting.AS_IF_WATERED, "none", {})
    r = sim_report.request({"start": "2027-03-06", "days": 3, "care": "tight",
                            "accounting": "dry_run", "settings": {"budget.summer": 1}}, TODAY, "normal")
    assert (r.start, r.days, r.care, r.accounting, r.settings) == \
        (dt.date(2027, 3, 6), 3, "tight", sim.Accounting.DRY_RUN, {"budget.summer": 1})


@pytest.mark.parametrize(("data", "key", "says"), [
    ({"days": 0}, "sim_days", {"max": "400"}),
    ({"days": sim_report.DAYS_MAX + 1}, "sim_days", {"max": "400"}),
    ({"start": "2027-03-06", "days": 5}, "sim_future", {"last": "2027-03-10", "today": "2027-03-10"}),
    ({"start": "2027-03-12", "days": 1}, "sim_future", {"last": "2027-03-12", "today": "2027-03-10"}),
])
def test_a_request_out_of_bounds_is_refused_by_name(data, key, says):
    with pytest.raises(sim_report.Refused) as err:
        sim_report.request(data, TODAY, "normal")
    assert (err.value.key, err.value.placeholders) == (key, says)


def test_the_longest_request_and_the_last_day_are_accepted():
    assert sim_report.request({"days": sim_report.DAYS_MAX}, TODAY, "normal").days == 400
    assert sim_report.request({"start": "2027-03-06", "days": 4}, TODAY, "normal").days == 4      # to yesterday


def test_rest_nights_by_zone_flow_through_the_replay_and_its_counts():
    """D-37/D-50: rest nights set per zone (the lawn rests 3, the verge none, the general 1) reach the replay's
    nights: after each watering the lawn shows `watered_last_night` then `resting`, the verge may water the
    next night. The report's rows say so, and its counts add up from the rows."""
    data = copy.deepcopy(GENERIC)
    data["waits"]["rest_nights"] = 1
    data["zones"][0]["rest_nights"], data["zones"][1]["rest_nights"] = 3, 0
    s = Settings.from_dict(data)
    s = dataclasses.replace(s, tank=dataclasses.replace(s.tank, float_band_l=250, fill_lpm=40))
    rep = sim_report.build(run(s, FIRST, 12), request(days=12), settings=s, as_of=AS_OF)
    lawn = [r.verdicts["lawn"] for r in rep.days]
    verge = [r.verdicts["verge"] for r in rep.days]
    for i in (i for i, v in enumerate(lawn) if v == "water"):
        assert lawn[i + 1:i + 4] == ["watered_last_night", "resting", "resting"][:len(lawn) - i - 1]
    assert lawn.count("resting") >= 2
    assert any(a == b == "water" for a, b in zip(verge, verge[1:], strict=False))    # no rest for the verge
    assert "resting" not in verge and "watered_last_night" not in verge
    assert rep.totals.nights_watered == [r.reason for r in rep.days].count("watered")
    assert rep.totals.litres == {z: pytest.approx(sum(r.litres.get(z, 0.0) for r in rep.days))
                                 for z in ("lawn", "verge")}
    assert rep.totals.days_past_due == {z: sum(z in r.past_due for r in rep.days) for z in ("lawn", "verge")}
    assert rep.totals.verdicts["lawn"]["resting"] == lawn.count("resting") >= 2          # the tally per verdict
    assert rep.totals.verdicts == {z: {v: [r.verdicts.get(z) for r in rep.days].count(v)
                                       for v in {r.verdicts[z] for r in rep.days if z in r.verdicts}}
                                   for z in ("lawn", "verge")}


def test_what_a_replay_assumed_inside_an_hour_is_counted_and_said(settings):
    """The report doesn't read as measured where it assumed: per night (rows) and in all (totals), the nights
    whose rain or wind was decided inside an hour the station's history doesn't keep, and notes that say how
    many. Without the wind's recorded range every watering night counts for the wind."""
    wet = dt.datetime.combine(FIRST + dt.timedelta(days=2), dt.time(1), TZ).astimezone(dt.UTC)
    rows = weather(FIRST, 3, rain=lambda h: 0.05 if h == wet else 0.0)
    rep = sim_report.build(run(settings, FIRST, 3, rows=rows), request(days=3), settings=settings, as_of=AS_OF)
    assert [r.assumed for r in rep.days] == [("wind",), (), ("rain", "wind")]           # night 2 rests
    assert rep.totals.nights_assumed == {"rain": 1, "wind": 2}
    assert "rain_in_hour" in rep.notes and "wind_hour_mean" in rep.notes
    said = {m.key: messages.render(m) for m in sim_report.note_messages(rep)}
    assert "1" in said["sim.note.rain_in_hour"] and "2" in said["sim.note.wind_hour_mean"]
    dry = sim_report.build(run(settings, FIRST, 3), request(days=3), settings=settings, as_of=AS_OF)
    assert "rain_in_hour" not in dry.notes and dry.totals.nights_assumed == {"rain": 0, "wind": 2}


def test_every_refusal_of_the_settings_reads_in_both_languages():
    """Every reason the settings table can give (fields.py) has its sentence (test_report.py holds the Spanish to the
    same keys and blanks); the refusal names each path with its reason, the range from the row."""
    import pathlib
    import re

    from sprink_o_matic.core import fields as F
    src = pathlib.Path(F.__file__).read_text()
    codes = set(re.findall(r'(?:Problem\([^,]+,\s*"|Unread\("|"problem\.)(\w+)"\s*[),]', src))
    codes -= {"bad_rows"}                                       # each says which: rows_*
    es = json.loads((pathlib.Path(sim_report.__file__).parents[1] / "messages" / "es.json").read_text())
    assert codes >= {"out_of_range", "bad_key", "unknown", "whole_number", "rows_rising", "duplicate_key"}
    assert {f"problem.{c}" for c in codes} <= set(messages.EN)
    said = messages.render(F.refusal([F.check_value(F.field("waits.gust_kmh"), -1),
                                      F.Problem("zones.lawn.key", "bad_key")]), es)
    assert said.startswith("waits.gust_kmh: ") and "200 km/h" in said and "; zones.lawn.key: " in said


# ---- what a run reads (the Home Assistant layer only fetches it) ---------------------------------------

def test_a_run_reads_its_days_and_the_spin_up_before_them():
    """From midnight SPIN_UP_DAYS + 1 days before the start (the balance's spin-up and the hour before it)
    to the midnight after the last day, local, as instants."""
    first, last = sim_report.history_span(request(days=6), TZ)
    assert first == dt.datetime.combine(FIRST - dt.timedelta(days=31), dt.time(), TZ).astimezone(dt.UTC)
    assert last == dt.datetime.combine(FIRST + dt.timedelta(days=6), dt.time(), TZ).astimezone(dt.UTC)


@pytest.mark.parametrize(("entities", "refused"), [
    ({"rain_daily": "sensor.rain_today"}, False),
    ({"rain_rate": "sensor.rain_rate"}, False),
    ({"forecast": "weather.home"}, True),                         # a forecast keeps no past
    ({}, True),
])
def test_only_a_rain_gauge_can_be_replayed(entities, refused):
    if refused:
        with pytest.raises(sim_report.Refused) as err:
            sim_report.replayable(entities)
        assert err.value.key == "sim_no_rain_history"
    else:
        sim_report.replayable(entities)


def test_the_inputs_from_the_recorder():
    """The flag set or not (D-35), the gust recorded or estimated from the hour's mean (C-4), the forecast
    none or perfect (S-4): each from what the install has and the request asks."""
    rows = weather(FIRST, 1)
    sun = {FIRST: night_mod.Sun(dt.datetime.combine(FIRST, dt.time(6), TZ), None)}
    plain, gust = sim_report.inputs(rows, {}, {}, entities={"rain_daily": "s"}, request=request(), sun=sun)
    assert (plain.raining_set, gust, plain.forecast(rows[0].start)) == (False, "estimated", None)
    assert plain.sun(FIRST) == sun[FIRST] and plain.sun(FIRST + dt.timedelta(days=9)) == night_mod.Sun()
    assert plain.hours == tuple(rows)
    full, gust = sim_report.inputs(rows, {rows[3].start: 31.0}, {}, entities={"rain_daily": "s", "raining": "b"},
                                   request=request(forecast="perfect"), sun=sun)
    assert (full.raining_set, gust, full.minute(rows[3].start).gust_kmh) == (True, "recorded", 31.0)
    assert full.forecast(rows[0].start) == sim.perfect_forecast(rows)(rows[0].start)


# ---- what a page draws: each zone's mark, the day's rain, and one reason for each night ------------------

def _day(verdicts=None, *, watered=False, waits=None, stopped=None):
    """A day of a run whose night decided `verdicts`; None: its night isn't over."""
    night = None if verdicts is None else night_mod.Summary(FIRST, verdicts, {}, {}, {}, waits or {}, stopped, True,
                                                            True)
    return sim.Day(FIRST, {}, frozenset(), {}, 0.0, night, watered=watered)


@pytest.mark.parametrize(("day", "reason"), [
    (_day({"lawn": "water", "verge": "no_budget"}, watered=True), "watered"),         # any water at all
    (_day(None, watered=True), "watered"),                                            # not over, and it gave some
    (_day(None), None),
    (_day({"lawn": "no_budget"}), "money"),
    (_day({"lawn": "rain_forecast"}), "rain"), (_day({"lawn": "soil_wet"}), "rain"),
    (_day({"lawn": "water"}, waits={"rain": 90, "wind": 30}, stopped="window_closed"), "rain"),
    (_day({"lawn": "water"}, waits={"rain": 30, "wind": 90}, stopped="window_closed"), "waited"),
    (_day({"lawn": "water"}, waits={"soak": 200, "rain": 30}, stopped="window_closed"), "rain"),   # no hold
    (_day({"lawn": "water"}, stopped="no_time"), "waited"), (_day({"lawn": "water"}), "waited"),
    (_day({"lawn": "spaced_out"}), "waited"), (_day({"lawn": "too_small"}), "waited"),
    (_day({"lawn": "water"}, waits={"rain": 90}, stopped="daily_cap"), "problem"),    # its time didn't run out
    (_day({"lawn": "no_flow"}), "problem"), (_day({"lawn": "rain_unknown"}), "problem"),
    (_day({"lawn": "resting"}), "rested"), (_day({"lawn": "watered_last_night"}), "rested"),
    (_day({"lawn": "not_due"}), "not_needed"),
    (_day({}), "not_needed"),
])
def test_a_night_has_one_reason_for_the_whole_garden(day, reason):
    assert sim_report.night_reason(day) == reason


@pytest.mark.parametrize(("first", "then", "reason"), [
    ("no_flow", "no_budget", "problem"), ("no_budget", "rain_forecast", "money"),
    ("rain_forecast", "spaced_out", "rain"), ("spaced_out", "resting", "waited"), ("resting", "not_due", "rested"),
])
def test_between_zones_the_reason_that_kept_water_from_one_goes_first(first, then, reason):
    """Whichever zone has it: a problem, money, rain, another wait, a rest, and only then that none needed water."""
    assert sim_report.night_reason(_day({"lawn": first, "verge": then})) == reason
    assert sim_report.night_reason(_day({"lawn": then, "verge": first})) == reason


@pytest.mark.parametrize(("hours", "notes"), [
    (0, set()), (1, {"station_gaps"}), (24, {"station_gaps"}), (25, {"station_gaps_many"})])
@pytest.mark.parametrize("lacks", ["et0_filled", "rain_unknown"])
def test_many_hours_with_no_data_are_said_louder(settings, hours, notes, lacks):
    """Past a fifth of the hours, 24 of 5 days', as the month's need draws its line: the rain's or the rest's."""
    done = run(settings, FIRST, 5)
    days = [dataclasses.replace(d, gaps=sim.Gaps()) for d in done.days]
    days[1] = dataclasses.replace(days[1], gaps=sim.Gaps(**{lacks: hours}))
    rep = sim_report.build(dataclasses.replace(done, days=tuple(days)), request(days=5), settings=settings, as_of=AS_OF)
    assert {k for k in rep.notes if k.startswith("station_gaps")} == notes


def test_the_money_is_written_as_everywhere_else(settings):
    """The cost, the ledger's when it was given, and the budgets tried; nothing else that was tried is money."""
    ask = request(days=2, settings={"budget.summer": "1500", "waits.rest_nights": 2})
    done = run(settings, FIRST, 2)
    alone = sim_report.build(done, ask, settings=settings, as_of=AS_OF)
    cost = messages.money(alone.totals.cost)
    assert sim_report.money_said(alone) == {"cost": cost, "budget.summer": "$ 1 500"}
    beside = sim_report.build(done, ask, settings=settings, as_of=AS_OF, real_runs=())
    assert sim_report.money_said(beside) == {"cost": cost, "real": "$ 0", "budget.summer": "$ 1 500"}


NONE_LEFT = messages.Message("why.no_budget", {"left": "100", "litres": "800", "left_estimated": "", "estimated": ""})


@pytest.mark.parametrize(("why", "night", "says"), [
    ("water", {"delivered_l": {"lawn": 1700.4}}, "watered, about 1700 L"),
    ("water", {"delivered_l": {"lawn": 1700.0}, "short_l": {"lawn": 300.0}, "stopped": "window_closed",
               "waits_min": {"wind": 40}}, "watered, about 1700 L, waited: wind"),
    ("water", {"short_l": {"lawn": 800.0}, "stopped": "window_closed", "waits_min": {"rain": 90}}, "waited: raining"),
    ("water", {"short_l": {"lawn": 800.0}, "stopped": "daily_cap"},
     "the night stopped: the controller's daily limit was reached"),
    ("water", {}, "got no water in the end"),
    ("paused", {"delivered_l": {"lawn": 500.0}, "short_l": {"lawn": 100.0}}, "watered, about 500 L"),  # paused half-way
    ("not_due", {}, "didn't need water"),
    ("no_budget", {"reasons": {"lawn": NONE_LEFT}}, "didn't water: the budget didn't reach (100 of 800 L)"),
    ("resting", {"reasons": {"lawn": messages.Message("why.resting")}}, "waited: was resting after a watering"),
    ("paused", {"reasons": {"lawn": messages.Message("why.paused")}}, "was paused"),
])
def test_a_night_says_what_each_zone_did_as_home_does(settings, why, night, says):
    """In the past, whatever the simulated mode: a replay runs in dry run, and what held it is told as it is Live."""
    what = {"reasons": {}, "delivered_l": {}, "short_l": {}, "waits_min": {}, "stopped": None} | night
    day = sim.Day(FIRST, {}, frozenset(), {}, 0.0, night_mod.Summary(FIRST, {"lawn": why}, dry_run=True, estimated=True,
                                                                     **what))
    first, *_ = [messages.render(m) for m in sim_report.night_says(day, settings, on_paper=False)]
    assert first == f"{settings.zone('lawn').name}: {says}"


def test_a_night_says_every_zone_and_the_rain_and_an_open_one_nothing(settings):
    def says(day, **kw):
        return [messages.render(m) for m in sim_report.night_says(day, settings, **{"on_paper": False} | kw)]
    lawn, verge = (z.name for z in settings.zones)
    dry = _day({"lawn": "not_due", "verge": "not_due"})
    assert says(dry) == [f"{lawn}: didn't need water", f"{verge}: didn't need water"]
    assert says(dataclasses.replace(dry, rain_mm=12.4))[2:] == ["rained 12 mm"]
    assert says(dataclasses.replace(dry, rain_mm=1.0))[2:] == ["rained 1 mm"]
    assert says(dataclasses.replace(dry, rain_mm=0.9))[2:] == []
    assert says(_day(None, watered=True)) == []
    wet = dataclasses.replace(dry.night, verdicts={"lawn": "water"}, delivered_l={"lawn": 500.0})
    assert says(dataclasses.replace(dry, night=wet), on_paper=True)[0] == \
        f"{lawn}: dry run: would have watered about 500 L"


def test_a_nights_water_is_told_on_its_night_though_the_day_has_only_some(settings):
    """A row's litres go by date. What the night says of them is all of its own, on the day it began; on paper when
    the run counts them so."""
    s = _starting(settings, dt.time(23, 30))
    r = run(s, FIRST, 2)
    rep = sim_report.build(r, request(days=2), settings=s, as_of=AS_OF)
    first, second = ([messages.render(m) for m in d.says] for d in rep.days)
    lawn = sum(x.litres for x in r.state.runs if x.zone == "lawn")
    assert first[0].endswith(f"watered, about {lawn:.0f} L") and rep.days[1].reason == "rested"
    assert sum(rep.days[1].litres.values()) > 0 and not any(" L" in line for line in second)
    paper = sim_report.build(r, request(days=2, accounting=sim.Accounting.DRY_RUN), settings=s, as_of=AS_OF)
    assert messages.render(paper.days[0].says[0]).endswith(f"would have watered about {lawn:.0f} L")


def test_every_reason_of_a_night_has_its_words():
    """English here; test_report.py holds the Spanish to the same keys."""
    assert {k.removeprefix("panel.sim.night.") for k in messages.EN if k.startswith("panel.sim.night.")} == \
        set(sim_report.NightReason)


def test_a_night_reads_as_home_would_colour_it():
    """Home's tones (fine.py) decide both, so that a mark means the same in both places: of two zones, the worst."""
    tones = {"money": "bad", "problem": "bad", "rain": "wait", "waited": "wait", "rested": "wait", "not_needed": "good"}
    dry = set(planner.Why) - {planner.Why.WATER} - fine.BY_HAND
    for lawn, verge in itertools.product(dry, repeat=2):
        worst = fine.worst((fine.verdict_tone(lawn), fine.verdict_tone(verge)))
        assert tones[sim_report.night_reason(_day({"lawn": lawn, "verge": verge}))] == worst, (lawn, verge)


def test_a_replays_nights_say_what_kept_them_dry(settings):
    """Through the whole run: calm, always windy, rain all night, and no money."""
    def reasons(s=settings, rows=None):
        return [r.reason for r in sim_report.build(run(s, FIRST, 3, rows=rows), request(days=3), settings=s,
                                                   as_of=AS_OF).days]
    poor = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, summer=1.0, winter=1.0))
    night = {dt.datetime.combine(FIRST + dt.timedelta(days=d), dt.time(h), TZ).astimezone(dt.UTC)
             for d in range(3) for h in range(8)}
    assert reasons()[:2] == ["watered", "rested"]
    assert reasons(rows=weather(FIRST, 3, wind=99.0)) == ["waited"] * 3
    assert reasons(rows=weather(FIRST, 3, rain=lambda h: 1.0 if h in night else 0.0))[0] == "rain"
    assert reasons(poor) == ["money"] * 3


def _starting(settings, at, offset_min=0.0):
    return dataclasses.replace(settings, window=dataclasses.replace(settings.window, start=dataclasses.replace(
        settings.window.start, at=at, offset_min=offset_min)))


@pytest.mark.parametrize("at", [dt.time(0, 5), dt.time(22), dt.time(23, 30)])
def test_the_same_waterings_count_the_same_simulated_and_real(settings, at):
    """The replay is read beside what was booked: a night across midnight is one in both."""
    s = _starting(settings, at)
    r = run(s, FIRST, 8)
    booked = tuple(dataclasses.replace(x, source="auto") for x in r.state.runs)
    rep = sim_report.build(r, request(days=8), settings=s, as_of=AS_OF, real_runs=booked)
    assert rep.real.days_watered == rep.totals.nights_watered > 1
    assert rep.real.litres == pytest.approx(rep.totals.litres) and rep.real.cost == pytest.approx(rep.totals.cost)
    assert all(x.litres > 0 for x in booked)              # no pass of a run is empty: any one is a night watered


def test_the_end_of_the_night_before_the_period_is_in_its_litres_and_is_none_of_its_nights(settings):
    """The litres go by date, as the replay's do; the night began before the first day, so no row is its."""
    before = FIRST - dt.timedelta(days=1)
    live = (Run(dt.datetime.combine(FIRST, dt.time(0, 30), TZ), "lawn", 10, 250.0, "auto", night=before),)
    real = sim_report.build(run(settings, FIRST, 2), request(days=2), settings=settings, as_of=AS_OF,
                            real_runs=live).real
    assert real.litres == {"lawn": 250.0} and real.days_watered == 0 and real.kind == "watered"


def test_a_window_set_back_to_the_evening_before_leaves_the_last_evenings_night_without_a_row(settings):
    """A known limit: such a night has the date of the next day, which is past the run's last row. Its litres of that
    evening are in the last day's and in the totals."""
    r = run(_starting(settings, dt.time(0, 5), -180.0), FIRST, 2)
    rep = sim_report.build(r, request(days=2), settings=settings, as_of=AS_OF)
    assert {x.night for x in r.state.runs} == {FIRST, FIRST + dt.timedelta(days=2)}
    assert [d.reason for d in rep.days] == ["watered", "rested"] and rep.totals.nights_watered == 1
    assert sum(rep.days[1].litres.values()) > 0


def test_a_night_across_midnight_is_watered_once(settings):
    """It gives water on two dates (the litres are each date's) and is one night: the one it began on."""
    s = _starting(settings, dt.time(23, 30))
    rep = sim_report.build(run(s, FIRST, 2), request(days=2), settings=s, as_of=AS_OF)
    assert all(sum(r.litres.values()) > 0 for r in rep.days)
    assert [r.reason for r in rep.days] == ["watered", "rested"] and rep.totals.nights_watered == 1


def test_a_days_rain_is_the_stations_as_the_balance_was_given_it(settings):
    """By local day, an hour with no reading as none; the same sums the state keeps for Home."""
    at = dt.datetime.combine(FIRST, dt.time(), TZ).astimezone(dt.UTC)
    hour = dt.timedelta(hours=1)
    fell = {at - hour: 9.0, at: 1.5, at + 23 * hour: 2.0, at + 24 * hour: 4.0}
    rows = [dataclasses.replace(h, rain_mm=None) if h.start == at + 5 * hour else h
            for h in weather(FIRST, 3, rain=lambda h: fell.get(h, 0.0))]
    r = run(settings, FIRST, 3, rows=rows)
    rep = sim_report.build(r, request(days=3), settings=settings, as_of=AS_OF)
    assert [d.rain_mm for d in rep.days] == [3.5, 4.0, 0.0]
    assert {d.date: d.rain_mm for d in rep.days if d.rain_mm} == \
        {d: mm for d, mm in r.state.rain_days if d >= FIRST}


@pytest.mark.parametrize(("zone", "day", "hours"), [
    ("America/New_York", dt.date(2026, 3, 8), 23), ("America/New_York", dt.date(2026, 11, 1), 25),
    ("Australia/Sydney", dt.date(2026, 10, 4), 23), ("Australia/Sydney", dt.date(2026, 4, 5), 25),
    ("America/Santiago", dt.date(2026, 9, 6), 23), ("America/Santiago", dt.date(2026, 4, 4), 25),    # at midnight
])
def test_a_day_whose_clocks_change_has_the_rain_of_all_its_hours_and_no_other(settings, zone, day, hours):
    tz = zoneinfo.ZoneInfo(zone)
    r = run(settings, day, 2, rows=weather(day, 2, tz, rain=lambda h: 1.0), tz=tz)
    assert [d.rain_mm for d in r.days] == [hours, 24]
    assert sim.gaps({}, day, tz, settings).missing == hours                       # and so has its count of gaps


def test_the_report_has_the_deficit_each_zone_waters_at_in_that_run(settings):
    """Of the settings the run used, not the entry's own."""
    zones = (dataclasses.replace(settings.zones[0], due_mm=settings.zones[0].due_mm + 2), *settings.zones[1:])
    ran = dataclasses.replace(settings, zones=zones)
    r = run(ran, FIRST, 1)
    assert sim_report.build(r, request(days=1), settings=settings, as_of=AS_OF, ran=ran).due_mm == \
        {z.key: z.due_mm for z in zones}
    assert sim_report.build(r, request(days=1), settings=settings, as_of=AS_OF).due_mm == \
        {z.key: z.due_mm for z in settings.zones}


# ---- what the page can choose: the billing months, and since when --------------------------------------

def _reading(settings, day):
    return dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, reading_day=day))


@pytest.mark.parametrize(("reading_day", "noted"), [(FIRST.day - 1, True), (FIRST.day, False), (FIRST.day + 1, True)])
def test_a_run_from_inside_a_billing_month_says_whose_money_it_has(settings, reading_day, noted):
    """By the reading day of the run, not of the entry's settings."""
    ran = _reading(settings, reading_day)
    rep = sim_report.build(run(ran, FIRST, 1), request(days=1), settings=_reading(settings, FIRST.day + noted + 3),
                           as_of=AS_OF, ran=ran)
    assert ("start_mid_month" in rep.notes) is noted


def _months(settings, today, reading_day=1, first_day=dt.date(2020, 1, 1)):
    return sim_report.months(today, first_day, _reading(settings, reading_day).budget)


def test_the_billing_months_go_from_the_one_under_way_back_to_the_first_day(settings):
    got = _months(settings, dt.date(2027, 3, 10), first_day=dt.date(2026, 11, 20))
    assert [(m.start, m.days) for m in got] == [
        (dt.date(2027, 3, 1), 31), (dt.date(2027, 2, 1), 28), (dt.date(2027, 1, 1), 31), (dt.date(2026, 12, 1), 31),
        (dt.date(2026, 11, 1), 30)]
    assert [m.enough for m in got] == [True, True, True, True, False]          # November starts before the 20th
    to_the_day = _months(settings, dt.date(2027, 3, 10), first_day=dt.date(2026, 12, 1))
    assert [(m.start.month, m.enough) for m in to_the_day] == [(3, True), (2, True), (1, True), (12, True)]


@pytest.mark.parametrize(("today", "reading_day", "last", "before"), [
    (dt.date(2027, 3, 27), 28, dt.date(2027, 1, 28), dt.date(2026, 12, 28)),
    (dt.date(2027, 3, 28), 28, dt.date(2027, 2, 28), dt.date(2027, 1, 28)),    # the day it is read: one just ended
    (dt.date(2027, 1, 1), 1, dt.date(2026, 12, 1), dt.date(2026, 11, 1)),
])
def test_the_two_months_ready_to_choose_are_the_last_that_ended(settings, today, reading_day, last, before):
    got = _months(settings, today, reading_day)
    assert [m.start for m in got if m.ready] == [last, before]
    assert all(sim_report.request({"start": m.start, "days": m.days}, today, "normal") for m in got if m.ready)


def test_every_billing_month_fits_in_the_pages_longest_run_and_touches_the_next(settings):
    for reading_day in range(1, 29):
        got = _months(settings, dt.date(2029, 1, 15), reading_day, dt.date(2027, 1, 1))
        assert {m.days for m in got} == {28, 29, 30, 31} and max(m.days for m in got) == sim_report.PAGE_DAYS_MAX
        assert all(old.start + dt.timedelta(days=old.days) == new.start for new, old in itertools.pairwise(got))


def test_a_month_has_the_budget_of_its_first_day(settings):
    b = dataclasses.replace(_reading(settings, 15).budget, summer_months=frozenset({11, 12, 1, 2, 3}))
    got = {m.start.month: m.budget for m in sim_report.months(dt.date(2027, 5, 20), dt.date(2026, 10, 15), b)}
    assert got == {5: "winter", 4: "winter", 3: "summer", 2: "summer", 1: "summer", 12: "summer", 11: "summer",
                   10: "winter"}


def test_without_history_the_months_are_there_and_none_can_be_chosen(settings):
    got = _months(settings, dt.date(2027, 3, 10), first_day=None)
    assert [m.start.month for m in got] == [3, 2, 1] and not any(m.enough for m in got)
    young = _months(settings, dt.date(2027, 3, 10), first_day=dt.date(2027, 3, 5))
    assert [m.start.month for m in young] == [3, 2, 1] and not any(m.enough for m in young)


@pytest.mark.parametrize(("oldest", "first"), [
    (dt.datetime(2027, 1, 5, 0, tzinfo=TZ), dt.date(2027, 2, 5)),
    (dt.datetime(2027, 1, 5, 23, tzinfo=TZ), dt.date(2027, 2, 5)),             # its last hour is the first one read
    (dt.datetime(2020, 1, 5, tzinfo=TZ), dt.date(2027, 3, 10) - dt.timedelta(days=400)),       # as the ledger goes
    (None, None),
])
def test_the_first_day_has_the_balances_hours_before_it(settings, oldest, first):
    assert sim_report.first_day(oldest, dt.date(2027, 3, 10), TZ) == first
    if first and oldest.year == 2027:
        needs = dt.datetime.combine(first, dt.time(), TZ) - dt.timedelta(days=30, hours=1)
        assert oldest <= needs < oldest + dt.timedelta(days=1)
