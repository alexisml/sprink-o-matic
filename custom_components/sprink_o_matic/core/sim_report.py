"""The simulator's report: what a run says, as plain data for the action, the sensor and the panel.

Pure. `build` turns a `sim.Result` and the request that made it into a `Report` that codec dumps to
JSON and loads back. It adds up the run, sets it beside what the live ledger booked in the same days,
and says what the run assumed and where the station's data was missing, never papering over a gap.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import typing
from dataclasses import dataclass, field, fields

from . import budget, rain, sim, tariff
from . import fields as F
from . import night as night_mod
from . import state as S
from .budget import Run
from .messages import Join, Message
from .model import Settings

DAYS_MAX = 400               # the ledger's span (C-3)
TRACES_DAYS_MAX = 3          # night traces only for short runs: 400 days of them are about 4 MB


class Refused(ValueError):
    """A request the simulator won't run: `key` names the reason (a translation key), with its words."""

    def __init__(self, key: str, **placeholders: typing.Any) -> None:
        super().__init__(key)
        self.key, self.placeholders = key, {k: str(v) for k, v in placeholders.items()}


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
    traces: bool = False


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
    days_watered: int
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
    trace: dict[str, typing.Any] | None = None
    assumed: tuple[str, ...] = ()            # what its night decided inside an hour (sim.assumed)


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




# ---- settings overrides ---------------------------------------------------------------------

def request(data: typing.Mapping[str, typing.Any], today: dt.date, care: str) -> Request:
    """The action's fields as a request: by default the 30 days that end yesterday, at the current care.
    Refused: no days or more than DAYS_MAX, a day from `today` on, traces over more than TRACES_DAYS_MAX."""
    days = int(data.get("days", 30))
    start = data.get("start") or today - dt.timedelta(days=days)
    if isinstance(start, str):
        start = dt.date.fromisoformat(start)
    if not 1 <= days <= DAYS_MAX:
        raise Refused("sim_days", max=DAYS_MAX)
    if (last := start + dt.timedelta(days=days - 1)) >= today:
        raise Refused("sim_future", last=last, today=today)
    traces = bool(data.get("traces", False))
    if traces and days > TRACES_DAYS_MAX:
        raise Refused("sim_traces", max=TRACES_DAYS_MAX)
    return Request(start=start, days=days, settings=F.copy(dict(data.get("settings") or {})),
                   care=data.get("care") or care, accounting=sim.Accounting(data.get("accounting", "as_if_watered")),
                   forecast=data.get("forecast", "none"), traces=traces)


def changed(base: dict, paths: dict[str, typing.Any]) -> tuple[str, ...]:
    """The override paths whose value differs from `base`'s, as the settings table parses them (fields.py);
    None removes a value. The overrides themselves are set and checked by `fields.override`."""
    def value(path: str, raw):
        return None if raw is None else F.parse(F.field(path), raw)

    def stored(path: str):
        f = F.field(path)
        return F.get(base, f.path, path.split(".")[1] if f.per_zone else None)

    return tuple(sorted(p for p, raw in paths.items() if value(p, raw) != value(p, stored(p))))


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


def refusal(problems: list[F.Problem]) -> Join:
    """Refused settings in words, in any language: each path with its reason (messages `problem.<code>`),
    a number's range from its row."""
    def reason(p: F.Problem) -> Message:
        try:
            f = F.field(p.path)
        except ValueError:
            f = None
        if p.code == "out_of_range" and f is not None:
            return Message("problem.out_of_range", {"low": "−∞" if f.low is None else f"{f.low:g}",
                                                    "high": "∞" if f.high is None else f"{f.high:g}",
                                                    "unit": f" {f.unit}" if f.unit else ""})
        if p.code == "bad_value" and f is not None and f.choices:
            return Message("problem.bad_choice", {"choices": ", ".join(f.choices)})
        return Message(f"problem.{p.code}")
    return Join(tuple(Message("problem", {"path": p.path or "settings", "reason": reason(p)}) for p in problems))


ASSUMED = ("rain", "wind")               # what a night may decide inside an hour (sim.assumed)


# ---- the report -----------------------------------------------------------------------------

