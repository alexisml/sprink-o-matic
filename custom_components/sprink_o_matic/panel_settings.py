"""The panel's settings view (F-232, D-45): its four websocket commands, for administrators only (Q-104).

Nothing is decided here: a page's fields are the rows of the settings table (`core/fields.py`) and of the inputs'
(`core/input_table.py`), what is refused and stored is the draft's (`settings_edit.py`, Configure's too), tonight's
plan is the planner's, and the labels and help are Configure's own translations.

- `settings/get`: the pages and the zones; with `page` (and `zone`), that page's fields and values.
- `settings/check`: what changes to a page would be refused for, and what saving them would ask.
- `settings/preview`: the next night's plan as it is, and with them.
- `settings/save`: checks again and stores, and the entry reloads. A page changed elsewhere since it was read (`seen`)
  is `stale`, and nothing is stored. What must be asked first comes back with a `confirm` code; sent again with it, it
  is stored. The code stands for what was asked: if that changed meanwhile (another force pressed), it asks again.

A field's key is its setting's; an input's is `entities.<key>`. Only the fields changed are sent, onto the settings
as stored now, so a page older than the integration can't empty a field it doesn't know. As in a form, a value is
refused for what the change adds, never for what another page has had wrong since before: two such pages would
otherwise lock each other."""
from __future__ import annotations

import dataclasses
import json
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from . import words
from .const import DOMAIN
from .core import coverage, input_table, messages, soil, view
from .core import fields as F
from .core.messages import Message, Name, figure
from .core.model import Settings
from .panel import LANGUAGE, entry_shown, language, not_loaded
from .settings_edit import Draft, digest, home_site, window_says, zone_of

INPUTS = F.INPUTS
MANUAL = "https://github.com/alexisml/sprink-o-matic/blob/main/docs/manual/setup.md"
NOTIFY = {"notify_action": "action", "notify_data": "data"}          # the safety message (D-51): key -> kind
INPUT = "entities."                                   # what an input's key starts with


# ---- a page ---------------------------------------------------------------------------------------

def _specs(page: str) -> tuple[input_table.Input, ...]:
    """The inputs a page shows beside its settings."""
    return input_table.ZONE if page == "zones" else tuple(i for i in input_table.GLOBAL if i.page == page)


def _said(step: str, key: str) -> dict[str, Name]:
    form = f"options.step.{step}"
    return {"label": Name(f"{form}.data.{key}"), "help": Name(f"{form}.data_description.{key}")}


def setting(draft: Draft, f: F.Field, zone: str | None) -> dict:
    """A setting as a page types it: what is stored, its limits and Configure's words."""
    default = None if f.group == "site" else F.default(f)            # the site's is said in words: Home Assistant's
    value = F.get(draft.settings, f.path) if f.group == "site" else F.shown(draft.settings, f, zone)
    return {"key": f.key, "kind": f.kind, "value": value, "default": default,
            "changed": value is not None if f.group == "site" else value != default,
            "low": f.low, "high": f.high, "above_low": f.above_low, "unit": f.unit, "required": f.required,
            "nullable": f.nullable, "advanced": f.advanced, "choices": [
                {"value": c, "label": Name(f"selector.{f.key}.options.{c or 'none'}"),
                 "says": Message(says) if (says := f"settings.option.{f.key}.{c}") in messages.EN else None}
                for c in (None, *f.choices)]
            if f.choices else None, **_said("zone_settings" if f.per_zone else f.group, f.key)}


def _inputs(draft: Draft, page: str, zone: str | None) -> list[dict]:
    step, given = ("zone", draft.inputs(zone) if zone else {}) if page == "zones" else (INPUTS, draft.inputs())
    rows = [{"key": i.key, "kind": "entity", "domains": i.domains, "multiple": i.multiple, "required": i.required,
             "advanced": i.advanced} for i in _specs(page)]
    if page == INPUTS:
        rows += [{"key": k, "kind": kind, "required": False, "advanced": False} for k, kind in NOTIFY.items()]
    return [r | {"key": INPUT + r["key"], "value": given.get(r["key"]), "changed": bool(given.get(r["key"])),
                 **_said(step, r["key"])} for r in rows]


def _title(page: str) -> Name | Message:
    return Message("settings.inputs") if page == INPUTS else Name(f"options.step.{page}.title")


def _named(page: str) -> dict:
    return {"title": _title(page), "about": Message(f"settings.about.{page}")}


