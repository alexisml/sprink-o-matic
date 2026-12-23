"""The simulator in Home Assistant (F-217): the integration's own rules replayed over the recorder's history.

Safe by construction, not by care:
- It imports neither the runtime nor the actuator nor the notifier (a test checks this in a fresh
  interpreter), so nothing here can reach a valve or send a message.
- It works on copies: the live state goes through the codec into a new one, and the overrides are set
  into a deep copy of the entry's options. The live state and its store are never written.
- Its report has its own store key; the only entity it changes is the simulation sensor.

The run happens in the executor and asks once a simulated day whether to stop: on unload, when Home
Assistant stops, and at the deadline. One run at a time, for all entries (C-8).
"""
from __future__ import annotations

import asyncio
import copy
import dataclasses
import datetime as dt
import threading
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import history, sun, words
from .config_flow import home_site
from .const import DOMAIN
from .core import codec, messages, rain, sim, sim_report
from .core import fields as F
from .core import state as S
from .core.model import Care, Settings

DATA = f"{DOMAIN}_simulation"
STORE_VERSION = 1
DEADLINE_S = 30.0            # a year takes about a second


def signal(entry_id: str) -> str:
    return f"{DOMAIN}_simulation_{entry_id}"


def store_key(entry_id: str) -> str:
    return f"{DOMAIN}.{entry_id}.simulation"


class Simulations:
    """The last report of each entry, the one-at-a-time lock and the stop flags of running jobs."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.reports: dict[str, sim_report.Report] = {}
        self.running: dict[str, threading.Event] = {}

    def stop(self, entry_id: str | None = None) -> None:
        for k, ev in self.running.items():
            if entry_id is None or k == entry_id:
                ev.set()


def simulations(hass: HomeAssistant) -> Simulations:
    return hass.data.setdefault(DATA, Simulations())


async def async_load(hass: HomeAssistant, entry_id: str) -> None:
    """The entry's last report, from its own store."""
    saved = await Store(hass, STORE_VERSION, store_key(entry_id)).async_load()
    if saved:
        try:
            simulations(hass).reports[entry_id] = codec.load(sim_report.Report, saved, strict=False)
        except (KeyError, TypeError, ValueError):
            pass                                  # a report from an older version: the next run replaces it


async def async_remove(hass: HomeAssistant, entry_id: str) -> None:
    """The entry's last report, from memory and its store. After any run still ending (the unload before
    this stopped it), so no run writes the store once it is gone."""
    sims = simulations(hass)
    async with sims.lock:
        sims.reports.pop(entry_id, None)
        await Store(hass, STORE_VERSION, store_key(entry_id)).async_remove()


# ---- a run ------------------------------------------------------------------------------------

def _invalid(key: str, **placeholders: Any) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key,
                                  translation_placeholders={k: str(v) for k, v in placeholders.items()})


def _failed(key: str, **placeholders: Any) -> HomeAssistantError:
    return HomeAssistantError(translation_domain=DOMAIN, translation_key=key,
                              translation_placeholders={k: str(v) for k, v in placeholders.items()})


def entry_for(hass: HomeAssistant, entry_id: str) -> ConfigEntry:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise _invalid("sim_no_entry", entry=entry_id)
    return entry


def request(data: dict, today: dt.date, care: Care) -> sim_report.Request:
    """The action's (or the websocket's) fields as a request; the limits are the core's."""
    try:
        return sim_report.request(data, today, care.value)
    except sim_report.Refused as err:
        raise _invalid(err.key, **err.placeholders) from err


