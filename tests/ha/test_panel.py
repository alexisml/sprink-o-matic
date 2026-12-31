"""The panel (D-45, D-47): in the sidebar for every user; the everyday view for all, debug for administrators.

The commands go through a real websocket connection object (its dispatch, schemas and admin check),
without the network: the end-to-end world moves the clock, which a live socket wouldn't survive."""
import datetime as dt
import json
import logging

import pytest
from homeassistant.components import websocket_api
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.websocket_api import commands
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import EVENT_PANELS_UPDATED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.json import json_bytes
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_capture_events

from custom_components.sprink_o_matic import panel, words
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import messages, view
from custom_components.sprink_o_matic.core import state as S
from tests.conftest import plain

from .harness import World


class Client:
    """A websocket connection as `user`, recording what it is sent (as JSON, the way it goes out), its figures as text
    unless `marked`."""

    marked = False

    def __init__(self, hass: HomeAssistant, user):
        self.got: list[dict] = []
        self.conn = ActiveConnection(logging.getLogger(__name__), hass, self._send, user, None, None)
        self.id = 0

    def _send(self, m):
        raw = m if isinstance(m, (bytes, str)) else json_bytes(m)
        self.got.append(json.loads(raw) if self.marked else plain(json.loads(raw)))

    async def ask(self, hass: HomeAssistant, **msg) -> dict:
        self.id += 1
        self.conn.async_handle({"id": self.id, **msg})
        await hass.async_block_till_done(wait_background_tasks=True)      # an async command is one
        return next(m for m in self.got if m["id"] == self.id and m["type"] == "result")

    def events(self, sub: int) -> list[dict]:
        return [m["event"] for m in self.got if m["id"] == sub and m["type"] == "event"]


async def _users(hass: HomeAssistant):
    commands.async_register_commands(hass, websocket_api.async_register_command)     # its own: unsubscribe_events
    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    user = await hass.auth.async_create_user("User", group_ids=["system-users"])
    return Client(hass, admin), Client(hass, user)


@pytest.fixture
def built(monkeypatch, tmp_path):
    """A built panel file, as the release zip has it."""
    (tmp_path / panel.BUILT).write_text("// built")
    monkeypatch.setattr(panel, "FILES", tmp_path)
    return tmp_path


async def test_the_panel_is_in_the_sidebar_for_everyone_and_goes_with_the_entry(hass: HomeAssistant, world: World,
                                                                                 options, built):
    await world.install(options)
    p = hass.data[DATA_PANELS][panel.URL_PATH]
    assert p.require_admin is False and p.sidebar_title == "Irrigation" and p.sidebar_icon == "mdi:sprinkler-variant"
    assert p.config["_panel_custom"]["name"] == panel.ELEMENT
    assert p.config["_panel_custom"]["handle_safe_area"]           # else a phone's own bars are left room for twice
    url = p.config["_panel_custom"]["module_url"]
    assert url.startswith(f"{panel.STATIC}/{panel.BUILT}?v=") and str(int((built / panel.BUILT).stat().st_mtime)) in url
    assert await hass.config_entries.async_remove(world.entry.entry_id)
    assert panel.URL_PATH not in hass.data[DATA_PANELS]


async def test_an_open_page_outlives_a_reload(hass: HomeAssistant, world: World, options, built):
    """Home Assistant throws an open page away whenever the panels change, with what was typed on it: saving the
    settings reloads, and changes none. Another title does, and disabling the entry takes the page away."""
    await world.install(options)
    changed = async_capture_events(hass, EVENT_PANELS_UPDATED)
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    assert await hass.config_entries.async_unload(world.entry.entry_id)              # failed, or on its way back
    assert changed == [] and panel.URL_PATH in hass.data[DATA_PANELS]
    hass.config.language = "es"
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    assert hass.data[DATA_PANELS][panel.URL_PATH].sidebar_title == "Riego"
    await hass.config_entries.async_set_disabled_by(world.entry.entry_id, ConfigEntryDisabler.USER)
    assert panel.URL_PATH not in hass.data[DATA_PANELS]
    await hass.config_entries.async_set_disabled_by(world.entry.entry_id, None)
    assert panel.URL_PATH in hass.data[DATA_PANELS]


async def test_without_a_built_file_there_is_no_sidebar_entry(hass: HomeAssistant, world: World, options,
                                                                monkeypatch, tmp_path):
    """A source checkout, or a release before the frontend: no page that only says it isn't built. The
    commands are there all the same."""
    monkeypatch.setattr(panel, "FILES", tmp_path)
    await world.install(options)
    assert panel.URL_PATH not in hass.data.get(DATA_PANELS, {})
    admin, _ = await _users(hass)
    assert (await admin.ask(hass, type="sprink_o_matic/subscribe"))["success"]
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    assert not (panel.FILES / "not_built.js").exists()


