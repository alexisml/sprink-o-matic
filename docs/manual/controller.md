# Your controller's limits

Sprink-O-Matic never changes your irrigation controller's settings. This page explains how each one plays in. In Live, Sprink-O-Matic switches each zone's valve on and off and, when you give one, sets the zone's run-time number before each pass ([In Live](#in-live)); nothing else.

## The per-run limit

Most controllers cap how long a single run may last. Sprink-O-Matic doesn't need that limit: **each pass is at most its own run maximum**, the setting `waits.block_max_min` ([setup](setup.md#waits-when-the-night-waits), [F-030](../features/passes-and-safety.md#f-030-passes)). A new install starts at 15 minutes.

- **Keep the controller's limit at least a minute above the run maximum,** or the controller may close a valve before the pass ends. With a 14-minute run maximum, a 15-minute controller limit is enough.
- **Give the limit as a number entity, if your controller has one** (the "Controller's run limit" field of [the Inputs step](setup.md#step-2-inputs)). It is information only: when it would cut a pass short, an alert says so. Unset or unavailable, it changes nothing.
- A zone that needs more than one pass gets several, in several blocks. Zones share blocks: the next zone follows after a short gap, and the soak pause comes after the block ([Blocks of watering](blocks.md)).
- **Updating from 2026.12.0:** passes used to be the controller's limit less a minute. On update, the run maximum is set once to that, kept between `run_min` (at least 1) and 120 minutes, so your passes keep their length. Sprink-O-Matic waits up to 15 minutes after start-up for the limit to report a value that gives at least `run_min` (and at least 1 minute) (a controller often reads 0, or nothing, until the device connects). If none comes, the run maximum is 15 (or `run_min`, if that is longer); a limit of 121 minutes or more gives 120. Meanwhile a night uses 15, and the alert about the controller's limit stays off. Saving the Configure form during that wait doesn't end it; typing a `block_max_min` there does, with your value. You can change it in the settings afterwards; emptying it there goes back to the default.

The same maximum bounds a whole block of continuous watering, by one zone or several ([explained here](blocks.md)).

A longer run maximum gives longer, fewer passes; a shorter one gives shorter, more frequent ones. Change `waits.block_max_min`, and the controller's limit with it if needed.

## Daily limits

Some controllers also cap the minutes per zone per day, or in total. Sprink-O-Matic doesn't know those numbers. It only knows when one is reached, through the **"Daily limits reached"** binary sensors (you can list several).

- **When any of them turns on, the night stops**: "the controller's daily limit was reached" ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)).
- **In a dry run they never turn on**, because no valve really opens. A dry run can therefore show more minutes in a day than the controller would allow. Compare the last night's minutes per zone (the Last night sensor's `zones` attribute) with your controller's daily limits. Counting them on paper was dropped ([F-219](../features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan)): the controller's limits are out of the integration's scope. Set the integration's own absolute maximum per night at or below them.
- Many controllers reset their daily count at midnight. The default window starts after midnight, so a whole night falls in one controller day.

## Online and stuck valves

- **When the controller can't be reached,** the night waits and goes on when it is back: "Controller online" off, unknown or unavailable, or "A valve didn't close" or a "Daily limits reached" sensor unknown or unavailable. It waits up to **15 minutes, once a night**. An outage counts once it has lasted 2 minutes: a shorter drop makes the night wait, but isn't its one outage. Not back in time, or gone a second time, the night stops, "the controller couldn't be reached for 15 minutes, or dropped out twice", and the Alert sensor says so.
- **During a pass,** nothing can be done while the controller is away: the pass runs its course, and that outage is the night's one.
- **While the controller can't be reached during a pass, only the controller's own timer can close the valve:** Sprink-O-Matic can't send anything, so its run maximum doesn't hold until the controller is back. Keep the controller's own run limit set for that case.
- **A Home Assistant restart during the night** leaves the controller's entities unknown for a moment. For 5 minutes after a start that isn't an outage: the night waits, and a real outage later is still its one.
- **At the window's end** the night ends as usual, even while the controller is away: the wait never carries it past its window.
- **"A valve didn't close"**: when it turns on, the night stops at once, "a valve didn't close", and the Alert sensor says so.
- A pass running when the night stops for a valve that didn't close or a daily limit is counted in last night's summary, as when you press "End tonight". In Dry run it is booked too; in Live the run is booked when the valve reports closed, as always.
- **A zone's valve switch unknown or unavailable** during a night counts as the controller not being reachable: the night waits, and stops after 15 minutes. The alert names what couldn't be read.

All are optional. Without one, it counts as fine: no wait, no stop.

## The controller's own programs, and manual runs

Sprink-O-Matic watches each zone's valve switch:

