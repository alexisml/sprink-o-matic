"""The simulator in Home Assistant (F-217): the action, the websocket, the sensor and the store, and that a
run can't touch the live state, a valve or a message, by construction."""
import asyncio
import datetime as dt
import json
import threading
import time
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.sprink_o_matic import diagnostics, history, simulate
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import codec, sim, sim_report

from .harness import World

AT = dt.datetime(2027, 4, 10, 23, 0)
TODAY = AT.date()
SENSOR = "sensor.sprink_o_matic_simulation"


async def act(hass: HomeAssistant, world: World, **data):
    return await hass.services.async_call(DOMAIN, "simulate", {"config_entry_id": world.entry.entry_id} | data,
                                          blocking=True, return_response=True)


async def test_a_simulation_answers_and_touches_nothing_live(hass: HomeAssistant, world: World, options,
                                                             hass_storage):
    await world.install(options, at=AT)
    live_key = f"{DOMAIN}.{world.entry.entry_id}"
    live = codec.dump(world.rt.state)
    stored = json.dumps(hass_storage.get(live_key), sort_keys=True, default=str)
    changed: list[str] = []
    hass.bus.async_listen("state_changed", callback(lambda e: changed.append(e.data["entity_id"])))
    with patch("homeassistant.core.ServiceRegistry.async_call",
               AsyncMock(side_effect=RuntimeError("no service calls"))) as calls:
        report = await simulate.async_simulate(hass, world.entry.entry_id, {"days": 5})
    await hass.async_block_till_done()

    assert calls.call_count == 0 and world.calls == []
    assert codec.dump(world.rt.state) == live
    assert json.dumps(hass_storage.get(live_key), sort_keys=True, default=str) == stored
    assert set(changed) == {SENSOR}
    assert report.period == (TODAY - dt.timedelta(days=5), TODAY - dt.timedelta(days=1), 5)
    assert sum(report.totals.litres.values()) > 0 and report.real.kind == "none"
    assert hass_storage[simulate.store_key(world.entry.entry_id)]["data"]["period"][2] == 5


async def test_the_action_responds_without_traces_and_the_sensor_shows_it(hass: HomeAssistant, world: World,
                                                                          options):
    await world.install(options, at=AT)
    assert hass.states.get(SENSOR).state == "unknown"
    got = await act(hass, world, days=3, traces=True, accounting="dry_run", forecast="perfect")
    assert got["notes"][0].startswith("Today's settings") and len(got["days"]) == 3
    assert all(d["trace"] is None for d in got["days"])
    assert got["request"]["accounting"] == "dry_run" and got["request"]["gust"] == "estimated"
    stored = simulate.simulations(hass).reports[world.entry.entry_id]
    assert all(d.trace for d in stored.days)                              # the stored report keeps them
    st = hass.states.get(SENSOR)
    assert float(st.state) == round(stored.totals.cost, 2) and st.attributes["unit_of_measurement"]
    assert "days" not in st.attributes and st.attributes["notes"] == got["notes"]
    assert st.attributes["period"] == got["period"]