async def test_the_sidebar_title_is_in_home_assistants_language(hass: HomeAssistant, world: World, options, built):
    hass.config.language = "es-419"
    await world.install(options)
    assert hass.data[DATA_PANELS][panel.URL_PATH].sidebar_title == "Riego"


async def test_the_debug_views_inputs_are_what_read_all_gives(hass: HomeAssistant, world: World, options):
    """The fixture's input rows have the real shape: the same keys, a list per input."""
    from tests.core.test_view import INPUTS
    await world.install(options)
    real = world.rt.inputs.read_all(dt_util.now(world.tz))
    assert all(isinstance(rows, list) and rows for rows in real.values())
    keys = {k for rows in real.values() for r in rows for k in r}
    assert keys == {k for rows in INPUTS.values() for r in rows for k in r}
    admin, _ = await _users(hass)
    d = (await admin.ask(hass, type="sprink_o_matic/debug"))["result"]
    assert set(d["inputs"]) == set(real) and d["inputs"]["wind"][0]["entity"] == real["wind"][0]["entity"]


def _listeners(hass: HomeAssistant, world: World) -> list[int]:
    """Who listens to the runtime's updates, to the entry's state, and to entries coming and going."""
    from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED
    from homeassistant.helpers.dispatcher import DATA_DISPATCHER
    d = hass.data[DATA_DISPATCHER]
    return [len(d.get(world.rt.signal, {})), len(world.entry._on_state_change or []),
            len(d.get(SIGNAL_CONFIG_ENTRY_CHANGED, {}))]


async def _press(hass: HomeAssistant, action: dict) -> None:
    """As the page does. The harness's fake controller has taken `switch.turn_on` and `turn_off`, so a switch of
    ours is reached at its entity."""
    call = action["call"]
    if call["domain"] == "switch":
        switch = hass.data["entity_components"]["switch"].get_entity(call["data"]["entity_id"])
        await getattr(switch, f"async_{call['service']}")()
    else:
        await hass.services.async_call(call["domain"], call["service"], call["data"], blocking=True)
    await hass.async_block_till_done()


async def _view(hass: HomeAssistant, client: Client, **msg) -> dict:
    assert (await client.ask(hass, type="sprink_o_matic/subscribe", **msg))["success"]
    return client.events(client.id)[-1]


def _actions(obj) -> list[dict]:
    from tests.core.test_view import actions
    return actions(obj)


async def test_the_everyday_view_for_every_user(hass: HomeAssistant, world: World, options):
    await world.install(options)
    admin, user = await _users(hass)
    v = await _view(hass, user)
    assert v["version"] == view.PANEL_VERSION and [z["key"] for z in v["zones"]] == ["lawn", "verge"]
    assert v["mode"] == {"value": "dry_run", "label": "Dry run", "choices": None,
                         "says": messages.EN["panel.mode.dry_run"]} and v["admin"] is False
    assert v["entry_id"] == world.entry.entry_id and v["tonight"]["window"]["start"] is not None
    v = await _view(hass, admin)
    assert v["admin"] is True and [c["action"]["label"] for c in v["mode"]["choices"]] == ["Off", "Dry run", "Live"]


async def test_the_live_view_has_the_recorded_scenes_shape(hass: HomeAssistant, world: World, options):
    """The page's tests draw recorded scenes; a real install gives nothing they don't have."""
    from tests.core.test_view import _keys
    from tests.recorded import FIXTURES
    await world.install(options)
    admin, _ = await _users(hass)
    recorded = {k for scene in (FIXTURES / "en").glob("*.json") for k in _keys(json.loads(scene.read_text()))}
    assert _keys(await _view(hass, admin)) <= recorded


@pytest.mark.parametrize(("language", "names"), [("en", {"dry_run": "Dry run", "off": "Off"}),
                                                  ("es", {"dry_run": "Simulacro", "off": "Apagado"})])
