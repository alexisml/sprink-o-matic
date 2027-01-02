"""The panel's data (D-45): the everyday view for every user, the debug view for administrators.

The recorded fixtures in tests/fixtures/panel are made here, so the frontend's tests use data the backend
really gives: set UPDATE_PANEL_FIXTURES=1 to write them again after a deliberate change."""
import dataclasses
import datetime as dt
import functools
import hashlib
import json
import math
import os
import pathlib
import re

import pytest
from sprink_o_matic.core import (
    alerts,
    budget,
    codec,
    dryness,
    fields,
    force,
    gone,
    guard,
    limit,
    line,
    messages,
    need,
    rain,
    report,
    tank,
    view,
    warn,
    water,
)
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import ClosedMonth, Run
from sprink_o_matic.core.messages import Join, Message, date, figure
from sprink_o_matic.core.model import CARDS, Care, Mode, Settings, Spread, Tariff
from sprink_o_matic.core.night import NightWindow, Phase, Sun, Watering
from sprink_o_matic.core.planner import Verdict, Why

from tests import recorded as recordings
from tests.conftest import plain
from tests.core.test_fields import ABSURD, NUMBERS, _with_number
from tests.core.test_sim import FIRST, TZ, run
from tests.core.test_sim import settings as _sim_settings  # noqa: F401 - the fixture

# Inputs as `Inputs.read_all` gives them (tests/ha/test_panel.py checks the shape against the real thing):
# a list of rows per input, one per entity; a multiple input has several; one here is stale
INPUTS = {
    "temperature": [{"entity": "sensor.t", "state": "28.0", "unit": "°C", "age_min": 0.5, "max_age_min": None,
                     "fresh": True}],
    "wind": [{"entity": "sensor.wind", "state": "9.0", "unit": "km/h", "age_min": 22.0, "max_age_min": 15,
              "fresh": False}],
    "pause_while_on": [{"entity": "switch.pump", "state": "off", "unit": None, "age_min": 300.0, "max_age_min": None,
                        "fresh": True},
                       {"entity": "switch.hose", "state": None, "unit": None, "age_min": None, "max_age_min": None,
                        "fresh": False}],
    "lawn.valve": [{"entity": "switch.valve_1", "state": "off", "unit": None, "age_min": 61.0, "max_age_min": None,
                    "fresh": True}],
}
ROOT = pathlib.Path(__file__).parents[2] / "custom_components" / "sprink_o_matic"
SHAPE = (18, "a791967bf950")                   # the shape's version, and a digest of its keys
SHORT_MAX_L = 1600.0                           # an absolute maximum under what the two zones need
settings = _sim_settings


@pytest.fixture
def after(settings):
    """Two summer days and nights, then the next evening: last night in the books."""
    res = run(settings, FIRST, 2)
    return res.state, dt.datetime.combine(FIRST + dt.timedelta(days=2), dt.time(20), TZ)


def _flat(d: dict, path: str = "") -> dict[str, str]:
    return {k: v for key, x in d.items() for k, v in (
        _flat(x, f"{path}{key}.") if isinstance(x, dict) else {path + key: x}).items()}


def _rendered(got, table):
    """What the panel gets, its figures as text."""
    return plain(view.render(got, table))


def _table(lang):
    """The table words.py makes: the sentences, and the translations' names and errors under their path."""
    said = messages.EN if lang == "en" else json.loads((ROOT / "messages" / f"{lang}.json").read_text())
    named = json.loads((ROOT / "translations" / f"{lang}.json").read_text())
    return said | _flat({k: named[k] for k in ("entity", "exceptions", "selector")})


IDS = {"mode": "select.sprink_o_matic_mode", "budget_care": "select.sprink_o_matic_budget_care",
       "cut": "button.sprink_o_matic_cut", "tank_full": "button.sprink_o_matic_tank_full",
       "zone_skip_tonight.lawn": "switch.sprink_o_matic_zone_skip_tonight_lawn",
       "zone_skip_tonight.verge": "switch.sprink_o_matic_zone_skip_tonight_verge",
       "zone_paused.lawn": "switch.sprink_o_matic_zone_paused_lawn",
       "zone_paused.verge": "switch.sprink_o_matic_zone_paused_verge",
       "zone_deficit.lawn": "sensor.sprink_o_matic_zone_deficit_lawn",
       "zone_deficit.verge": "sensor.sprink_o_matic_zone_deficit_verge"}


def _outlook():
    return S.Outlook(forecast_rain_mm=0.0, soil={"lawn": None, "verge": None}, rain_source=rain.Source.GAUGE)


def _window(now):
    night = now.date() + dt.timedelta(days=1)
    return NightWindow(night, dt.datetime.combine(night, dt.time(0, 5), TZ), dt.datetime.combine(
        night, dt.time(6, 30), TZ))


def _now(now):
    return NightWindow(now.date(), now, _window(now).start)


def _read(settings, state, now, **kw):
    plans = {} if state.mode is Mode.OFF else {
        key: S.plan(state, settings, now, _now(now) if when is force.When.NOW else _window(now), _outlook(), tz=TZ,
                    force=asked) for key, (asked, when) in force.asked(state).items()}
    return view.Read(**{"entry_id": "entry", "admin": True, "ids": IDS, "window": _window(now), "force": plans,
                        "refused": {w: r for w in force.When if (r := force.refused(state, w))}} | kw)


def _everyday(settings, state, now, **kw):
    return view.everyday(settings, state, now, _read(settings, state, now, **kw))


def _planned(settings, state, now, window=None):
    return dataclasses.replace(state, plan=S.plan(state, settings, now, window or _window(now), _outlook(), tz=TZ))


def _begun(state, settings, now, **night):
    """The night under way, its first pass running."""
    w = _window(now)
    st = S.begin_night(state, settings, w.night, w.end, _outlook(), window=w, tz=TZ)
    at = w.start + dt.timedelta(minutes=5)
    zone = settings.zones[0]
    return dataclasses.replace(st, night=dataclasses.replace(st.night, **{
        "phase": Phase.WATERING, "reason": zone.key,
        "watering": Watering(zone.key, zone.valve, at, 14, 10.0)} | night)), at + dt.timedelta(minutes=3)


def _probed(settings, now):
    """One probe in use, one still learning, one silent."""
    P = dryness.Probe
    return {"lawn": dryness.Dryness(12.0, 9.0, 0.5, 0.5, 10.5, (
        P("sensor.probe_a", 31.0, 4.0, 9.0, 38.0, 18.0, dryness.Status.USED, sure=1.0,
          line=line.Line(line.Kind.SETTLED, 38.0, 2.0, 1.0, 9.0, 0.5, 0.5)),
        P("sensor.probe_b", 27.5, 6.0, None, None, None, dryness.Status.LEARNING),
        P("sensor.probe_c", None, None, None, None, None, dryness.Status.NO_READING)))}


def scenes(settings, after) -> dict:
    """What the page's own tests draw: each a moment a person may open it at."""
    state, now = after
    dry = dataclasses.replace(state, mode=Mode.DRY_RUN)
    plan = _planned(settings, dry, now)
    live = dataclasses.replace(dry, mode=Mode.LIVE)
    watering, at = _begun(live, settings, now)
    on_paper, _ = _begun(dry, settings, now)
    waiting, _ = _begun(live, settings, now, phase=Phase.WAITING, reason="wind", watering=None)
    stopped, _ = _begun(live, settings, now, phase=Phase.DONE, stopped="valve_did_not_open", watering=None,
                        reason="valve_did_not_open")
    held = dataclasses.replace(stopped, ours={"lawn": guard.Ours(
        1, at, seen_on=True, closing_since=at, left_open=True, entity="switch.valve_1")})
    closing = dataclasses.replace(held, ours={"lawn": dataclasses.replace(held.ours["lawn"], left_open=False)})
    open_now = dataclasses.replace(watering, ours={"lawn": guard.Ours(1, at, seen_on=True, entity="switch.valve_1")})
    none = dataclasses.replace(_window(now), end=_window(now).start - dt.timedelta(hours=1))
    poor = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, summer=60.0))
    forced = force.press_tonight(plan, force.Force(force.Kind.FULL, 4.0), _window(now).night)
    probes = dataclasses.replace(plan, probe_now={"lawn": 9.0})
    fresh = S.new(settings, now)
    spent = dataclasses.replace(plan, care=Care.YOLO, paused=frozenset({"verge"}), skip=frozenset({"lawn"}))
    alert = alerts.current(held, settings)
    watered = dataclasses.replace(spent, nights=tuple(n for n in state.nights if sum(n.delivered_l.values())))
    tonight = _window(now)                     # a night under way keeps its own window
    short_s, short = _short(settings)
    early_s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=Spread.PACING))
    early = _gone(dataclasses.replace(live, night=dataclasses.replace(live.night, ended_early=(("lawn", 6.0, 14),))),
                  early_s, now, 2)
    helped = dataclasses.replace(
        watering, night=dataclasses.replace(watering.night, outside_l={"lawn": 300.0}),
        nights=(*state.nights[:-1], dataclasses.replace(state.nights[-1], outside_l={"lawn": 200.0})),
        runs=(*state.runs, Run(now, "lawn", 20, 500.0, "manual")))
    E = _everyday
    dry_verge = dataclasses.replace(live, deficits=live.deficits | {"verge": 1.0})
    week = _week(_planned(settings, dry_verge, now), now.date())
    rainy = dataclasses.replace(_outlook(), forecast_rain_mm=40.0)
    held_back = dataclasses.replace(week, plan=S.plan(week, settings, now, _window(now), rainy, tz=TZ))
    blind = settings.with_zone("lawn", estimate_lpm=None)
    return {
        "week": E(settings, week, now),
        "rained": E(settings, _planned(settings, dataclasses.replace(
            dry_verge, deficits=dict(zip(live.deficits, (5.0, -3.0), strict=True)), runs=week.runs, nights=week.nights,
            rains=((now - dt.timedelta(hours=7), 12.4),)), now), now),
        "held": E(settings, held_back, now, rain=rain.Now(raining=True, mm=2.6, start=now, at=now)),
        "wont_water": E(blind, _planned(blind, dataclasses.replace(week, learned={}), now), now),
        "planned": E(settings, plan, now, need=_need(settings, plan, now)),
        "user": E(settings, plan, now, admin=False),
        "read_only": E(settings, _planned(settings, forced, now), now, admin=False, acts=False,
                       denied=frozenset(IDS.values())),
        "watering": E(settings, open_now, at, window=tonight),
        "dry_run": E(settings, on_paper, at, window=tonight),
        "outside": E(settings, helped, at, window=tonight),
        "closing": E(settings, closing, at, window=tonight),
        "no_window": E(settings, _planned(settings, dry, now, none), now, window=none),
        "over_budget": E(poor, _planned(poor, dry, now), now),
        "waiting": E(settings, waiting, at, window=tonight),
        "alert": E(settings, held, at, window=tonight, alert=alert),
        "forced": E(settings, _planned(settings, forced, now), now),
        "probes": E(settings, probes, now, dryness=_probed(settings, now), names={"sensor.probe_a": "Probe A"}),
        "paused": E(settings, _planned(settings, watered, now), now),
        "off": E(settings, _planned(settings, dataclasses.replace(state, mode=Mode.OFF), now), now),
        "fresh": E(settings, fresh, now),
        "short_night": E(short_s, _dismissed_one(_planned(short_s, _gone(short, short_s, now, 1), now), now), now,
                         warnings=(DRY_SPELL,)),
        "free": E(_priced(settings, blocks=((math.inf, 0.0),)), dataclasses.replace(plan, closed=()), now),
        "ended_early": E(early_s, _planned(early_s, early, now), now, alert=alerts.current(early, early_s)),
    }


