"""Water meters end to end (F-214, D-63): a zone's own, only a supply meter, totals and flows; an outlier run,
three of them, a silent meter, a meter that resets mid-run, the house's month, and a Dry run that books nothing.

`Water` is the made-up plumbing: each valve's real flow and the house's, a running total per meter that any test
may reset or silence, and the flow now. Its sensors report every minute and as a valve moves, as a pulse meter
does."""
import dataclasses
import datetime as dt

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from custom_components.sprink_o_matic.core import sim
from custom_components.sprink_o_matic.core import water as W

from .harness import World
from .test_warnings import ours

DAY = dt.datetime(2026, 12, 16, 10, 0)
LAWN, VERGE = "switch.valve_1", "switch.valve_2"
SUPPLY = {"sensor.supply_total": {LAWN, VERGE, "house"}, "sensor.lawn_total": {LAWN}}


class Water:
    def __init__(self, world: World, lawn: float = 30.0, verge: float = 20.0) -> None:
        self.world = world
        self.lpm = {LAWN: lawn, VERGE: verge, "house": 0.0}
        self.totals = {e: 5000.0 for e in SUPPLY}               # litres
        self.silent: set[str] = set()                           # sensors that are unavailable
        self.stuck: set[str] = set()                            # totals that stand still
        self.scale: dict[str, float] = {}                       # what a wrong meter multiplies its reading by
        self.every = 0                                          # minutes between a slow total's reports (0: always)
        self.shown: dict[str, tuple[dt.datetime, float]] = {}
        self.open: set[str] = {"house"}
        self.at = None
        world.sensors |= {"sensor.supply_total": lambda _t: self.total("sensor.supply_total"),
                          "sensor.lawn_total": lambda _t: self.total("sensor.lawn_total"),
                          "sensor.supply_flow": lambda _t: self.flow("sensor.supply_flow", self.open),
                          "sensor.lawn_flow": lambda _t: self.flow("sensor.lawn_flow", self.open & {LAWN})}
        world.units |= {"sensor.supply_total": "m³", "sensor.lawn_total": "L", "sensor.supply_flow": "L/min",
                        "sensor.lawn_flow": "m³/h"}
        async_track_state_change_event(world.hass, [LAWN, VERGE], self.moved)

    def run(self) -> None:
        now = dt_util.utcnow()
        minutes = 0 if self.at is None else (now - self.at).total_seconds() / 60
        self.at = now
        for e, sees in SUPPLY.items():
            self.totals[e] += sum(self.lpm[v] for v in sees & self.open) * minutes * (e not in self.stuck)

    def total(self, entity: str) -> float | None:
        self.run()
        unit = 1000 if self.world.units[entity] == "m³" else 1
        if entity in self.silent:
            return None
        if self.every:
            at, _ = self.shown.get(entity, (None, 0.0))
            if at is None or self.at - at >= dt.timedelta(minutes=self.every):
                self.shown[entity] = (self.at, self.totals[entity])
        litres = self.shown[entity][1] if self.every else self.totals[entity]
        return round(litres * self.scale.get(entity, 1) / unit, 6)

    def flow(self, entity: str, seen: set[str]) -> float | None:
        unit = 0.06 if self.world.units[entity] == "m³/h" else 1
        return None if entity in self.silent else round(
            sum(self.lpm[v] for v in seen) * unit * self.scale.get(entity, 1), 6)

    @callback
    def moved(self, event) -> None:
        self.run()
        (self.open.add if event.data["new_state"].state == "on" else self.open.discard)(event.data["entity_id"])
        self.world.report()


def with_meters(options: dict, *, supply: str | None = None, tank: bool = False, **inputs) -> dict:
    """`inputs`: the lawn's, or `supply_...`. No tank unless asked for; `supply`: where the supply's meter stands."""
    for k, v in inputs.items():
        (options["entities"] if k.startswith("supply") else options["entities"]["zones"]["lawn"])[k] = v
    if not tank:
        options["settings"]["supply"] = {"type": "unlimited"}
    if supply:
        options["settings"]["supply_meter"] = supply
    return options


