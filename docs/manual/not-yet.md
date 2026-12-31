# Not yet

What Sprink-O-Matic doesn't do yet. Plans can change.

## Merged, not in 2026.12.9 yet

| What | Feature |
|---|---|
| The alert of a forced *now* that gave up stays until the next night begins, also when it gives up just before the window opens: that night doesn't water then ([Force irrigate](force.md#now-and-tonight)). | [F-233](../features/planned-night.md#f-233-force-irrigate) |
| A whole number in the settings is stored, and shown in the YAML, as it was typed: 8, not 8.0. | [F-226](../features/planned-inputs.md#f-226-every-setting-has-a-form-field) |
| On **Costs**, the 12 months' figures have "about" before them when any of those months is worked out, and only then: they followed this month's mark. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| The logbook and the repairs call a soil probe, or an input's entity, by its name instead of its id. | [F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale) |
| The panel writes every number, sum of money, date and time as your Home Assistant profile says, and money in your Home Assistant's currency, with its decimals or as many as you choose ([`home.decimals`](setup.md#home-the-figures-on-the-panels-home)). The sensors of money show decimals too, unless you gave them a display precision. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| The month's summary and the notice that the month's money is gone say no sum of money. The panel has them, and the event's data. | [F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened) |
| A zone with more water than it needs says how much it has to spare ("3 mm to spare"), instead of a negative deficit. | [F-002](../features/watering.md#f-002-soil-water-balance-the-deficit) |
| Home has the last rain and the last watering, and each zone its own last watering in view ([Home](panel.md#home)). | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| After a start, a night that would begin and the repairs about an entity wait up to 5 minutes for the sensors to answer ([Restarts](modes.md#restarts)). | [F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale) |
| The hour of a restart is counted once the recorder has it, instead of as one without data. | [F-003](../features/watering.md#f-003-missing-station-hours) |
| A removed zone's entities go from Home Assistant, its water stays under its name, and a page open on it goes back to the list. | [F-225](../features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration) |
| A stored setting, or a part of what was saved, that is empty or can't be read is named in a repair and on the panel. The rest goes on, and nothing is watered on it ([Repairs](messages.md#repairs)). | [F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent) |

## Decided, not built

None: everything decided is built.

## Proposed, not decided

None: every proposal has been decided.

## Parked

| What | Feature |
|---|---|
| Alternating zones pass by pass. | [F-208](../features/planned-night.md#f-208-alternate-zones-pass-by-pass) |
| Other ways to size waterings (fixed minutes, a minimum gap of several nights). | [F-218](../features/planned-budget.md#f-218-other-dose-policies) |
| Rain detected per zone, for a rain sensor that sits in one zone's spray. | [F-229](../features/planned-inputs.md#f-229-rain-detected-per-zone) |