async def test_home_names_the_mode_at_every_minute_of_a_night(hass: HomeAssistant, world: World, options, language,
                                                             names):
    """From before the night to its next plan, with a Cut in it and the change to Off: no minute without it (D-71)."""
    await world.install(options, language=language)
    user = (await _users(hass))[1].conn.user                       # who has nowhere else to read it
    table = await words.async_table(hass, language)
    seen = set()
    for minute in range(9 * 60):
        if minute == 60 * 5:
            await hass.services.async_call("select", "select_option", {
                "entity_id": "select.sprink_o_matic_mode", "option": "off"}, blocking=True)
        tonight = panel.everyday(hass, world.rt, table, user)["tonight"]
        mode = world.rt.state.mode.value
        assert (tonight["doing"] or "").startswith(names[mode]), (dt_util.now(world.tz), mode, tonight)
        seen.add((mode, tonight["plan"], tonight["under_way"]))
        if tonight["under_way"] and minute % 30 == 29 and mode == "dry_run":
            await hass.services.async_call("button", "press", {"entity_id": "button.sprink_o_matic_cut"}, blocking=True)
        await world.minutes(1)
    assert {("dry_run", True, False), ("dry_run", False, True), ("dry_run", False, False), ("off", True, False)} <= seen


async def test_every_press_is_one_home_assistant_takes(hass: HomeAssistant, world: World, options):
    """Each action names a service that is registered and an entity that is there, and the press does it."""
    await world.install(options)
    admin, user = await _users(hass)
    v = await _view(hass, admin)
    presses = _actions(v)
    assert len(presses) == 3 + 5 + 1 + 4 + 4                 # modes, cares, tank full, two zones' two, force
    for a in presses:
        call = a["call"]
        assert hass.services.has_service(call["domain"], call["service"]), call
        assert a["refused"] is None and (ent := call["data"].get("entity_id", "")) is not None
        assert not ent or hass.states.get(ent) is not None, ent

    async def press(action) -> dict:
        await _press(hass, action)
        return admin.events(admin.id)[-1]
    v = await press(v["zones"][0]["skip"])
    assert v["zones"][0]["skipped"] is True and v["zones"][0]["skip"]["label"] == "Don't skip"
    v = await press(v["zones"][0]["skip"])
    assert v["zones"][0]["skipped"] is False
    v = await press(v["force"]["choices"][3]["press"])
    assert v["force"]["set"]["label"] == "Force full" and v["tonight"]["forced"] is True
    v = await press(v["force"]["set"]["cancel"])
    assert v["force"]["set"] is None
    v = await press(v["force"]["choices"][0]["press"])
    assert v["tonight"]["under_way"] is True and "under way" in v["force"]["choices"][0]["press"]["refused"]
    v = await press(v["tonight"]["cut"])
    assert v["tonight"]["under_way"] is False
    v = await press(v["mode"]["choices"][0]["action"])
    assert v["mode"]["value"] == "off"


async def test_a_read_only_user_is_shown_it_and_refused_every_press(hass: HomeAssistant, world: World, options):
    """What the panel says is what Home Assistant then does (the switches aside: the harness has its own)."""
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized
    await world.install(options)
    admin, _ = await _users(hass)
    looker = Client(hass, await hass.auth.async_create_user("Looker", group_ids=["system-read-only"]))
    await _press(hass, (await _view(hass, admin))["force"]["choices"][3]["press"])          # something to take back
    v = await _view(hass, looker)
    presses = _actions(v)
    assert len(presses) == 5 + 1 + 4 + 4 + 1 and v["mode"]["choices"] is None
    assert {a["refused"] for a in presses} == {"Your user may look, but not change anything."}
    for call in (a["call"] for a in presses if a["call"]["domain"] != "switch"):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(call["domain"], call["service"], call["data"], blocking=True,
                                           context=Context(user_id=looker.conn.user.id))
    got = await looker.ask(hass, type="sprink_o_matic/force_figures", when="tonight", amount_mm=3)
    assert got["result"]["figures"]["litres"] > 0 and got["result"]["press"]["refused"] == presses[0]["refused"]


