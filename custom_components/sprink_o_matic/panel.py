"""The panel (D-45, F-232): a sidebar page and the websocket commands it reads.

The everyday view is for every user, its presses for those who may control entities; the debug view (the
whole trace, each input, the raw state) only for administrators (D-47). The data is the core's
(`core/view.py`); here it is read, put in the asking user's language (each command's `language`; Home
Assistant's without it) and sent. The page is the built file `panel/panel.js` (made by the release workflow,
not kept in the repository). Without it (a source checkout, or a release before the frontend) there is no
sidebar entry; the commands are there all the same.

Sizes: the everyday view is about 10 kB and is pushed only when its content changes. The debug view (tens
of kB, more as the ledger grows without it) is asked for, on opening and on refresh; the runs ledger
comes paged (`ledger`)."""
from __future__ import annotations

import logging
import pathlib
from typing import Any

import voluptuous as vol
from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from . import words
from .const import DOMAIN, PANEL_URL, SIGNAL_UPDATE
from .core import force as force_mod
from .core import state as S
from .core import view
from .inputs import named

_LOGGER = logging.getLogger(__name__)

URL_PATH = PANEL_URL                                # the page: /sprink-o-matic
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
_SHOWN = f"{DOMAIN}_panel_shown"                    # the title and the address it is in the sidebar with


def built_mtime() -> int | None:
    """When the built file was made (for the URL, so a new build of the same version is fetched again);
    None when there is none."""
    path = FILES / BUILT
    return int(path.stat().st_mtime) if path.is_file() else None


async def async_register(hass: HomeAssistant, version: str) -> None:
    """The commands (once), and the page in the sidebar for every user when the built file is there. As it is
    already, it is left alone: Home Assistant throws an open page away when the panels change, and with it what was
    typed there, so a reload (each save of the settings) must not change them."""
    from . import panel_settings, panel_simulator  # they are built on this module

    if not hass.data.get(_REGISTERED):
        hass.data[_REGISTERED] = True
        for command in (ws_subscribe, ws_words, ws_force, ws_debug, ws_ledger, ws_dismiss, ws_restore,
                        *panel_settings.COMMANDS, *panel_simulator.COMMANDS):
            websocket_api.async_register_command(hass, command)
    if (mtime := await hass.async_add_executor_job(built_mtime)) is None:
        return                                       # no folder to serve either: a checkout has no panel/
    if not hass.data.get(_SERVED) and hass.http is not None:      # no HTTP server (a bare test): nothing
        hass.data[_SERVED] = True
        await hass.http.async_register_static_paths([StaticPathConfig(STATIC, str(FILES), cache_headers=True)])
    title = TITLE.get(hass.config.language.split("-")[0], "Irrigation")
    shown = (title, f"{STATIC}/{BUILT}?v={version}-{mtime}")
    if hass.data.get(_SHOWN) == shown:
        return
    async_unregister(hass)
    await panel_custom.async_register_panel(
        hass, frontend_url_path=URL_PATH, webcomponent_name=ELEMENT, sidebar_title=title,
        sidebar_icon="mdi:sprinkler-variant", module_url=shown[1], require_admin=False, config={},
        handle_safe_area=True)                       # the page's own frame leaves room for a phone's bars
    hass.data[_SHOWN] = shown


@callback
def async_unregister(hass: HomeAssistant) -> None:
    """Out of the sidebar: the entry was removed or disabled, or its setup failed."""
    hass.data.pop(_SHOWN, None)
    frontend.async_remove_panel(hass, URL_PATH, warn_if_unknown=False)


def entry_shown(hass: HomeAssistant) -> ConfigEntry | None:
    """The installation the page shows: a loaded one first, else the one that is reloading or failed."""
    entries = hass.config_entries.async_entries(DOMAIN, include_ignore=False, include_disabled=False)
    return next((e for e in entries if e.state is ConfigEntryState.LOADED), entries[0] if entries else None)


