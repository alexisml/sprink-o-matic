# Plans, summaries and messages

Sprink-O-Matic speaks in four places:

| Where | What | Language |
|---|---|---|
| The **Tonight** sensor | The plan for the next night, or tonight's verdicts. | Your Home Assistant language. |
| The **Last night** sensor | What the last night did. | Your Home Assistant language. |
| The **logbook** | Each night as it goes, under the name *Sprink-O-Matic*. | Your Home Assistant language ([F-093](../features/modes-and-reporting.md#f-093-logbook-in-my-language)). |
| The **Alert** sensor | One alert at a time, in its `text` attribute. | Your Home Assistant language. |

The sentences exist in English and Spanish. Any other language shows English. Home Assistant's own log (Settings → System → Logs) gets the same night sentences in English, at the *info* level.

To be notified, use the events: each night's steps fire on the bus, with a blueprint to send them, and in Live there is an optional plain-text safety message ([Events, the blueprint and the safety message](events.md)).

## The plan: the Tonight sensor before a night

```text
Plan for tonight (as of 21:12): Lawn 70 min in 5 passes, 00:05-02:12, about 1750 L · Verge: not needed (6.2 of 7 mm), about $ 103
```

- **as of**: when the plan was made. It is redone every hour, at minute 12, and after every change you make.
- For each zone that would water: total minutes, number of passes, first start and last end, and litres.
- For each zone that wouldn't: its reason (see [Why a zone does or doesn't water](#why-a-zone-does-or-doesnt-water)).
- **about $**: what the watering would add to this month's bill. Left out under half a unit.
- In Off it begins "Off. If it were on: …".

The plan assumes a calm night and the tank as it is now ([F-090](../features/modes-and-reporting.md#f-090-plan-before-the-night)). The numbers per zone are in the sensor's `zones` attribute, and the reasoning in its `trace` ([F-092](../features/modes-and-reporting.md#f-092-debug-trace)).

## Tonight's verdicts: the Tonight sensor during a night

From the window's start until the next hourly refresh after the night, the sensor shows each zone's verdict:

```text
Lawn: water about 2400 L (8 mm) · Verge: not needed (6.2 of 7 mm)
```

The same lines go to the logbook at the window's start, one per zone.

## Last night: the Last night sensor

```text
Dry run. Lawn about 2400 L; Verge: wasn't needed (6.2 of 7 mm). Waits: resting between passes 180 min, wind 12 min.
```

- **Dry run.** at the start if it ran on paper.
- For each zone that watered: the litres, and **(N L short)** if it got less than it was owed.
- For each zone that didn't: its reason, in the past, for the night is over (up to 2026.12.7 "not needed", as if it were still to come), or **didn't water** if it was due but the night gave it nothing.
- **Stopped:** the reason, if the night stopped early.
- **Waits:** the minutes spent on each wait ([F-041](../features/passes-and-safety.md#f-041-waits-counted-once)): each minute counts once, under the first reason that held it.

The sensor's state is cut at 255 characters, so the stop comes before the waits, and the total of a night someone else watered in comes last. With several zones, a long reason and waits, that total can still be cut; the attributes and the panel have it whole.

The same sentence goes to the logbook when the night ends ([F-091](../features/modes-and-reporting.md#f-091-last-night)).

## The logbook during a night

| Message | When |
|---|---|
| *Zone*: *verdict* | At the window's start, once per zone, in every mode. |
| would open *Zone* (zone *N*) *M* min, about *L* L | A dry-run pass starts. |
| opens *Zone* (zone *N*) *M* min, about *L* L | A pass starts, in Live. |
| closes zone *N*: paused while in use (or: past its time) | A valve is switched off, in Live: a pause entity turned on, or the valve didn't report closed by its pass's end. |
| zone *N* closed before its end: open *R* of *M* min (booked as run) | The valve closed early, not by Sprink-O-Matic. |
| *Zone*: no flow known, not watered | The zone was due but has no flow: it is dropped for tonight. |
| *Zone*: *L* L left, less than the shortest pass | What the zone still owes is shorter than `waits.run_min`: it is done for tonight ([F-032](../features/passes-and-safety.md#f-032-no-tiny-leftovers)). |
| night stopped: *reason* | The night stopped early (below). |
| Soil probe *name* in *Zone*: first calibration … / calibrated, *N*% with the soil soaked and *M*% when it is time to water. | The probe has worked out what its reading means: for a part of the trust, or in full ([Soil probes](setup.md#soil-probes)). Any hour, not only at night. Not in 2026.12.11 yet: before, a line for each point learned. |
| Soil probe *name* in *Zone*: its reading hardly changes as the soil dries / its readings don't follow the balance, so it doesn't count. | The probe can't tell how dry the soil is, or is too far from the balance. Nothing stops. Check that it is well in the soil, or move it. |
| *the last-night sentence* | The night ended. |

Waits are not logged one by one. They show in the Phase sensor while they last, and as totals in the last-night sentence.

## Why a zone does or doesn't water

These are the verdicts, as they are told before and during a night; once it is over, the same ones are told in the past ("wasn't needed"; since 2026.12.8). They are checked in this order ([DECISIONS.md](../DECISIONS.md), tree 2). The first that applies decides.

| Message | Meaning | What to do |
|---|---|---|
| paused | Its "paused" switch is on. | Turn the switch off when you want it back. |
| skipped tonight | Its "skip tonight" switch was on. | Nothing: the switch turned itself off. |
| no deficit calculated yet | The zone has no balance yet. | A newly added zone gets one at the next hourly update. |
| no rain data | More than 2 of the last 24 hours had no rain figure ([F-008](../features/watering.md#f-008-rain-totals-unknown)). In a zone with soil probes, also that they don't say it is due. | Check the rain sensor and its statistics; see [Troubleshooting](troubleshooting.md#no-rain-data). |
| not needed (*D* of *due* mm) | The deficit hasn't reached the due mark ([F-004](../features/watering.md#f-004-due-mark)). After rain it can say "(*N* mm to spare)": the soil has more than it needs (up to 2026.12.9 it is a negative *D*). | Nothing. The trace says roughly how many days are left. |
| watered last night | It got at least a minimum dose the night before from real runs ([F-005](../features/watering.md#f-005-not-two-nights-running)). | Nothing. |
| resting after a watering | It was watered on an earlier night, within its rest nights (`rest_nights`). | Nothing. |
| the soil is still wet | Its soil sensor reads at or above `wet_mark` ([F-006](../features/watering.md#f-006-soil-still-wet)). | Nothing; check `wet_mark` if it happens too often. |
| rain expected | Enough rain is forecast in the next 48 hours ([F-007](../features/watering.md#f-007-rain-forecast-hold)). | Nothing. It waits at most `forecast_max_holds` nights in a row. |
| the budget doesn't reach (*left* of *needed* L) | The month's money left can't pay a minimum dose ([F-063](../features/money-and-tank.md#f-063-money-pays-a-minimum-dose)). | Wait for the next billing month, raise the budget, use [Force irrigate](force.md), or choose No limit for a while. |
| its part of a short night was too small to count (*L* L) | The night was short and this zone's part was under its minimum dose, so it dropped out and the others got its part ([F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling)). | Nothing; a higher *Zone importance* (`weight`) gives the zone more of a short night. |
| spaced out (*D* of *mark* mm) | Only with `budget.spread: pacing`: money is tight, so the due mark was raised for now ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care)). | Nothing, or a different Budget care. |
| no flow known: give the zone an estimated flow (would need *L* L) | The zone has no flow figure ([F-021](../features/watering.md#f-021-flow-sources)). | Set the zone's `estimate_lpm`. A [meter](setup.md#water-meters) doesn't replace it. |
| water *L* L (*mm* mm) | It waters tonight. | Nothing. |
| under the minimum dose (*D* of *min* mm) | Force only: the zone is short by less than its minimum dose. | Nothing, or use Force full. |
| nothing short | Force only: the zone isn't short of water. | Nothing. |
| already had its maximum dose that night | Force only: the zone can't get more than `dose_max_mm` in one night. | Nothing. |

**about** before a number means it is worked out from an estimated flow, not measured ([F-022](../features/watering.md#f-022-estimated-flag)). A [water meter](setup.md#water-meters) replaces the estimate once it has measured the zone's flow. Each figure has its own mark: a zone with a meter shows none beside one without. A total has it when any part of it is an estimate. A night kept by 2026.12.6 or before has the mark on all its figures or on none.

## Why a night waited

Shown in the Phase sensor's `reason` while it lasts, and as totals in the last-night sentence. When several apply, the first in this list is the one counted ([F-041](../features/passes-and-safety.md#f-041-waits-counted-once)).

| Wait | Message | Meaning | Feature |
|---|---|---|---|
| `soak` | resting between passes | The rest after every pass, so the water soaks in. | [F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass) |
| `busy` | another watering running | A zone valve is on that this night didn't open. | [F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering) |
| `pause` | paused while in use | A "pause while on" entity is on, or was in the last `pause_hold_min`. | [F-037](../features/passes-and-safety.md#f-037-pause-while-in-use) |
| `hold` | waiting while in use | A "wait while on" entity is on. | [F-038](../features/passes-and-safety.md#f-038-wait-while-in-use) |
| `rain` | raining | The "raining now" sensor is on; with a rain gauge set, only while rain is measured at `rain_min_mmh` or more; with no "raining now" sensor set, rain measured at `rain_min_mmh` or more is enough by itself. | [F-036](../features/passes-and-safety.md#f-036-raining-now) |
| `wind` | wind | Wind or gust over the limit of every zone that could go next, or unknown. | [F-035](../features/passes-and-safety.md#f-035-wind) |
| `no_limit` | controller limit unknown | This wait is gone; it shows only in a night kept from 2026.12.0. | [F-040](../features/passes-and-safety.md#f-040-controller-limit-unknown) |
| `tank` | not enough water in the tank | With a tank: what it holds above its reserve isn't enough for the next pass. | [F-034](../features/passes-and-safety.md#f-034-tank-reserve) |
| `unreachable` | controller unreachable | The controller can't be reached, or one of its fault sensors can't be read. Up to 15 minutes, once a night. | [F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night) |

## When someone else waters during the night

In the logbook ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)), once their run is counted:

| Message | Meaning |
|---|---|
| *Zone*: someone else watered about 300 L, which doesn't count towards tonight's limit or the budget; about 500 L still owed there tonight | Their water came off what the night still owed the zone, and the other zones keep all of theirs. "about" when no meter measured it. |
| *Zone*: its valve reported on 25 min after Sprink-O-Matic switched it on, once its watering had been given up. The run counts as ours, in the budget; the valve isn't switched off. | A late report of our own switch-on ([The controller](controller.md#in-live)). |
| *Zone*: a late run of ours gave it about 300 L, which counts towards tonight's limit and the budget; about 500 L still owed there tonight | A run an earlier night had given up on ended while this one was under way. |
| …; nothing more is owed there tonight | The zone has all it needed, or was owed nothing. |

**Someone else's water is watering done, and not yours to pay for through Sprink-O-Matic.** It lowers the zone's deficit, at any hour; it counts towards neither the night's limit nor the month's or the 12 months' money. A zone it makes fine gets nothing more, and the verdict says so, wherever their water made the difference: "not needed (2 of 10 mm): 3000 L by someone else since last night".

In the last-night sentence: "Lawn 500 L, and 300 L by someone else", then "In all 800 L: 500 L ours and 300 L by someone else, which doesn't count towards the limit or the budget." So a night's total can be above its limit. The panel says the same. In a Dry run, the paper figures can pass the zone's maximum by about one pass when a real run ends during a paper pass on the same valve.

## Why a night stopped

After "night stopped:" in the logbook, after "Stopped:" in the last-night sentence, and as the `stopped` attribute, which has the reason's key. In both sentences the night is over, so they are in the past ("the controller was offline"; since 2026.12.8); an alert says them as below.

| Reason | Message | What to do |
|---|---|---|
| `window_closed` | the window closed with water still owed | Often wind or the tank held it back all night: look at the waits. The zone is still dry and the next night tries again. |
| `no_time` | no time left in the window | Not even a minimum pass fits before the window ends, whatever set the end. Usually long waits earlier in the night. |
| `force_gave_up` | the forced watering couldn't finish in 6 hours | Since 2026.12.9. A **Now** press still owed water 6 hours later, usually with the tank empty. The Alert says how much was left. Look at the waits, then press again if you still want it. If it gave up with the night's window open, the regular night doesn't water either. |
| `window_empty` | The window is empty tonight | The window's end comes at or before its start that night (a short summer night far from the equator, or edges set so). Nothing waters; the next night tries again. |
| `no_sun_times` | No sunrise or sunset today | An edge set by the sun, with no clock limit, on a day the sun doesn't rise or set. The alert stays on until the next night begins. Give the edge a limit (`earliest` or `latest`) to water on such days. |
| `device_offline` | the controller is offline | Replaced by `device_unreachable`; it shows only in a night kept from 2026.12.0. |
| `device_unreachable` | the controller couldn't be reached for 15 minutes, or dropped out twice | Check the controller and its connection to Home Assistant. |
| `valve_stuck` | a valve didn't close | The "valve stuck" sensor turned on. Check the valve. |
| `daily_cap` | the controller's daily limit was reached | One of the "daily limits reached" sensors turned on. See [Your controller's limits](controller.md). |
| `cut` | cut by hand | Someone pressed **Cut** ([F-053](../features/passes-and-safety.md#f-053-cut-tonight)). |
| `mode_changed` | the mode changed | The mode changed during the night ([F-054](../features/passes-and-safety.md#f-054-mode-change-ends-the-night)). |
| `failed` | an error | Its steps failed on an error until its window ended, or twice in a row with water running, when the valve is closed ([F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent)). The Alert says why. |
| `valve_did_not_open` | the valve didn't open | Only in Live. The valve didn't report open within 2 minutes. Check the valve and the controller ([In Live](controller.md#in-live)). |
| `valve_did_not_close` | The valve did not report closed | Only in Live. It was switched off every 30 seconds for 2 minutes and still reports on. Check the valve now: it may still be watering. |
| `another_valve` | Another valve opened (someone else is watering) | Only in Live: a valve opened during one of our passes, or in the gap between two zones. The next night tries again. |

## Alerts

The Alert sensor shows the first that applies:

| Alert | Meaning | What to do |
|---|---|---|
| *Zone*: a valve Sprink-O-Matic opened is still on after 2 minutes of switching it off. … | Only after Live opened a valve that won't close ([In Live](controller.md#in-live)). | Check the valve now: it may still be watering. Close it at the controller. |
| Nothing is watered: these stored settings can't be used. *Setting*: *why*. … | A stored setting that watering rests on is empty, missing or can't be read ([Setup](setup.md#changing-anything-later)). The mode is Off until it is put right. Since 2026.12.10. | Set it in **Settings** or Configure, and save. The alert says what comes after: the mode you had comes back by itself, or it stays Off because you chose Off. |
| Nothing is watered: a part of what was saved couldn't be read, and starts over: *parts*. … | What Sprink-O-Matic keeps between restarts was damaged. The mode is Off. Since 2026.12.10. | Look at what it names, then choose the mode again. |
| Watering has not run since the night of *date*: *why*. | The night can't start, and is tried again every minute of its window ([F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent)). *Why* says that the cause isn't known and the log has the error; until 2026.12.6 it can name a stored setting instead. Not in Off. | Set the setting, if it names one. Otherwise open the log, filtered on `sprink_o_matic`, and report the error. It goes when a night runs its first step; one with nothing due doesn't. |
| The night of *date* started but couldn't go on: *why*. | The same, but the night had begun. Told at the second failure in a row; with water running, its valve is then closed and the night ends. If what fails is the watch on the valves or the reading of the meters, the valve closes at the first. With no water running the night's steps are tried again, and if they work it goes on and waters, with this alert still up. | As above. It goes when a night has watered and ended without it. |
| Tonight's watering stopped: *reason*. | The controller stopped the night: it couldn't be reached, a valve didn't close, a valve didn't open (Live only), or a daily limit was reached; or there was no sunrise or sunset to set the window by. Shown until the next night begins. When it couldn't be reached, the alert names what couldn't be read instead: "Tonight's watering stopped: *Controller online, Lawn valve* couldn't be read for 15 minutes, or dropped out twice." | See the stop reasons above and [Your controller's limits](controller.md). |
| The forced watering stopped: it couldn't finish in 6 hours. Still to water: *zone* *N* L. | Since 2026.12.9. A [forced watering](force.md#now-and-tonight) started with **Now** gave up. Shown until the next night begins. | Usually the tank: check that it fills. Then press again, or let the next nights water. |
| *Zone*'s run closed before its end: open *N* of *M* min. … | A run closed more than a minute before its end, not by Sprink-O-Matic: the controller's own run limit, lower than the longest pass, or by hand. The minutes it was open are booked, and the night goes on with the next zone ([Passes and rests](blocks.md)). Until the next night begins; not in Off. A close with a pause entity on, or in the first minutes after a restart, doesn't count. | If the controller has its own run limit, raise it, or lower the *Longest pass without a rest* (`waits.block_max_min`) to at least a minute under it. |
| Tonight reached the absolute maximum per night (*N* L): check the settings. | The night reached `night.max_l`, a guard against a wrong setting or a bug ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget)). Shown until the next night begins. | Check the budget and the zones' doses, and the night's `limit` step in the trace. |
| The tank is in fallback mode: no sensor has counted it since *time*, so its fill rate counts it. That count is assumed: if the tank isn't really filling, the pump can run dry. | The tank's sensor is unavailable, or it showed no refill though the zones drew enough to open the float, so the tank is counted by `tank.fill_lpm` (one alert shows at a time, and the rain's come first; the repair shows all the same; [F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Check the tank and its sensor. Select Off if you can't be sure of the water. |
| No sensor has counted the tank since *time*: only the water counted until then is used, down to the reserve. | The tank's sensor is unavailable, or silent with the count at the reserve, and there is no fill rate to go on by ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Check the tank and its sensor, or press **Tank full** if the tank is full. |
| The tank's sensor has been silent since *time*, and its last reading was low (*n* L): the count holds and the watering ends at the reserve. | The tank should have been filling, so its refill isn't assumed though a fill rate is set ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Look at the tank. If it has water, press **Tank full**: the fill rate then counts it, in fallback mode, until the sensor reports. |
| The tank's level sensor is ignored since *time*: Tank full was pressed while it read *n* L. | You said the tank was full and the sensor still read far less, so it isn't used. The message says what counts the tank instead: the fill rate, the fill flow sensor, or only the runs ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | In the panel, **Tank settings** beside the warning: remove the sensor, or fix it and save. In Configure, remove it in **Inputs**, or fix it and save **Tank and meters**. |
| … It seems to work again. To put it back in use, save the page Tank and meters. | The ignored sensor moved, and agrees with the count ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Save **Tank and meters**, in the panel's Settings or in Configure, changed or not. |
| No rain data from *your rain sensor or forecast* for more than 2 of the last 24 hours: no automatic watering tonight. | Rain totals are unknown ([F-008](../features/watering.md#f-008-rain-totals-unknown)). Without a source set, it says "no rain sensor or forecast set". With soil probes that count, it names the zones held ("…in *zones*. The other zones go by their soil probes: they water only if those say they are due."), or says that all the zones go by their probes. | See [Troubleshooting](troubleshooting.md#no-rain-data). |
| The weather station is missing data: *N* of the last 24 hours use the month's normal (missing: *sensor names*). | More than 6 of the last 24 hours had no temperature, humidity, wind or daytime solar statistic ([F-003](../features/watering.md#f-003-missing-station-hours)). | Check the station. The balance carries on with `budget.et0_normal`. |
| No soil probe has given a usable reading for a day (*zones*): the own balance alone. | A zone's probes have all been missing, stale, stuck or on a low battery for 24 hours. | Check the probes. Watering carries on with the balance. |
| Soil probes and the balance disagree in *zone*: probes *P* mm, balance *B* mm (or *N* mm to spare), for 3 days. … | More than 8 mm apart for 3 days. Nothing stops. | Check the probes (their readings, where they sit), or lower the probe trust. |
| The controller stops a run after *N* min, too soon for passes of up to *M* min … | The controller's own run limit isn't at least a minute above `waits.block_max_min`. | Raise the controller's limit, or lower `waits.block_max_min` ([Troubleshooting](troubleshooting.md)). |

## Repairs

**Settings → System → Repairs** lists a Sprink-O-Matic issue for each input that can't work ([F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale)):

*entity* is its name, or its id when it has none, as one that doesn't exist (up to 2026.12.9 it is always the id).

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: *entity* doesn't exist | An input is set to an entity Home Assistant doesn't know (removed or renamed). That input uses its fallback meanwhile. | Set it again in the options, or bring the entity back. |
| Sprink-O-Matic: *entity* is disabled | The input's entity is disabled, so it is never read. | Enable it, or pick another entity in Configure. |
| Sprink-O-Matic: *entity* has no hourly forecast | The weather entity offers no hourly forecast, which rain (without a rain sensor) and the forecast hold are read from. | Pick a weather entity with an hourly forecast. |
| Sprink-O-Matic: *entity* has no run-time number | In Live, that zone's valve is closed only by Home Assistant at the pass's end ([In Live](controller.md#in-live)). | Give the zone its run-time number, and keep the controller's own run limit set. |
| Sprink-O-Matic: *entity* keeps no statistics | An hourly input's sensor has no state class, so every hour of it is missing. | Pick a sensor with a state class, or give it one. |

A setup or a night that failed ([F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent)). These can't be dismissed: Home Assistant's Ignore is undone.

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: watering doesn't run | The night can't start. It says since which night, and why, as the alert does. | As for the alert. It goes when a night runs its first step. |
| Sprink-O-Matic: a night couldn't go on | A night started, and then its steps failed. | The same. It goes when a night has watered and ended without it. |
| Sprink-O-Matic: stored settings can't be used | It names each. When watering rests on one, nothing is watered, and the rest goes on with the settings that last worked; when none does, watering goes on. Since 2026.12.10. | Set them in **Settings** or Configure, and save. The mode you had comes back by itself. To have it stay Off instead, press **Leave it Off** beside the warning on the panel, or choose Off with `select.select_option`; the repair then says so. |
| Sprink-O-Matic: something saved couldn't be read | It names the part that was empty or damaged, and starts over: the mode, how dry each zone is (worked out again from the station's last 30 days), when each zone was last watered, the water and the money used, the tank's level, the last nights, the valves it had opened, the pauses and skips. Watering rests on these, so the mode is Off. For the rest (what the meters and the soil probes taught, the last days' weather, the notices), watering goes on. Since 2026.12.10. | Look at what the panel shows now, press **Tank full** when the tank is full, and choose the mode again. When watering goes on, there is nothing to do: ignore it. A backup from before has the old figures. |
| Sprink-O-Matic couldn't start | Stored settings that can't be used, with none kept that worked, stop the integration, so nothing is watered. It names every one. The integration's own line in **Devices & services** says which too. | Open Configure: it names what it can't use and leaves it out. Set what you need, and save (up to 2026.12.6 Configure doesn't open on them: restore a backup from before). If a newer release stored them, you can install that release again instead. |

These warnings are repairs too. Each can be ignored. They are also lines on the panel's main page, and dismissing one, with Home Assistant's **Ignore** or the panel's **Dismiss**, is for good: it moves to the panel's **Dismissed warnings**, where its entry keeps the latest figures and **Restore** brings it back. The exceptions: "a night reached the absolute maximum" asks again each night, the settings' coverage can come back (below), and the tank's sensor comes back at its next failure ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)).

The absolute maximum per night (`night.max_l`, [F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget)):

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: the absolute maximum per night is under the zones' minimum doses | A night can never give every zone a proper watering. | Raise it in Configure → Budget, or ignore it. |
| Sprink-O-Matic: the absolute maximum per night is under a zone's minimum dose | The largest zone can never get a proper watering. | Raise it, or ignore it. |
| Sprink-O-Matic: the absolute maximum per night is more than the window can give | It can never bind, so it guards nothing. | Lower it, or ignore it. |
| Sprink-O-Matic: a night reached the absolute maximum | An error: a wrong setting, or a bug. One per night. | Check the budget, the doses and the night's trace. |

The others:

| Repair | Meaning | What to do |
|---|---|---|
| Sprink-O-Matic: a long dry spell at *zone* | "Extreme" is on for the watched zone ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). It never changes a setting. | If the budget holds its watering back: Force full in the panel, or more importance for the zone in Configure. Or dismiss it. |
| Sprink-O-Matic: this month's money is gone | The money left doesn't pay a proper watering ([F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone)). It stands whatever `notify_gone` says. | Force full in the panel waters anyway; or wait for the next billing month. |
| Sprink-O-Matic: a price of the tariff is lost | A price was saved as `inf` (up to 2026.12.4), or is no price at all ([F-061](../features/money-and-tank.md#f-061-tariff)). The money pays for no water that needs it, and the costs that need it are unknown. | Type it again in Configure → Tariff, where it shows as `?`. Dismissed, it warns again when another price is lost, or one is lost again after it was typed. |
| Sprink-O-Matic: the settings can't water a hot day in full | An average day of the hottest month doesn't fit the window, or the tank's fill (D-61). Changing the settings past the form's warning dismisses it already; a new installation is warned from day one. Dismissed, it comes back if coverage falls 10 points or more below what it was then (dismissed at 70%: at 60%, not at 65%). At 100% it leaves the dismissed list, and a later shortfall is a new warning. | Lengthen the window, or check the tank's fill. |
| Sprink-O-Matic: the window is too short for what the zones need | With money no limit, more than half of the last 14 nights that owed water would still have ended short, because the window closed first ([F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost)). No budget reaches full coverage like that. | Lengthen the window, or shorten the rests between passes. Or dismiss it: a shortfall may be your choice. |
| Sprink-O-Matic: the wind limits leave too little calm for what the zones need | The same, waiting for the wind to drop. One zone with a strict limit of its own is enough. | Raise the limits in the Waits form, or the zone's own in the Zones form, or lengthen the window. Or dismiss it. |
| Sprink-O-Matic: the tank fills too slowly for what the zones need | The same, waiting for the tank. | Check the tank's fill, or lengthen the window. Or dismiss it. |
| Sprink-O-Matic: the absolute maximum is under what the zones need | The same, cut by the absolute maximum per night. | Check the absolute maximum in the Budget form. Or dismiss it. |
| Sprink-O-Matic: *zone* is left drier on short nights | On 6 or more of the last 10 short nights the zone was left drier, counting its importance, than the others ([F-067](../features/money-and-tank.md#f-067-advice-on-the-zones-split)). It never changes the setting. | Raise its importance in Configure → Zones to the one suggested, or dismiss it. |
| Sprink-O-Matic: *zone*'s flow changed | 3 of its last 5 measured runs were far from its usual flow ([F-214](../features/planned-night.md#f-214-meters)). The flow is being learned again; the repair goes once it has 20 measured runs. | Check for a broken pipe or a blocked or changed sprinkler. Or dismiss it. |
| Sprink-O-Matic: *zone*'s meter isn't reporting | In the zone's last 3 runs or more the meter was unavailable, didn't move, or read what no pipe can deliver ([F-214](../features/planned-night.md#f-214-meters)). They counted its flow × the minutes; watering goes on. | Check the meter, and that water reaches the zone. It goes with the next measured run. |
| Sprink-O-Matic: *zone*'s meter and estimate disagree | The meter says a flow more than `meter_factor` (1.5) times under or over the zone's `estimate_lpm` ([F-214](../features/planned-night.md#f-214-meters)). A reading that is too low is not believed: it would water for too long. | Time a run by hand, then correct the meter (its pulse factor or unit) or the estimate. |
| Sprink-O-Matic: *zone* needs an estimated flow | The zone has a water meter, its own or the supply's, but no `estimate_lpm`. Nothing tells whether the meter is right, so the zone isn't watered ([F-214](../features/planned-night.md#f-214-meters)). | Time a run by hand and set the zone's `estimate_lpm`. |
| Sprink-O-Matic: the tank may not be filling | For 3 nights in a row or more, a tank with a supply meter before it wasn't counted full again: the meter saw no refill, or only refills under half of what the zones are reckoned to have drawn ([F-073](../features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter)). The watering is held while the count is at the reserve. | **Look at the tank first:** if it isn't filling, the pump can run dry. Select Off until it is repaired. If it is full, correct the zones' `estimate_lpm` or the house's `house_lph`, whichever is too high, and press **Tank full**, both ([When the tank's count is stuck](setup.md#when-the-tanks-count-is-stuck)). The repair goes with a refill that brings enough. |
| Sprink-O-Matic: the tank is in fallback mode | The tank's sensor failed: for 15 minutes or more it is unavailable, or the tank must have refilled and the sensor didn't show it: the zones drew twice what is used before the float opens (or 30% of the tank, with that setting empty), or the count is at the reserve. The count goes on from the last reading as if there were no sensor, refilled at `fill_lpm`, and so does the watering ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). A sensor that merely has nothing new to report isn't warned about. | **Look at the tank first:** if it isn't filling, the pump can run dry. Check the sensor. To have the watering held whenever the sensor is silent, leave `tank.fill_lpm` empty. It goes when a sensor counts again. Dismissed, it comes back at the next failure. |
| Sprink-O-Matic: no sensor counts the tank | The tank's sensor is unavailable, or it is silent and the count is at the reserve, for 15 minutes or more. Nothing refills the count without it (there is no fill rate), so the watering ends at the reserve ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Look at the tank, then at the sensor. If the tank is full, press **Tank full**: that gives one tank more. It goes when a sensor counts again. Dismissed, it comes back at the next failure. |
| Sprink-O-Matic: the tank's sensor went silent on a low reading | As above, but a fill rate is set and the last reading was so low that the tank should have been filling. It isn't assumed to fill ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Look at the tank: if it isn't filling, the pump can run dry. If it has water, press **Tank full** to carry on by the fill rate. |
| Sprink-O-Matic: the tank's level sensor is ignored | **Tank full** was pressed while the level sensor read far less. It can't be dismissed: Home Assistant's Ignore is undone ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | In the panel, **Tank settings** beside the warning: remove the sensor, or fix it and save. In Configure, remove it in **Inputs**, or fix it and save **Tank and meters**. |
| Sprink-O-Matic: the tank's ignored sensor seems to work again | The ignored sensor moved, and agrees with the count ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). | Save **Tank and meters**, in the panel's Settings or in Configure, changed or not. |

**The weekly reminder:** once a week (Wednesday 09:00 by default, `notices.weekly_day` and `notices.weekly_at`), when any of these is not dismissed, one notification goes to the notify action set with the inputs (the safety message's), with a link to the panel. Not in Off.

They are checked when Home Assistant has started and every hour, and clear by themselves once fixed.

## In Home Assistant's log

These appear in **Settings → System → Logs**, in English:

| Line | Meaning |
|---|---|
| `a price of the tariff is lost: type it again in Configure → Tariff …` | The repair of the same name says it too ([Repairs](#repairs)). |
| mode *X* is not in this build; back to off | The saved mode isn't offered by the installed release (for example after going back to an older one). The mode is set to Off. |
| hourly balance failed; it catches up next hour | Reading the statistics failed. The next hour catches up the missed hours. |
| tonight's plan failed; it is tried again next hour | The plan couldn't be made. Everything else carries on. The error below it says why, often a setting (see [Troubleshooting](troubleshooting.md)). |
| valve action refused in mode … | Something asked for a valve outside Live, and was refused. It shouldn't appear; please report it. |
| Open of … failed / Close of … failed | In Live, the call to the valve (or its run-time number) failed; the error follows. The night then sees the valve not open, or not closed, and acts on it. |
| The safety message to … failed | The notify action set for the safety message failed; the error follows. Nothing else changes. |
