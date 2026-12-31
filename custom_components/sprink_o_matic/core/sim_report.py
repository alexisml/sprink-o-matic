"""The simulator's report: what a run says, as plain data for the action and the panel.

Pure. `build` turns a `sim.Result` and the request that made it into a `Report` that codec dumps to
JSON. It adds up the run, sets it beside what the live ledger booked in the same days,
and says what the run assumed and where the station's data was missing, never papering over a gap.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
import typing
from dataclasses import dataclass, field, fields

from . import budget, fine, home, rain, sim, tariff
from . import fields as F
from . import night as night_mod
from . import state as S
from .budget import Run
from .messages import Join, Message, Past, about, date, figure, money
from .model import Budget, Settings
from .need import MISSING_MAX
from .planner import Why

DAYS_MAX = 400               # the ledger's span (C-3)
PAGE_DAYS_MAX = 31           # of a run of the panel's page (D-80): no billing month is longer
MONEY = ("budget.summer", "budget.winter")
PAGE_SETTINGS = (*MONEY, "waits.rest_nights", "zones.*.due_mm")    # what it can try, and care


class Refused(ValueError):
    """A request the simulator won't run: `key` names the reason (a translation key), with its words."""

    def __init__(self, key: str, **placeholders: typing.Any) -> None:
        super().__init__(key)
        self.key, self.placeholders = key, placeholders


@dataclass(frozen=True)
class Request:
    """What was asked for; echoed in the report."""

    start: dt.date
    days: int
    settings: dict[str, typing.Any] = field(default_factory=dict)   # dotted path -> value, for this run
    care: str | None = None                  # None: the current care
    accounting: sim.Accounting = sim.Accounting.AS_IF_WATERED   # never a valve either way (S-1)
    forecast: str = "none"                   # 'none' | 'perfect'      (S-4)
    start_from: str = "fresh"                # 'fresh': a new install at `start`  (C-1)
    gust: str = "estimated"                  # 'estimated' (the hour's mean wind) | 'recorded'  (S-2, C-4)


@dataclass(frozen=True)
class Totals:
    litres: dict[str, float]
    cost: float | None
    days_past_due: dict[str, int]
    nights_watered: int
    stops: dict[str, int]                    # nights stopped early, by reason
    nights_assumed: dict[str, int] = field(default_factory=dict)   # 'rain'/'wind': decided inside an hour
    verdicts: dict[str, dict[str, int]] = field(default_factory=dict)   # zone -> verdict (planner.Why) -> nights


@dataclass(frozen=True)
class Real:
    """What the integration's ledger holds for the same days. Every watered run counts in litres; what someone else
    gave (`outside_l`, part of them) is in no cost (D-66). Dry-run bookings were on paper and are kept apart."""

    kind: str                                # 'watered' | 'dry_run' | 'mixed' | 'none'
    litres: dict[str, float]
    cost: float | None
    days_watered: int                        # nights of the period, as `Totals.nights_watered` counts them
    dry_run_l: dict[str, float]
    outside_l: dict[str, float]


@dataclass(frozen=True)
class Gaps:
    """The station hours missing or lacking a value over the run, and the days that had any."""

    missing: int = 0
    et0_filled: int = 0
    rain_unknown: int = 0
    solar_missing: int = 0
    days: tuple[dt.date, ...] = ()
    months: dict[str, sim.Gaps] = field(default_factory=dict)     # 'YYYY-MM' -> that month's


@dataclass(frozen=True)
class Row:
    date: dt.date
    deficits_mm: dict[str, float]
    past_due: tuple[str, ...]
    litres: dict[str, float]
    cost: float | None
    verdicts: dict[str, str]
    waits_min: dict[str, int]
    stopped: str | None
    gaps: sim.Gaps
    assumed: tuple[str, ...] = ()            # what its night decided inside an hour (sim.assumed)
    rain_mm: float = 0.0                     # the station's; an hour it didn't say as none (see `gaps`)
    reason: str | None = None                # NightReason, for the whole garden; None: its night isn't over
    says: tuple[Past, ...] = ()              # what its night did: a line for each zone, and one for the day's rain


