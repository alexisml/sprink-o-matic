# Your controller's limits

Sprink-O-Matic never changes your irrigation controller. It reads it, and works inside the limits the controller enforces. This page explains how each one plays in. In this release nothing opens a valve, so all of this is about what a dry run shows, and what Live will do once it exists.

## The per-run limit

**Not in 2026.12.0 yet:** In 2026.12.0, each pass is at most the controller's run limit less a minute, and without that limit the night waits all night ("controller limit unknown").

Most controllers cap how long a single run may last. Sprink-O-Matic doesn't need that limit: **each pass is at most its own run maximum**, the setting `waits.block_max_min` ([setup](setup.md#waits-when-the-night-waits), [F-030](../features/passes-and-safety.md#f-030-passes)). A new install starts at 15 minutes.

- **Keep the controller's limit at least a minute above the run maximum,** or the controller may close a valve before the pass ends. With a 14-minute run maximum, a 15-minute controller limit is enough.
- **Give the limit as a number entity, if your controller has one** (the "Controller's run limit" field of [the Inputs step](setup.md#step-2-inputs)). It is information only: when it would cut a pass short, an alert says so. Unset or unavailable, it changes nothing.
- A zone that needs more than one pass gets several, each followed by the soak pause ([F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass)). **Not in 2026.12.0 yet:** zones share blocks: the next zone follows after a short gap, and the soak comes after the block ([Blocks of watering](blocks.md)).
- **Updating from an earlier version:** passes used to be the controller's limit less a minute. On update, the run maximum is set once to that, kept between `run_min` (at least 1) and 120 minutes, so your passes keep their length. Sprink-O-Matic waits up to 15 minutes after start-up for the limit to report a value that gives at least `run_min` (and at least 1 minute) (a controller often reads 0, or nothing, until the device connects). If none comes, the run maximum is 15 (or `run_min`, if that is longer); a limit of 121 minutes or more gives 120. Meanwhile a night uses 15, and the alert about the controller's limit stays off. Saving the Configure form during that wait doesn't end it; typing a `block_max_min` there does, with your value. You can change it in the settings afterwards; emptying it there goes back to the default.

Blocks of continuous watering are decided, not built ([F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43), [explained here](blocks.md)). With them, the same run maximum bounds a whole block.

A longer run maximum gives longer, fewer passes; a shorter one gives shorter, more frequent ones. Change `waits.block_max_min`, and the controller's limit with it if needed.

## Daily limits

Some controllers also cap the minutes per zone per day, or in total. Sprink-O-Matic doesn't know those numbers. It only knows when one is reached, through the **"Daily limits reached"** binary sensors (you can list several).

- **When any of them turns on, the night stops**: "the controller's daily limit was reached" ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)).
- **In a dry run they never turn on**, because no valve really opens. A dry run can therefore show more minutes in a day than the controller would allow. Compare the last night's minutes per zone (the Last night sensor's `zones` attribute) with your controller's daily limits. A proposal to count them on paper is [F-219](../features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-proposed).
- Many controllers reset their daily count at midnight. The default window starts after midnight, so a whole night falls in one controller day.

## Online and stuck valves

**Not in 2026.12.0 yet:** in 2026.12.0, "Controller online" off for 5 minutes in a row stops the night, "the controller is offline", and an unknown or unavailable state of any of these counts as fine. There is no alert.

- **When the controller can't be reached,** the night waits and goes on when it is back: "Controller online" off, unknown or unavailable, or "A valve didn't close" or a "Daily limits reached" sensor unknown or unavailable. It waits up to **15 minutes, once a night**. An outage counts once it has lasted 2 minutes: a shorter drop makes the night wait, but isn't its one outage. Not back in time, or gone a second time, the night stops, "the controller couldn't be reached for 15 minutes, or dropped out twice", and the Alert sensor says so.
- **During a pass,** nothing can be done while the controller is away: the pass runs its course, and that outage is the night's one.
- **Not in 2026.12.0 yet:** **while the controller can't be reached during a pass, only the controller's own timer can close the valve:** Sprink-O-Matic can't send anything, so its run maximum doesn't hold until the controller is back. Keep the controller's own run limit set for that case.
- **A Home Assistant restart during the night** leaves the controller's entities unknown for a moment. For 5 minutes after a start that isn't an outage: the night waits, and a real outage later is still its one.
- **At the window's end** the night ends as usual, even while the controller is away: the wait never carries it past its window.
- **"A valve didn't close"**: when it turns on, the night stops at once, "a valve didn't close", and the Alert sensor says so.
- **Not in 2026.12.0 yet:** a pass running when the night stops for a valve that didn't close or a daily limit is counted in last night's summary, as when you press "End tonight". In Dry run it is booked too; in Live the run is booked when the valve reports closed, as always. In 2026.12.0 a dry-run pass stopped this way is left out.
- **Not in 2026.12.0 yet:** **a zone's valve switch unknown or unavailable** during a night counts as the controller not being reachable: the night waits, and stops after 15 minutes. The alert names what couldn't be read.

All are optional. Without one, it counts as fine: no wait, no stop.

## The controller's own programs, and manual runs

Sprink-O-Matic watches each zone's valve switch:

- **Every run is booked when the valve turns off, whoever opened it** ([F-024](../features/watering.md#f-024-every-real-run-counts)): a program of the controller, a button in its app, or a tap in Home Assistant. The run waters the zone's balance, uses money and draws from the tank, as if Sprink-O-Matic had run it. A day's runs that add up to the zone's minimum dose count as "watered" for the next night's "watered last night" check.
- **If the controller gives a "last run minutes" figure** for the zone, that figure is used when it is within 2 minutes of the time the switch was on. Otherwise the time on is used.
- **While any zone valve is on** that the night didn't open, the night waits, "another watering running" ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)).

**Turn off or empty your controller's own programs** for the zones Sprink-O-Matic will water, once you rely on it. Otherwise both will water. During a dry run you can leave them on, and the dry run waits for them and books what they gave.

## What the dry run can't check

A dry run can't tell whether the controller would really accept a run of the length it chose, or whether a valve would really open. Those checks belong to Live, which this release doesn't offer (see [Not yet](not-yet.md)).
