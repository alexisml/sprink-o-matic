"""The dismissable warnings and the dismissed list (D-62).

Every dismissable warning is one `Warn`: the absolute maximum's warnings and its error (D-58), the dry-spell
suggestion (F-066), the month's money gone (F-230), the settings' coverage (D-61), the zones' split (F-067), a
tank whose sensor failed (F-227), a zone's flow that changed or meter that went silent (D-63), and a
lost price of the tariff (F-061), and a night that failed (F-236).
Home Assistant shows each as a repair while it holds; the panel shows the ones not dismissed on its main page.

- **Dismissed for good, per kind and zone (D-62):** a warning dismissed (Home Assistant's Ignore, or the
  panel) stays dismissed, whatever it later says: a new dry spell, a new value, a new suggested weight. Its
  entry in the dismissed list keeps its latest figures, with no new notice. Restore takes it off the list.
- **The exception:** the night that reached the absolute maximum is about that night: each new night asks
  again. The list keeps the last `REACHED_KEPT` such nights.
- **An entry whose warning no longer holds** stays on the list, marked as not holding now; it asks nothing.
- **The coverage's entry** isn't for good: it leaves the list at 100%, and when coverage falls 10 points under
  the figure it was dismissed at (`coverage.follow`).
- **The lost price's entry** isn't either: it leaves the list once every price is typed again, and when another
  one is lost (`still_lost`).
- **The tank's sensor's entry** isn't either: it leaves the list once a sensor counts again, and when the failure is
  another one, since another time (`same_silence`).
- **The tank's sensor ignored** (F-071) can't be dismissed (`Warn.stays`): it goes when the tank's settings are saved.
- **Stored settings that can't be used** (D-93) can't: they go when they are put right. **A part of the state that
  couldn't be read** can't either while watering rests on it; another one isn't listed: dismissed, it is over.
- **A night that failed** (F-236) can't either: it goes when a night works again.
- **The weekly reminder:** once a week, at the day and time set, when any warning is not dismissed, one
  notification points to the panel. The week's slot is used up whether or not anything was up (`due`).

Pure: the caller says what holds now."""
from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from .model import WEEKDAYS

REACHED = "night_max_reached"       # the one kind keyed by its night
REACHED_KEPT = 5
COVERAGE = "coverage_short"
PRICE_LOST = "price_lost"
RESTARTED = "state_restarted"       # not on the list: once dismissed, what it told is over (D-93)
TANK_SENSOR = ("tank_assumed", "tank_held", "tank_held_low")
# The settings' page that settles a warning, by how its kind begins: the first that fits (panel_settings.py). A flow
# that changed and a meter that went silent have none: there is nothing to set. `show` names an advanced setting, so
# that the page shows it.
SETTLED_ON = {"tank_": "tank", "refill_small": "tank?show=tank_house_lph", "need_tank": "tank",
              "need_window": "window", "need_wind": "waits", COVERAGE: "window", "need_night_max": "budget",
              "night_max_": "budget", "budget_gone": "budget", PRICE_LOST: "tariff", "extreme_suggest": "zones",
              "uneven_weight": "zones", "meter_off": "zones", "estimate_missing": "zones"}


@dataclass(frozen=True)
class Warn:
    kind: str
    params: dict[str, Any] = field(default_factory=dict)
    zone: str = ""                              # the zone it is about, by key ("": none)
    night: dt.date | None = None                # REACHED only: the night it is about
    error: bool = False                         # an error, not a warning (REACHED)
    stays: bool = False                         # can't be dismissed: it is how the install stands, not an event
    page: str | None = None                     # the settings' page that settles it, when its kind doesn't say

    @property
    def settings(self) -> str | None:
        """The address of the settings' page that settles it, for the panel's button: a zone's is its own."""
        if self.page is not None:
            return self.page
        if self.kind == COVERAGE and self.params["window_pct"] == "100%":           # the tank alone falls short
            return "tank"
        page = next((p for k, p in SETTLED_ON.items() if self.kind.startswith(k)), None)
        return f"{page}/{self.zone}" if page == "zones" else page

    @property
    def repair(self) -> str:
        """The repair's text. Home Assistant shows it in each reader's language, so a word of ours can't go in it: one
        whose figure is measured, not worked out, has its own (D-74)."""
        return f"{self.kind}_measured" if self.kind == "budget_gone" and not self.params.get("estimated", True) \
            else self.kind

    @property
    def key(self) -> str:
        return "_".join(p for p in (self.kind, self.zone, self.night.isoformat() if self.night else "") if p)