def page_of(draft: Draft, page: str, zone: str | None = None) -> dict:
    """A page as it is stored: its fields in table order, and `seen`, which stands for their values. `zones` with
    no `zone`: a new one's."""
    settings = [] if page == INPUTS else [setting(draft, f, zone) for f in draft.fields(page)]
    rows = settings + _inputs(draft, page, zone)
    values = json.dumps({r["key"]: r["value"] for r in rows}, sort_keys=True, default=str)
    more = {"says": Message(f"settings.more.{page}"), "manual": f"{MANUAL}#{F.PAGES[page].manual}"}
    return {"page": page, "zone": zone, **_named(page), "more": more if F.PAGES[page].more else None,
            "fields": rows, "says": _says(draft, page), "seen": digest(values)}


def _says(draft: Draft, page: str) -> list[Message]:
    """What a page says of its values as a whole."""
    if page == "site":
        used = F.resolve(draft.settings, home_site(draft.hass))["site"]
        return [Message("settings.site", {k: figure(used[k], "g") for k in ("latitude", "longitude", "elevation_m")})]
    if page == "waits":
        return soil.says(draft.settings)
    return window_says(draft.hass, draft.settings) if page == "window" else []


# ---- a change -------------------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Edit:
    """A page's changes on a draft, before anything is stored."""

    draft: Draft
    page: str
    zone: str | None                          # a new zone's key too
    problems: list[F.Problem]
    asks: list[Message] = dataclasses.field(default_factory=list)
    short: bool = False                       # it leaves the coverage short: saved, that warning is accepted (D-62)

    @property
    def confirm(self) -> str | None:
        return digest(repr(self.asks)) if self.asks else None

    def result(self) -> dict:
        return {"problems": [self._problem(p) for p in self.problems], "asks": self.asks, "confirm": self.confirm,
                "changed": not self.problems and self.draft.changed, "zone": self.zone,
                "says": [] if self.problems else _says(self.draft, self.page)}

    def _problem(self, p: F.Problem) -> dict:
        """By the field of this page it is about; None: the page as a whole, or another page (a zone's: named)."""
        parts, said, zone = p.path.split("."), F.reason(p), zone_of(p)
        try:
            key = INPUT + parts[-1] if parts[0] == "entities" else F.field(p.path).key
        except ValueError:
            key = None
        here = {r["key"] for r in page_of(self.draft, self.page, self.zone)["fields"]}
        if zone not in (None, self.zone):
            key, said = None, Message("verdict", {"zone": self.draft.name(zone), "why": said})
        return {"key": key if key in here else None, "says": said}


def edit(draft: Draft, page: str, zone: str | None, values: dict[str, Any]) -> Edit:
    """The page's changed `values`, by field key, on the draft."""
    given = {k.removeprefix(INPUT): v for k, v in values.items() if k.startswith(INPUT)}
    typed = {k: v for k, v in values.items() if not k.startswith(INPUT)}
    had, asks, short = draft.together(), draft.says_left_out(), None        # what is stored and Save would lose
    if page != INPUTS:
        shown = {f["key"]: f["value"] for f in page_of(draft, page, zone)["fields"] if not f["key"].startswith(INPUT)}
        change = draft.change(page, shown | typed, zone)
        if change.problems:
            return Edit(draft, page, zone or change.zone, change.problems)
        if far := draft.site_far(change):
            asks.append(far)
        if short := draft.coverage_short(change):
            asks += coverage.says(short)
        draft.take(change)
        if zone is None and change.zone:              # a new zone: every required input of it is asked
            given = {i.key: None for i in _specs(page) if i.required} | given
        zone = change.zone
    problems = draft.change_inputs(given, zone) if given else []
    if not problems:
        problems = [p for p in draft.together() if p not in had]
    if problems:
        return Edit(draft, page, zone, problems)
    return Edit(draft, page, zone, [], [*draft.asks(), *asks], short is not None)


async def async_store(hass: HomeAssistant, entry: ConfigEntry, draft: Draft) -> None:
    changed = draft.changed                    # if not, stored in the short form all the same, as by Configure
    hass.config_entries.async_update_entry(entry, options=draft.options())
    if changed:
        await hass.config_entries.async_reload(entry.entry_id)


# ---- the commands ---------------------------------------------------------------------------------

PAGE = {vol.Required("page"): vol.In(list(F.PAGES)), vol.Optional("zone"): vol.Any(None, str)}
CHANGE = {**PAGE, vol.Required("values"): {str: object}, **LANGUAGE}


