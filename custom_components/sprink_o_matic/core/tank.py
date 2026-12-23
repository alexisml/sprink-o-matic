"""The tank's count (F-070, F-227): only with a tank (`supply.type: tank`); an unlimited supply has none.

The count is set, each minute, by the best way that works (`minute`), the level sensor first, then the fill
flow sensor, then the fixed rate; a stale or untrusted one hands over to the next, which carries on from the
last good figure (`calculated`). A real reading always beats the assumed refill. So with a sensor set and none
counting, the count holds, less the runs, until the sensor failed (`sensor_watch`): only then does the fixed rate
count the tank as if there were no sensor, and that is told, as the tank's fallback mode, exactly as long as it lasts.
It holds on with no rate to go on by, or when the level last read low (`last_low`):
- a level sensor (`read_level`): each new report sets the count; booked runs still come off between
  reports. Not trusted once zones ran LEVEL_FROZEN_RUN_MIN minutes, its next report was due and it didn't move,
  until a report says something else;
- a fill flow sensor (`read_fill`): while it reads at or over the refill rate the tank is filling and its
  litres are added (F-073's refill watch); a refill that flowed and then stopped, the sensor still
  available, is full;
- the fixed rate (`assume_fill`): the float opens once its band is gone (none set: as soon as water is drawn)
  and the tank fills at `fill_lpm` until full.
Also full by the 'Tank full' button; minus every booked run (minutes x flow). 'available' leaves the reserve
and the house's assumed draw since the count was last known (full, or a level report). Never known = empty.

A cycle runs from one 'full' to the next. Closing it compares the refill
with what was booked: with a supply meter before the tank (F-073) that gives a flow for water.learn (only on
clean cycles) and the 'far more water than booked' watchdog. `close_cycle` returns the
cycle's figures together with the fresh tank, so the figures can't be read
after they were cleared.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum
from dataclasses import dataclass, field

from .model import TankSettings
from .water import MIN_FLOW_LPM, MIN_RUN_MINUTES

HOUSE_MAX_SHARE = 0.25
SUSPICIOUS_MIN_L = 300.0
REFILL_SHARE = 0.5         # a supply meter's refills bring at least this share of what was booked out ...
REFUSED_MAX = 3            # ... but after this many nights of refused ones, the next fills the tank all the same
SENSOR_WARN_MIN = 15       # a sensor's failure that lasts this long is told (a restart's gap isn't news)
LEAST_SEEN_SHARE = 0.05    # of the capacity: the least drop a silence is judged by, however small the float band
UNKNOWN_BAND_SHARE = 0.15  # ... and the drop a failure is judged by with an empty band: the float's own isn't known
UNKNOWN_STEP_SHARE = 0.1   # of the capacity: the step of a level that never changed yet
UNKNOWN_EVERY_MIN = 360.0  # a sensor heard only once is taken to report this seldom: its age limit
HEARD_KEPT = 20            # a sensor's last reports its habits are learnt from
LEVEL_FROZEN_RUN_MIN = 10.0    # zones ran this long and the level didn't move: not trusted (Q-55)


class Source(enum.StrEnum):
    """What set the count this minute (F-227)."""

    LEVEL = "level"
    FLOW = "flow"
    RATE = "rate"
    NONE = "none"          # no way works: the count only changes by booked runs and the 'Tank full' button


class CycleCheck(enum.StrEnum):
    OK = "ok"
    NO_ZONE_RAN = "no_zone_ran"
    SEVERAL_ZONES_RAN = "several_zones_ran"
    TOO_SHORT = "too_short"
    HOUSE_SHARE_TOO_BIG = "house_share_too_big"
    BELOW_MIN_FLOW = "below_min_flow"
    ABOVE_PUMP_MAX = "above_pump_max"
    IN_PIECES = "in_pieces"          # several refills, the first of them too small to tell from the house's use
    VALVE_OPEN = "valve_open"        # a zone ran as the refill before it, or its own, ended: part of a run is missing


@dataclass(frozen=True)
class Heard:
    """How a sensor reports, learnt from its last reports (HEARD_KEPT), so that its silence can be judged: one may
    report each change, another every hour, another only in big steps."""
    value: float | None = None
    at: dt.datetime | None = None
    gaps: tuple[float, ...] = ()        # minutes between one report and the next
    steps: tuple[float, ...] = ()       # how much each change changed

    @property
    def every_min(self) -> float:
        """How often it reports when it has something to say: its shortest gaps, less the odd one (a reconnection)."""
        return sorted(self.gaps)[len(self.gaps) // 10] if self.gaps else UNKNOWN_EVERY_MIN


def hear(h: Heard, value: float, at: dt.datetime) -> Heard:
    """`h` with one more report; the same report again changes nothing."""
    if h.at is None or at <= h.at:
        return h if h.at else Heard(value, at)
    return Heard(value, at, (*h.gaps, (at - h.at).total_seconds() / 60)[-HEARD_KEPT:],
                 (*h.steps, abs(value - h.value))[-HEARD_KEPT:] if value != h.value else h.steps)


@dataclass(frozen=True)
class Silence:
    """The tank's sensors while none counts (`sensor_watch`): since when each thing holds; None: it doesn't."""
    since: dt.datetime | None = None     # a sensor is set and none counts
    down: dt.datetime | None = None      # every sensor set is unavailable
    low: dt.datetime | None = None       # none counts, and the held count is at its reserve: the watering stopped
    owed: dt.datetime | None = None      # the float must have opened, and no sensor showed it (`unanswered`)
    told: dt.datetime | None = None      # it is a failure, not a sensor with nothing to report: since when


@dataclass(frozen=True)
class Ignored:
    """The level sensor that Tank full contradicted (`pressed`): the owner's word wins, and it counts nothing."""
    since: dt.datetime                   # the press
    read_l: float                        # what it read then
    until: dt.datetime                   # its next report was due by then: one that agrees ends this
    slack_l: float                       # how far it may read from the count and agree (`slack_l`), as known then
    again: bool = False                  # it moved since, and agrees with the count now