@dataclass(frozen=True)
class Report:
    as_of: dt.datetime
    request: Request
    settings_changed: tuple[str, ...]        # the setting paths the request changed
    period: tuple[dt.date, dt.date, int]     # first, last, days
    spin_up_from: dt.date | None             # a fresh start: the balance runs from here before `first`
    totals: Totals
    real: Real | None                        # None: the ledger wasn't given
    gaps: Gaps
    notes: tuple[str, ...]                   # what the run assumed; keys the HA layer translates
    days: tuple[Row, ...]
    due_mm: dict[str, float]                 # the deficit each zone waters at, in this run
    made_with: str = ""                      # the entry's own settings and care when it began, as a code




# ---- settings overrides ---------------------------------------------------------------------

def request(data: typing.Mapping[str, typing.Any], today: dt.date, care: str) -> Request:
    """The action's fields as a request: by default the 30 days that end yesterday, at the current care.
    Refused: no days or more than DAYS_MAX, a day from `today` on."""
    days = int(data.get("days", 30))
    start = data.get("start") or today - dt.timedelta(days=days)
    if isinstance(start, str):
        start = dt.date.fromisoformat(start)
    if not 1 <= days <= DAYS_MAX:
        raise Refused("sim_days", max=figure(DAYS_MAX))
    if (last := start + dt.timedelta(days=days - 1)) >= today:
        raise Refused("sim_future", last=date(last), today=date(today))
    return Request(start=start, days=days, settings=F.copy(dict(data.get("settings") or {})),
                   care=data.get("care") or care, accounting=sim.Accounting(data.get("accounting", "as_if_watered")),
                   forecast=data.get("forecast", "none"))


def changed(own: Settings, ran: Settings, asked: typing.Mapping[str, typing.Any]) -> tuple[str, ...]:
    """Which of the settings `asked` for the run (`ran`) had otherwise than the entry (`own`): each as loaded, so what
    isn't stored counts as what the model gives it. A part of a window edge emptied (None) also when that brought the
    default edge, and with it another part that nobody asked for."""
    def value(s: Settings, path: str):
        group, *parts = path.split(".")
        at = s.zone(parts.pop(0)) if group == "zones" else getattr(s, group)
        for part in parts:
            at = getattr(at, part)
        return at

    def other(path: str) -> bool:
        return value(own, path) != value(ran, path)

    def came_along(path: str) -> bool:
        edge = F.edge_of(path)
        return bool(edge) and any(other(f.path) for f in F.FIELDS if F.edge_of(f.path) == edge and f.path not in asked)

    return tuple(sorted(p for p, raw in asked.items() if other(p) or raw is None and came_along(p)))


# ---- what the panel's page can choose (D-80) ----------------------------------------------------

@dataclass(frozen=True)
class Month:
    """A billing month, for the page: it has no rule of the bill of its own."""

    start: dt.date
    days: int
    budget: str                              # the one it has: 'summer' | 'winter'
    ready: bool                              # one of the last two that ended: offered by name
    enough: bool                             # the rain gauge has the history a run of it needs. The rain alone: what
    #                                          another input lacks is in the run's own gaps, for the page to show


def months(today: dt.date, first: dt.date | None, b: Budget) -> tuple[Month, ...]:
    """The billing months from the one under way back to the one `first` is in, at least down to the two ready to
    choose. `first`: the first day a run can start on (`first_day`)."""
    out: list[Month] = []
    start, end = budget.billing_month(today, b.reading_day)
    while len(out) < 3 or (first is not None and end > first):
        out.append(Month(start, (end - start).days, budget.season(start, b), len(out) in (1, 2),
                         first is not None and start >= first))
        start, end = budget.billing_month(start - dt.timedelta(days=1), b.reading_day)
    return tuple(out)


