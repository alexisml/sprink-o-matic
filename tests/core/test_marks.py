"""The mark of an estimate, "about" (D-74): each figure has its own, a total when any part of it is."""
import dataclasses
import json
import re

import pytest
from sprink_o_matic.core import events, gone, messages, report, view, water
from sprink_o_matic.core import night as N
from sprink_o_matic.core import state as S
from sprink_o_matic.core.messages import Join, render
from sprink_o_matic.core.model import Mode, SupplyType
from sprink_o_matic.core.night import NightWindow, Phase

from tests.core.test_outside import END, MIN, NIGHT, START, TZ
from tests.core.test_view import ROOT

ES = json.loads((ROOT / "messages" / "es.json").read_text())
MARK = {"en": "about ", "es": "unos "}

# The litres and money with no mark before them, and why. A new sentence has the mark or says here why it hasn't.
A_SETTING = "a limit or a setting, as it was typed"
READ = "a sensor's reading"
ON_THE_PAGE = "the page puts it in with the figure (`about` in ui.ts), tested in the browser"
BY_ITS_WORDS = "its own words say so: 'about', 'estimate'"
NO_MARK = {
    "alert.night_max_reached": A_SETTING, "need.limit.night_max": A_SETTING, "panel.limit_plan_max": A_SETTING,
    "panel.warn.night_max_reached": A_SETTING, "panel.warn.night_max_under_doses": A_SETTING,
    "panel.warn.night_max_under_largest_dose": A_SETTING, "panel.warn.night_max_over_window": A_SETTING,
    "tank.ignored": READ, "alert.tank_held_low": READ, "alert.tank_ignored": READ, "alert.tank_ignored_flow": READ,
    "alert.tank_ignored_held": READ, "alert.tank_ignored_again": READ, "panel.warn.tank_held_low": READ,
    "panel.warn.tank_ignored": READ, "panel.warn.tank_ignored_flow": READ, "panel.warn.tank_ignored_held": READ,
    "panel.warn.tank_ignored_again": READ, "tank.fallback_over": READ,
    "settings.coverage.need": BY_ITS_WORDS, "panel.warn.coverage_short": BY_ITS_WORDS,
    "panel.confirm.tank_full": BY_ITS_WORDS}


def test_every_sentence_with_litres_has_the_mark_or_says_why_not():
    bare = {k for k, text in messages.EN.items() if not k.startswith("panel.page.")          # ON_THE_PAGE
            for before, _ in re.findall(r"(\{\w+\}|)\{(\w+)\} L\b(?!/)", text) if not before.endswith("estimated}")}
    assert bare == set(NO_MARK)
    marks = {k: sorted(re.findall(r"\{(\w*estimated)\}\{(\w+)\}", text)) for k, text in messages.EN.items()}
    assert {k: sorted(re.findall(r"\{(\w*estimated)\}\{(\w+)\}", ES[k])) for k in marks} == marks


def test_every_mark_is_none_in_a_message_kept_from_before_it():
    marks = {m for text in messages.EN.values() for m in re.findall(r"\{(\w*estimated)\}", text)}
    assert marks == set(messages.NO_MARKS)


def test_the_spent_budgets_notice_goes_by_the_months_money():
    for estimated in (True, False):
        said = render(gone.message(gone.Gone(spent=1200.0, estimated=estimated, cap=1300.0), {}))
        assert ("about $ 1 200 of $ 1 300" in said) == estimated and "$ 1 200 of" in said
    assert gone.Gone().estimated                                    # one kept from before the flag


def _strings(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)
    elif isinstance(x, str):
        yield x


def _litres(text, mark):
    """Each figure in litres that isn't 0: whose it is (the last zone named before it, or the night's) and if marked."""
    whose = ""
    for m in re.finditer(rf"(Lawn|Verge)|(In all|En total)|({mark})?\b([1-9]\d*) L\b", text):
        if m[1] or m[2]:
            whose = m[1] or ""
        elif not text[m.end():].startswith((" by someone", " que regó")):
            yield whose, bool(m[3])


@pytest.fixture
def mixed(settings):
    """The lawn's flow metered, the verge's estimated."""
    s = dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED),
                            waits=dataclasses.replace(settings.waits, soak_min=5))
    return s, dataclasses.replace(S.new(s, START), mode=Mode.DRY_RUN, deficits={"lawn": 9.0, "verge": 9.0}, learned={
        "lawn": water.Learned((water.Rate(30.0),))})