async def test_settings_and_care_can_change_for_one_run(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    base = await act(hass, world, days=10)
    tight = await act(hass, world, days=10, care="strict", settings={"budget.summer": 50, "budget.winter": 50})
    assert tight["settings_changed"] == ["budget.summer", "budget.winter"] and tight["request"]["care"] == "strict"
    assert sum(tight["totals"]["litres"].values()) < sum(base["totals"]["litres"].values())
    assert world.rt.settings.budget.summer == options["settings"]["budget"]["summer"]    # the entry's own is as was
    assert world.entry.options["settings"]["budget"] == options["settings"]["budget"]


async def test_a_tank_the_replay_cant_refill_is_left_out_and_said(hass: HomeAssistant, world: World, options):
    """Counted by its sensors alone: it would empty once and never water again. By the settings asked for the run."""
    await world.install(options, at=AT)
    left_out = "The tank isn't counted"
    litres = {}
    for rate in (40, None):
        got = await act(hass, world, days=6, settings={"tank.fill_lpm": rate, "tank.float_band_l": None,
                                                      "tank.capacity_l": 2000})
        assert any(n.startswith(left_out) for n in got["notes"]) is (rate is None)
        litres[rate] = sum(got["totals"]["litres"].values())
    assert litres[None] == pytest.approx(litres[40], rel=0.1) and litres[None] > 2000


async def test_a_recorded_gust_is_used_and_said(hass: HomeAssistant, world: World, options):
    world.hourly["sensor.gust"] = 12.0
    await world.install(options, at=AT)
    got = await act(hass, world, days=2)
    assert got["request"]["gust"] == "recorded" and any("recorded maximum" in n for n in got["notes"])


async def test_the_ledger_sits_beside_the_replay(hass: HomeAssistant, world: World, options):
    """After two nights of the integration's dry run, the report says what it booked, labelled dry run."""
    await world.install(options, at=AT)
    await world.until(dt.time(7, 30))
    await world.until(dt.time(7, 30))
    await world.until(dt.time(12, 0))
    got = await act(hass, world, start=str(TODAY + dt.timedelta(days=1)), days=1)
    assert got["real"]["kind"] == "dry_run" and sum(got["real"]["dry_run_l"].values()) > 0
    assert any("dry run" in n for n in got["notes"])


async def test_the_simulator_reads_the_station_as_the_hourly_balance_does(hass: HomeAssistant, world: World,
                                                                          options):
    """One reader and one row builder (history.py, core/hourly.py): the simulator's hours are the runtime's,
    gaps included."""
    world.hourly["sensor.rh"] = lambda h: None if h.hour % 5 == 0 else 40.0
    world.hourly["sensor.solar"] = 240.0
    world.units["sensor.solar"] = "BTU/(h⋅ft²)"         # another irradiance unit: the two must convert alike
    await world.install(options, at=AT)
    req = sim_report.Request(start=TODAY - dt.timedelta(days=3), days=2)
    inputs, _gust = await simulate._inputs(hass, world.entry.options["entities"], req, world.tz)
    first, last = inputs.hours[0].start, inputs.hours[-1].start
    assert list(inputs.hours) == await world.rt._hours(first, last)
    assert any(h.rh_pct is None for h in inputs.hours) and all(h.rain_mm == 0 for h in inputs.hours)
    assert {round(h.solar_wm2) for h in inputs.hours} == {757}                   # 240 BTU/(h⋅ft²) in W/m²


@pytest.mark.parametrize("flag", [None, "binary_sensor.raining"])
async def test_the_simulator_knows_the_rain_flag_and_the_winds_recorded_range(hass: HomeAssistant, world: World,
                                                                               options, flag):
    """The rain rule (D-35) needs to know whether a raining flag is set; the wind's hourly lowest and highest
    readings say where the hour's mean decided as a night would (sim.assumed). One recorder call reads the
    gust's maximum and the wind's range."""
    if flag:
        options["entities"] |= {"raining": flag}
    world.hourly["sensor.gust"] = 14.0
    await world.install(options, at=AT)
    req = sim_report.Request(start=TODAY - dt.timedelta(days=3), days=2)
    inputs, gust = await simulate._inputs(hass, world.entry.options["entities"], req, world.tz)
    assert inputs.raining_set is bool(flag) and gust == "recorded"
    m = inputs.minute(inputs.hours[5].start + dt.timedelta(minutes=20))
    wind = world.hourly["sensor.wind"]
    assert (m.gust_kmh, m.wind_range) == (world.hourly["sensor.gust"], (wind, wind))
    calls = world.statistics_calls
    await simulate.history.extremes(hass, world.entry.options["entities"], inputs.hours[0].start,
                                    inputs.hours[-1].start)
    assert world.statistics_calls - calls == 1                              # both entities, one recorder call


@pytest.mark.parametrize(("data", "key"), [
    ({"days": 0}, None),                                                   # the schema refuses it
    ({"days": 10, "start": str(TODAY - dt.timedelta(days=5))}, "sim_future"),
    ({"days": 4, "traces": True}, "sim_traces"),
    ({"days": 4, "settings": {"budget.summer": "lots"}}, "sim_settings"),
    ({"days": 4, "settings": {"no_such.thing": 1}}, "sim_settings"),
    ({"days": 4, "settings": {"zones.pond.kc": 1}}, "sim_settings"),
    ({"days": 4, "settings": {"zones.lawn.key": "pond"}}, "sim_settings"),
    ({"days": 4, "settings": {"zones.0.kc": 1}}, "sim_settings"),
    ({"days": 4, "settings": {"window.latest_end": "00:01:00"}}, "sim_settings"),     # the whole is checked
])
async def test_a_request_out_of_bounds_is_refused_in_words(hass: HomeAssistant, world: World, options, data, key):
    await world.install(options, at=AT)
    with pytest.raises((ServiceValidationError, Exception)) as err:
        await act(hass, world, **data)
    if key:
        assert isinstance(err.value, ServiceValidationError) and err.value.translation_key == key
    assert hass.states.get(SENSOR).state == "unknown"


async def test_a_refused_override_says_why_in_home_assistants_language(hass: HomeAssistant, world: World,
                                                                        options):
    """The refusal names each path and its reason in the installation's language, with the row's range."""
    await world.install(options, at=AT, language="es")
    with pytest.raises(ServiceValidationError) as err:
        await act(hass, world, days=3, settings={"waits.gust_kmh": 999, "zones.lawn.key": "pond"})
    said = err.value.translation_placeholders["error"]
    assert "waits.gust_kmh" in said and "zones.lawn.key" in said and "200 km/h" in said
    assert "fuera de rango" in said and "at most" not in said and "can't" not in said


async def test_a_stored_setting_refused_since_doesnt_refuse_every_override(hass: HomeAssistant, world: World,
                                                                            options):
    """As the forms do (F.new_problems): an override is refused only for the problems it adds. A stored value
    a newer check refuses still runs, and an override that adds a problem is still refused."""
    options["settings"]["waits"]["gust_kmh"] = 250                      # loads, but the form refuses it now
    await world.install(options, at=AT)
    got = await act(hass, world, days=3, settings={"budget.summer": 50})
    assert got["settings_changed"] == ["budget.summer"]
    with pytest.raises(ServiceValidationError) as err:
        await act(hass, world, days=3, settings={"waits.wind_mean_kmh": -1})
    assert "waits.wind_mean_kmh" in err.value.translation_placeholders["error"]
    assert "waits.gust_kmh" not in err.value.translation_placeholders["error"]


async def test_without_a_rain_gauge_there_is_nothing_to_replay(hass: HomeAssistant, world: World, options):
    del options["entities"]["rain_daily"]
    await world.install(options, at=AT)
    with pytest.raises(ServiceValidationError) as err:
        await act(hass, world, days=3)
    assert err.value.translation_key == "sim_no_rain_history"


async def test_the_entry_must_be_named_and_loaded(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    with pytest.raises(Exception):
        await hass.services.async_call(DOMAIN, "simulate", {"days": 3}, blocking=True, return_response=True)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "simulate", {"config_entry_id": "nope"}, blocking=True,
                                       return_response=True)
    assert err.value.translation_key == "sim_no_entry"


async def test_only_an_admin_may_run_it(hass: HomeAssistant, world: World, options, hass_read_only_user):
    from homeassistant.core import Context
    await world.install(options, at=AT)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "simulate", {"config_entry_id": world.entry.entry_id}, blocking=True,
                                       return_response=True, context=Context(user_id=hass_read_only_user.id))


