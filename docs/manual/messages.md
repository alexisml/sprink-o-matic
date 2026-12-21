# Plans, summaries and messages

Sprink-O-Matic speaks in four places:

| Where | What | Language |
|---|---|---|
| The **Tonight** sensor | The plan for the next night, or tonight's verdicts. | Your Home Assistant language. |
| The **Last night** sensor | What the last night did. | Your Home Assistant language. |
| The **logbook** | Each night as it goes, under the name *Sprink-O-Matic*. | Your Home Assistant language ([F-093](../features/modes-and-reporting.md#f-093-logbook-in-my-language)). |
| The **Alert** sensor | One alert at a time, in its `text` attribute. | Your Home Assistant language. |

The sentences exist in English and Spanish. Any other language shows English. Home Assistant's own log (Settings → System → Logs) gets the same night sentences in English, at the *info* level.

In 2026.12.0 nothing is sent as a notification. To be notified, build an automation on the entities, for example on the Alert sensor turning on. **Not in 2026.12.0 yet:** each night's steps are also events on the bus, with a blueprint to send them, and in Live an optional plain-text safety message ([Events, the blueprint and the safety message](events.md)).

## The plan: the Tonight sensor before a night

```text
Plan for tonight (as of 21:12): Lawn 70 min in 5 passes, 00:05-02:12, 1750 L (estimated) · Verge: not needed (6.2 of 7 mm), ~$ 103
```

- **as of**: when the plan was made. It is redone every hour, at minute 12, and after every change you make.
- For each zone that would water: total minutes, number of passes, first start and last end, and litres.
- For each zone that wouldn't: its reason (see [Why a zone does or doesn't water](#why-a-zone-does-or-doesnt-water)).
- **~$**: what the watering would add to this month's bill. Left out under half a unit.
- In Off it begins "Off. If it were on: …".

The plan assumes a calm night and the tank as it is now ([F-090](../features/modes-and-reporting.md#f-090-plan-before-the-night)). The numbers per zone are in the sensor's `zones` attribute, and the reasoning in its `trace` ([F-092](../features/modes-and-reporting.md#f-092-debug-trace)).

## Tonight's verdicts: the Tonight sensor during a night

From the window's start until the next hourly refresh after the night, the sensor shows each zone's verdict:

```text
Lawn: water 2400 L (8 mm) (estimated) · Verge: not needed (6.2 of 7 mm)
```

The same lines go to the logbook at the window's start, one per zone.

## Last night: the Last night sensor

```text
Dry run. Lawn 2400 L (estimated); Verge: not needed (6.2 of 7 mm). Waits: soaking in after a pass 180 min, wind 12 min.
```

- **Dry run.** at the start if it ran on paper.
- For each zone that watered: the litres, and **(N L short)** if it got less than it was owed.
- For each zone that didn't: its reason, or **didn't water** if it was due but the night gave it nothing.
- **Waits:** the minutes spent on each wait ([F-041](../features/passes-and-safety.md#f-041-waits-counted-once)): each minute counts once, under the first reason that held it.
- **Stopped:** the reason, if the night stopped early.

The same sentence goes to the logbook when the night ends ([F-091](../features/modes-and-reporting.md#f-091-last-night)).

## The logbook during a night

| Message | When |
|---|---|
| *Zone*: *verdict* | At the window's start, once per zone, in every mode. |
| would open *Zone* (zone *N*) *M* min, about *L* L | A dry-run pass starts. |
| *Zone*: no flow known, not watered | The zone was due but has no flow: it is dropped for tonight. |
| *Zone*: *L* L left, less than a minimum run | What the zone still owes is shorter than `waits.run_min`: it is done for tonight ([F-032](../features/passes-and-safety.md#f-032-no-tiny-leftovers)). |
| night stopped: *reason* | The night stopped early (below). |
| Soil probe *entity* in *Zone*: soaked (or dry) point learned, *N* %. | **Not in 2026.12.0 yet:** a probe learned a reference point (any hour, not only at night). |
| *the last-night sentence* | The night ended. |

Waits are not logged one by one. They show in the Phase sensor while they last, and as totals in the last-night sentence.

## Why a zone does or doesn't water

These are the verdicts, checked in this order ([DECISIONS.md](../DECISIONS.md), tree 2). The first that applies decides.

| Message | Meaning | What to do |
|---|---|---|
| paused | Its "paused" switch is on. | Turn the switch off when you want it back. |
| skipped tonight | Its "skip tonight" switch was on. | Nothing: the switch turned itself off. |
| no deficit calculated yet | The zone has no balance yet. | A newly added zone gets one at the next hourly update. |
| no rain data | More than 2 of the last 24 hours had no rain figure ([F-008](../features/watering.md#f-008-rain-totals-unknown)). | Check the rain sensor and its statistics; see [Troubleshooting](troubleshooting.md#no-rain-data). |
| not needed (*D* of *due* mm) | The deficit hasn't reached the due mark ([F-004](../features/watering.md#f-004-due-mark)). | Nothing. The trace says roughly how many days are left. |
| watered last night | It got at least a minimum dose yesterday from real runs ([F-005](../features/watering.md#f-005-not-two-nights-running)). | Nothing. |
| the soil is still wet | Its soil sensor reads at or above `wet_mark` ([F-006](../features/watering.md#f-006-soil-still-wet)). | Nothing; check `wet_mark` if it happens too often. |
| rain expected | Enough rain is forecast in the next 48 hours ([F-007](../features/watering.md#f-007-rain-forecast-hold)). | Nothing. It waits at most `forecast_max_holds` nights in a row. |
| the budget doesn't reach (*left* of *needed* L) | The zone's money left can't pay a minimum dose ([F-063](../features/money-and-tank.md#f-063-money-pays-a-minimum-dose)). | Wait for the next billing month, raise the ceilings or the zone's share (**not in 2026.12.0 yet:** one pool, no shares), or choose YOLO for a while. |
| its part of a short night was too small to count (*L* L) | **Not in 2026.12.0 yet:** the night was short and this zone's part was under its minimum dose, so it dropped out and the others got its part ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30)). | Nothing; a higher `weight` gives the zone more of a short night. |
| spaced out (*D* of *mark* mm) | Money is tight, so the due mark was raised for now ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care)). | Nothing, or a different Budget care. |
| no flow known: set up a meter or an estimate (would need *L* L) | The zone has no flow figure ([F-021](../features/watering.md#f-021-flow-sources)). | Set the zone's `estimate_lpm`. |
| water *L* L (*mm* mm) | It waters tonight. | Nothing. |

**(estimated)** after a number means it rests on an estimated flow ([F-022](../features/watering.md#f-022-estimated-flag)). In this release every flow is an estimate, so it is always there.

## Why a night waited

Shown in the Phase sensor's `reason` while it lasts, and as totals in the last-night sentence. When several apply, the first in this list is the one counted ([F-041](../features/passes-and-safety.md#f-041-waits-counted-once)).

| Wait | Message | Meaning | Feature |
|---|---|---|---|
| `soak` | soaking in after a pass | The pause after every pass. **Not in 2026.12.0 yet:** after every block. | [F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass) |
| `busy` | another watering running | A zone valve is on that this night didn't open. | [F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering) |
| `pause` | paused while in use | A "pause while on" entity is on, or was in the last `pause_hold_min`. | [F-037](../features/passes-and-safety.md#f-037-pause-while-in-use) |
| `hold` | waiting while in use | A "wait while on" entity is on. | [F-038](../features/passes-and-safety.md#f-038-wait-while-in-use) |
| `rain` | raining | The "raining now" sensor is on. **Not in 2026.12.0 yet:** with a rain gauge set, only while rain is measured at `rain_min_mmh` or more; with no "raining now" sensor set, rain measured at `rain_min_mmh` or more is enough by itself. | [F-036](../features/passes-and-safety.md#f-036-raining-now) |
| `wind` | wind | Wind or gust over its limit, or unknown. | [F-035](../features/passes-and-safety.md#f-035-wind) |
| `no_limit` | controller limit unknown | The controller's run limit has no value. **Not in 2026.12.0 yet:** this wait is gone; it shows only in a night kept from 2026.12.0. | [F-040](../features/passes-and-safety.md#f-040-controller-limit-unknown) |
| `tank` | tank refilling | The tank above its reserve doesn't hold the next pass. | [F-034](../features/passes-and-safety.md#f-034-tank-reserve) |
| `unreachable` | controller unreachable | **Not in 2026.12.0 yet:** the controller can't be reached, or one of its fault sensors can't be read. Up to 15 minutes, once a night. | [F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night) |

## Why a night stopped

After "night stopped:" in the logbook, after "Stopped:" in the last-night sentence, and as the `stopped` attribute.

| Reason | Message | What to do |
|---|---|---|
| `window_closed` | the window closed with water still owed | Often wind or the tank held it back all night: look at the waits. The zone is still dry and the next night tries again. |
| `no_time` | no time left before sunrise | Not even a minimum pass fits before the window ends, whether the end was set by sunrise or by `latest_end`. Usually long waits earlier in the night. **Not in 2026.12.0 yet:** worded "no time left in the window". |
| `window_empty` | **Not in 2026.12.0 yet:** the window is empty tonight | The window's end comes at or before its start that night (a short summer night far from the equator, or edges set so). Nothing waters; the next night tries again. |
| `no_sun_times` | **Not in 2026.12.0 yet:** no sunrise or sunset today | An edge set by the sun, with no clock limit, on a day the sun doesn't rise or set. The alert stays on until the next night begins. Give the edge a limit (`earliest` or `latest`) to water on such days. |
| `device_offline` | the controller is offline | The "controller online" sensor was off for 5 minutes. Check the controller ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)). **Not in 2026.12.0 yet:** replaced by `device_unreachable`; it shows only in a night kept from 2026.12.0. |
| `device_unreachable` | the controller couldn't be reached for 15 minutes, or dropped out twice | **Not in 2026.12.0 yet.** Check the controller and its connection to Home Assistant. |
| `valve_stuck` | a valve didn't close | The "valve stuck" sensor turned on. Check the valve. |
| `daily_cap` | the controller's daily limit was reached | One of the "daily limits reached" sensors turned on. See [Your controller's limits](controller.md). |
| `cut` | cut by hand | Someone pressed **Cut** ([F-053](../features/passes-and-safety.md#f-053-cut-tonight)). |
| `mode_changed` | the mode changed | The mode changed during the night ([F-054](../features/passes-and-safety.md#f-054-mode-change-ends-the-night)). |
| `valve_did_not_open` | the valve didn't open | Only in Live, which 2026.12.0 doesn't offer. The valve didn't report open within 2 minutes. Check the valve and the controller ([In Live](controller.md#in-live)). |
| `valve_did_not_close` | **Not in 2026.12.0 yet:** the valve did not report closed | Only in Live. It was switched off every 30 seconds for 2 minutes and still reports on. Check the valve now: it may still be watering. |
| `another_valve` | **Not in 2026.12.0 yet:** another valve opened (someone else is watering) | Only in Live: a valve opened during one of our passes, or in the gap between two zones. The next night tries again. |

## Alerts

The Alert sensor shows the first that applies:

| Alert | Meaning | What to do |
|---|---|---|
| No rain data for more than 2 of the last 24 hours: no automatic watering tonight. (**Not in 2026.12.0 yet:** "No rain data from *your rain sensor or forecast* …", naming it, or "no rain sensor or forecast set".) | Rain totals are unknown ([F-008](../features/watering.md#f-008-rain-totals-unknown)). | See [Troubleshooting](troubleshooting.md#no-rain-data). |
| **Not in 2026.12.0 yet:** Tonight's watering stopped: *reason*. | The controller stopped the night: it couldn't be reached, a valve didn't close, a valve didn't open (Live only), or a daily limit was reached. Shown first, until the next night begins. When it couldn't be reached, the alert names what couldn't be read instead: "Tonight's watering stopped: *Controller online, Lawn valve* couldn't be read for 15 minutes, or dropped out twice." | See the stop reasons above and [Your controller's limits](controller.md). |
| The weather station is missing data: *N* of the last 24 hours use the month's normal. (**Not in 2026.12.0 yet:** "(missing: *sensor names*)" at the end, most often missing first.) | More than 6 of the last 24 hours had no temperature, humidity or wind statistic (**Not in 2026.12.0 yet:** or solar) ([F-003](../features/watering.md#f-003-missing-station-hours)). | Check the station. The balance carries on with `budget.et0_normal`. |
| **Not in 2026.12.0 yet:** No soil probe has given a usable reading for a day (*zones*): the own balance alone. | A zone's probes have all been missing, stale, stuck or on a low battery for 24 hours. | Check the probes. Watering carries on with the balance. |
| **Not in 2026.12.0 yet:** Soil probes and the balance disagree in *zone*: probes *P* mm, balance *B* mm, for 3 days. … | More than 8 mm apart for 3 days. Nothing stops. | Check the probes (their points, where they sit), or lower the probe trust. |
| **Not in 2026.12.0 yet:** The controller stops a run after *N* min, too soon for passes of up to *M* min … | The controller's own run limit isn't at least a minute above `waits.block_max_min`. | Raise the controller's limit, or lower `waits.block_max_min` ([Troubleshooting](troubleshooting.md)). |
| **Not in 2026.12.0 yet:** *Zone*'s run closed before its end: open *N* of *M* min. … | A run closed more than a minute before its end, not by Sprink-O-Matic: the controller's own run limit, lower than the run maximum, or by hand. The minutes it was open are booked, and the night goes on with the next zone ([Blocks](blocks.md)). Until the next night begins; not in Off. A close with a pause entity on, or in the first minutes after a restart, doesn't count. | If the controller has its own run limit, raise it, or lower `waits.block_max_min` to at least a minute under it. |
| **Not in 2026.12.0 yet:** Tonight reached the absolute maximum per night (*N* L): check the settings. | The night reached `night.max_l`, a guard against a wrong setting or a bug ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28)). Shown until the next night begins. | Check the budget and the zones' doses, and the night's `limit` step in the trace. |

## Repairs

**Not in 2026.12.0 yet:** **Settings → System → Repairs** lists a Sprink-O-Matic issue for each input that can't work ([F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale-decided-in-part-d-42)):

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: *entity* doesn't exist | An input is set to an entity Home Assistant doesn't know (removed or renamed). That input uses its fallback meanwhile. | Set it again in the options, or bring the entity back. |
| Sprink-O-Matic: *entity* is disabled | The input's entity is disabled, so it is never read. | Enable it, or pick another entity in Configure. |
| Sprink-O-Matic: *entity* has no hourly forecast | The weather entity offers no hourly forecast, which rain (without a rain sensor) and the forecast hold are read from. | Pick a weather entity with an hourly forecast. |
| Sprink-O-Matic: *entity* keeps no statistics | An hourly input's sensor has no state class, so every hour of it is missing. | Pick a sensor with a state class, or give it one. |

**Not in 2026.12.0 yet:** these warnings are repairs too, and lines on the panel's main page. Each can be dismissed, with Home Assistant's **Ignore** or the panel's **Dismiss**, for good: it moves to the panel's **Dismissed warnings**, where its entry keeps the latest figures and **Restore** brings it back. The one exception: "a night reached the absolute maximum" asks again each night ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)).

The absolute maximum per night (`night.max_l`, [F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28)):

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: the absolute maximum per night is under the zones' minimum doses | A night can never give every zone a proper watering. | Raise it in Configure → Budget, or ignore it. |
| Sprink-O-Matic: the absolute maximum per night is under a zone's minimum dose | The largest zone can never get a proper watering. | Raise it, or ignore it. |
| Sprink-O-Matic: the absolute maximum per night is more than the window can give | It can never bind, so it guards nothing. | Lower it, or ignore it. |
| Sprink-O-Matic: a night reached the absolute maximum | An error: a wrong setting, or a bug. One per night. | Check the budget, the doses and the night's trace. |

The others:

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: a long dry spell at *zone* | "Extreme" is on for the watched zone ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). It never changes a setting. | If the budget holds its watering back: Force full in the panel, or a higher weight for the zone in Configure. Or dismiss it. |
| Sprink-O-Matic: this month's money is gone | The money left doesn't pay a proper watering ([F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone-decided-d-38-d-46-d-60-built-not-released)). It stands whatever `notify_gone` says. | Force full in the panel waters anyway; or wait for the next billing month. |
| Sprink-O-Matic: the settings can't water a hot day in full | An average day of the hottest month doesn't fit the window, or the tank's fill (D-61). Saving the form past its warning dismisses it already. | Lengthen the window, or check the tank's fill. |
| Sprink-O-Matic: *zone* is left drier on short nights | On 6 or more of the last 10 short nights the zone was left drier, by weight, than the others ([F-067](../features/money-and-tank.md#f-067-advice-on-the-zones-split)). It never changes a weight. | Raise its weight in Configure → Zones to the one suggested, or dismiss it. |

**The weekly reminder:** once a week (Monday 09:00 by default, `notices.weekly_day` and `notices.weekly_at`), when any of these is not dismissed, one notification goes to the notify action set with the inputs (the safety message's), with a link to the panel. Not in Off.

They are checked when Home Assistant has started and every hour, and clear by themselves once fixed.

## In Home Assistant's log

These appear in **Settings → System → Logs**, in English:

| Line | Meaning |
|---|---|
| mode *X* is not in this build; back to off | The saved mode isn't offered by the installed release (for example after going back to an older one). The mode is set to Off. |
| hourly balance failed; it catches up next hour | Reading the statistics failed. The next hour catches up the missed hours. |
| tonight's plan failed; it is tried again next hour | The plan couldn't be made. Everything else carries on. The error below it says why, often a setting (see [Troubleshooting](troubleshooting.md)). |
| valve action refused in mode … | Something asked for a valve outside Live, and was refused. It shouldn't appear; please report it. |
| **Not in 2026.12.0 yet:** Open of … failed / Close of … failed | In Live, the call to the valve (or its run-time number) failed; the error follows. The night then sees the valve not open, or not closed, and acts on it. |
| **Not in 2026.12.0 yet:** the safety message to … failed | The notify action set for the safety message failed; the error follows. Nothing else changes. |

## Messages you won't see in this release

They exist in the code for later: "opens *Zone* …" and "closes zone …" (Live), the restart notice in Live (**not in 2026.12.0 yet:** sent as the safety message), the monthly budget summary. See [Not yet](not-yet.md).
