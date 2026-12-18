"""The panel (D-45, D-47): in the sidebar for every user; the simple view for all, debug for administrators.

The commands go through a real websocket connection object (its dispatch, schemas and admin check),
without the network: the end-to-end world moves the clock, which a live socket wouldn't survive."""
import datetime as dt
import json
import logging

import pytest
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import json_bytes
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import panel
from custom_components.sprink_o_matic.core import view

from .harness import World


class Client:
    """A websocket connection as `user`, recording what it is sent (as JSON, the way it goes out)."""

    def __init__(self, hass: HomeAssistant, user):
        self.got: list[dict] = []
        self.conn = ActiveConnection(logging.getLogger(__name__), hass, self._send, user, None, None)
        self.id = 0

    def _send(self, m):
        raw = m if isinstance(m, (bytes, str)) else json_bytes(m)
        self.got.append(json.loads(raw))

    async def ask(self, hass: HomeAssistant, **msg) -> dict:
        self.id += 1
        self.conn.async_handle({"id": self.id, **msg})
        await hass.async_block_till_done()
        return next(m for m in self.got if m["id"] == self.id and m["type"] == "result")

    def events(self, sub: int) -> list[dict]:
        return [m["event"] for m in self.got if m["id"] == sub and m["type"] == "event"]


async def _users(hass: HomeAssistant):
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
    url = p.config["_panel_custom"]["module_url"]
    assert url.startswith(f"{panel.STATIC}/{panel.BUILT}?v=") and str(int((built / panel.BUILT).stat().st_mtime)) in url
    assert await hass.config_entries.async_reload(world.entry.entry_id)        # registered again: no clash
    assert panel.URL_PATH in hass.data[DATA_PANELS]
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    assert panel.URL_PATH not in hass.data[DATA_PANELS]


async def test_without_a_built_file_there_is_no_sidebar_entry(hass: HomeAssistant, world: World, options,
                                                                monkeypatch, tmp_path):
    """A source checkout, or a release before the frontend: no page that only says it isn't built. The
    commands are there all the same."""
    monkeypatch.setattr(panel, "FILES", tmp_path)
    await world.install(options)
    assert panel.URL_PATH not in hass.data.get(DATA_PANELS, {})
    admin, _ = await _users(hass)
    assert (await admin.ask(hass, type="sprink_o_matic/simple"))["success"]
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


async def test_the_simple_view_for_every_user(hass: HomeAssistant, world: World, options):
    await world.install(options)
    _, user = await _users(hass)
    got = await user.ask(hass, type="sprink_o_matic/simple")
    assert got["success"], got
    v = got["result"]
    assert v["version"] == 1 and [z["key"] for z in v["zones"]] == ["lawn", "verge"] and v["mode"] == "dry_run"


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
    assert [e["mode"] for e in user.events(sub)] == ["dry_run"]
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "off"}, blocking=True)
    await hass.async_block_till_done()
    assert user.events(sub)[-1]["mode"] == "off"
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
    assert max(len(json.dumps(e)) for e in events) < 4_000
    await user.ask(hass, type="unsubscribe_events", subscription=sub)     # gone: nothing more is sent
    user.conn.async_handle_close()
    n = len(user.events(sub))
    await world.until(dt.time(0, 30))
    assert len(user.events(sub)) == n


async def test_no_entry_loaded_says_so(hass: HomeAssistant, world: World, options):
    await world.install(options)
    admin, _ = await _users(hass)
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    for msg in ({"type": "sprink_o_matic/simple"}, {"type": "sprink_o_matic/debug"},
                {"type": "sprink_o_matic/subscribe"}, {"type": "sprink_o_matic/ledger"}):
        assert (await admin.ask(hass, **msg))["error"]["code"] == "not_loaded"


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
