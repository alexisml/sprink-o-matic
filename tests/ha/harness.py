"""End-to-end harness: the integration in Home Assistant's test instance, in a made-up world.

The world is the station (its sensors every minute and its hourly statistics), the forecast, and a fake
controller (valves, its per-run limit, online, a stuck valve, a daily cap, the last run's minutes). Each of
them is a value or a function of the time, so a scenario changes only what it is about. Time moves with
the frozen clock one minute at a time, so every timer fires as it would in a house.

    world = World(hass, freezer); await world.install(options)     # or the `world` / `house` fixtures
    world.sensors["sensor.wind"] = lambda t: 30 if t.hour == 0 else 2
    await world.until(dt.time(4, 0))

`install` takes what a house may differ in: the controller's limit (None: it never reports), the tank
never marked full, Home Assistant's language. `go_live` selects Live: the integration's own valve driver
(actuator.py) calls `switch.turn_on/off` and `number.set_value`, and the fake controller answers those
calls: its valves obey, or disobey as told.
"""
from __future__ import annotations

import datetime as dt
import json
import threading
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.sprink_o_matic import inputs, probes, sun
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import sim, stored
from custom_components.sprink_o_matic.core import state as S

Value = float | str | None | Callable[[dt.datetime], Any]

# what the station reports every minute (a measurement goes stale when it stops reporting)
STATION = {"sensor.wind": 2.0, "sensor.gust": 4.0, "sensor.t": 30.0, "sensor.rh": 40.0, "sensor.solar": 850.0,
           "sensor.rain_today": 0.0}
# its hourly statistics, as the recorder gives them (mean, or the change over the hour); None = a gap
HOURLY = {"sensor.t": 30.0, "sensor.rh": 40.0, "sensor.wind": 10.0, "sensor.solar": 850.0,
          "sensor.rain_today": 0.0}
# the fake controller: on/off and number entities report only when they change
CONTROLLER = {"number.limit": "15", "binary_sensor.online": "on", "binary_sensor.stuck": "off",
              "binary_sensor.cap": "off", "switch.valve_1": "off", "switch.valve_2": "off"}
CONTROLLER_INPUTS = {"device_limit": "number.limit", "device_online": "binary_sensor.online",
                     "valve_stuck": "binary_sensor.stuck", "daily_cap": ["binary_sensor.cap"],
                     "forecast": "weather.home"}
WORLD_KEY = "sprink_o_matic_test_world"
START = dt.datetime(2026, 12, 16, 23, 0)        # local; the first night is the 17th, from 00:05


def _at(v: Value, t: dt.datetime):
    return v(t) if callable(v) else v


def _float(v) -> float | None:
    return None if v is None else float(v)


async def fire(hass: HomeAssistant, *, background: bool = True) -> None:
    """The timers due now fire, and this waits for the work they start. A time-pattern listener's job (the
    hourly balance) runs as a background task, and the balance waits on the recorder's thread: wait for it
    too (unless `background` is False), or a slow machine reads too early."""
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=background)