@dataclass(frozen=True)
class Tank:
    estimate_l: float = 0.0
    full_at: dt.datetime | None = None
    cycle_minutes: dict[str, float] = field(default_factory=dict)
    cycle_booked_l: float = 0.0
    cycle_inflow_l: float = 0.0
    filling: bool = False            # a refill is under way: from the fill flow sensor, or assumed
    known_at: dt.datetime | None = None  # the count was last known: full, or a level report (None: see full_at)
    source: Source = Source.NONE     # what sets the count now
    calculated: bool = False         # a better way is set but stale or untrusted: carrying on without it
    fill_lpm: float | None = None    # the fill flow sensor's reading while it fills
    level_seen: float | None = None  # the level sensor's last reading, litres
    level_at: dt.datetime | None = None  # ... and when it was reported
    level_moved_at: dt.datetime | None = None  # when its reading last changed
    ran_min: float = 0.0             # minutes zones ran since the level last moved
    level_frozen: bool = False       # the level didn't move while zones ran, or none is read: not trusted
    level_any: bool = False          # ... until its next report, whatever it says: it was out, or a night began
    watch: RefillWatch = field(default_factory=lambda: RefillWatch())
    cut: bool = False                # a valve was open as this cycle began: it has part of a run
    cycle: Cycle | None = None       # the last cycle a refill closed
    overdue: bool = False            # a supply meter's refill was refused since: it may have been full
    refused: int = 0                 # nights in a row it wasn't counted full when it should have been (REFUSED_MAX)
    refused_tonight: bool = False    # ... and this night is counted
    drawn_l: float = 0.0             # booked since a sensor last showed that it works (`listen`)
    answered_at: dt.datetime | None = None  # ... and when it did
    level_heard: Heard = field(default_factory=Heard)
    fill_heard: Heard = field(default_factory=Heard)
    silence: Silence = field(default_factory=Silence)
    ignored: Ignored | None = None   # the level sensor isn't used until the tank's settings are saved


def known(t: Tank) -> dt.datetime | None:
    """When the count was last known: a level report or full."""
    return t.known_at or t.full_at


