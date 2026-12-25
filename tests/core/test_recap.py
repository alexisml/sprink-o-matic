"""The month's summary (F-234): what is counted, when it is due, and what it says."""
import dataclasses
import datetime as dt
import json
import re
from pathlib import Path

import pytest
from sprink_o_matic.core import budget, codec, messages, need
from sprink_o_matic.core import fields as F
from sprink_o_matic.core import recap as R
from sprink_o_matic.core.budget import ClosedMonth, Run
from sprink_o_matic.core.events import STOP_ALERTS, Event
from sprink_o_matic.core.gone import Gone
from sprink_o_matic.core.model import SUMMARIES, Care, Mode
from sprink_o_matic.core.night import Stop

from tests.conftest import GENERIC
from tests.core import test_need as N

TZ = dt.timezone(dt.timedelta(hours=-3))
JAN, FEB = dt.date(2027, 1, 1), dt.date(2027, 2, 1)
NAMES = {"lawn": "Lawn", "verge": "Verge"}
CORE = Path(R.__file__).parent
ES = json.loads((CORE.parent / "messages" / "es.json").read_text())


def at(month: int, day: int, hour: int = 9, minute: int = 0) -> dt.datetime:
    return dt.datetime(2027, month, day, hour, minute, tzinfo=TZ)


def on(key: str) -> Event:
    return Event("alert_on", {"key": key})


# ---- the counts --------------------------------------------------------------------------------------

@pytest.mark.parametrize(("today", "reading_day", "month", "since"), [
    (dt.date(2027, 1, 1), 1, JAN, JAN),
    (dt.date(2027, 1, 20), 1, JAN, dt.date(2027, 1, 20)),               # installed inside the month
    (dt.date(2027, 1, 9), 10, dt.date(2026, 12, 10), dt.date(2027, 1, 9)),
])
def test_the_first_tally_begins_the_day_it_is_first_kept(today, reading_day, month, since):
    t = R.turn(R.Tallies(), today, reading_day)
    assert t == R.Tallies(R.Tally(month, since)) and R.turn(t, today, reading_day) is t


def test_the_counts_turn_with_the_billing_month():
    t = R.night(R.turn(R.Tallies(), JAN, 1), dt.date(2027, 1, 5), "cut", 1)
    assert R.turn(t, dt.date(2027, 1, 31), 1) is t
    turned = R.turn(t, FEB, 1)
    assert turned == R.Tallies(R.Tally(FEB, FEB), t.now)
    # two months away: the last one kept is the one told
    assert R.turn(turned, dt.date(2027, 4, 3), 1) == R.Tallies(R.Tally(dt.date(2027, 4, 1), dt.date(2027, 4, 1)),
                                                               turned.now)


@pytest.mark.parametrize(("stopped", "counted"), [
    (None, {}), ("window_closed", {}), ("no_time", {}), ("window_empty", {}),        # a normal end
    ("cut", {"cut": 1}), ("device_unreachable", {"device_unreachable": 1}),
])
def test_only_a_night_stopped_early_counts(stopped, counted):
    assert R.night(R.Tallies(R.Tally(JAN, JAN)), JAN, stopped, 1).now.stopped == counted


def test_a_night_counts_in_the_month_of_its_date():
    """One begun before midnight on January's last day is January's; a night of no month kept is nobody's."""
    t = R.Tallies(R.Tally(FEB, FEB), R.Tally(JAN, JAN))
    t = R.night(R.night(t, dt.date(2027, 1, 31), "cut", 1), dt.date(2027, 1, 31), "cut", 1)
    assert (t.ended.stopped, t.now.stopped) == ({"cut": 2}, {})
    assert R.night(t, dt.date(2026, 12, 31), "cut", 1) == t


def test_alerts_count_each_time_they_turn_on_but_a_stopped_nights_own():
    t = R.alert(R.Tallies(R.Tally(JAN, JAN)), [on("alert.probes_lost"), Event("alert_off", {"key": "alert.x"}),
                                               on("alert.probes_lost"), *map(on, STOP_ALERTS)])
    assert t.now.alerts == {"alert.probes_lost": 2}
    assert R.alert(R.Tallies(), [on("alert.probes_lost")]) == R.Tallies()


