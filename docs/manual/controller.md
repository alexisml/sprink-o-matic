# Your controller's limits

Sprink-O-Matic never changes your irrigation controller. It reads it, and works inside the limits the controller enforces. This page explains how each one plays in. In this release nothing opens a valve, so all of this is about what a dry run shows, and what Live will do once it exists.

## The per-run limit

Most controllers cap how long a single run may last. Give that limit to Sprink-O-Matic as a **number entity, in minutes** (the "Controller's run limit" field of [the Inputs step](setup.md#step-2-inputs)).

- **Each pass is at most the limit minus one minute** ([F-030](../features/passes-and-safety.md#f-030-passes)). With a 15-minute limit, passes are at most 14 minutes.
- A zone that needs more than one pass gets several, each followed by the soak pause ([F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass)).
- **When the limit has no value** (no entity set, or it is unavailable), the night waits, "controller limit unknown" ([F-040](../features/passes-and-safety.md#f-040-controller-limit-unknown)). With no limit for the whole night, the night ends "the window closed with water still owed".
- **The plan assumes 15 minutes** when the limit is unknown, so it may show passes the night won't run (DESIGN.md X-6).

Blocks of continuous watering are decided, not built ([F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43), [explained here](blocks.md)). With them, a run is bounded by Sprink-O-Matic's own block maximum, and the controller's limit is no longer read or needed. If your controller has a limit of its own, keep it above the block maximum.

Raising the controller's limit gives longer, fewer passes. Lowering it gives shorter, more frequent ones. Nothing needs changing on the Sprink-O-Matic side; it reads the new value at the next step.

## Daily limits

Some controllers also cap the minutes per zone per day, or in total. Sprink-O-Matic doesn't know those numbers. It only knows when one is reached, through the **"Daily limits reached"** binary sensors (you can list several).

- **When any of them turns on, the night stops**: "the controller's daily limit was reached" ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)).
- **In a dry run they never turn on**, because no valve really opens. A dry run can therefore show more minutes in a day than the controller would allow. Compare the last night's minutes per zone (the Last night sensor's `zones` attribute) with your controller's daily limits. A proposal to count them on paper is [F-219](../features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-proposed).
- Many controllers reset their daily count at midnight. The default window starts after midnight, so a whole night falls in one controller day.

## Online and stuck valves

- **"Controller online"**: when it has been off for 5 minutes in a row, the night stops, "the controller is offline". An unknown or unavailable state counts as online, so a missing sensor doesn't stop the night.
- **"A valve didn't close"**: when it turns on, the night stops, "a valve didn't close".

Both are optional. Without them, these stops never happen.

## The controller's own programs, and manual runs

Sprink-O-Matic watches each zone's valve switch:

- **Every run is booked when the valve turns off, whoever opened it** ([F-024](../features/watering.md#f-024-every-real-run-counts)): a program of the controller, a button in its app, or a tap in Home Assistant. The run waters the zone's balance, uses money and draws from the tank, as if Sprink-O-Matic had run it. A day's runs that add up to the zone's minimum dose count as "watered" for the next night's "watered last night" check.
- **If the controller gives a "last run minutes" figure** for the zone, that figure is used when it is within 2 minutes of the time the switch was on. Otherwise the time on is used.
- **While any zone valve is on** that the night didn't open, the night waits, "another watering running" ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)).

**Turn off or empty your controller's own programs** for the zones Sprink-O-Matic will water, once you rely on it. Otherwise both will water. During a dry run you can leave them on, and the dry run waits for them and books what they gave.

## What the dry run can't check

A dry run can't tell whether the controller would really accept a run of the length it chose, or whether a valve would really open. Those checks belong to Live, which this release doesn't offer (see [Not yet](not-yet.md)).
