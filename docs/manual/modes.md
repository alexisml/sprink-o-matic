# Modes, a day and a night

## Modes

The **Mode** select (`select.sprink_o_matic_mode`) is the integration's one master switch. It keeps its value across restarts ([F-057](../features/passes-and-safety.md#f-057-mode-across-restarts)).

| Mode | What happens | Feature |
|---|---|---|
| **Off** | The balance, the money and the tank are kept up to date, and every outside valve run is booked. At the window's start, each zone's verdict is written to the logbook, but nothing is owed and the night never runs. The plan says "Off. If it were on: …". New installs start here. | [F-080](../features/modes-and-reporting.md#f-080-off) |
| **Dry run** | The night runs **on paper**, in real time, minute by minute: the same decisions, waits and passes as a real night, written to the logbook as "would open …". No valve opens and nothing is sent. | [F-081](../features/modes-and-reporting.md#f-081-dry-run) |
| **Live** | **Not offered in 2026.12.0.** **Not in 2026.12.0 yet:** offered. The night opens and closes the valves itself, through the controller ([Your controller](controller.md#in-live)). Only an administrator can select it, as any change of mode. | [F-082](../features/modes-and-reporting.md#f-082-live) |

In 2026.12.0, nothing can open a valve or send a notification, whatever the mode: the only code allowed to do either refuses outside Live, and Live is not offered ([F-055](../features/passes-and-safety.md#f-055-single-choke-points)).

**Not in 2026.12.0 yet:** the same two gates stay shut in Off and Dry run; only Live opens them. **Updating changes no mode:** an install in Dry run stays in Dry run until an administrator selects Live. Only an administrator can change the mode at all; a user who isn't one gets "Only an administrator can change the mode." An automation, or a script it starts, may change it: such a call has no user, and administrators are the ones who write automations (D-47). Events on the bus fire in every mode ([Events](events.md)).

### What a dry run does and doesn't count

A dry-run night is meant to show what a real night would do. Some differences follow from the fact that no water flows:

- **Its waterings don't change the deficit, the money or the "watered last night" memory.** They go into the ledger, marked as dry run, and into a copy of the tank kept for that night ([F-072](../features/money-and-tank.md#f-072-dry-runs-own-tank)). So the next night still sees the zone as dry, and may "water" it again. A real night would have skipped it. (DESIGN.md open question Q-9.)
- **Your controller's daily limits never trip on paper,** because no valve opens. A dry run can show more minutes in a day than the controller would allow (proposed fix: [F-219](../features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-dropped-d-60)).
- **Real waterings still count.** A run you start by hand, or one of the controller's own programs, is booked normally: it changes the deficit, the money and the real tank, and makes the dry-run night wait while it runs ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)).

### Changing the mode

- **Choose Dry run before the window starts.** A night that began in Off stays a preview for the rest of that night: switching to Dry run afterwards takes effect at the next window.
- **Switching during a dry-run night ends it,** with the reason "the mode changed" ([F-054](../features/passes-and-safety.md#f-054-mode-change-ends-the-night)). That end sends no safety message: nothing was watered.
- **Not in 2026.12.0 yet: leaving Live during a night** (to Dry run or Off) ends the night first, while still in Live: the valve of a pass under way is switched off, and the safety message says "Tonight's watering stopped: the mode changed."
- **Every change redoes the plan** at once, as does a change to Budget care or to a zone's switches.

### Budget care

The **Budget care** select (`select.sprink_o_matic_budget_care`, on the device's Configuration list) sets how early the money makes waterings back off ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care), [F-065](../features/money-and-tank.md#f-065-yolo)):

| Care | How it estimates what the rest of the month needs |
|---|---|
| **Strict** | 20 % more evaporation than normal; forecast rain is ignored. Backs off earliest. |
| **Normal** (default) | Normal evaporation, less the rain forecast for the next 48 hours. |
| **Relaxed** | Like Normal, and also counts the month's normal rain for the days after the forecast (needs `budget.rain_normal`). |
| **No brakes** | Never spaces waterings out; still stops a zone whose money can't pay a minimum dose. |
| **YOLO** | Lifts every money limit. Nothing else changes: the due mark, waits and limits still apply. |

If the money left pays for fewer waterings than the month asks for, tonight's due mark is raised, so the affordable waterings spread over the days left, never above `budget.floor_mm`.

## A day and a night

Times below use the default window (start 00:05).

| When | What happens |
|---|---|
| **Every hour, at minute 12** | The past hour's station statistics are applied to every zone's deficit ([F-002](../features/watering.md#f-002-soil-water-balance-the-deficit)). Then the plan for the next night is redone ([F-090](../features/modes-and-reporting.md#f-090-plan-before-the-night)), unless a night is running. |
| **Every minute** | The assumed tank refill moves on a minute ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). While a night runs, it takes one step: wait, start a pass, end a pass, or stop. |
| **Just after midnight** | The dry-spell counter is updated ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). If a new billing month starts that day, the last one is closed and kept for the 12-month count. |
| **At the window's start** (00:05) | Each zone is decided: water tonight or not, and why ([DECISIONS.md](../DECISIONS.md)). The verdicts go to the logbook. "Skip tonight" switches are spent (turned off). In Dry run, the night begins. |
| **During the night** | Zones water one at a time, in order. Each pass is as long as the zone still needs, but at most the run maximum (**Not in 2026.12.0 yet:** in 2026.12.0, the controller's run limit minus a minute), what the tank has above its reserve, and what is left of the window. After each pass comes the soak pause. **Not in 2026.12.0 yet:** the driest zone first; zones follow one another in blocks, a short gap between them, and the soak pause comes after each block ([Blocks of watering](blocks.md)). Wind, rain, a pause entity or someone else's watering make it wait. |
| **When the night ends** | Nothing more is owed, the window closed, or something stopped it. The summary goes to the logbook and to the **Last night** sensor ([F-091](../features/modes-and-reporting.md#f-091-last-night)). |
| **Whenever a valve closes** | The run is booked 5 seconds later, whoever opened it ([F-024](../features/watering.md#f-024-every-real-run-counts)). |

### The plan before the night

Every hour (and after every choice you make) the next night is simulated: the same decision, then the same night minute by minute on the tank as it is now, assuming calm weather. The result is the **Tonight** sensor's text and its attributes, with what it would cost ([F-068](../features/money-and-tank.md#f-068-plan-cost)). Nothing is saved by it. Once the window starts, **Tonight** shows that night's own verdicts instead. After the night, the next hourly refresh shows the plan for the following night.

Two things can make the plan differ from the night:

- The plan assumes a calm night. Wind, rain and pause entities only show up in the real night.

### Restarts

The night is saved every step, so a restart during a night carries on from where it was, at the next minute ([F-056](../features/passes-and-safety.md#f-056-restart-safe)). Station hours missed while Home Assistant was down are caught up from the recorder, at most 30 days back ([F-003](../features/watering.md#f-003-missing-station-hours)).

**If Home Assistant isn't running at the exact minute the window starts, that night doesn't begin.** There is no catch-up for a missed start. The next night starts as usual.

### A new install

A new install counts the soil as full 30 days ago, and replays the recorder's history from then ([F-010](../features/watering.md#f-010-new-install-spin-up)). Its money starts at zero on the install day, and its 12-month count starts then.
