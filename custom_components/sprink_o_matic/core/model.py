"""Settings and shared value types of the core.

Everything here is plain data. Defaults are generic (agronomy, timings);
anything tied to one house (place, tariff, zone sizes, money, tank) has no
default and must come from configuration: in Home Assistant from the config
entry, offline from a defaults file of the same shape.

`Settings.from_dict` builds the whole tree from nested dicts, so a JSON file,
HA options and tests all use the same shape.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass, field

from . import codec


class Mode(enum.StrEnum):
    """The integration's one master select. It survives restarts as it was."""

    OFF = "off"              # books and balance only; the night never runs
    DRY_RUN = "dry_run"      # the night runs on paper
    LIVE = "live"            # valves open


class Spread(enum.StrEnum):
    """How the month's money is made to last (D-39): one of three, never stacked."""

    EXPECTED = "expected"    # the nightly limit, nights counted from the waterings expected (B, the default)
    CALENDAR = "calendar"    # the nightly limit, nights counted from the calendar (A)
    PACING = "pacing"        # no nightly limit; the due mark is raised so waterings spread out (F-064)


class SupplyType(enum.StrEnum):
    """Where the zones' water comes from (F-227, D-60)."""

    UNLIMITED = "unlimited"  # mains or any supply that never runs out: no tank count and no tank wait (the default)
    TANK = "tank"            # a tank of `tank.capacity_l`, counted from a level sensor, a fill flow sensor or a rate


class Care(enum.StrEnum):
    """Budget care: how early the money backs off."""

    STRICT = "strict"
    NORMAL = "normal"
    RELAXED = "relaxed"
    NO_BRAKES = "no_brakes"
    YOLO = "yolo"


# Soil and sprinkler types (F-235, D-60): for the suggestions of `soil.py` only; no rule reads them.
SOILS = ("clay", "clay_loam", "loam", "sandy_loam", "sand")
SPRINKLERS = ("spray", "rotor")


@dataclass(frozen=True)
class Site:
    latitude: float
    longitude: float          # degrees east (west is negative)
    elevation_m: float = 0.0
    soil: str | None = None   # one of SOILS


PRICE_MAX = 1e12            # any currency's; more is no price, and infinity can't be saved or added up


@dataclass(frozen=True)
class Tariff:
    """A water tariff: a fixed charge, flat steps, then per-m3 blocks.

    flat:   ((upper_m3, charge), ...)  the whole charge applies once x <= upper
    blocks: ((upper_m3, price_per_m3), ...) above the last flat step; the
            last upper may be math.inf
    whole_block_from: None = every m3 at its own block's price. A number N =
            once the total passes N, every m3 above N is billed at the price
            of the block the total reached (a 'whole block' reading some
            tariffs use). Below N it goes block by block.
    """

    fixed: float | None                 # any price may be None: lost
    flat: tuple[tuple[float, float | None], ...]
    blocks: tuple[tuple[float, float | None], ...]
    whole_block_from: float | None = None

    def __post_init__(self):
        """A stored price that is no price is lost, and stays unknown (None): never a number standing in for it,
        which the bill's arithmetic would subtract. The form took infinite ones; the store writes them as null."""
        def price(v: float | None) -> float | None:
            return v if v is not None and 0 <= v <= PRICE_MAX else None

        object.__setattr__(self, "fixed", price(self.fixed))
        for name in ("flat", "blocks"):
            object.__setattr__(self, name, tuple((upper, price(v)) for upper, v in getattr(self, name)))

    @property
    def lost(self) -> tuple[str, ...]:
        """The prices that are lost, by setting and limit: the owner has to type them again."""
        rows = [(f"{k} {upper:g}", v) for k in ("flat", "blocks") for upper, v in getattr(self, k)]
        return tuple(name for name, v in [("fixed", self.fixed), *rows] if v is None)


