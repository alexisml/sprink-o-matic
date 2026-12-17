# Not yet

> **None of this is in release 2026.12.0.** It is listed so you know what is coming or being discussed. Plans can change, and *proposed* items may never be built.

## Decided, not built

| What | Feature |
|---|---|
| **Live**: opening and closing the valves itself, through the controller, with Live offered in the Mode select. | [F-082](../features/modes-and-reporting.md#f-082-live), [F-210](../features/planned-night.md#f-210-actuator-decided-b4) |
| In Live, stopping the night if another valve opens during one of its passes. | [F-211](../features/planned-night.md#f-211-another-valve-opens-during-our-pass-decided-b4) |
| In Live, stopping if a valve it opened never reports open, and making sure its valve closes. | [F-051](../features/passes-and-safety.md#f-051-valve-that-never-opens), [F-052](../features/passes-and-safety.md#f-052-our-valve-closes) |
| **Notifications**: when it comes back in Live after a restart, when a night stops, and alerts. | [F-212](../features/planned-night.md#f-212-notifications-decided-b4) |
| A watering someone else does during the night lowers what is still owed. | [F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night-decided-b4) |
| **Water meters**: measured flows and tank refills, replacing estimates. | [F-214](../features/planned-night.md#f-214-meters-decided-b5), [F-073](../features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) |

## Proposed, not decided

| What | Feature |
|---|---|
| A total cap on one night's watering, with per-zone priority weights that split only a shortage, replacing money shares ("design E"). | [F-200](../features/planned-budget.md#f-200-night-cap-proposed-design-e)–[F-207](../features/planned-budget.md#f-207-next-night-after-a-capped-night-proposed-design-e) |
| The dry run and the plan stop where the controller's daily limits would stop a real night. | [F-219](../features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-proposed) |
| The irrigation window of your choice: a start and an end each at a clock time or before or after sunrise or sunset, and a window that runs from one day into the next. | [F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice-proposed) |
| Soil moisture probes that correct and calibrate the built-in balance and suggest better settings over time; or another integration's water-balance sensor in its place. | [F-221](../features/planned-inputs.md#f-221-dryness-from-an-external-sensor-proposed) |
| Easier setup: the site from Home Assistant's home location, help text on every input, safe and visible fallbacks for missing or unavailable sensors, removing an input once set, and form fields instead of YAML. | [F-222](../features/planned-inputs.md#f-222-the-site-defaults-to-home-assistants-home-location-proposed)–[F-226](../features/planned-inputs.md#f-226-every-setting-has-a-form-field-proposed) |
| Showing the advice to pause a zone when money runs short. | [F-215](../features/planned-budget.md#f-215-show-the-advice-proposed) |
| The dry run remembering its own waterings for "watered last night". | DESIGN.md Q-9 |

## Parked

| What | Feature |
|---|---|
| Alternating zones pass by pass. | [F-208](../features/planned-night.md#f-208-alternate-zones-pass-by-pass-parked) |
| Other ways to size waterings (fixed minutes, a minimum gap of several nights). | [F-218](../features/planned-budget.md#f-218-other-dose-policies-parked) |