- **Every run is booked when the valve turns off, whoever opened it** ([F-024](../features/watering.md#f-024-every-real-run-counts)): a program of the controller, a button in its app, or a tap in Home Assistant. The run waters the zone's balance, uses money and draws from the tank, as if Sprink-O-Matic had run it. A day's runs that add up to the zone's minimum dose count as "watered" for the next night's "watered last night" check.
- **If the controller gives a "last run minutes" figure** for the zone, that figure is used when it is within 2 minutes of the time the switch was on. Otherwise the time on is used.
- **While any zone valve is on** that the night didn't open, the night waits, "another watering running" ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)).

**Turn off or empty your controller's own programs** for the zones Sprink-O-Matic will water, once you rely on it. Otherwise both will water. During a dry run you can leave them on, and the dry run waits for them and books what they gave.

## What the dry run can't check

A dry run can't tell whether the controller would really accept a run of the length it chose, or whether a valve would really open. Those checks belong to [Live](#in-live).

## In Live

([F-210](../features/planned-night.md#f-210-actuator), [F-211](../features/planned-night.md#f-211-another-valve-opens-during-our-pass), DESIGN.md D-53 and D-54).

- **Opening a pass:** when the zone has a **run time** number (the zone page's optional "Run time" field: the controller's own run time for that zone, in minutes), it is set to the pass's minutes rounded up; then the zone's valve switch is turned on. The controller's own timer then closes the valve, as when you start a run by hand. The number must be in minutes (`min`) or have no unit: the zone's page refuses another unit, and a valve whose number has changed to another unit since is not opened.
- **Without a run-time number,** the night switches the valve off itself at the pass's end. Keep the controller's own run limit set anyway: it is what closes a valve while Home Assistant can't reach the controller. In Live, each zone without one raises a repair ("no run-time number"), until you set one or leave Live.
- **The valve must report open** within 2 minutes, or the night stops, "the valve didn't open", switches it off in case it opens late, and opens nothing more.
- **The valve must report closed.** With a run-time number, 2 minutes past the pass's end the night switches it off; without one, at the pass's end. Still on, it is switched off again **every 30 seconds for 2 minutes**; still on after that, the night stops, "the valve did not report closed", opens nothing more and raises the alert.
- **Another valve opening** during one of our passes stops the night: ours is switched off, theirs is left alone. In the short gap between two zones of a block it stops the night too; nothing of ours is open then. Before a block and between blocks, the night waits for it as it always does.
- **A Home Assistant restart in Live** sends the safety message, when one is set ([Events](events.md)); a pass left running is tended when it comes back: its valve's report is read and the steps above go on. A reload or an options save is not a restart: the night goes on, and nothing is sent.
- **Leaving Live during a pass** (to Dry run or Off) ends the night first: the valve is switched off, while still in Live.
- **A valve Sprink-O-Matic switched on is its own until it has closed.** Whatever stopped the night (a fault, the controller unreachable, a valve that opened after the night gave up on it, a mode change), a valve of ours that reports on with no pass of ours running is switched off, in any mode, every 30 seconds for 2 minutes; still on after that, the alert says so and the safety message is sent. A valve that can't be read (the controller unreachable) is left alone until it can: if it then reports on, the same steps start again.
- **When it stops being ours,** and is never switched off by us again:
  - once it has been on and has then stayed off for a minute (**not in 2026.12.4 yet**, which lets go at the first off). A report that goes off for a moment and on again changes nothing: it is still our run. So if you turn a valve on by hand within a minute of our run's end, it is taken for ours and switched off, and the logbook says why. Turning it on again right away only starts the minute over: leave it off for a full minute first;
  - if it never reported on (our switch-on didn't take): when its pass could have ended, that is 2 minutes to open + the pass's minutes + 2 minutes, or at the window's end if that comes first. With the default 15-minute block maximum that hold is up to 19 minutes; at most the block maximum + 4. **During the hold, the valve turning on is taken as a late opening, also when you turn it on by hand,** and it is switched off: the logbook says so and until when, and the event `valve_switched_off` fires ([Events](events.md)). After it, the valve is yours: turn it on by hand in any mode and Sprink-O-Matic leaves it alone.
  - **A late opening is still paid as ours** (**not in 2026.12.4 yet**): when a valve we switched on, and never saw on, turns on after that hold, its run counts as Sprink-O-Matic's in the budget, up to the controller's run limit plus 15 minutes after we asked. The logbook says so, and the valve isn't switched off. Your own hand on that valve in that time is counted the same way.
  - It is the valve we switched on that is watched and switched off, even if the zone has since been given another valve or removed. While it reads on, neither can be done (**not in 2026.12.4 yet**).
- **Two cases that remain** (**not in 2026.12.4 yet**):
  - A valve that reads off for about 2 minutes or more during our pass, and then turns on again by itself, is left on. By then the night has taken the pass as closed and moved on, so the valve is nobody's: the night stops ("another valve opened") and doesn't switch it off. Only the controller's own run limit ends it.
  - A valve that is stuck on and also flickers (off for a moment, on again) is switched off anew at each flicker, every 30 seconds for 2 minutes, for as long as it goes on. The logbook and the event say it once for each reason, not each time.
- **Disabling or deleting the integration** switches off any valve of ours that hasn't closed yet, once. A reload or an options save doesn't: the night goes on.
- **What can't be guaranteed:** while Home Assistant is stopped, restarting or hung, nothing in it can switch a valve off. The controller's own timer (with a run-time number) or its own run limit is then the only thing that closes a valve. Set both on the controller.
- **Each pass is booked as our own** ("auto") when its valve reports closed, like any run; a run someone else starts is booked as "manual". **Not in 2026.12.4 yet:** during a night, theirs also comes off what the zone is still owed ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)).
- **A "manual" run is watering done, and costs irrigation nothing** (**not in 2026.12.4 yet**, which counts its cost): it lowers the zone's dryness, at any hour, and counts towards neither the night's limit nor the budget. That goes for the controller's own programs too.
- **A run someone else starts, over a Home Assistant restart,** is counted only from the restart on; one that ends while Home Assistant is down isn't counted. The night doesn't know of the rest, so the zone can get more than its maximum dose that night. **Cut** ends the night if that is too much. A reload of the integration counts the whole run, unless it ends in the moment the integration is setting up again.
- **Another valve on for less than a minute** during our pass can go unnoticed: the check is once a minute.
