# Not yet

What Sprink-O-Matic doesn't do yet. Plans can change.

## Merged, not in 2026.12.11 yet

| What | Feature |
|---|---|
| On the night the clocks change, a watering under way keeps its own minutes. In 2026.12.11 and before, where clocks go back, one that is running at that moment stays open an hour longer in Live, unless the controller's own timer closes it first; where they go forward, it is closed early. The rain of the last hour, the mean wind and the plan's times are right that night too, and the tank's count no longer has an hour of the house's use too much or too little. | [F-001](../features/watering.md#f-001-night-window) |
| The station's figures are read where the clocks are a half or a quarter of an hour off UTC's, as in India, Nepal, South Australia or Newfoundland. In 2026.12.11 and before none is read there: the balance goes by the month's normal, rain never counts, the alert about missing rain stays on, and so **nothing is watered automatically**, even in Live. After the update they count from then on, and the alert ends about a day later; nothing has to be set up again. **An install left in Live there then starts to water by itself** ([Update](install.md#update)). | [F-003](../features/watering.md#f-003-missing-station-hours) |
| In the settings, on a wide screen in Home Assistant's phone app, the bar with **Save** is above the phone's own bar. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| A soil probe calibrates itself from every hour that the soil dries, and counts within days, in part at first. Where the past is kept it does so at once, from up to 90 days of it. One that can't tell how dry the soil is is left out. In 2026.12.11 and before it learned two readings, a soaked and a dry one, and where it rains often the dry one never came; both were taken too soon, so the probe said that the soil was drier than it was. Those are dropped with the update; readings you typed stay. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes) |
| The panel says whether each soil probe counts, in full or in part, what it waits for, how far it is and about when it gets there, its soaked and dry readings, and how they are worked out. In 2026.12.11 and before it only says "used; still learning", though such a probe isn't used. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes) |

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