async def test_a_renamed_entity_is_still_the_one_pressed_and_a_disabled_one_says_so(hass: HomeAssistant,
                                                                                     world: World, options):
    from homeassistant.helpers import entity_registry as er
    await world.install(options)
    _, user = await _users(hass)
    reg = er.async_get(hass)
    reg.async_update_entity("button.sprink_o_matic_tank_full", new_entity_id="button.tank_filled")
    reg.async_update_entity("switch.sprink_o_matic_zone_paused_lawn", disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()
    v = await _view(hass, user)
    assert v["tank"]["full"]["call"]["data"] == {"entity_id": "button.tank_filled"}
    assert v["zones"][0]["pause"]["refused"] == "Its entity is disabled or gone in Home Assistant."
    assert v["zones"][1]["pause"]["refused"] is None


async def test_each_user_reads_it_in_their_own_language(hass: HomeAssistant, world: World, options):
    await world.install(options)
    admin, user = await _users(hass)
    for lang in ("es", "es-419", "es-AR"):                                 # one Spanish table for all three
        v = await _view(hass, admin, language=lang)
        assert v["zones"][0]["skip"]["label"] == "Saltar esta noche" and v["mode"]["label"] == "Simulacro", lang
    assert (await _view(hass, user))["zones"][0]["skip"]["label"] == "Skip tonight"      # Home Assistant's
    assert (await _view(hass, user, language="nl"))["mode"]["label"] == "Dry run"        # none: English
    said = (await user.ask(hass, type="sprink_o_matic/words", language="es-419"))["result"]
    assert said["pause"] == "Pausar" and not any(k.startswith("panel.") for k in said)


@pytest.mark.parametrize("language", ["../../en", "es/../en", "", "e", "es.json", "..", 5])
async def test_a_language_is_only_a_language(hass: HomeAssistant, world: World, options, language):
    """It is never a path: anything else is refused before a file is looked for."""
    await world.install(options)
    _, user = await _users(hass)
    for command in ("subscribe", "words"):
        got = await user.ask(hass, type=f"sprink_o_matic/{command}", language=language)
        assert got["error"]["code"] == "invalid_format"


async def test_the_figures_for_an_amount_press_nothing(hass: HomeAssistant, world: World, options):
    await world.install(options)
    _, user = await _users(hass)
    before = world.rt.state
    got = (await user.ask(hass, type="sprink_o_matic/force_figures", when="tonight", amount_mm=3,
                          language="es"))["result"]
    assert got["key"] == "force_full_tonight" and got["amount"]["mm"] == 3 and got["figures"]["litres"] > 0
    assert [z["mm"] for z in got["figures"]["zones"]] == [3.0, 3.0] and got["label"] == "Forzar completo esta noche"
    assert world.rt.state is before                                        # nothing pressed
    await _press(hass, got["press"])
    v = (await _view(hass, user))["force"]
    assert v["set"]["label"] == "Force full, 3 mm" and v["choices"][3]["figures"] == got["figures"] | {
        "as_of": v["choices"][3]["figures"]["as_of"], "zones": v["choices"][3]["figures"]["zones"]}
    assert v["choices"][3]["press"]["call"] == got["press"]["call"]        # the choice carries what is set
    told = await hass.services.async_call("sprink_o_matic", "force_figures", call_data := got["press"]["call"]["data"],
                                          blocking=True, return_response=True)
    assert call_data["amount_mm"] == 3 and told["litres"] == got["figures"]["litres"]      # the action's answer too
    for bad in ({"amount_mm": 0}, {"amount_mm": -1}, {"amount_mm": "x"}, {"amount_mm": 100.5}, {},
                {"amount_mm": "nan"}, {"amount_mm": "inf"}, {"amount_mm": 3.3},       # off the page's 0.5 mm step
                {"amount_mm": max(z.dose_max_mm for z in world.rt.settings.zones) + 0.5}):  # past its max
        got = await user.ask(hass, type="sprink_o_matic/force_figures", when="now", **bad)
        assert got["error"]["code"] == "invalid_format", bad


@pytest.mark.parametrize("change", ["drier", "battery_low"])
async def test_the_force_choices_follow_a_probe_to_what_their_press_waters(hass: HomeAssistant, world: World, options,
                                                                            change):
    """With soil probes moved between two hourly steps: the open page is sent the new figures within a minute,
    and the choice's own press waters them."""
    from . import test_force_probes as moved
    from .test_force import forced_night
    before = await moved._installed(hass, world, options)
    _, user = await _users(hass)

    def choice(v) -> dict:
        return next(c for c in v["force"]["choices"] if c["key"] == moved.NOW)
    assert choice(await _view(hass, user))["figures"]["litres"] == before
    sub = user.id
    getattr(moved, change)(world)
    await world.minutes(2)
    c = choice(user.events(sub)[-1])
    assert c["figures"]["litres"] > before + 300
    await _press(hass, c["press"])
    s = await forced_night(world)
    for z in c["figures"]["zones"]:
        assert s.delivered_l[z["key"]] == pytest.approx(z["litres"], abs=3), z["key"]


async def test_the_debug_view_is_for_administrators_only(hass: HomeAssistant, world: World, options):
    await world.install(options)
    admin, user = await _users(hass)
    assert (await user.ask(hass, type="sprink_o_matic/debug"))["error"]["code"] == "unauthorized"
    for client in (user, admin):                                          # debug isn't pushed: asked for
        assert (await client.ask(hass, type="sprink_o_matic/subscribe", view="debug"))["error"]["code"] == \
            "invalid_format"
    got = await admin.ask(hass, type="sprink_o_matic/debug")
    assert got["success"], got
    d = got["result"]
    assert d["inputs"]["wind"][0]["entity"] == "sensor.wind" and "lawn.valve" in d["inputs"]
    assert d["state"]["mode"] == "dry_run" and "trace" in d["tonight"]
    ledger = await admin.ask(hass, type="sprink_o_matic/ledger", offset=0, limit=10)
    assert ledger["success"] and set(ledger["result"]) == {"total", "offset", "runs"}
    assert (await user.ask(hass, type="sprink_o_matic/ledger"))["error"]["code"] == "unauthorized"
    for bad in ({"limit": 501}, {"limit": True}, {"offset": True}, {"offset": 10**30}, {"offset": 1.0}):
        assert (await admin.ask(hass, type="sprink_o_matic/ledger", **bad))["error"]["code"] == "invalid_format", bad
    assert (await admin.ask(hass, type="sprink_o_matic/ledger", offset=panel.LEDGER_OFFSET_MAX))["success"]


async def test_a_subscription_gets_the_view_now_and_at_every_update(hass: HomeAssistant, world: World, options):
    await world.install(options)
    _, user = await _users(hass)
    assert (await user.ask(hass, type="sprink_o_matic/subscribe"))["success"]
    sub = user.id
    assert [e["mode"]["value"] for e in user.events(sub)] == ["dry_run"]
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "off"}, blocking=True)
    await hass.async_block_till_done()
    assert user.events(sub)[-1]["mode"]["value"] == "off"
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "dry_run"}, blocking=True)
    n = len(user.events(sub))
    await world.until(dt.time(2, 0))                                      # the night runs: more updates come
    events = user.events(sub)
    assert len(events) > n
    keys = [view.push_key(e) for e in events]                             # only when the content changed,
    assert all(a != b for a, b in zip(keys, keys[1:]))                    # the tank by 10 L steps
    tank_only = [b for a, b in zip(keys, keys[1:]) if {k for k in a if a[k] != b[k]} == {"tank"}]
    assert len(tank_only) <= (len(events) - n) // 3, (len(tank_only), len(events) - n)
    assert max(len(json.dumps(e)) for e in events) < 16_000
    assert (await user.ask(hass, type="unsubscribe_events", subscription=sub))["success"]     # nothing more is sent
    n = len(user.events(sub))
    await world.until(dt.time(0, 30))
    assert len(user.events(sub)) == n


