"""The water meters over whole nights (F-214, F-073), in the simulator: its nights, on a site of its own beneath them.
What a zone really draws, the real tank with its float, and what the meters read of both. Home Assistant's side of
each (which sensor, which repair) is in `ha/test_meters.py`; here a night costs milliseconds."""
import dataclasses
import datetime as dt

import pytest
from sprink_o_matic.core import meter, sim, tank, water
from sprink_o_matic.core import state as S
from sprink_o_matic.core.model import SupplyType
from sprink_o_matic.core.water import Measured

from .test_sim import FIRST, TZ, inputs, weather
from .test_water import learn

DAYS = 12


class Site:
    """Every zone draws `lpm`. The real tank's float opens `band` litres down and fills at 20 L/min (`dead`: it gets
    nothing); the supply's meter stands before it, and sees the `house` (L/min at a moment) too. Without a tank, the
    supply's meter measures the runs: a "total" or a "flow" (`kind`) that reads `scale` times the water, a total
    reporting only `every` so many minutes. The nights are booked as real, as Live's are."""

    def __init__(self, monkeypatch, settings, *, lpm=25.0, band=0, dead=False, house=lambda _now: 0.0, kind=None,
                 scale=1.0, every=1, learned=None):
        self.settings, self.real, self.used, self.filling = settings, 2000.0, 0.0, False
        self.inputs = inputs(weather(FIRST, DAYS))
        self.day = FIRST
        self.state = dataclasses.replace(S.tank_full(
            sim.start(settings, FIRST, TZ), settings, dt.datetime.combine(FIRST, dt.time(), TZ)), learned=learned or {})
        self.kind, self.scale, self.every, self.total, self.meters = kind, scale, every, 5000.0, {}
        if kind:
            self.read(dt.datetime.combine(FIRST, dt.time(), TZ), 0.0)
        minute, begin, book = S.tank_minute, S.begin_night, S.book

        def tank_minute(st, s, now):
            out = lpm if st.night.watering else 0.0
            self.used += out
            self.real = max(self.real - out, 0.0)
            self.filling = not dead and self.real < (2000 if self.filling else 2000 - band)
            self.real = min(self.real + 20 * self.filling, 2000.0)
            return minute(st, s, now, fill=20.0 * self.filling + house(now), fill_set=True, fill_shared=True,
                          running=st.night.watering is not None)

        def begin_night(st, *args, **kw):               # the night before was a real one, not a dry run on paper
            return begin(dataclasses.replace(st, night=dataclasses.replace(st.night, dry_run=False)), *args, **kw)

        def booked(st, s, zone, end, minutes, source, night=None):
            return book(st, s, zone, end, minutes, source, night=night,
                        measured=self.measure(end, minutes, lpm) if kind else None)

        for name, stand_in in (("tank_minute", tank_minute), ("begin_night", begin_night), ("book", booked)):
            monkeypatch.setattr(S, name, stand_in)

    def read(self, now: dt.datetime, lpm: float) -> None:
        reading = "sensor.supply", self.scale * (self.total if self.kind == "total" else lpm)
        self.meters = meter.read_all(self.meters, now, {
            meter.SUPPLY: (reading, None) if self.kind == "total" else (None, reading)})

    def measure(self, end: dt.datetime, minutes: float, lpm: float) -> Measured:
        """A run, minute by minute, as the meter's counter saw it."""
        opened = end - dt.timedelta(minutes=minutes)
        span = meter.Span(self.meters)
        self.read(opened, lpm)
        for i in range(1, round(minutes) + 1):
            self.total += lpm
            now = opened + dt.timedelta(minutes=i)
            if now.minute % self.every == 0:
                self.read(now, lpm)
        measured = meter.used(span, self.meters, meter.SUPPLY)
        self.read(end, 0.0) if self.kind == "flow" else None
        return measured

    def night(self) -> float:
        """One day from midnight, its night in it: the litres really used."""
        before = self.used
        self.state = sim.run(self.settings, self.inputs, first=self.day, days=1, tz=TZ, state=self.state).state
        self.day += dt.timedelta(days=1)
        return self.used - before

    def due(self, mm: float) -> None:
        self.state = dataclasses.replace(self.state, deficits=dict.fromkeys(self.state.deficits, mm))

    @property
    def told(self) -> bool:
        """`refill_small` is up (runtime.holding)."""
        return self.state.tank.refused >= tank.REFUSED_MAX


def before_a_tank(settings, estimate=25.0, **changes):
    """A minute's soak: a paper night's next block then reads the tank with the last one booked, as Live's does."""
    s = dataclasses.replace(settings, supply_meter="mains", waits=dataclasses.replace(settings.waits, soak_min=1),
                            tank=dataclasses.replace(settings.tank, **{"house_lph": 0, **changes}))
    return s.with_zone("lawn", estimate_lpm=estimate).with_zone("verge", estimate_lpm=estimate)


# ---- a tank's count stuck at its reserve ---------------------------------------------------------------------

