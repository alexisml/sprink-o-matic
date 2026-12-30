# Not yet

What Sprink-O-Matic doesn't do yet. Plans can change.

## Merged, not in 2026.12.8 yet

| What | Feature |
|---|---|
| On Home, the water is called "Water planned for tonight", and "Water tonight" while a night runs. Each zone's marks have "Last 7 days" over them, and what opens the chart is called "See more: the deficit in a chart". | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| A simulation gives its report only to who runs it: nothing is stored. The update removes `sensor.sprink_o_matic_simulation`, the last report it showed and the action's field `traces`, and the action must be asked for its response. | [F-217](../features/planned-budget.md#f-217-simulator) |
| A simulation's report has each day's rain, one reason for each night, what each night did in words and the deficit each zone waters at, and counts a night across midnight once, in `nights_watered` and in `days_watered`. On a day whose clocks change it counts the station's missing hours right: 23 or 25 hours, not 24. | [F-217](../features/planned-budget.md#f-217-simulator) |
| A simulation that starts inside a billing month says so in its notes: it has that whole month's money. | [F-217](../features/planned-budget.md#f-217-simulator) |
| A simulation's report has a code of the settings behind it (`made_with`), and `settings_changed` names only the settings that the run really had otherwise: one tried at its default, with none stored, isn't named. | [F-217](../features/planned-budget.md#f-217-simulator) |
| The panel's **Settings** has a second tab inside, **Simulator**: past days replayed with other settings, beside the same days as you have them today, with up to two trials kept to compare, a calendar of what each night did and a chart of the deficit for each result. A trial can be applied to your settings, and undone. | [F-217](../features/planned-budget.md#f-217-simulator) |
| A simulation where more than a fifth of the hours lack some of the station's data says so in a note of its own (`station_gaps_many`, in place of `station_gaps`). | [F-217](../features/planned-budget.md#f-217-simulator) |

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