@dataclass(frozen=True)
class Zone:
    key: str                    # stable id
    name: str                   # shown, as the user typed it
    valve: int                  # the device's zone number
    area_m2: float
    kc: float = 0.7             # crop coefficient ('how thirsty')
    due_mm: float = 8.0         # due when the deficit reaches this
    dose_min_mm: float = 5.0
    dose_max_mm: float = 10.0
    cap_mm: float = 25.0        # the balance never goes drier than this
    surplus_mm: float = 3.0     # wetter than full drains away
    estimate_lpm: float | None = None   # its flow until a meter has measured one of its runs (F-214)
    wet_mark: float | None = None   # soil % at or above which it is 'still wet'
    weight: float = 1.0             # how a short night is shared (F-201, D-29, D-30): above 0
    max_night_l: float | None = None    # the most this zone gets in one watering night (D-58); None: no own maximum
    watch_extreme: bool = False     # this zone's dryness decides 'extreme'
    # Soil probes (F-221): the two reference points of this zone's probes, typed; None: learned per probe
    soaked_pct: float | None = None     # a probe's reading when the soil is full (0 mm of dryness)
    dry_pct: float | None = None        # its reading when the zone has dried to its due mark
    balance_negative_dry: bool = False  # a water balance as a probe (Q-37): negative is dry, not positive
    sprinkler: str | None = None        # one of SPRINKLERS
    # Per-zone overrides of general settings (D-50): None follows the general value (OVERRIDES).
    soil: str | None = None
    wind_mean_kmh: float | None = None
    gust_kmh: float | None = None
    rest_nights: int | None = None
    trust: float | None = None          # probes.trust for this zone (D-50)


@dataclass(frozen=True)
class Budget:
    summer: float                # money a month, in the bill's currency
    winter: float
    year: float                  # 12 months, counted from install
    et0_normal: tuple[float, ...]    # 12 numbers, mm/day, Jan..Dec
    rain_normal: tuple[float, ...] | None = None  # 12 numbers, mm/month; RELAXED needs it
    margin: float = 0.15         # plan to (1 - margin) of every ceiling
    summer_months: frozenset[int] = frozenset({11, 12, 1, 2, 3})
    reading_day: int = 1         # first day of the billing month
    floor_mm: float = 18.0       # backing off never leaves a zone drier than this
    expected_house_m3: float = 10.0  # the house's own month when no bill or meter says
    spread: Spread = Spread.EXPECTED     # how the month's money is made to last (D-39)
    notify_gone: bool = True     # say when the month's money is gone (F-230)
    good_pct: float = 80.0       # the part of the need's water the good budget would meet (F-228)


# The absolute maximum per watering night (D-58): its default is every zone's maximum dose x its area,
# summed, x this.
NIGHT_MAX_DEFAULT_FACTOR = 1.2


@dataclass(frozen=True)
class Night:
    """One watering night's limits (F-200, F-203, D-28, D-33, D-58)."""

    # The absolute maximum, litres: mandatory, a guard against a bug in the rules. Stored once at setup (or
    # when an install is updated to it) and never recalculated; None only until then: the default is used.
    max_l: float | None = None
    catch_up_factor: float = 1.2         # a night may go over the even night by at most x this ...
    catch_up_max_min: float = 20.0       # ... and at most + these minutes (at the weighted mean flow)
    join_pct: float = 80.0               # a nearly-due zone joins a night another opened, from this % of its
                                         # due mark (100 = off)


@dataclass(frozen=True)
class Extreme:
    mm: float = 15.0
    days_in: int = 5
    days_out: int = 3


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SUMMARIES = ("off", "month_end", "mid_and_month_end")


@dataclass(frozen=True)
class Notices:
    """The weekly reminder of the warnings not dismissed (D-62): its day (mon..sun) and local time. Writer's
    default: Wednesday 09:00 (D-62)."""

    weekly_day: str = "wed"
    weekly_at: dt.time = dt.time(9, 0)
    summary: str = "month_end"      # when the summary of what happened goes (F-234): SUMMARIES

    def __post_init__(self):
        if self.weekly_day not in WEEKDAYS:
            raise ValueError(f"notices.weekly_day: {self.weekly_day!r} is not one of {', '.join(WEEKDAYS)}")
        if self.summary not in SUMMARIES:
            raise ValueError(f"notices.summary: {self.summary!r} is not one of {', '.join(SUMMARIES)}")


@dataclass(frozen=True)
class Supply:
    type: SupplyType = SupplyType.UNLIMITED


@dataclass(frozen=True)
class TankSettings:
    capacity_l: float | None = None  # required, above 0, with a tank (`supply.type: tank`); unused without one
    reserve_l: float = 0.0
    house_on_tank: bool = True
    house_lph: float = 0.0           # assumed unseen house draw since last full
    refill_lpm: float = 12.0         # inflow at or above this is a refill
    refill_min_minutes: int = 5
    pump_max_lpm: float = 80.0       # the most a zone can draw: a meter that says more is wrong
    # The fixed fill rate (F-227): with neither a fresh level sensor nor a fill flow sensor the refill is
    # calculated: once `float_band_l` is gone the float opens and the tank fills at `fill_lpm` until full.
    # No band = 0: it opens as soon as water is drawn. No rate = no calculation: the tank only refills by the
    # 'Tank full' button (or a sensor).
    float_band_l: float | None = None
    fill_lpm: float | None = None