@pytest.mark.parametrize(("gone", "kept", "day"), [
    (Gone(), None, None), (Gone(JAN), None, None), (Gone(JAN, now=True), None, 20),        # its notices off
    (Gone(JAN, 1, dt.datetime(2027, 1, 18, 1, tzinfo=dt.UTC), now=True), None, 17),         # the local day
    (Gone(JAN, now=True), 12, 12),                                                          # the first day stays
    (Gone(dt.date(2026, 11, 1), now=True), None, None),                                    # a month not kept
])
def test_the_day_the_money_was_first_seen_gone(gone, kept, day):
    t = R.Tallies(R.Tally(JAN, JAN, gone_at=kept and dt.date(2027, 1, kept)))
    assert R.money_gone(t, gone, at(1, 20)).now.gone_at == (day and dt.date(2027, 1, day))


# ---- when ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("month", "reading_day", "middle"), [
    (JAN, 1, dt.date(2027, 1, 16)), (FEB, 1, dt.date(2027, 2, 15)), (dt.date(2027, 4, 1), 1, dt.date(2027, 4, 16)),
    (dt.date(2027, 1, 20), 20, dt.date(2027, 2, 4)),
])
def test_the_middle_day(month, reading_day, middle):
    assert R.middle(month, reading_day) == middle


@pytest.mark.parametrize(("now", "ended", "mid_used", "which"), [
    (at(1, 16, 8, 59), False, False, None), (at(1, 16), False, False, "mid"), (at(1, 16), False, True, None),
    (at(1, 19), False, False, "mid"),                                       # Home Assistant was off: when back
    (at(1, 1, 8, 59), True, False, None), (at(1, 1), True, False, "end"),
    (at(1, 20), True, False, "end"),                                        # both missed: the ended month's first
])
def test_due_once_at_nine_or_when_it_is_back(now, ended, mid_used, which):
    t = R.Tallies(R.Tally(JAN, JAN, mid_used=mid_used), R.Tally(dt.date(2026, 12, 1), JAN) if ended else None)
    assert R.due(t, now, 1) == which
    if which:
        assert R.due(R.used(t, which), now, 1) != which


def test_nothing_is_due_before_the_first_tally():
    assert R.due(R.Tallies(), at(1, 16), 1) is None


@pytest.mark.parametrize(("choice", "since", "mid", "end"), [
    ("off", 1, False, False), ("month_end", 1, False, True), ("mid_and_month_end", 1, True, True),
    ("mid_and_month_end", 16, True, True), ("mid_and_month_end", 17, False, True),      # begun past the middle
])
def test_what_the_setting_asks_for(choice, since, mid, end):
    t = R.Tallies(R.Tally(JAN, dt.date(2027, 1, since)))
    assert (R.wanted("mid", choice, t, 1), R.wanted("end", choice, t, 1)) == (mid, end)


def test_the_setting_by_default_and_refused(settings):
    assert settings.notices.summary == "month_end" and settings.notices.summary in SUMMARIES
    assert [p.path for p in F.check({**GENERIC, "notices": {"summary": "weekly"}})] == ["notices.summary"]


# ---- what it says --------------------------------------------------------------------------------------------

def run(day: int, zone: str = "lawn", litres: float = 500.0, source: str = "auto", month: int = 1, **kw) -> Run:
    return Run(dt.datetime(2027, month, day, 2, tzinfo=TZ), zone, litres / 25, litres, source, **kw)


def built(settings, *runs, which="end", tally=None, care=Care.NORMAL, closed=(), metered=None) -> R.Recap:
    tally = tally or R.Tally(JAN, JAN)
    t = R.Tallies(R.Tally(FEB, FEB), tally) if which == "end" else R.Tallies(tally)
    today = FEB if which == "end" else dt.date(2027, 1, 16)
    return R.build(settings, which, t, today, runs=runs, closed=closed, metered_m3=metered, care=care)


def said(r: R.Recap, table: dict[str, str] | None = None) -> str:
    return messages.render(R.message(r, NAMES), table)


def test_the_month_is_its_own_runs_by_zone(settings):
    """Two passes of one night are one night; by hand is told apart; other months', dry runs' and test runs' don't."""
    r = built(settings, run(3), run(3), run(9), run(9, "verge", 200), run(9, "verge", 300, "manual"),
              run(12, litres=900, source="dry_run"), run(1, month=2), Run(at(1, 20), "lawn", 1.0, None, "auto"))
    assert r.zones == (R.ZoneUse("lawn", 2, 1500.0), R.ZoneUse("verge", 1, 200.0)) and r.outside_l == 300
    assert not r.on_paper and (r.first, r.last) == (JAN, dt.date(2027, 1, 31))


