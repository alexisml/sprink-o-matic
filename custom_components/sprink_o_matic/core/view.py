"""The panel's data (D-45, F-232): what the simple and the debug views show, ready to draw.

Plain dicts of numbers, strings, lists and messages; `render` puts the words in, in one language. The
simple view is for every user; the debug view, with the whole trace and the raw state, for administrators
(D-47). Reading entities (each input's state and age) is the Home Assistant layer's; it passes them in."""
from __future__ import annotations

import dataclasses
import datetime as dt
from typing import Any

from . import codec, messages, report, tank
from . import state as S
from .messages import Join, Message
from .model import Settings
from .trace import NightTrace, Step

PANEL_VERSION = 1           # the shape below; the frontend checks it


def simple(settings: Settings, state: S.State, now: dt.datetime, *, alert: Message | None = None) -> dict:
    """Tonight, each zone, last night, the month's money, the tank and the alert."""
    m = S.money(state, settings, now.date())
    t, ts = state.tank, settings.tank
    return {
        "version": PANEL_VERSION,
        "at": now.isoformat(timespec="seconds"),
        "mode": state.mode.value,
        "care": state.care.value,
        "tonight": _tonight(settings, state),
        "zones": [{"key": z.key, "name": z.name, "deficit_mm": round(state.deficits.get(z.key, 0.0), 1),
                   "due_mm": z.due_mm, "water_l": round(state.water_l.get(z.key, 0.0)),
                   "paused": z.key in state.paused, "skipped": z.key in state.skip} for z in settings.zones],
        "last_night": _last_night(settings, state),
        "money": {"month_start": m.start.isoformat(), "spent": round(m.spent, 2), "spent_12": round(m.spent_12, 2),
                  "cap": round(m.cap, 2), "left": None if m.yolo else round(max(m.cap - m.spent, 0.0), 2),
                  "limited_by": m.limited_by, "estimated": m.estimated},
        "tank": {"level_l": round(tank.level_l(t, now, ts)), "available_l": round(tank.available_l(t, now, ts)),
                 "capacity_l": ts.capacity_l, "reserve_l": ts.reserve_l, "filling": t.filling},
        "alert": alert,
    }


def debug(settings: Settings, state: S.State, now: dt.datetime, *, inputs: dict[str, list[dict]]) -> dict:
    """The whole trace of tonight (or of the plan) and of last night, the gaps of the last 24 hours, each
    input as read now (`inputs`: `Inputs.read_all`, a list of rows per input) and the raw state. Asked for,
    never pushed. The raw state leaves out the runs ledger (`ledger`, paged) and the traces shown above."""
    plan = S.shown_plan(state)
    n = state.night
    night = plan.summary.night if plan else n.night
    return {
        "version": PANEL_VERSION,
        "at": now.isoformat(timespec="seconds"),
        "tonight": {"night": night.isoformat() if night else None,
                    "plan": plan is not None, "phase": n.phase.value, "reason": n.reason,
                    "trace": trace(plan.summary.trace if plan else n.trace)},
        "last_night": ({"night": state.nights[-1].night.isoformat(), "trace": trace(state.nights[-1].trace)}
                       if state.nights else None),
        "last_hour": state.last_hour.isoformat() if state.last_hour else None,
        "gaps": {"filled_hours": [h.isoformat() for h in state.filled_hours],
                 "rain_gaps": [h.isoformat() for h in state.rain_gaps],
                 "missing": [[h.isoformat(), key] for h, key in state.gaps]},
        "inputs": inputs,
        "runs_count": len(state.runs),
        "state": _raw(state),
    }


TANK_PUSH_STEP_L = 10     # the tank's figures count for a push in steps this big (the house draws all day)


def push_key(simple: dict) -> dict:
    """What decides whether the simple view is pushed again: its content, without the time it was made,
    with the tank's litres in TANK_PUSH_STEP_L steps."""
    key = {k: v for k, v in simple.items() if k != "at"}
    if isinstance(tank := key.get("tank"), dict):
        key["tank"] = {k: round(v / TANK_PUSH_STEP_L) if isinstance(v, (int, float)) and k.endswith("_l") else v
                       for k, v in tank.items()}
    return key


def ledger(state: S.State, *, offset: int = 0, limit: int = 100) -> dict:
    """The booked runs, newest first, `limit` from `offset`."""
    runs = state.runs[::-1][offset:offset + limit]
    return {"total": len(state.runs), "offset": offset, "runs": [codec.dump(r) for r in runs]}


def _raw(state: S.State) -> dict:
    """The stored state without the runs and without the traces (each is in the view once already)."""
    raw = codec.dump(state)
    raw.pop("runs", None)
    if raw.get("night"):
        raw["night"]["trace"] = None
    if raw.get("plan"):
        raw["plan"]["summary"]["trace"] = None
    for s in raw.get("nights") or []:
        s["trace"] = None
    return raw


def trace(t: NightTrace) -> dict:
    """A trace whole, as a tree: the inputs, each zone's checks, then what the night did."""
    return {"inputs": [_step(s) for s in t.inputs], "zones": {k: [_step(s) for s in v] for k, v in t.zones.items()},
            "run": [_step(s) for s in t.run], "dropped": t.dropped}


def render(obj: Any, table: dict[str, str] | None) -> Any:
    """`obj` with every message rendered in the language of `table` (None: English)."""
    if isinstance(obj, (Message, Join)):
        return messages.render(obj, table)
    if isinstance(obj, dict):
        return {k: render(v, table) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [render(v, table) for v in obj]
    return obj


def _tonight(settings: Settings, state: S.State) -> dict:
    """The plan while the night hasn't begun; then the night itself."""
    if plan := S.shown_plan(state):
        s = plan.summary
        return {"night": s.night.isoformat(), "plan": True, "as_of": plan.at.isoformat(timespec="minutes"),
                "cost": round(plan.cost, 2), "phase": None, "reason": None, "text": report.plan(
                    settings, plan, off=state.mode.value == "off"),
                "zones": _zone_rows(settings, s.verdicts, s.reasons, {}, s.delivered_l)}
    n = state.night
    return {"night": n.night.isoformat() if n.night else None, "plan": False, "as_of": None, "cost": None,
            "phase": n.phase.value, "reason": n.reason, "text": None,
            "zones": _zone_rows(settings, n.verdicts, n.reasons, n.owed_l, n.delivered_l)}


def _last_night(settings: Settings, state: S.State) -> dict | None:
    if not state.nights:
        return None
    s = state.nights[-1]
    return {"night": s.night.isoformat(), "dry_run": s.dry_run, "estimated": s.estimated, "stopped": s.stopped,
            "waits_min": dict(s.waits_min), "text": report.last_night(settings, s),
            "zones": report.zone_rows(settings, s)}


def _zone_rows(settings: Settings, verdicts: dict, reasons: dict, owed: dict, delivered: dict) -> list[dict]:
    return [{"key": z.key, "name": z.name, "why": verdicts.get(z.key), "says": reasons.get(z.key),
             "owed_l": round(owed[z.key]) if z.key in owed else None,
             "delivered_l": round(delivered.get(z.key, 0.0))} for z in settings.zones if z.key in verdicts]


def _step(s: Step) -> dict:
    d = dataclasses.asdict(s)
    return {k: (v.isoformat() if isinstance(v, dt.datetime) else codec.dump(v)) for k, v in d.items()}