async def start(world: World, options: dict, mode: str = "off", **flows) -> Water:
    w = Water(world, **flows)
    await world.install(options, at=DAY, mode=mode, tank_full=options["settings"]["supply"]["type"] == "tank")
    return w


async def water(world: World, valve: str = LAWN, minutes: int = 10):
    """A run, booked: the last in the ledger."""
    await world.water(valve, minutes)
    await world.minutes(1)
    return world.rt.state.runs[-1]


def booked(r) -> tuple:
    return (r.litres and round(r.litres), r.metered_l and round(r.metered_l), r.estimated)


# ---- which meter, which sensor ---------------------------------------------------------------------

@pytest.mark.parametrize("inputs", [{"meter_total": "sensor.lawn_total"}, {"meter_flow": "sensor.lawn_flow"},
                                    {"meter_total": "sensor.lawn_total", "meter_flow": "sensor.lawn_flow"}])
async def test_a_zone_with_its_own_meter(hass: HomeAssistant, world: World, options, inputs):
    """A total in L, a flow in m³/h, or both: the run is what it counted, whatever else runs, and teaches the
    flow; the other zone keeps its estimate."""
    w = await start(world, with_meters(options, **inputs))
    w.lpm["house"] = 12
    assert world.attrs("sensor.sprink_o_matic_zone_water_lawn") | {"estimated": False, "flow_lpm": 25.0,
                                                              "flow_from": "estimate"} == \
        world.attrs("sensor.sprink_o_matic_zone_water_lawn")
    assert booked(await water(world)) == (300, 300, False)
    assert booked(await water(world, VERGE)) == (250, None, True)
    lawn, verge = (world.attrs(f"sensor.sprink_o_matic_zone_water_{z}") for z in ("lawn", "verge"))
    assert (lawn["flow_lpm"], lawn["flow_from"], lawn["estimated"]) == (30, "meter", False)
    assert (verge["flow_lpm"], verge["flow_from"], verge["estimated"]) == (25, "estimate", True)


@pytest.mark.parametrize("inputs", [{"supply_total": "sensor.supply_total"}, {"supply_flow": "sensor.supply_flow"},
                                    {"supply_total": "sensor.supply_total", "supply_flow": "sensor.supply_flow"}])
async def test_only_a_supply_meter_measures_every_zone(hass: HomeAssistant, world: World, options, inputs):
    """Zones run one at a time: its difference over each run is the zone's (a total in m³, a flow in L/min)."""
    await start(world, with_meters(options, **inputs))
    assert booked(await water(world)) == (300, 300, False)
    assert booked(await water(world, VERGE)) == (200, 200, False)
    assert {z: round(got.normal) for z, got in world.rt.state.learned.items()} == {"lawn": 30, "verge": 20}


async def test_both_kinds_the_flow_stands_in_for_a_lost_total(hass: HomeAssistant, world: World, options):
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total", meter_flow="sensor.lawn_flow"))
    w.silent = {"sensor.lawn_total"}
    assert booked(await water(world)) == (300, 300, False)


async def test_two_zones_at_once_are_not_measured_by_the_supply(hass: HomeAssistant, world: World, options):
    await start(world, with_meters(options, supply_total="sensor.supply_total"))
    world.set(VERGE, "on")
    assert booked(await water(world)) == (250, None, True)
    world.set(VERGE, "off")
    await world.minutes(1)
    assert booked(world.rt.state.runs[-1]) == (275, None, True)
    assert world.rt.state.learned == {}                         # and no fault of the meter's


async def test_a_live_night_waters_by_the_measured_flow(hass: HomeAssistant, world: World, options):
    """Zone after zone on the one supply meter: each run is its own, and the next pass goes by the new flow."""
    await start(world, with_meters(options, supply_total="sensor.supply_total"))
    await world.go_live()
    await world.until(dt.time(5, 0))
    runs = world.rt.state.runs
    assert {r.zone for r in runs} == {"lawn", "verge"} and not any(r.estimated for r in runs)
    assert all(r.metered_l == pytest.approx(r.minutes * (30 if r.zone == "lawn" else 20), rel=0.02) for r in runs)
    steps = [s for s in world.rt.state.nights[-1].trace.run if s.check == "pass"]
    assert steps[0].inputs["source"] == "estimate" and steps[-1].inputs["source"] == "meter"