@pytest.mark.parametrize("on_paper", [False, True])
def test_someone_elses_water_is_neither_ours_nor_paid(settings, on_paper):
    """F-213, D-66: told apart, in no zone's figure nor the cost; the bill's blocks still count it as the house's."""
    nights = (run(3), run(5, extra_l=200.0))
    kw = {"tally": R.Tally(JAN, JAN, pct=60, paper=nights)} if on_paper else {}
    ours, both = built(settings, *nights, **kw), built(settings, *nights, run(20, "verge", 700, "manual"), **kw)
    assert both.on_paper is on_paper and both.zones == ours.zones and both.outside_l == 700
    b = budget.month_use([*nights, run(20, "verge", 700, "manual")], JAN, FEB)
    assert both.spent == pytest.approx(budget.money(settings, dt.date(2027, 1, 31), b, [], care=Care.NORMAL).spent)
    assert both.extra == budget.extra([*nights, run(20, "verge", 700, "manual")], JAN, FEB, settings)[0]
    text = said(both)
    assert "Someone else watered 700 L, which isn't in these figures." in text and "Verge" not in text
    assert "Someone else" not in said(ours) and R.event(both, NAMES).data["outside_l"] == 700
    assert "Otro regó 700 L, que no están en estas cifras." in said(both, ES)


def test_what_is_estimated_is_marked_and_the_rest_is_not(settings):
    """D-74: each zone's litres, someone else's and the money, each by its own."""
    r = built(settings, run(3, estimated=True), run(9, "verge", 200), run(20, "verge", 700, "manual", estimated=True))
    assert "Lawn on 1 night, about 500 L" in said(r) and "Verge on 1 night, 200 L" in said(r)
    assert "Someone else watered about 700 L" in said(r) and "Cost: about $ " in said(r)
    assert "Costo: unos $ " in said(r, ES) and "unos 500 L" in said(r, ES)
    assert "about" not in said(built(settings, run(3), run(20, "verge", 700, "manual"), metered=9.0, which="mid"))


def test_a_month_only_someone_else_watered(settings):
    r = built(settings, run(20, "verge", 700, "manual"))
    assert not r.empty and not r.on_paper and r.zones == ()
    assert "Sprink-O-Matic watered no zone. Cost: $ 0 of" in said(r) and "Someone else watered 700 L" in said(r)
    paper = built(settings, run(3, source="dry_run"), run(20, "verge", 700, "manual"))      # not known: still on paper
    assert paper.on_paper and paper.spent is None and "Someone else watered 700 L" in said(paper)


PAPER = (run(3, source="sim"), run(9, "verge", 200, "sim"))


def test_a_dry_run_is_told_by_the_replay_its_coverage_comes_from(settings):
    """Not by its nights on paper, which water the same zones again and again; priced as real water is. A run by
    hand stays out, as it does of the coverage."""
    nights = [run(d, litres=900, source="dry_run") for d in range(1, 31)]
    real = built(settings, run(3), run(9, "verge", 200))
    paper = built(settings, *nights, run(20, source="manual", extra_l=200.0),
                  tally=R.Tally(JAN, JAN, pct=60, paper=PAPER))
    assert paper.on_paper and paper.extra == 0 and paper.zones == real.zones
    assert paper.spent == pytest.approx(real.spent) and real.spent > 0
    assert "On paper (dry run), it would have watered: Lawn on 1 night, 500 L; Verge on 1 night, 200 L." in said(paper)
    assert "It would have cost" in said(paper) and "Cost:" in said(real) and "About 60% of what" in said(paper)


@pytest.mark.parametrize(("which", "paper", "rate", "said_so"), [
    (R.END, PAPER, None, True), (R.MID, None, None, True), (R.MID, PAPER, 40, False), (R.END, None, None, False)])
def test_a_coverage_worked_out_without_the_tank_says_so(settings, which, paper, rate, said_so):
    """A Live month that ended had its real water, whatever the replay left out."""
    s = dataclasses.replace(settings, tank=dataclasses.replace(settings.tank, fill_lpm=rate))
    r = built(s, run(3), which=which, tally=R.Tally(JAN, JAN, pct=60, paper=paper))
    assert ("The tank isn't counted here" in said(r)) is said_so


def test_paper_water_never_went_through_the_meter(settings):
    kw = {"tally": R.Tally(JAN, JAN, pct=60, paper=PAPER)}
    closed = (ClosedMonth(JAN, 50.0, 0.0, 0.0, metered_m3=50.0),)
    assert built(settings, closed=closed, **kw).spent == pytest.approx(
        built(settings, run(3), run(9, "verge", 200), closed=(dataclasses.replace(closed[0], metered_m3=50.7),)).spent)