def _week(state, today):
    """Seven days for *Lawn* with every mark there is but "nothing", and for *Verge* with little (D-73)."""
    last = state.nights[-1]
    day = [today - dt.timedelta(days=i) for i in range(7)]

    def night(i, why, says, **kw):
        return dataclasses.replace(last, night=day[i], passes=(), delivered_l={}, stopped=None, waits_min={},
                                   dry_run=False, verdicts={"lawn": why, "verge": "not_due"}, **kw, reasons={
                                       "lawn": Message(says),
                                       "verge": Message("why.not_due", {"deficit": 1, "due": 10})})

    nights = (night(5, "no_flow", "why.rain_unknown"),
              dataclasses.replace(night(4, "water", "why.soil_wet"), waits_min={"wind": 95}, short_l={"lawn": 500.0},
                                  stopped="window_closed"),
              night(3, "paused", "why.paused"), night(2, "not_due", "why.nothing_short"),
              night(1, "rain_forecast", "why.rain_forecast"), night(0, "water", "why.soil_wet"))

    def booked(i, zone, source, litres):
        return Run(dt.datetime.combine(day[i], dt.time(1), TZ), zone, 20, litres, source, night=day[i])
    return dataclasses.replace(state, nights=nights, rain_days=((day[2], 6.0),), runs=(
        booked(0, "lawn", "auto", 500.0), booked(3, "verge", "manual", 200.0)))


def _need(settings, state, now):
    """Budget versus need (F-228): the budgets as worked out, and a month 70% covered."""
    n = need.work_out(need.Ask(settings, state, now, TZ, lambda _d: Sun()))
    return dataclasses.replace(n, projected=need.cover(settings, {"lawn": 30000}, {"lawn": 21000}, 10.0), problem=None,
                               limits=(need.Limit("budget", 9000.0), need.Limit("window", 400.0)))


DRY_SPELL = warn.Warn("extreme_suggest", {
    "zone": "Lawn", "mm": figure(15), "since": date(dt.date(2026, 1, 10))}, zone="lawn")
UNEVEN = warn.Warn("uneven_weight", {
    "zone": "Verge", "weight": figure(2), "suggested": figure(3), "nights": figure(6), "of": figure(10)},
                   zone="verge")


def _dismissed_one(state, now):
    """One warning dismissed, that no longer holds (D-62)."""
    return dataclasses.replace(state, dismissed={UNEVEN.key: warn.Dismissed(UNEVEN, now, now, holds=False)})


def _short(settings):
    """Two nights short of water: the absolute maximum holds them under what the zones need, and Verge weighs
    twice as much as Lawn (F-201, D-58)."""
    s = dataclasses.replace(settings, night=dataclasses.replace(settings.night, max_l=SHORT_MAX_L), zones=(
        settings.zones[0], dataclasses.replace(settings.zones[1], weight=2.0), *settings.zones[2:]))
    return s, dataclasses.replace(run(s, FIRST, 2).state, mode=Mode.DRY_RUN)


def _gone(state, settings, now, sent):
    """This billing month's money-gone notice sent `sent` times, the first at 00:05 on the month's 9th (F-230)."""
    start = S.money(state, settings, now.date()).start
    at = dt.datetime.combine(start + dt.timedelta(days=8), dt.time(0, 5), TZ)
    return dataclasses.replace(state, gone=gone.Gone(month=start, sent=sent, at=at if sent else None))


def actions(obj) -> list[dict]:
    """Every press in a view, wherever it is."""
    if isinstance(obj, dict):
        own = [obj] if "call" in obj else []
        return own + [a for v in obj.values() for a in actions(v)]
    return [a for v in obj for a in actions(v)] if isinstance(obj, list) else []


def test_the_costs_say_what_the_month_covers_of_the_need_or_nothing_while_unknown(settings, after):
    state, now = after
    n = _need(settings, state, now)
    got = _everyday(settings, state, now, need=n)["water"]
    assert (got["need"], got["need_limit"], got["need_hint"]) == (
        need.statement(settings, n), "budget", need.hint(settings, n))
    got = _everyday(settings, state, now)["water"]
    assert got["need"] is got["need_limit"] is got["need_hint"] is None
    assert _everyday(settings, state, now, need=dataclasses.replace(n, projected=None))["water"]["need"] is None


# ---- the water the month used, beside its cost (D-72) ----

def _watered(state, now, *runs):
    """The month's runs, each (zone, litres, source, and what else)."""
    return dataclasses.replace(state, runs=tuple(
        Run(now - dt.timedelta(hours=1), zone, 10, litres, source, **more) for zone, litres, source, more in runs))


def test_the_months_water_is_ours_by_zone_and_adds_up(settings, after):
    """What the meter counted where there is one, else by the flow and marked; a zone with none says 0."""
    state, now = after
    got = _everyday(settings, _watered(state, now, ("lawn", 800.4, "auto", {"metered_l": 1000.4, "extra_l": 300.0}),
                                       ("lawn", 200.4, "auto", {"metered_l": 200.4})), now)["water"]
    assert got["zones"] == [{"key": "lawn", "name": "Lawn", "litres": 1201, "estimated": False},
                            {"key": "verge", "name": "Verge", "litres": 0, "estimated": False}]
    assert (got["litres"], got["estimated"], got["outside_l"], got["on_paper"]) == (1201, False, 0, False)
    got = _everyday(settings, _watered(state, now, ("lawn", 0.6, "auto", {}), ("verge", 0.6, "program", {}),
                                       ("verge", 0.6, "auto", {"estimated": True})), now)["water"]
    assert [z["estimated"] for z in got["zones"]] == [False, True] and got["estimated"]
    got = _everyday(settings, _watered(state, now, ("lawn", 0.6, "auto", {}), ("verge", 0.6, "auto", {})), now)["water"]
    assert [z["litres"] for z in got["zones"]] == [1, 1] and got["litres"] == 2         # what is shown adds up


def test_the_months_water_leaves_out_someone_elses_and_a_dry_runs_and_says_so(settings, after):
    state, now = after
    got = _everyday(settings, _watered(state, now, ("lawn", 500.0, "manual", {"estimated": True}),
                                       ("verge", 300.0, "dry_run", {})), now)["water"]
    assert got["litres"] == 0 and not got["estimated"] and got["on_paper"]
    assert got["outside_l"] == 500 and got["outside_estimated"]


def test_the_months_water_is_the_billing_months(settings, after):
    """The month that the cost is for: from the meter's reading day. So is the line on a dry run's nights."""
    state, now = after
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, reading_day=now.day))
    early = Run(now - dt.timedelta(days=1), "lawn", 10, 700.0, "auto")
    got = _everyday(s, dataclasses.replace(state, runs=(early,)), now)["water"]
    assert got["litres"] == 0 and got["month"].key == f"month.{now.month}"
    assert _everyday(settings, dataclasses.replace(state, runs=(early,)), now)["water"]["litres"] == 700
    paper = dataclasses.replace(state, runs=(dataclasses.replace(early, source="dry_run"),))
    assert not _everyday(s, paper, now)["water"]["on_paper"] and _everyday(settings, paper, now)["water"]["on_paper"]


def test_a_zone_removed_since_keeps_its_water_in_the_month(settings, after):
    """Its cost stays in the month too. By its key: its name went with it."""
    state, now = after
    got = _everyday(settings, _watered(state, now, ("old", 40.0, "auto", {})), now)["water"]
    assert got["zones"][-1] == {"key": "old", "name": "old", "litres": 40, "estimated": False} and got["litres"] == 40


def test_last_nights_water_is_what_the_page_last_night_says(settings, after):
    state, now = after
    v = _everyday(settings, state, now)
    assert v["water"]["last_night"] == {
        "night": v["last_night"]["night"], "litres": sum(z["litres"] for z in v["last_night"]["zones"]),
        "dry_run": v["last_night"]["dry_run"], "estimated": v["last_night"]["estimated"]}
    assert _everyday(settings, S.new(settings, now), now)["water"]["last_night"] is None


def _priced(settings, **tariff):
    return dataclasses.replace(settings, tariff=Tariff(**{"fixed": 100.0, "flat": (), "blocks": ()} | tariff))


@pytest.mark.parametrize(("tariff", "free"), [
    ({"blocks": ((math.inf, 0.0),)}, True), ({}, True),
    ({"flat": ((5.0, 10.0),), "blocks": ((math.inf, 0.0),)}, False),
    ({"blocks": ((15.0, 0.0), (math.inf, 50.0))}, False), ({"blocks": ((math.inf, None),)}, False)])
def test_water_that_costs_nothing_shows_its_litres_and_no_money(settings, after, tariff, free):
    """No bill, no budget to hold it to. A lost price isn't free: its cost isn't known, and says so."""
    state, now = after
    v = _everyday(_priced(settings, **tariff), dataclasses.replace(state, closed=()), now)
    assert (v["money"] is None) == free
    assert v["water"]["litres"] == _everyday(settings, state, now)["water"]["litres"]


def test_free_water_still_shows_what_the_last_12_months_cost(settings, after):
    """The tariff changed, and the months before it had a price."""
    state, now = after
    paid = dataclasses.replace(state, closed=(ClosedMonth(dt.date(now.year - 1, 11, 1), 20, 10, 400.0),))
    money = _everyday(_priced(settings), paid, now)["money"]
    assert money["spent"] == "$ 0" and money["spent_12"] == "$ 400"


@pytest.mark.parametrize("care", list(Care))
def test_with_free_water_no_budget_care_changes_the_plan(settings, after, care):
    """What the page says of it when it leaves the choice out."""
    state, now = after
    s = _priced(settings, blocks=((math.inf, 0.0),))
    def plan(c):
        got = S.plan(dataclasses.replace(state, care=c), s, now, _window(now), _outlook(), tz=TZ).summary
        return got.delivered_l, got.short_l
    assert plan(care) == plan(Care.NORMAL)