def _slow_run():
    """A run that only ends when asked to, and an event set once it has started in the executor."""
    started = threading.Event()

    def run(*_args, stop, **_kw):
        started.set()
        for _ in range(500):
            if stop():
                raise sim.Stopped
            time.sleep(0.01)
        raise AssertionError("never asked to stop")
    return started, run


async def test_a_run_past_its_deadline_stops_and_says_so(hass: HomeAssistant, world: World, options):
    await world.install(options, at=AT)
    sims = simulate.simulations(hass)
    started, slow_run = _slow_run()
    with patch.object(simulate.sim, "run", slow_run):
        task = hass.async_create_task(act(hass, world, days=3))
        await _running(hass, started, task)
        async_fire_time_changed(hass, dt_util.utcnow() + dt.timedelta(seconds=simulate.DEADLINE_S + 1))
        with pytest.raises(HomeAssistantError) as err:
            await task
    assert err.value.translation_key == "sim_too_long"
    assert not sims.lock.locked() and not sims.running


async def test_a_run_that_starts_late_is_still_waited_for(hass: HomeAssistant, world: World, options,
                                                          monkeypatch):
    """The run starts only after the recorder answers. On a slow machine that is after the test first
    looks for it: the test waits in real time, so it can't hang on the frozen clock (this hung CI)."""
    await world.install(options, at=AT)
    real = history.values

    async def slow(hass, *args):
        await hass.async_add_executor_job(threading.Event().wait, 0.2)    # real time: the recorder is busy
        return await real(hass, *args)
    monkeypatch.setattr(history, "values", slow)
    started, slow_run = _slow_run()
    with patch.object(simulate.sim, "run", slow_run):
        task = hass.async_create_task(act(hass, world, days=3))
        await _running(hass, started, task)
        async_fire_time_changed(hass, dt_util.utcnow() + dt.timedelta(seconds=simulate.DEADLINE_S + 1))
        with pytest.raises(HomeAssistantError) as err:
            await task
    assert err.value.translation_key == "sim_too_long"


