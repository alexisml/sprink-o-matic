"""Golden: the same night through the integration in Home Assistant and through the simulator gives the
same passes, minute for minute. The simulator runs the integration's own core, so any difference is in the
order of the day or in what the HA layer reads: this test is what keeps them equal (F-217)."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant

from custom_components.sprink_o_matic import sun
from custom_components.sprink_o_matic.core import sim

from .harness import World

AT = dt.datetime(2027, 2, 3, 23, 0)
NIGHT = dt.date(2027, 2, 4)


def windy_from_two(world: World, _options):
    """Wind over the limit from 02:00 to 03:00 on the night: steady for each 10 minutes, so the mean the
    integration takes is the value itself."""
    def at(calm, high):
        return lambda t: high if t.astimezone(world.tz).date() == NIGHT and t.astimezone(world.tz).hour == 2 \
            else calm
    world.sensors["sensor.wind"] = at(2.0, 30.0)
    world.sensors["sensor.gust"] = at(4.0, 45.0)


def showers(world: World, _options):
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


def rain_ahead(world: World, _options):
    """Rain in the forecast: both zones are held, and nothing runs."""
    world.forecast_mm = 2.0


def short_tank(_world: World, options):
    """A slow float: the tank runs short and the night waits for it, pass after pass."""
    options["settings"]["tank"]["fill_lpm"] = 4


def month_end(_world: World, options):
    """A tank that starts low and refills by its float, night after night, across the billing month's turn."""
    options["settings"]["tank"]["fill_lpm"] = 8


def blocks(_world: World, options):
    """Blocks (F-204): a 14-minute block, the default 30-second gap between zones and a 30-minute soak after
    each block, so zones chain inside a block and the gap ends between the minute's steps."""
    options["settings"]["waits"] |= {"block_max_min": 14, "zone_gap_s": 30, "soak_min": 30}


def gust_at_gap(world: World, options):
    """A zone gap that ends on the hour, in an hour whose gust is over the limit: Lawn's last run (8 min, after
    eight 14-minute blocks and 15-minute soaks from 00:59) ends at 04:59:30, the gap ends at 05:00:00, and from
    05:00 the gust is 45 km/h. The gap's step must read 05:00's gust (as Home Assistant reads its sensor then),
    not the tick's half a minute before: the block ends for the wind, and Verge waits."""
    options["settings"]["window"] = {"start": "00:59:00", "latest_end": "07:00:00"}
    options["settings"]["waits"] |= {"block_max_min": 14, "zone_gap_s": 30, "soak_min": 15}
    world.sensors["sensor.gust"] = lambda t: 45.0 if t.astimezone(world.tz).date() == NIGHT and \
        t.astimezone(world.tz).hour >= 5 else 4.0


def gap_on_the_hour(st) -> bool:
    """A run ended at :59:30, so its zone gap ended on the hour."""
    return any((p.end.minute, p.end.second) == (59, 30) for p in st.nights[-1].passes)


def chained(n) -> bool:
    """Some zone opened the gap after another zone closed, in the same block."""
    return any(a.zone != b.zone and (b.start - a.end).total_seconds() < 60 for a, b in zip(n.passes, n.passes[1:]))


def weather(night) -> tuple:
    """The night's weather step: its words and every input, the rain's source included."""
    return tuple((s.text, s.inputs) for s in night.trace.inputs if s.check == "weather")


def no_rain(inputs: sim.Inputs) -> sim.Inputs:
    return dataclasses.replace(inputs, hours=tuple(dataclasses.replace(h, rain_mm=0.0) for h in inputs.hours))


def calm_night(n) -> bool:
    """Every zone watered all it was owed, waiting on nothing but the tank's refill."""
    return set(n.verdicts.values()) == {"water"} and set(n.waits_min) <= {"tank"} and not any(
        n.short_l.values()) and n.stopped is None


def counted_its_rain(r: sim.Result, without: sim.Result) -> bool:
    """The same days without the rain end drier: the showers were read and counted."""
    return any(sum(d.deficits_mm.values()) < sum(w.deficits_mm.values()) for d, w in zip(r.days, without.days,
                                                                                          strict=True))


