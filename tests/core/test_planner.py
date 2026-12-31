import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import allot, budget, planner, report
from sprink_o_matic.core.budget import MonthUse
from sprink_o_matic.core.force import Force, Kind
from sprink_o_matic.core.messages import render
from sprink_o_matic.core.model import Care, Spread
from sprink_o_matic.core.planner import Tonight, Why, ZoneMemory
from sprink_o_matic.core.water import Flow, Source

NIGHT = dt.date(2026, 12, 10)
FLOWS = {"lawn": Flow(25, Source.METER), "verge": Flow(25, Source.METER)}


def tonight(settings, deficits, *, care=Care.NORMAL, used=None, **kw):
    money = budget.money(settings, NIGHT, MonthUse(used or {}), [], care=care)
    return Tonight(NIGHT, deficits, money, care=care, flows=kw.pop("flows", FLOWS), **kw)


def decide(settings, deficits, memory=None, **kw):
    v, mem = planner.decide(settings, tonight(settings, deficits, **kw), memory or {})
    return v, mem


def test_due_zone_waters_a_dose_that_follows_the_deficit(settings):
    v, _ = decide(settings, {"lawn": 9.0, "verge": 5.0})
    assert v["lawn"].why is Why.WATER and v["lawn"].litres == 9 * 300
    assert v["verge"].why is Why.NOT_DUE
    assert render(report.verdicts(settings, v)) == "Lawn: water 2700 L (9 mm) · Verge: not needed (5 of 7 mm)"


def test_dose_is_clamped(settings):
    v, _ = decide(settings, {"lawn": 22.0, "verge": 10.0}, care=Care.YOLO)
    assert v["lawn"].dose_mm == 10 and v["verge"].dose_mm == 10


def test_unknown_flow_never_waters_and_says_why(settings):
    v, _ = decide(settings, {"lawn": 9.0, "verge": 3.0}, flows={"lawn": None, "verge": None})
    assert v["lawn"].why is Why.NO_FLOW and not v["lawn"].owes
    assert render(report.verdict(settings, v["lawn"])) == (
        "Lawn: no flow known: give the zone an estimated flow (would need about 2700 L)")
    assert v["verge"].why is Why.NOT_DUE       # not due says more than 'no flow'


@pytest.mark.parametrize("kw,why", [
    (dict(paused=frozenset({"lawn"})), Why.PAUSED),
    (dict(skip=frozenset({"lawn"})), Why.SKIPPED),
    (dict(rain_known=False), Why.RAIN_UNKNOWN),
    (dict(soil={"lawn": 55}), Why.SOIL_WET),
    (dict(forecast_rain_mm=6), Why.RAIN_FORECAST),
])
def test_skips(settings, kw, why):
    s = settings.with_zone("lawn", wet_mark=50)
    v, _ = decide(s, {"lawn": 9.0, "verge": 0.0}, **kw)
    assert v["lawn"].why is why


def test_no_deficit_yet(settings):
    v, _ = decide(settings, {"lawn": None, "verge": 0.0})
    assert render(report.verdict(settings, v["lawn"])) == "Lawn: no deficit calculated yet"


def test_rain_unknown_is_overridden_in_extreme(settings):
    v, _ = decide(settings, {"lawn": 16.0, "verge": 0.0}, rain_known=False, extreme=True)
    assert v["lawn"].why is Why.WATER


def test_never_two_nights_running(settings):
    mem = {"lawn": ZoneMemory(last_watered=NIGHT - dt.timedelta(days=1))}
    v, _ = decide(settings, {"lawn": 12.0, "verge": 0.0}, mem)
    assert v["lawn"].why is Why.WATERED_LAST_NIGHT


def test_forecast_hold_has_limits(settings):
    d = {"lawn": 9.0, "verge": 0.0}
    v, mem = decide(settings, d, forecast_rain_mm=6)
    assert v["lawn"].why is Why.RAIN_FORECAST and mem["lawn"].forecast_holds == 1
    v, mem = decide(settings, d, mem, forecast_rain_mm=6)
    assert mem["lawn"].forecast_holds == 2
    v, mem = decide(settings, d, mem, forecast_rain_mm=6)
    assert v["lawn"].why is Why.WATER and mem["lawn"].forecast_holds == 0   # third night: waters
    v, _ = decide(settings, {"lawn": 14.0, "verge": 0.0}, forecast_rain_mm=6)
    assert v["lawn"].why is Why.WATER          # expected rain under half the deficit