async def _running(hass: HomeAssistant, started: threading.Event, task: asyncio.Task) -> None:
    """Wait for the run to start in the executor, in real time and at most 10 s. Not with asyncio.sleep:
    the event loop's clock is frozen here, so a sleep would never end. A run that failed before it
    started raises its own error."""
    ok = await hass.async_add_executor_job(started.wait, 10)
    if task.done():
        task.result()
    assert ok, "the run never started"


async def test_unloading_stops_a_running_simulation_and_one_runs_at_a_time(hass: HomeAssistant, world: World,
                                                                          options):
    await world.install(options, at=AT)
    sims = simulate.simulations(hass)
    started, slow_run = _slow_run()
    with patch.object(simulate.sim, "run", slow_run):
        task = hass.async_create_task(simulate.async_simulate(hass, world.entry.entry_id, {"days": 3}))
        await _running(hass, started, task)
        with pytest.raises(HomeAssistantError) as busy:
            await act(hass, world, days=3)
        assert busy.value.translation_key == "sim_busy"
        assert await hass.config_entries.async_unload(world.entry.entry_id)
        with pytest.raises(HomeAssistantError) as err:
            await task
    assert err.value.translation_key == "sim_stopped" and not sims.lock.locked()


def _held_read(monkeypatch) -> tuple[asyncio.Event, asyncio.Event]:
    """The recorder's read held open: `reading` is set once the run is reading, and the read answers
    only when `release` is set."""
    reading, release = asyncio.Event(), asyncio.Event()
    real = history.values

    async def held(hass, *args):
        reading.set()
        await release.wait()
        return await real(hass, *args)
    monkeypatch.setattr(history, "values", held)
    return reading, release


async def _until(hass: HomeAssistant, done) -> None:
    """Let the event loop and the executor turn until `done()`, at most 200 rounds."""
    for _ in range(200):
        if done():
            return
        await hass.async_add_executor_job(lambda: None)
    raise AssertionError("never happened")


