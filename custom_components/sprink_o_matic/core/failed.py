"""A night that failed (F-236): it didn't start, or started and couldn't go on, because of an error of ours or of a
stored setting nothing can use. Never silent: the Alert, a repair and a line on the panel say it, and why.

- **Once per cause, not per try:** the night is tried again every minute of its window, and the next night too. What
  is told stays the same until the cause is another one (`same`).
- **In plain words:** the stored settings the error is traced to (`at_fault`), by their path and with Configure's own
  reason. With none, that the cause isn't known and Home Assistant's log has it: never the text of an exception.
- **It goes** when a night takes a step; one that started and couldn't go on, when a night has watered with no step
  failed, as the same error may wait further into the next one (`over`). A night with nothing to do proves nothing.

Pure: the runtime catches the errors, and says when a night works."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass
from typing import Any, Callable

from . import fields
from .messages import Message
from .night import NightState, Phase

START, GO_ON = "night_failed", "night_broke"         # what failed: a warning's kind, and its alert's key


@dataclass(frozen=True)
class Failure:
    night: dt.date              # the first night this cause stopped
    kind: str                   # START or GO_ON
    cause: str                  # which error it was (`cause`)
    why: Any                    # ... in words, a Message
    page: str | None = None     # the settings' page of the first setting it names
    last: dt.date | None = None     # the last night it stopped, when not the first
    stuck: bool = True              # GO_ON: no step has worked since; False: that night goes on again


def cause(err: BaseException) -> str:
    """Which error it is: its type and the function that raised it, so that a try again is the same cause, and so is
    the same error in a later release, whose lines moved."""
    tb, where = err.__traceback__, ""
    while tb is not None:
        code = tb.tb_frame.f_code
        where, tb = f" in {code.co_filename.rsplit('/', 1)[-1]} {code.co_name}", tb.tb_next
    return type(err).__name__ + where


def at_fault(data: dict, problems: list[fields.Problem], run: Callable[[dict], object], err: BaseException
             ) -> list[fields.Problem]:
    """The stored settings the error comes from, of those that can't be used (`problems`). `run` does again what
    failed, with the stored settings it is given, and changes nothing: a setting is at fault when the same error comes
    back with all the others mended, and doesn't with all of them mended."""
    def raises(*left: fields.Problem) -> str | None:
        try:
            run(_mended(data, [p for p in problems if p not in left]))
        except Exception as again:                      # noqa: BLE001 - which one it is, is the answer
            return cause(again)
        return None
    if not problems or raises() == (it := cause(err)):
        return []
    return [p for p in problems if raises(p) == it]


# A value for a setting that has no default, only to try with it.
_ANY = {"rows": [["inf", 1]], "monthly": [1] * 12}


def _mended(data: dict, problems: list[fields.Problem]) -> dict:
    """The stored settings with these left out, so at their default; one that must be given, at a value it allows."""
    data = fields.copy(data)
    for p in problems:
        try:
            f = fields.field(p.path)
            zone = p.path.split(".")[1] if f.per_zone else None
            if fields.apply(data, f, None, zone) is not None:
                fields.apply(data, f, _ANY.get(f.kind, 1), zone)
        except (AttributeError, TypeError, ValueError):       # a name no row has, or a section that isn't one
            *above, name = p.path.split(".")
            node = data
            for k in above:
                node = node.get(k) if isinstance(node, dict) else None
            if isinstance(node, dict):
                node.pop(name, None)
    return data


def why(problems: list[fields.Problem]) -> Message:
    if problems:
        return Message("failed.settings", {"settings": fields.refusal(problems)})
    return Message("failed.error")


def page(problems: list[fields.Problem], zones: list[str]) -> str | None:
    """The address of the page of the first setting that has one, which shows it (`warn.Warn.settings`)."""
    return next((p for x in problems if (p := _address(x.path, zones)) is not None), None)


def _address(path: str, zones: list[str]) -> str | None:
    """A setting's page, a zone's its own; none for a zone or a name the pages don't have."""
    try:
        f = fields.field(path)
    except ValueError:
        return path if path in fields.GROUPS else None
    if not f.per_zone:
        return f"{f.group}?show={f.key}"
    zone = path.split(".")[1]
    return f"{f.group}/{zone}?show={f.key}" if zone in zones else None


def failure(kind: str, night: dt.date, err: BaseException, problems: list[fields.Problem],
            zones: list[str]) -> Failure:
    return Failure(night, kind, cause(err), why(problems), page(problems, zones))


def same(a: Failure | None, b: Failure) -> bool:
    """The same cause, whichever night it stopped, and whether at its start or later: one that broke a night may keep
    the next from starting, and is told already."""
    return a is not None and (a.cause, a.why) == (b.cause, b.why)


def again(f: Failure, night: dt.date) -> Failure:
    """The same cause came back: on another night, or in one that had gone on."""
    return dataclasses.replace(f, last=night, stuck=True)


def went_on(f: Failure) -> Failure:
    """A step of the night worked again: what was told stays told (`over`), but the night isn't stuck on it."""
    return dataclasses.replace(f, stuck=False)


def over(f: Failure, n: NightState) -> bool:
    """Whether the night `n`, which has just taken a step, clears it: any step does for one that didn't start; for one
    that broke, a night that ended with water given and in which it didn't come back."""
    return f.kind == START or n.phase is Phase.DONE and bool(n.passes) and n.night != (f.last or f.night)


def broke(f: Failure | None, night: dt.date | None) -> bool:
    """That night began and can't go on: none of its steps has worked since."""
    return f is not None and f.kind == GO_ON and f.stuck and night in (f.night, f.last)


def covers(f: Failure | None, night: dt.date) -> bool:
    """That night is one of those it stopped, as far as is known."""
    return f is not None and f.night <= night <= (f.last or f.night)


def message(f: Failure) -> Message:
    return Message(f"alert.{f.kind}", {"night": f.night.isoformat(), "why": f.why})