def test_forecast_threshold_is_an_option(settings):
    s4 = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, forecast_skip_mm=4))
    v, _ = decide(s4, {"lawn": 9.0, "verge": 0.0}, forecast_rain_mm=3)
    assert v["lawn"].why is Why.WATER


def allowance(settings):
    """Litres the month allows with nothing used yet (the made-up tariff is cheap)."""
    return tonight(settings, {}).money.allowance_l


def test_no_money(settings):
    a = allowance(settings)
    v, _ = decide(settings, {"lawn": 0.0, "verge": 12.0}, used={"lawn": 0.6 * a, "verge": 0.4 * a - 800})
    assert v["verge"].why is Why.NO_BUDGET                 # ~800 L left < 5 mm x 200 m2
    assert render(report.verdict(settings, v["verge"])).startswith("Verge: the budget doesn't reach (")


@pytest.mark.parametrize("flow, spent_estimated, says", [
    (Source.METER, False, "({} of {} L)"), (Source.ESTIMATE, False, "({} of about {} L)"),
    (Source.METER, True, "(about {} of {} L)"), (Source.ESTIMATE, True, "(about {} of about {} L)")])
def test_what_the_budget_and_the_dose_are_short_of_has_each_its_mark(settings, flow, spent_estimated, says):
    """D-74: the same litres are "about" whether the zone waters or not; what is left goes by what was spent."""
    a = allowance(settings)
    t = tonight(settings, {"lawn": 0.0, "verge": 12.0}, used={"lawn": 0.6 * a, "verge": 0.4 * a - 800},
                flows={"lawn": Flow(25, flow), "verge": Flow(25, flow)})
    t = dataclasses.replace(t, money=dataclasses.replace(t.money, estimated_by=("flow",) if spent_estimated else ()))
    v = planner.decide(settings, t, {})[0]["verge"]
    assert v.why is Why.NO_BUDGET
    assert render(v.text).endswith(says.format(f"{v.left_l:.0f}", f"{v.litres:.0f}"))
    small = dataclasses.replace(v, why=Why.TOO_SMALL, part=allot.Given("verge", 0.0, 0, 0.0, 12.0, "dropped", 299.0))
    assert ("about 299 L" in render(small.text)) == (flow is Source.ESTIMATE)


def pacing(settings):
    return dataclasses.replace(settings, budget=dataclasses.replace(settings.budget, spread=Spread.PACING))


def test_backing_off_spaces_waterings(settings):
    # under pacing (D-39), most of the pool spent early: the zones must get drier before the next watering
    s = pacing(settings)
    v, _ = decide(s, {"lawn": 9.0, "verge": 0.0}, used={"lawn": allowance(s) - 5000})
    assert v["lawn"].why is Why.SPACED_OUT
    assert v["lawn"].pace.affordable == 1 and v["lawn"].threshold == 18
    assert "deficit 9 under the paced mark 18" in " ".join(s.text for s in v["lawn"].trace)
    v, _ = decide(s, {"lawn": 18.0, "verge": 0.0}, used={"lawn": allowance(s) - 5000})
    assert "deficit 18 reached the paced mark 18" in " ".join(s.text for s in v["lawn"].trace)


def test_pacing_does_nothing_under_the_nightly_limit(settings):
    """D-39: expected or calendar never pace; the nightly limit spreads the money instead."""
    v, _ = decide(settings, {"lawn": 9.0, "verge": 0.0}, used={"lawn": allowance(settings) - 5000})
    assert v["lawn"].why is Why.WATER and v["lawn"].threshold == 9


def test_yolo_waters_past_the_money(settings):
    a = allowance(settings)
    used = {"lawn": 0.6 * a, "verge": 0.4 * a}
    assert decide(settings, {"lawn": 9.0, "verge": 0}, used=used)[0]["lawn"].why is Why.NO_BUDGET
    assert decide(settings, {"lawn": 9.0, "verge": 0}, used=used, care=Care.YOLO)[0]["lawn"].why is Why.WATER