def house_draw_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    if not s.house_on_tank or known(t) is None:
        return 0.0
    return s.house_lph * max((now - known(t)).total_seconds(), 0.0) / 3600


def available_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """What a watering may use now."""
    if known(t) is None:
        return 0.0
    keep = (s.reserve_l if s.house_on_tank else 0.0) + house_draw_l(t, now, s)
    return max(t.estimate_l - keep, 0.0)


def book(t: Tank, zone: str, minutes: float, litres: float | None, end: dt.datetime | None = None) -> Tank:
    """A run of `minutes` that ended at `end` (None: counted whole). With a level sensor, only the part of the
    run after the level last moved comes off the count (a report that moved already saw the rest; one that
    didn't move saw none of it), and only those minutes count towards its freeze test."""
    used = litres or 0.0
    mins = dict(t.cycle_minutes)
    mins[zone] = mins.get(zone, 0.0) + minutes

    def after(since: dt.datetime | None) -> float:
        if end is None or since is None:
            return minutes
        return min(max((end - since).total_seconds() / 60, 0.0), minutes)

    unseen = after(t.level_moved_at)
    off = used * unseen / minutes if minutes > 0 else used
    unanswered = used * after(t.answered_at) / minutes if minutes > 0 else used
    return dataclasses.replace(t, estimate_l=max(t.estimate_l - off, 0.0), cycle_minutes=mins,
                               cycle_booked_l=t.cycle_booked_l + used, ran_min=t.ran_min + unseen,
                               drawn_l=t.drawn_l + unanswered)


def inflow(t: Tank, litres: float, s: TankSettings) -> Tank:
    return dataclasses.replace(t, estimate_l=min(t.estimate_l + litres, s.capacity_l),
                               cycle_inflow_l=t.cycle_inflow_l + litres)


def level_l(t: Tank, now: dt.datetime, s: TankSettings) -> float:
    """The reckoned water in the tank, house draw included."""
    return max(t.estimate_l - house_draw_l(t, now, s), 0.0)


LEAST_DRAWN_L = 1.0         # with a band of 0: what counts as drawn, or a full tank would be set full every minute


def assume_fill(t: Tank, now: dt.datetime, minutes: float, s: TankSettings) -> Tank:
    """`minutes` more of the float's assumed behaviour (nothing measures the refill). No band is a band of 0: the
    float opens as soon as water is drawn. The one place that says so: Live, a night on paper and the replays
    all refill here."""
    if not s.fill_lpm or known(t) is None:
        return t
    filling = t.filling or s.capacity_l - level_l(t, now, s) >= max(s.float_band_l or 0.0, LEAST_DRAWN_L)
    if not filling:
        return t
    litres = s.fill_lpm * minutes
    if level_l(t, now, s) + litres >= s.capacity_l:
        return full(t, now, s)
    return dataclasses.replace(t, estimate_l=t.estimate_l + litres, cycle_inflow_l=t.cycle_inflow_l + litres,
                               filling=True)


def full(t: Tank, now: dt.datetime, s: TankSettings) -> Tank:
    """Known full now; a new cycle starts. The sensors' own memory (the level's, the refill watch) stays."""
    return dataclasses.replace(Tank(estimate_l=s.capacity_l, full_at=now, known_at=now), source=t.source,
                               calculated=t.calculated, level_seen=t.level_seen, level_at=t.level_at,
                               level_moved_at=t.level_moved_at,
                               ran_min=t.ran_min, level_frozen=t.level_frozen, watch=t.watch, cycle=t.cycle,
                               refused=t.refused, refused_tonight=t.refused_tonight, drawn_l=t.drawn_l,
                               answered_at=t.answered_at, level_heard=t.level_heard, fill_heard=t.fill_heard,
                               level_any=t.level_any, silence=t.silence, ignored=t.ignored)


# ---- the sensors (F-227) -----------------------------------------------------------------------

def answered(t: Tank, at: dt.datetime) -> Tank:
    """A sensor showed at `at` that it works: it answers for all that was drawn until then."""
    return dataclasses.replace(t, drawn_l=0.0, answered_at=at)