# Our own run maximum (D-42, F-204's block maximum). Its range, the default for a new install
# (Q-58) and the value an install made before it gets on update (Q-95) live here and nowhere else;
# the default and the update rule are proposed, not decided.
BLOCK_MAX_DEFAULT_MIN = 15.0
BLOCK_MAX_MOST_MIN = 120.0
ZONE_GAP_MOST_S = 600.0       # the gap between zones in a block: at most 10 minutes


def shortest_pass(run_min: float) -> float:
    """Passes are whole minutes, so none is under one, whatever `waits.run_min` says (0 = no minimum)."""
    return max(run_min, 1.0)


def block_max_range(run_min: float) -> tuple[float, float]:
    """A pass is at least the shortest pass, and at most two hours (or that shortest pass)."""
    low = shortest_pass(run_min)
    return low, max(BLOCK_MAX_MOST_MIN, low)


def block_max_default(run_min: float) -> float:
    """The default, kept in range: an install whose shortest run is longer than 15 minutes gets that."""
    low, high = block_max_range(run_min)
    return min(max(BLOCK_MAX_DEFAULT_MIN, low), high)


def block_max_pending(minor_version: int, current_minor: int, waits: dict) -> bool:
    """An install made before the run maximum (an older entry minor version) whose run maximum the update
    step hasn't stored yet, and the owner hasn't set meanwhile. The runtime waits for the controller's
    limit while it is; the options forms hide the field meanwhile."""
    return minor_version < current_minor and "block_max_min" not in waits


def block_max_to_store(controller_limit_min: float | None, run_min: float, final: bool) -> float | None:
    """What the update step stores: the controller's value when it gives one; at the end of the wait
    (`final`), the default; None meanwhile (keep waiting)."""
    value = block_max_from_controller(controller_limit_min, run_min)
    return block_max_default(run_min) if value is None and final else value


def block_max_from_controller(controller_limit_min: float | None, run_min: float) -> float | None:
    """An install made before the run maximum keeps its passes: the controller's limit less a minute,
    as each pass was until now, at most the range's top. None while that limit can't give a valid
    maximum: unknown, or at or below the shortest run (a number reading 0 before the device reports)."""
    low, high = block_max_range(run_min)
    if controller_limit_min is None or controller_limit_min - 1 < low:
        return None
    return min(controller_limit_min - 1, high)


@dataclass(frozen=True)
class Waits:
    """Night delays and skips. Wind is on the station's own scale (km/h).
    All are options, never constants."""

    wind_mean_kmh: float = 12.0
    gust_kmh: float = 25.0
    pause_hold_min: float = 10.0     # after the last 'pause while on' entity goes off
    forecast_skip_mm: float = 2.0
    forecast_max_holds: int = 2
    rain_min_mmh: float = 0.2        # measured rain that confirms the 'raining' flag (D-35)
    run_min: float = 3.0             # minutes; shorter runs only start the pump
    # The pause after every block: max(soak_min, soak_factor x the block's watering minutes).
    # A factor near zone flow / tank refill (40 / 10 = 4) waits about as long as a refill of
    # what the block drew would take; the tank wait still checks the tank itself.
    rest_nights: int = 1             # nights a zone rests after a watering (0 = off; D-37, D-44)
    soak_min: float = 30.0           # minutes (0 = no minimum)
    soak_factor: float = 0.0         # x the block's watering minutes (0 = off)
    # The longest a valve stays open in one pass. The controller's own limit is information only;
    # set this under it, or the controller may cut a pass short.
    block_max_min: float | None = None   # None: block_max_default(run_min)
    # Inside a block zones follow one another: a valve closes, this gap, the next opens (D-32). In seconds;
    # it doesn't count toward the block maximum (D-43).
    zone_gap_s: float = 30.0

    def __post_init__(self):
        if self.block_max_min is None:
            object.__setattr__(self, "block_max_min", block_max_default(self.run_min))
        low, high = block_max_range(self.run_min)
        if not low <= self.block_max_min <= high:
            raise ValueError(f"waits.block_max_min: {self.block_max_min} is not between {low:g} (waits.run_min, "
                             f"at least 1) and {high:g} minutes")
        if not 0 <= self.zone_gap_s <= ZONE_GAP_MOST_S:
            raise ValueError(f"waits.zone_gap_s: {self.zone_gap_s} is not between 0 and {ZONE_GAP_MOST_S:g} seconds")
        if not 0 <= self.soak_min <= 120:
            raise ValueError(f"waits.soak_min: {self.soak_min} is not between 0 and 120 minutes")
        if not 0 <= self.soak_factor <= 10:
            raise ValueError(f"waits.soak_factor: {self.soak_factor} is not between 0 and 10")

    def cut_short_by(self, controller_limit_min: float | None) -> bool:
        """The controller stops a run before one of our passes would end (a minute's margin)."""
        return controller_limit_min is not None and self.block_max_min > controller_limit_min - 1

    def pause_after(self, minutes: float) -> tuple[float, str]:
        """The long wait after a block of `minutes` of watering (Q-60), and what set it."""
        prop = self.soak_factor * minutes
        if prop > self.soak_min:
            return prop, f"{self.soak_factor:g} x the {minutes:g}-min block"
        return self.soak_min, f"the {self.soak_min:g}-min minimum"