def test_the_first_zone_spends_from_the_same_allowance(settings):
    t = tonight(settings, {"lawn": 10.0, "verge": 10.0}, used={"lawn": 9000, "verge": 4000})
    v, _ = planner.decide(settings, t, {})
    owed = sum(x.litres for x in v.values() if x.owes)
    assert owed <= t.money.allowance_l + 1


def test_an_estimated_flow_waters_flagged(settings):
    flows = {"lawn": Flow(25, Source.ESTIMATE), "verge": None}
    v, _ = decide(settings, {"lawn": 9.0, "verge": 3.0}, flows=flows)
    assert v["lawn"].why is Why.WATER and v["lawn"].estimated
    assert render(report.verdict(settings, v["lawn"])) == "Lawn: water about 2700 L (9 mm)"


def test_each_verdict_says_what_held_the_zone_back(settings):
    v, _ = decide(settings, {"lawn": 9.0, "verge": 5.0})
    assert (v["lawn"].limit, v["verge"].limit) == ("deficit", "deficit")      # the dose follows it; not due
    v, _ = decide(settings, {"lawn": 22.0, "verge": 12.0}, care=Care.YOLO)
    assert v["lawn"].limit == "dose_max"
    a = allowance(settings)
    v, _ = decide(settings, {"lawn": 9.0, "verge": 0.0}, used={"lawn": a - 2000}, care=Care.NO_BRAKES)
    assert v["lawn"].why is Why.WATER and v["lawn"].litres == 2000 and v["lawn"].limit == "money"
    v, _ = decide(settings, {"lawn": 0.0, "verge": 12.0}, used={"lawn": 0.6 * a, "verge": 0.4 * a - 800})
    assert v["verge"].limit == "money"


def checks(v):
    return [(s.check, s.outcome) for s in v.trace]


ALL = ["paused", "skip_tonight", "deficit", "rain_known", "pace", "due", "last_night", "soil", "rain_forecast",
       "dose", "money", "spacing", "size", "flow", "if_watered"]


def test_every_check_is_shown_and_the_deciding_one_marked(settings):
    v, _ = decide(settings, {"lawn": 12.0, "verge": 3.0}, forecast_rain_mm=1.0)
    for zone in ("lawn", "verge"):
        assert [c for c, _ in checks(v[zone])] == ALL                       # never short-circuited
    verge = dict(checks(v["verge"]))
    assert verge["due"] == "decided" and verge["flow"] == "would_pass" and verge["if_watered"] == "would_info"
    due = next(s for s in v["verge"].trace if s.check == "due")
    assert due.text == ("decides: deficit 3 of 7: 4 to go, about 1.4 days at 2.9 a day "
                        "(the month's normal ET x kc)")
    would = next(s for s in v["verge"].trace if s.check == "if_watered")
    assert would.text.startswith("would be: water 1000 in 3 passes of 14 + 14 + 12, about 40 of night")
    v2, _ = decide(settings, {"lawn": 12.0, "verge": 5.35}, forecast_rain_mm=1.0)
    would = next(s for s in v2["verge"].trace if s.check == "if_watered")
    assert would.text.startswith("would be: water 1050 in 3 passes of 14 + 14 + 14, about 42 of night")
    assert "the last 20 is under a pass of 3 and is dropped" in would.text
    lawn = checks(v["lawn"])
    assert "decided" not in {o for _, o in lawn} and ("dose", "adjust") in lawn      # 12 mm clamped to 10
    assert all(s.text for s in v["lawn"].trace)                                       # each says it in words


def test_the_deciding_check_names_its_verdict_and_later_stops_are_would(settings):
    cases = {Why.PAUSED: dict(paused=frozenset({"lawn"})), Why.SKIPPED: dict(skip=frozenset({"lawn"})),
             Why.RAIN_UNKNOWN: dict(rain_known=False), Why.RAIN_FORECAST: dict(forecast_rain_mm=8.0),
             Why.NO_FLOW: dict(flows={}), Why.NO_BUDGET: dict(used={"lawn": 10**7})}
    for why, kw in cases.items():
        v, _ = decide(settings, {"lawn": 12.0, "verge": 0.0}, **kw)
        assert v["lawn"].why is why, why
        outs = [s.outcome for s in v["lawn"].trace]
        assert outs.count("decided") == 1 and "stop" not in outs and "pass" not in outs[outs.index("decided"):]
    v, _ = decide(settings, {"lawn": 12.0, "verge": 0.0}, paused=frozenset({"lawn"}), forecast_rain_mm=8.0)
    assert dict(checks(v["lawn"]))["rain_forecast"] == "would_stop"            # a second reason, still shown