def test_a_month_switched_from_live_keeps_what_its_real_nights_cost_past_the_budget(settings):
    """The real nights before the switch are in the replay's list too (F-228), with their extra."""
    real = (run(3), run(5, extra_l=200.0))
    r = built(settings, *real, tally=R.Tally(JAN, JAN, pct=60, paper=(*real, run(9, source="sim"))))
    live = built(settings, *real, run(9))
    assert r.on_paper and (r.zones, r.spent, r.extra) == (live.zones, live.spent, live.extra) and r.extra > 0


def test_the_middle_leaves_out_the_paper_nights_to_come(settings):
    paper = (*PAPER, run(16, source="sim"), run(17, source="sim"),
             dataclasses.replace(run(16, source="sim"), when=at(1, 16, 23)))
    tally = R.Tally(JAN, JAN, pct=60, paper=paper)
    assert built(settings, which="mid", tally=tally).zones[0] == R.ZoneUse("lawn", 2, 1000.0)
    assert built(settings, tally=tally).zones[0].litres == 2000.0


def test_a_dry_run_that_could_not_be_replayed_gives_no_figures(settings):
    r = built(settings, run(3, source="dry_run"))
    assert r.on_paper and r.zones == () and r.spent is None and R.event(r, NAMES).data["spent"] is None
    assert "what Live would have watered isn't known" in said(r) and "cost" not in said(r).lower()
    off = built(settings, run(3, source="dry_run"), tally=R.Tally(JAN, JAN, pct=0))       # the coverage's was real
    assert not off.on_paper and "No zone was watered. Cost: $ 0 of" in said(off)


@pytest.mark.parametrize("summer", [1600, 800])
def test_the_summary_and_the_coverage_say_the_same(summer):
    s = N.made(budget={"summer": summer, "year": 50000})
    n = need.work_out(N.ask(s, mode=Mode.DRY_RUN))
    r = built(s, tally=R.Tally(JAN, JAN, pct=n.projected.pct, paper=n.paper))
    litres = {z.zone: z.litres for z in r.zones}
    assert {k: min(v, n.projected.need_l[k]) for k, v in litres.items()} == pytest.approx(n.projected.covered_l)
    assert 0 < r.spent <= r.cap + 0.01
    assert len({(x.zone, x.night) for x in n.paper}) == len(n.paper)
    assert need.work_out(N.ask(s)).paper is None                                       # Live: the booked runs


def test_the_ended_months_money_takes_its_own_meter_reading(settings):
    """Not February's, which is all `metered_m3` knows."""
    closed = (ClosedMonth(JAN, 60.0, 0.5, 0.0, metered_m3=60.0),)
    plain, metered = built(settings, run(3), metered=60.0), built(settings, run(3), closed=closed)
    assert metered.spent > plain.spent == built(settings, run(3)).spent


@pytest.mark.parametrize(("tally", "runs", "first"), [
    (R.Tally(JAN, JAN), (), 1), (R.Tally(JAN, dt.date(2027, 1, 20)), (), 20),
    (R.Tally(JAN, dt.date(2027, 1, 20)), (run(3),), 1),                 # updated inside the month: its runs are known
])
def test_a_partial_month_says_from_when(settings, tally, runs, first):
    assert built(settings, *runs, tally=tally).first == dt.date(2027, 1, first)


def test_a_quiet_month(settings):
    r = built(settings)
    assert r.empty and re.fullmatch(
        r"Irrigation from January 1 to January 31\. No zone was watered\. Cost: \$ 0 of \$ [\d ]+\. "
        r"Nothing unusual\.", said(r))


def test_a_full_month_says_everything(settings):
    tally = R.Tally(JAN, JAN, {"cut": 2, "device_unreachable": 1}, {"alert.station_gaps": 1}, 71,
                    gone_at=dt.date(2027, 1, 28))
    text = said(built(settings, run(3), run(5, extra_l=200.0), tally=tally))
    for part in ("Lawn on 2 nights, 1000 L.", "Forced waterings past the budget: ", "About 71% of what",
                 "ran out on January 28.", " (2); ", "Alerts: weather data missing."):
        assert part in text, (part, text)
    assert "Nothing unusual" not in text and "device_unreachable" not in text


def test_the_middle_speaks_of_a_month_under_way(settings):
    text = said(built(settings, run(3), which="mid", tally=R.Tally(JAN, JAN, pct=71)))
    assert text.startswith("Irrigation so far this month, from January 1 to January 16.")
    assert "on course to cover about 71%" in text