@dataclass(frozen=True)
class Probes:
    """Soil probes (F-221, D-41): how far their dryness is trusted over the own balance, 0-100 %. 0 = observe
    only (read and shown, not used); 100 = the probes alone whenever usable."""

    trust: float = 80.0


SUN_EVENTS = ("sunrise", "sunset")
EDGE_OFFSET_MOST_MIN = 720


@dataclass(frozen=True)
class Edge:
    """One edge of the watering window (F-220): a clock time (`at`) or a sun event (`sun`), plus a signed
    offset in minutes. An edge given in the settings is whole: what it leaves out is empty, not a default."""

    at: dt.time | None = None
    sun: str | None = None                   # "sunrise" or "sunset"
    offset_min: float = 0.0

    def edge_errors(self, path: str) -> list[str]:
        errors = []
        if (self.at is None) == (self.sun is None):
            errors.append(f"{path}: exactly one of a clock time (at) and a sun event (sun)")
        if self.sun is not None and self.sun not in SUN_EVENTS:
            errors.append(f"{path}.sun: sunrise or sunset")
        if not -EDGE_OFFSET_MOST_MIN <= self.offset_min <= EDGE_OFFSET_MOST_MIN:
            errors.append(f"{path}.offset_min: between -{EDGE_OFFSET_MOST_MIN} and {EDGE_OFFSET_MOST_MIN} min")
        return errors


@dataclass(frozen=True)
class WindowStart(Edge):
    earliest: dt.time | None = None          # the start is never before this clock time


@dataclass(frozen=True)
class WindowEnd(Edge):
    latest: dt.time | None = None            # the end is never after this clock time


@dataclass(frozen=True)
class Window:
    """When watering may happen (F-220, D-25, D-40). The defaults are the window of 2026.12.0: from 00:05
    to 15 minutes before sunrise, never after 07:00."""

    start: WindowStart = WindowStart(at=dt.time(0, 5))
    end: WindowEnd = WindowEnd(sun="sunrise", offset_min=-15.0, latest=dt.time(7, 0))

    def form_errors(self) -> list[str]:
        return self.start.edge_errors("window.start") + self.end.edge_errors("window.end")


OLD_WINDOW_KEYS = ("latest_end", "before_sunrise_min")


def upgrade(data: dict) -> dict:
    """Settings as stored by any version, in today's shape (a copy when it changes anything):
    - a window edge given as "HH:MM" is short for {at: "HH:MM"};
    - the window of 2026.12.0 (`start` a clock time, `latest_end`, `before_sunrise_min`) becomes
      start {at: start} and end {sun: sunrise, offset_min: -before_sunrise_min, latest: latest_end},
      the same window (F-220's migration, done when the settings are read).
    - `zones.*.meter` and `tank.flow_samples`, which nothing read, are gone since the meters are entities (D-63).
    Design E's settings get no migration (the owner, 2026-12-20): a zone's old `share` or `share_extreme`
    is refused like any unknown key."""
    data = _without_meter_flags(data)
    window = data.get("window")
    if not isinstance(window, dict):
        return data
    w = dict(window)
    old = {k: w.pop(k) for k in OLD_WINDOW_KEYS if k in w}
    if old and "end" not in w:
        d = Window().end
        w["end"] = {"sun": "sunrise",
                    "offset_min": -float(old.get("before_sunrise_min", -d.offset_min)),
                    "latest": old.get("latest_end", d.latest.isoformat())}
    for k in ("start", "end"):
        if isinstance(w.get(k), (str, dt.time)):
            w[k] = {"at": w[k]}
    return data if w == window else {**data, "window": w}


def _without_meter_flags(data: dict) -> dict:
    zones, tank = data.get("zones"), data.get("tank")
    if isinstance(zones, list) and any(isinstance(z, dict) and "meter" in z for z in zones):
        data = {**data, "zones": [{k: v for k, v in z.items() if k != "meter"} if isinstance(z, dict) else z
                                  for z in zones]}
    if isinstance(tank, dict) and "flow_samples" in tank:
        data = {**data, "tank": {k: v for k, v in tank.items() if k != "flow_samples"}}
    return data