def test_each_zone_in_order_with_what_it_needs(settings, after):
    state, now = after
    v = _everyday(settings, state, now)
    assert [z["key"] for z in v["zones"]] == ["lawn", "verge"]
    lawn = v["zones"][0]
    assert lawn["name"] == "Lawn" and lawn["deficit"] == messages.deficit(
        state.deficits["lawn"], "deficit.card", due=messages.mm(lawn["due_mm"]))
    assert lawn["due_mm"] == 9 and lawn["paused"] is False and lawn["skipped"] is False
    assert lawn["fraction"] == 1.0 and lawn["water_l"] == round(state.water_l.get("lawn", 0.0))
    assert v["mode"]["value"] == state.mode.value and v["last_night"]["night"] == state.nights[-1].night.isoformat()
    assert v["money"]["spent"] == messages.money(S.money(state, settings, now.date()).spent)
    assert v["tank"]["capacity_l"] == 2000 and v["alert"] is None


def test_tonight_is_the_plan_until_the_night_begins_then_the_night(settings, after):
    got = scenes(settings, after)
    plan, night = got["planned"]["tonight"], got["watering"]["tonight"]
    assert plan["plan"] and not plan["under_way"] and plan["cut"] is None
    assert messages.render(plan["doing"]) == "Dry run: no valve opens. This is what tonight would be."
    zone = got["planned"]["zones"][0]["tonight"]
    assert zone["why"] == "water" and zone["litres"] > 0 and zone["start"] < zone["end"]
    assert night["under_way"] and not night["plan"] and night["cut"]["confirm"] and night["cost"] is None
    assert messages.render(night["doing"]) == "Lawn: watering 14 min, until 00:24."
    assert messages.render(got["waiting"]["tonight"]["doing"]) == "wind"
    assert messages.render(got["off"]["tonight"]["doing"]).startswith("Off: no night runs.")
    assert got["alert"]["tonight"]["cut"] is None                             # over: nothing to cut
    assert messages.render(got["alert"]["tonight"]["doing"]) == "The last night stopped: the valve didn't open."
    assert got["alert"]["alert"]["kind"] == "valve_left_open" and got["alert"]["zones"][0]["state"]["tone"] == "bad"


def test_a_dry_run_never_reads_as_real_watering(settings, after):
    """P1: the sentence says it is on paper, and the night carries the mark."""
    got = scenes(settings, after)
    dry, live = got["dry_run"], got["watering"]
    assert messages.render(dry["tonight"]["doing"]) == (
        "Dry run, no valve opens: Lawn would water 14 min, until 00:24.")
    assert (dry["tonight"]["dry_run"], live["tonight"]["dry_run"], got["planned"]["tonight"]["dry_run"]) == (
        True, False, True)
    assert "dry run" in messages.render(dry["tonight"]["cut"]["ask"])
    assert "dry run" not in messages.render(live["tonight"]["cut"]["ask"])
    says = {k: [messages.render(z["state"]["says"]) for z in v["zones"]] for k, v in (("dry", dry), ("live", live))}
    assert says["dry"][0] == "Watering until 00:24 (dry run)" and dry["zones"][0]["valve_open"] is False
    assert says["live"][0] == "Watering until 00:24" and live["zones"][0]["valve_open"] is True
    assert says["live"][1] == "Waters tonight" and live["zones"][1]["valve_open"] is False


@pytest.mark.parametrize(("begun", "now_in", "ends"), [
    (Mode.DRY_RUN, Mode.LIVE, True), (Mode.DRY_RUN, Mode.OFF, True), (Mode.LIVE, Mode.DRY_RUN, True),
    (Mode.DRY_RUN, Mode.DRY_RUN, False), (Mode.LIVE, Mode.LIVE, False)])
def test_a_night_the_mode_changed_under_says_that(settings, after, begun, now_in, ends):
    """Until its next step ends it, it would read as a watering in the new mode."""
    state, now = after
    st, at = _begun(dataclasses.replace(state, mode=begun), settings, now)
    v = _everyday(settings, dataclasses.replace(st, mode=now_in), at)
    says = _in(v, "en")["tonight"]["doing"]
    assert says.startswith({Mode.OFF: "Off", Mode.DRY_RUN: "Dry run", Mode.LIVE: "Live" if ends else "Lawn"}[now_in])
    assert ("the mode changed, so the night under way ends" in says) is ends
    waters = messages.render(v["zones"][0]["state"]["says"]).startswith("Watering until")
    assert waters is not ends and v["tonight"]["dry_run"] is (begun is Mode.DRY_RUN)


def test_a_night_with_no_window_says_why(settings, after):
    """P2: in words, where the window is shown and as what the night does."""
    state, now = after
    t = scenes(settings, after)["no_window"]["tonight"]
    assert messages.render(t["window"]["problem"]) == "the window is empty tonight"
    assert messages.render(t["doing"]) == "Dry run, no valve opens: the window is empty tonight."
    sunless = dataclasses.replace(_window(now), start=None)
    t = _everyday(settings, state, now, window=sunless)["tonight"]                  # no plan either
    assert messages.render(t["window"]["problem"]) == "no sunrise or sunset today"
    assert messages.render(t["doing"]) == "Dry run, no valve opens: no sunrise or sunset today."
    assert scenes(settings, after)["planned"]["tonight"]["window"]["problem"] is None


def test_a_valve_still_being_closed_is_said(settings, after):
    got = scenes(settings, after)["closing"]["zones"]
    assert got[0]["state"]["tone"] == "bad" and got[0]["valve_open"] is True
    assert messages.render(got[0]["state"]["says"]) == "its valve is being switched off"
    assert got[1]["state"]["tone"] != "bad"


def test_past_the_budget_the_force_figures_say_what_is_extra(settings, after):
    got = scenes(settings, after)
    for c in got["over_budget"]["force"]["choices"]:
        f = c["figures"]
        assert f["extra"] is True and f["extra_cost"] not in ("$ 0", f["cost"]), c["key"]
    assert not any(c["figures"]["extra"] for c in got["planned"]["force"]["choices"])


def test_the_litres_of_a_press_are_one_number(settings, after):
    """P3: the total is rounded once; the zones' rounded litres can add up to another."""
    state, now = after
    plan = S.plan(dataclasses.replace(state, mode=Mode.DRY_RUN), settings, now, _window(now), _outlook(), tz=TZ)
    plan = dataclasses.replace(plan, summary=dataclasses.replace(
        plan.summary, delivered_l={"lawn": 1000.4, "verge": 1000.4}))
    c = view.force_choice(settings, _read(settings, state, now), force.Force(force.Kind.FORCE), force.When.NOW, plan)
    assert c["figures"]["litres"] == 2001 == report.force_rows(settings, plan)["litres"]
    assert [z["litres"] for z in c["figures"]["zones"]] == [1000, 1000]


def test_the_12_months_limit_is_said_in_words(settings, after):
    state, now = after
    tight = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, year=100.0))
    assert "12 months" in messages.render(_everyday(tight, state, now)["money"]["limit"])
    assert _everyday(settings, state, now)["money"]["limit"] is None


def test_every_press_asks_first_but_skip_pause_a_care_and_the_force_page(settings, after):
    """The owner's rule (D-57, as D-71 corrects it): confirm by default, the exceptions named."""
    got = scenes(settings, after)
    silent = {(a["call"]["service"], a["call"]["data"].get("entity_id", "").split("_lawn")[0].split("_verge")[0])
              for v in got.values() for a in actions(v) if a["confirm"] is None}
    assert silent == {(s, f"switch.sprink_o_matic_{e}") for s in ("turn_on", "turn_off")
                      for e in ("zone_paused", "zone_skip_tonight")} | {
                          ("force", ""), ("select_option", "select.sprink_o_matic_budget_care")}
    every = [a for v in got.values() for a in actions(v)]
    assert {a["call"]["service"] for a in every if a["asks"] == "page"} == {"force"}      # only there, on its page
    assert all((a["asks"] == "question") == (a["confirm"] is not None) for a in every)
    assert {a["call"]["domain"] for a in every if a["asks"] == "nothing"} == {"switch", "select"}
    for v in got.values():
        choices = v["money"] and v["money"]["care"]["choices"] or ()              # none with free water (D-72)
        asked = {c["value"] for c in choices if c["action"]["asks"] != "nothing"}
        assert asked <= {"yolo"}                                                  # Save is enough for the others
        assert all(c["action"]["asks"] == "question" for c in v["mode"]["choices"] or ())
    assert asked == {"yolo"}
    with pytest.raises(ValueError, match="must ask first"):
        view._action("something_new", "x", "button", "press", {})
    with pytest.raises(ValueError, match="must ask first"):
        view._action("skip", "x", "switch", "turn_on", {}, ask=Message("panel.ask.cut"),
                     confirm=Message("panel.confirm.cut"))
    with pytest.raises(ValueError, match="must ask first"):
        view._action("cut", "x", "button", "press", {}, confirm=Message("panel.confirm.cut"))      # no question


@pytest.mark.parametrize(("mode", "plan", "force"), [
    (Mode.OFF, "Off: no night runs.", "Off: nothing can be forced."),
    (Mode.DRY_RUN, "Dry run: no valve opens.", "Dry run: forcing waters on paper only."),
    (Mode.LIVE, None, "Live: forcing opens the valves.")])
def test_tonight_and_forcing_say_the_mode_themselves(settings, after, mode, plan, force):
    """The first page has no mode on it (D-71): the sentences say what tonight is, in every mode but Live."""
    state, now = after
    v = _everyday(settings, _planned(settings, dataclasses.replace(state, mode=mode), now), now)
    says = v["tonight"]["doing"]
    assert (says and messages.render(says).startswith(plan)) if plan else says is None
    assert messages.render(v["force"]["mode"]).startswith(force)


def _in(v, lang) -> dict:
    return _rendered(v, _table(lang))


def _any_night(settings, state, now):
    """The state in every phase a night can be in, whatever the mode it began in: name, state, when."""
    yield "none yet", dataclasses.replace(S.new(settings, now), mode=state.mode), now
    yield "a plan", _planned(settings, state, now), now
    for began in (Mode.DRY_RUN, Mode.LIVE):
        begun, at = _begun(dataclasses.replace(state, mode=began), settings, now)
        begun = dataclasses.replace(begun, mode=state.mode)
        yield f"{began}: watering", begun, at
        for reason in (None, *night_mod.Wait):
            yield f"{began}: {reason}", dataclasses.replace(begun, night=dataclasses.replace(
                begun.night, phase=Phase.WAITING, watering=None, reason=reason)), at
        for stopped in (None, *(k.removeprefix("stop.") for k in messages.EN if k.startswith("stop."))):
            over = dataclasses.replace(begun, night=dataclasses.replace(
                begun.night, phase=Phase.DONE, watering=None, reason=stopped, stopped=stopped))
            yield f"{began}: over, {stopped}", over, at
            yield f"{began}: stopping, {stopped}", dataclasses.replace(
                over, night=dataclasses.replace(over.night, phase=Phase.WAITING)), at