def test_yolo_has_no_budget_to_measure_against(settings):
    r = built(settings, run(3), care=Care.YOLO)
    assert r.cap is None and "with no money limit (YOLO)" in said(r)


@pytest.mark.parametrize(("care", "paper"), [(Care.NORMAL, False), (Care.YOLO, False), (Care.NORMAL, True)])
@pytest.mark.parametrize("table", [None, ES])
def test_a_lost_price_leaves_only_the_cost_unknown(settings, care, paper, table):
    """F-061: the waterings are told, a real month isn't taken for a dry run's, and the event is still plain data."""
    lost = dataclasses.replace(settings, tariff=dataclasses.replace(settings.tariff, fixed=None))
    runs = (run(3, extra_l=200.0),)
    r = built(lost, *(() if paper else runs), care=care,
              tally=R.Tally(JAN, JAN, pct=71, paper=runs if paper else None))
    text, data = said(r, table), json.loads(json.dumps(R.event(r, NAMES).data))
    assert r.on_paper is paper and "Lawn" in text and "71" in text and "$" not in text and "None" not in text
    assert messages.render(messages.Message("recap.cost_unknown"), table) in text
    assert (data["spent"], data["extra"], data["zones"]["lawn"]["litres"]) == (None, None, 500.0)


def test_an_unknown_extra_is_marked_beside_a_known_cost(settings):
    r = dataclasses.replace(built(settings, run(3)), extra=None)
    assert "Cost: about $ " in said(r) and "Forced waterings past the budget: $ ? more." in said(r)


def test_the_event_is_plain_data(settings):
    tally = R.Tally(JAN, JAN, {"cut": 1}, {"alert.probes_lost": 1}, 71, gone_at=dt.date(2027, 1, 28))
    e = R.event(built(settings, run(3), tally=tally), NAMES)
    data = json.loads(json.dumps(e.data))
    assert e.type == "summary" and data == {
        "period": "end", "start": "2027-01-01", "end": "2027-01-31", "on_paper": False,
        "zones": {"lawn": {"nights": 1, "litres": 500.0}}, "outside_l": 0.0, "spent": data["spent"],
        "cap": data["cap"], "extra": 0.0, "coverage_pct": 71, "budget_gone_on": "2027-01-28",
        "nights_stopped": {"cut": 1}, "alerts": {"alert.probes_lost": 1}}


def test_every_alert_has_its_short_name():
    """Every alert there is, by its message: a key built as it goes (the tank's sensor's) has one too."""
    alerts = {k for k in messages.EN if k.startswith("alert.")} - set(STOP_ALERTS) - {"alert.no_rain_input"}
    assert {"alert.tank_assumed", "alert.tank_held", "alert.probes_lost"} < alerts
    assert {f"recap.{a}" for a in alerts} == {k for k in messages.EN if k.startswith("recap.alert.")}
    assert R.unnamed(R.Tally(JAN, JAN, {str(x): 1 for x in Stop}, dict.fromkeys(alerts, 1))) == []


@pytest.mark.parametrize("table", [None, ES])
def test_an_alert_or_a_stop_without_a_name_is_said_by_its_key(settings, table):
    """One a newer release counted, before going back: it costs its name, not the summary."""
    tally = R.Tally(JAN, JAN, {"solar_flare": 1}, {"alert.moles_at_work": 2, "alert.tank_held": 1}, 71)
    text = said(built(settings, run(3), tally=tally), table)
    assert "solar flare." in text and "moles at work (2)" in text
    assert R.unnamed(tally) == ["solar_flare", "alert.moles_at_work"]


def test_spanish(settings):
    tally = R.Tally(JAN, JAN, {"cut": 1}, {"alert.station_gaps": 2}, 71)
    text = said(built(settings, run(3), tally=tally), ES)
    assert text.startswith("Riego del 1 de enero al 31 de enero. Regó: Lawn en 1 noche, 500 L.")
    assert "faltan datos del tiempo (2)." in text


def test_the_tallies_are_saved_and_loaded():
    ended = R.Tally(JAN, JAN, {"cut": 2}, {"alert.x": 1}, 71, PAPER, dt.date(2027, 1, 28), True)
    t = R.Tallies(R.Tally(FEB, FEB), ended)
    assert codec.load(R.Tallies, json.loads(json.dumps(codec.dump(t))), strict=False) == t
    assert dataclasses.replace(t, ended=None) != t
