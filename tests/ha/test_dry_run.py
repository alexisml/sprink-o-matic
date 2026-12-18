"""B3: a dry-run night runs in real time, books only to the ledger, and never
reaches a valve or a notification; outside runs are booked as they happen."""
import datetime as dt
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.sprink_o_matic import actuator, notifier
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import night as night_mod
from custom_components.sprink_o_matic.core.messages import Message
from custom_components.sprink_o_matic.core.model import Mode

WORLD = {"sensor.wind": "2", "sensor.gust": "4", "number.limit": "15", "sensor.t": "30", "sensor.rh": "40",
         "sensor.solar": "900", "sensor.rain_today": "0"}


def dry_station(hass_, start, end, ids, period, units, types):
    (entity,) = ids
    (kind,) = types
    value = {"sensor.t": 30.0, "sensor.rh": 40.0, "sensor.wind": 10.0, "sensor.solar": 900.0,
             "sensor.rain_today": 0.0}[entity]
    rows, h = [], start
    while h < end:
        rows.append({"start": h.timestamp(), kind: value})
        h += dt.timedelta(hours=1)
    return {entity: rows}


@pytest.fixture
async def house(hass: HomeAssistant, options, freezer):
    """Installed at 23:00 local after 30 dry days, tank marked full, a calm night ahead."""
    freezer.move_to(dt.datetime(2026, 12, 16, 23, 0, tzinfo=dt_util.get_time_zone(hass.config.time_zone)))
    options["entities"] |= {"device_limit": "number.limit", "forecast": "weather.home"}
    options["settings"]["tank"] |= {"float_band_l": 900, "fill_lpm": 16}
    for e, v in WORLD.items() | {"switch.valve_1": "off", "switch.valve_2": "off"}.items():
        hass.states.async_set(e, v)
    asked = []

    async def forecast(call):
        asked.append(call.data)
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        return {"weather.home": {"forecast": [{"datetime": (start + dt.timedelta(hours=i)).isoformat(),
                                               "precipitation": 0.0} for i in range(48)]}}

    hass.services.async_register("weather", "get_forecasts", forecast, supports_response=SupportsResponse.ONLY)
    calls = []
    hass.bus.async_listen("call_service", lambda e: calls.append((e.data["domain"], e.data["service"])))
    entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
    entry.add_to_hass(hass)
    with patch("custom_components.sprink_o_matic.runtime.statistics_during_period", side_effect=dry_station):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        await hass.services.async_call("button", "press", {"entity_id": "button.sprink_o_matic_tank_full"},
                                       blocking=True)
        await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                                   "option": "dry_run"}, blocking=True)
        calls.clear()
        yield entry, calls, asked


async def minutes(hass, freezer, n, each=None, station=True):
    """`n` minutes; the station's measurements report every minute unless `station` is False.
    On/off and number entities don't: they report only when they change."""
    for _ in range(n):
        freezer.tick(dt.timedelta(minutes=1))
        if station:
            for e in (e for e in WORLD if e.startswith("sensor.")):
                hass.states.async_set(e, hass.states.get(e).state)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        if each:
            each()


async def test_a_dry_run_night_plans_logs_and_opens_nothing(hass: HomeAssistant, house, freezer):
    entry, calls, asked = house
    log = []
    hass.bus.async_listen("logbook_entry", lambda e: log.append(e.data["message"]))
    await minutes(hass, freezer, 7 * 60 + 30, each=lambda: (
        hass.states.get("switch.valve_1").state == "off" == hass.states.get("switch.valve_2").state) or pytest.fail())
    assert set(calls) == {("weather", "get_forecasts")} and asked        # it reads the forecast; nothing else
    last = hass.states.get("sensor.sprink_o_matic_last_night")
    assert last.attributes["dry_run"] is True and last.attributes["stopped"] is None
    lawn, verge = last.attributes["zones"]["lawn"], last.attributes["zones"]["verge"]
    assert lawn["why"] == "water" and lawn["limited_by"] == "dose_max" and lawn["mm"] == 10.0
    assert (lawn["passes"], lawn["minutes"], lawn["litres"]) == (9, 120, 3000)
    assert lawn["start"].startswith("2026-12-17T00:0") and verge["passes"] > 0     # the first tick after 00:05
    assert any(m.startswith("Lawn: water 3000 L") for m in log)                       # the verdict
    assert sum(m.startswith("would open Lawn") for m in log) == 9                     # each pass
    assert float(hass.states.get("sensor.sprink_o_matic_zone_water_lawn").state) == 0  # ledger only
    assert entry.runtime_data.state.runs[-1].source == "dry_run"


async def test_the_gates_stay_shut_outside_live(hass: HomeAssistant, house):
    entry, calls, _ = house
    rt = entry.runtime_data
    for mode in (Mode.OFF, Mode.DRY_RUN, Mode.LIVE):        # Live too: this build doesn't offer it
        rt.state = rt.state.__class__(**{**rt.state.__dict__, "mode": mode})
        assert await actuator.async_do(rt, night_mod.Open("lawn", 1, 5, False)) is False
        assert await actuator.async_do(rt, night_mod.Close("lawn", 1)) is False
        assert await notifier.async_send(rt, Message("restart.live")) is False
    assert calls == []


