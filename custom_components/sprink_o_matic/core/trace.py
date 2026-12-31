"""A decision's trace: its checks in the order they ran, written by the code
that runs them (the planner per zone, the night as it goes), so it cannot
drift from what was decided.

A step: the check's name, its outcome, the rule in a few words, the inputs it
looked at (units in the key: _mm, _l, _min, _lpm, _kmh, _m2), what it
changed, and what it found in words (`text`). Outcomes: 'pass', 'decided'
(this check settled it), 'adjust' (it changed a number), 'info', 'unknown'
(it could not be evaluated, the text says why), and in the night 'wait',
'run' and 'stop'. A decision evaluates every check, also after the one that
decided: those carry 'would_' (would_pass, would_stop, ...), so a 'no'
still shows how far it was from a 'yes'.
"""
from __future__ import annotations

import datetime as dt
import enum
import math
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Step:
    check: str
    outcome: str
    rule: str = ""
    inputs: dict[str, Any] = field(default_factory=dict)
    effect: str = ""
    at: dt.datetime | None = None
    text: str = ""


def step(check: str, outcome: str, rule: str = "", effect: str = "", at: dt.datetime | None = None,
         text: str = "", **inputs) -> Step:
    return Step(check, outcome, rule, {k: plain(v) for k, v in inputs.items()}, effect, at, text)


def num(x) -> str:
    """A number for a sentence: one decimal at most, 'inf' as 'unlimited'. Bare, with no unit and no currency (D-90):
    the sentence says of what it is, and the step's inputs have the unit in their names."""
    if x is None:
        return "unknown"
    if isinstance(x, float) and math.isinf(x):
        return "unlimited"
    return f"{x:.1f}".rstrip("0").rstrip(".")


def plain(v):
    """JSON-plain and short: floats to one decimal, sets sorted, dates as text."""
    if isinstance(v, enum.Enum):
        return v.value
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        return "inf" if math.isinf(v) else round(v, 1)
    if isinstance(v, dt.datetime):
        return v.isoformat(timespec="minutes")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (set, frozenset)):
        return sorted(plain(x) for x in v)
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return str(v)


@dataclass(frozen=True)
class _Check:
    check: str
    stop: bool | None          # a gate: stops / passes / None = could not be evaluated; an info: None
    gate: bool
    result: Any                # what a gate decides when it is the first to stop
    rule: str
    text: str
    effect: str
    inputs: dict


class Checks:
    """Every check of one decision, in order, all evaluated. The first gate
    that stops decides; `decided` is its result. Nothing is skipped: the
    ones after it say what they would have done."""

    def __init__(self) -> None:
        self.items: list[_Check] = []

    def gate(self, check: str, stop: bool | None, result, rule: str, text: str, **inputs) -> None:
        self.items.append(_Check(check, stop, True, result, rule, text, "", inputs))

    def info(self, check: str, text: str, rule: str = "", effect: str = "", **inputs) -> None:
        self.items.append(_Check(check, None, False, None, rule, text, effect, inputs))

    @property
    def decided(self):
        return next((c.result for c in self.items if c.gate and c.stop), None)

    def steps(self) -> tuple[Step, ...]:
        out, after = [], False
        for c in self.items:
            if c.gate and c.stop is None:
                outcome, says = "unknown", "not checked: "
            elif c.gate and c.stop and not after:
                outcome, says, after = "decided", "decides: ", True
                out.append(step(c.check, outcome, c.rule, c.effect, text=says + c.text, **c.inputs))
                continue
            elif c.gate:
                outcome = "stop" if c.stop else "pass"
                says = ("would also stop: " if c.stop else "would pass: ") if after else "passes: "
            else:
                outcome, says = ("adjust" if c.effect else "info"), ("would be: " if after else "")
            out.append(step(c.check, ("would_" + outcome) if after and outcome != "unknown" else outcome,
                            c.rule, c.effect, text=says + c.text, **c.inputs))
        return tuple(out)


def compact(steps: tuple[Step, ...], rules: dict[str, str]) -> list[dict]:
    """For an attribute: short keys, empty ones left out, times as HH:MM. Each
    check's rule goes once into `rules`; a step repeats it only if it differs."""
    out = []
    for s in steps:
        rule = s.rule if rules.setdefault(s.check, s.rule) != s.rule else ""
        d = {"check": s.check, "out": s.outcome, "says": s.text, "rule": rule, "in": s.inputs, "did": s.effect,
             "at": s.at.strftime("%H:%M") if s.at else None}
        out.append({k: v for k, v in d.items() if v not in ("", None, {})})
    return out


MAX_RUN = 25          # the night's own steps kept (and always its end); later ones are counted, not kept


@dataclass(frozen=True)
class NightTrace:
    """A night's trace: the inputs, each zone's checks, then what the night did."""

    inputs: tuple[Step, ...] = ()
    zones: dict[str, tuple[Step, ...]] = field(default_factory=dict)
    run: tuple[Step, ...] = ()
    dropped: int = 0

    def add(self, s: Step) -> NightTrace:
        if len(self.run) < MAX_RUN or s.check == "end":
            return NightTrace(self.inputs, self.zones, self.run + (s,), self.dropped)
        return NightTrace(self.inputs, self.zones, self.run, self.dropped + 1)

    def compact(self) -> dict:
        rules: dict[str, str] = {}
        out = {"inputs": compact(self.inputs, rules), "zones": {k: compact(v, rules) for k, v in self.zones.items()},
               "run": compact(self.run, rules)}
        return out | {"rules": {k: v for k, v in rules.items() if v}} | (
            {"run_dropped": self.dropped} if self.dropped else {})
