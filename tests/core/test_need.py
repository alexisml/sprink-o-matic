"""Budget versus need (F-228): the need is the rules with money off, what the budget covers of it, and the
budgets that would meet it. The horizons' arithmetic runs on hand-made figures; a few short replays (a record
that begins late in the month) hold the parts together."""
import dataclasses
import datetime as dt
import math

import pytest
from sprink_o_matic.core import budget, messages, meter, need, sim, tariff, water
from sprink_o_matic.core import night as night_mod
from sprink_o_matic.core import state as S
from sprink_o_matic.core.budget import Run
from sprink_o_matic.core.model import Care, Mode, Settings

from tests.conftest import GENERIC

TZ = dt.timezone(dt.timedelta(hours=-3))
H = dt.timedelta(hours=1)
NOW = dt.datetime(2027, 1, 24, 12, 30, tzinfo=TZ)
SINCE = dt.date(2027, 1, 16)                            # the month's record begins late: short replays
RAIN = (100.0, 90.0, 60.0, 40.0, 30.0, 20.0, 20.0, 30.0, 50.0, 70.0, 80.0, 90.0)


def made(**over) -> Settings:
    """The made-up site; `over`: a group's fields, over the shared ones."""
    s = {**GENERIC, "tank": GENERIC["tank"] | {"float_band_l": 250, "fill_lpm": 40}}
    return Settings.from_dict({**s, **{k: {**s.get(k, {}), **v} for k, v in over.items()}})


def sun(d: dt.date) -> night_mod.Sun:
    return night_mod.Sun(dt.datetime.combine(d, dt.time(6, 30), TZ), dt.datetime.combine(d, dt.time(20), TZ))


def weather(first: dt.date = SINCE, now: dt.datetime = NOW, drop=()) -> tuple[S.Hour, ...]:
    start = dt.datetime.combine(first, dt.time(), TZ).astimezone(dt.UTC)
    n = int((now - start) / H)
    return tuple(S.Hour(start + i * H, t_c=28.0, rh_pct=45.0, wind_kmh=5.0, p_kpa=101.0, rain_mm=0.0,
                        solar_wm2=700.0 if 7 <= (start + i * H).astimezone(TZ).hour <= 18 else 0.0)
                 for i in range(n) if i not in drop)


BREEZE = lambda _t: sim.Minute(5.0, 5.0, False, 0.0)                                # noqa: E731


def ask(settings: Settings, *, dry: float = 9.0, runs=(), care=Care.NORMAL, mode=Mode.LIVE, **kw) -> need.Ask:
    zones = {z.key: dry for z in settings.zones}
    before = dt.datetime.combine(SINCE, dt.time(), TZ).astimezone(dt.UTC) - H
    st = dataclasses.replace(S.new(settings, NOW), mode=mode, care=care, runs=tuple(runs), deficits=zones,
                             last_hour=NOW.astimezone(dt.UTC).replace(minute=0) - H, month_start=dt.date(2027, 1, 1),
                             opened=S.MonthOpen(SINCE, zones, before))
    return need.Ask(settings, st, NOW, TZ, sun, **{"hours": weather()} | kw)


def run(day: int, zone: str, litres: float, source: str = "auto") -> Run:
    return Run(dt.datetime(2027, 1, day, 1, tzinfo=TZ), zone, litres / 25, litres, source)


# ---- covered against needed ---------------------------------------------------------------------------

@pytest.mark.parametrize(("needed", "given", "pct", "short_mm"), [
    ({"lawn": 3000, "verge": 1000}, {"lawn": 3000, "verge": 1000}, 100, (0, 0)),
    ({"lawn": 3000, "verge": 1000}, {"lawn": 1500, "verge": 1000}, 62, (5, 0)),       # 62.5: rounded down
    ({"lawn": 3000, "verge": 1000}, {"lawn": 9000, "verge": 0}, 75, (0, 5)),          # plenty doesn't hide a shortfall
    ({"lawn": 3000, "verge": 1000}, {"lawn": 2999, "verge": 1000}, 99, (1 / 300, 0)),    # never 100 with any short
    ({"lawn": 3000, "verge": 1000}, {}, 0, (10, 5)),
    ({}, {"lawn": 500}, 100, (0, 0)),                                                 # nothing needed
])
def test_coverage_is_covered_over_need_per_zone_and_in_all(settings, needed, given, pct, short_mm):
    c = need.cover(settings, needed, given, 10.0)
    assert c.pct == pct
    assert (c.shortfall_mm["lawn"], c.shortfall_mm["verge"]) == pytest.approx(short_mm)
    assert c.shortfall_cost == pytest.approx(
        tariff.added(10.0, c.covered / 1000, c.need - c.covered, settings.tariff))


# ---- a normal year, and the budgets ---------------------------------------------------------------------

@pytest.mark.parametrize(("over", "month", "window", "litres"), [
    ({}, 1, 400, 0.7 * 4.5 * 31 * 500),                                # kc x ET0 x days x area
    ({"budget": {"rain_normal": [40] * 12}}, 1, 400, (0.7 * 4.5 * 31 - 40) * 500),
    ({"budget": {"rain_normal": [900] * 12}}, 1, 400, 0),              # a wet month needs nothing
    ({"night": {"max_l": 1000}}, 1, 400, 1000 * 31),                   # the absolute maximum every night
    ({}, 1, None, 0.7 * 4.5 * 31 * 500),                               # no window that night: not capped by it
    ({"supply": {"type": "unlimited"}}, 1, 32.5, 1575 * 31 * 0.5),       # 63 min of water + the margin: half fits
], ids=["dry", "rain", "wet", "absolute maximum", "no window", "short window"])
def test_a_normal_month_is_at_most_what_can_be_delivered(over, month, window, litres):
    got = need.normal_month(made(**over), month, 31, window)
    assert sum(got.values()) == pytest.approx(litres)
    assert got["lawn"] == pytest.approx(got["verge"] * 1.5)


def _year(settings):
    return need.work_out(ask(settings, hours=None))            # no replay: the year and the budgets alone