async def test_an_outside_watering_is_booked_and_holds_the_dry_run(hass: HomeAssistant, house, freezer):
    """Tonight's manual 40 min (lawn 12, verge 8, lawn 12, verge 8) through the controller."""
    entry, _, _ = house
    await minutes(hass, freezer, 64)                     # 00:04
    reasons = []
    for valve, last_run, run in (("switch.valve_1", "sensor.last_run_1", 12), ("switch.valve_2", None, 8),
                                 ("switch.valve_1", "sensor.last_run_1", 12), ("switch.valve_2", None, 8)):
        hass.states.async_set(valve, "on")
        await minutes(hass, freezer, run, each=lambda: reasons.append(entry.runtime_data.state.night.reason))
        if last_run:
            hass.states.async_set(last_run, str(run))
        hass.states.async_set(valve, "off")
        await minutes(hass, freezer, 1)
    assert reasons[1:12] == ["busy"] * 11                # the dry run waited while someone else watered
    rt = entry.runtime_data
    manual = [(r.zone, r.minutes, r.litres) for r in rt.state.runs if r.source == "manual"]
    assert manual == [("lawn", 12, 300), ("verge", pytest.approx(8), pytest.approx(200)),
                      ("lawn", 12, 300), ("verge", pytest.approx(8), pytest.approx(200))]
    assert float(hass.states.get("sensor.sprink_o_matic_zone_water_lawn").state) == 600
    assert "lawn" not in rt.state.memory or rt.state.memory["lawn"].last_watered is None   # 600 L < 5 mm


async def test_the_plan_shows_before_the_night_and_gives_way_to_it(hass: HomeAssistant, house, freezer):
    entry, calls, _ = house
    summary = hass.states.get("sensor.sprink_o_matic_summary")
    assert summary.state == ("Plan for tonight (as of 23:00): Lawn 120 min in 9 passes, 00:05-03:04, 3000 L "
                             "(estimated) · Verge 80 min in 6 passes, 03:04-05:13, 2000 L (estimated), ~$ 50")
    a = summary.attributes
    assert a["plan"] is True and a["night"] == "2026-12-17" and a["cost"] > 0
    assert (a["soak_min"], a["soak_factor"]) == (0, 0.0)
    assert a["zones"]["lawn"]["litres"] == 3000 and a["zones"]["lawn"]["limited_by"] == "dose_max"
    rt = entry.runtime_data
    assert "lawn" not in rt.state.memory and rt.state.runs == ()                      # a plan saves nothing
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "off"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.sprink_o_matic_summary").state.startswith("Off. If it were on: Plan for tonight")
    await hass.services.async_call("select", "select_option", {"entity_id": "select.sprink_o_matic_mode",
                                                               "option": "dry_run"}, blocking=True)
    await minutes(hass, freezer, 66)                                                   # 00:06: the night began
    now = hass.states.get("sensor.sprink_o_matic_summary")
    assert now.state.startswith("Lawn: water 3000 L") and now.attributes["plan"] is False


async def test_a_failing_plan_leaves_the_rest_running(hass: HomeAssistant, options):
    with patch("custom_components.sprink_o_matic.core.state.plan", side_effect=RuntimeError("boom")), \
            patch("custom_components.sprink_o_matic.runtime.statistics_during_period", return_value={}):
        entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.states.get("sensor.sprink_o_matic_summary").attributes["plan"] is False
    assert hass.states.get("select.sprink_o_matic_mode").state == "off"



async def test_the_trace_shows_how_each_decision_was_reached(hass: HomeAssistant, house, freezer):
    import json

    from homeassistant.components.recorder import history

    def trace(entity):
        return hass.states.get(entity).attributes["trace"]

    plan = trace("sensor.sprink_o_matic_summary")
    assert [s["check"] for s in plan["inputs"]] == ["objectives", "distribution", "split", "weather", "window"]
    assert [s["check"] for s in plan["zones"]["lawn"]][-1] == "if_watered"
    assert all(s.get("says") for part in (plan["inputs"], plan["run"], *plan["zones"].values()) for s in part)
    assert plan["run"][0]["out"] == "run" and plan["run"][-1]["check"] == "end"
    await minutes(hass, freezer, 7 * 60 + 30)
    last = trace("sensor.sprink_o_matic_last_night")
    names = {k: [s["check"] for s in v] for k, v in plan["zones"].items()}
    assert {k: [s["check"] for s in v] for k, v in last["zones"].items()} == names
    assert last["run"][0]["did"].startswith("lawn ")
    assert hass.states.get("sensor.sprink_o_matic_summary").attributes["night"] == "2026-12-18"   # next plan
    assert last["rules"]["due"] == "deficit >= due" and "rule" not in last["zones"]["lawn"][0]
    size = len(json.dumps(last))
    assert size < 16_384, size
    await hass.async_add_executor_job(hass.data["recorder_instance"].block_till_done)
    rec = await hass.async_add_executor_job(
        history.get_last_state_changes, hass, 1, "sensor.sprink_o_matic_last_night")
    (state,) = rec["sensor.sprink_o_matic_last_night"]
    assert "trace" not in state.attributes and "zones" in state.attributes         # kept out of the recorder