async def test_a_view_that_fails_sends_nothing_logs_once_and_comes_back(hass: HomeAssistant, world: World, options,
                                                                        monkeypatch, caplog):
    await world.install(options)
    _, user = await _users(hass)
    assert (await user.ask(hass, type="sprink_o_matic/subscribe"))["success"]
    sub = user.id
    n = len(user.events(sub))
    made = panel.everyday

    def broken(*a):
        raise RuntimeError("a view edge case")
    monkeypatch.setattr(panel, "everyday", broken)
    for _ in range(3):
        async_dispatcher_send(hass, world.rt.signal)
        await hass.async_block_till_done()
    assert len(user.events(sub)) == n                                     # the page keeps its last view
    failed = [r for r in caplog.records if "the panel's view failed" in r.getMessage()]
    assert [r.levelno for r in failed] == [logging.ERROR, logging.DEBUG, logging.DEBUG][:len(failed)]
    assert sum(r.levelno == logging.ERROR for r in failed) == 1           # one traceback, not one a change
    monkeypatch.setattr(panel, "everyday", made)
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "off"}, blocking=True)
    await hass.async_block_till_done()
    assert user.events(sub)[-1]["mode"]["value"] == "off"                 # the next change sends it again


async def test_no_entry_loaded_says_so(hass: HomeAssistant, world: World, options):
    await world.install(options)
    admin, _ = await _users(hass)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    for msg in ({"type": "sprink_o_matic/debug"}, {"type": "sprink_o_matic/ledger"},
                {"type": "sprink_o_matic/force_figures", "when": "now", "amount_mm": 3}):
        assert (await admin.ask(hass, **msg))["error"]["code"] == "not_loaded"
    assert await _view(hass, admin) == view.UNLOADED                        # it may come back: subscribed
    await hass.config_entries.async_remove(world.entry.entry_id)
    assert (await admin.ask(hass, type="sprink_o_matic/subscribe"))["error"]["code"] == "not_loaded"