def least_drop_l(s: TankSettings) -> float:
    """The drop a silence is judged by: the float band, or LEAST_SEEN_SHARE of the tank when that is more, as the real
    float may need more than the band set."""
    return max(s.float_band_l or 0.0, LEAST_SEEN_SHARE * s.capacity_l)


def owed_drop_l(s: TankSettings) -> float:
    """The drop after which the float must have opened. An empty band counts as 0, but it isn't a measure of the
    float: UNKNOWN_BAND_SHARE of the tank then, or a healthy sensor would be called failed before its float opened."""
    return max(least_drop_l(s), UNKNOWN_BAND_SHARE * s.capacity_l if s.float_band_l is None else 0.0)


def step_l(level: Heard, s: TankSettings) -> float:
    """The least change of the level it shows."""
    return min(level.steps, default=UNKNOWN_STEP_SHARE * s.capacity_l)


def catches_refills(h: Heard, s: TankSettings, step: float = 0.0) -> bool:
    """It reports so often, a level in steps (`step`) so small, that no refill can come and go between two reports."""
    return h.every_min * (s.fill_lpm or s.refill_lpm) <= least_drop_l(s) - step


def wait_min(h: Heard) -> float:
    """How long its next report may take, at the most."""
    return min(h.every_min + SENSOR_WARN_MIN, UNKNOWN_EVERY_MIN)


def overdue(h: Heard, now: dt.datetime) -> bool:
    return h.at is not None and now - h.at >= dt.timedelta(minutes=wait_min(h))


def listen(t: Tank, now: dt.datetime, s: TankSettings, *, level: tuple[float, dt.datetime] | None,
           fill: tuple[float, dt.datetime] | None) -> Tank:
    """What the sensors' new reports say, whether or not the count goes by them: a level not trusted tonight still
    shows the refills. A level that changed, or water coming in, answers for all that was drawn; so does any report
    of a sensor that may miss a refill between two."""
    if level is not None and level[1] != t.level_heard.at:
        was, h = t.level_heard.value, hear(t.level_heard, *level)
        t = dataclasses.replace(t, level_heard=h)
        if h.value != was or not catches_refills(h, s, step_l(h, s)):
            t = answered(t, h.at)
    if fill is not None:
        new, h = fill[1] != t.fill_heard.at, hear(t.fill_heard, *fill)
        t = dataclasses.replace(t, fill_heard=h)
        if h.value > 0 or new and not catches_refills(h, s):
            t = answered(t, now)
    return t


def low_l(level: Heard, s: TankSettings) -> float:
    """At or under this the tank must be filling: twice the drop that opens the float, or that the level can show."""
    return s.capacity_l - max(owed_drop_l(s), step_l(level, s)) / REFILL_SHARE


def level_heard(t: Tank) -> Heard:
    """What the level sensor said; nothing while it is ignored."""
    return Heard() if t.ignored else t.level_heard


def last_low(t: Tank, s: TankSettings) -> bool:
    """The level's last report, with the tank not known full since, was that low, or near the reserve. The rate must
    not count that tank: what is known of it is that it wasn't filling."""
    h = level_heard(t)
    if h.at is None or t.full_at is not None and t.full_at > h.at:
        return False
    keep = s.reserve_l if s.house_on_tank else 0.0
    return h.value <= max(low_l(h, s), keep + least_drop_l(s))


def slack_l(t: Tank, s: TankSettings) -> float:
    """How far a level may read from the count and still agree with it: the drop a sensor is judged by, and its step."""
    return owed_drop_l(s) + step_l(t.level_heard, s)