async def test_a_station_silent_for_15_minutes_holds_the_night_for_wind(hass: HomeAssistant, house, freezer):
    """F-224: wind and gust not reported within 15 minutes count as unknown, and unknown wind waits."""
    entry, _, _ = house
    await minutes(hass, freezer, 66, station=False)                    # 00:06: the night began, no report since 23:00
    n = entry.runtime_data.state.night
    assert n.phase is night_mod.Phase.WAITING and n.reason == "wind" and not n.passes
    await minutes(hass, freezer, 2)                                    # the station reports again
    assert entry.runtime_data.state.night.phase is night_mod.Phase.WATERING


async def test_a_stuck_valve_on_and_quiet_still_stops_the_night(hass: HomeAssistant, house, freezer):
    """A 'valve didn't close' that turned on at 23:00 and never reported again still stops the night."""
    entry, _, _ = house
    entry.runtime_data.entities["valve_stuck"] = "binary_sensor.stuck"
    hass.states.async_set("binary_sensor.stuck", "on")
    await minutes(hass, freezer, 66)                                   # 00:06, the station reporting
    n = entry.runtime_data.state.night
    assert n.phase is night_mod.Phase.DONE and n.stopped == "valve_stuck"


async def test_a_raining_flag_on_and_quiet_still_holds_the_night(hass: HomeAssistant, house, freezer):
    entry, _, _ = house
    entry.runtime_data.entities["raining"] = "binary_sensor.raining"
    hass.states.async_set("binary_sensor.raining", "on")
    await minutes(hass, freezer, 66 + 60)                              # an hour into the window
    n = entry.runtime_data.state.night
    assert n.phase is night_mod.Phase.WAITING and n.reason == "rain" and not n.passes


async def test_the_plans_soil_reading_ages_from_now_not_from_the_night(hass: HomeAssistant, house, freezer):
    """The plan is worked out during the day for a night hours away: a probe that reported a minute ago
    is fresh, though the night starts more than 3 hours later."""
    entry, _, _ = house
    rt = entry.runtime_data
    rt.entities["zones"]["lawn"]["soil"] = "sensor.soil_1"
    hass.states.async_set("sensor.soil_1", "31")
    now = dt_util.now()
    outlook = await rt.async_outlook(now + dt.timedelta(hours=5), now)
    assert outlook.soil["lawn"] == 31


async def test_a_controller_away_at_the_window_waits_then_resumes(hass: HomeAssistant, house, freezer):
    entry, _, _ = house
    entry.runtime_data.entities["device_online"] = "binary_sensor.online"
    hass.states.async_set("binary_sensor.online", "unavailable")
    await minutes(hass, freezer, 70)                                   # 00:10: five minutes into the window
    n = entry.runtime_data.state.night
    assert n.phase is night_mod.Phase.WAITING and n.reason == "unreachable"
    hass.states.async_set("binary_sensor.online", "on")
    await minutes(hass, freezer, 2)
    assert entry.runtime_data.state.night.phase is night_mod.Phase.WATERING


async def test_a_controller_away_15_minutes_stops_the_night_with_the_alert(hass: HomeAssistant, house, freezer):
    entry, _, _ = house
    rt = entry.runtime_data
    rt.entities["device_online"] = "binary_sensor.online"
    hass.states.async_set("binary_sensor.online", "off")
    await minutes(hass, freezer, 66 + 15)
    assert rt.state.night.phase is night_mod.Phase.DONE and rt.state.night.stopped == "device_unreachable"
    assert "couldn't be reached" in rt.alert()


async def test_a_restart_mid_night_doesnt_use_up_the_outage(hass: HomeAssistant, house, freezer):
    """The controller's entities are unknown for a moment after a start: the night waits, but that isn't
    its one outage, so a real outage later still waits and resumes."""
    entry, _, _ = house
    entry.runtime_data.entities["device_online"] = "binary_sensor.online"
    hass.states.async_set("binary_sensor.online", "on")
    await minutes(hass, freezer, 70)                                   # 00:10, into the night
    with patch("custom_components.sprink_o_matic.runtime.statistics_during_period", side_effect=dry_station):
        assert await hass.config_entries.async_reload(entry.entry_id)  # a restart, as the night sees it
        await hass.async_block_till_done()
    rt = entry.runtime_data
    rt.entities["device_online"] = "binary_sensor.online"
    hass.states.async_set("binary_sensor.online", "unknown")
    await minutes(hass, freezer, 4)
    assert rt.state.night.outages == 0 and rt.state.night.phase is not night_mod.Phase.DONE
    hass.states.async_set("binary_sensor.online", "on")
    await minutes(hass, freezer, 3)
    hass.states.async_set("binary_sensor.online", "off")
    await minutes(hass, freezer, 4)
    assert rt.state.night.outages == 1 and rt.state.night.phase is not night_mod.Phase.DONE