async def test_an_open_page_follows_a_reload(hass: HomeAssistant, world: World, options):
    """It says the integration is away, then shows it again, with no new subscription."""
    await world.install(options)
    _, user = await _users(hass)
    await _view(hass, user)
    sub, n = user.id, len(user.events(user.id))
    listeners = _listeners(hass, world)
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    await hass.async_block_till_done()
    after = user.events(sub)[n:]
    assert after[0] == view.UNLOADED and after[-1]["loaded"] is True and after[-1]["mode"]["value"] == "dry_run"
    assert [e["loaded"] for e in after].count(False) == 1
    await _press(hass, after[-1]["zones"][0]["pause"])
    assert user.events(sub)[-1]["zones"][0]["paused"] is True              # the new runtime's changes too
    assert _listeners(hass, world) == listeners                            # none piled up
    user.conn.async_handle_close()
    n = len(user.events(sub))
    assert await hass.config_entries.async_reload(world.entry.entry_id)
    assert len(user.events(sub)) == n                                      # closed: nothing more


@pytest.mark.parametrize("how", ["unsubscribe", "close"])
async def test_a_page_gone_leaves_nothing_listening(hass: HomeAssistant, world: World, options, how):
    """Counted, not watched: a closed connection drops what is sent to it, so a leak would not show."""
    await world.install(options)
    _, user = await _users(hass)
    before = _listeners(hass, world)
    await _view(hass, user)
    assert [a - b for a, b in zip(_listeners(hass, world), before)] == [1, 1, 1]
    if how == "unsubscribe":
        assert (got := await user.ask(hass, type="unsubscribe_events", subscription=user.id))["success"], got
    else:
        user.conn.async_handle_close()
    assert _listeners(hass, world) == before


async def test_an_open_page_follows_the_integration_removed_and_added_again(hass: HomeAssistant, world: World,
                                                                             options):
    from pytest_homeassistant.common import MockConfigEntry
    await world.install(options)
    _, user = await _users(hass)
    await _view(hass, user)
    sub = user.id
    await hass.config_entries.async_remove(world.entry.entry_id)
    await hass.async_block_till_done()
    assert user.events(sub)[-1] == view.UNLOADED
    again = MockConfigEntry(domain=panel.DOMAIN, title="Sprink-O-Matic", data={}, options=dict(world.entry.options))
    await hass.config_entries.async_add(again)
    await hass.async_block_till_done()
    v = user.events(sub)[-1]
    assert v["loaded"] is True and v["entry_id"] == again.entry_id != world.entry.entry_id
    assert not world.entry._on_state_change                                # the old one is let go
    n = len(user.events(sub))
    await _press(hass, v["zones"][0]["pause"])
    assert user.events(sub)[-1]["zones"][0]["paused"] is True and len(user.events(sub)) > n


async def test_the_panel_and_the_sensor_give_the_same_litres(hass: HomeAssistant, world: World, options):
    """P3: also where the zones' rounded litres add up to another number."""
    import dataclasses
    await world.install(options)
    _, user = await _users(hass)
    key = "force_full_now"
    p = world.rt.force_plans[key]
    world.rt.force_plans = {**world.rt.force_plans, key: dataclasses.replace(p, summary=dataclasses.replace(
        p.summary, delivered_l={"lawn": 1000.4, "verge": 1000.4}))}
    async_dispatcher_send(hass, world.rt.signal)
    await hass.async_block_till_done()
    choice = next(c for c in (await _view(hass, user))["force"]["choices"] if c["key"] == key)
    sensor = hass.states.get(f"sensor.sprink_o_matic_{key}")
    assert choice["figures"]["litres"] == 2001 == float(sensor.state) and "litres" not in sensor.attributes


async def test_the_costs_have_a_real_nights_water_and_what_it_cost(hass: HomeAssistant, world: World, options):
    """D-72: a Live night and someone else's run, through the books, to the page Costs."""
    await world.install(options)
    _, user = await _users(hass)
    paper = (await _view(hass, user))["water"]
    assert (paper["litres"], paper["on_paper"], paper["last_night"]) == (0, False, None)
    await world.go_live()
    await world.until(dt.time(7))
    await world.water("switch.valve_1", 10)
    await world.minutes(2)
    v, rt = await _view(hass, user), world.rt
    ours = {z: sum(r.litres for r in rt.state.runs if r.zone == z and r.source == "auto") for z in ("lawn", "verge")}
    theirs = sum(r.litres for r in rt.state.runs if r.source == "manual")
    assert sum(ours.values()) > 0 < theirs
    assert {z["key"]: z["litres"] for z in v["water"]["zones"]} == {z: round(x) for z, x in ours.items()}
    assert all(z["estimated"] for z in v["water"]["zones"] if z["litres"])                # no meter here
    assert v["water"]["outside_l"] == round(theirs)
    assert v["water"]["last_night"]["litres"] == sum(z["litres"] for z in v["last_night"]["zones"])
    assert v["money"]["spent"] == messages.money(float(hass.states.get("sensor.sprink_o_matic_month_cost").state))


