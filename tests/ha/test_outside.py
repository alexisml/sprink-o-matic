"""Someone else waters during the night, through Home Assistant (F-213). The rules and their whole nights are in
`core/test_outside.py`; here, that a real run reaches them, once, over a reload, and before the night's next step."""
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .harness import World

AT = dt.datetime(2027, 1, 20, 23, 0)          # installed: the first night is the 21st, from 00:05
LAWN = "switch.valve_1"


@pytest.mark.parametrize(("mode", "states_kept", "known"), [("live", True, 18), ("dry_run", True, 18),
                                                            ("live", False, 10)])
async def test_theirs_comes_off_what_is_owed(hass: HomeAssistant, world: World, options, mode, states_kept, known):
    """The lawn's valve is open from 00:02 to 00:20, and at 00:10 the entry reloads: all 18 minutes count. Or Home
    Assistant restarts: a known limit, only the 10 minutes since then do, as nothing says since when it was open."""
    options["settings"]["supply"] = {"type": "unlimited"}
    await world.install(options, at=AT)
    await (world.go_live() if mode == "live" else world.select("select.sprink_o_matic_mode", mode))
    await world.until(dt.time(0, 2))
    world.set(LAWN, "on")
    await world.until(dt.time(0, 10))
    owed = world.rt.state.night.owed_l["lawn"]
    assert world.rt.state.night.reason == "busy"
    await world.restart(states_kept=states_kept)
    await world.until(dt.time(0, 20))
    world.set(LAWN, "off")
    await world.minutes(1)
    theirs = world.rt.state.runs[-1]
    assert theirs.source == "manual" and theirs.minutes == pytest.approx(known, abs=0.1)
    assert world.rt.state.night.outside_l == {"lawn": theirs.litres}
    left = world.rt.state.night.owed_l["lawn"]
    assert world.log.count(f"Lawn: someone else watered {theirs.litres:.0f} L (estimated); "
                           f"{left:.0f} L still owed tonight") == 1
    await world.restart()                                                                 # kept, and not twice
    await world.until(dt.time(7, 30))
    night = world.rt.state.nights[-1]
    assert night.outside_l == {"lawn": theirs.litres} and night.short_l == {}
    assert owed - 75 <= night.delivered_l["lawn"] + theirs.litres <= owed + 1             # under a pass is dropped
    assert "by someone else" in hass.states.get("sensor.sprink_o_matic_last_night").state
    zones = world.attrs("sensor.sprink_o_matic_last_night")["zones"]
    assert zones["lawn"]["outside_l"] == round(theirs.litres)


@pytest.mark.parametrize("whose", ["theirs", "ours"])
async def test_a_step_before_the_booking_knows_of_the_run(hass: HomeAssistant, world: World, options, whose):
    """The valve closes 2 seconds before the minute's step, and is booked 5 after it closed: the night waits for
    theirs, and reads the tank without the water either drew."""
    await world.install(options, at=AT, tank_full=True)
    await world.go_live()
    await world.until(dt.time(0, 4) if whose == "theirs" else dt.time(0, 10))
    if whose == "theirs":
        world.set(LAWN, "on")
        await world.minutes(8)
    else:
        assert world.rt.state.night.watering.zone == "lawn"
    n = len(world.rt.state.runs)
    snaps = []
    read = world.rt._snapshot
    world.rt._snapshot = lambda state, now: snaps.append((read(state, now), state)) or snaps[-1][0]
    world.freezer.tick(dt.timedelta(seconds=28))
    world.set(LAWN, "off")
    await hass.async_block_till_done()
    world.freezer.tick(dt.timedelta(seconds=2))
    world.rt._minute(dt.datetime.now(dt.UTC))
    snap, state = snaps[-1]
    assert len(world.rt.state.runs) == n and snap.unbooked is (whose == "theirs")
    before = world.rt.inputs.snapshot(snap.now, state.tank).tank_available_l
    minutes = 8.5 if whose == "theirs" else 5
    assert before - snap.tank_available_l == pytest.approx(minutes * 25, abs=30)
    if whose == "theirs":
        assert world.rt.state.night.reason == "busy" and world.rt.state.night.watering is None
    world.freezer.tick(dt.timedelta(seconds=6))
    async_fire_time_changed(hass, dt.datetime.now(dt.UTC))
    await hass.async_block_till_done()
    assert len(world.rt.state.runs) == n + 1
    assert not read(world.rt.state, dt.datetime.now(dt.UTC)).unbooked