def pressed(t: Tank, now: dt.datetime, s: TankSettings, *, level: tuple[float, dt.datetime] | None = None,
            fill_set: bool = False) -> Tank:
    """Tank full pressed: counted full. The one place where a reading yields: a `level` that still reads far less is
    ignored from now on, as if it weren't set. Not one that is silent (none read, or its next report overdue while it
    counts nothing): that one counts again with its next report."""
    t = full(t, now, s)
    silent = level is None or held(t) and overdue(t.level_heard, now)
    if t.ignored or silent or s.capacity_l - level[0] <= slack_l(t, s):
        return t
    due = now + dt.timedelta(minutes=wait_min(t.level_heard))
    source = Source.FLOW if fill_set else Source.RATE if s.fill_lpm else Source.NONE
    return dataclasses.replace(t, ignored=Ignored(now, level[0], due, slack_l(t, s)), silence=Silence(), source=source,
                               calculated=False)


def heed(t: Tank) -> Tank:
    """An ignored level sensor is used again, its report of now too."""
    return dataclasses.replace(t, ignored=None, level_at=None, level_any=True, level_frozen=False, ran_min=0.0,
                               drawn_l=0.0, silence=Silence()) if t.ignored else t


def ignore(t: Tank, now: dt.datetime, s: TankSettings, level: tuple[float, dt.datetime] | None) -> Tank:
    """A minute of the ignored level sensor: its reports only tell whether it works again. One due when Tank full was
    pressed (`Ignored.until`) that agrees was merely late to say so: it is heeded."""
    ig = t.ignored
    if level is None:
        return dataclasses.replace(t, ignored=dataclasses.replace(ig, again=False))
    t = dataclasses.replace(t, level_heard=hear(t.level_heard, *level))
    if level[1] <= ig.since:
        return t
    again = abs(level[0] - ig.read_l) > ig.slack_l and abs(level[0] - level_l(t, now, s)) <= ig.slack_l
    return heed(t) if again and level[1] <= ig.until else \
        dataclasses.replace(t, ignored=dataclasses.replace(ig, again=again))


def read_level(t: Tank, litres: float, reported_at: dt.datetime, now: dt.datetime, s: TankSettings) -> Tank:
    """A fresh level reading, in litres. A new report sets the count (the house's draw counts from it); the
    same report again changes nothing, so the runs booked since still come off. When zones ran
    LEVEL_FROZEN_RUN_MIN minutes and the level didn't move though its next report was due, by its own habits, it is
    frozen: not trusted until a new report says something else. The same value is believed too from one that was out
    (`level_any`), and from one that reports so seldom that the tank may have filled up again in between."""
    ran = t.ran_min >= LEVEL_FROZEN_RUN_MIN
    if reported_at == t.level_at:
        due = now - reported_at >= dt.timedelta(minutes=t.level_heard.every_min)
        if t.level_frozen or ran and due:
            return dataclasses.replace(t, level_frozen=True)
        return dataclasses.replace(t, source=Source.LEVEL, calculated=False)
    refilled = not catches_refills(t.level_heard, s) and litres > low_l(t.level_heard, s)
    moved = t.level_seen is None or litres != t.level_seen or t.level_any or ran and refilled
    if not moved and (ran or t.level_frozen):
        return dataclasses.replace(t, level_frozen=True, level_at=reported_at)
    return dataclasses.replace(t, ran_min=0.0 if moved else t.ran_min, source=Source.LEVEL, calculated=False,
                               level_moved_at=reported_at if moved else t.level_moved_at,
                               level_frozen=False, level_any=False,
                               estimate_l=min(max(litres, 0.0), s.capacity_l), known_at=reported_at,
                               level_seen=litres, level_at=reported_at, refused=0, overdue=False)