def test_an_unknown_deficit_still_says_why_for_each_check(settings):
    v, _ = decide(settings, {"lawn": None, "verge": 0.0})
    assert [c for c, _ in checks(v["lawn"])] == ALL and v["lawn"].why is Why.NO_DEFICIT
    assert {s.text for s in v["lawn"].trace[4:]} == {"not checked: needs the deficit, which is unknown"}


def test_the_night_opens_with_objectives_the_limit_and_the_split(settings):
    t = tonight(settings, {"lawn": 12.0, "verge": 5.0}, forecast_rain_mm=1.0)
    v, _ = planner.decide(settings, t, {})
    objectives, limit, split, weather = planner.inputs(settings, t, v)
    assert objectives.inputs["cap"] == pytest.approx(t.money.cap, abs=0.1)
    assert objectives.inputs["zones"]["verge"] == {"due_mm": 7, "dose_min_mm": 5.0, "dose_max_mm": 10.0,
                                                   "area_m2": 200, "kc": 0.7, "weight": 1.0}
    assert limit.check == "limit" and limit.inputs["spread"] == "expected" and limit.inputs["limit_l"] > 0
    assert limit.inputs["limit_min"] == pytest.approx(limit.inputs["limit_l"] / 25, abs=1)    # minutes beside
    assert limit.text.startswith("even night, water ")
    assert split.inputs["enough"] and split.inputs["zones"]["lawn"]["litres_l"] == 3000
    assert "verge" not in split.inputs["zones"]
    assert weather.inputs["forecast_mm"] == 1.0


FULL, SOME = Force(Kind.FULL), Force(Kind.FULL, amount_mm=4.0)
SPENT = {"used": {"lawn": 60_000}}                                        # more than the month's money pays
OVER = "dose 10 (deficit 12 clamped to 5-10) on an area of 300: water 3000"


@pytest.mark.parametrize(("mm", "kw", "check", "said", "effect"), [
    (9, {}, "due", "passes: deficit 9 reached the due 9", ""),
    (9, {}, "dose", "dose 9 on an area of 300: water 2700", ""),
    (12, {}, "dose", OVER, "dose 10"),
    (12, {}, "size", "water 3000, set by dose_max", ""),
    (9, {"used": {"lawn": 40_000}}, "size", "would be: water 714, set by money (cut to the money left)",
     "cut to 714 by money"),
    (12, {"forecast_rain_mm": 3}, "rain_forecast", "passes: forecast 3: under half the deficit (6)", ""),
    (12, {"forecast_rain_mm": 6}, "rain_forecast", "decides: forecast 6: enough to wait for it", ""),
    (12, {"soil": {"lawn": 40}}, "soil", "passes: soil 40 under the wet mark 50", ""),
    (12, {"soil": {"lawn": 50}}, "soil", "decides: soil 50 at or over the wet mark 50", ""),
    (12, {}, "flow", "passes: flow 25 (measured)", ""),
    (12, {"flows": {"lawn": Flow(25, Source.ESTIMATE)}}, "flow", "passes: flow about 25", ""),
    (12, {"force": Force(Kind.FORCE)}, "short", "passes: deficit 12, minimum 5", ""),
    (12, {"force": Force(Kind.FORCE), "done_mm": {"lawn": 3}}, "short",
     "passes: deficit 12, minimum 5, 3 already tonight", ""),
    (12, {"force": FULL, "done_mm": {"lawn": 3}}, "short", "passes: deficit 12, 3 already tonight", ""),
    (12, {"force": SOME}, "short", "passes: amount 4", ""),
    (12, {"force": FULL}, "dose", "dose 10 (capped at 10) on an area of 300: water 3000", ""),
    (9, {"force": FULL}, "dose", "dose 9 on an area of 300: water 2700", ""),
    (9, {"force": FULL}, "size", "water 2700: 2700 from the month's money", ""),
    (9, {"force": FULL, **SPENT}, "size", "water 2700: 0 from the month's money, 2700 past it, booked as extra", ""),
])
def test_what_a_check_says_when(settings, mm, kw, check, said, effect):
    v, _ = decide(settings.with_zone("lawn", wet_mark=50), {"lawn": float(mm), "verge": 0.0}, **kw)
    (step,) = [s for s in v["lawn"].trace if s.check == check]
    assert (step.text, step.effect) == (said, effect)