# ---- a wrong meter ------------------------------------------------------------------------------------------

DOSE_L = 3000                                                   # the lawn's maximum dose: 10 mm on 300 m2


async def night(world: World, days: int = 1) -> float:
    """Live through `days` nights, none over 1.5 times its limit of real water (at 25 L/min, what
    both draw): the most minutes the lawn's valve was open in one of them."""
    await world.go_live()
    most = 0.0
    for _ in range(days):
        n = len(world.rt.state.runs)
        await world.until(dt.time(9, 0))
        ran = {z: sum(r.minutes for r in world.rt.state.runs[n:] if r.zone == z) for z in ("lawn", "verge")}
        assert sum(ran.values()) * 25 <= 1.5 * world.rt.settings.night_max_l * 1.02
        most = max(most, ran["lawn"])
    return most


@pytest.mark.parametrize("before", [1, 9])
@pytest.mark.parametrize("scale", [0.1, 0.05, 0.5, 10.0, 1000.0])
@pytest.mark.parametrize("kind", ["meter_total", "meter_flow", "supply_total"])
async def test_a_wrong_meter_never_waters_past_the_bound(hass: HomeAssistant, world: World, options, kind, scale,
                                                         before):
    """The safety property (F-214): whatever it reads, from the first run or after good ones, the zone runs at
    most 1.5 times the minutes its estimate gives for its maximum dose, and the night at most 1.5 times its
    limit. The estimate is right here: 25 L/min."""
    entity = "sensor." + kind.replace("meter", "lawn")
    w = await start(world, with_meters(options, **{kind: entity}), lawn=25, verge=25)
    if before > 1:
        for _ in range(before - 3):
            await water(world, minutes=6)
    w.scale[entity] = scale
    await world.minutes(30)
    for _ in range(min(before, 3)):
        await water(world, minutes=6)
    minutes = await night(world, days=2)
    assert minutes <= 1.5 * DOSE_L / 25 + 1
    assert world.rt.money().irrigation_m3 < 20                       # and no reading is billed that can't be
    if scale < 0.6:
        assert minutes > DOSE_L / 25                                # it does stretch, and says so
        assert f"{world.entry.entry_id}_meter_off_lawn" in ours(hass, "meter_off")


@pytest.mark.parametrize("every", [5, 10, 30])
async def test_a_slow_meter_never_waters_past_the_bound(hass: HomeAssistant, world: World, options, every):
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total"), lawn=25, verge=25)
    w.every = every
    await water(world, minutes=6)
    assert await night(world, days=2) <= 1.5 * DOSE_L / 25 + 1


@pytest.mark.parametrize("area", [5, 300])
@pytest.mark.parametrize("mode", ["live", "dry_run"])
@pytest.mark.parametrize(("kind", "scale"), [("meter_total", 1), ("meter_total", 0.06), ("supply_total", 0.1)])
async def test_a_metered_zone_without_an_estimate_isnt_watered(hass: HomeAssistant, world: World, options, kind,
                                                                 scale, mode, area):
    """The owner's rule (F-214): nothing says whether its meter is right, so it waits for its estimate, and a repair
    asks for it. The runs someone else starts are measured and billed all the same."""
    options["settings"]["zones"][0].pop("estimate_lpm")
    options["settings"]["zones"][0]["area_m2"] = area
    entity = "sensor." + kind.replace("meter", "lawn")
    w = await start(world, with_meters(options, **{kind: entity}))
    w.scale[entity] = scale
    await world.minutes(30)
    r = await water(world, minutes=6)
    assert r.litres == r.billed_l == pytest.approx(180 * scale, abs=0.01) and not r.estimated
    world.rt.state = dataclasses.replace(world.rt.state, deficits={**world.rt.state.deficits, "lawn": 20.0})
    n = len(world.rt.state.runs)
    if mode == "live":
        await world.go_live()
    else:
        await world.select("select.sprink_o_matic_mode", mode)
    for _ in range(3):
        await world.until(dt.time(9, 0))
    assert {r.zone for r in world.rt.state.runs[n:]} == {"verge"}
    assert ours(hass, "estimate_missing") == {f"{world.entry.entry_id}_estimate_missing_lawn": {"zone": "Lawn"}}