def first_day(oldest: dt.datetime | None, today: dt.date, tz: dt.tzinfo) -> dt.date | None:
    """The first day a run can start on, with the station's history from `oldest`: its balance runs from
    SPIN_UP_DAYS and an hour before. Not before the ledger's span, where nothing says what really happened. It can be
    still to come; None: no history."""
    if oldest is None:
        return None
    return max(oldest.astimezone(tz).date() + dt.timedelta(days=S.SPIN_UP_DAYS + 1),
               today - dt.timedelta(days=DAYS_MAX))


# ---- what a run reads (the Home Assistant layer only fetches it) ---------------------------------------

def history_span(request: Request, tz: dt.tzinfo) -> tuple[dt.datetime, dt.datetime]:
    """The station hours a run reads, as instants: from midnight SPIN_UP_DAYS + 1 days before its start (the
    balance's spin-up, and the hour before it) to the midnight after its last day."""
    def midnight(d: dt.date) -> dt.datetime:
        return dt.datetime.combine(d, dt.time(), tz).astimezone(dt.UTC)
    return (midnight(request.start - dt.timedelta(days=S.SPIN_UP_DAYS + 1)),
            midnight(request.start + dt.timedelta(days=request.days)))


def replayable(entities: dict) -> None:
    """Only a rain gauge keeps a past: with a forecast alone (or nothing) every past hour would be dry (C-9)."""
    if rain.source(entities) is not rain.Source.GAUGE:
        raise Refused("sim_no_rain_history")


def inputs(hours: list[S.Hour], gusts: dict[dt.datetime, float], winds: dict[dt.datetime, tuple[float, float]], *,
           entities: dict, request: Request, sun: dict[dt.date, night_mod.Sun]) -> tuple[sim.Inputs, str]:
    """A run's inputs from what the recorder gave, and how the gust was taken ('recorded': the gust entity's
    hourly maximum; 'estimated': the hour's mean wind, C-4). The raining flag counts as set when the install
    has one (D-35); the forecast is none or perfect (S-4)."""
    forecast = sim.perfect_forecast(hours) if request.forecast == "perfect" else sim.no_forecast
    return (sim.Inputs(hours=tuple(hours), minute=sim.minutes_from_hours(hours, gusts, winds), forecast=forecast,
                       sun=lambda d: sun.get(d, night_mod.Sun()), raining_set=bool(entities.get("raining"))),
            "recorded" if gusts else "estimated")


ASSUMED = ("rain", "wind")               # what a night may decide inside an hour (sim.assumed)


# ---- one reason for each night (D-79) ------------------------------------------------------------

class NightReason(enum.StrEnum):
    """What a night did for the whole garden: the first of these that some zone has, what Home marks red before what
    it marks as waiting."""

    WATERED = "watered"
    PROBLEM = "problem"                      # it can't water a zone: no flow, no rain readings, a night cut off
    MONEY = "money"
    RAIN = "rain"                            # held for rain, falling or ahead
    WAITED = "waited"                        # the wind, the tank, no time left, saving for later …
    RESTED = "rested"
    NOT_NEEDED = "not_needed"


def night_reason(d: sim.Day) -> NightReason | None:
    """Water to any zone counts first; None: the night isn't over, and gave none."""
    if d.watered:
        return NightReason.WATERED
    if d.night is None:
        return None
    found = {_kept_dry(why, d.night) for why in d.night.verdicts.values()}
    return next((r for r in NightReason if r in found), NightReason.NOT_NEEDED)


def _kept_dry(why: str, night: night_mod.Summary) -> NightReason:
    """Why a zone got nothing, by what Home calls wrong, waiting or not needed (fine.py). One the plan watered: what
    held its night the longest, when its time ran out."""
    if why == Why.WATER:
        if fine.stop_tone(night.stopped) == fine.BAD:
            return NightReason.PROBLEM
        held = night_mod.held_by(night.waits_min)
        return NightReason.RAIN if held == night_mod.Wait.RAIN else NightReason.WAITED
    if why in fine.NOT_NEEDED:
        return NightReason.NOT_NEEDED
    if why == Why.NO_BUDGET:
        return NightReason.MONEY
    if why in fine.WRONG:
        return NightReason.PROBLEM
    if why in (Why.RAIN_FORECAST, Why.SOIL_WET):
        return NightReason.RAIN
    return NightReason.RESTED if why in (Why.RESTING, Why.WATERED_LAST_NIGHT) else NightReason.WAITED