@pytest.mark.parametrize("problem", [False, True])
@pytest.mark.parametrize(("lang", "words"), [
    ("en", {Mode.OFF: "Off", Mode.DRY_RUN: "Dry run"}), ("es", {Mode.OFF: "Apagado", Mode.DRY_RUN: "Simulacro"})])
def test_tonight_names_off_and_a_dry_run_in_every_state(settings, after, lang, words, problem):
    """With a plan or without, before, during and after a night, however it stopped (D-71). In Live it never does."""
    state, now = after
    for mode in Mode:
        for name, st, at in _any_night(settings, dataclasses.replace(state, mode=mode), now):
            window = dataclasses.replace(_window(now), start=None) if problem else _window(now)
            says = _in(_everyday(settings, st, at, window=window), lang)["tonight"]["doing"]
            if mode is Mode.LIVE:
                assert not (says or "").startswith(tuple(words.values())), name
            else:
                assert says and says.startswith(words[mode]), (mode, name, says)
                assert not says.startswith(tuple(w for m, w in words.items() if m is not mode)), (mode, name, says)


def test_without_a_plan_tonight_says_how_the_last_night_stopped_and_what_it_was(settings, after):
    state, now = after
    said = {(mode, name): _in(_everyday(settings, st, at), "en")["tonight"]["doing"]
            for mode in Mode for name, st, at in _any_night(settings, dataclasses.replace(state, mode=mode), now)}
    assert said[Mode.DRY_RUN, "dry_run: over, cut"] == "Dry run: no valve opens. The last dry run stopped: cut by hand."
    assert said[Mode.DRY_RUN, "live: over, cut"] == "Dry run: no valve opens. The last night stopped: cut by hand."
    assert said[Mode.OFF, "live: over, cut"] == "Off: no night runs. The last night stopped: cut by hand."
    assert said[Mode.LIVE, "dry_run: over, cut"] == "The last dry run stopped: cut by hand."
    assert said[Mode.OFF, "none yet"] == said[Mode.OFF, "live: over, None"] == "Off: no night runs."
    assert said[Mode.LIVE, "none yet"] is None


def test_a_tank_never_known_is_unknown_not_empty(settings, after):
    """docs/UX.md, 7: none is 0. A level report or Tank full makes it known."""
    state, now = after
    of = lambda t: _everyday(settings, dataclasses.replace(state, tank=t), now)["tank"]  # noqa: E731
    assert of(tank.Tank())["level_l"] is None and of(tank.Tank())["available_l"] == 0
    empty = tank.Tank(estimate_l=0.0, known_at=now)
    assert of(empty)["level_l"] == 0 and of(tank.full(tank.Tank(), now, settings.tank))["fraction"] == 1.0


def test_a_tanks_level_is_an_estimate_unless_its_sensor_reads_it(settings, after):
    """D-74: what is counted by the fill flow or the fill rate is marked, and so is a level carried on without its
    sensor."""
    state, now = after
    of = lambda **kw: _everyday(settings, dataclasses.replace(  # noqa: E731
        state, tank=tank.Tank(estimate_l=500.0, known_at=now, **kw)), now)["tank"]["estimated"]
    assert [s for s in tank.Source if not of(source=s)] == [tank.Source.LEVEL]
    assert of(source=tank.Source.LEVEL, calculated=True)


@pytest.mark.parametrize(("reason", "says"), [
    ("wind", "Dry run, no valve opens: wind."), (None, "Dry run: no valve opens.")])
def test_a_dry_run_night_between_passes_says_it_is_one(settings, after, reason, says):
    state, now = after
    st, at = _begun(dataclasses.replace(state, mode=Mode.DRY_RUN), settings, now)
    st = dataclasses.replace(st, night=dataclasses.replace(st.night, watering=None, reason=reason))
    assert messages.render(_everyday(settings, st, at)["tonight"]["doing"]) == says


def test_skip_and_pause_offer_what_undoes_them(settings, after):
    got = scenes(settings, after)
    lawn, verge = got["paused"]["zones"]
    assert (lawn["skip"]["call"]["service"], lawn["pause"]["call"]["service"]) == ("turn_off", "turn_on")
    assert (verge["skip"]["call"]["service"], verge["pause"]["call"]["service"]) == ("turn_on", "turn_off")
    assert verge["pause"]["label"] == Message("panel.resume") and lawn["skip"]["label"] == Message("panel.unskip")


def test_only_an_administrator_is_offered_the_mode(settings, after):
    got = scenes(settings, after)
    assert got["user"]["mode"]["choices"] is None and got["user"]["admin"] is False
    assert [c["value"] for c in got["planned"]["mode"]["choices"]] == ["off", "dry_run", "live"]
    mode = got["planned"]["mode"]
    assert (mode["value"], mode["says"]) == ("dry_run", Message("panel.mode.dry_run"))
    assert [c["says"] for c in got["planned"]["mode"]["choices"]] == [
        Message(f"panel.mode.{m}") for m in ("off", "dry_run", "live")]
    assert len(got["user"]["money"]["care"]["choices"]) == 5                   # the care is for every user


def test_a_read_only_user_sees_it_all_and_may_press_nothing(settings, after):
    """D-56: the same view, each press refused in words; the figures stay."""
    got = scenes(settings, after)
    v, every = got["read_only"], got["forced"]
    assert v["force"]["set"] and len(actions(v)) == len(actions(every)) - 3               # the mode is not theirs
    assert {messages.render(a["refused"]) for a in actions(v)} == {"Your user may look, but not change anything."}
    assert [c["figures"] for c in v["force"]["choices"]] == [c["figures"] for c in every["force"]["choices"]]
    assert all(a["refused"] is None for a in actions(every))


def test_an_entity_a_user_may_not_control_is_refused_alone(settings, after):
    state, now = after
    v = _everyday(settings, state, now, denied=frozenset({IDS["tank_full"]}))
    assert [a["call"]["data"]["entity_id"] for a in actions(v) if a["refused"] == Message(
        "panel.refused.read_only")] == [IDS["tank_full"]]


def test_a_mode_change_says_what_it_ends_and_drops(settings, after):
    got = scenes(settings, after)

    def asks(scene, value):
        choice = next(c for c in got[scene]["mode"]["choices"] if c["value"] == value)
        return messages.render(choice["action"]["confirm"], _table("en"))
    assert asks("planned", "live").endswith("opens the valves by itself.")
    assert asks("watering", "off").endswith("The watering under way ends.")
    assert asks("dry_run", "live").endswith("The dry-run night under way ends.")
    assert asks("dry_run", "off").endswith("The dry-run night under way ends.")
    assert "ends." not in asks("dry_run", "dry_run") + asks("watering", "live")            # no change
    assert "cancelled" not in asks("forced", "dry_run")
    assert asks("forced", "live").endswith("The forced watering set for tonight is cancelled.")


def test_no_limit_says_which_budget_care_it_leaves(settings, after):
    choice = next(c for c in scenes(settings, after)["planned"]["money"]["care"]["choices"] if c["value"] == "yolo")
    asked = [(_rendered(choice["action"]["ask"], t), _rendered(choice["action"]["confirm"], t))
             for t in (_table("en"), _table("es"))]
    assert [a for a, _ in asked] == ["Change to No limit?", "¿Cambiar a Sin límite?"]
    says = [_rendered(choice["says"], t) for t in (_table("en"), _table("es"))]
    assert [c for _, c in asked] == [f"Budget care goes from Balanced to No limit. {says[0]}",
                                     f"El cuidado del presupuesto pasa de Equilibrado a Sin límite. {says[1]}"]


def test_where_cancel_could_mean_the_watering_the_other_button_goes_back(settings, after):
    """D-88: 'Cancel' under 'Cancel the forced watering?' would say both things."""
    got = scenes(settings, after)
    cancel = got["forced"]["force"]["set"]["cancel"]
    assert [_rendered(cancel[k], _table("en")) for k in ("ask", "confirm", "label", "no")] == [
        "Cancel the forced watering?",
        "The forced watering set for tonight is cancelled. Tonight is then watered as planned.",
        "Cancel the watering", "Go back"]
    assert [_rendered(cancel[k], _table("es")) for k in ("ask", "confirm", "label", "no")] == [
        "¿Cancelar el riego forzado?",
        "Se cancela el riego forzado de esta noche. Se riega entonces según el plan.",
        "Cancelar el riego", "Volver"]
    every = [a for v in got.values() for a in actions(v)]
    assert {a["call"]["service"] if a["call"]["service"] != "press" else a["ask"].key
            for a in every if a["no"]} == {"cancel_force", "panel.ask.cut", "panel.ask.cut_dry_run"}


@pytest.mark.parametrize("dry", [True, False])
def test_ending_a_now_before_the_window_says_the_night_goes_on(settings, after, dry):
    state, now = after
    st, at = _begun(dataclasses.replace(state, mode=Mode.DRY_RUN if dry else Mode.LIVE), settings, now)

    def confirm(**kw):
        return messages.render(_everyday(settings, st, at, **kw)["tonight"]["cut"]["confirm"])
    assert confirm(night_after=True) == "Only this one ends. The next night goes on as planned."
    assert confirm() == ("Nothing more is simulated tonight." if dry else "Nothing more is watered tonight.")


def test_the_force_choices_with_their_figures(settings, after):
    got = scenes(settings, after)["planned"]["force"]
    assert [c["key"] for c in got["choices"]] == [k for *_, k in force.BUTTONS] and got["set"] is None
    for c in got["choices"]:
        assert c["press"]["call"] == {"domain": "sprink_o_matic", "service": "force", "data": {
            "config_entry_id": "entry", "when": c["when"], "full": c["kind"] == "full"}}
        f = c["figures"]
        assert f["litres"] == pytest.approx(sum(z["litres"] for z in f["zones"]), abs=1)
        assert f["litres"] > 0 and f["minutes"] > 0
        assert (c["amount"] is not None) == (c["kind"] == "full")
        assert c["press"]["refused"] is None


