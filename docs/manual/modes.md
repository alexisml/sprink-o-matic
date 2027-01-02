# Modes, a day and a night

## Modes

The **Mode** select (`select.sprink_o_matic_mode`) is the integration's one master switch. In [the panel](panel.md#the-tabs), an administrator changes it in **Settings** (up to 2026.12.5, with the button at the top right). There **Change** opens the three modes, each with what it does; nothing changes until **Save**, which asks first. It keeps its value across restarts ([F-057](../features/passes-and-safety.md#f-057-mode-across-restarts)).

| Mode | What happens | Feature |
|---|---|---|
| **Off** | The balance, the money and the tank are kept up to date, and every outside valve run is booked. At the window's start, each zone's verdict is written to the logbook, but nothing is owed and the night never runs. The plan says "Off. If it were on: …". New installs start here. | [F-080](../features/modes-and-reporting.md#f-080-off) |
| **Dry run** | The night runs **on paper**, in real time, minute by minute: the same decisions, waits and passes as a real night, written to the logbook as "would open …". No valve opens and nothing is sent (only the weekly reminder of warnings you haven't dismissed is, see [Repairs](messages.md#repairs)). | [F-081](../features/modes-and-reporting.md#f-081-dry-run) |
| **Live** | The night opens and closes the valves itself, through the controller ([Your controller](controller.md#in-live)). Only an administrator can select it, as any change of mode. | [F-082](../features/modes-and-reporting.md#f-082-live) |

In Off and Dry run, nothing starts a watering or sends a watering's message: the only code allowed to do either refuses outside Live ([F-055](../features/passes-and-safety.md#f-055-single-choke-points)). Two things still pass: closing a valve Sprink-O-Matic itself opened, and the weekly reminder of warnings you haven't dismissed. **Updating changes no mode:** an install in Dry run stays in Dry run until an administrator selects Live. One left in Live stays in Live, and may start to water after an update that puts right what held it: see [Update](install.md#update) where the clocks are part of an hour off UTC's. Only an administrator can change the mode at all; a user who isn't one gets "Only an administrator can change the mode." An automation, or a script it starts, may change it: such a call has no user, and administrators are the ones who write automations (D-47). Events on the bus fire in every mode ([Events](events.md)).

### What a dry run does and doesn't count

A dry-run night is meant to show what a real night would do. Some differences follow from the fact that no water flows:

- **Its waterings don't change the deficit, the money or the "watered last night" memory.** They go into the ledger, marked as dry run, and into a copy of the tank kept for that night ([F-072](../features/money-and-tank.md#f-072-dry-runs-own-tank)). So the next night still sees the zone as dry, and may "water" it again. A real night would have skipped it. To see several nights in a row, use [the simulator](simulator.md) (D-60).
- **Your controller's daily limits never trip on paper,** because no valve opens. A dry run can show more minutes in a day than the controller would allow. The integration's own absolute maximum per night does hold on paper (`night.max_l`, [setup](setup.md#budget-the-money-and-the-climate)).
- **Real waterings still count.** A run you start by hand, or one of the controller's own programs, is booked: it changes the deficit and the real tank (not the money: it is not irrigation's to pay), and makes the dry-run night wait while it runs ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)).

### Changing the mode

- **Choose Dry run before the window starts.** A night that began in Off stays a preview for the rest of that night: switching to Dry run afterwards takes effect at the next window.
- **Switching during a dry-run night ends it,** with the reason "the mode changed" ([F-054](../features/passes-and-safety.md#f-054-mode-change-ends-the-night)). That end sends no safety message: nothing was watered.
- **Leaving Live during a night** (to Dry run or Off) ends the night first, while still in Live: the valve of a pass under way is switched off, and the safety message says "Tonight's watering stopped: the mode changed."
- **Every change redoes the plan** at once, as does a change to Budget care or to a zone's switches.

### Budget care

The **Budget care** select (`select.sprink_o_matic_budget_care`, on the device's Configuration list) sets how much of the month's money is kept for the nights left, by the weather it counts on ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care), [F-065](../features/money-and-tank.md#f-065-no-limit)):

| Level (its value) | What it does | The weather it counts on, to the month's end |
|---|---|---|
| **Conservative** (`strict`) | Usually keeps the most money for later, so it may give less water now. | 20% more evaporation than usual and no rain, whatever the forecast says. |
| **Balanced** (`normal`, the default) | Keeps the money the forecast calls for. | The forecast's rain and evaporation for up to 7 days; after them, the usual evaporation and no rain. |
| **Flexible** (`relaxed`) | Can keep less money than Balanced, and water more now. If the usual rain doesn't come, money may run short before the month ends. | As Balanced, and for the days after the forecast's the month's usual rain too (needs `budget.rain_normal`). |
| **No reserve** (`no_brakes`) | No nightly limit and no waterings made to wait. The month's and the 12-month money still hold: a zone they can't pay a minimum dose for doesn't water. | None: it plans nothing for later. |
| **No limit** (`yolo`) | Lifts every money limit. Nothing else changes: the due mark, the waits, the tank, the watering window, rest nights, a pause or a skip, and the absolute maximum per night still apply. | None. |

These names are new in 2026.12.8. Up to 2026.12.7 they are Strict, Normal, Relaxed, No brakes and YOLO, in that order. The values are the same, so automations, scripts and what is stored don't change, unless they match on the displayed name.

That is with `budget.spread` `expected`, the default. With `pacing`, a level decides how long waterings wait when money is short: Balanced and Flexible count on the rain forecast for the next 2 days, and every level on the usual evaporation (Conservative, on 20% more). With `calendar` no weather is looked at, so Conservative, Balanced and Flexible do the same; and without `budget.rain_normal` Flexible does the same as Balanced.

No level is the best one. What is kept is the month's money: with more of it kept there is less water now; with less, it may run short before the month ends.

A level only sets a limit: when the zones need less than it, they water the same at any of them. And when the money left pays for fewer waterings than any level expects, the first three give the same limit too.

In the panel's **Costs** (up to 2026.12.6, **Money**), **Change** opens the five, each with what it does with your settings, beside tonight's limit; nothing changes until **Save**, and only No limit asks first (up to 2026.12.5, a list that changed it at once, always after a question).

How the money is made to last is `budget.spread` ([setup](setup.md#budget-the-money-and-the-climate)). By default each night is held to the money left over the waterings still expected. With `pacing` there is no nightly limit: when the money left pays for fewer waterings than the month asks for, tonight's due mark is raised instead, never above `budget.floor_mm`.

## A day and a night

Times below use the default window (start 00:05).

| When | What happens |
|---|---|
| **Every hour, at minute 12** | The past hour's station statistics are applied to every zone's deficit ([F-002](../features/watering.md#f-002-soil-water-balance-the-deficit)). Then the plan for the next night is redone ([F-090](../features/modes-and-reporting.md#f-090-plan-before-the-night)), unless a night is running. |
| **Every minute** | The assumed tank refill moves on a minute ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). While a night runs, it takes one step: wait, start a pass, end a pass, or stop (the short gap between two zones is timed to the second). |
| **Just after midnight** | The dry-spell counter is updated ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). If a new billing month starts that day, the last one is closed and kept for the 12-month count. |
| **At the window's start** (00:05) | Each zone is decided: water tonight or not, and why ([DECISIONS.md](../DECISIONS.md)). The verdicts go to the logbook. "Skip tonight" switches are spent (turned off). In Dry run and Live, the night begins. |
| **During the night** | Zones water one at a time, the driest first (times its importance), in passes: zones follow one another after a short gap, and the rest comes after each pass ([Passes and rests](blocks.md)). Each zone waters as long as it still needs, but at most the longest pass, what a tank has above its reserve, and what is left of the window. Wind, rain, a pause entity or someone else's watering make it wait. |
| **When the night ends** | Nothing more is owed, the window closed, or something stopped it. The summary goes to the logbook and to the **Last night** sensor ([F-091](../features/modes-and-reporting.md#f-091-last-night)). |
| **Whenever a valve closes** | The run is booked 5 seconds later, whoever opened it ([F-024](../features/watering.md#f-024-every-real-run-counts)). |

### The plan before the night

Every hour (and after every choice you make) the next night is simulated: the same decision, then the same night minute by minute on the tank as it is now, if you have one, assuming calm weather. The result is the **Tonight** sensor's text and its attributes, with what it would cost ([F-068](../features/money-and-tank.md#f-068-plan-cost)). Nothing is saved by it. Once the window starts, **Tonight** shows that night's own verdicts instead. After the night, the next hourly refresh shows the plan for the following night.

The plan assumes a calm night: wind, rain and pause entities only show up in the real night.

### Restarts

The night is saved every step, so a restart during a night carries on from where it was, at the next minute ([F-056](../features/passes-and-safety.md#f-056-restart-safe)). Station hours missed while Home Assistant was down are caught up from the recorder, at most 30 days back ([F-003](../features/watering.md#f-003-missing-station-hours)).

**After a start, the sensors get up to 5 minutes to answer** (since 2026.12.10). **Cut** pressed meanwhile ends that night, though it hasn't begun. Many integrations load late, and until then their entities have no value. A night that would begin waits for the ones it reads (the station, the rain, the soil probes, the wind, the forecast, the tank's sensors), counted from the moment Home Assistant has started, and begins as soon as all of them answer. After 5 minutes it begins without them, as it did at once before, and the logbook names them. A window about to close isn't waited past. Nothing else waits: a night already under way, a forced watering, **Cut**, the tank, the controller's limits and the watch on the valves act from the first second. The same goes for a reload, when an entity has no value then.

- **The repairs about an entity that doesn't exist, or keeps no statistics,** wait those 5 minutes too, and the panel says "Just started" instead of a problem.
- **The hours Home Assistant was off for** are counted once the recorder has them, a moment after the start. Up to 2026.12.9 the hour of a restart was counted at once, before the recorder had it: with a normal month's evaporation and no rain.

**If Home Assistant isn't running when the window starts, the night begins late:** at the first minute it is back, while the window is still open. If the window has closed by then, that night doesn't run, and the next one starts as usual.

### A new install

A new install counts the soil as full 30 days ago, and replays the recorder's history from then ([F-010](../features/watering.md#f-010-new-install-spin-up)). Its money starts at zero on the install day, and its 12-month count starts then.