def night_says(d: sim.Day, settings: Settings, *, on_paper: bool) -> tuple[Past, ...]:
    """What the night that began that day did, as Home tells it: a line for each zone, with all the water the night gave
    it (the day's litres are the date's), and one for the day's rain. None while the night isn't over. `on_paper`: the
    run counts its water as a dry run does."""
    if d.night is None:
        return ()
    night = dataclasses.replace(d.night, dry_run=False)      # a replay runs in dry run: what held it is told as Live

    def did(zone: str) -> Message | Join:
        if not (litres := night.delivered_l.get(zone)):
            return home.dry(night, zone)
        gave = Message("panel.day.paper" if on_paper else "panel.day.watered", {
            "what": Message("panel.day.litres", {"litres": figure(litres), "estimated": about(True, litres)})})
        return Join((gave, home.dry(night, zone)), "comma") if home.lost(night, zone) else gave

    rained = home.rain_says(d.rain_mm)
    return (*(Past(Message("verdict", {"zone": z.name, "why": did(z.key)})) for z in settings.zones),
            *([Past(rained)] if rained else []))


# ---- the report -----------------------------------------------------------------------------

def build(result: sim.Result, request: Request, *, settings: Settings, as_of: dt.datetime,
          real_runs: tuple[Run, ...] | None = None, ran: Settings | None = None) -> Report:
    """The report of `result`. `settings` are the entry's own (they price the real ledger),
    `real_runs` the live ledger, `ran` the settings asked for the run (None: the same)."""
    days = result.days
    first, last = (days[0].date, days[-1].date) if days else (request.start, request.start)
    t = result.totals
    stops: dict[str, int] = {}
    for d in days:
        if d.night and d.night.stopped:
            stops[d.night.stopped] = stops.get(d.night.stopped, 0) + 1
    totals = Totals(t.litres, t.cost, t.days_past_due, sum(d.watered for d in days), stops,
                    {k: sum(k in d.assumed for d in days) for k in ASSUMED}, _tally(days))
    gappy = [d for d in days if d.gaps != sim.Gaps()]
    months: dict[str, list[sim.Gaps]] = {}
    for d in gappy:
        months.setdefault(f"{d.date:%Y-%m}", []).append(d.gaps)
    gaps = Gaps(*_sum([d.gaps for d in days]), days=tuple(d.date for d in gappy),
                months={k: sim.Gaps(*_sum(v)) for k, v in months.items()})
    real = None if real_runs is None else _real(real_runs, first, last, settings)
    fresh = request.start_from == "fresh"
    ran = ran or settings
    on_paper = request.accounting is sim.Accounting.DRY_RUN
    return Report(as_of, request, changed(settings, ran, request.settings), (first, last, len(days)),
                  first - dt.timedelta(days=S.SPIN_UP_DAYS) if fresh else None, totals, real, gaps,
                  _notes(request, gaps, real, totals, ran),
                  tuple(_row(d, night_says(d, ran, on_paper=on_paper)) for d in days),
                  {z.key: z.due_mm for z in ran.zones})


def _sum(gaps: list[sim.Gaps]) -> list[int]:
    return [sum(getattr(g, f.name) for g in gaps) for f in fields(sim.Gaps)]