def test_an_amount_is_the_same_choice_with_its_own_figures_and_press(settings, after):
    state, now = after
    state = dataclasses.replace(state, mode=Mode.DRY_RUN)
    f = force.Force(force.Kind.FULL, 4.0)
    plan = S.plan(state, settings, now, _window(now), _outlook(), tz=TZ, force=f)
    c = view.force_choice(settings, _read(settings, state, now), f, force.When.NOW, plan)
    plain = scenes(settings, after)["planned"]["force"]["choices"][2]
    assert set(c) == set(plain) and c["key"] == plain["key"] == "force_full_now"
    assert c["press"]["call"]["data"]["amount_mm"] == 4.0 == c["amount"]["mm"] and plain["amount"]["mm"] is None
    assert all(z["mm"] == 4.0 for z in c["figures"]["zones"])


def test_a_force_press_that_would_be_refused_says_why(settings, after):
    got = scenes(settings, after)
    en = _table("en")
    off = [_rendered(c["press"]["refused"], en) for c in got["off"]["force"]["choices"]]
    assert all("Off" in why for why in off) and got["off"]["force"]["choices"][0]["figures"] is None
    now, tonight = got["watering"]["force"]["choices"][:2]
    assert "under way" in _rendered(now["press"]["refused"], en) and tonight["press"]["refused"] is None


def test_what_is_set_for_tonight_can_be_cancelled(settings, after):
    got = scenes(settings, after)["forced"]
    s = got["force"]["set"]
    assert messages.render(s["label"]) == "Force full, 4 mm" and s["cancel"]["call"]["service"] == "cancel_force"
    assert s["cancel"]["confirm"] and got["tonight"]["forced"] is True
    tonight = next(c for c in got["force"]["choices"] if c["key"] == "force_full_tonight")
    assert tonight["amount"]["mm"] == 4.0 == tonight["press"]["call"]["data"]["amount_mm"]     # its own choice
    assert [z["mm"] for z in tonight["figures"]["zones"]] == [4.0, 4.0]
    assert [c["amount"] and c["amount"]["mm"] for c in got["force"]["choices"]] == [None, None, None, 4.0]


def test_the_probes_beside_the_balance(settings, after):
    got = scenes(settings, after)
    p = got["probes"]["zones"][0]["probes"]
    assert messages.render(p["says"]).startswith("Soil probes: 9 mm by the probes, ") and [
        x["name"] for x in p["probes"]] == ["Probe A", "sensor.probe_b", "sensor.probe_c"]
    assert [x["learned"] for x in p["probes"]] == [True, False, False]
    assert p["trust_used"] == p["trust"] == settings.zone_setting("lawn", "trust") > 0
    state, now = after                                                        # none has a reading: no trust used
    p = _everyday(settings, state, now, dryness=_probed(settings, now))["zones"][0]["probes"]
    assert messages.render(p["says"]).startswith("Soil probes: — by") and p["trust_used"] == 0 and p["trust"] > 0
    assert got["probes"]["zones"][1]["probes"] is None and got["planned"]["zones"][0]["probes"] is None


# ---- what the soil probes wait for --------------------------------------------------------------------------

A, B, C = "sensor.probe_a", "sensor.probe_b", "sensor.probe_c"
H = dt.timedelta(hours=1)


def _dried(to, slope=2.0, full=40.0, step=1.0, off=0.0):
    """A probe's memory once the zone has dried to `to` mm, its reading falling by `slope` points a mm."""
    down = None
    for i in range(41):
        mm = to * i / 40
        at = dt.datetime(2026, 3, 1, tzinfo=dt.UTC) + i * H
        down = line.add(down, at, mm, full - slope * mm + off * (-1) ** i, step, True)
    return dryness.Memory(now=down)


def _learning(settings, after, watch, *memories, trust=80, mode=Mode.DRY_RUN, zone=None, model_mm=5.0, others=(), **kw):
    """Lawn's `probes`, with a probe for each of `memories` (None: nothing learned) reading 31 %, by the step itself;
    `others`: more readings. `watch`: what the zone's soil has been doing."""
    state, now = after
    s = settings.with_zone("lawn", trust=trust, **(zone or {}))
    watch = dataclasses.replace(watch, wet_at=watch.wet_at or now - 30 * H)
    names = {A: "Probe A", B: "Probe B", C: "Probe C"}
    at = now - dt.timedelta(minutes=4)
    reads = [dryness.Reading(e, ((at, 31.0),), at) for e, _ in zip(names, memories)] + list(others)
    st = dataclasses.replace(state, mode=mode, deficits=state.deficits | {"lawn": model_mm},
                             probe_watch={"lawn": watch},
                             probe_memory={S.probe_key("lawn", e): m for e, m in zip(names, memories) if m})
    st, _ = S.probes(st, s, {"lawn": reads}, now, [], learn=False)
    return _everyday(s, st, now, **{"dryness": S.dryness(st, s, {"lawn": reads}, now), "names": names} | kw)[
        "zones"][0]["probes"]


def _stages(settings, after) -> dict:
    """Lawn's probes at each stage, as the page's own tests draw them."""
    now, W = after[1], dryness.Watch
    due = settings.zone("lawn").due_mm
    get = functools.partial(_learning, settings, after)
    settled = _dried(due)
    return {
        "soaking": get(W(unknown_at=now - 48 * H), None, None),
        "draining": get(W(wet_at=now - 7.5 * H), None, None),
        "drying": get(W(), _dried(0.15 * due), _dried(0.15 * due), model_mm=0.15 * due,
                      ahead=limit.Ahead((2.0,) * 7, (), "entity"), ahead_from=now.date()),
        "cap": get(W(), None, None, model_mm=settings.zone("lawn").cap_mm),
        "unclear": get(W(), _dried(0.5 * due, slope=0.3)),
        "first": get(W(), _dried(0.375 * due)),
        "flat": get(W(), _dried(due, slope=0.4)),
        "still": get(W(), _dried(due, slope=0.0)),
        "unsteady": get(W(), _dried(due, off=12.0)),
        "order": get(W(), None, zone={"soaked_pct": 20.0, "dry_pct": 30.0}),
        "mixed": get(W(), settled, _dried(0.375 * due), _dried(due, slope=0.4)),
        "settled": get(W(), settled),
        "typed": get(W(), None, zone={"soaked_pct": 40.0, "dry_pct": 22.0}),
        "user": get(W(), None, admin=False),
    }


def _said(p, lang="en"):
    got = _rendered(p, _table(lang))
    return got["short"], [w["says"] for w in got["waits"]], got["until"], got["skip_wait"]


UNTIL = "Meanwhile the zone goes by the balance alone."
SKIP = "To skip the wait, type both readings in the zone's settings."
PAPER = "A dry run's waterings don't count."


def test_each_stage_says_what_it_waits_for(settings, after):
    got, zone = _stages(settings, after), settings.zone("lawn")
    mm = lambda part: messages.mm(part * zone.due_mm)                                # noqa: E731
    week = messages.render(got["soaking"]["waits"][0]["says"].items[0].params["date"], messages.EN)
    assert _said(got["soaking"]) == ("Soil probes: waiting for a soaking", [
        "Rain figures went missing, so the balance may be off. Calibrating goes on after a soaking: at least 20 mm of "
        f"rain in 24 hours, or a real watering, that leaves no deficit. Without one, about {week}. "
        f"{PAPER}"], UNTIL, SKIP)
    assert _said(got["draining"]) == ("Soil probes: waiting for the soil to drain", [
        "Readings count once the soil has drained, 24 hours after the last rain or watering. Hours left: 17. "
        f"The first calibration comes once the zone has then dried {mm(.25)} mm."], UNTIL, SKIP)
    by = got["drying"]["waits"][0]["says"].items[1].params["date"]
    assert _said(got["drying"]) == (f"Soil probes: calibrating, {mm(.15)} of {mm(.25)} mm", [
        f"Calibrating as the soil dries: {mm(.15)} of {mm(.25)} mm for a first calibration. "
        f"With no rain or watering, it gets there about {by}."], UNTIL, SKIP)
    assert _said(got["cap"]) == ("Soil probes: waiting for rain or a watering", [
        f"The balance is at its driest, {messages.mm(zone.cap_mm)} mm, and can't follow the soil any further. "
        "Calibrating goes on after rain or a watering."], UNTIL, SKIP)
    assert _said(got["unclear"]) == (f"Soil probes: calibrating, {mm(.5)} of {mm(.75)} mm", [
        f"The soil has dried {mm(.5)} mm and the reading hasn't clearly fallen with it. At {mm(.75)} mm it will be "
        "known whether the probe can tell."], UNTIL, SKIP)
    assert _said(got["first"]) == ("Soil probes: first calibration, 50% of their trust", [
        f"First calibration, from {mm(.375)} mm of drying. It counts for 50% of the trust set for the probes, and for "
        f"all of it at {mm(.75)} mm, in one dry spell or several."], None, SKIP)
    short, (says,), until, skip = _said(got["order"])
    assert short == "Soil probes: readings to correct" and says.startswith("The soaked reading must be higher")
    assert until == UNTIL and skip is None and got["order"]["settings"] == "zones/lawn?show=soaked_pct"


def test_a_probe_that_can_t_tell_says_why_and_what_to_do(settings, after):
    got = _stages(settings, after)
    do = "Nothing stops for it. Check that it is well in the soil, or move it to another spot."
    assert _said(got["flat"]) == ("Soil probes: one can't tell how dry the soil is", [
        f"One step of its reading is worth 2.5 mm of deficit, too much to tell how dry the soil is. {do}"], UNTIL, None)
    assert _said(got["still"])[1] == [
        f"Its reading doesn't fall as the soil dries, so it can't tell how dry the soil is. {do}"]
    short, (says,), *_ = _said(got["unsteady"])
    assert short == "Soil probes: one doesn't follow the balance" and " mm away from the balance on average" in says


@pytest.mark.parametrize("stage, status", [
    ("soaking", "doesn't count yet, still calibrating"), ("first", "used in part, on a first calibration"),
    ("flat", "doesn't count, its reading hardly changes as the soil dries"), ("settled", "used"), ("typed", "used"),
    ("unsteady", "doesn't count, its readings don't follow the balance"),
    ("order", "doesn't count, its soaked and dry readings don't fit together")])
def test_each_probe_says_whether_it_counts(settings, after, stage, status):
    assert _rendered(_stages(settings, after)[stage]["probes"][0]["says"], _table("en")) == status


def test_the_trust_used_is_the_part_it_has(settings, after):
    got = _stages(settings, after)
    assert [got[k]["trust_used"] for k in ("drying", "first", "settled", "flat", "typed")] == [0, 40, 80, 0, 80]
    assert {p["trust"] for p in got.values()} == {80}