def build(result: sim.Result, request: Request, *, settings: Settings, as_of: dt.datetime,
          base: dict | None = None, real_runs: tuple[Run, ...] | None = None, ran: Settings | None = None) -> Report:
    """The report of `result`. `settings` are the entry's own (they price the real ledger), `base` their
    settings (to name what the request changed), `real_runs` the live ledger, `ran` the settings asked for the run."""
    days = result.days
    first, last = (days[0].date, days[-1].date) if days else (request.start, request.start)
    t = result.totals
    stops: dict[str, int] = {}
    for d in days:
        if d.night and d.night.stopped:
            stops[d.night.stopped] = stops.get(d.night.stopped, 0) + 1
    totals = Totals(t.litres, t.cost, t.days_past_due, sum(1 for d in days if sum(d.litres.values()) > 0), stops,
                    {k: sum(k in d.assumed for d in days) for k in ASSUMED}, _tally(days))
    gappy = [d for d in days if d.gaps != sim.Gaps()]
    months: dict[str, list[sim.Gaps]] = {}
    for d in gappy:
        months.setdefault(f"{d.date:%Y-%m}", []).append(d.gaps)
    gaps = Gaps(*_sum([d.gaps for d in days]), days=tuple(d.date for d in gappy),
                months={k: sim.Gaps(*_sum(v)) for k, v in months.items()})
    real = None if real_runs is None else _real(real_runs, first, last, settings)
    fresh = request.start_from == "fresh"
    names = changed(base, request.settings) if base is not None else tuple(sorted(request.settings))
    return Report(as_of, request, names, (first, last, len(days)),
                  first - dt.timedelta(days=S.SPIN_UP_DAYS) if fresh else None, totals, real, gaps,
                  _notes(request, gaps, real, totals, ran or settings), tuple(_row(d, request.traces) for d in days))


def response(report: Report) -> Report:
    """The report for an action's response, which scripts and automation traces keep: no night traces
    (they stay in the stored report, for the panel)."""
    return dataclasses.replace(report, days=tuple(dataclasses.replace(d, trace=None) for d in report.days))


def _sum(gaps: list[sim.Gaps]) -> list[int]:
    return [sum(getattr(g, f.name) for g in gaps) for f in fields(sim.Gaps)]


def _real(runs: tuple[Run, ...], first: dt.date, last: dt.date, settings: Settings) -> Real:
    ordered = sorted((r for r in runs if r.litres), key=lambda r: r.when)
    litres: dict[str, float] = {}
    dry: dict[str, float] = {}
    outside: dict[str, float] = {}
    cost, dates = 0.0, set()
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
        dates.add(r.when.date())
    kind = ("mixed" if litres and dry else "watered" if litres else "dry_run" if dry else "none")
    return Real(kind, dict(sorted(litres.items())), cost, len(dates), dict(sorted(dry.items())),
                dict(sorted(outside.items())))


def _notes(request: Request, gaps: Gaps, real: Real | None, totals: Totals, ran: Settings) -> tuple[str, ...]:
    """What the run assumed, so a replay isn't read as the past: keys the HA layer puts in words."""
    notes = ["settings_now",                                   # today's settings and tariff, all the way back
             "wind_hour_mean",                                 # short wind waits missed: it waters more
             "cost_estimated",                                 # the house at its expected month, meter or not
             f"gust_{request.gust}", f"forecast_{request.forecast}", f"start_{request.start_from}"]
    if request.accounting is sim.Accounting.DRY_RUN:
        notes.append("dry_run_books_nothing")
    if ran.has_tank and not ran.tank_refills:
        notes.append("tank_left_out")                         # sim.replayed
    if gaps.days:
        notes.append("station_gaps")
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


def _row(d: sim.Day, traces: bool) -> Row:
    n = d.night
    return Row(d.date, d.deficits_mm, tuple(sorted(d.past_due)), d.litres, d.cost,
               dict(n.verdicts) if n else {}, dict(n.waits_min) if n else {}, n.stopped if n else None, d.gaps,
               n.trace.compact() if traces and n else None, tuple(sorted(d.assumed)))


def note_messages(report: Report) -> tuple[Message, ...]:
    """The notes as sentences (messages `sim.note.<key>`), for the response and the sensor."""
    guessed = report.totals.nights_assumed
    params = {"start_fresh": {"spin_up_from": str(report.spin_up_from)},
              "wind_hour_mean": {"nights": guessed.get("wind", 0)}, "rain_in_hour": {"nights": guessed.get("rain", 0)}}
    return tuple(Message(f"sim.note.{k}", params.get(k, {})) for k in report.notes)
