"""Blocks in Home Assistant (F-204): the zones of a block follow one another after a gap in seconds,
timed between the minute's steps, and the summary's plan lays out the same runs the night then makes."""
import datetime as dt

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .harness import World


async def _seconds(world: World, until: dt.time, every: int = 10) -> None:
    """Time in steps of `every` seconds, the station reporting each minute, until `until` (local)."""
    now = dt_util.now(world.tz)
    end = dt.datetime.combine(now.date() + dt.timedelta(days=now.time() > until), until, world.tz)
    while dt_util.now(world.tz) < end:
        world.freezer.tick(dt.timedelta(seconds=every))
        if dt_util.now(world.tz).second < every:
            world.report()
        async_fire_time_changed(world.hass)
        await world.hass.async_block_till_done()


def _blocks(options, **waits):
    options["settings"]["waits"] |= {"block_max_min": 14, "zone_gap_s": 30, "soak_min": 30} | waits   # Lawn's 120 min
    # don't fill whole blocks (8 x 14 + 8), so Verge shares the last one
    return options


async def test_the_next_zone_opens_the_gap_after_the_last_closed(hass: HomeAssistant, world: World, options):
    await world.install(_blocks(options))
    await world.until(dt.time(0, 0))
    await _seconds(world, dt.time(7, 30))
    n = world.rt.state.nights[-1]
    passes = list(n.passes)
    chained = [(a, b) for a, b in zip(passes, passes[1:]) if a.zone != b.zone]
    assert chained, passes
    for a, b in chained:
        gap = (b.start - a.end).total_seconds()
        assert 30 <= gap < 40 or gap >= 30 * 60, (a, b)       # the gap, to the timer's step; or a block's soak
    assert any(30 <= (b.start - a.end).total_seconds() < 40 for a, b in chained)


async def test_the_plan_lays_out_the_blocks_the_night_makes(hass: HomeAssistant, world: World, options):
    """The plan (the summary, before the night) and the night size runs with one function: same runs."""
    await world.install(_blocks(options))
    plan = world.rt.state.plan.summary
    planned = [(p.zone, p.minutes) for p in plan.passes]
    await world.until(dt.time(0, 0))
    await _seconds(world, dt.time(7, 30))
    ran = [(p.zone, p.minutes) for p in world.rt.state.nights[-1].passes]
    assert planned == ran and len({z for z, _ in ran}) == 2


async def test_a_reload_in_the_gap_opens_the_next_zone_when_it_ends(hass: HomeAssistant, world: World, options):
    """The gap is stored with the night: unloaded mid-gap (the wake is cancelled), set up again, the next
    zone still opens when the gap ends, not at the next block."""
    await world.install(_blocks(options, zone_gap_s=300))
    await world.until(dt.time(0, 0))
    def chaining() -> bool:                       # a gap with another zone owing at least a 3-min run
        n = world.rt.state.night
        return n.gap_until is not None and any(v >= 3 * 25 for k, v in n.owed_l.items() if k not in n.block_zones)

    for _ in range(8 * 60):                       # the loop ends: at most the night's 8 hours
        if chaining():
            break
        await _seconds(world, (dt_util.now(world.tz) + dt.timedelta(minutes=1)).time())
    assert chaining(), "no zone change with a gap tonight"
    gap = world.rt.state.night.gap_until
    await world.restart()
    await _seconds(world, (gap + dt.timedelta(minutes=1)).astimezone(world.tz).time())
    w = world.rt.state.night.watering
    assert w is not None and 0 <= (w.start - gap).total_seconds() < 10, (w, gap)


async def test_rain_measured_in_a_gap_holds_the_next_zone(hass: HomeAssistant, world: World, options):
    """Rain is read on each minute of a zone gap: the flag on and 2 mm/h measured during a 10-min gap, then
    nothing measured. The next zone doesn't open when the gap ends as if the flag were spray: the block ends
    for the rain, and the night waits out the rain's hold."""
    options["entities"] |= {"raining": "binary_sensor.raining", "rain_rate": "sensor.rain_rate"}
    await world.install(_blocks(options, zone_gap_s=600, soak_min=0))
    rate = {"mmh": "0"}

    def report_rain() -> None:
        hass.states.async_set("sensor.rain_rate", rate["mmh"], {"unit_of_measurement": "mm/h"}, force_update=True)

    async def minute() -> None:
        report_rain()
        await _seconds(world, (dt_util.now(world.tz) + dt.timedelta(minutes=1)).time())

    await world.until(dt.time(0, 0), each=report_rain)

    def chaining() -> bool:
        n = world.rt.state.night
        return n.gap_until is not None and any(v >= 3 * 25 for k, v in n.owed_l.items() if k not in n.block_zones)

    for _ in range(8 * 60):
        if chaining():
            break
        await minute()
    assert chaining(), "no zone change with a gap tonight"
    gap, before = world.rt.state.night.gap_until, len(world.rt.state.night.passes)
    hass.states.async_set("binary_sensor.raining", "on")
    rate["mmh"] = "2"
    for _ in range(3):                                   # rain measured early in the gap, then none
        await minute()
    rate["mmh"] = "0"
    while dt_util.now(world.tz) < gap + dt.timedelta(minutes=1):
        await minute()
    n = world.rt.state.night
    assert len(n.passes) == before and n.watering is None and n.reason == "rain", (n.passes[before:], n.reason)
    assert any(s.check == "block" and "rain" in s.text for s in n.trace.run)