def test_the_objectives_name_the_12_months_only_when_they_hold_the_month_down(settings):
    t = tonight(settings, {"lawn": 12.0, "verge": 5.0})
    held = dataclasses.replace(t, money=dataclasses.replace(t.money, limited_by="12_months"))
    for asked, named in ((t, False), (held, True)):
        text = planner.inputs(settings, asked, planner.decide(settings, asked, {})[0])[0].text
        assert "less 15 in 100" in text and ("held down by the 12-month cap" in text) is named


def test_a_forecast_that_cant_be_read_is_named_not_taken_for_none(settings):
    """F-224: a failed forecast call is 'forecast unavailable' in the trace, not 'no forecast'; no hold."""
    v, _ = decide(settings, {"lawn": 12.0, "verge": 3.0}, forecast_failed=True)
    (step,) = [s for s in v["lawn"].trace if s.check == "rain_forecast"]
    assert step.text == "passes: forecast unavailable (the weather service didn't answer): no hold"
    assert v["lawn"].why is Why.WATER
    v, _ = decide(settings, {"lawn": 12.0, "verge": 3.0})
    assert [s for s in v["lawn"].trace if s.check == "rain_forecast"][0].text == "passes: no forecast"


def test_inputs_on_their_fallback_get_a_step(settings):
    """F-224: the trace says which input and which fallback, after the weather; none in use, no step."""
    fallbacks = {"solar": "3 h of the last 24 from the month's normal", "forecast": "unavailable: no rain hold"}
    t = tonight(settings, {"lawn": 12.0, "verge": 6.0}, fallbacks=fallbacks)
    v, _ = planner.decide(settings, t, {})
    fallback = planner.inputs(settings, t, v)[-1]
    assert fallback.check == "fallback" and fallback.inputs == t.fallbacks
    assert fallback.text == "solar: 3 h of the last 24 from the month's normal; forecast: unavailable: no rain hold"
    assert planner.inputs(settings, tonight(settings, {"lawn": 1.0, "verge": 1.0}), v)[-1].check == "weather"


@pytest.mark.parametrize(("rest", "ago", "rests"), [
    (1, 1, True), (1, 2, False),                       # today: water, skip one, water
    (2, 1, True), (2, 2, True), (2, 3, False),
    (0, 1, False),                                     # off: a zone due every night waters every night
])
def test_rest_nights(settings, rest, ago, rests):
    """F-005 (D-37, D-44): after a watering, a zone rests `waits.rest_nights` nights."""
    s = dataclasses.replace(settings, waits=dataclasses.replace(settings.waits, rest_nights=rest))
    mem = {"lawn": ZoneMemory(last_watered=NIGHT - dt.timedelta(days=ago))}
    v, _ = decide(s, {"lawn": 12.0, "verge": 0.0}, mem)
    assert v["lawn"].why is (Why.WATERED_LAST_NIGHT if ago == 1 else Why.RESTING) if rests else Why.WATER


def test_a_zone_overrides_the_rest_nights(settings):
    """D-44, D-50: a zone's own number wins; a zone left empty follows the general one."""
    s = settings.with_zone("lawn", rest_nights=0)
    mem = {z: ZoneMemory(last_watered=NIGHT - dt.timedelta(days=1)) for z in ("lawn", "verge")}
    v, _ = decide(s, {"lawn": 12.0, "verge": 12.0}, mem)
    assert v["lawn"].why is Why.WATER and v["verge"].why is Why.WATERED_LAST_NIGHT
    assert s.zone_setting("lawn", "rest_nights") == 0 and s.zone_setting("verge", "rest_nights") == 1