def read_fill(t: Tank, lpm: float, now: dt.datetime, s: TankSettings, *, count: bool = True,
              shared: bool = False, running: bool = False) -> Tank:
    """A minute of the fill flow sensor, in L/min (F-073's refill watch): a refill starts once it reads at or
    over the refill rate for `refill_min_minutes` minutes (their litres count) and ends at the first minute
    under it; the tank is then full, and its cycle closed (`running`: with a valve open). With `count` false (a
    level sensor counts) it only says whether it is filling.

    `shared`: the flow is a supply meter's, which sees the house too. While the refills since the tank was last
    full add up to less than REFILL_SHARE of what was booked out, each is refused, as the house's own use: its
    litres are taken back. But a zone's estimate over twice its real flow makes every real refill look small, and
    a tank never counted full again would stop the watering: after REFUSED_MAX nights in a row the figures aren't
    believed, and a refill fills the tank until one brings enough again. A night counts once, however many it
    refused, and the last one's are all refused: the tank may really not be filling, and the warning must be up
    for a day before the count goes on."""
    w, event, refill_l = refill_minute(t.watch, lpm, s)
    if count and event == "start":
        t = inflow(t, sum(w.recent), s)
    elif count and w.active:
        t = inflow(t, lpm, s)
    if count and event == "end":
        small = shared and t.cycle_inflow_l < REFILL_SHARE * t.cycle_booked_l
        trusted = t.refused < REFUSED_MAX or t.refused == REFUSED_MAX and t.refused_tonight
        if small:
            t = dataclasses.replace(t, refused=t.refused + (not t.refused_tonight), refused_tonight=True,
                                    overdue=True)
        elif t.cycle_booked_l:                                       # nothing booked out says nothing
            t = dataclasses.replace(t, refused=0)
        if small and trusted:
            t = dataclasses.replace(t, estimate_l=max(t.estimate_l - refill_l, 0.0))
        else:
            cycle, t = close_cycle(t, now, refill_l, s, running=running)
            t = dataclasses.replace(t, cycle=cycle)
    return dataclasses.replace(t, watch=w, filling=w.active, fill_lpm=lpm if w.active else None,
                               **({"source": Source.FLOW} if count else {}))


def minute(t: Tank, now: dt.datetime, s: TankSettings, *, level: tuple[float, dt.datetime] | None = None,
           fill: float | None = None, fill_at: dt.datetime | None = None, level_set: bool = False,
           fill_set: bool = False, fill_shared: bool = False, running: bool = False, down: bool = False,
           fill_down: bool = False, least_l: float = 0.0) -> Tank:
    """A minute of the tank: its sensors' reports (`listen`), `count_minute`, then what their silence says
    (`sensor_watch`), and once they failed the fixed rate, in the same minute. `fill_at`: when `fill` was reported
    (None: now). An `ignored` level sensor is as one not set; `fill_down`: what `down` then is."""
    if t.ignored:
        t = ignore(t, now, s, level) if level_set else heed(t)
        if t.ignored:
            level, level_set, down = None, False, fill_set and fill_down
    t = listen(t, now, s, level=level, fill=None if fill is None else (fill, fill_at or now))
    t = count_minute(t, now, s, level=level, fill=fill, level_set=level_set, fill_set=fill_set,
                     fill_shared=fill_shared, running=running, down=down)
    t = dataclasses.replace(t, silence=sensor_watch(t, now, s, down=down, least_l=least_l))
    if t.silence.told is None or not s.fill_lpm or last_low(t, s):
        return t
    return dataclasses.replace(assume_fill(t, now, 1, s), source=Source.RATE)


def count_minute(t: Tank, now: dt.datetime, s: TankSettings, *, level: tuple[float, dt.datetime] | None,
                 fill: float | None, level_set: bool, fill_set: bool, fill_shared: bool, running: bool,
                 down: bool = False) -> Tank:
    """A minute of the count: the best way that works sets the count (F-227). `level` is the level sensor's
    fresh reading (litres, when reported) and `fill` the fill flow sensor's (L/min): None when not set, stale
    or unavailable; `level_set` and `fill_set` say whether they are set, so a fallback is marked `calculated`.
    `fill_shared`: see `read_fill`. `running`: a valve is open, or its run isn't booked yet."""
    if level is None and level_set:
        t = dataclasses.replace(t, level_frozen=True, level_any=True)
    elif level is not None:
        t = read_level(t, level[0], level[1], now, s)
        if not t.level_frozen:
            return read_fill(t, fill, now, s, count=False) if fill is not None else \
                dataclasses.replace(t, watch=RefillWatch(), filling=False, fill_lpm=None)
    if fill is not None:
        return dataclasses.replace(read_fill(t, fill, now, s, shared=fill_shared, running=running),
                                   calculated=level_set)
    t = dataclasses.replace(t, watch=RefillWatch(), fill_lpm=None)     # unavailable: no 'full' from it
    if t.source is Source.FLOW:
        t = dataclasses.replace(t, filling=False)
    silent = level_set or fill_set
    if fill_set and not (level_set or fill_shared or down) and s.fill_lpm and t.fill_heard.value == 0 \
            and t.answered_at is not None and t.drawn_l == 0 and (t.full_at is None or t.full_at < t.fill_heard.at):
        # its last word: what was drawn came back, and stopped. Once: the house's draw comes off after it
        t = full(t, now, s)
    if silent or not s.fill_lpm:                       # a sensor set: held, and `minute` goes by the rate once failed
        return dataclasses.replace(t, source=Source.NONE, calculated=silent)
    return dataclasses.replace(assume_fill(t, now, 1, s), source=Source.RATE, calculated=False)