def _real(runs: tuple[Run, ...], first: dt.date, last: dt.date, settings: Settings) -> Real:
    """As the replay counts: litres and cost by the date a run started, nights by the night it belongs to. The end of
    the night before the period is in the first, and is none of the nights."""
    ordered = sorted((r for r in runs if r.litres), key=lambda r: r.when)
    litres: dict[str, float] = {}
    dry: dict[str, float] = {}
    outside: dict[str, float] = {}
    cost, nights = 0.0, set()
    for i, r in enumerate(ordered):
        if not first <= r.when.date() <= last:
            continue
        if not r.real:
            dry[r.zone] = dry.get(r.zone, 0.0) + r.litres
            continue
        litres[r.zone] = litres.get(r.zone, 0.0) + r.litres
        if r.outside:
            outside[r.zone] = outside.get(r.zone, 0.0) + r.litres
        cost = tariff.total((cost, budget.booking_cost(ordered[:i], r, settings)))
        if first <= r.watering_night <= last:
            nights.add(r.watering_night)
    kind = ("mixed" if litres and dry else "watered" if litres else "dry_run" if dry else "none")
    return Real(kind, dict(sorted(litres.items())), cost, len(nights), dict(sorted(dry.items())),
                dict(sorted(outside.items())))


def _notes(request: Request, gaps: Gaps, real: Real | None, totals: Totals, ran: Settings) -> tuple[str, ...]:
    """What the run assumed, so a replay isn't read as the past: keys the HA layer puts in words."""
    notes = ["settings_now",                                   # today's settings and tariff, all the way back
             "wind_hour_mean",                                 # short wind waits missed: it waters more
             "cost_estimated",                                 # the house at its expected month, meter or not
             f"gust_{request.gust}", f"forecast_{request.forecast}", f"start_{request.start_from}"]
    if budget.billing_month(request.start, ran.budget.reading_day)[0] != request.start:
        notes.append("start_mid_month")                       # a new install's month has spent nothing yet
    if request.accounting is sim.Accounting.DRY_RUN:
        notes.append("dry_run_books_nothing")
    if ran.has_tank and not ran.tank_refills:
        notes.append("tank_left_out")                         # S.replayed
    if gaps.days:
        many = max(gaps.et0_filled, gaps.rain_unknown) > MISSING_MAX * request.days * 24
        notes.append("station_gaps_many" if many else "station_gaps")
    if gaps.solar_missing:
        notes.append("solar_by_normal")
    if totals.nights_assumed.get("rain"):
        notes.append("rain_in_hour")                          # the flag and the last minutes' rain, assumed
    if real and real.kind in ("dry_run", "mixed"):
        notes.append(f"ledger_{real.kind}")
    return tuple(notes)


def _tally(days: tuple[sim.Day, ...]) -> dict[str, dict[str, int]]:
    """Each zone's nights by verdict: watered, resting, not due, held for rain ahead, …"""
    out: dict[str, dict[str, int]] = {}
    for d in days:
        for zone, why in (d.night.verdicts if d.night else {}).items():
            out.setdefault(zone, {})[why] = out.get(zone, {}).get(why, 0) + 1
    return {z: dict(sorted(v.items())) for z, v in sorted(out.items())}


def _row(d: sim.Day, says: tuple[Past, ...]) -> Row:
    n = d.night
    return Row(d.date, d.deficits_mm, tuple(sorted(d.past_due)), d.litres, d.cost,
               dict(n.verdicts) if n else {}, dict(n.waits_min) if n else {}, n.stopped if n else None, d.gaps,
               tuple(sorted(d.assumed)), d.rain_mm, night_reason(d), says)


def money_said(report: Report) -> dict[str, str]:
    """The run's money as the integration writes it: its cost, what the ledger holds, and the maximums it tried."""
    sums = {"cost": report.totals.cost, **({"real": report.real.cost} if report.real else {}),
            **{p: float(v) for p, v in report.request.settings.items() if p in MONEY}}
    return {k: money(v) for k, v in sums.items()}


def note_messages(report: Report) -> tuple[Message, ...]:
    """The notes as sentences (messages `sim.note.<key>`), for who asked."""
    guessed = report.totals.nights_assumed
    params = {"start_fresh": {"spin_up_from": date(report.spin_up_from)},
              "wind_hour_mean": {"nights": guessed.get("wind", 0)}, "rain_in_hour": {"nights": guessed.get("rain", 0)}}
    return tuple(Message(f"sim.note.{k}", params.get(k, {})) for k in report.notes)
