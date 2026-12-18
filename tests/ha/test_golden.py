"""Golden: the same night through the integration in Home Assistant and through the simulator gives the
same passes, minute for minute. The simulator runs the integration's own core, so any difference is in the
order of the day or in what the HA layer reads: this test is what keeps them equal (F-217)."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic.core import sim

from .harness import World

AT = dt.datetime(2027, 2, 3, 23, 0)
NIGHT = dt.date(2027, 2, 4)


def windy_from_two(world: World):
    """Wind over the limit from 02:00 to 03:00 on the night: steady for each 10 minutes, so the mean the
    integration takes is the value itself."""
    def at(calm, high):
        return lambda t: high if t.astimezone(world.tz).date() == NIGHT and t.astimezone(world.tz).hour == 2 \
            else calm
    world.sensors["sensor.wind"] = at(2.0, 30.0)
    world.sensors["sensor.gust"] = at(4.0, 45.0)


def showers(world: World):
    """Sun by day only, a shower every third afternoon, and one in the hour before the window."""
    local = lambda h: h.astimezone(world.tz)                                          # noqa: E731
    world.hourly["sensor.solar"] = lambda h: 700.0 if 8 <= local(h).hour <= 18 else 0.0
    late = AT.replace(tzinfo=world.tz)                  # and a shower in the hour before the window: the
    world.hourly["sensor.rain_today"] = lambda h: (      # integration only sees it at 00:12, after deciding
        3.0 if local(h) == late else 4.0 if local(h).toordinal() % 3 == 0 and local(h).hour == 13 else 0.0)


def to_second(x):
    """Home Assistant's timers fire a little after their second (here 0.5 s, in a house a few ms); the
    simulator fires on it. Times are compared to the second."""
    if isinstance(x, dt.datetime):
        return x.replace(microsecond=0)
    if dataclasses.is_dataclass(x):
        return tuple(to_second(v) for v in dataclasses.astuple(x))
    return x


@pytest.mark.parametrize("scenario", [None, windy_from_two, showers], ids=["calm", "windy_from_two", "showers"])
async def test_a_night_gives_the_same_passes_in_both(hass: HomeAssistant, world: World, options, scenario):
    if scenario:
        scenario(world)
    await world.install(options, at=AT)
    await world.until(dt.time(0, 0))                    # midnight: the simulator starts from this state
    start = world.rt.state
    await world.until(dt.time(7, 30))
    ha = world.rt.state.nights[-1]

    r = sim.run(world.rt.settings, world.sim_inputs(), first=NIGHT, days=1, tz=world.tz, state=start,
                accounting=sim.Accounting.DRY_RUN)
    got = r.days[0].night
    assert ha.night == got.night == NIGHT
    assert ha.passes and [to_second(p) for p in got.passes] == [to_second(p) for p in ha.passes]
    assert (got.verdicts, got.reasons, got.delivered_l, got.short_l, got.waits_min, got.stopped) == \
        (ha.verdicts, ha.reasons, ha.delivered_l, ha.short_l, ha.waits_min, ha.stopped)
    assert [to_second(x) for x in r.state.runs] == [to_second(x) for x in world.rt.state.runs]
    if scenario is windy_from_two:
        assert ha.waits_min.get("wind")
    zones = lambda n: {k: [s.inputs for s in v] for k, v in n.trace.zones.items()}           # noqa: E731
    assert zones(got) == zones(ha)                      # the same dryness, money and memory at the decision