@pytest.mark.parametrize(("estimate", "band", "changes", "rest", "told"), [
    (55, 0, {}, 0, 3), (60, 0, {}, 0, 3), (120, 0, {}, 0, 3),                    # each refill looks too small
    (37.5, 700, {}, 0, 4), (30, 600, {"reserve_l": 1300}, 0, 4),                 # the float hasn't opened yet
    (25, 1100, {}, 0, 4),                                                        # ... and can't, above the reserve
    (25, 0, {"house_lph": 60}, 0, 5), (25, 0, {"house_lph": 20}, 3, 8),          # the house's assumed use
    (25, 0, {}, 0, None), (37.5, 0, {}, 0, None), (37.5, 600, {}, 0, None), (25, 0, {"house_lph": 20}, 0, None)])
def test_a_stuck_count_is_told(monkeypatch, settings, estimate, band, changes, rest, told):
    """Counted at its reserve, a tank that is really full holds the watering: by an estimate too high, or by the
    house's assumed use (after `rest` nights with nothing due). The repair is up by night `told`; None: never held.
    The settings corrected and Tank full pressed, it waters again and the repair goes."""
    site = Site(monkeypatch, before_a_tank(settings, estimate, **changes), band=band)
    used, at = [], []
    for n in range(told or 8):
        site.due(0 if 1 <= n <= rest else 12)
        used.append(site.night())
        at.append(site.told)
    assert at == [told is not None and n >= told for n in range(1, len(at) + 1)], used
    assert used[0] > 0 and (sum(used[1:]) == 0) is (told is not None), used
    if told:
        site.settings = before_a_tank(settings, reserve_l=800)          # which the float opens above, whatever its band
        site.state = S.tank_full(site.state, site.settings, dt.datetime.combine(site.day, dt.time(), TZ))
        assert site.night() + site.night() > 1000 and not site.told


def test_a_refill_that_failed_is_told_a_day_before_the_count_goes_on(monkeypatch, settings):
    """The tank gets nothing, and the house draws at a refill's rate twice a night, under half of what was watered
    in all: no draw counts the tank full before the repair has been up for a day."""
    def showers(now):
        return 13.0 if now.hour in (2, 3) and now.minute < 5 else 0.0

    site = Site(monkeypatch, before_a_tank(settings), dead=True, house=showers)
    site.due(12)
    nights = [(site.night(), site.told) for _ in range(4)]
    assert nights[:3] == [(1000, False), (0, False), (0, True)] and nights[3][0] > 0


# ---- a wrong meter -------------------------------------------------------------------------------------------

DOSE_L = 3000                                                   # the lawn's maximum dose: 10 mm on 300 m2


def unlimited(settings):
    return dataclasses.replace(settings, supply=dataclasses.replace(settings.supply, type=SupplyType.UNLIMITED))


@pytest.mark.parametrize("before", [0, 1, 6, 20])
@pytest.mark.parametrize(("kind", "scale", "every"), [
    *((kind, scale, 1) for kind in ("total", "flow") for scale in (0.05, 0.1, 0.5, 1, 10, 1000)),
    ("total", 1, 5), ("total", 1, 10), ("total", 1, 30)])
def test_a_wrong_meter_never_waters_past_the_bound(monkeypatch, settings, kind, scale, every, before):
    """The safety property: whatever it reads, however seldom, from the first run or after good ones, a zone runs at
    most 1.5 times the minutes its estimate gives for its maximum dose, and the night at most 1.5 times its limit. The
    estimate is right here: 25 L/min."""
    s = unlimited(settings)
    site = Site(monkeypatch, s, kind=kind, scale=scale, every=every,
                learned={z.key: learn(*[25] * before) for z in s.zones})
    most = 0.0
    for _ in range(5):
        site.due(20)
        n = len(site.state.runs)
        site.night()
        ran = {z.key: sum(r.minutes for r in site.state.runs[n:] if r.zone == z.key) for z in s.zones}
        assert sum(ran.values()) * 25 <= 1.5 * s.night_max_l * 1.02
        most = max(most, ran["lawn"])
    assert 0 < most <= 1.5 * DOSE_L / 25 + 1
    assert sum(r.billed_l for r in site.state.runs) < 60_000          # and no reading is billed that can't be
    off = {w.zone for w in water.warnings(s, site.state.learned, set(ran)) if w.kind == "meter_off"}
    if scale < 0.6:
        assert most > DOSE_L / 25 and off == set(ran)                # it does stretch, and says so
    elif scale == every == 1:
        assert most <= DOSE_L / 25 + 1 and off == set()


@pytest.mark.parametrize("area", [5, 300])
@pytest.mark.parametrize("scale", [1, 0.1, 0.06])
def test_a_metered_zone_without_an_estimate_isnt_watered(monkeypatch, settings, scale, area):
    """The owner's rule: nothing says whether its meter is right."""
    s = unlimited(settings).with_zone("lawn", estimate_lpm=None, area_m2=area)
    site = Site(monkeypatch, s, kind="total", scale=scale, learned={"lawn": learn(25 * scale)})
    for _ in range(3):
        site.due(20)
        site.night()
    assert {r.zone for r in site.state.runs} == {"verge"}