async def test_unloading_while_the_recorder_is_read_stops_the_run(hass: HomeAssistant, world: World, options,
                                                                  monkeypatch, hass_storage):
    """The stop flag is set before the read: an unload during it stops the run, and nothing is kept."""
    await world.install(options, at=AT)
    sims = simulate.simulations(hass)
    reading, release = _held_read(monkeypatch)
    task = hass.async_create_task(simulate.async_simulate(hass, world.entry.entry_id, {"days": 3}))
    await reading.wait()
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    release.set()
    with pytest.raises(HomeAssistantError) as err:
        await task
    assert err.value.translation_key == "sim_stopped"
    assert world.entry.entry_id not in sims.reports and simulate.store_key(world.entry.entry_id) not in hass_storage
    assert not sims.lock.locked() and not sims.running


async def test_removing_the_entry_while_the_recorder_is_read_leaves_no_report_behind(
        hass: HomeAssistant, world: World, options, monkeypatch, hass_storage):
    """A run whose entry is removed during the read ends stopped, and never writes the entry's store
    afterwards (that file would outlive the entry)."""
    await world.install(options, at=AT)
    sims = simulate.simulations(hass)
    entry_id = world.entry.entry_id
    reading, release = _held_read(monkeypatch)
    task = hass.async_create_task(simulate.async_simulate(hass, entry_id, {"days": 3}))
    await reading.wait()
    removing = hass.async_create_task(hass.config_entries.async_remove(entry_id))
    await _until(hass, lambda: removing.done() or (entry_id in sims.running and sims.running[entry_id].is_set()))
    release.set()
    with pytest.raises(HomeAssistantError) as err:
        await task
    await removing
    assert err.value.translation_key == "sim_stopped"
    assert hass.config_entries.async_get_entry(entry_id) is None
    assert simulate.store_key(entry_id) not in hass_storage and entry_id not in sims.reports


async def test_the_deadline_counts_the_recorder_read_too(hass: HomeAssistant, world: World, options, monkeypatch):
    """The 30 s limit starts before the read: a read that outlasts it ends the run as too long."""
    await world.install(options, at=AT)
    reading, release = _held_read(monkeypatch)
    task = hass.async_create_task(act(hass, world, days=3))
    await reading.wait()
    async_fire_time_changed(hass, dt_util.utcnow() + dt.timedelta(seconds=simulate.DEADLINE_S + 1))
    release.set()
    with pytest.raises(HomeAssistantError) as err:
        await task
    assert err.value.translation_key == "sim_too_long"


async def test_the_last_report_survives_a_restart_and_shows_in_diagnostics(hass: HomeAssistant, world: World,
                                                                           options, hass_ws_client):
    ws = await hass_ws_client(hass)                       # signed in before the clock moves to the install
    await world.install(options, at=AT)
    got = await act(hass, world, days=4)
    await world.restart()
    assert float(hass.states.get(SENSOR).state) == round(got["totals"]["cost"], 2)
    diag = await diagnostics.async_get_config_entry_diagnostics(hass, world.entry)
    assert diag["simulation"]["period"] == got["period"] and "days" not in diag["simulation"]

    await ws.send_json({"id": 1, "type": f"{DOMAIN}/simulation", "entry_id": world.entry.entry_id})
    msg = await ws.receive_json()
    report = msg["result"]["report"]
    assert msg["success"] and report["period"] == got["period"] and len(report["days"]) == 4
    assert msg["result"]["running"] is False and report["notes"] == got["notes"]        # in words, as a run gives
    await ws.send_json({"id": 2, "type": f"{DOMAIN}/simulation", "entry_id": world.entry.entry_id, "language": "es"})
    said = (await ws.receive_json())["result"]["report"]
    assert said["note_keys"] == report["note_keys"] and said["notes"] != report["notes"]