# scenario, nights run, what each of Home Assistant's nights must show, and (optionally) what the whole run
# must show against the simulator's run of the same days without the scenario's rain: so no scenario passes
# by doing nothing
SCENARIOS = {
    "calm": (None, 1, lambda n: n.passes and calm_night(n), None),
    "windy_from_two": (windy_from_two, 1, lambda n: n.passes and n.waits_min.get("wind"), None),
    "showers": (showers, 1, lambda n: n.passes, counted_its_rain),
    "rain_ahead": (rain_ahead, 1, lambda n: set(n.verdicts.values()) == {"rain_forecast"} and not n.passes,
                   None),
    "short_tank": (short_tank, 1, lambda n: n.passes and n.waits_min.get("tank", 0) > 200, None),
    "two_nights": (showers, 2, lambda n: n.passes, counted_its_rain),
    "gust_at_gap": (gust_at_gap, 1, lambda n: n.passes and n.waits_min.get("wind"), None),
    "blocks": (blocks, 2, lambda n: n.passes and n.waits_min.get("soak"), None),
    "month_end": (month_end, 4, lambda n: n.passes or set(n.verdicts.values()) <= {"watered_last_night"}, None),
}
# a scenario's install, when not the default: four nights from 27 February, the tank not full at the start
INSTALL = {"month_end": {"at": dt.datetime(2027, 2, 26, 23, 0), "tank_full": False}}
# what a scenario's whole run must show in Home Assistant, so it can't pass by doing nothing
RUN_SHOWS = {"gust_at_gap": gap_on_the_hour,
             "blocks": lambda st: any(chained(n) for n in st.nights[-2:]),          # zones shared a block
             "month_end": lambda st: [c.start.month for c in st.closed][-1:] == [2]       # February closed
             and sum(n.waits_min.get("tank", 0) for n in st.nights[-4:]) > 0}              # waited to refill

# Not covered here (the simulator has no input for them; the night tests and tests/ha cover each):
# a controller fault or outage, a valve that is open (someone else watering), pause and 'wait while on'
# entities, the raining-now flag, a stale station, a restart, a mode change or 'End tonight'. A soil probe
# only observing is below (the simulator replays the balance alone).


@pytest.mark.parametrize("name", list(SCENARIOS))
async def test_nights_give_the_same_passes_in_both(hass: HomeAssistant, world: World, options, name):
    scenario, nights, shows, against_no_rain = SCENARIOS[name]
    if scenario:
        scenario(world, options)
    install = {"at": AT} | INSTALL.get(name, {})
    first = install["at"].date() + dt.timedelta(days=1)
    await world.install(options, **install)
    await world.until(dt.time(0, 0))                    # midnight: the simulator starts from this state
    start = world.rt.state
    for _ in range(nights):
        await world.until(dt.time(7, 30))
    await world.until(dt.time(0, 0))                    # the last day's new-day step done in both
    def replay(inputs: sim.Inputs) -> sim.Result:
        return sim.run(world.rt.settings, inputs, first=first, days=nights, tz=world.tz, state=start,
                       accounting=sim.Accounting.DRY_RUN)

    r = replay(await world.sim_inputs())
    if against_no_rain:
        assert against_no_rain(r, replay(no_rain(await world.sim_inputs())))

    assert RUN_SHOWS.get(name, lambda _st: True)(world.rt.state)
    ha_nights = world.rt.state.nights[-nights:]
    assert [n.night for n in ha_nights] == [d.night.night for d in r.days] == \
        [first + dt.timedelta(days=i) for i in range(nights)]
    for ha, got in zip(ha_nights, (d.night for d in r.days), strict=True):
        assert shows(ha)
        assert [to_second(p) for p in got.passes] == [to_second(p) for p in ha.passes]
        assert (got.verdicts, got.reasons, got.delivered_l, got.short_l, got.waits_min, got.stopped) == \
            (ha.verdicts, ha.reasons, ha.delivered_l, ha.short_l, ha.waits_min, ha.stopped)
    zones = lambda n: {k: [s.inputs for s in v] for k, v in n.trace.zones.items()}           # noqa: E731
    assert zones(r.days[-1].night) == zones(world.rt.state.nights[-1])   # the same inputs at the last decision
    assert weather(r.days[-1].night) == weather(world.rt.state.nights[-1])     # and the whole weather step
    assert weather(r.days[-1].night)                                           # (only the last night keeps it)
    assert [to_second(x) for x in r.state.runs] == [to_second(x) for x in world.rt.state.runs]
    assert r.state.deficits == world.rt.state.deficits and r.state.last_hour == world.rt.state.last_hour
    for f in ("closed", "water_l", "tank", "extreme"):                    # the month's turn, the tank, …
        assert to_second(getattr(r.state, f)) == to_second(getattr(world.rt.state, f)), f


