"""The panel (D-45, F-232): a sidebar page and the websocket commands it reads.

The simple view is for every user; the debug view (the whole trace, each input, the raw state) only for
administrators (D-47). The data is the core's (`core/view.py`); here it is read, put in Home Assistant's
language and sent. The page is the built file `panel/panel.js` (made by the release workflow, not kept in
the repository). Without it (a source checkout, or a release before the frontend) there is no sidebar
entry; the commands are there all the same.

Sizes: the simple view is about 1-2 kB and is pushed only when its content changes. The debug view (tens
of kB, more as the ledger grows without it) is asked for, on opening and on refresh; the runs ledger
comes paged (`ledger`)."""
from __future__ import annotations

import pathlib
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .core import view

URL_PATH = "sprink-o-matic"                         # the page: /sprink-o-matic
ELEMENT = "sprink-o-matic-panel"
STATIC = f"/{DOMAIN}/panel"
FILES = pathlib.Path(__file__).parent / "panel"
BUILT = "panel.js"
LEDGER_PAGE_MAX = 500
LEDGER_OFFSET_MAX = 10**6


def _whole(low: int, high: int):
    """A whole number from `low` to `high`; true and false aren't numbers here."""
    def check(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise vol.Invalid("expected a whole number")
        if not low <= value <= high:
            raise vol.Invalid(f"expected {low} to {high}")
        return value
    return check
TITLE = {"es": "Riego"}                              # the sidebar's title by language; English otherwise
_REGISTERED = f"{DOMAIN}_panel_commands"
_SERVED = f"{DOMAIN}_panel_static"


def built_mtime() -> int | None:
    """When the built file was made (for the URL, so a new build of the same version is fetched again);
    None when there is none."""
    path = FILES / BUILT
    return int(path.stat().st_mtime) if path.is_file() else None


async def async_register(hass: HomeAssistant, version: str) -> None:
    """The commands (once), and the page in the sidebar for every user when the built file is there."""
    if not hass.data.get(_REGISTERED):
        hass.data[_REGISTERED] = True
        for command in (ws_simple, ws_debug, ws_ledger, ws_subscribe):
            websocket_api.async_register_command(hass, command)
    if (mtime := await hass.async_add_executor_job(built_mtime)) is None:
        return                                       # no folder to serve either: a checkout has no panel/
    if not hass.data.get(_SERVED) and hass.http is not None:      # no HTTP server (a bare test): nothing
        hass.data[_SERVED] = True
        await hass.http.async_register_static_paths([StaticPathConfig(STATIC, str(FILES), cache_headers=True)])
    title = TITLE.get(hass.config.language.split("-")[0], "Irrigation")
    await panel_custom.async_register_panel(
        hass, frontend_url_path=URL_PATH, webcomponent_name=ELEMENT, sidebar_title=title,
        sidebar_icon="mdi:sprinkler-variant", module_url=f"{STATIC}/{BUILT}?v={version}-{mtime}",
        require_admin=False, config={})


@callback
def async_unregister(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, URL_PATH, warn_if_unknown=False)


def _runtime(hass: HomeAssistant):
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    return entries[0].runtime_data if entries else None


def data(rt, name: str) -> dict:
    """View `name` ('simple' or 'debug'), in Home Assistant's language."""
    now = dt_util.now(rt.tz)
    if name == "simple":
        got = view.simple(rt.settings, rt.state, now, alert=rt.alert_message())
    else:
        got = view.debug(rt.settings, rt.state, now, inputs=rt.inputs.read_all(now))
    return view.render(got, rt.table)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/simple"})
@callback
def ws_simple(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The simple view: for every user."""
    if (rt := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Sprink-O-Matic isn't loaded")
        return
    connection.send_result(msg["id"], data(rt, "simple"))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/debug"})
@callback
def ws_debug(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The debug view: administrators only."""
    if (rt := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Sprink-O-Matic isn't loaded")
        return
    connection.send_result(msg["id"], data(rt, "debug"))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ledger",
                                  vol.Optional("offset", default=0): _whole(0, LEDGER_OFFSET_MAX),
                                  vol.Optional("limit", default=100): _whole(1, LEDGER_PAGE_MAX)})
@callback
def ws_ledger(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The booked runs, newest first, a page at a time: administrators only."""
    if (rt := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Sprink-O-Matic isn't loaded")
        return
    connection.send_result(msg["id"], view.ledger(rt.state, offset=msg["offset"], limit=msg["limit"]))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The simple view now, then again whenever its content changes, until the panel unsubscribes. The
    debug view isn't pushed: the panel asks for it."""
    if (rt := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_loaded", "Sprink-O-Matic isn't loaded")
        return
    last: dict = {}

    @callback
    def send() -> None:
        if (now_rt := _runtime(hass)) is None:       # a reload makes a new runtime; the signal stays the same
            return
        got = data(now_rt, "simple")
        content = view.push_key(got)
        if content == last.get("sent"):
            return
        last["sent"] = content
        connection.send_message(websocket_api.event_message(msg["id"], got))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, rt.signal, send)
    connection.send_result(msg["id"])
    send()