@pytest.mark.parametrize("theirs", [None, "lawn", "verge"])
@pytest.mark.parametrize("end", [END, START + 150 * MIN], ids=["whole", "short"])
@pytest.mark.parametrize("lang, table", [("en", None), ("es", ES)])
def test_a_metered_zone_and_an_estimated_one_keep_their_own_marks_all_night(mixed, theirs, end, lang, table):
    """Every sentence and page of a night, from its plan to its summary, with each figure's zone."""
    settings, state = mixed
    window, names = NightWindow(NIGHT, START, end), {z.key: z.name for z in settings.zones}
    plan = S.plan(state, settings, START, window, S.Outlook(), tz=TZ)
    said = [report.plan(settings, plan, off=False), *(
        Join((names[k], why), "joiner") for k, why in plan.summary.reasons.items())]
    pages = [view.everyday(settings, dataclasses.replace(state, plan=plan), START, view.Read())]
    figures = view.figures(settings, plan)
    state = S.begin_night(state, settings, NIGHT, end, S.Outlook(), window=window, tz=TZ)
    now = START
    while state.night.phase is not Phase.DONE and now <= end:
        if theirs and now == START + 20 * MIN:                      # the lawn's by its meter, the verge's by its flow
            state, acts = S.book_outside(state, settings, theirs, now, 10, night=NIGHT)
            said += [a.message for a in acts]
        available, filling = S.night_water(state, settings, now)
        night, acts = N.step(state.night, N.Snapshot(
            now=now, tank_available_l=available, tank_filling=filling, wind_mean_kmh=0.0, gust_kmh=0.0),
            settings, state.mode, water.flows(settings, state.learned))
        said += [a.message for a in acts if isinstance(a, N.Log)] + [
            e.message for e in events.night(state.night, night, acts, names)]
        state = S.apply_night(state, settings, night, acts, "dry_run")
        if (now - START) % (20 * MIN) == 10 * MIN:
            pages.append(view.everyday(settings, state, now, view.Read()))
        now += MIN
    pages.append(view.everyday(settings, state, now, view.Read()))
    assert state.night.phase is Phase.DONE
    summary = state.nights[-1]
    said.append(report.last_night(settings, summary))
    seen = {(whose, marked) for m in said for whose, marked in _litres(render(m, table), MARK[lang])}
    assert seen == {("Lawn", False), ("Verge", True)} | ({("", True)} if theirs else set())
    rows = [z for page in map(lambda p: view.render(p, table), pages)
            for part in (page["zones"], (page["last_night"] or {}).get("zones", ())) for z in part]
    for z in [*rows, *view.render(figures, table)["zones"]]:
        marks = {marked for text in _strings(z) for _, marked in _litres(text, MARK[lang])}
        assert marks <= {z["name"] == "Verge"}, z
    assert [z["estimated"] for z in figures["zones"]] == [False, True] and figures["estimated"]
    assert view.everyday(settings, state, now, view.Read())["last_night"]["estimated"]
    assert N.by_estimate(summary) and not N.by_estimate(summary, "lawn") and N.by_estimate(summary, "verge")


@pytest.mark.parametrize("silent", [True, False])
def test_a_nights_last_run_marks_it_though_its_summary_is_kept(mixed, silent):
    """Its valve closes, the night is over, and only then is the run booked: by its meter or, silent, by the flow."""
    settings, state = mixed
    passed = {"passes": (N.Pass("lawn", START, 10, 300.0),), "delivered_l": {"lawn": 300.0}}
    over = N.Summary(NIGHT, {}, {}, short_l={}, waits_min={}, stopped=None, dry_run=False, estimated=False, **passed)
    state = dataclasses.replace(state, nights=(over,), night=N.NightState(night=NIGHT, phase=Phase.DONE, **passed))
    state = S.book(state, settings, "lawn", START + 10 * MIN, 10, "auto", night=NIGHT,
                   measured=water.Measured(None if silent else 300.0))
    for night in (state.night, state.nights[-1]):
        assert N.by_estimate(night, "lawn") is N.by_estimate(night) is silent and not N.by_estimate(night, "verge")
