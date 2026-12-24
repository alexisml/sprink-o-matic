"""The simulator's report: what a run says, as plain data for the action, the sensor and the panel."""
import copy
import dataclasses
import datetime as dt
import json

import pytest
from sprink_o_matic.core import budget, codec, messages, sim, sim_report, tariff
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


def test_the_settings_changed_are_named_as_the_settings_table_reads_them():
    """A path whose value is the stored one (as the table parses it) changed nothing; None removes a value."""
    base = {"budget": {"summer": 3000, "winter": 1500}, "zones": [{"key": "lawn", "kc": 0.55}, {"key": "verge"}]}
    assert sim_report.changed(base, {"budget.summer": 4000, "budget.winter": "1500", "zones.lawn.kc": None,
                                     "zones.verge.kc": 0.5}) == ("budget.summer", "zones.lawn.kc", "zones.verge.kc")
    assert sim_report.changed(base, {}) == ()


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
    assert row.litres == r.days[0].litres and row.trace is None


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
    assert set(rep.notes) == {"settings_now", "cost_estimated", "start_fresh", "wind_hour_mean", "gust_estimated",
                              "forecast_perfect", "dry_run_books_nothing", "station_gaps", "solar_by_normal"}


def test_without_gaps_or_a_forecast_the_notes_say_so(settings):
    rep = sim_report.build(run(settings, FIRST, 2), request(days=2, gust="recorded"), settings=settings,
                           as_of=AS_OF)
    assert set(rep.notes) == {"settings_now", "cost_estimated", "start_fresh", "wind_hour_mean", "gust_recorded",
                              "forecast_none"}
    assert rep.gaps == sim_report.Gaps() and rep.gaps.months == {}


def test_a_stopped_night_counts_by_its_reason(settings):
    s = dataclasses.replace(settings, window=dataclasses.replace(
        settings.window, end=dataclasses.replace(settings.window.end, latest=dt.time(1, 0))))
    rep = sim_report.build(run(s, FIRST, 2), request(days=2), settings=s, as_of=AS_OF)
    assert sum(rep.totals.stops.values()) >= 1 and set(rep.totals.stops) <= {"no_time", "window_closed"}
    assert rep.days[0].stopped in rep.totals.stops


def test_traces_are_kept_only_when_asked(settings):
    rep = sim_report.build(run(settings, FIRST, 1), request(days=1, traces=True), settings=settings, as_of=AS_OF)
    assert rep.days[0].trace and rep.days[0].trace["run"]


def test_the_response_leaves_the_traces_out(settings):
    """An action's response is kept in script and automation traces: the night traces stay in the stored
    report. A year's response stays small."""
    rep = sim_report.build(run(settings, FIRST, 2), request(days=2, traces=True), settings=settings, as_of=AS_OF)
    assert all(d.trace for d in rep.days) and not any(d.trace for d in sim_report.response(rep).days)
    year = sim_report.build(run(settings, FIRST, 365, traces=False), request(days=365), settings=settings,
                            as_of=AS_OF)
    assert len(json.dumps(codec.dump(sim_report.response(year)))) < 400_000


def test_the_report_is_plain_json_and_loads_back(settings):
    rep = sim_report.build(run(settings, FIRST, 3), request(days=3, traces=True), settings=settings, as_of=AS_OF,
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
    assert (r.start, r.days, r.care, r.accounting, r.forecast, r.traces, r.settings) == \
        (TODAY - dt.timedelta(days=30), 30, "normal", sim.Accounting.AS_IF_WATERED, "none", False, {})
    r = sim_report.request({"start": "2027-03-06", "days": 3, "traces": True, "care": "tight",
                            "accounting": "dry_run", "settings": {"budget.summer": 1}}, TODAY, "normal")
    assert (r.start, r.days, r.traces, r.care, r.accounting, r.settings) == \
        (dt.date(2027, 3, 6), 3, True, "tight", sim.Accounting.DRY_RUN, {"budget.summer": 1})


@pytest.mark.parametrize(("data", "key", "says"), [
    ({"days": 0}, "sim_days", {"max": "400"}),
    ({"days": sim_report.DAYS_MAX + 1}, "sim_days", {"max": "400"}),
    ({"start": "2027-03-06", "days": 5}, "sim_future", {"last": "2027-03-10", "today": "2027-03-10"}),
    ({"start": "2027-03-12", "days": 1}, "sim_future", {"last": "2027-03-12", "today": "2027-03-10"}),
    ({"days": sim_report.TRACES_DAYS_MAX + 1, "traces": True}, "sim_traces", {"max": "3"}),
])
def test_a_request_out_of_bounds_is_refused_by_name(data, key, says):
    with pytest.raises(sim_report.Refused) as err:
        sim_report.request(data, TODAY, "normal")
    assert (err.value.key, err.value.placeholders) == (key, says)


def test_the_longest_request_and_the_last_day_are_accepted():
    assert sim_report.request({"days": sim_report.DAYS_MAX}, TODAY, "normal").days == 400
    assert sim_report.request({"start": "2027-03-06", "days": 4}, TODAY, "normal").days == 4      # to yesterday
    assert sim_report.request({"days": 3, "traces": True}, TODAY, "normal").traces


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
    assert rep.totals.nights_watered == sum(1 for r in rep.days if sum(r.litres.values()) > 0)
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
