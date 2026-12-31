"""After Home Assistant starts, the sensors and the recorder's last hours come late (D-91): what waits for them, how
long, and what never waits."""
import asyncio
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic import history
from custom_components.sprink_o_matic.const import DOMAIN
from custom_components.sprink_o_matic.core import state as S

from .harness import World
from .test_force import force
from .test_probes import PROBE, with_probe

MOIST = {"unit_of_measurement": "%"}
INSIDE = dt.time(0, 20)                 # inside the window, which opens at 00:05


def answers(hass: HomeAssistant, value: str = "40.0") -> None:
    hass.states.async_set(PROBE, value, MOIST)


async def down_over_the_start(hass: HomeAssistant, world: World, options, reading: float = 40.0, **kw) -> None:
    """Off from before the window opens until inside it; the balance says dry, Lawn's probe `reading`."""
    hass.states.async_set("weather.home", "sunny")
    with_probe(world, options, trust=100, reading=reading)
    await world.install(options)
    await world.until(dt.time(0, 0))
    await world.restart(down_min=20, **kw)


@pytest.mark.parametrize("said", ["unavailable", "unknown", None])
async def test_the_night_waits_for_a_probe_that_comes_late(hass: HomeAssistant, world: World, options, said):
    """Begun at once it waters Lawn, though its probe says soaked."""
    await down_over_the_start(hass, world, options, late={PROBE: said})
    await world.minutes(3)
    assert world.rt.state.night.night is None or world.rt.state.night.night < dt_util.now(world.tz).date()
    answers(hass)
    await world.minutes(1)
    n = world.rt.state.night
    assert n.night == dt_util.now(world.tz).date() and n.verdicts == {"lawn": "not_due", "verge": "water"}
    assert not [x for x in world.log if "had no value yet" in x]


async def test_one_that_never_comes_is_waited_for_five_minutes_and_said(hass: HomeAssistant, world: World, options):
    await down_over_the_start(hass, world, options, late={PROBE: "unavailable"})
    await world.minutes(4)
    assert world.rt.state.night.night != dt_util.now(world.tz).date()
    await world.minutes(2)
    n = world.rt.state.night
    assert n.night == dt_util.now(world.tz).date() and n.verdicts["lawn"] == "water"       # by the balance alone
    assert [x for x in world.log if "had no value yet" in x] == [
        "5 minutes after the start these had no value yet: probe lawn. Watering goes on without them."]


async def test_the_hour_it_restarted_in_is_not_lost(hass: HomeAssistant, world: World, options):
    """The recorder has that hour only once Home Assistant has started: read before, its rain was lost for good."""
    await world.install(options)
    await world.until(dt.time(21, 58))
    world.hourly["sensor.rain_today"] = 4.0
    before = world.rt.state
    await world.restart(down_min=5)
    await hass.async_block_till_done(wait_background_tasks=True)
    st = world.rt.state
    assert st.rain_gaps == before.rain_gaps and st.filled_hours == before.filled_hours
    assert st.last_hour > before.last_hour and sum(mm for _, mm in st.rain_days) == pytest.approx(
        4.0 + sum(mm for _, mm in before.rain_days))


async def test_no_repair_about_an_entity_that_is_only_late(hass: HomeAssistant, world: World, options):
    options["entities"]["et0_forecast"] = "sensor.et0"
    world.sensors["sensor.et0"] = 4.0
    await world.install(options, whole=True)
    kinds = lambda: {k for (d, k) in ir.async_get(hass).issues if d == DOMAIN and "sensor.et0" in k}      # noqa: E731
    assert not kinds()
    await world.restart(late={"sensor.et0": None})
    await world.minutes(2)
    assert not kinds()
    await world.minutes(4)
    assert len(kinds()) == 1                                       # it never came: now it is told
    hass.states.async_set("sensor.et0", "4", {"state_class": "measurement"})
    await world.until(dt.time(1, 13))
    assert not kinds()


async def test_a_forced_now_and_a_night_under_way_never_wait(hass: HomeAssistant, world: World, options):
    hass.states.async_set("weather.home", "sunny")
    with_probe(world, options, trust=100, reading=20.0)
    await world.install(options)
    await world.minutes(2)
    await world.restart(late={PROBE: "unavailable"})
    await force(hass, world, "now", full=True)
    await world.minutes(1)
    n = world.rt.state.night
    assert n.pressed and n.watering
    await world.restart(late={PROBE: "unavailable"})
    await world.minutes(1)
    assert world.rt.state.night.night == n.night and world.rt.state.night.watering


CUT = "button.sprink_o_matic_cut"


@pytest.mark.parametrize("mode", ["live", "dry_run"])
async def test_cut_during_the_wait_uses_up_the_night(hass: HomeAssistant, world: World, options, mode):
    """Nothing has begun, and still: whoever pressed it doesn't see a valve open 5 minutes later."""
    hass.states.async_set("weather.home", "sunny")
    with_probe(world, options, trust=100, reading=20.0)
    await world.install(options)
    await world.select("select.sprink_o_matic_mode", mode)
    await world.until(dt.time(0, 0))
    await world.restart(down_min=20, late={PROBE: "unavailable"})
    await world.minutes(1)
    before = len(world.driven)
    await world.press(CUT)
    n = world.rt.state.night
    assert (n.night, n.stopped, n.phase) == (dt_util.now(world.tz).date(), "cut", "done")
    assert world.rt.state.nights[-1].stopped == "cut"
    answers(hass, "20.0")
    await world.until(dt.time(8, 0))
    assert len(world.driven) == before and world.rt.state.night == n
    await world.until(dt.time(3, 0))
    assert world.rt.state.night.night == n.night + dt.timedelta(days=1) and not world.rt.state.night.stopped