def test_probes_at_different_stages_are_named_and_the_short_line_has_the_one_to_solve(settings, after):
    got = _stages(settings, after)
    assert [w["names"] for w in got["soaking"]["waits"]] == [[]]                     # both wait for the same: once
    mixed = got["mixed"]
    assert [(w["names"], w["stage"]) for w in mixed["waits"]] == [(["Probe B"], "first"), (["Probe C"], "flat")]
    assert [p["stage"] for p in mixed["probes"]] == [None, "first", "flat"]
    assert mixed["short"].key == "panel.probes.short.flat" and _said(mixed)[2].endswith("other probes and the balance.")
    assert mixed["skip_wait"] is not None


@pytest.mark.parametrize("dried, trust, part", [(5.4, 64, "80"), (5.5, 65.2, "81")])
def test_a_first_calibration_s_part_is_shown_rounded(settings, after, dried, trust, part):
    got = _learning(settings, after, dryness.Watch(), _dried(dried))
    assert got["trust_used"] == trust and f"for {part}% of the trust" in str(_said(got))


def test_every_stage_has_its_place_and_its_sentences():
    assert sorted(view.FIRST_SAID) == sorted(dryness.Stage)
    for stage in dryness.Stage:
        assert {f"panel.probes.short.{stage}", f"panel.probes.wait.{stage}"} <= set(messages.EN)
    for status in dryness.Status:
        assert f"panel.probe.{status}" in messages.EN


def test_at_no_trust_the_zone_goes_by_the_balance_whatever_the_other_probes_say(settings, after):
    for trust, by in ((0, "balance"), (1, "others")):
        got = _learning(settings, after, dryness.Watch(), None, _dried(9.0), trust=trust)
        assert got["until"].key == f"panel.probes.until.{by}"


def test_each_reading_says_if_it_was_typed_or_learned(settings, after):
    due = settings.zone("lawn").due_mm
    said = lambda *p, **zone: [_rendered(r["points"], _table("en")) for r in _learning(      # noqa: E731
        settings, after, dryness.Watch(), *p, zone=zone)["probes"]]
    assert said(_dried(due, full=38.52), None) == [
        f"Soaked: 38.5% (worked out) · Dry: {messages.mm(38.5 - 2 * due)}% (worked out)",
        "Soaked: not yet · Dry: not yet"]
    assert said(_dried(due), dry_pct=18.0) == [f"Soaked: {messages.mm(18 + 2 * due)}% (worked out) · Dry: 18% (typed)"]
    balance = dryness.Reading(C, ((after[1], 4.0),), after[1], kind=dryness.Kind.BALANCE)
    got = _learning(settings, after, dryness.Watch(), others=[balance])
    assert got["probes"][0]["points"] is None and got["probes"][0]["stage"] is None and got["waits"] == []
    assert got["how"] is None


@pytest.mark.parametrize("stage", ["settled", "typed"])
def test_probes_that_count_wait_for_nothing_and_still_show_their_readings(settings, after, stage):
    got = _stages(settings, after)[stage]
    assert [got[k] for k in ("short", "waits", "until", "skip_wait", "settings")] == [None, [], None, None, None]
    assert got["probes"][0]["points"] is not None


def test_how_it_is_worked_out_says_that_a_wrong_balance_gives_wrong_probes(settings, after):
    got = _stages(settings, after)
    how = _rendered(got["settled"]["how"], _table("en"))
    assert how.startswith("From 24 hours after the last rain or watering, ")
    assert "calibrated against the balance, so a wrong balance gives wrong probes." in how
    assert got["typed"]["how"] is None and got["order"]["how"] is None


def test_who_cant_change_the_settings_is_not_sent_there(settings, after):
    got = _stages(settings, after)["user"]
    assert got["skip_wait"] is None and got["settings"] is None and got["until"] is not None


@pytest.mark.parametrize("mode", list(Mode))
def test_only_a_dry_run_says_that_its_waterings_dont_count(settings, after, mode):
    (says,) = _said(_learning(settings, after, dryness.Watch(unknown_at=after[1]), None, mode=mode))[1]
    assert (PAPER in says) == (mode is Mode.DRY_RUN)


def test_the_day_it_gets_there_goes_by_the_zones_evaporation_ahead(settings, after):
    """The forecast's, by the zone's factor; with none, the month's normal; with no evaporation, no day is said."""
    now, lawn = after[1], settings.zone("lawn")
    need = 0.25 * lawn.due_mm

    def by(s=settings, **kw):
        got = _learning(s, after, dryness.Watch(), None, model_mm=1.0, **kw)["waits"][0]["says"]
        return next((m.params["date"] for m in got.items if "date" in m.params), None)
    days = (0.0, 0.0, 0.0, (need + 0.01) / lawn.kc)
    assert by(ahead=limit.Ahead(days, (), "entity"), ahead_from=now.date()) == date(now.date() + dt.timedelta(days=3))
    assert by(zone={"kc": lawn.kc / 2}, ahead=limit.Ahead((0.0, *(1.5 * need / lawn.kc,) * 2), (), "entity"),
              ahead_from=now.date()) == date(now.date() + dt.timedelta(days=2))
    assert by() == date(dryness.dry_on(need, now, lambda d: lawn.kc * settings.budget.et0_normal[d.month - 1]))
    dark = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, et0_normal=(0.0,) * 12))
    assert by(dark) is None


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_recorded_stages_are_what_the_backend_gives(settings, after, lang):
    recordings.recorded(f"probes.{lang}", view.render(_stages(settings, after), _table(lang)))


@pytest.mark.parametrize("status", list(dryness.Status))
def test_every_probe_status_has_words(status):
    assert f"panel.probe.{status.value}" in messages.EN


def test_an_entity_disabled_in_home_assistant_is_a_press_refused_with_why(settings, after):
    state, now = after
    v = _everyday(settings, state, now, ids={})
    assert {messages.render(a["refused"]) for a in actions(v) if a["call"]["domain"] in (
        "switch", "button", "select")} == {"Its entity is disabled or gone in Home Assistant."}


def test_each_zone_has_its_weight(settings, after):
    shown = scenes(settings, after)["short_night"]
    assert [z["weight"] for z in shown["zones"]] == [1.0, 2.0]
    assert [z["weight"] for z in scenes(settings, after)["planned"]["zones"]] == [1.0, 1.0]


def test_a_zones_tonight_tells_whether_it_has_the_deficit(settings, after):
    """So a page that shows both says it once. A night that is over has the deficit it had then, not the one now."""
    dry = dataclasses.replace(after[0], mode=Mode.DRY_RUN)
    plan = _planned(settings, dry, after[1]).plan

    def told(why, key="lawn", **kw):
        summary = dataclasses.replace(plan.summary, reasons={} if why is None else {key: Verdict(key, why, **kw).text})
        state = dataclasses.replace(dry, plan=dataclasses.replace(plan, summary=summary))
        return view._zone_tonight(state, key)["says_deficit"]
    assert told(Why.NOT_DUE, deficit=-3.0, due_mm=8.0) and told(Why.UNDER_MINIMUM, deficit=1.0, threshold=2.0)
    assert not told(Why.PAUSED) and not told(None)
    over = dataclasses.replace(dry, plan=None, night=dataclasses.replace(
        dry.night, phase=Phase.DONE, verdicts={"lawn": Why.NOT_DUE},
        reasons={"lawn": Verdict("lawn", Why.NOT_DUE, deficit=5.0, due_mm=8.0).text}))
    assert view._zone_tonight(over, "lawn")["says_deficit"] is False


def test_the_last_short_night_is_its_split_by_weight(settings, after):
    """From the newest night kept that was short: what there was, and each zone's part (F-201, D-58)."""
    s, state = _short(settings)
    got = view._short_night(s, state)
    night = state.nights[-1]
    allot = next(st for st in night.trace.inputs if st.check == "allot")
    assert night.limit["split"] and got["night"] == night.night.isoformat() and got["litres"] == SHORT_MAX_L
    assert got["minutes"] == night.limit["room_min"]
    assert {z["key"]: (z["weight"], z["litres"], z["dropped"]) for z in got["zones"]} == {
        k: (r["weight"], round(r["litres_l"]), r["bound"] == "dropped") for k, r in allot.inputs["zones"].items()}
    assert sum(z["litres"] for z in got["zones"]) <= SHORT_MAX_L


def test_no_deficit_on_the_page_is_a_bare_negative(settings, after):
    """A zone's own, by its probes and the balance, and what a short night left (D-94)."""
    state, now = after
    wet = dataclasses.replace(state, deficits=dict.fromkeys(state.deficits, -3.0), probe_now={})
    lawn = _everyday(settings, wet, now, dryness=_probed(settings, now))["zones"][0]
    assert messages.render(lawn["deficit"]) == "3 mm to spare"
    assert messages.render(lawn["probes"]["says"]) == "Soil probes: — by the probes, 3 mm to spare by the balance"
    dry = dataclasses.replace(wet, deficits=dict.fromkeys(state.deficits, 2.0))
    assert messages.render(_everyday(settings, dry, now)["zones"][0]["deficit"]).startswith("Deficit 2 of ")
    s, short = _short(settings)
    last = short.nights[-1]
    parts = {k: p | {"left_mm": left} for (k, p), left in zip(last.limit["parts"].items(), (-9.0, 4.0), strict=True)}
    night = dataclasses.replace(last, limit=last.limit | {"parts": parts})
    got = view._short_night(s, dataclasses.replace(short, nights=(*short.nights[:-1], night)))
    assert [messages.render(z["left"]) for z in got["zones"]] == ["9 mm to spare", "left 4 mm short"]
    assert messages.render(got["zones"][0]["left"], _table("es")) == "sobraban 9 mm"


def test_no_short_night_kept_is_none(settings, after):
    state, _ = after
    assert not any(n.limit.get("split") for n in state.nights) and view._short_night(settings, state) is None
    s, short = _short(settings)
    bare = dataclasses.replace(short, nights=tuple(dataclasses.replace(
        n, trace=type(n.trace)(), limit={k: v for k, v in n.limit.items() if k != "parts"}) for n in short.nights))
    assert view._short_night(s, bare) is None              # neither parts kept nor a trace: nothing to show
    old = dataclasses.replace(short, nights=tuple(dataclasses.replace(
        n, limit={k: v for k, v in n.limit.items() if k != "parts"}) for n in short.nights))
    traced, kept = view._short_night(s, old), view._short_night(s, short)   # from before the parts: the trace's,
    assert {k: v for k, v in traced.items() if k != "zones"} == {k: v for k, v in kept.items() if k != "zones"}
    for a, b in zip(traced["zones"], kept["zones"], strict=True):           # whose figures were rounded once already
        assert (a["key"], a["weight"], a["dropped"]) == (b["key"], b["weight"], b["dropped"])
        assert abs(a["litres"] - b["litres"]) <= 1 and abs(a["left_mm"] - b["left_mm"]) <= 0.1 + 1e-9