async def test_no_meter_no_estimate_asks_for_nothing(hass: HomeAssistant, world: World, options):
    """As in every release: the plan says that no flow is known."""
    options["settings"]["zones"][0].pop("estimate_lpm")
    await start(world, with_meters(options))
    assert ours(hass, "estimate_missing") == {}


@pytest.mark.parametrize("kind", ["meter_total", "supply_total"])
async def test_reports_that_arrive_together_are_a_run_all_the_same(hass: HomeAssistant, world: World, options, kind):
    """Queued messages after a network stall: two rises at one instant."""
    w = await start(world, with_meters(options, **{kind: "sensor." + kind.replace("meter", "lawn")}))
    for _ in range(3):
        world.set(LAWN, "on")
        await world.minutes(4)
        for _ in range(3):
            for e in SUPPLY:
                w.totals[e] += 1
            world.report()
            await hass.async_block_till_done()
        await world.minutes(6)
        world.set(LAWN, "off")
        await world.minutes(1)
        assert booked(world.rt.state.runs[-1]) == (303, 303, False)
    assert ours(hass, "meter_silent") == {}


async def test_a_low_meter_is_billed_what_the_zone_was_credited(hass: HomeAssistant, world: World, options):
    """Under its bound the meter isn't believed, by the money either (F-214)."""
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total"), lawn=25)
    w.scale["sensor.lawn_total"] = 0.05
    await world.minutes(30)
    r = await water(world, minutes=12)
    assert booked(r) == (200, 15, True) and r.billed_l == pytest.approx(200)
    assert world.rt.money().irrigation_m3 == pytest.approx(0.2)


@pytest.mark.parametrize("glitch", ["zero", "tenfold", "double_dip", "relabelled"])
async def test_a_glitch_in_a_total_never_stops_the_watering(hass: HomeAssistant, world: World, options, glitch):
    """505 m3 on the supply's meter, and a run in which it misreads and comes back: nothing impossible is
    billed, a run that can't be known is estimated, and the night waters."""
    w = await start(world, with_meters(options, supply_total="sensor.supply_total"))
    e = "sensor.supply_total"
    w.totals[e] = 505_000.0
    await world.minutes(1)
    for _ in range(2):
        await water(world)
    reads = {"zero": [(0, 12)], "tenfold": [(10, 1)], "double_dip": [(0, 12), (1e-5, 1), (0, 1)],
             "relabelled": [(1000, 8)]}[glitch]
    world.set(LAWN, "on")
    await world.minutes(2)
    for scale, minutes in reads:
        w.scale[e] = scale
        await world.minutes(minutes)
    w.scale.clear()
    await world.minutes(4)
    world.set(LAWN, "off")
    await world.minutes(1)
    r = world.rt.state.runs[-1]
    assert r.litres == pytest.approx(30 * r.minutes, rel=0.02)
    if glitch == "double_dip":                                  # past the minutes, twice: not known
        assert r.estimated and r.metered_l is None and world.rt.state.learned["lawn"].silent == 1
    else:                                                       # back where it was: the run is known after all
        assert not r.estimated and r.metered_l == r.litres
    assert world.rt.money().irrigation_m3 < 2
    assert await night(world) > 0
    assert world.rt.state.meters[""].total.litres < 30_000


# ---- a tank ----------------------------------------------------------------------------------------------

async def test_a_meter_after_the_tanks_pump_measures_the_runs(hass: HomeAssistant, world: World, options):
    await start(world, with_meters(options, tank=True, supply="pump", supply_total="sensor.supply_total"))
    assert booked(await water(world)) == (300, 300, False)
    assert float(hass.states.get("sensor.sprink_o_matic_tank").state) == pytest.approx(1700, abs=5)