def test_the_full_budget_is_the_tariff_cost_of_the_need_grossed_up_by_the_margin():
    s = made()
    n = _year(s)
    b, dearest = s.budget, {}
    total = 0.0
    for month in range(1, 13):
        days = (dt.date(2027 + month // 12, month % 12 + 1, 1) - dt.date(2027, month, 1)).days
        cost = tariff.added(b.expected_house_m3, 0.0, sum(need.normal_month(s, month, days, 383).values()), s.tariff)
        total += cost
        dearest[month in b.summer_months] = max(dearest.get(month in b.summer_months, 0), cost)
    assert n.full.summer == pytest.approx(dearest[True] / 0.85, abs=0.02)
    assert n.full.winter == pytest.approx(dearest[False] / 0.85, abs=0.02)
    assert n.full.year == pytest.approx(total / 0.85, abs=0.02)


@pytest.mark.parametrize("over", [{}, {"margin": 0.3}, {"rain_normal": RAIN}, {"reading_day": 20}])
def test_the_full_budget_typed_in_covers_the_year_and_the_good_one_its_part(over):
    s = made(budget=over)
    n = _year(s)
    assert n.year.pct < 100 or over.get("rain_normal")
    for c, least in ((n.full, 100), (n.good, 80)):
        typed = made(budget={**over, "summer": c.summer, "winter": c.winter, "year": c.year})
        got = _year(typed).year.pct
        assert got == 100 if least == 100 else 80 <= got < 100


def test_80_percent_of_the_need_is_priced_through_the_tariff_steps_not_scaled():
    n = _year(made())
    assert n.good.summer < 0.8 * n.full.summer                      # the dearest steps are the ones left out
    all_of_it = _year(made(budget={"good_pct": 100}))
    assert all_of_it.good == all_of_it.full


def test_a_normal_year_without_rain_normals_is_marked_an_upper_bound():
    dry, rainy = _year(made()), _year(made(budget={"rain_normal": RAIN}))
    assert dry.upper_bound and not rainy.upper_bound
    assert dry.year.need > rainy.year.need and dry.full.year > rainy.full.year


def test_the_yearly_ceiling_cuts_every_month_alike():
    n = _year(made(budget={"year": 5000}))
    assert n.year.pct < _year(made()).year.pct
    assert n.year.shortfall_mm["lawn"] == pytest.approx(n.year.shortfall_mm["verge"])


def test_the_yearly_ceiling_pays_for_water_less_its_margin():
    free = {"summer": 9000, "winter": 9000}
    kept = _year(made(budget={**free, "year": 5000, "margin": 0.3}))
    assert kept.year.covered == pytest.approx(_year(made(budget={**free, "year": 3500, "margin": 0})).year.covered,
                                              abs=30)
    assert kept.year.covered < 0.95 * _year(made(budget={**free, "year": 5000, "margin": 0})).year.covered


def test_a_year_all_summer_has_no_winter_budget():
    n = _year(made(budget={"summer_months": list(range(1, 13))}))
    assert n.full.winter is None and n.full.season(True) == n.full.summer


# ---- the month ------------------------------------------------------------------------------------------

def test_need_is_the_rules_with_money_off():
    """The care, the budget and what was booked move what is covered, never the need."""
    rich = need.work_out(ask(made(), runs=[run(20, "lawn", 3000)]))
    poor = need.work_out(ask(made(budget={"summer": 200}), care=Care.STRICT))
    yolo = need.work_out(ask(made(budget={"summer": 200}), care=Care.YOLO))
    assert rich.projected.need_l == poor.projected.need_l == yolo.projected.need_l
    assert rich.so_far.covered_l == {"lawn": 3000, "verge": 0} and poor.so_far.covered == 0
    assert poor.projected.covered < rich.projected.covered
    assert yolo.projected.covered > poor.projected.covered       # No limit: the days left are covered
    assert rich.since == SINCE and 0 < rich.so_far.need < rich.projected.need
    assert sum(d.need_l for d in rich.days) == pytest.approx(rich.projected.need, abs=1)


@pytest.mark.parametrize(("runs", "covered"), [
    ([run(20, "lawn", 3000), run(21, "verge", 2000, "manual")], {"lawn": 3000, "verge": 0}),     # not theirs
    ([run(16, "lawn", 3000)], {"lawn": 3000, "verge": 0}),                          # the record's first day
    ([run(20, "lawn", 3000, "dry_run"), run(21, "verge", 2000)], {"lawn": 0, "verge": 2000}),
    ([run(15, "lawn", 3000)], {"lawn": 0, "verge": 0}),                             # before the month's record
], ids=["real", "first day", "real beside paper", "before"])
def test_what_was_booked_counts_from_the_records_first_day(runs, covered):
    n = need.work_out(ask(made(), runs=runs))
    assert n.so_far.covered_l == covered and not n.on_paper


@pytest.mark.parametrize(("summer", "pct"), [(3000, [100]), (1600, range(50, 95)), (800, range(30, 60))])
def test_a_dry_run_shows_what_live_would_have_covered(summer, pct):
    """12 nights of the same weather, on paper and in Live. On paper the zones never get wetter, so the same ones
    water every night: added up, those litres would pass the need, whatever the budget (100% covered)."""
    s = made(budget={"summer": summer, "year": 50000})
    now = dt.datetime(2027, 1, 28, tzinfo=TZ)
    a = ask(s, hours=weather(now=now))
    opened = dataclasses.replace(sim.start(s, SINCE, TZ), deficits=a.state.opened.deficits,
                                 last_hour=a.state.opened.last_hour, month_start=dt.date(2027, 1, 1),
                                 opened=a.state.opened)
    inputs = sim.Inputs(a.hours, a.minute, sim.no_forecast, sun, raining_set=False)

    def after(mode: Mode, accounting: sim.Accounting, *more: Run) -> tuple[need.Need, S.State]:
        st = sim.run(s, inputs, first=SINCE, days=12, tz=TZ, state=opened, accounting=accounting, traces=False).state
        st = dataclasses.replace(st, mode=mode, runs=st.runs + more)
        return need.work_out(dataclasses.replace(a, state=st, now=now), spare=lambda: False), st

    live, _ = after(Mode.LIVE, sim.Accounting.AS_IF_WATERED)
    paper, st = after(Mode.DRY_RUN, sim.Accounting.DRY_RUN)
    assert len({r.night for r in st.runs}) >= 10 and not any(r.real for r in st.runs)
    assert sum(r.litres for r in st.runs) > live.so_far.need >= live.so_far.covered         # the trap
    assert paper.on_paper and not live.on_paper
    assert live.projected.pct in pct
    assert summer < 3000 or live.projected.covered > live.so_far.covered                  # nights to come too
    for got, want in ((paper.so_far, live.so_far), (paper.projected, live.projected)):
        assert got.need_l == pytest.approx(want.need_l)
        assert got.covered_l == pytest.approx(want.covered_l, rel=0.02)
        assert abs(got.pct - want.pct) <= 1
    by_hand, _ = after(Mode.DRY_RUN, sim.Accounting.DRY_RUN, run(27, "lawn", 2000, "manual"))      # D-66
    assert by_hand.projected.need_l["lawn"] < paper.projected.need_l["lawn"] - 1000
    assert by_hand.so_far.covered_l["verge"] == pytest.approx(paper.so_far.covered_l["verge"], rel=0.05)


# ---- what someone else waters (D-66) --------------------------------------------------------------------

def test_what_someone_else_waters_lowers_the_need_and_is_no_water_of_ours():
    s, theirs = made(budget=AMPLE), run(21, "lawn", 3000, "manual")
    alone, n = need.work_out(ask(s)), need.work_out(ask(s, runs=[theirs]))
    assert alone.so_far.need_l["lawn"] - n.so_far.need_l["lawn"] == pytest.approx(3000, rel=0.1)
    assert n.so_far.need_l["verge"] == pytest.approx(alone.so_far.need_l["verge"], rel=0.02)
    assert n.projected.need_l["lawn"] < alone.projected.need_l["lawn"]
    assert n.so_far.covered == 0 and not any(d.covered_l for d in n.days if d.day < NOW.date())


@pytest.mark.parametrize("mode", [Mode.LIVE, Mode.DRY_RUN])
def test_their_run_under_way_when_the_record_began_is_booked_once(monkeypatch, mode):
    """The dryness kept with the record is of before it ended, so the replays still owe it."""
    given = []
    real = sim.run
    monkeypatch.setattr(sim, "run", lambda *a, **k: given.append(k) or real(*a, **k))
    began = dt.datetime.combine(SINCE, dt.time(), TZ)
    over, across = (Run(began - dt.timedelta(minutes=m), "lawn", 30, 1000, "manual") for m in (30, 10))
    need.work_out(ask(made(budget=AMPLE), mode=mode, runs=[over, across]))
    assert (given[0]["outside"], given[0]["state"].runs) == ((across,), (over,))


@pytest.mark.parametrize("mode", [Mode.LIVE, Mode.DRY_RUN])
def test_a_month_someone_else_waters_whole_names_no_budget(mode):
    """No money of ours at all, and nothing is short: they were due, and now they are fine (the owner)."""
    s = made(budget={"summer": 0, "winter": 0})
    assert need.work_out(ask(s, mode=mode)).limited_by[0] == "budget"
    late = dt.datetime(2027, 1, 31, 22, tzinfo=TZ)
    a = ask(s, mode=mode, hours=weather(now=late), dry=0.0, runs=[
        run(d, z.key, 20 * z.area_m2, "manual") for d in range(17, 32, 2) for z in s.zones])
    n = need.work_out(dataclasses.replace(a, now=late, state=dataclasses.replace(
        a.state, deficits={"lawn": 0.0, "verge": 0.0}, last_hour=late.astimezone(dt.UTC) - H)))
    assert (n.projected.pct, n.projected.covered, n.limited_by) == (100, 0, ())


@pytest.mark.parametrize("mode", [Mode.LIVE, Mode.DRY_RUN])
def test_their_water_is_the_houses_once_and_costs_the_month_nothing(monkeypatch, mode):
    seen = []
    real = need._gains
    monkeypatch.setattr(need, "_gains", lambda *a: seen.append((a[0].budget.expected_house_m3, a[5])) or real(*a))
    s = made(budget={"summer": 800})
    need.work_out(ask(s, mode=mode, runs=[run(20, "lawn", 4000, "manual"), run(14, "lawn", 1000, "manual")]))
    (expected, m), = seen
    assert expected == s.budget.expected_house_m3
    assert (m.house_m3, m.outside_m3) == pytest.approx((expected + 5, 5))
    assert m.spent <= 800


def test_their_run_in_a_lost_night_is_credited_once(monkeypatch):
    """The night is given back to the replays with our runs alone; theirs comes at its own time."""
    given = []
    real = sim.run
    monkeypatch.setattr(sim, "run", lambda *a, **k: given.append((k.get("given"), k.get("outside"))) or real(*a, **k))
    ours, theirs = run(20, "lawn", 1000), run(20, "verge", 2000, "manual")
    need.work_out(ask(made(budget=AMPLE), runs=[ours, theirs]))
    lost = [g for g, _ in given if g]
    assert lost and all(g[ours.watering_night] == (ours,) for g in lost)
    assert [o for g, o in given if g or o] and all(o == (theirs,) for g, o in given if g)


@pytest.mark.parametrize("source", ["auto", "manual"])
def test_a_run_on_a_zone_no_longer_set_up_stops_nothing(source):
    n = need.work_out(ask(made(budget=AMPLE), runs=[run(20, "gone", 2000, source)]))
    assert n.problem is None and n.projected.pct is not None


def test_an_update_inside_the_month_begins_its_record_that_moment():
    """A state saved before the record was kept: the hours of that day are in its dryness, none is missing, and
    this morning's watering isn't set against a need that no longer has it."""
    a = ask(made(), runs=[run(24, "lawn", 3000)])
    n = need.work_out(dataclasses.replace(a, state=dataclasses.replace(a.state, opened=None), hours=()))
    assert (n.problem, n.missing_hours, n.since) == (None, 0, NOW.date())
    assert n.so_far.need == n.so_far.covered == 0 < n.projected.covered
    assert need.statement(made(), n) is not None


def test_the_money_the_house_a_pause_and_the_measured_flow_count():
    """What the days left read of the state."""
    a = ask(made())

    def got(settings=a.settings, **kept) -> need.Need:
        return need.work_out(dataclasses.replace(a, settings=settings, state=dataclasses.replace(a.state, **kept)),
                             spare=lambda: False)
    spent = budget.ClosedMonth(dt.date(2026, 12, 1), 200, 190, 14500.0)          # the 12 months' money, almost gone
    for mode in (Mode.LIVE, Mode.DRY_RUN):
        assert got(mode=mode, closed=(spent,)).projected.covered < got(mode=mode).projected.covered
    tight = made(budget={"summer": 800})
    big_house = {meter.SUPPLY: meter.Meter(meter.Counter("sensor.supply", 60000.0, 0.0))}
    plain, house = got(tight), got(tight, meters=big_house)
    assert house.projected.covered < plain.projected.covered and house.projected.need == plain.projected.need
    paused = got(paused={"verge": None})
    assert paused.projected.need_l["verge"] == 0 < paused.projected.need_l["lawn"]
    short = made(window={"end": {"at": "00:45"}}, supply={"type": "unlimited"})
    rate = water.Rate(50.0)
    fast = {k: water.Learned((rate,) * water.WINDOW) for k in ("lawn", "verge")}
    assert got(short, learned=fast).projected.need > 1.5 * got(short).projected.need


def test_the_projected_month_uses_normals_and_the_forecast_for_the_days_left():
    edge = NOW.astimezone(dt.UTC).replace(minute=0)
    a = ask(made(budget={"rain_normal": RAIN}), forecast=((edge + H, 6.0, None), (edge + 2 * H, 4.0, 50.0)))
    rows = need._to_come(a, dt.datetime(2027, 2, 1, tzinfo=TZ).astimezone(dt.UTC))
    normal = 100 / 31 / 24
    assert [r.rain_mm for r in rows[:4]] == pytest.approx([normal, 6.0, 2.0, normal])
    assert rows[0].start == edge and rows[-1].start.astimezone(TZ) == dt.datetime(2027, 1, 31, 23, tzinfo=TZ)
    assert all(r.t_c is None for r in rows)                                       # the month's normal ET0
    dry = ask(made())
    wet = dataclasses.replace(dry, forecast=((edge + H, 80.0, None),))
    assert need.work_out(wet).projected.need < need.work_out(dry).projected.need


@pytest.mark.parametrize(("hours", "problem"), [
    (weather(), None),
    (weather(drop=range(20, 60)), None),                                         # 40 of 204 hours: just under 20%
    (weather(drop=range(20, 61)), "missing_hours"),
    (weather(drop=range(20, 50)), None),                                         # 30 of 204 hours: filled
    (weather(drop=range(20, 80)), "missing_hours"),
    ((), "missing_hours"),
    (None, "no_rain_history"),
], ids=["all", "under a fifth", "over a fifth", "a few gaps", "too many", "none", "no gauge"])
def test_too_many_missing_hours_make_coverage_unknown(hours, problem):
    n = need.work_out(ask(made(), hours=hours))
    assert n.problem == problem and (n.projected is None) is (problem is not None)
    assert n.full.summer > 0                                                    # the budgets don't need the past
    assert (need.statement(made(), n) is None) is (problem is not None)


@pytest.mark.parametrize(("over", "cause"), [
    ({"tank": {"fill_lpm": 2, "capacity_l": 2500}}, "tank"),
    ({"tank": {"fill_lpm": 1, "capacity_l": 2500, "float_band_l": None}}, "tank"),       # a rate alone, too slow
    ({"night": {"max_l": 1200}}, "night_max"),
    ({"window": {"end": {"at": "00:45"}}}, "window"),
])
def test_the_window_and_the_tank_limit_the_need(over, cause):
    free, held = need.work_out(ask(made(), dry=15.0)), need.work_out(ask(made(**over), dry=15.0))
    assert held.projected.need < free.projected.need
    assert not set(free.limited_by) & set(need.CAUSES) and set(held.limited_by) & set(need.CAUSES) == {cause}
    assert next(x.litres for x in held.limits if x.key == cause) > 0
    assert [w.key for w in need.warnings(held)] == [f"need_{cause}"]


@pytest.mark.parametrize("held", [made(waits={"wind_mean_kmh": 4}), made().with_zone("lawn", wind_mean_kmh=4)])
def test_nights_held_by_a_wind_limit_blame_the_wind_not_the_window(held):
    """F-035: the general limit, or one zone's own while the other gets its water. A month on paper: its nights all
    ran, in the wind; the days to come are read as calm."""
    free, n = (need.work_out(ask(s, dry=15.0, minute=BREEZE, mode=Mode.DRY_RUN)) for s in (made(), held))
    assert not set(free.limited_by) & set(need.CAUSES)
    assert set(n.limited_by) & set(need.CAUSES) == {"wind"} and [w.key for w in need.warnings(n)] == ["need_wind"]
    assert next(x.litres for x in n.limits if x.key == "wind") > 0           # lifted: the zone's own limits too
    assert "is the wind" in messages.render(need.hint(made(), dataclasses.replace(
        n, limits=(need.Limit("wind", 1.0),), problem=None)), None)


def _night(day: int, *, given=0.0, short=0.0, stopped=None, waits=None, reached=False, dry=5.0) -> sim.Day:
    on = SINCE + dt.timedelta(days=day)
    return sim.Day(on, {"lawn": dry, "verge": 0.0}, frozenset(), {}, 0.0, night_mod.Summary(
        on, {}, {}, {"lawn": given} if given else {}, {"lawn": short} if short else {}, waits or {}, stopped, True,
        False, limit={"reached_max": reached, "parts": {"lawn": {}}}))


SHORT = {"given": 500, "short": 500, "stopped": "window_closed", "dry": 14.0}
FULL = {"given": 1000}


@pytest.mark.parametrize(("nights", "found"), [
    ([SHORT] * 3, ("window",)),
    ([SHORT] * 2, ()),                                                           # too few to say
    ([SHORT] * 3 + [FULL] * 3, ()),                                              # half isn't most
    ([SHORT] * 4 + [FULL] * 3, ("window",)),
    ([SHORT] * 4 + [{}] * 9, ()),                                                # caught up since: dry 5 on average
    ([SHORT | {"dry": 5.0}] * 5, ()),                                            # the next night catches up
    ([SHORT | {"stopped": "valve_stuck"}] * 5, ()),                              # a fault isn't the settings
    ([SHORT | {"waits": {"tank": 100, "wind": 40, "soak": 300}}] * 3, ("tank",)),
    ([SHORT | {"waits": {"tank": 30, "wind": 100}}] * 3, ("wind",)),
    ([SHORT | {"waits": {"tank": 50, "wind": 50}}] * 3, ("tank",)),              # half of the waiting is enough
    ([SHORT | {"waits": {"tank": 50, "wind": 51}}] * 3, ("wind",)),
    ([SHORT | {"waits": {"rain": 60, "wind": 50}}] * 3, ("window",)),            # the rain's waits are the window's
    ([SHORT | {"waits": {"wind": 91}, "short": 4575}] * 3, ("window",)),         # the wind by the tank's rule
    ([SHORT | {"waits": {"wind": 92}, "short": 4575}] * 3, ("wind",)),
    ([SHORT | {"waits": {"tank": 3}, "short": 4575}] * 3, ("window",)),          # 3 minutes of 183 missing
    ([SHORT | {"waits": {"tank": 91}, "short": 4575}] * 3, ("window",)),         # just under half of them
    ([SHORT | {"waits": {"tank": 92}, "short": 4575}] * 3, ("tank",)),
    ([SHORT | {"reached": True, "short": 0}] * 3, ("night_max",)),
    ([SHORT] * 3 + [SHORT | {"waits": {"tank": 100}}] * 3, ("window", "tank")),
    ([SHORT] * 2 + [SHORT | {"waits": {"tank": 100}}], ("window", "tank")),      # a third of the short nights
    ([SHORT] * 3 + [SHORT | {"waits": {"tank": 100}}], ("window",)),             # a quarter
    ([SHORT] * 20 + [FULL] * 14, ()),                                            # only the last 14 nights
    ([], ()),
])
def test_what_keeps_full_coverage_out_of_reach_is_named(settings, nights, found):
    assert need.causes(settings, [_night(i, **n) for i, n in enumerate(nights)],
                       water.flows(settings, {})).keys() == set(found)


# ---- in words ---------------------------------------------------------------------------------------------

BY_DESIGN = ("By design, this month's budget covers about 70% of what the zones need. Meeting all of it would take "
             "about $ 3 668 a month, and 80% about $ 2 463.")
ON_COURSE = "This month is on course to cover about 70% of what the zones need."


@pytest.mark.parametrize(("pct", "over", "keys", "said", "why"), [
    (70, {}, ("budget",), BY_DESIGN, "is this month's budget, $ 3 000: your setting, in Configure → Budget."),
    (70, {"summer": 5000}, ("budget",), ON_COURSE, "is this month's budget, $ 5 000: your setting"),
    (70, {}, ("year",), ON_COURSE, "is the limit for 12 months, $ 15 000: "),
    (70, {}, ("care",), ON_COURSE, "is the budget care, Conservative: "),
    (70, {}, ("lost_nights", "budget"), ON_COURSE, "or stopped. Less so: this month's budget."),
    (70, {}, ("budget", "window", "tank"), BY_DESIGN, "Configure → Budget. Less so: the window, the tank."),
    (70, {}, ("night_max",), ON_COURSE, "is the absolute maximum per night, 6000 L, whatever the budget: your setting"),
    (100, {}, (), "This month's budget covers what the zones need.", None),
    (100, {}, ("window",), "This month's budget covers all the water that can be delivered, less than the zones need.",
     "is the window: it closes before the watering is done, whatever the budget."),
])
def test_the_statement_and_its_hint_name_the_limit(pct, over, keys, said, why):
    s = made(budget=over)
    n = dataclasses.replace(_year(made()), projected=need.cover(s, {"lawn": 100}, {"lawn": pct}, 10.0), problem=None,
                            limits=tuple(need.Limit(k, 9.0 - i) for i, k in enumerate(keys)), care=Care.STRICT)
    assert messages.render(need.statement(s, n), None) == said
    assert (h := need.hint(s, n)) is why is None or why in messages.render(h, None)
    assert [w.key for w in need.warnings(n)] == [f"need_{k}" for k in need.CAUSES if k in keys]


def test_an_unknown_month_has_a_hint_and_no_statement():
    s = made()
    for hours, why in ((None, "without a rain gauge"), ((), "204 hours of this month's weather are missing")):
        n = need.work_out(ask(s, hours=hours))
        assert need.statement(s, n) is None and n.limited_by == ("missing_data",)
        assert why in messages.render(need.hint(s, n), None) and need.warnings(n) == []


@pytest.mark.parametrize(("settled", "said"), [
    ((), ["need_window", "need_tank"]), (("window",), ["need_tank"]), (("window", "tank"), []),
])
def test_the_nightly_warning_is_quiet_for_a_cause_the_settings_one_stands_for(settled, said):
    n = dataclasses.replace(_year(made()), limits=(need.Limit("tank", 2.0), need.Limit("window", 1.0)))
    assert [w.key for w in need.warnings(n, settled)] == said


# ---- what cuts the month, ranked ------------------------------------------------------------------------

def _money(left: float, by: str = "month") -> budget.Money:
    return budget.Money(dt.date(2027, 1, 1), 1, 3000, 2550, 10, ("house",), 0, 0, 0, 0, by, left)


@pytest.mark.parametrize(("short", "money", "others", "gains", "found"), [
    (0, _money(5000), (), {}, []),
    (1000, _money(0), (), {"budget": 900}, [("budget", 900)]),
    (1000, _money(400), (), {"lost_nights": 300, "budget": 700}, [("budget", 700), ("lost_nights", 300)]),
    (1000, _money(0), (), {"budget": 500, "lost_nights": 500}, [("budget", 500), ("lost_nights", 500)]),   # equal
    (1000, _money(0), (), {"budget": 1200}, [("budget", 1000)]),                       # at most the shortfall
    (5000, _money(0), (), {"budget": 5000, "care": 99, "lost_nights": 100}, [("budget", 5000), ("lost_nights", 100)]),
    (99, _money(0), (), {}, []),                                                       # under 1% of the need
    # nothing gives enough back alone, or nothing was measured: the money, if gone, else the nights
    (1000, _money(0), (), {"budget": 0, "lost_nights": 50}, [("budget", 1000)]),
    (1000, _money(0, "12_months"), (), None, [("year", 1000)]),
    (1000, _money(500), (), None, [("budget", 500)]), (1000, _money(501), (), None, [("short_nights", 501)]),
    (1000, _money(9000), (), {"care": 0}, [("short_nights", 1000)]),                    # the care held nothing back
    (1000, _money(math.inf, "yolo"), (), {}, [("short_nights", 1000)]),
    # the window, the tank and the absolute maximum: always named, on top of the shortfall
    (0, _money(5000), ("window",), {"window": 3000}, [("window", 3000)]),
    (1000, _money(0), ("window",), {"budget": 1000, "window": 0}, [("budget", 1000), ("window", 0)]),
    (1000, _money(0), ("tank", "window"), None, [("budget", 1000), ("window", 0), ("tank", 0)]),
])
def test_the_limits_are_ranked_by_what_lifting_each_gives_back(short, money, others, gains, found):
    got = need.limits(10_000, short, money, others, gains)
    assert [(x.key, x.litres) for x in got] == found
    late = need.limits(10_000, short, money, others, gains, lost=True)      # lost nights take it only when unmeasured
    assert [x.key for x in late] == ["lost_nights" if gains is None and k == "short_nights" else k for k, _ in found]


@pytest.mark.parametrize(("care", "short", "money", "lost", "others", "keys"), [
    (Care.NORMAL, 99, _money(0), {1: ()}, (), set()),                                  # nothing to speak of is short
    (Care.NORMAL, 1000, _money(0), {}, (), {"budget"}),
    (Care.NORMAL, 1000, _money(0, "12_months"), {}, (), {"year"}),
    (Care.NORMAL, 1000, _money(5000), {}, (), {"care"}),                               # money left: not the budget
    (Care.NO_BRAKES, 1000, _money(5000), {}, (), set()),
    (Care.NORMAL, 1000, _money(400), {1: ()}, ("window",), {"budget", "care", "lost_nights", "window"}),
    (Care.NORMAL, 0, _money(5000), {}, need.CAUSES, set(need.CAUSES)),
])
def test_only_a_limit_that_can_matter_is_replayed_without(settings, care, short, money, lost, others, keys):
    seen = []

    def water_l(care_, s, given) -> float:
        seen.append((care_, s, given))
        return 100.0 if len(seen) == 1 else 90.0 + 10 * len(seen)
    gains = need._gains(settings, care, 10_000, short, 10_000 - short, money, lost, others, water_l)
    assert set(gains) == keys and len(seen) == len(keys) + bool(keys)
    assert all(v >= 0 for v in gains.values())
    for (care_, s, given), key in zip(seen[1:], gains, strict=True):                   # one thing lifted at a time
        assert (care_ != care, s != settings, given != lost) == (
            key == "care", key not in ("care", "lost_nights"), key == "lost_nights")


def _ran(day: int, **kw) -> night_mod.Summary:
    """The Live night of January `day`."""
    return dataclasses.replace(_night(0).night, night=dt.date(2027, 1, day), dry_run=False, stopped=None, **kw)


@pytest.mark.parametrize(("stopped", "lost"), [
    (None, []), ("no_time", []), ("cut", [20, 21]), ("force_gave_up", [20, 21])])
def test_the_night_a_forced_now_used_up_is_lost_only_if_that_one_was(stopped, lost):
    forced = dataclasses.replace(_ran(20, took=dt.date(2027, 1, 21)), stopped=stopped)
    a = ask(made())
    a = dataclasses.replace(a, state=dataclasses.replace(a.state, nights=(forced, _ran(22))))
    days = need._lost(a, dt.datetime(2027, 1, 20, tzinfo=TZ), dt.datetime(2027, 1, 23, tzinfo=TZ))
    assert [d.day for d in days] == lost


def lived(settings, off=(), *, given=None, care=Care.NORMAL, mode=Mode.LIVE, days=8, dry=9.0) -> need.Ask:
    """The record's first `days` nights in Live, as the rules water them, but those of January in `off`."""
    now = dt.datetime.combine(SINCE, dt.time(), TZ) + dt.timedelta(days=days)
    a = ask(settings, dry=dry, care=care, hours=weather(now=now))
    o = a.state.opened
    st = dataclasses.replace(sim.start(settings, SINCE, TZ, care), deficits=o.deficits, opened=o,
                             last_hour=o.last_hour, month_start=dt.date(2027, 1, 1))
    st = sim.run(settings, sim.Inputs(a.hours, a.minute, sim.no_forecast, sun, raining_set=False), first=SINCE,
                 days=days, tz=TZ, state=st, traces=False,
                 given={dt.date(2027, 1, d): () for d in off} | (given or {})).state
    st = dataclasses.replace(st, mode=mode, nights=tuple(dataclasses.replace(n, dry_run=False) for n in st.nights))
    return dataclasses.replace(a, state=st, now=now)


AMPLE = {"summer": 9000, "year": 50000}
SHUT = {"end": {"at": "00:45"}}


@pytest.mark.parametrize(("over", "off", "care", "found"), [
    ({"budget": AMPLE}, (), Care.NORMAL, ()),
    ({"budget": AMPLE | {"summer": 800}}, (), Care.NORMAL, ("budget",)),
    ({"budget": AMPLE | {"summer": 800}}, range(16, 20), Care.NORMAL, ("budget",)),     # their money is spent later
    ({"budget": AMPLE | {"year": 600}}, (), Care.NORMAL, ("year",)),
    ({"budget": AMPLE}, range(16, 24), Care.NORMAL, ("lost_nights",)),
    ({"budget": AMPLE}, range(16, 24), Care.YOLO, ("lost_nights",)),
    ({"budget": AMPLE | {"summer": 400}, "window": SHUT}, (), Care.NORMAL, ("budget", "window")),
    ({"budget": AMPLE, "window": SHUT}, (), Care.NORMAL, ("window",)),
], ids=["none", "budget", "budget after lost nights", "year", "lost nights", "lost, no limit", "budget and window",
        "window"])
def test_the_month_names_its_own_limit(over, off, care, found):
    n = need.work_out(lived(made(**over), off, care=care))
    assert n.limited_by == found
    assert "window" not in found or n.limits[-1].litres > 0


def test_a_night_that_gave_less_than_it_should_is_not_the_cares_fault():
    """Ended normally, half the water: no limit gives it back, and the money was there."""
    a = lived(made(budget=AMPLE))
    half = tuple(dataclasses.replace(r, litres=r.litres / 2) for r in a.state.runs)
    n = need.work_out(dataclasses.replace(a, state=dataclasses.replace(a.state, runs=half)))
    assert n.projected.pct < 100 and n.limited_by == ("short_nights",)
    a = lived(made(budget=AMPLE), range(16, 20))                    # and four nights off: both, each by its own litres
    half = tuple(dataclasses.replace(r, litres=r.litres / 2) for r in a.state.runs)
    n = need.work_out(dataclasses.replace(a, state=dataclasses.replace(a.state, runs=half)))
    assert n.limited_by == ("short_nights", "lost_nights")


@pytest.mark.parametrize(("told", "found"), [
    ({"float_band_l": None, "fill_lpm": None}, "short_nights"),
    ({"float_band_l": None, "fill_lpm": 12}, "short_nights"),
    ({}, "tank"),
])
def test_nights_that_waited_for_a_slow_tank_are_not_called_lost(told, found):
    """Every night ran in Live, on a tank that fills at 1 L/min. Told so, the month names the tank; told a rate too
    high, or with a sensor alone, it can only say that the nights gave less, and that the tank isn't counted."""
    real = {"fill_lpm": 1, "capacity_l": 2500}
    a = lived(made(budget=AMPLE, tank=real), days=20)
    s = made(budget=AMPLE, tank=real | told)
    n = need.work_out(dataclasses.replace(a, settings=s))
    assert n.projected.pct < 100 and n.limited_by[0] == found and "lost_nights" not in n.limited_by
    hint = messages.render(need.hint(s, n), None)
    assert ("The tank isn't counted here" in hint) is n.tank_left_out is (s.tank.fill_lpm is None)
    assert "nights already lost" not in hint
    quick = need.work_out(dataclasses.replace(a, settings=s), spare=lambda: False)
    assert "lost_nights" not in quick.limited_by


def test_nights_that_gave_everything_are_not_named_behind_the_tank():
    """The slow tank waters the zones in turns: at the month's end one has more than its need and the other less.
    All of it was given, so only the tank is named."""
    n = need.work_out(lived(made(budget=AMPLE, tank={"fill_lpm": 3}), days=12))
    assert n.projected.pct < 100 and n.limited_by == ("tank",)


def test_a_month_with_lost_nights_says_so_without_time_to_rank():
    n = need.work_out(lived(made(budget=AMPLE), range(16, 24)), spare=lambda: False)
    assert n.limited_by == ("lost_nights",)


def test_a_covered_month_still_says_that_the_tank_isnt_counted():
    s = made(budget=AMPLE, tank={"fill_lpm": None})
    n = need.work_out(dataclasses.replace(lived(made(budget=AMPLE)), settings=s))
    assert n.projected.pct == 100 and n.limits == ()
    assert messages.render(need.hint(s, n), None).startswith("The tank isn't counted here")


def test_no_time_to_rank_leaves_the_figures_and_a_stop_ends_it():
    a = lived(made(budget=AMPLE | {"summer": 400}, window=SHUT))
    full, quick = need.work_out(a), need.work_out(a, spare=lambda: False)
    assert quick.projected == full.projected and quick.limited_by == ("budget", "window")
    assert (quick.limits[1].litres, full.limits[1].litres > 0) == (0, True)
    asked = iter([False] * 1000 + [True] * 10_000)                      # in the replays that only rank
    with pytest.raises(sim.Stopped):
        need.work_out(a, stop=lambda: next(asked))


def test_tonights_night_is_no_cause_yet():
    """Two short nights and today's: CAUSE_MIN is three nights that are over."""
    s = made(budget=AMPLE, window=SHUT)
    assert need.work_out(lived(s, days=2)).limits == () != need.work_out(lived(s, days=3)).limits


@pytest.mark.parametrize(("nights", "lost"), [
    ({}, [20, 21, 22]), ({20: {}, 21: {}, 22: {}}, []), ({20: {}, 22: {}}, [21]),
    ({20: {}, 21: {"dry_run": True}, 22: {}}, [21]),
    ({20: {}, 21: {"stopped": "valve_stuck"}, 22: {}}, [21]),
    ({20: {}, 21: {"stopped": "window_closed"}, 22: {}}, []),                     # its normal end
    (dict.fromkeys(range(21, 21 + S.NIGHTS_KEPT), {}), []),                      # the 20th is older than those kept
])
@pytest.mark.parametrize("start", ["00:05", "22:00"])
def test_a_night_is_lost_without_a_live_one_run_to_its_end(nights, lost, start):
    kept = tuple(dataclasses.replace(_ran(1), night=dt.date(2027, 1, 1) + dt.timedelta(days=d - 1), **kw)
                 for d, kw in nights.items())
    a = ask(made(window={"start": {"at": start}}))
    a = dataclasses.replace(a, state=dataclasses.replace(a.state, nights=kept))
    first = dt.datetime(2027, 1, 20, tzinfo=TZ)
    assert [d.day for d in need._lost(a, first, first + dt.timedelta(days=3))] == lost


def test_a_stopped_night_keeps_what_it_gave(monkeypatch):
    """By its watering night: after midnight, the night of the 20th waters on the 21st."""
    seen = {}
    watered = []

    def gains(s, care, _need, _short, _got, _money, lost, _others, water_l) -> dict:
        seen.update(lost)
        watered.extend(water_l(care, s, x) for x in ({}, lost, dict.fromkeys(lost, ())))
        return {}
    monkeypatch.setattr(need, "_gains", gains)
    a = lived(made(budget=AMPLE, window={"start": {"at": "22:00"}}), off=(20,))
    gave = dataclasses.replace(run(21, "lawn", 400), night=dt.date(2027, 1, 20))
    need.work_out(dataclasses.replace(a, state=dataclasses.replace(a.state, runs=(*a.state.runs, gave))))
    assert seen[dt.date(2027, 1, 20)] == (gave,) and dt.date(2027, 1, 21) not in seen
    assert len(set(watered)) == 3                                   # and the replay goes by all three


def test_what_was_spent_before_the_record_counts_in_the_ranking_too(monkeypatch):
    """Its money is gone; its litres aren't the month's since the record."""
    watered = []
    monkeypatch.setattr(need, "_gains", lambda s, care, *a: watered.append(a[-1](care, s, {})) or {})
    a = lived(made(budget=AMPLE | {"summer": 800}))
    for runs in ((), (run(10, "lawn", 90_000),)):
        need.work_out(dataclasses.replace(a, state=dataclasses.replace(a.state, runs=(*runs, *a.state.runs))))
    assert watered[0] > 0 == watered[1]


DELIVERED = "Money sets no limit this month: the zones get all the water that can be delivered, less than they need."


@pytest.mark.parametrize(("over", "care", "found", "said"), [
    ({}, Care.NORMAL, (), "Money sets no limit this month: the zones get all the water they need."),
    ({}, Care.STRICT, (), "Money sets no limit this month: the zones get all the water they need."),
    ({"window": SHUT}, Care.NORMAL, ("window",), DELIVERED),
    ({"tank": {"fill_lpm": 1, "capacity_l": 2500}}, Care.NORMAL, ("tank",), DELIVERED),
])
def test_free_water_leaves_only_what_isnt_money(over, care, found, said):
    """A tariff whose last block is free pays any amount (F-061), with no budget at all."""
    s = made(budget={"summer": 0, "winter": 0, "year": 0}, **over)
    s = dataclasses.replace(s, tariff=dataclasses.replace(s.tariff, flat=(), blocks=((math.inf, 0.0),)))
    n = need.work_out(lived(s, care=care))
    assert n.unlimited and n.limited_by == found
    assert messages.render(need.statement(s, n), None) == said
    assert [w.key for w in need.warnings(n)] == [f"need_{k}" for k in found]
    assert n.year.pct == 100 and n.full.summer == n.good.summer == n.projected.shortfall_cost == 0


def lose(settings: Settings, last: bool) -> Settings:
    """A price lost (F-061): the last block's, which a normal month doesn't reach here, or the first one's."""
    b = settings.tariff.blocks
    return dataclasses.replace(settings, tariff=dataclasses.replace(
        settings.tariff, blocks=(*b[:-1], (b[-1][0], None)) if last else ((b[0][0], None), *b[1:])))


def test_a_lost_price_leaves_the_need_and_no_budget_to_name():
    """What the need costs isn't known, so neither are the budgets nor the shortfall's cost; the litres are."""
    s = made(budget=AMPLE)
    known, n = need.work_out(lived(s)), need.work_out(lived(lose(s, last=False)))
    assert n.projected.need == pytest.approx(known.projected.need, rel=0.02) and n.year.need == known.year.need
    assert (n.full.summer, n.full.winter, n.full.year, n.good.summer, n.good.year) == (None,) * 5
    assert n.projected.shortfall_cost is None and need.rows(n.year)["shortfall_cost"] is None
    assert n.projected.pct < 100 and n.limited_by[0] == "lost_price"
    assert messages.render(need.statement(s, n), None) == (
        f"This month is on course to cover about {n.projected.pct}% of what the zones need.")
    assert messages.render(need.hint(s, n), None).startswith(
        "What cuts it most is a lost price of the water tariff: no budget pays for water that needs it. "
        "Type it again in Configure → Tariff, where it shows as ?.")
    assert need.warnings(n) == []                       # the lost price has its own
    assert need.summary(n)["full"]["year"] is None


@pytest.mark.parametrize(("others", "found", "replays"), [
    ((), {"lost_price": 5500}, 0), (("window",), {"lost_price": 5500, "window": 0}, 2)])
def test_a_lost_price_is_ranked_without_a_replay_of_its_own(settings, others, found, replays):
    """Of 6000 L short, the money still pays for 500: they aren't the lost price's."""
    settings, asked = dataclasses.replace(settings, tariff=dataclasses.replace(settings.tariff, fixed=None)), []
    m = dataclasses.replace(S.money(S.new(settings, NOW), settings, NOW.date()), allowance_l=500.0)

    def water_l(*how):
        asked.append(how)
        return 4000.0
    assert need._gains(settings, Care.NO_BRAKES, 10_000, 6000, 4000, m, {}, others, water_l) == found
    assert len(asked) == replays


def test_a_season_and_a_year_with_one_month_past_a_lost_price_have_no_budget():
    """The summer's driest months need the last block; the winter's don't, and keep their budget."""
    s = made()
    months = [sum(need.normal_month(s, start.month, days, None).values()) / 1000 + s.budget.expected_house_m3
              for start, days in need._months(s, NOW.date())]
    edge = sorted(months)[-2] + 0.01                      # one month alone goes past it
    b = s.tariff.blocks
    t = dataclasses.replace(s.tariff, blocks=(*(x for x in b if x[0] < edge), (edge, 50.0), (math.inf, None)))
    n = _year(dataclasses.replace(s, tariff=t))
    assert (n.full.summer, n.full.year) == (None, None) and n.full.winter is not None


def test_a_month_just_past_a_lost_block_is_as_unknown_as_one_far_past_it():
    """The driest month ends 1 m3 beyond a lost block 2 m3 wide: no money gets there either."""
    s = made(budget={"summer": 1e6, "winter": 1e6, "year": 1e6})
    top = max(sum(need.normal_month(s, start.month, days, None).values()) / 1000 + s.budget.expected_house_m3
              for start, days in need._months(s, NOW.date()))
    t = dataclasses.replace(s.tariff, whole_block_from=15.0, blocks=(
        (15.0, 10.0), (top - 3, 30.0), (top - 1, None), (math.inf, 40.0)))
    house = s.budget.expected_house_m3
    assert tariff.added(house, 0.0, (top - house) * 1000, t) is not None
    n = _year(dataclasses.replace(s, tariff=t))
    assert (n.full.summer, n.full.year) == (None, None) and n.full.winter is not None


def test_a_budget_the_money_cannot_get_through_a_lost_block_with_is_unknown():
    """With `whole_block_from` under the lost block, the bill beyond it is known again, but no money gets there."""
    s = made(budget={"summer": 1e6, "winter": 1e6, "year": 1e6})
    t = dataclasses.replace(s.tariff, whole_block_from=15.0, blocks=((15.0, 10.0), (20.0, None), (math.inf, 40.0)))
    n = _year(dataclasses.replace(s, tariff=t))
    assert tariff.added(s.budget.expected_house_m3, 0.0, 30_000, t) is not None
    assert n.year.pct < 100 and (n.full.summer, n.full.year) == (None, None)
    assert _year(dataclasses.replace(s, tariff=dataclasses.replace(t, blocks=(
        (15.0, 10.0), (20.0, 30.0), (math.inf, 40.0))))).full.year is not None


def test_with_no_time_to_rank_the_lost_price_is_still_named():
    s = lose(made(budget=AMPLE, window=SHUT), last=False)        # the window would need replays
    assert set(need.work_out(lived(s), spare=lambda: False).limited_by) == {"lost_price", "window"}


def test_a_lost_price_that_no_month_reaches_changes_nothing():
    s = made(night={"max_l": 1000}, budget=AMPLE)      # 31 m3 a month at most, and 10 of the house's
    n = need.work_out(lived(s))
    assert n.full.summer is not None and need.work_out(lived(lose(s, last=True))) == n


def test_a_normal_year_covers_what_the_known_prices_pay():
    """In a month that goes past the lost price, the money pays up to it, and only that counts in the year's."""
    s = lose(made(budget={"summer": 1e6, "winter": 1e6, "year": 1e6}), last=True)
    n = _year(s)
    b, up_to = s.budget, tariff.m3_affordable(s.budget.expected_house_m3, 0.0, 1e6, s.tariff) * 1000
    assert up_to == pytest.approx((50 - b.expected_house_m3) * 1000, abs=1)
    months = [sum(need.normal_month(s, start.month, days, None).values()) for start, days in
              need._months(s, NOW.date())]
    assert max(months) > up_to > min(months)
    assert n.year.covered == pytest.approx(sum(min(m, up_to) for m in months), abs=12)
    tight = need.work_out(ask(dataclasses.replace(s, budget=dataclasses.replace(b, year=sum(
        tariff.added(b.expected_house_m3, 0.0, min(m, up_to), s.tariff) for m in months) / (1 - b.margin) + 1)),
        hours=None))
    assert tight.year.covered == pytest.approx(n.year.covered, abs=12)      # it pays for exactly that


@pytest.mark.parametrize(("unspent", "any_money", "found"), [
    (0, 0, "lost_price"), (0, 2000, "lost_price"), (0, 9000, "budget"), (4000, 5000, "lost_price")])
def test_the_lost_price_is_named_when_it_is_the_larger_part(settings, monkeypatch, unspent, any_money, found):
    """Of 10 000 L short: what more money would pay for is the budget's, the rest the lost price's."""
    monkeypatch.setattr(tariff, "m3_affordable", lambda *_: any_money / 1000)
    m = dataclasses.replace(S.money(S.new(settings, NOW), settings, NOW.date()), allowance_l=unspent)
    lost = lose(settings, last=True)
    assert need._purse(lost, m, 10_000) == found
    assert need._purse(settings, m, 10_000) == "budget"


def test_every_way_to_count_a_tank_gives_the_same_month():
    """The forms take a level sensor, a fill flow sensor or a fixed rate, with a float band or not. A replay reads
    no sensor: without a rate it leaves the tank out, or it would empty once and nothing would be needed."""
    budget_ = AMPLE | {"summer": 800}
    a = lived(made(budget=budget_))

    def got(mode=Mode.LIVE, **tank) -> need.Need:
        s = made(budget=budget_, tank={"float_band_l": None, "fill_lpm": None} | tank)
        return need.work_out(dataclasses.replace(a, settings=s, state=dataclasses.replace(a.state, mode=mode)))
    for mode in (Mode.LIVE, Mode.DRY_RUN):
        whole = got(mode, float_band_l=250, fill_lpm=40)
        assert whole.projected.need > 20_000 and whole.projected.pct < 60
        for n in (got(mode), got(mode, fill_lpm=40), got(mode, float_band_l=250)):      # a sensor alone, a rate alone
            assert n.projected.need == pytest.approx(whole.projected.need, rel=0.03)
            assert abs(n.projected.pct - whole.projected.pct) <= 2 and n.limited_by == ("budget",)
            assert need.warnings(n) == []


def test_given_nights_are_not_simulated(settings):
    """The runs given instead come off the dryness and the money, and nothing else waters that night."""
    gave = dataclasses.replace(run(17, "lawn", 500), night=dt.date(2027, 1, 17))
    a = lived(made(budget=AMPLE), off=(16, 17, 18), days=3, dry=2.0, given={dt.date(2027, 1, 17): (gave,)})
    none = lived(made(budget=AMPLE), off=(16, 17, 18), days=3, dry=2.0)
    assert a.state.runs == (gave,) and none.state.runs == ()
    assert none.state.deficits["lawn"] - a.state.deficits["lawn"] == pytest.approx(500 / settings.zone("lawn").area_m2)


# ---- Live, then Dry run -----------------------------------------------------------------------------------

def test_a_month_switched_to_dry_run_keeps_its_real_nights():
    """Nights lost in Live stay lost, real water stays real; from the switch on, as Live would have watered."""
    s = made(budget=AMPLE)
    a = lived(s, off=range(17, 22))
    st = dataclasses.replace(a.state, mode=Mode.DRY_RUN, dry_from=S.dry_from(a.state, Mode.DRY_RUN, a.now))
    live, paper = need.work_out(a), need.work_out(dataclasses.replace(a, state=st))
    assert paper.on_paper and paper.so_far == live.so_far and paper.projected.pct < 100
    assert paper.projected.covered == pytest.approx(live.projected.covered, rel=0.01)
    assert paper.limited_by == live.limited_by == ("lost_nights",)
    poor = lived(made(budget=AMPLE | {"summer": 800}))              # the money spent in Live stays spent
    st_ = dataclasses.replace(poor.state, mode=Mode.DRY_RUN, dry_from=S.dry_from(poor.state, Mode.DRY_RUN, poor.now))
    on_paper, was = (need.work_out(dataclasses.replace(poor, state=x), spare=lambda: False) for x in (st_, poor.state))
    assert on_paper.projected.covered == pytest.approx(was.projected.covered, rel=0.01)
    # three days on paper later: real until the switch, then Live's; a run by hand since is left out
    later = a.now + dt.timedelta(days=3)
    on = sim.run(s, sim.Inputs(weather(now=later), a.minute, sim.no_forecast, sun, raining_set=False),
                 first=a.now.date(), days=3, tz=TZ, state=st, accounting=sim.Accounting.DRY_RUN, traces=False).state
    on = dataclasses.replace(on, runs=(*on.runs, run(25, "lawn", 900, "manual")))
    n = need.work_out(dataclasses.replace(a, state=on, now=later, hours=weather(now=later)))
    assert n.projected.covered == pytest.approx(live.projected.covered, rel=0.02)
    assert n.so_far.covered > live.so_far.covered
    old = need.work_out(dataclasses.replace(a, state=dataclasses.replace(st, dry_from=None)))
    assert old.projected.pct == 100                                 # a state from before it was kept: all as Live


@pytest.mark.parametrize(("was", "kept", "to", "after"), [
    (Mode.LIVE, None, Mode.DRY_RUN, "now"), (Mode.OFF, None, Mode.DRY_RUN, "now"),
    (Mode.DRY_RUN, None, Mode.DRY_RUN, None),                       # chosen again: nothing changed
    (Mode.DRY_RUN, "kept", Mode.OFF, "kept"), (Mode.OFF, "kept", Mode.DRY_RUN, "kept"),
    (Mode.DRY_RUN, "kept", Mode.LIVE, None), (Mode.LIVE, None, Mode.OFF, None),
])
def test_the_moment_dry_run_was_chosen_is_kept_until_live(settings, was, kept, to, after):
    marks = {None: None, "kept": S.MonthOpen(SINCE, at=NOW - H),
             "now": S.MonthOpen(NOW.date(), {"lawn": 4.0, "verge": 2.0}, NOW - H, {}, NOW)}
    st = dataclasses.replace(S.new(settings, NOW), mode=was, dry_from=marks[kept], last_hour=NOW - H,
                             deficits={"lawn": 4.0, "verge": 2.0}, memory={})
    assert S.dry_from(st, to, NOW) == marks[after]


def test_last_months_switch_is_not_this_months():
    rec = S.MonthOpen(SINCE)
    st = dataclasses.replace(S.new(made(), NOW), dry_from=S.MonthOpen(dt.date(2027, 1, 10), at=NOW - 14 * 24 * H))
    assert need._dry_from(st, rec, TZ) is rec
    late = dataclasses.replace(st, dry_from=S.MonthOpen(dt.date(2027, 1, 20), at=NOW - 4 * 24 * H))
    assert need._dry_from(late, rec, TZ) is late.dry_from and need._began(late.dry_from, TZ) == NOW - 4 * 24 * H


# ---- the month's record -------------------------------------------------------------------------------------

def test_the_record_opens_with_the_billing_month_and_holds_through_it(settings):
    st = dataclasses.replace(S.new(settings, NOW), deficits={"lawn": 4.0, "verge": 2.0})
    st = S.new_day(st, settings, dt.date(2027, 1, 24))
    assert st.opened.day == dt.date(2027, 1, 24)                                 # an install inside the month
    later = S.new_day(dataclasses.replace(st, deficits={"lawn": 7.0, "verge": 7.0}), settings, dt.date(2027, 1, 25))
    assert later.opened == st.opened
    turned = S.new_day(later, settings, dt.date(2027, 2, 1))
    assert turned.opened.day == dt.date(2027, 2, 1) and turned.opened.deficits == {"lawn": 7.0, "verge": 7.0}
    none = dataclasses.replace(turned, opened=None)                              # saved before it was kept
    assert need.opened(none, dt.date(2027, 2, 9), 1).day == dt.date(2027, 2, 9)
    assert need.opened(turned, dt.date(2027, 3, 1), 1).day == dt.date(2027, 3, 1)       # last month's isn't used
    assert budget.billing_month(dt.date(2027, 2, 9), 1)[0] == turned.opened.day


def test_a_replay_s_first_hour_is_the_one_after_the_record_s_as_the_recorder_keeps_them():
    """2026.12.11 left a balance between two hours where the clocks are part of an hour off UTC's."""
    st = S.new(made(), NOW)
    last = dt.datetime(2027, 1, 4, 10, tzinfo=dt.UTC)
    for kept in (last, last + dt.timedelta(minutes=30)):
        got = need.first_hour(dataclasses.replace(st, opened=S.MonthOpen(NOW.date(), {}, kept, {})), NOW, 1)
        assert got == last + H