async def test_home_says_the_last_watering_and_whose_it_was(hass: HomeAssistant, world: World, options):
    """D-95: a dry run's night is none; then a forced watering, a Live night and someone else's run."""
    from .test_force import dry, force, forced_night
    await world.install(options)
    _, user = await _users(hass)

    async def said() -> tuple[list[str], list[str]]:
        v = await _view(hass, user)
        return [plain(v["last"]["last_watering"][k]) for k in ("value", "under")], [
            plain(z["last_watering"]) for z in v["zones"]]
    none = (["—", "none recorded"], ["Last watering: none recorded"] * 2)
    assert await said() == none
    await world.until(dt.time(7))
    assert world.rt.state.nights[-1].dry_run and any(r.source == "dry_run" for r in world.rt.state.runs)
    assert await said() == none
    await world.go_live()
    await force(hass, world, "now", full=True, amount=5)
    assert (await forced_night(world)).force
    (_, under), zones = await said()
    assert all(x.endswith(" · forced watering") for x in (under, *zones))
    for _ in range(2):                                      # one rests the night after it watered, the other the next
        dry(world, lawn=12.0, verge=12.0)
        await world.until(dt.time(7))
    (value, under), zones = await said()
    assert value.startswith("about ") and under.endswith(" · regular night")
    for zone, line in zip(("lawn", "verge"), zones, strict=True):
        runs = [r for r in world.rt.state.runs if r.zone == zone]
        litres = sum(r.litres for r in runs if r.night == runs[-1].night)
        assert litres and f"about {round(litres)} L (" in line and line.endswith(" mm) · regular night")
    await world.water("switch.valve_1", 10)
    await world.minutes(2)
    (_, under), (lawn, verge) = await said()
    assert under.endswith(" · by someone else") and lawn.endswith(" · by someone else")
    assert verge == zones[1]                                                             # each zone has its own


async def test_home_says_how_it_is_with_the_figures_chosen(hass: HomeAssistant, world: World, options):
    """D-73: the banner, each zone's state and last days, through a Live night; the figures are a setting."""
    await world.install(options)
    admin, user = await _users(hass)
    first = await _view(hass, user)
    assert first["banner"]["tone"] == "off"                                               # an install is a dry run
    assert {d["kind"] for z in first["zones"] for d in z["days"]} <= {"none", "rained"}   # no night yet
    await world.go_live()
    await world.until(dt.time(7))
    v = await _view(hass, user)
    assert all(z["fraction"] == 1 for z in v["zones"])                        # one dose isn't all they lack, so they
    assert {z["state"]["tone"] for z in v["zones"]} == {v["banner"]["tone"]} == {"wait"}      # rest a night, still due
    ran = {r.zone: r for r in world.rt.state.runs if r.source == "auto"}
    assert ran
    for z in v["zones"]:
        assert (z["days"][-1]["kind"] == "watered") == (z["key"] in ran) and len(z["days"]) == 7
        assert hass.states.get(z["deficit_id"]).attributes["state_class"] == "measurement"    # so it has statistics
    assert v["cards"] == ["limit", "water", "last_rain", "last_watering"]
    assert v["decimals"] is None
    for values, kept in (({"home_card_1": "month_litres", "home_card_3": "zones"}, set()),
                         ({"home_decimals": 0}, {"decimals"}), ({"home_decimals": None}, set())):
        seen = (await admin.ask(hass, type="sprink_o_matic/settings/get", page="home"))["result"]["page"]["seen"]
        saved = await admin.ask(hass, type="sprink_o_matic/settings/save", page="home", seen=seen, values=values)
        assert saved["result"]["status"] == "saved"
        v = await _view(hass, user)
        assert v["cards"] == ["month_litres", "water", "zones", "last_watering"]
        assert v["decimals"] == values.get("home_decimals")
        # an empty one isn't stored: 2026.12.9 refuses the setting, whatever its value
        stored = hass.config_entries.async_get_entry(world.rt.entry_id).options["settings"]["home"]
        assert set(stored) - {"card_1", "card_2", "card_3", "card_4"} == kept


async def test_the_sensors_of_money_leave_their_decimals_to_home_assistant(hass: HomeAssistant, world: World, options):
    """D-90: a precision of ours would stand for the user's own on the panel."""
    await world.install(options, whole=True)
    money = [e for e in er.async_get(hass).entities.values() if e.platform == DOMAIN
             and e.original_device_class == "monetary"]
    assert {e.translation_key for e in money} == {"month_cost", "year_cost", "budget_left", "extra_cost", "budget_full",
                                                  "budget_good"}
    assert not any(e.options.get("sensor") for e in money)