@dataclass(frozen=True)
class Dismissed:
    """An entry of the dismissed list: the warning as it last held, and when it was dismissed."""

    warn: Warn
    at: dt.datetime                             # when it was dismissed
    seen: dt.datetime                           # when it last held
    holds: bool = True                          # it holds now
    pct: float | None = None                    # COVERAGE only: the coverage it was dismissed at


@dataclass(frozen=True)
class Sorted:
    active: tuple[Warn, ...]                    # the warnings that hold and aren't dismissed
    dismissed: dict[str, Dismissed]             # the list, its entries brought up to date


def sort(holding: list[Warn], dismissed: dict[str, Dismissed], now: dt.datetime) -> Sorted:
    """What holds now against the list: a dismissed one only updates its entry; the rest are active."""
    out = {k: dataclasses.replace(d, holds=False) for k, d in dismissed.items()}
    active = []
    for w in holding:
        if (d := dismissed.get(w.key)) is not None:
            out[w.key] = d if d.warn == w and d.holds else dataclasses.replace(d, warn=w, seen=now, holds=True)
        else:
            active.append(w)
    return Sorted(tuple(active), out)


def dismiss(dismissed: dict[str, Dismissed], w: Warn, now: dt.datetime,
            pct: float | None = None) -> dict[str, Dismissed]:
    """Onto the list; one there already keeps when it was dismissed. `pct`: the coverage's figure (COVERAGE)."""
    at = dismissed[w.key].at if w.key in dismissed else now
    out = {**dismissed, w.key: Dismissed(w, at, now, True, pct)}
    reached = sorted((k for k, d in out.items() if d.warn.kind == REACHED), key=lambda k: out[k].warn.night)
    for k in reached[:-REACHED_KEPT]:
        del out[k]
    return out


def restore(dismissed: dict[str, Dismissed], key: str) -> dict[str, Dismissed]:
    return {k: d for k, d in dismissed.items() if k != key}


def still_lost(dismissed: dict[str, Dismissed], holding: list[Warn]) -> dict[str, Dismissed]:
    """The list, without the lost price's entry (F-061) when no price is lost now, or one is that wasn't when it
    was last seen: the next loss is a new warning. Some of them typed again changes nothing."""
    if (d := dismissed.get(PRICE_LOST)) is None:
        return dismissed
    now = next((_prices(w) for w in holding if w.kind == PRICE_LOST), None)
    return dismissed if now and now <= _prices(d.warn) else restore(dismissed, PRICE_LOST)


def same_silence(dismissed: dict[str, Dismissed], holding: list[Warn], *, silent: bool) -> dict[str, Dismissed]:
    """The list, without the tank's sensor's entries (F-227) when a sensor counts again (`silent` false), or when
    the failure now is since another time than the one dismissed (silent, then unavailable): it is a new warning.
    In Off nothing holds, and the entry waits."""
    now = {w.kind: w.params["since"] for w in holding if w.kind in TANK_SENSOR}
    return {k: d for k, d in dismissed.items() if d.warn.kind not in TANK_SENSOR
            or silent and now.get(d.warn.kind, d.warn.params["since"]) == d.warn.params["since"]}


def _prices(w: Warn) -> set[str]:
    return set(w.params["prices"].split(", "))


def due(now: dt.datetime, day: str, at: dt.time, last: dt.datetime | None) -> bool:
    """This week's slot (its day and time) has come and wasn't used since `last`, the last check that used
    one. The caller uses it up whatever is active, and sends only when a warning is: a week with nothing up
    sends nothing, and a warning raised later that week waits for the next slot. `last` None: the caller
    starts it at the install's first check, so nothing goes out at once."""
    if day not in WEEKDAYS:
        return False
    back = (now.weekday() - WEEKDAYS.index(day)) % 7
    slot = dt.datetime.combine(now.date() - dt.timedelta(days=back), at, now.tzinfo)
    if slot > now:
        slot -= dt.timedelta(days=7)
    return last is not None and last < slot