def unanswered(t: Tank, now: dt.datetime, s: TankSettings) -> bool:
    """The tank must have refilled and no sensor showed it, so their silence isn't for want of anything to report.
    With neither a float band nor a fill rate, nothing says when it refills. One of:
    - our own runs since drew it. They are booked by flows that may be twice the real ones, so REFILL_SHARE of them
      must reach `owed_drop_l`. A level whose step is bigger than that may never show it. One that can miss a refill
      between two reports has answered with its last, unless the next is overdue;
    - a level sensor stopped reporting with the tank already down by twice that: whatever we draw, it was filling."""
    if s.float_band_l is None and not s.fill_lpm:
        return False
    level, drop = level_heard(t), owed_drop_l(s)
    heard = [(h, step) for h, step in ((level, step_l(level, s)), (t.fill_heard, 0.0)) if h.at is not None]
    late = all(overdue(h, now) for h, _ in heard)
    drew = t.drawn_l * REFILL_SHARE >= drop and all(step <= least_drop_l(s) for _, step in heard) and (
        late or all(catches_refills(h, s, step) for h, step in heard))
    return drew or late and level.at is not None and level.value <= low_l(level, s)


def sensor_watch(t: Tank, now: dt.datetime, s: TankSettings, *, down: bool, least_l: float) -> Silence:
    """Whether the sensors of `t`, just counted, failed. Silence alone says nothing: one that reports only its
    changes is silent on a full tank that nobody draws from. It failed, once SENSOR_WARN_MIN minutes pass, when
    - it is unavailable (`down`: every sensor set is); or
    - none counts, and the tank must have refilled with no sensor showing it (`unanswered`); or
    - none counts, and the count it left, which nothing refills yet, is at the reserve: under `least_l`, what the
      shortest pass takes, so the watering stopped.
    Once told it stays told until a sensor counts: the tank goes by the rate until then, which clears no evidence."""
    was = t.silence

    def clock(on: bool, since: dt.datetime | None) -> dt.datetime | None:
        return (since or now) if on else None

    def due(since: dt.datetime | None) -> bool:
        return since is not None and now - since >= dt.timedelta(minutes=SENSOR_WARN_MIN)

    silent = clock(held(t), was.since)
    gone = clock(down, was.down)
    low = clock(held(t) and available_l(t, now, s) < max(least_l, LEAST_DRAWN_L), was.low)
    owed = clock(silent is not None and unanswered(t, now, s), was.owed)
    return Silence(silent, gone, low, owed, gone if due(gone) else silent if due(low) or due(owed)
                   else silent and was.told)


def sensed(t: Tank) -> bool:
    """A sensor is set for this tank, whether or not it counts now."""
    return t.calculated or t.source in (Source.LEVEL, Source.FLOW)


def held(t: Tank) -> bool:
    """A sensor is set, none counts, and the fill rate doesn't either: the count only goes down."""
    return t.calculated and t.source is Source.NONE