def _home(v: dict) -> tuple[str, str]:
    return v["banner"]["tone"], " ".join((v["banner"]["title"], *v["banner"]["says"]))


async def test_homes_banner_is_green_only_while_every_input_can_be_read(hass: HomeAssistant, world: World, options):
    """D-73: what stops a watering is told in the evening, not after a night without one; and it goes by itself."""
    await world.install(options, whole=True)
    await world.go_live()
    await world.minutes(6)                                          # past the start's grace
    _, user = await _users(hass)
    assert _home(await _view(hass, user))[0] == "good"
    world.sensors["sensor.gust"] = None
    await user.ask(hass, type="sprink_o_matic/subscribe", language="en")
    await world.minutes(2)                                          # told by the minute: no state of ours changed
    tone, says = _home(user.events(user.id)[-1])
    assert tone == "bad" and "gust" in says and "Tonight's watering" not in says
    world.sensors["sensor.gust"] = 4.0
    await world.minutes(2)
    assert _home(user.events(user.id)[-1])[0] == "good"
    hass.states.async_remove("switch.valve_2")
    tone, says = _home(await _view(hass, user))
    assert tone == "bad" and "switch.valve_2" in says
    world.set("switch.valve_2", "off")
    hass.states.async_remove("weather.home")                        # one with a fallback: a repair, and amber
    world.rt.check_repairs()
    tone, says = _home(await _view(hass, user))
    assert tone == "wait" and "weather.home" in says
    ir.async_ignore_issue(hass, DOMAIN, f"{world.entry.entry_id}_missing_entity_weather.home", True)
    assert _home(await _view(hass, user))[0] == "good"              # the person has chosen to live with it


async def test_home_says_when_the_plan_couldnt_be_made(hass: HomeAssistant, world: World, options, monkeypatch):
    await world.install(options, whole=True)
    await world.go_live()
    _, user = await _users(hass)
    assert _home(await _view(hass, user))[0] == "good"

    def fails(*_a, **_kw):
        raise RuntimeError("no plan")
    with monkeypatch.context() as m:
        m.setattr(S, "plan", fails)
        await world.rt.async_refresh_plan()
    v = await _view(hass, user)
    tone, says = _home(v)
    assert tone == "bad" and "couldn't be made" in says and not v["tonight"]["plan"]
    await world.rt.async_refresh_plan()
    assert _home(await _view(hass, user))[0] == "good"


async def test_a_night_cut_short_and_a_skip_pressed_during_it_say_so(hass: HomeAssistant, world: World, options):
    await world.install(options, whole=True)
    await world.go_live()
    await world.until(dt.time(0, 30))
    _, user = await _users(hass)
    world.rt.set(skip=frozenset({"verge"}))
    verge = {z["key"]: z for z in (await _view(hass, user))["zones"]}["verge"]
    assert verge["state"] == {"tone": "wait", "says": "Waters tonight. The next night is skipped"}
    world.disobeys = {"lawn": ("open",), "verge": ("open",)}
    await world.until(dt.time(7))
    zones = {z["key"]: z["days"][-1] for z in (await _view(hass, user))["zones"]}
    assert (zones["lawn"]["kind"], zones["lawn"]["tone"]) == ("watered", "bad")
    assert zones["lawn"]["says"].startswith("watered, ") and "the valve didn't open" in zones["lawn"]["says"]
    assert (zones["verge"]["kind"], zones["verge"]["tone"]) == ("problem", "bad")


async def test_the_panels_files_are_served_once_and_only_when_built(hass: HomeAssistant, monkeypatch, tmp_path):
    """A checkout has no panel/ folder: serving a missing folder would fail the setup."""
    from unittest.mock import AsyncMock, MagicMock
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    monkeypatch.setattr(panel, "FILES", tmp_path / "panel")
    await panel.async_register(hass, "1")
    assert hass.http.async_register_static_paths.call_count == 0
    (tmp_path / "panel").mkdir()
    (tmp_path / "panel" / panel.BUILT).write_text("// built")
    await panel.async_register(hass, "1")
    panel.async_unregister(hass)
    await panel.async_register(hass, "1")                                  # a reload: served already
    (paths,), _ = hass.http.async_register_static_paths.call_args
    assert hass.http.async_register_static_paths.call_count == 1
    assert paths[0].url_path == panel.STATIC and paths[0].path == str(panel.FILES)