async def test_a_meter_before_the_tank_tells_the_refill_and_teaches_the_one_zone(
        hass: HomeAssistant, world: World, options):
    """It can't measure the run. Its flow counts the refill, its stop says full, and what came in is what the
    one zone that ran had drawn (F-073)."""
    options["settings"]["tank"]["house_lph"] = 0
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    w.open = set()
    world.sensors["sensor.supply_flow"] = lambda _t: w.lpm["house"]
    assert booked(await water(world, minutes=12)) == (300, None, True)       # by the estimate, 25 L/min
    w.lpm["house"] = 40.0
    await world.minutes(9)                                                  # 360 L in: the zone draws 30
    w.lpm["house"] = 0.0
    await world.minutes(2)
    tank = world.attrs("sensor.sprink_o_matic_tank")
    assert tank["source"] == "flow" and float(hass.states.get("sensor.sprink_o_matic_tank").state) == 2000
    assert world.rt.state.learned["lawn"].normal == pytest.approx(30)
    assert booked(await water(world)) == (300, None, False)


async def test_house_use_is_no_refill(hass: HomeAssistant, world: World, options):
    """A meter before the tank sees the house too (F-073): 6 or 20 minutes of a shower's flow after a long run
    neither fill the tank nor teach the zone's flow."""
    options["settings"]["tank"]["house_lph"] = 0
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    world.sensors["sensor.supply_flow"] = lambda _t: w.lpm["house"]
    await water(world, minutes=30)
    for minutes in (6, 20):
        w.lpm["house"] = 13.0
        await world.minutes(minutes)
        w.lpm["house"] = 0.0
        await world.minutes(2)
        assert float(hass.states.get("sensor.sprink_o_matic_tank").state) == pytest.approx(1250, abs=2)
        assert world.rt.state.learned == {}