def new_night(t: Tank, waited: bool = False, empty: bool = False) -> Tank:
    """A night begins: a level frozen last night is trusted again with its next report, whatever it says, and counts
    its run minutes afresh. It counts as a refused one, a refill or not, when the tank still isn't counted full since
    a refused refill, or when the night before `waited` for it and nothing filled it since: it has runs booked, or it
    is still `empty`, down to its reserve by the house's assumed use alone. A tank counted at its reserve waters
    nothing, so if it holds more than that (an estimate or `house_lph` too high) no refill ever comes to be judged.
    It isn't counted full by itself: it may really be empty (the owner's, F-073)."""
    missed = t.overdue or waited and (t.cycle_booked_l > 0 or empty)
    return dataclasses.replace(t, level_any=t.level_frozen, ran_min=0.0, refused=t.refused + missed,
                               refused_tonight=missed)


@dataclass(frozen=True)
class Cycle:
    refill_l: float
    booked_l: float
    house_l: float
    zone: str | None
    flow_lpm: float | None      # the zone's flow if the cycle is clean, for water.learn
    check: CycleCheck
    surplus_l: float            # refill - booked - house
    suspicious: bool            # far more water than booked


def close_cycle(t: Tank, now: dt.datetime, refill_l: float, s: TankSettings, *, running: bool = False
                ) -> tuple[Cycle, Tank]:
    """A refill of `refill_l`, the cycle's last, just ended: the cycle's figures (with the refills refused before
    it, which teach no flow), and the tank, full, with a new cycle. `running`: a
    valve is open, or its run isn't booked yet, so neither this cycle nor the next has the whole of that run."""
    last_l, refill_l = refill_l, max(t.cycle_inflow_l, refill_l)
    house = house_draw_l(t, now, s)
    ran = {z: m for z, m in t.cycle_minutes.items() if m > 0}
    zone = next(iter(ran)) if len(ran) == 1 else None
    flow = (refill_l - house) / ran[zone] if zone else None
    if running or t.cut:
        check = CycleCheck.VALVE_OPEN
    elif refill_l > last_l:
        check = CycleCheck.IN_PIECES
    elif not ran:
        check = CycleCheck.NO_ZONE_RAN
    elif zone is None:
        check = CycleCheck.SEVERAL_ZONES_RAN
    elif ran[zone] < MIN_RUN_MINUTES:
        check = CycleCheck.TOO_SHORT
    elif refill_l <= 0 or house > HOUSE_MAX_SHARE * refill_l:
        check = CycleCheck.HOUSE_SHARE_TOO_BIG
    elif flow < MIN_FLOW_LPM:
        check = CycleCheck.BELOW_MIN_FLOW
    elif flow > s.pump_max_lpm:
        check = CycleCheck.ABOVE_PUMP_MAX
    else:
        check = CycleCheck.OK
    surplus = refill_l - t.cycle_booked_l - house
    cycle = Cycle(refill_l, t.cycle_booked_l, house, zone, flow if check is CycleCheck.OK else None, check,
                  surplus, surplus > max(SUSPICIOUS_MIN_L, t.cycle_booked_l / 2))
    return cycle, dataclasses.replace(full(t, now, s), cut=running)


# ---- refill detection from the mains meter's flow, minute by minute ----------------------

@dataclass(frozen=True)
class RefillWatch:
    recent: tuple[float, ...] = ()   # last minutes' inflow, L/min
    active: bool = False
    litres: float = 0.0              # of the refill in progress


def refill_minute(w: RefillWatch, lpm: float, s: TankSettings) -> tuple[RefillWatch, str | None, float]:
    """Feed one minute of mains flow. Returns (watch, event, litres of a refill that ended).

    A refill starts once `refill_min_minutes` minutes in a row are at or over
    the refill rate (their litres count), and ends at the first minute under it.
    """
    n = s.refill_min_minutes
    recent = (w.recent + (lpm,))[-n:]
    at_rate = lpm >= s.refill_lpm
    if w.active:
        if at_rate:
            return RefillWatch(recent, True, w.litres + lpm), None, 0.0
        return RefillWatch(recent), "end", w.litres
    if len(recent) == n and all(v >= s.refill_lpm for v in recent):
        return RefillWatch(recent, True, sum(recent)), "start", 0.0
    return RefillWatch(recent), None, 0.0
