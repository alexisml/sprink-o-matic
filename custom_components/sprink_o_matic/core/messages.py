"""Every sentence the integration shows or logs, as a key plus parameters.

The core never builds text in a language: it returns `Message`s. `render`
turns one into text with a template table: English here (the source),
other languages from `messages/<lang>.json` beside the integration, which
the HA layer loads by `hass.config.language`. A key missing from a table
falls back to English.
"""
from __future__ import annotations

import string
from dataclasses import dataclass, field
from typing import Any

EN: dict[str, str] = {
    # verdicts at the window's start: "{zone}: {why}"
    "verdict": "{zone}: {why}",
    "why.water": "water {litres} L ({mm} mm){estimated}",
    "why.paused": "paused",
    "why.skipped": "skipped tonight",
    "why.no_deficit": "no deficit calculated yet",
    "why.rain_unknown": "no rain data",
    "why.not_due": "not needed ({deficit} of {due} mm)",
    "why.watered_last_night": "watered last night",
    "why.resting": "resting after a watering",
    "why.soil_wet": "the soil is still wet",
    "why.rain_forecast": "rain expected",
    "why.no_budget": "the budget doesn't reach ({left} of {litres} L)",
    "why.spaced_out": "spaced out ({deficit} of {threshold} mm)",
    "why.no_flow": "no flow known: set up a meter or an estimate (would need {litres} L)",
    "estimated": " (estimated)",
    "joiner": " · ",
    # the night
    "night.open": "opens {zone} (zone {valve}) {minutes} min, about {litres} L{estimated}",
    "night.open_dry_run": "would open {zone} (zone {valve}) {minutes} min, about {litres} L{estimated}",
    "night.close_pause": "closes zone {valve}: paused while in use",
    "night.close_overdue": "closes zone {valve}: past its time",
    "night.drop_no_flow": "{zone}: no flow known, not watered",
    "night.drop_remainder": "{zone}: {litres} L left, less than a minimum run",
    "night.stopped": "night stopped: {reason}",
    "stop.device_offline": "the controller is offline",          # nights kept from before the controller wait
    "stop.device_unreachable": "the controller couldn't be reached for 15 minutes, or dropped out twice",
    "stop.valve_stuck": "a valve didn't close",
    "stop.daily_cap": "the controller's daily limit was reached",
    "stop.valve_did_not_open": "the valve didn't open",
    "stop.no_time": "no time left before sunrise",
    "stop.window_closed": "the window closed with water still owed",
    "stop.cut": "cut by hand",
    "stop.mode_changed": "the mode changed",
    "wait.busy": "another watering running",
    "wait.pause": "paused while in use",
    "wait.hold": "waiting while in use",
    "wait.rain": "raining",
    "wait.wind": "wind",
    "wait.tank": "tank refilling",
    "wait.unreachable": "controller unreachable",
    "wait.soak": "soaking in after a pass",
    "wait.no_limit": "controller limit unknown",     # nights kept from before 1b; no longer a wait
    # last night
    "last_night.text": "{dry_run}{zones}.{waits}{stopped}",
    "plan.text": "{off}Plan for tonight (as of {at}): {zones}{cost}",
    "plan.off": "Off. If it were on: ",
    "plan.zone": "{zone} {minutes} min in {passes} passes, {start}-{end}, {litres} L{estimated}",
    "plan.cost": ", ~{cost}",
    "last_night.zone": "{zone} {litres} L{short}{estimated}",
    "last_night.short": " ({litres} L short)",
    "last_night.didnt_water": "didn't water",
    "last_night.dry_run": "Dry run. ",
    "last_night.waits": " Waits: {waits}.",
    "last_night.wait": "{wait} {minutes} min",
    "last_night.stopped": " Stopped: {reason}.",
    # budget
    "budget.head": "Budget for {month}: {spent} of {ceiling}{estimated}",
    "budget.zone": "{zone}: enough for {affordable} waterings; the month asks for about {asked}.{change}",
    "budget.unchanged": " No change.",
    "budget.spaced": " Spaced out: waters from {threshold} mm instead of {due}.",
    "budget.yolo": "{zone}: no money limit (YOLO).",
    "budget.tail": "Care: {care}. Last 12 months: {spent_12} of {year}.",
    "advice.pause": "At {split} the budget doesn't reach for {zone}. Pause {pause}? It frees about {litres} L.",
    # alerts
    "alert.rain_unknown": ("No rain data from {input} for more than 2 of the last 24 hours: no automatic watering "
                           "tonight."),
    "alert.no_rain_input": "no rain sensor or forecast set",
    "alert.night_stopped": "Tonight's watering stopped: {reason}.",
    "alert.night_unreachable": ("Tonight's watering stopped: {inputs} couldn't be read for 15 minutes, or dropped "
                                "out twice."),
    "alert.controller_limit": ("The controller stops a run after {limit} min, too soon for passes of up to "
                               "{block_max} min: keep waits.block_max_min at least a minute under its limit."),
    "alert.station_gaps_unnamed": ("The weather station is missing data: {hours} of the last 24 hours use the "
                                   "month's normal."),
    "alert.station_gaps": ("The weather station is missing data: {hours} of the last 24 hours use the month's normal "
                           "(missing: {inputs})."),
    # restart
    "restart.live": "Sprink-O-Matic restarted in Live mode: tonight's watering will run as planned.",
    # names
    "month.1": "January", "month.2": "February", "month.3": "March", "month.4": "April",
    "month.5": "May", "month.6": "June", "month.7": "July", "month.8": "August",
    "month.9": "September", "month.10": "October", "month.11": "November", "month.12": "December",
    "care.strict": "Strict", "care.normal": "Normal", "care.relaxed": "Relaxed",
    "care.no_brakes": "No brakes", "care.yolo": "YOLO",
    "and": " and ",
    "list": "; ",
    "comma": ", ",
}


@dataclass(frozen=True)
class Message:
    key: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Join:
    """Items rendered and joined by the separator under `sep` ('list', 'joiner', 'comma', 'and')."""

    items: tuple[Any, ...]
    sep: str = "list"


def render(msg: Any, table: dict[str, str] | None = None) -> str:
    """Text of a message in a template table (English by default)."""
    table = table or EN
    if isinstance(msg, Message):
        params = {k: render(v, table) for k, v in msg.params.items()}
        return table.get(msg.key, EN[msg.key]).format(**params)
    if isinstance(msg, Join):
        return table.get(msg.sep, EN[msg.sep]).join(render(x, table) for x in msg.items)
    return str(msg)


def suffix_estimated(estimated: bool) -> Message | str:
    return Message("estimated") if estimated else ""


def mm(v: float) -> str:
    """mm with at most one decimal."""
    return f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}"


def money(v: float) -> str:
    """'$ 1 240': no decimals, a space between thousands."""
    return "$ " + f"{round(v):,}".replace(",", " ")


def placeholders(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}