async def test_the_websocket_stops_a_run_and_says_so_in_the_users_language(
        hass: HomeAssistant, world: World, options, hass_ws_client, hass_read_only_access_token):
    ws = await hass_ws_client(hass)
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await world.install(options, at=AT)
    entry = {"entry_id": world.entry.entry_id}
    started, slow_run = _slow_run()
    with patch.object(simulate.sim, "run", slow_run):
        await ws.send_json({"id": 1, "type": f"{DOMAIN}/simulate", "days": 3, "language": "es", **entry})
        assert await hass.async_add_executor_job(started.wait, 10), "the run never started"
        await reader.send_json({"id": 1, "type": f"{DOMAIN}/simulate_stop", **entry})
        assert (await reader.receive_json())["error"]["code"] == "unauthorized"
        await ws.send_json({"id": 2, "type": f"{DOMAIN}/simulation", **entry})
        assert (await ws.receive_json())["result"] == {"running": True, "report": None}
        await ws.send_json({"id": 3, "type": f"{DOMAIN}/simulate_stop", **entry})
        got = {m["id"]: m for m in [await ws.receive_json(), await ws.receive_json()]}
    assert got[3]["result"] == {"stopping": True}
    assert got[1]["error"]["code"] == "sim_stopped" and got[1]["error"]["message"].startswith("La simulaci")
    await ws.send_json({"id": 4, "type": f"{DOMAIN}/simulate_stop", **entry})
    assert (await ws.receive_json())["result"] == {"stopping": False}


async def test_the_websocket_runs_one_for_admins_only(hass: HomeAssistant, world: World, options, hass_ws_client,
                                                      hass_read_only_access_token):
    ws = await hass_ws_client(hass)                       # signed in before the clock moves to the install
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    await world.install(options, at=AT)
    await ws.send_json({"id": 1, "type": f"{DOMAIN}/simulate", "entry_id": world.entry.entry_id, "days": 2,
                        "traces": True})
    msg = await ws.receive_json()
    assert msg["success"] and msg["result"]["notes"] and all(d["trace"] for d in msg["result"]["days"])
    await ws.send_json({"id": 2, "type": f"{DOMAIN}/simulate", "entry_id": world.entry.entry_id, "days": 401})
    assert not (await ws.receive_json())["success"]

    await reader.send_json({"id": 1, "type": f"{DOMAIN}/simulation", "entry_id": world.entry.entry_id})
    msg = await reader.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"


async def test_the_action_is_there_before_any_entry_loads(hass: HomeAssistant):
    """Registered at the integration's setup: with no entry loaded it answers in words, not 'not found'."""
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, DOMAIN, {})
    assert hass.services.has_service(DOMAIN, "simulate")
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "simulate", {"config_entry_id": "nope"}, blocking=True,
                                       return_response=True)
    assert err.value.translation_key == "sim_no_entry"


async def test_removing_the_entry_removes_its_stored_report(hass: HomeAssistant, world: World, options,
                                                             hass_storage):
    await world.install(options, at=AT)
    await act(hass, world, days=2)
    key = simulate.store_key(world.entry.entry_id)
    assert key in hass_storage
    assert await hass.config_entries.async_remove(world.entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage and world.entry.entry_id not in simulate.simulations(hass).reports


def test_stopping_home_assistant_stops_runs_on_the_event_loop():
    """The stop listener is a callback: it reads the running flags on the loop, not in the executor."""
    from homeassistant.core import is_callback
    assert is_callback(simulate.on_stop(simulate.Simulations()))


async def test_an_install_with_no_site_simulates_at_home_assistants_location(hass: HomeAssistant, world: World,
                                                                             options):
    """F-222: the site left empty is Home Assistant's own location, for the simulator as for the runtime.
    A run with and without an override works; the location is the same as the runtime's."""
    options["settings"].pop("site")
    await world.install(options, at=AT)
    plain = await act(hass, world, days=3)
    over = await act(hass, world, days=3, settings={"budget.summer": 50, "budget.winter": 50})
    assert plain["period"][2] == over["period"][2] == 3
    assert over["settings_changed"] == ["budget.summer", "budget.winter"]
    assert world.rt.settings.site.latitude == hass.config.latitude
