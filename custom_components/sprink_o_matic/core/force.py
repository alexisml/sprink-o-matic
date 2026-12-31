"""Force irrigate (F-233, D-55, D-56): what a press asks for, and the rules around pressing.

Four buttons, two kinds by two times:

- **Force** waters every zone at or over its minimum dose; **Force full** every zone short by any amount,
  or, with `amount_mm`, that much instead. Both skip rest nights, rain (measured and forecast), wind and
  the soil's wet mark, and run past the month's budget (what is over it is booked as extra, D-49). Both keep
  the pause and 'skip tonight', rain totals unknown, the tank, a known flow and every safety limit; each zone
  gets at most its maximum dose for the night, what it already had that night included.
- **Now** begins a forced night at once, at any hour, and it runs to the end of its own work, whatever the window
  does meanwhile (D-89): the regular night waits for it. After GIVES_UP_H it gives up. **Tonight** marks the next
  night not begun as forced: it is decided by the force rules at its window's start, then the mark is spent.

The calculation itself is the planner's (`planner.decide` with `Tonight.force`), so the figures on the
sensors, the press, the night and the simulator are one and the same. Pure: no Home Assistant.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass

from .messages import Message, figure
from .model import Mode


class Kind(enum.StrEnum):
    FORCE = "force"
    FULL = "full"


class When(enum.StrEnum):
    NOW = "now"
    TONIGHT = "tonight"


# (kind, when, key): the four buttons, and the four sensors that carry each one's figures
BUTTONS: tuple[tuple[Kind, When, str], ...] = (
    (Kind.FORCE, When.NOW, "force_now"), (Kind.FORCE, When.TONIGHT, "force_tonight"),
    (Kind.FULL, When.NOW, "force_full_now"), (Kind.FULL, When.TONIGHT, "force_full_tonight"),
)


GIVES_UP_H = 6                          # hours after the press when a 'now' that isn't done stops (D-89): something is
#                                         wrong by then, and water that comes back the next day must not start it again
AMOUNT_MAX_MM = 100.0                   # an amount's limit: the largest maximum dose a zone may be set to


@dataclass(frozen=True)
class Force:
    kind: Kind
    amount_mm: float | None = None      # Force full only: water this much in each zone instead
    night: dt.date | None = None        # 'tonight': the night it is for
    mode: Mode | None = None            # 'tonight': the mode it was pressed in; spent only in that mode

    def __post_init__(self) -> None:
        if self.amount_mm is not None and (self.kind is not Kind.FULL or not self.amount_mm > 0):
            raise ValueError("an amount goes with Force full only, and above 0 mm")

    @property
    def name(self) -> str:
        """'Force', 'Force full' or 'Force full, 4', for the trace (its figures are bare, D-90)."""
        base = "Force full" if self.kind is Kind.FULL else "Force"
        return base + (f", {self.amount_mm:g}" if self.amount_mm is not None else "")


def label(f: Force) -> Message:
    """'Force', 'Force full' or 'Force full, 4 mm', in any language."""
    kind = "amount" if f.amount_mm is not None else f.kind.value
    return Message(f"force.kind.{kind}", {"mm": figure(f.amount_mm, "g") if f.amount_mm is not None else ""})


def refused(state, when: When) -> str | None:
    """Why a press is refused now, or None. Off: refused (D-56: the buttons are unavailable). 'Now' while a
    night is under way: refused (D-89: neither added to it nor queued after it)."""
    if state.mode is Mode.OFF:
        return "off"
    if when is When.NOW and state.night.night is not None and state.night.phase not in ("idle", "done"):
        return "night_under_way"
    return None


def press_tonight(state, force: Force, night: dt.date):
    """'Tonight': the next night not begun is forced, in the mode pressed in; a later press replaces an
    earlier one."""
    return dataclasses.replace(state, forced=dataclasses.replace(force, night=night, mode=state.mode))


def mark(state) -> Force | None:
    """The 'tonight' mark that holds in the current mode. A press in Dry run is a simulation (D-56): it never
    becomes a real watering in Live, nor a Live press a simulation; a mark of another mode counts as none."""
    f = state.forced
    return f if f is not None and f.mode in (None, state.mode) else None


def asked(state) -> dict[str, tuple[Force, When]]:
    """What each button's sensor gives the figures of, by its key: the button's press. For a kind set for
    tonight with an amount, that amount: what is set, not what a new press without one would change it to."""
    f = mark(state)
    return {key: (Force(kind, f.amount_mm if f and when is When.TONIGHT and f.kind is kind else None), when)
            for kind, when, key in BUTTONS}


def dropped(state, mode: Mode) -> Force | None:
    """The 'tonight' mark a change to `mode` drops, if any: every mode change drops it (it was pressed for
    the mode it was pressed in), to be pressed again in the new mode."""
    return state.forced if state.forced is not None and mode is not state.mode else None


def cancel(state):
    """A 'tonight' not begun yet is cancelled."""
    return dataclasses.replace(state, forced=None)