class World:
    def __init__(self, hass: HomeAssistant, freezer) -> None:
        self.hass, self.freezer = hass, freezer
        self.tz = dt_util.get_time_zone(hass.config.time_zone)
        self.sensors: dict[str, Value] = dict(STATION)
        self.hourly: dict[str, Value] = dict(HOURLY)
        self.forecast_mm: Value = 0.0               # forecast rain per hour, by the hour's start
        self.asked: list[dict] = []                 # the forecast's calls
        self.calls: list[tuple[str, str]] = []      # every service call (domain, service)
        self.log: list[str] = []                    # the logbook
        self.entry: MockConfigEntry | None = None
        self.statistics_calls = 0
        self.units: dict[str, str] = {}             # a sensor's unit, when it reports one
        self.compiled: dt.datetime | None = None    # the recorder's hours end here (None: it has them all)
        self.whole = False                          # every input chosen is there, with nothing that raises a repair
        self.driven: list[tuple[str, str, dt.datetime]] = []   # Live: (Open/Close, zone, when) asked of a valve
        self.disobeys: dict[str, tuple[str, ...]] = {}         # Live: zone -> what its valve ignores
        self._timers: dict[str, dt.datetime] = {}               # Live: valve -> when the controller closes it
        self.late: dict[str, dt.timedelta] = {}                 # Live: zone -> how late its valve reports
        self._later: list[tuple[dt.datetime, str, str]] = []    # (when, entity, state) reports still to come
        self.refuse = 0                                         # Live: switch calls the controller refuses
        self._refusing = 0
        self._patches: list = []
        self.events: list[dict] = []                # what the integration announced on the bus (D-51)
        self.run_time: dict[str, float] = {}        # Live: each run-time number as last set
        hass.data[WORLD_KEY] = self                 # for the older tests' `minutes(hass, freezer, n)`

    # ---- what Home Assistant asks of the world ---------------------------------------------------

    def statistics(self, _hass, start, end, ids, _period, _units, types):
        """The recorder's hourly statistics: one row per hour from the world's hourly values, for each
        entity asked (an entity without them is left out, as the recorder does), every type the value. Its hours are
        UTC's, the first one not before `start`: where the clocks are half an hour off, none begins at a local hour."""
        self.statistics_calls += 1
        out = {}
        for entity in ids:
            rows, h = [], start + dt.timedelta(seconds=-start.timestamp() % 3600)
            while h < end:
                v = _at(self.hourly.get(entity), h)
                if v is not None and (self.compiled is None or h < self.compiled):
                    rows.append({"start": h.timestamp()} | {kind: float(v) for kind in types})
                h += dt.timedelta(hours=1)
            if rows:
                out[entity] = rows
        return out

    async def _forecast(self, call):
        self.asked.append(call.data)
        start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        hours = [start + dt.timedelta(hours=i) for i in range(48)]
        return {"weather.home": {"forecast": [{"datetime": h.isoformat(), "precipitation": _at(self.forecast_mm, h)}
                                              for h in hours]}}

    def report(self) -> None:
        """The station's measurements report now (None = unavailable)."""
        now = dt_util.now(self.tz)
        for e, v in self.sensors.items():
            x = _at(v, now)
            self.hass.states.async_set(e, "unavailable" if x is None else str(x), (
                {"unit_of_measurement": u} if (u := self.units.get(e)) else {}) | (
                {"state_class": "measurement"} if self.whole else {}))

    # ---- setting up --------------------------------------------------------------------------------

    async def install(self, options: dict, *, at: dt.datetime = START, mode: str = "dry_run",
                      limit: str | None = "15", tank_full: bool = True, language: str | None = None,
                      whole: bool = False) -> MockConfigEntry:
        """Installed at `at` (local) after 30 days of the hourly weather, the tank marked full (unless
        `tank_full` is False), the controller's limit `limit` (None: never reported), Home Assistant in
        `language` (its default if None). `whole`: with nothing missing that raises a repair."""
        self.freezer.move_to(at.replace(tzinfo=self.tz))
        if language:
            self.hass.config.language = language
        options["entities"] |= CONTROLLER_INPUTS
        options["settings"]["tank"] = {"float_band_l": 500, "fill_lpm": 40} | options["settings"]["tank"]
        if whole:
            self.whole = True
            self.hass.states.async_set("weather.home", "sunny", {"supported_features": 3})
            for i, z in enumerate(options["entities"]["zones"].values(), 1):
                z["run_time"] = f"number.run_{i}"
                self.set(z["run_time"], "15")
                if z.get("last_run_minutes"):
                    self.set(z["last_run_minutes"], "0")
        self.report()
        for e, v in (CONTROLLER | {"number.limit": limit}).items():
            if v is not None:
                self.hass.states.async_set(e, v)
        self.hass.services.async_register("weather", "get_forecasts", self._forecast,
                                          supports_response=SupportsResponse.ONLY)
        # Every listener is a callback: a plain function would run in an executor thread, late under load
        # (pytest-xdist), and a test would read its list before it was written.
        self.hass.bus.async_listen("call_service", callback(lambda e: self.calls.append((e.data["domain"],
                                                                                          e.data["service"]))))
        self.hass.bus.async_listen("logbook_entry", callback(lambda e: self.log.append(e.data["message"])))
        self.hass.bus.async_listen("call_service", self._controller)       # the fake controller (Live)
        self.hass.bus.async_listen(f"{DOMAIN}_event", callback(lambda e: self.events.append(dict(e.data))))
        self.entry = MockConfigEntry(domain=DOMAIN, title="Sprink-O-Matic", data={}, options=options)
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        for service in ("turn_on", "turn_off"):          # the controller's switches (after the platform loads)
            self.hass.services.async_register("switch", service, self._switch_call)
        self.hass.services.async_register("number", "set_value", callback(lambda call: None))     # and its run times
        if tank_full:
            await self.press("button.sprink_o_matic_tank_full")
        await self.select("select.sprink_o_matic_mode", mode)
        self.calls.clear()
        return self.entry

    async def press(self, entity: str) -> None:
        await self.hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)

    async def select(self, entity: str, option: str) -> None:
        await self.hass.services.async_call("select", "select_option", {"entity_id": entity, "option": option},
                                            blocking=True)
        await self.hass.async_block_till_done()

    async def restart(self, down_min: int = 0, before_started: Callable[[], Any] | None = None,
                      states_kept: bool = True, late: dict[str, str | None] | None = None) -> None:
        """Home Assistant restarts: the entry unloads (saving its state), `down_min` minutes pass with the
        station still reporting, and it sets up again while Home Assistant is starting; then Home Assistant
        has started, and the recorder has compiled the hours it was down (and the one it stopped in) only then, as
        Home Assistant's does. `before_started`: what happens in between (another integration loading late).
        `states_kept` False: as a real restart, the valves report again only once it has set up, so how long
        they have been on isn't known; True, as here a reload would, their states stay. `late`:
        entities of integrations that load after ours, and what each says at our set-up ("unavailable", as Home
        Assistant writes for a registered entity, or None: no state yet); they report no more by themselves, and
        what was kept in memory is gone, as in a real restart (without it, both stay as they were)."""
        assert await self.hass.config_entries.async_unload(self.entry.entry_id)
        await self.hass.async_block_till_done()
        valves = {} if states_kept else {v: st.state for z in self.entry.options["entities"]["zones"].values()
                                         if (v := z.get("valve")) and (st := self.hass.states.get(v))}
        for v in valves:
            self.hass.states.async_remove(v)
        await self.minutes(down_min)
        if late is not None:
            for kept in (inputs.RAIN_SAMPLES, probes.SAMPLES):
                self.hass.data.pop(kept, None)
            for e, said in late.items():
                self.sensors.pop(e, None)
                self.hass.states.async_remove(e)
                if said is not None:
                    self.hass.states.async_set(e, said, {"restored": True})
        now = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)            # as the recorder's
        self.compiled = now - dt.timedelta(hours=1 + down_min // 60)
        self.hass.set_state(CoreState.not_running)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await self.hass.async_block_till_done()
        for v, state in valves.items():
            self.set(v, state)
        if before_started:
            before_started()
        self.compiled = None
        self.hass.set_state(CoreState.running)
        self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await self.hass.async_block_till_done()

    # ---- time ----------------------------------------------------------------------------------------

    async def minutes(self, n: int, each: Callable[[], Any] | None = None, station: bool = True,
                      background: bool = True) -> None:
        """`n` minutes, one at a time; the station reports every minute unless `station` is False. Each
        step waits for the work it starts; with `background` False not for background tasks (a test
        that holds the hourly balance open while the night steps)."""
        for _ in range(n):
            for half in (0, 1):                     # :00 and :30, so each timer fires at its own second
                self.freezer.tick(dt.timedelta(seconds=30))
                if station and dt_util.utcnow().second < 30:
                    self.report()
                for valve, at in list(self._timers.items()):      # the controller's own timer closes it
                    if dt_util.utcnow() >= at:
                        del self._timers[valve]
                        self._reporter(next((k for k, z in self.entry.options["entities"]["zones"].items()
                                             if z.get("valve") == valve), ""))(valve, "off")
                for item in [x for x in self._later if x[0] <= dt_util.utcnow()]:     # late reports
                    self._later.remove(item)
                    self.set(item[1], item[2])
                await fire(self.hass, background=background)
            if each:
                each()

    async def until(self, when: dt.time | dt.datetime, **kw) -> None:
        """Minute by minute until `when`: a local time (the next one) or an aware moment."""
        now = dt_util.now(self.tz)
        if isinstance(when, dt.time):
            when = dt.datetime.combine(now.date(), when, self.tz)
            when += dt.timedelta(days=1) if when <= now else dt.timedelta()
        await self.minutes(round((when - now).total_seconds() / 60), **kw)

    async def jump(self, to: dt.datetime) -> None:
        """Home Assistant is off until `to` (aware) and starts then: days no test reads, without their minutes."""
        self.freezer.move_to(to)
        self.report()
        await self.restart()

    # ---- the same world, for the simulator ----------------------------------------------------------

    async def sim_inputs(self) -> sim.Inputs:
        """What the simulator needs to replay this world: the station hours as the runtime builds them (its own
        reader and row builder), each minute's wind and gust as the integration reads them, the forecast as
        served, and Home Assistant's sunrise."""
        ent = self.entry.options["entities"]
        first = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - dt.timedelta(days=32)
        hours = await self.rt._hours(first, first + dt.timedelta(hours=36 * 24 - 1))

        def reported(entity, t):                  # the value the station reported at the minute's :00
            return _float(_at(self.sensors.get(entity), t.replace(second=0, microsecond=0)))

        def minute(t):                            # as read; the simulator takes the night's mean as the night does
            return sim.Minute(reported(ent["wind"], t), reported(ent["gust"], t), None)

        def forecast(now):
            start = now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)
            rows = [(start + dt.timedelta(hours=i), _at(self.forecast_mm, start + dt.timedelta(hours=i)), None)
                    for i in range(48)]
            return S.rain_ahead(rows, now)

        return sim.Inputs(tuple(hours), minute, forecast, lambda d: sun.day(self.hass, d),
                          raining_set=bool(ent.get("raining")))

    # ---- the fake controller ---------------------------------------------------------------------------

    def set(self, entity: str, state: str) -> None:
        self.hass.states.async_set(entity, state)

    async def water(self, valve: str, minutes: int, last_run: str | None = None, **kw) -> None:
        """Someone runs `valve` for `minutes` at the controller (its last-run sensor reports after)."""
        self.set(valve, "on")
        await self.minutes(minutes, **kw)
        if last_run:
            self.set(last_run, str(minutes))
        self.set(valve, "off")

    async def go_live(self, disobeys: dict[str, tuple[str, ...]] | None = None) -> None:
        """Live (as an automation or the system would select it). `disobeys` = {zone: ("open", "close")}:
        what that zone's valve ignores (Close and its own timer both, for "close")."""
        self.disobeys = disobeys or {}
        await self.select("select.sprink_o_matic_mode", "live")

    @callback
    def _controller(self, event) -> None:
        """The fake controller answers the valve driver's calls. A valve switched on runs for its zone's
        run-time number (as last set) or, without one, the controller's own limit, then its timer closes it."""
        d = event.data
        ids = d.get("service_data", {}).get("entity_id")
        ids = [ids] if isinstance(ids, str) else list(ids or ())
        zones = self.entry.options["entities"]["zones"] if self.entry else {}
        for entity in ids:
            if (d["domain"], d["service"]) == ("number", "set_value"):
                self.run_time[entity] = float(d["service_data"]["value"])
                self.set(entity, str(d["service_data"]["value"]))
                continue
            zone = next((k for k, z in zones.items() if z.get("valve") == entity), None)
            if d["domain"] != "switch" or d["service"] not in ("turn_on", "turn_off"):
                continue
            if zone is None:                        # a valve no zone has (any more): `disobeys` has it by entity
                self.driven.append(("Open" if d["service"] == "turn_on" else "Close", entity, dt_util.now(self.tz)))
                if "close" not in self.disobeys.get(entity, ()):
                    self.set(entity, "on" if d["service"] == "turn_on" else "off")
                continue
            ignores = self.disobeys.get(zone, ())
            on = d["service"] == "turn_on"
            self.driven.append(("Open" if on else "Close", zone, dt_util.now(self.tz)))
            if self.refuse:                         # refused: nothing changes, and the call fails
                self.refuse -= 1
                self._refusing += 1
                continue
            report = self._reporter(zone)
            if on and "open" not in ignores:
                report(entity, "on")
                if "close" not in ignores:
                    minutes = self.run_time.get(zones[zone].get("run_time") or "", None)
                    minutes = minutes if minutes is not None else float(self.hass.states.get("number.limit").state)
                    self._timers[entity] = dt_util.utcnow() + dt.timedelta(minutes=minutes)
            elif not on and "close" not in ignores:
                self._timers.pop(entity, None)
                report(entity, "off")

    def _reporter(self, zone: str) -> Callable[[str, str], None]:
        if not (delay := self.late.get(zone)):
            return self.set
        return lambda entity, state: self._later.append((dt_util.utcnow() + delay, entity, state))

    async def _switch_call(self, call) -> None:
        """The switch actions themselves: they fail when the controller refused (see _controller)."""
        if self._refusing:
            self._refusing -= 1
            raise HomeAssistantError("the controller refused")

    def stop(self) -> None:
        rt = getattr(self.entry, "runtime_data", None)
        if rt is not None:                          # whatever a test did, its state is read back whole (D-93)
            assert stored.load(json.loads(json.dumps(stored.dump(rt.state))), rt.state)[1] == ()
        for p in self._patches:
            p.stop()
        self._patches.clear()

    # ---- what the integration shows -------------------------------------------------------------------

    @property
    def rt(self):
        return self.entry.runtime_data

    def attrs(self, entity: str) -> dict:
        return dict(self.hass.states.get(entity).attributes)

    def zone(self, zone: str) -> dict:
        """Last night's row for `zone` on the last-night sensor."""
        return self.attrs("sensor.sprink_o_matic_last_night")["zones"][zone]


def on_the_loop(monkeypatch, name: str) -> list[tuple]:
    """The arguments of each call of core/state.py's `name` the integration itself makes, on the event loop: a
    replay (F-217, F-228) runs the same function in a thread of its own."""
    calls, real = [], getattr(S, name)

    def spy(*args, **kw):
        if threading.current_thread() is threading.main_thread():
            calls.append(args)
        return real(*args, **kw)
    monkeypatch.setattr(S, name, spy)
    return calls


@pytest.fixture
async def world(hass: HomeAssistant, freezer):
    """A world, its statistics wired; installed by the test (`await world.install(options)`)."""
    w = World(hass, freezer)
    with patch("custom_components.sprink_o_matic.history.statistics_during_period", side_effect=w.statistics):
        yield w
    w.stop()


@pytest.fixture
async def house(world: World, options):
    """Installed at 23:00 local after 30 dry days, tank marked full, a calm night ahead, in Dry run."""
    entry = await world.install(options)
    yield entry, world.calls, world.asked


async def minutes(hass, freezer, n, each=None, station=True):
    """The older tests' driver: `n` minutes of the world installed by `house`."""
    await hass.data[WORLD_KEY].minutes(n, each=each, station=station)