async def test_cut_while_the_night_is_being_made_ends_it_too(hass: HomeAssistant, world: World, options, monkeypatch):
    """It asks for the forecast first, and that can take a while."""
    await world.install(options)
    await world.until(dt.time(0, 4))
    asked, answer = asyncio.Event(), asyncio.Event()

    async def slow(*_):
        asked.set()
        await answer.wait()
        return S.Outlook()
    monkeypatch.setattr(world.rt, "async_outlook", slow)
    world.rt._start_night(S.night_due(world.rt.state, world.rt.settings, now := (
        world.rt.shown_window().start + dt.timedelta(seconds=30)), world.tz, world.rt.sun), now)
    await asked.wait()
    monkeypatch.setattr(dt_util, "now", lambda tz=None: now.astimezone(tz))
    world.rt.cut()
    n = world.rt.state.night
    answer.set()
    await hass.async_block_till_done()
    assert n.stopped == "cut" and world.rt.state.night == n


async def test_cut_outside_the_window_leaves_the_next_night(hass: HomeAssistant, world: World, options):
    await world.install(options)
    before = world.rt.state.night
    await world.press(CUT)
    assert world.rt.state.night == before


async def test_a_window_about_to_close_is_not_waited_past(hass: HomeAssistant, world: World, options):
    """A night that waited to its window's end would never begin, and nothing would say why it didn't water."""
    hass.states.async_set("weather.home", "sunny")
    with_probe(world, options, trust=100)
    await world.install(options)
    await world.until(dt.time(0, 0))
    end = world.rt.shown_window().end
    await world.restart(down_min=round((end - dt_util.now(world.tz)).total_seconds() / 60) - 3,
                        late={PROBE: "unavailable"})
    await world.minutes(3)
    assert world.rt.state.night.night == end.date()


async def test_a_reload_waits_only_for_what_has_no_value(hass: HomeAssistant, world: World, options):
    with_probe(world, options, trust=100)
    hass.states.async_set("weather.home", "sunny")
    await world.install(options)
    await world.until(dt.time(0, 0))
    assert await hass.config_entries.async_unload(world.entry.entry_id)
    world.sensors.pop(PROBE)
    hass.states.async_set(PROBE, "unavailable")
    await world.minutes(10)                                         # the window opened meanwhile
    assert await hass.config_entries.async_setup(world.entry.entry_id)
    await world.minutes(3)
    assert world.rt.state.night.night != dt_util.now(world.tz).date()
    answers(hass)
    await world.minutes(1)
    assert world.rt.state.night.night == dt_util.now(world.tz).date()


async def test_the_night_waits_for_the_recorders_hours_too(hass: HomeAssistant, world: World, options):
    """Its rain could be in them. (Set by hand: the harness waits for all that is under way, the recorder too.)"""
    await down_over_the_start(hass, world, options)
    world.rt._behind, world.rt._waits_since = True, dt_util.utcnow()
    await world.minutes(3)
    assert world.rt.state.night.night != dt_util.now(world.tz).date()
    world.rt._behind = False
    await world.minutes(1)
    assert world.rt.state.night.night == dt_util.now(world.tz).date()


async def test_a_start_that_takes_long_leaves_the_sensors_their_5_minutes(hass: HomeAssistant, world: World, options):
    """Counted from Home Assistant's started event. Meanwhile what has no value is said to be still loading."""
    with_probe(world, options, trust=100)
    await world.install(options)
    await world.restart(late={PROBE: "unavailable"},
                        before_started=lambda: world.freezer.tick(dt.timedelta(minutes=8)))
    assert world.rt.lacks()[1]
    await world.minutes(6)
    assert not world.rt.lacks()[1]


async def test_a_read_that_fails_after_the_start_is_told_and_tried_again(hass: HomeAssistant, world: World, options,
                                                                         monkeypatch, caplog):
    """The recorder can fail, or be closing, as at any hour: nothing is left unhandled, the wait ends as it would, and
    the hourly step has them."""
    hass.states.async_set("weather.home", "sunny")
    await world.install(options)
    await world.until(dt.time(21, 58))
    before, read = world.rt.state.last_hour, history.values

    async def closed(*_):
        raise RuntimeError("cannot schedule new futures after shutdown")

    async def closing(_hass):
        monkeypatch.setattr(history, "values", closed)
    monkeypatch.setattr(history, "caught_up", closing)
    await world.restart(down_min=5)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [r.message for r in caplog.records if r.levelname == "ERROR"] == [
        "hourly balance failed; it catches up next hour"]
    assert world.rt.state.last_hour == before and world.rt._waits_since is None and world.rt.state.plan is not None
    monkeypatch.setattr(history, "values", read)
    await world.minutes(15)
    assert world.rt.state.last_hour == before + dt.timedelta(hours=1)