async def test_an_evening_window_across_midnight_gives_the_same_nights_in_both(hass: HomeAssistant, world: World,
                                                                              options):
    """F-220: a window from sunset + 120 to sunrise − 30, across midnight. Installed at 23:00, inside the
    window: Home Assistant begins that night late. From midnight, with that night under way, the simulator
    carries on: both finish it and the next night alike, minute for minute, and name each by its start's date."""
    hass.states.async_set("weather.home", "sunny")        # nothing a night reads is missing: it begins at once (D-91)
    options["settings"]["window"] = {"start": {"sun": "sunset", "offset_min": 120},
                                     "end": {"sun": "sunrise", "offset_min": -30}}
    await world.install(options, at=AT)
    await world.minutes(1)
    assert world.rt.state.night.night == AT.date()                # begun late, inside the window
    await world.until(dt.time(0, 0))                    # midnight: the night under way
    start = world.rt.state
    await world.until(dt.time(12, 0))
    await world.until(dt.time(12, 0))                   # two mornings: both nights over
    r = sim.run(world.rt.settings, await world.sim_inputs(), first=NIGHT, days=2, tz=world.tz, state=start,
                accounting=sim.Accounting.DRY_RUN)
    nights = [AT.date(), NIGHT]
    ha = {n.night: n for n in world.rt.state.nights if n.night in nights}
    got = {n.night: n for n in r.state.nights if n.night in nights}
    assert sorted(ha) == sorted(got) == nights
    for d in nights:
        assert ha[d].passes and [to_second(p) for p in got[d].passes] == [to_second(p) for p in ha[d].passes]
        assert (got[d].verdicts, got[d].delivered_l, got[d].short_l, got[d].waits_min, got[d].stopped) == \
            (ha[d].verdicts, ha[d].delivered_l, ha[d].short_l, ha[d].waits_min, ha[d].stopped)
    tz, first_night = world.tz, ha[AT.date()].passes
    assert first_night[0].start.astimezone(tz).date() == AT.date()                    # begun before midnight
    assert first_night[-1].start.astimezone(tz).date() == NIGHT                       # and carried on after it
    opens = sun.day(hass, NIGHT).sunset + dt.timedelta(minutes=120)
    assert opens <= ha[NIGHT].passes[0].start < opens + dt.timedelta(minutes=2)      # the next, from sunset + 120
    fresh = sim.run(world.rt.settings, await world.sim_inputs(), first=NIGHT, days=2, tz=world.tz)   # no state
    assert all(n.night >= NIGHT for n in fresh.state.nights)          # last night's isn't run (M3)
    assert all(x.when >= opens for x in fresh.state.runs)             # nothing waters before NIGHT's start
    assert next(n for n in fresh.state.nights if n.night == NIGHT).passes[0].start == \
        to_second(ha[NIGHT].passes[0].start)                          # and NIGHT begins when HA's did
    text = next(s.text for s in ha[NIGHT].trace.inputs if s.check == "window")
    assert text.startswith("waters from ") and "(sunset " in text and "+ 120)" in text and "(sunrise " in text


async def test_a_probe_only_observing_changes_nothing_the_simulator_replays(hass: HomeAssistant, world: World,
                                                                            options):
    """F-221: a soil probe in Lawn at trust 0 (observe only), its points typed and its reading saying 'due':
    Home Assistant's night is the balance's, minute for minute as the simulator (which replays the balance
    alone) gives it. The probe shows only in the night's trace, as its dryness step."""
    options["settings"]["probes"] = {"trust": 0}
    options["settings"]["zones"][0] |= {"soaked_pct": 40, "dry_pct": 22}
    options["entities"]["zones"]["lawn"]["probes"] = ["sensor.probe_lawn"]
    world.sensors["sensor.probe_lawn"] = 22.0
    world.units["sensor.probe_lawn"] = "%"
    await world.install(options, at=AT)
    await world.until(dt.time(0, 0))
    start = world.rt.state
    await world.until(dt.time(7, 30))
    await world.until(dt.time(0, 0))
    r = sim.run(world.rt.settings, await world.sim_inputs(), first=NIGHT, days=1, tz=world.tz, state=start,
                accounting=sim.Accounting.DRY_RUN)
    ha, got = world.rt.state.nights[-1], r.days[-1].night
    assert ha.night == got.night == NIGHT and calm_night(ha)
    assert [to_second(p) for p in got.passes] == [to_second(p) for p in ha.passes]
    assert (got.verdicts, got.reasons, got.delivered_l, got.waits_min, got.stopped) == \
        (ha.verdicts, ha.reasons, ha.delivered_l, ha.waits_min, ha.stopped)
    step = next(s for s in ha.trace.zones["lawn"] if s.check == "dryness")
    assert step.inputs["probe_mm"] == 9.0 and step.inputs["trust"] == 0
    assert step.inputs["used_mm"] == step.inputs["model_mm"]
    zones = lambda n: {k: [s.inputs for s in v if s.check != "dryness"] for k, v in n.trace.zones.items()}  # noqa
    assert zones(got) == zones(ha)
    assert not any(s.check == "dryness" for v in got.trace.zones.values() for s in v)
    assert r.state.deficits == world.rt.state.deficits