async def async_simulate(hass: HomeAssistant, entry_id: str, data: dict) -> sim_report.Report:
    """Run the simulator for an entry, store and show its report, and return it."""
    sims = simulations(hass)
    if sims.lock.locked():
        raise _failed("sim_busy")
    async with sims.lock:
        entry = entry_for(hass, entry_id)
        live = codec.load(S.State, codec.dump(entry.runtime_data.state), strict=False)    # a copy, never the state
        options = copy.deepcopy(dict(entry.options))
        tz = dt_util.get_time_zone(hass.config.time_zone)
        req = request(data, dt_util.now(tz).date(), live.care)
        base = F.resolve(options["settings"], home_site(hass))        # an empty site: HA's location (F-222)
        try:
            settings = Settings.from_dict(F.override(base, req.settings, new_only=True) if req.settings else base)
        except F.Refused as err:              # in words, in Home Assistant's language
            raise _invalid("sim_settings", error=messages.render(sim_report.refusal(err.problems),
                                                                 entry.runtime_data.table)) from err
        except (KeyError, TypeError, ValueError) as err:
            raise _invalid("sim_settings", error=err) from err
        own = Settings.from_dict(base)
        entities = options["entities"]
        try:
            sim_report.replayable(entities)
        except sim_report.Refused as err:
            raise _invalid(err.key, **err.placeholders) from err
        stop = sims.running[entry_id] = threading.Event()   # before the read: an unload during it stops the run
        late = []

        def deadline(_now) -> None:
            late.append(True)
            stop.set()
        cancel = async_call_later(hass, DEADLINE_S, deadline)    # the limit counts the read too
        try:
            inputs, gust = await _inputs(hass, entities, req, tz)
            if stop.is_set():
                raise sim.Stopped
            report = await hass.async_add_executor_job(_run, settings, own, inputs, req, gust, live.runs, tz, stop,
                                                       dt_util.now(tz), base)
            if entry.state is not ConfigEntryState.LOADED:    # unloaded or removed after the last day
                raise sim.Stopped
        except sim.Stopped:
            raise _failed("sim_too_long", seconds=int(DEADLINE_S)) if late else _failed("sim_stopped") from None
        finally:
            cancel()
            sims.running.pop(entry_id, None)
        sims.reports[entry_id] = report
        await Store(hass, STORE_VERSION, store_key(entry_id)).async_save(codec.dump(report))
        async_dispatcher_send(hass, signal(entry_id))
        return report


async def _inputs(hass: HomeAssistant, entities: dict, req: sim_report.Request,
                  tz: dt.tzinfo) -> tuple[sim.Inputs, str]:
    """Everything the run reads, gathered on the event loop: the executor job touches pure data only."""
    first, last = sim_report.history_span(req, tz)
    got = await history.values(hass, entities, first, last)
    if not any(got.values()):
        raise _invalid("sim_no_statistics", start=req.start)
    rows = history.hour_rows(got, first, last, source=rain.source(entities), forecast_mm=None)
    gusts, winds = await history.extremes(hass, entities, first, last)
    table = sun.days(hass, req.start - dt.timedelta(days=2), req.start + dt.timedelta(days=req.days + 2))
    return sim_report.inputs(rows, gusts, winds, entities=entities, request=req, sun=table)


def _run(settings: Settings, own: Settings, inputs: sim.Inputs, req: sim_report.Request, gust: str,
         ledger: tuple, tz: dt.tzinfo, stop: threading.Event, as_of: dt.datetime, base: dict) -> sim_report.Report:
    """In the executor: the run and its report, from pure data only."""
    result = sim.run(sim.replayed(settings), inputs, first=req.start, days=req.days, tz=tz, accounting=req.accounting,
                     traces=req.traces, stop=stop.is_set, care=Care(req.care))
    return sim_report.build(result, dataclasses.replace(req, gust=gust), settings=own, as_of=as_of, base=base,
                            real_runs=ledger, ran=settings)


# ---- what is shown ----------------------------------------------------------------------------

def notes(report: sim_report.Report, table: dict[str, str]) -> list[str]:
    return [messages.render(m, table) for m in sim_report.note_messages(report)]


def response(report: sim_report.Report, table: dict[str, str]) -> dict:
    """The action's response: no night traces (scripts and automation traces keep it); notes in words first."""
    return codec.dump(sim_report.response(report)) | {"notes": notes(report, table), "note_keys": list(report.notes)}


def whole(report: sim_report.Report, table: dict[str, str]) -> dict:
    """For the panel: everything, its notes in words."""
    return codec.dump(report) | {"notes": notes(report, table), "note_keys": list(report.notes)}