@pytest.mark.parametrize(("estimate", "pieces"), [(60, 1), (55, 1), (120, 1), (25, 3), (60, 3)])
async def test_a_right_meter_never_leaves_the_tank_stuck_below(hass: HomeAssistant, world: World, options, estimate,
                                                                pieces):
    """Whatever the estimate, and in however many pieces the float refills it: the real tank is full after every
    run, and at most 3 nights go by before the count says so and stays with it (F-073)."""
    options["settings"]["tank"]["house_lph"] = 0
    options["settings"]["zones"][0]["estimate_lpm"] = estimate
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    world.sensors["sensor.supply_flow"] = lambda _t: w.lpm["house"]
    counts, repairs = [], []
    for _ in range(8):
        await water(world, minutes=12)                              # 300 L really
        for _ in range(pieces):
            w.lpm["house"] = 20.0
            await world.minutes(15 // pieces)
            w.lpm["house"] = 0.0
            await world.minutes(2)
        await world.until(dt.time(9, 0))
        counts.append(float(hass.states.get("sensor.sprink_o_matic_tank").state))
        repairs.append(bool(ours(hass, "refill_small")))
    assert min(counts[3:]) >= 1800, counts
    assert any(repairs) is (estimate > 50), repairs
    world.rt.state = dataclasses.replace(world.rt.state, deficits=dict.fromkeys(world.rt.state.deficits, 20.0))
    n = len(world.rt.state.runs)
    await night(world)
    assert "lawn" in {r.zone for r in world.rt.state.runs[n:]}         # no wait on a tank that is full


@pytest.mark.parametrize(("estimate", "band", "house_lph", "rest", "told"), [
    (55, 0, 0, 0, 3), (60, 0, 0, 0, 3), (120, 0, 0, 0, 3), (37.5, 700, 0, 0, 4),
    (25, 0, 60, 0, 5), (25, 0, 20, 3, 8),
    (25, 0, 0, 0, None), (37.5, 0, 0, 0, None), (25, 0, 20, 0, None)])
async def test_whole_nights_of_a_stuck_count_are_told(hass: HomeAssistant, world: World, options, estimate, band,
                                                       house_lph, rest, told):
    """No run by hand and no house draw, a real tank whose float opens `band` litres down and fills at 20 L/min.
    Counted at its reserve, the tank holds the watering while it is really full, by an estimate too high or by the
    house's assumed use (after `rest` nights with nothing due): a repair says so by night `told`, None: never held. The
    settings corrected and Tank full pressed, it waters again."""
    options["settings"]["tank"]["house_lph"] = house_lph
    for z in options["settings"]["zones"]:
        z["estimate_lpm"] = estimate
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"),
                    lawn=25.0, verge=25.0)
    real = {"l": 2000.0, "open": False, "used": 0.0}

    def flow(_t):
        out = sum(w.lpm[v] for v in w.open)
        real["used"] += out
        real["l"] = max(real["l"] - out, 0)
        real["open"] = real["l"] < (2000 if real["open"] else 2000 - band)
        real["l"] = min(real["l"] + 20 * real["open"], 2000)
        return 20.0 * real["open"]

    async def nights(n):
        used, at = [], []
        for _ in range(n):
            before = real["used"]
            if 1 <= len(used) <= rest:
                world.rt.state = dataclasses.replace(world.rt.state, deficits={"lawn": 0.0, "verge": 0.0})
            await world.minutes(24 * 60)
            used.append(real["used"] - before)
            at.append(bool(ours(hass, "refill_small")))
        return used, at

    world.sensors["sensor.supply_flow"] = flow
    await world.go_live()
    await world.until(dt.time(23, 59))
    last = told or 7
    used, at = await nights(last)
    assert at == [told is not None and n >= told for n in range(1, last + 1)]
    assert used[0] > 0 and (sum(used[1:]) == 0) is (told is not None), used
    if told:
        s = world.rt.settings.with_zone("lawn", estimate_lpm=25).with_zone("verge", estimate_lpm=25)
        world.rt.settings = dataclasses.replace(s, tank=dataclasses.replace(s.tank, house_lph=0))
        rest = 0
        await world.press("button.sprink_o_matic_tank_full")
        used, at = await nights(2)
        assert sum(used) > 1000 and not at[-1]


async def test_a_refill_that_failed_is_told_a_day_before_the_count_goes_on(hass: HomeAssistant, world: World, options):
    """The tank doesn't fill, and the house draws at the refill's rate 3 times in a night: no draw counts the tank
    full before the repair has been up for a day (F-073)."""
    options["settings"]["tank"]["house_lph"] = 0
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    world.sensors["sensor.supply_flow"] = lambda _t: w.lpm["house"]
    await water(world, minutes=60)                                 # 1500 L
    told = []
    for _ in range(3):
        await world.until(dt.time(1, 0))
        for _ in range(3):                                         # 9 x 78 L in all: under half
            w.lpm["house"] = 13.0
            await world.minutes(6)
            w.lpm["house"] = 0.0
            await world.minutes(24)
            assert float(hass.states.get("sensor.sprink_o_matic_tank").state) == pytest.approx(500, abs=2)
        told.append(bool(ours(hass, "refill_small")))
    assert told == [False, False, True]


async def test_small_refills_are_no_news_once_the_supply_meter_is_gone(hass: HomeAssistant, world: World, options):
    await start(world, with_meters(options, tank=True))
    world.rt.state = dataclasses.replace(world.rt.state, tank=dataclasses.replace(world.rt.state.tank, refused=3))
    assert [w.kind for w in world.rt.holding() if w.kind == "refill_small"] == []


async def test_a_refill_that_ends_with_a_valve_open_teaches_nothing(hass: HomeAssistant, world: World, options):
    options["settings"]["tank"]["house_lph"] = 0
    w = await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    world.sensors["sensor.supply_flow"] = lambda _t: w.lpm["house"]
    await water(world, minutes=12)
    w.lpm["house"] = 40.0
    await world.minutes(9)
    world.set(LAWN, "on")
    await world.minutes(1)
    w.lpm["house"] = 0.0
    await world.minutes(3)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert world.rt.state.tank.cycle.check == "valve_open" and world.rt.state.learned == {}