async def asked_for(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
                 ) -> tuple[ConfigEntry, Draft, dict[str, str]] | None:
    """The entry, its draft as stored now and the words; None once the refusal is sent. Nothing awaits after it,
    so what is checked is what is stored."""
    table = await words.async_table(hass, language(hass, msg), words.NAMED + words.EDITED)
    entry = entry_shown(hass)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        not_loaded(connection, msg)
        return None
    draft, page, zone = Draft.of(hass, entry), msg.get("page"), msg.get("zone")
    if zone is not None and (page != "zones" or zone not in {z["key"] for z in draft.zones}):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No such zone")
        return None
    if unknown := set(msg.get("values", ())) - {f["key"] for f in page_of(draft, page, zone)["fields"]} \
            if page else None:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT,
                              f"Not on this page: {', '.join(sorted(unknown))}")
        return None
    return entry, draft, table


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/get",
                                  vol.Optional("page"): vol.In(list(F.PAGES)),
                                  vol.Optional("zone"): vol.Any(None, str), **LANGUAGE})
@websocket_api.async_response
async def ws_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    _, draft, table = asked
    got = {"pages": [{"page": p, **_named(p)} for p in F.PAGES],
           "zones": [{"key": z["key"], "name": z.get("name") or z["key"]} for z in draft.zones],
           "page": page_of(draft, msg["page"], msg.get("zone")) if "page" in msg else None}
    connection.send_result(msg["id"], view.render(got, table))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/check", **CHANGE})
@websocket_api.async_response
async def ws_check(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    _, draft, table = asked
    got = edit(draft, msg["page"], msg.get("zone"), msg["values"])
    connection.send_result(msg["id"], view.render(got.result(), table))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/settings/preview", **CHANGE})
@websocket_api.async_response
async def ws_preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Each call reads the weather forecast, so the page asks when told to, not at every key. The inputs changed
    can't be in it (a sensor just chosen has no hours counted yet): then `note` says so, and there is no plan."""
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    entry, draft, table = asked
    rt, got = entry.runtime_data, edit(draft, msg["page"], msg.get("zone"), msg["values"])
    plans = note = None
    if input_table.changed(rt.entities, draft.entities) & input_table.PLANNED:
        note = Message("settings.preview.inputs")
    elif not got.problems:
        settings = Settings.from_dict(F.resolve(draft.settings, home_site(hass)))
        now, then = await rt.async_preview(settings)
        plans = {"now": {"night": now.summary.night.isoformat(), **view.figures(rt.settings, now)},
                 "changed": {"night": then.summary.night.isoformat(), **view.figures(settings, then)}}
    connection.send_result(msg["id"], view.render(got.result() | {"plans": plans, "note": note}, table))


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/settings/save", **PAGE, **LANGUAGE,
    vol.Optional("values", default={}): {str: object},
    vol.Optional("action", default="set"): vol.In(["set", "up", "remove"]),
    vol.Optional("seen"): str, vol.Optional("confirm"): vol.Any(None, str)})
@websocket_api.async_response
async def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """`action`: `up` and `remove` are a zone's. The answer's `status`: saved, refused, ask or stale."""
    if (asked := await asked_for(hass, connection, msg)) is None:
        return
    entry, draft, table = asked
    page, zone, action = msg["page"], msg.get("zone"), msg["action"]
    new = page == "zones" and zone is None
    if action != "set" and (page != "zones" or new) or not new and "seen" not in msg:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "A zone to move or remove, and `seen`")
        return

    def send(status: str, got: Edit | None = None) -> None:
        connection.send_result(msg["id"], view.render({"status": status} | (got.result() if got else {}), table))
    if not new and page_of(draft, page, zone)["seen"] != msg["seen"]:
        send("stale")
        return
    if action == "set":
        got = edit(draft, page, zone, msg["values"])
    else:
        gone = [Message("settings.ask.remove", {"zone": draft.name(zone)})] if action == "remove" else []
        left_out = draft.says_left_out()
        problems = draft.remove_zone(zone) if gone else draft.move_up(zone) or []
        got = Edit(draft, page, zone, problems, [] if problems else gone + left_out + draft.asks())
    if got.problems:
        send("refused", got)
    elif got.confirm != msg.get("confirm") and got.asks:
        send("ask", got)
    else:
        answer = view.render({"status": "saved"} | got.result(), table)
        draft.tell_runtime(coverage_accepted=got.short)
        await async_store(hass, entry, draft)
        connection.send_result(msg["id"], answer)


COMMANDS = (ws_get, ws_check, ws_preview, ws_save)