def summary(report: sim_report.Report, table: dict[str, str]) -> dict:
    """For the sensor's attributes and diagnostics: no day rows."""
    d = codec.dump(report)
    return {"as_of": d["as_of"], "period": d["period"], "notes": notes(report, table)} | {
        k: d[k] for k in ("totals", "real", "settings_changed", "request")} | {
        "gaps": {k: v for k, v in d["gaps"].items() if k != "days"}}


# ---- the action and the websocket --------------------------------------------------------------

FIELDS = ("start", "days", "settings", "care", "accounting", "forecast", "traces")


async def async_setup(hass: HomeAssistant) -> None:
    """Once, at the first entry: the admin-only action, the admin-only websocket commands, and the stop
    of any running job when Home Assistant stops."""
    if hass.data.get(f"{DATA}_setup"):
        return
    hass.data[f"{DATA}_setup"] = True
    import voluptuous as vol
    from homeassistant.components import websocket_api
    from homeassistant.helpers import config_validation as cv
    from homeassistant.helpers.service import async_register_admin_service

    fields = {
        vol.Optional("start"): cv.date,
        vol.Optional("days"): vol.All(vol.Coerce(int), vol.Range(1, sim_report.DAYS_MAX)),
        vol.Optional("settings"): dict, vol.Optional("care"): vol.In([c.value for c in Care]),
        vol.Optional("accounting"): vol.In([a.value for a in sim.Accounting]),
        vol.Optional("forecast"): vol.In(["none", "perfect"]), vol.Optional("traces"): cv.boolean,
    }

    async def handle(call: ServiceCall) -> dict | None:
        entry_id = call.data["config_entry_id"]
        report = await async_simulate(hass, entry_id, {k: call.data[k] for k in FIELDS if k in call.data})
        return response(report, entry_for(hass, entry_id).runtime_data.table) if call.return_response else None

    async_register_admin_service(hass, DOMAIN, "simulate", handle,
                                 vol.Schema({vol.Required("config_entry_id"): cv.string} | fields),
                                 SupportsResponse.OPTIONAL)

    language = {vol.Optional("language"): words.LANGUAGE}

    async def table(msg: dict) -> dict[str, str]:
        return await words.async_table(hass, msg.get("language") or hass.config.language)

    @websocket_api.require_admin
    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/simulate",
                                      vol.Required("entry_id"): str} | fields | language)
    @websocket_api.async_response
    async def ws_simulate(hass: HomeAssistant, connection, msg: dict) -> None:
        """A run, and its whole report; an error in the asking user's language."""
        said = await table(msg)
        try:
            report = await async_simulate(hass, msg["entry_id"], {k: msg[k] for k in FIELDS if k in msg})
        except HomeAssistantError as err:
            connection.send_error(msg["id"], err.translation_key or "simulation_failed", words.error(err, said))
            return
        connection.send_result(msg["id"], whole(report, said))

    @websocket_api.require_admin
    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/simulation",
                                      vol.Required("entry_id"): str} | language)
    @websocket_api.async_response
    async def ws_simulation(hass: HomeAssistant, connection, msg: dict) -> None:
        """The last report, and whether a run is under way."""
        sims, said = simulations(hass), await table(msg)
        report = sims.reports.get(msg["entry_id"])
        connection.send_result(msg["id"], {"running": msg["entry_id"] in sims.running,
                                           "report": report and whole(report, said)})

    @websocket_api.require_admin
    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/simulate_stop", vol.Required("entry_id"): str})
    @callback
    def ws_stop(hass: HomeAssistant, connection, msg: dict) -> None:
        """Ends the run under way at its next day; the last report stays."""
        sims = simulations(hass)
        connection.send_result(msg["id"], {"stopping": msg["entry_id"] in sims.running})
        sims.stop(msg["entry_id"])

    websocket_api.async_register_command(hass, ws_simulate)
    websocket_api.async_register_command(hass, ws_simulation)
    websocket_api.async_register_command(hass, ws_stop)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, on_stop(simulations(hass)))


def on_stop(sims: Simulations):
    """When Home Assistant stops, every running job ends at its next day. Runs on the event loop."""
    @callback
    def stop(_event) -> None:
        sims.stop()
    return stop