async def test_a_supply_flow_silent_for_hours_counts_no_refill(hass: HomeAssistant, world: World, options):
    """As the tank's own fill sensor: past 6 hours without a report, the fixed rate counts instead."""
    options["settings"]["tank"]["fill_lpm"] = 40
    await start(world, with_meters(options, tank=True, supply="mains", supply_flow="sensor.supply_flow"))
    await world.minutes(1)
    assert world.attrs("sensor.sprink_o_matic_tank")["source"] == "flow"
    world.sensors.pop("sensor.supply_flow")
    await world.minutes(5 * 60)
    assert world.attrs("sensor.sprink_o_matic_tank")["source"] == "flow"
    await world.minutes(90)
    assert world.attrs("sensor.sprink_o_matic_tank")["source"] == "rate"


# ---- outliers --------------------------------------------------------------------------------------------

async def test_an_outlier_and_then_a_flow_that_changed(hass: HomeAssistant, world: World, options):
    """Someone fills a pool while the lawn runs: the lawn is credited its normal rate and the money counts it
    all. Three such in five runs: its flow changed, a repair says so, and learning starts over from them."""
    w = await start(world, with_meters(options, supply_total="sensor.supply_total"))
    for _ in range(5):
        await water(world, minutes=6)
    w.lpm["house"] = 20
    assert booked(await water(world, minutes=6)) == (180, 300, False)
    assert world.rt.state.learned["lawn"].normal == pytest.approx(30)
    assert float(hass.states.get("sensor.sprink_o_matic_zone_water_lawn").state) == pytest.approx(6 * 180, abs=1)
    assert world.rt.money().irrigation_m3 == pytest.approx(1.2)
    assert ours(hass, "flow_changed") == {}
    w.lpm["house"] = 0
    await water(world, minutes=6)
    w.lpm["house"] = 20
    await water(world, minutes=6)
    assert ours(hass, "flow_changed") == {}
    await water(world, minutes=6)
    assert ours(hass, "flow_changed") == {f"{world.entry.entry_id}_flow_changed_lawn": {
        "zone": "Lawn", "was": "30", "now": "50"}}
    assert booked(await water(world, minutes=6)) == (300, 300, False)
    assert world.rt.dismiss("flow_changed_lawn") and ours(hass, "flow_changed") == {}


# ---- a silent meter ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("how", ["silent", "stuck"])
async def test_a_silent_meter_once_and_three_times(hass: HomeAssistant, world: World, options, how):
    """Unavailable, or standing still: the run counts the learned rate, marked estimated; three in a row raise
    the repair, and a run it measures clears it. The watering goes on."""
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total"))
    await water(world)
    getattr(w, how).add("sensor.lawn_total")
    await world.minutes(1)
    assert booked(await water(world)) == (300, None, True)
    assert ours(hass, "meter_silent") == {}
    await water(world)
    assert ours(hass, "meter_silent") == {}
    await water(world)
    assert ours(hass, "meter_silent") == {f"{world.entry.entry_id}_meter_silent_lawn": {"zone": "Lawn", "runs": "3"}}
    getattr(w, how).clear()
    await world.minutes(1)
    assert booked(await water(world)) == (300, 300, False) and ours(hass, "meter_silent") == {}


async def test_a_restart_mid_run_is_no_fault_of_the_meters(hass: HomeAssistant, world: World, options):
    await start(world, with_meters(options, meter_total="sensor.lawn_total"))
    await water(world)
    world.set(LAWN, "on")
    await world.minutes(5)
    await world.restart()
    world.set(LAWN, "off")
    await world.minutes(1)
    assert world.rt.state.runs[-1].estimated and world.rt.state.learned["lawn"].silent == 0
    assert world.rt.state.learned["lawn"].normal == pytest.approx(30)                 # kept over the restart
    assert booked(await water(world)) == (300, 300, False)