def test_a_short_night_that_ran_no_pass_is_passed_over(settings, after):
    """No window, or stopped before its first pass: its split was only planned, so the one before it shows."""
    s, short = _short(settings)
    assert all(n.passes for n in short.nights[-2:])
    dry = dataclasses.replace(short.nights[-1], passes=(), stopped="no_window")
    got = view._short_night(s, dataclasses.replace(short, nights=(*short.nights[:-1], dry)))
    assert got["night"] == short.nights[-2].night.isoformat()
    only = dataclasses.replace(short, nights=(dry,))
    assert view._short_night(s, only) is None


def test_a_short_night_still_shows_after_a_normal_one(settings, after):
    """Only the newest night keeps its trace: the short one before it is read from its summary's parts."""
    s, short = _short(settings)
    was = view._short_night(s, short)
    normal = dataclasses.replace(short.nights[-1], night=short.nights[-1].night + dt.timedelta(days=1),
                                 limit={"split": False}, trace=type(short.nights[-1].trace)())
    later = S.remember_night(short, normal)
    assert later.nights[-2].trace.inputs == () and was and view._short_night(s, later) == was


def test_tonights_limit_its_minutes_what_set_it_and_the_maximums_error(settings, after):
    """Litres with minutes beside them (D-58); what set the night's room; the absolute maximum's error when
    the night reached it. None with no plan and no night under way."""
    v = {k: _rendered(x, _table("en")) for k, x in scenes(settings, after).items()}
    planned = v["planned"]["tonight"]["limit"]
    assert planned["litres"] > 0 and planned["minutes"] > 0 and planned["by"] == "tonight's limit"
    assert planned["reached"] is None and planned["max_l"] == round(settings.night_max_l)
    short = v["short_night"]["tonight"]["limit"]
    assert short["by"] == "the absolute maximum" and short["room_l"] == SHORT_MAX_L == short["max_l"]
    assert short["reached"] == messages.render(Message("panel.limit_plan_max", {"max_l": f"{SHORT_MAX_L:.0f}"}))
    assert v["over_budget"]["tonight"]["limit"]["by"] == "the money left this month"
    paced = v["ended_early"]["tonight"]["limit"]
    assert paced["litres"] is None and paced["off"] == messages.EN["panel.limit_off.pacing"]
    assert v["forced"]["tonight"]["limit"]["off"] == messages.EN["panel.limit_off.force"]
    assert v["fresh"]["tonight"]["limit"] is None
    assert v["watering"]["tonight"]["limit"]["litres"] > 0                  # a night under way: its own


def test_the_absolute_maximum_is_an_error_for_a_night_under_way_and_never_in_off():
    """A plan says it will be held there; a night under way that reached it, the alert's own sentence; Off
    neither, as the alert and the repair (D-58)."""
    lim = {"limit_l": 900, "limit_min": 36, "room_l": 400, "room_min": 16, "room_by": "absolute_max",
           "absolute_l": 400, "reached_max": True}
    said = {k: messages.render(view._limit(lim, planned=p, off=o)["reached"]) if view._limit(lim, planned=p, off=o)[
        "reached"] else None for k, (p, o) in {"plan": (True, False), "night": (False, False),
                                                "plan_off": (True, True), "night_off": (False, True)}.items()}
    assert said == {"plan": messages.render(Message("panel.limit_plan_max", {"max_l": "400"})),
                    "night": messages.render(Message("alert.night_max_reached", {"max_l": "400"})),
                    "plan_off": None, "night_off": None}
    assert view._limit(lim | {"reached_max": False})["reached"] is None


def test_the_warnings_are_for_everyone_and_the_dismissed_list_for_administrators(settings, after):
    """D-62: the warnings not dismissed show on the main page to every user; the dismissed list, with its
    Restore, only to administrators (who dismiss, as in Home Assistant's repairs)."""
    state, now = after
    state = _dismissed_one(state, now)
    for admin in (True, False):
        v = _rendered(_everyday(settings, state, now, warnings=(DRY_SPELL,), admin=admin), None)
        assert v["warnings"] == [{"key": "extreme_suggest_lawn", "error": False, "stays": False,
                                  "settings": "zones/lawn", "act": None,
                                  "says": messages.render(Message("panel.warn.extreme_suggest", DRY_SPELL.params))}]
        assert (v["dismissed"] is None) != admin
    got = _rendered(_everyday(settings, state, now), None)["dismissed"]
    assert got == [{"key": "uneven_weight_verge", "holds": False, "at": now.date().isoformat(),
                    "says": messages.render(Message("panel.warn.uneven_weight", UNEVEN.params))}]


def test_only_settings_that_give_the_mode_back_offer_to_leave_it_off(settings, after):
    """D-93: the mode shows Off already, so a list has nothing to choose. An administrator's, as the mode is (D-47)."""
    state, now = after

    def act(kind, admin=True):
        warning = warn.Warn(kind, {"why": ""}, error=True, stays=True, page="tank")
        return _everyday(settings, state, now, warnings=(warning,), admin=admin)["warnings"][0]["act"]
    got = act("settings_held")
    assert got["call"]["service"] == "select_option" and got["call"]["data"]["option"] == "off"
    assert got["asks"] == "question" and got["label"] == Message("panel.keep_off")
    assert act("settings_held", admin=False) is act("settings_held_off") is act("settings_passed") is None


def test_every_dismissable_warning_has_words_in_every_language():
    kinds = ["night_max_under_doses", "night_max_under_largest_dose", "night_max_over_window", "night_max_reached",
             "extreme_suggest", "budget_gone", "coverage_short", "uneven_weight"]
    for lang in ("en", "es"):
        for k in kinds:
            assert f"panel.warn.{k}" in _table(lang)


@pytest.mark.parametrize("room_by", ["budget", "money", "absolute_max", "none"])
@pytest.mark.parametrize("off", ["", "pacing", "no_brakes", "yolo", "force", "unlimited"])
def test_every_limit_has_words(room_by, off):
    got = _rendered(view._limit({"limit_l": 100, "limit_min": None, "limit_off": off, "room_l": None,
                                   "room_min": None, "room_by": room_by, "absolute_l": 600}), _table("es"))
    assert got["by"] and (got["off"] is None) == (not off) and got["minutes"] is None
    assert not re.search(r"panel\.", f"{got['by']} {got['off']}")


@pytest.mark.parametrize("spread", list(Spread))
def test_the_money_says_the_spread_in_use(settings, after, spread):
    state, now = after
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=spread))
    for lang in ("en", "es"):
        got = _rendered(_everyday(s, state, now), _table(lang))["money"]["spread"]
        assert got == {"label": _table(lang)[f"selector.budget_spread.options.{spread}"],
                       "says": _table(lang)[f"settings.option.budget_spread.{spread}"]}


@pytest.mark.parametrize("sent", [0, 1, 2])
def test_the_money_says_whether_this_months_notice_went(settings, after, sent):
    """F-230: not yet, once or twice this billing month, with when the first went; last month's don't count."""
    state, now = after
    got = _rendered(_everyday(settings, _gone(state, settings, now, sent), now), _table("en"))["money"]["gone"]
    assert got["sent"] == sent and got["says"] == messages.EN[f"panel.gone.{sent}"]
    assert (got["at"] is not None) == bool(sent)
    last = dataclasses.replace(_gone(state, settings, now, 2), gone=dataclasses.replace(
        _gone(state, settings, now, 2).gone, month=dt.date(2000, 1, 1)))
    assert _rendered(_everyday(settings, last, now), None)["money"]["gone"]["sent"] == 0


def test_the_notice_turned_off_says_so(settings, after):
    state, now = after
    s = dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, notify_gone=False))
    got = _rendered(_everyday(s, _gone(state, s, now, 1), now), None)["money"]["gone"]
    assert got["says"] == messages.EN["panel.gone.off"] and got["at"] is None       # off: no time beside it


def test_a_run_closed_early_is_the_alert_the_page_shows(settings, after):
    """Q-96 is one of the alerts (core/alerts.py): the page shows whichever is first."""
    shown = _rendered(scenes(settings, after)["ended_early"], None)["alert"]
    assert shown["kind"] == "run_ended_early" and "Lawn" in shown["text"]


def test_the_warnings_line_only_with_a_warning(settings, after):
    v = scenes(settings, after)
    assert v["planned"]["warnings"] == [] and v["short_night"]["warnings"][0]["key"] == "extreme_suggest_lawn"


def test_money_without_a_limit_has_no_bar(settings, after):
    got = scenes(settings, after)
    assert got["paused"]["money"]["left"] is None and got["paused"]["money"]["fraction"] is None
    assert 0 < got["planned"]["money"]["fraction"] < 1 and got["planned"]["money"]["extra"] == "$ 0"


@pytest.mark.parametrize("file", ["messages/es", "translations/es", "translations/es-419"])
def test_in_spanish_our_settings_are_ajustes_and_configuracion_is_home_assistants_menu(file):
    """docs/UX.md, 8: one word for each thing."""
    text = (ROOT / f"{file}.json").read_text()
    assert re.findall(r"configuración(?!(?:,| →) Dispositivos y servicios).{0,30}", text, re.IGNORECASE) == []


def test_the_pages_words_come_from_the_same_table():
    en, es = view.words(messages.EN), view.words(_table("es"))
    assert set(en) == set(es) and en["skip"] == "Skip tonight" and es["skip"] == "Saltar esta noche"


def test_every_name_the_view_takes_from_the_translations_is_there(settings, after):
    """A missing one would show its path."""
    for lang in ("en", "es", "es-419"):
        table = _table(lang) if lang != "es-419" else _table("es") | _flat(
            json.loads((ROOT / "translations" / "es-419.json").read_text()))
        for name, v in scenes(settings, after).items():
            said = json.dumps(_rendered(v, table))
            assert '"entity.' not in said and "entity.select" not in said and "exceptions." not in said, (lang, name)


def test_debug_has_the_whole_trace_the_gaps_the_inputs_and_the_state(settings, after):
    state, now = after
    d = view.debug(settings, state, now, inputs=INPUTS)
    trace = state.nights[-1].trace
    assert len(d["last_night"]["trace"]["run"]) == len(trace.run)
    step = d["last_night"]["trace"]["run"][0]
    assert set(step) >= {"check", "outcome", "rule", "inputs", "effect", "at", "text"}
    assert d["inputs"] == INPUTS and d["last_hour"] == state.last_hour.isoformat()
    rest = {k: v for k, v in d["state"].items() if k not in ("night", "plan", "nights")}
    loaded = codec.load(S.State, rest, strict=False)                          # the raw state, as stored
    assert (loaded.deficits, loaded.tank, loaded.memory) == (state.deficits, state.tank, state.memory)


