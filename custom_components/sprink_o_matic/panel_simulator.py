"""The panel's simulator page (F-217, D-80): its two commands, for administrators only.

A run itself is `simulate.py`'s command. Here is what the page needs before one and after it:

- `simulator`: what can be tried and over which days, from the settings table (`panel_settings.setting`), the core's
  billing months (`core/sim_report.py`) and the recorder.
- `simulator/apply`: what a trial changed becomes the settings, all of it or nothing, with one reload (D-82). It is
  checked and stored as the settings pages do, and always asked first: the answer has what each one `was`, and the
  same command with its `confirm` code stores it, unless something changed meanwhile. The care isn't a setting but
  part of the state: it alone reloads nothing."""
from __future__ import annotations

import datetime as dt
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import history, simulate
from .const import DOMAIN
from .core import codec, rain, sim_report, view
from .core import fields as F
from .core.messages import Message, money
from .core.model import Care, Settings
from .panel import LANGUAGE
from .panel_settings import asked_for, async_store, edit, setting
from .settings_edit import Draft, digest, home_site

MANUAL = "https://github.com/alexisml/sprink-o-matic/blob/main/docs/manual/simulator.md"


def _care(settings: Settings, care: Care) -> dict:
    """The care as a field of the page, with what each does; a run takes it by its own name."""
    return {"path": "care", "zone": None, "key": "budget_care", "kind": "choice", "value": care, "changed": False,
            "required": True, "advanced": False, "label": Message("panel.page.care"),
            "help": Message("panel.page.care_hint"),
            "choices": [{"value": c, "label": Message(f"care.{c}"), "says": view.care_says(settings, c)} for c in Care]}


def _fields(draft: Draft, settings: Settings, care: Care) -> list[dict]:
    """What the page can try, each by the path a run takes; a zone's with its name."""
    out = [_care(settings, care)]
    for f in map(F.field, sim_report.PAGE_SETTINGS):
        for zone in [z["key"] for z in draft.zones] if f.per_zone else [None]:
            out.append({"path": f.path.replace("*", zone or ""), "zone": draft.name(zone) if zone else None}
                       | setting(draft, f, zone) | ({"unit": ""} if f.unit == "nights" else {}))      # its name says so
    return out


def _values(draft: Draft, settings: Settings, care: Care) -> dict[str, Any]:
    return {f["path"]: f["value"] for f in _fields(draft, settings, care)}


def _money(settings: Settings) -> dict[str, str]:
    return {f"budget.{k}": money(getattr(settings.budget, k)) for k in ("summer", "winter", "year")}


def _made_with(hass: HomeAssistant, entry: ConfigEntry, care: Care) -> str:
    return simulate.made_with(F.resolve(entry.options["settings"], home_site(hass)), care)


async def _first_day(hass: HomeAssistant, entities: dict, today: dt.date, tz: dt.tzinfo) -> dt.date | None:
    """The first day a run can start on, by the gauge's history as far back as the page goes."""
    if rain.source(entities) is not rain.Source.GAUGE:
        return None
    all_of_it = sim_report.request({"days": sim_report.DAYS_MAX}, today, Care.NORMAL)
    return sim_report.first_day(await history.rain_since(hass, entities, *sim_report.history_span(all_of_it, tz)),
                                today, tz)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/simulator", **LANGUAGE})
@websocket_api.async_response
async def ws_simulator(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the page can try and choose, and the code its results are compared with."""
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    entry, draft, table = asked
    rt, options = entry.runtime_data, entry.options               # as they are now: the read below may take a while
    today, care, budget = dt_util.now(rt.tz).date(), rt.state.care, rt.settings.budget
    code = _made_with(hass, entry, care)
    first = await _first_day(hass, options["entities"], today, rt.tz)
    got = {
        "entry_id": entry.entry_id, "fields": _fields(draft, rt.settings, care),
        "year": budget.year, "money": _money(rt.settings),
        "manual": MANUAL, "mid_month": Message("sim.note.start_mid_month"),
        "own_rest": [draft.name(z["key"]) for z in draft.zones if z.get("rest_nights") is not None],
        "made_with": code,
        "rain_gauge": rain.source(options["entities"]) is rain.Source.GAUGE,
        "days_max": sim_report.PAGE_DAYS_MAX, "first_day": codec.dump(first),
        "last_day": codec.dump(today - dt.timedelta(days=1)),
        "months": codec.dump(sim_report.months(today, first, budget))}
    connection.send_result(msg["id"], view.render(got, table))


def _change(draft: Draft, settings: dict[str, Any]) -> list[F.Problem]:
    """The settings by path on the draft, page by page as they are saved; what the first page refused is refused for."""
    pages: dict[tuple[str, str | None], dict[str, Any]] = {}
    for path, value in settings.items():
        f = F.field(path)
        pages.setdefault((f.group, path.split(".")[1] if f.per_zone else None), {})[f.key] = value
    return next((e.problems for (page, zone), values in pages.items()
                 if (e := edit(draft, page, zone, values)).problems), [])


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/simulator/apply", vol.Optional("settings", default={}): {str: object},
    vol.Optional("care"): vol.Coerce(Care), vol.Required("made_with"): str,
    vol.Optional("confirm"): vol.Any(None, str), **LANGUAGE})
@websocket_api.async_response
async def ws_apply(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The answer's `status`: saved, refused or ask. `as_run`: nothing had changed since the trial, so its result is
    that of the settings from now on."""
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    entry, draft, table = asked
    rt, typed = entry.runtime_data, msg["settings"]
    now, care = rt.state.care, msg.get("care", rt.state.care)
    before = _values(draft, rt.settings, now)
    unknown = set(typed) - (set(before) - {"care"})
    gone = {path for path in unknown if path.split(".")[::2] == ["zones", "due_mm"]}         # its zone was removed
    if unknown := unknown - gone:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT,
                              f"Not on this page: {', '.join(sorted(unknown))}")
        return
    as_run, left_out = msg["made_with"] == _made_with(hass, entry, now), draft.says_left_out()
    problems = _change(draft, {path: value for path, value in typed.items() if path not in gone})
    refused = [Message("settings.refused.zone_gone")] if gone else [draft.says(problems)] if problems else []
    after = _values(draft, rt.settings, care)
    was = {path: value for path, value in before.items() if value != after[path]}
    stores = bool(set(was) - {"care"})
    says = refused or [
        *([Message("panel.care.yolo")] if "care" in was and care is Care.YOLO else []),
        *([*draft.asks(), *left_out] if stores else []),
        *([] if as_run else [Message("settings.ask.since_run")])] if was else []
    confirm = digest(repr((was, [after[path] for path in was], says))) if was and not refused else None
    status = "refused" if refused else "ask" if confirm != msg.get("confirm") and was else "saved"
    answer = view.render({"status": status, "says": says, "confirm": confirm, "was": was,
                          "money": _money(rt.settings), "as_run": as_run}, table)
    if status == "saved":
        if stores:
            draft.tell_runtime(coverage_accepted=False)
        if "care" in was:                      # after what it says of tonight, and before the state is saved
            rt.set(care=care)
        if stores:
            await async_store(hass, entry, draft)
    connection.send_result(msg["id"], answer)


COMMANDS = (ws_simulator, ws_apply)