def _runtime(hass: HomeAssistant):
    entry = entry_shown(hass)
    return entry.runtime_data if entry and entry.state is ConfigEntryState.LOADED else None


def _read(hass: HomeAssistant, rt, user: User) -> view.Read:
    """What the view needs from Home Assistant. An entity is known by its unique id, `<entry>_<key>[_<zone>]`.
    What the user may control is Home Assistant's own check, as its services and our actions (actions.py) make it."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), rt.entry_id)
    ids = {e.unique_id: e.entity_id for e in entries if e.disabled_by is None}
    denied = frozenset(e.entity_id for e in entries if not user.permissions.check_entity(e.entity_id, POLICY_CONTROL))
    keys = {"mode": "mode", "budget_care": "budget_care", "cut": "cut", "tank_full": "tank_full"} | {
        f"{k}.{z.key}": f"{k}_{z.key}" for k in ("zone_paused", "zone_skip_tonight", "zone_deficit")
        for z in rt.settings.zones}
    lacks, starting = rt.lacks()
    probes = {p.entity for d in rt.dryness.values() for p in d.probes}
    return view.Read(
        entry_id=rt.entry_id, admin=user.is_admin, acts=len(denied) < len(entries), denied=denied,
        alert=rt.alert_message(), window=rt.shown_window(), dryness=rt.dryness,
        ahead=rt.ahead[0], ahead_from=rt.ahead[1],
        ids={k: ids[u] for k, key in keys.items() if (u := f"{rt.entry_id}_{key}") in ids},
        names=named(hass, probes), force=rt.force_plans,
        refused={w: why for w in force_mod.When if (why := rt.force_refused(w))},
        need=rt.need, warnings=rt.active_warnings(), lacks=lacks, starting=starting, plan_failed=rt.plan_failed,
        rain=rt.rain_now(), night_after=S.regular_after(rt.state, rt.settings, dt_util.now(rt.tz), rt.tz, rt.sun))


def everyday(hass: HomeAssistant, rt, table: dict[str, str], user: User) -> dict:
    now, read = dt_util.now(rt.tz), _read(hass, rt, user)
    try:
        shown = view.everyday(rt.settings, rt.state, now, read)
    except Exception:
        if rt.state.failed is None:
            raise
        shown = view.outline(rt.state, now, read)       # what stops the nights stops the figures too (F-236)
    return view.render(shown, table)


LANGUAGE = {vol.Optional("language"): words.LANGUAGE}


def language(hass: HomeAssistant, msg: dict[str, Any]) -> str:
    return msg.get("language") or hass.config.language


def not_loaded(connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_error(msg["id"], "not_loaded", "Sprink-O-Matic isn't loaded")


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe", **LANGUAGE})
@websocket_api.async_response
async def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The everyday view now, then again whenever its content changes, until the page unsubscribes. While the
    integration reloads (or failed, or was removed) it says so (`loaded` false), and the view comes back by
    itself, with another entry too. The debug view isn't pushed: the page asks for it."""
    if entry_shown(hass) is None:
        not_loaded(connection, msg)
        return
    table = await words.async_table(hass, language(hass, msg))
    last: dict = {}
    unsubs: list = []                                    # to the entry it shows

    @callback
    def send() -> None:
        rt = _runtime(hass)                              # a reload makes a new one; the signal stays the same
        try:
            got = everyday(hass, rt, table, connection.user) if rt else view.UNLOADED
        except Exception:                                # noqa: BLE001 - the page keeps its last view, and stays
            if last.get("failed"):                       # one traceback a subscription, until it works again
                _LOGGER.debug("the panel's view failed again", exc_info=True)
            else:
                _LOGGER.exception("the panel's view failed; the next change sends it again")
            last["failed"] = True
            return
        last["failed"] = False
        content = view.push_key(got)
        if content == last.get("sent"):
            return
        last["sent"] = content
        connection.send_message(websocket_api.event_message(msg["id"], got))

    @callback
    def leave() -> None:
        while unsubs:
            unsubs.pop()()

    @callback
    def follow(change: ConfigEntryChange = ConfigEntryChange.ADDED, changed: ConfigEntry | None = None) -> None:
        """To the entry there is: called now, and when one of ours is added."""
        if change is not ConfigEntryChange.ADDED or changed is not None and changed.domain != DOMAIN:
            return
        leave()
        if (entry := entry_shown(hass)) is not None:
            unsubs.extend((async_dispatcher_connect(hass, f"{SIGNAL_UPDATE}_{entry.entry_id}", send),
                           entry.async_on_state_change(send)))
    follow()
    unfollow = async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, follow)

    @callback
    def stop() -> None:
        unfollow()
        leave()
    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/words", **LANGUAGE})