def per_m2(litres: float, area_m2: float) -> float | None:
    """Litres spread over an area, in mm; None for a zone with no area (the form refuses one, a stored one
    still loads)."""
    return litres / area_m2 if area_m2 > 0 else None


# The general settings a zone may override, by name, and the group holding the general value (D-50). The
# zone field has the same name and None as its default; the settings table marks the general row.
OVERRIDES: dict[str, str] = {"soil": "site", "wind_mean_kmh": "waits", "gust_kmh": "waits", "rest_nights": "waits",
                             "trust": "probes"}


@dataclass(frozen=True)
class Settings:
    site: Site
    tariff: Tariff
    zones: tuple[Zone, ...]
    budget: Budget
    tank: TankSettings = field(default_factory=TankSettings)
    supply: Supply = field(default_factory=Supply)
    extreme: Extreme = field(default_factory=Extreme)
    waits: Waits = field(default_factory=Waits)
    window: Window = field(default_factory=Window)
    probes: Probes = field(default_factory=Probes)
    night: Night = field(default_factory=Night)
    notices: Notices = field(default_factory=Notices)
    # where the supply's meter (the inputs `supply_total`, `supply_flow`) stands with a tank, F-214:
    # "mains": before it, so it sees the refills; "pump": after its pump, so it sees each run
    supply_meter: str | None = None
    # how far a meter may be from a zone's estimate before it isn't believed (water.bounds), so also the most a
    # wrong meter can stretch a watering
    meter_factor: float = 1.5

    def __post_init__(self):
        if self.supply_meter not in (None, "mains", "pump"):
            raise ValueError(f"supply_meter: {self.supply_meter!r} is not mains, pump or null")
        if not 1.1 <= self.meter_factor <= 3:
            raise ValueError(f"meter_factor: {self.meter_factor} is not between 1.1 and 3")
        if self.has_tank and not (self.tank.capacity_l is not None and self.tank.capacity_l > 0):
            raise ValueError("tank.capacity_l: a tank needs its size, above 0 L")

    @property
    def has_tank(self) -> bool:
        """The zones draw from a tank (F-227); without one the supply is unlimited: no tank count or wait."""
        return self.supply.type is SupplyType.TANK

    @property
    def tank_refills(self) -> bool:
        """The tank's refill can be worked out without its sensors: it has a fixed fill rate. The one rule for
        what reckons without readings: the coverage check and the replays (core/sim.py `replayed`)."""
        return self.has_tank and bool(self.tank.fill_lpm)

    def night_max_default(self) -> float:
        """The absolute maximum's default (D-58): every zone's maximum dose x its area, summed, x 1.2."""
        return round(sum(z.dose_max_mm * z.area_m2 for z in self.zones) * NIGHT_MAX_DEFAULT_FACTOR)

    @property
    def night_max_l(self) -> float:
        """The absolute maximum per watering night in use: the stored one, else (not stored yet) the default."""
        return self.night.max_l if self.night.max_l is not None else self.night_max_default()

    def zone_setting(self, key: str, name: str):
        """A setting a zone may override (D-50): the zone's own value, else the general one."""
        own = getattr(self.zone(key), name)
        return own if own is not None else getattr(getattr(self, OVERRIDES[name]), name)

    def zone(self, key: str) -> Zone:
        for z in self.zones:
            if z.key == key:
                return z
        raise KeyError(key)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        return codec.load(cls, upgrade(data))

    def form_errors(self) -> list[str]:
        """What the settings form refuses, though stored settings with it still load (an install that
        saved it before the check existed must keep working: the core treats it safely)."""
        errors = ([] if self.zones else ["zones: at least one zone"]) + self.window.form_errors()
        errors += [f"zones.{z.key}.area_m2: must be above 0 m²" for z in self.zones if z.area_m2 <= 0]
        errors += [f"zones.{z.key}.weight: must be above 0" for z in self.zones if z.weight <= 0]
        return errors + [f"zones.{z.key}.estimate_lpm: must be above 0 L/min" for z in self.zones
                         if z.estimate_lpm is not None and z.estimate_lpm <= 0]

    def with_zone(self, key: str, **changes) -> "Settings":
        """A copy with one zone changed (tests, options)."""
        zones = tuple(dataclasses.replace(z, **changes) if z.key == key else z for z in self.zones)
        return dataclasses.replace(self, zones=zones)