def test_render_puts_words_in_place_of_messages_anywhere():
    data = {"a": Message("why.resting"), "b": [Join((Message("why.resting"), Message("why.resting")), "joiner")],
            "c": {"d": None, "e": 1.5}}
    out = _rendered(data, None)
    assert out["a"] == messages.render(Message("why.resting")) and isinstance(out["b"][0], str)
    assert out["c"] == {"d": None, "e": 1.5}
    json.dumps(out)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_recorded_fixtures_are_what_the_backend_gives(settings, after, lang):
    """One file a scene and language; the debug view's words are the trace's, in English in both."""
    state, now = after
    got = {f"{lang}/{k}": view.render(v, _table(lang)) for k, v in scenes(settings, after).items()}
    if lang == "en":
        state = dataclasses.replace(state, mode=Mode.DRY_RUN)
        got["debug"] = _rendered(view.debug(settings, state, now, inputs=INPUTS), None)
        got["ledger"] = view.ledger(state, offset=0, limit=5)          # the debug view's runs, a page of them
    if not os.environ.get("UPDATE_PANEL_FIXTURES"):                       # none left over from a scene gone
        assert {p.stem for p in (recordings.FIXTURES / lang).glob("*.json")} == set(scenes(settings, after))
    for name, data in got.items():
        recordings.recorded(name, data)


def _keys(x, path="") -> set[str]:
    if isinstance(x, dict):
        return {path} | {p for k, v in x.items() for p in _keys(v, f"{path}.{k}")}
    return {p for v in x for p in _keys(v, f"{path}[]")} if isinstance(x, list) else {path}


@pytest.mark.parametrize("spread, normal_rain, want", [
    ("expected", True, ["strict.expected", "normal.expected", "relaxed.expected"]),
    ("expected", False, ["strict.expected", "normal.expected", "relaxed.no_rain"]),
    ("pacing", True, ["strict.pacing", "normal.pacing", "relaxed.pacing"]),
    ("calendar", True, ["calendar"] * 3), ("calendar", False, ["calendar"] * 3)])
def test_each_budget_care_says_what_it_does_with_these_settings(settings, spread, normal_rain, want):
    """F-064: the calendar's spread looks at no weather, and Relaxed differs only by a normal rain that is set."""
    budget = dataclasses.replace(settings.budget, spread=spread, rain_normal=(30.0,) * 12 if normal_rain else None)
    got = [view.care_says(dataclasses.replace(settings, budget=budget), c).key for c in Care]
    assert got == [f"panel.care.{k}" for k in (*want, "no_brakes", "yolo")]
    assert all(k in messages.EN for k in got)


def test_the_strictest_care_says_how_much_more_evaporation_it_counts_on(settings):
    budget = dataclasses.replace(settings.budget, spread="expected")
    assert "20% more evaporation" in messages.render(
        view.care_says(dataclasses.replace(settings, budget=budget), Care.STRICT))


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("spread, days", [("expected", limit.AHEAD_DAYS_MOST), ("pacing", budget.RAIN_AHEAD_DAYS)])
def test_a_budget_care_says_how_many_days_of_forecast_it_counts_on(settings, spread, days, lang):
    """The days and the dry weather's part are the code's own, so the sentence follows them."""
    b = dataclasses.replace(settings.budget, spread=spread, rain_normal=(30.0,) * 12)
    s, first = dataclasses.replace(settings, budget=b), (Care.STRICT, Care.NORMAL, Care.RELAXED)
    said = [re.findall(r"\d+", _rendered(view.care_says(s, c), _table(lang))) for c in first]
    assert said == [[f"{budget.DRY_SPELL * 100 - 100:.0f}"], [str(days)], [str(days)]]


def test_a_changed_shape_needs_a_new_version(settings, after):
    """The page checks the version: a key renamed or gone without a new one would break an open page."""
    keys = sorted({k for v in scenes(settings, after).values() for k in _keys(view.render(v, _table("en")))})
    digest = hashlib.sha256("\n".join(keys).encode()).hexdigest()[:12]
    assert (view.PANEL_VERSION, digest) == SHAPE, "the shape changed: raise PANEL_VERSION and set SHAPE"


@pytest.mark.parametrize("f", NUMBERS, ids=lambda f: f.path)
def test_a_stored_number_stops_the_setup_or_the_page_can_be_drawn(settings, after, f):
    """Whatever the number (F-226): with one that gets past the setup the page would stay on "Loading…"."""
    state, now = after
    for value in ABSURD.values():
        for raw in _with_number(f, value):
            stored = codec.dump(settings)
            node = stored["zones"][0] if f.per_zone else stored
            *above, name = f.path.split(".")[2 if f.per_zone else 0:]
            for k in above:
                node = node[k]
            node[name] = raw
            if fields.unusable(stored):
                continue
            try:
                s = codec.load(Settings, stored)
            except (OverflowError, TypeError, ValueError):
                continue                                        # the setup stops, and says why (F-236)
            for mode in (Mode.DRY_RUN, Mode.OFF):
                _rendered(_everyday(s, dataclasses.replace(state, mode=mode), now), None)
    assert not fields.unusable(codec.dump(settings))


def test_each_zones_flow_says_measured_or_estimated(settings, after):
    """F-214: the flow in use, and where it is from."""
    state, now = after
    state = dataclasses.replace(state, learned={"lawn": water.Learned((water.Rate(30.0),))})
    lawn, verge = _rendered(view.everyday(settings, state, now, view.Read()), None)["zones"]
    assert lawn["flow"] == {"lpm": 30.0, "estimated": False, "says": "Flow 30 L/min, measured"}
    assert verge["flow"] == {"lpm": 25, "estimated": True, "says": "Flow about 25 L/min"}
    none = settings.with_zone("verge", estimate_lpm=None)
    assert view.everyday(none, state, now, view.Read())["zones"][1]["flow"] is None


# ---- review: no runs ledger and no repeated traces in debug; the ledger paged on request ----

def test_debug_leaves_out_the_runs_and_the_traces_it_already_shows(settings, after):
    state, now = after
    d = view.debug(settings, state, now, inputs=INPUTS)
    assert "runs" not in d["state"] and d["runs_count"] == len(state.runs) > 0
    assert d["state"]["night"]["trace"] is None and all(s["trace"] is None for s in d["state"]["nights"])
    assert len(json.dumps(_rendered(d, None))) < 60_000


def test_the_ledger_is_paged_newest_first(settings, after):
    state, _ = after
    page = view.ledger(state, offset=0, limit=4)
    assert page["total"] == len(state.runs) and page["offset"] == 0 and len(page["runs"]) == 4
    assert page["runs"][0] == codec.dump(state.runs[-1])
    rest = view.ledger(state, offset=4, limit=1000)
    assert len(rest["runs"]) == len(state.runs) - 4 and rest["runs"][-1] == codec.dump(state.runs[0])
    assert view.ledger(state, offset=len(state.runs), limit=10)["runs"] == []


def test_the_everyday_view_is_small(settings, after):
    sent = (json.dumps(view.render(v, _table("es")), ensure_ascii=False).encode()
            for v in scenes(settings, after).values())
    assert max(map(len, sent)) < 20_000              # about 19 kB with soil probes calibrating, 17 kB without


def test_a_push_waits_for_a_change_worth_showing(settings, after):
    """The view is pushed when its content changes; the tank's figures count in 10 L steps (the house draws
    a litre at a time all day), and the time it was made doesn't count."""
    state, now = after
    made = view.render(_everyday(settings, state, now), _table("en"))
    a = {**made, "tank": {**made["tank"], "level_l": 1000, "available_l": 800, "fraction": 0.5}}
    b = {**a, "at": "later", "tank": {**a["tank"], "level_l": 1004, "available_l": 796, "fraction": 0.51}}
    assert view.TANK_PUSH_STEP_L == 10 and view.push_key(a) == view.push_key(b)
    c = {**a, "tank": {**a["tank"], "level_l": 1010}}
    assert view.push_key(a) != view.push_key(c)
    assert view.push_key({**a, "mode": "off"}) != view.push_key(a)


def test_a_push_ignores_when_the_figures_were_worked_out(settings, after):
    """The force figures and tonight's plan are worked out again as the dryness moves: their `as_of` alone
    changing pushes nothing; a figure changing does."""
    a = {"at": "now", "tonight": {"as_of": "12:00", "litres": 10},
         "force": {"choices": [{"figures": {"as_of": "12:00", "litres": 5}}]}}
    b = {"at": "later", "tonight": {"as_of": "12:01", "litres": 10},
         "force": {"choices": [{"figures": {"as_of": "12:01", "litres": 5}}]}}
    assert view.push_key(a) == view.push_key(b)
    c = {**b, "force": {"choices": [{"figures": {"as_of": "12:01", "litres": 6}}]}}
    assert view.push_key(a) != view.push_key(c)


def test_a_pass_whose_zone_left_the_settings_says_its_key(settings, after):
    """An options change while a night runs: the sentence names the zone by its key, and nothing raises."""
    state, now = after
    begun, at = _begun(dataclasses.replace(state, mode=Mode.LIVE), settings, now)
    gone = dataclasses.replace(settings, zones=settings.zones[1:])
    said = messages.render(view._doing(gone, begun, at))
    assert settings.zones[0].key in said and settings.zones[0].name not in said


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_recorded_words_are_what_the_backend_gives(lang):
    """The page's own words, as `sprink_o_matic/words` sends them: the frontend's tests draw with these."""
    recordings.recorded(f"words.{lang}", view.words(_table(lang)))


def test_every_word_the_page_asks_for_is_in_every_language():
    """The frontend says `page.<key>`: each key it uses is in English and in Spanish."""
    source = "".join(p.read_text() for p in (pathlib.Path(__file__).parents[2] / "frontend" / "src").glob("*.ts"))
    used = {*(f"figure.{c}" for c in CARDS), *re.findall(r'\bt\("([a-z_0-9]+)"', source),
            *re.findall(r'words\["page\.([a-z_0-9]+)"\]', source)}
    assert {"title", "loading", "menu", "lost"} <= used
    for lang in ("en", "es"):
        have = view.words(_table(lang))
        assert {f"page.{k}" for k in used} <= set(have), lang
        if lang == "es":
            assert all(have[f"page.{k}"] != messages.EN[f"panel.page.{k}"] or k in SAME_IN_ES for k in used), \
                [k for k in used if have[f"page.{k}"] == messages.EN[f"panel.page.{k}"] and k not in SAME_IN_ES]


SAME_IN_ES = {"force_zone", "water_zone", "probe", "debug_fresh", "figure_litres", "figure_minutes", "row_zone",
              "day"}                                                           # only figures, units and names