async def test_a_flow_meter_adds_nothing_over_a_restart(hass: HomeAssistant, world: World, options):
    """Its last flow doesn't hold while Home Assistant is down: the month would count water nobody drew."""
    w = await start(world, with_meters(options, supply_flow="sensor.supply_flow"))
    w.lpm["house"] = 20.0
    await world.minutes(61)                                       # kept hourly
    await world.minutes(10)
    await world.restart(down_min=300)
    assert world.rt.state.meters[""].flow.litres == pytest.approx(71 * 20, abs=40)      # and not 6000 more


async def test_a_meter_that_resets_mid_run(hass: HomeAssistant, world: World, options):
    w = await start(world, with_meters(options, meter_total="sensor.lawn_total"))
    world.set(LAWN, "on")
    await world.minutes(5)
    w.totals["sensor.lawn_total"] = 0.0
    world.report()
    await world.minutes(5)
    world.set(LAWN, "off")
    await world.minutes(1)
    assert booked(world.rt.state.runs[-1]) == (300, 300, False)


# ---- Dry run, the house, the simulator, the forms' removals ------------------------------------------------------

async def test_a_dry_run_books_nothing_real(hass: HomeAssistant, world: World, options):
    """The meters see no water, and that is no fault: nothing is learned, struck, billed or credited."""
    await start(world, with_meters(options, supply_total="sensor.supply_total", meter_total="sensor.lawn_total"),
                mode="dry_run")
    await world.until(dt.time(5, 0))
    st = world.rt.state
    assert st.runs and all(r.source == "dry_run" and r.metered_l is None for r in st.runs)
    assert st.learned == {} and st.water_l == {} and world.rt.money().irrigation_m3 == 0
    assert ours(hass, "meter_silent") == {}


async def test_the_houses_month_is_the_supply_meters(hass: HomeAssistant, world: World, options):
    """From the first whole month: what it counted less the irrigation, never under the usual month."""
    options["settings"]["budget"]["reading_day"] = 17
    w = await start(world, with_meters(options, supply_total="sensor.supply_total"))
    assert world.attrs("sensor.sprink_o_matic_month_cost")["estimated"]
    await world.until(dt.time(1, 0))                              # the month turned at midnight
    await water(world)
    cost = world.attrs("sensor.sprink_o_matic_month_cost")
    assert cost["house_m3"] == 10 and not cost["estimated"]
    w.lpm["house"] = 60.0
    await world.minutes(240)                                      # 14.4 m3; the counters are kept hourly
    w.lpm["house"] = 0.0
    await world.minutes(61)
    assert world.attrs("sensor.sprink_o_matic_month_cost")["house_m3"] == pytest.approx(14.4, abs=0.07)


async def test_the_flow_learned_is_the_simulators(hass: HomeAssistant, world: World, options):
    """The simulator replays from the state with the same functions: the flow measured, no meter read.
    """
    await start(world, with_meters(options, meter_total="sensor.lawn_total"), mode="dry_run")
    await water(world)
    r = sim.run(world.rt.settings, await world.sim_inputs(), first=dt.date(2026, 12, 17), days=1, tz=world.tz,
                state=world.rt.state)
    passes = [p for p in r.days[0].night.passes if p.zone == "lawn"]
    assert passes and all(p.litres == pytest.approx(30 * p.minutes) for p in passes)
    assert r.state.meters == {} and r.state.learned == world.rt.state.learned


async def test_a_meter_taken_off_leaves_the_estimate(hass: HomeAssistant, world: World, options):
    await start(world, with_meters(options, meter_total="sensor.lawn_total"))
    await water(world)
    entry = world.entry
    changed = {**entry.options, "entities": {**entry.options["entities"], "zones": {
        **entry.options["entities"]["zones"], "lawn": {"valve": LAWN}}}}
    hass.config_entries.async_update_entry(entry, options=changed)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert world.rt.state.meters == {} and world.rt.state.learned == {}
    assert world.attrs("sensor.sprink_o_matic_zone_water_lawn")["flow_from"] == W.Source.ESTIMATE