@websocket_api.async_response
async def ws_words(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The page's own words (`panel.*`), from the tables every other sentence comes from."""
    connection.send_result(msg["id"], view.words(await words.async_messages(hass, language(hass, msg))))


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/force_figures", vol.Required("when"): vol.In([w.value for w in force_mod.When]),
    vol.Required("amount_mm"): vol.All(vol.Coerce(float), vol.Range(
        min=0, max=force_mod.AMOUNT_MAX_MM, min_included=False)),
    **LANGUAGE})
@websocket_api.async_response
async def ws_force(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Force full with an amount (F-233): what it would water and cost, and its press. Nothing is pressed. Each
    call reads the weather forecast, so the page asks once typing has stopped, not at every key."""
    if (rt := _runtime(hass)) is None:
        not_loaded(connection, msg)
        return
    if not view.amount_taken(rt.settings, msg["amount_mm"]):   # the page's own limits, not only the action's
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Not an amount Force full takes")
        return
    table = await words.async_table(hass, language(hass, msg))
    f, when = force_mod.Force(force_mod.Kind.FULL, msg["amount_mm"]), force_mod.When(msg["when"])
    plan = (await rt.async_force_plans({"asked": (f, when)}))["asked"]
    read = _read(hass, rt, connection.user)
    connection.send_result(msg["id"], view.render(view.force_choice(rt.settings, read, f, when, plan), table))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/dismiss", vol.Required("key"): str})
@callback
def ws_dismiss(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Dismiss a warning that holds now, for good (D-62): administrators, as Home Assistant's Ignore."""
    _keyed(hass, connection, msg, "dismiss")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/restore", vol.Required("key"): str})
@callback
def ws_restore(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Take a warning off the dismissed list (D-62): a repair again while it holds."""
    _keyed(hass, connection, msg, "restore")


def _keyed(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any], what: str) -> None:
    if (rt := _runtime(hass)) is None:
        not_loaded(connection, msg)
    elif getattr(rt, what)(msg["key"]):
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, f"No such warning to {what}")


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/debug", **LANGUAGE})
@websocket_api.async_response
async def ws_debug(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The debug view: administrators only. A trace's own words are in English in every language."""
    table = await words.async_table(hass, language(hass, msg))
    if (rt := _runtime(hass)) is None:
        not_loaded(connection, msg)
        return
    now = dt_util.now(rt.tz)
    got = view.debug(rt.settings, rt.state, now, inputs=rt.inputs.read_all(now))
    connection.send_result(msg["id"], view.render(got, table))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ledger",
                                  vol.Optional("offset", default=0): _whole(0, LEDGER_OFFSET_MAX),
                                  vol.Optional("limit", default=100): _whole(1, LEDGER_PAGE_MAX)})
@callback
def ws_ledger(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The booked runs, newest first, a page at a time: administrators only."""
    if (rt := _runtime(hass)) is None:
        not_loaded(connection, msg)
        return
    connection.send_result(msg["id"], view.ledger(rt.state, offset=msg["offset"], limit=msg["limit"]))
