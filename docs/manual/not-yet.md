# Not yet

What Sprink-O-Matic doesn't do yet, in two parts: what is **finished and comes with the next release**, and what is **not built**. Plans can change.

## Merged, not in 2026.12.3 yet

Built and tested on `main` after 2026.12.3. The other pages of this manual mark these with **Not in 2026.12.3 yet**.

| What | Feature |
|---|---|
| **Water supply: unlimited or a tank.** Unlimited by default. A tank is counted by a level sensor, a fill flow sensor or a fixed fill rate. In 2026.12.3 there is always a tank, counted by a fixed rate. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |
| **A check that your settings can water the garden**: a repair when the window or the tank can't deliver an average day of the hottest month. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |
| **Advice on a zone's weight**: a repair when short nights keep leaving a zone drier than its weight asks. | [F-067](../features/money-and-tank.md#f-067-advice-on-the-zones-split), [F-215](../features/planned-budget.md#f-215-show-the-advice) |
| **Warnings dismissed for good**, one list of them in the panel with Restore, and a weekly reminder of those not dismissed. The notice that the month's money is gone is a repair too. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views), [F-066](../features/money-and-tank.md#f-066-extreme-dry-spell), [F-212](../features/planned-night.md#f-212-notifications), [F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone) |
| **[Water meters](setup.md#water-meters)**: each run's litres, the house's month and a tank's refills measured instead of estimated. | [F-214](../features/planned-night.md#f-214-meters), [F-073](../features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) |
| **More on the panel's pages**: tonight's limit, the split and the warnings. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| **Soil probes carry a zone through missing rain figures**: a zone whose probes say it is due waters when rain totals are unknown; the others wait. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes) |
| **Another integration's water balance as a soil probe** (a sensor in mm), with nothing to learn. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes) |

## Decided, not built

| What | Feature |
|---|---|
| A watering someone else does during the night lowers what is still owed. | [F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night) |
| **Wind limits per zone**: a zone more exposed than the rest, or with fine spray, may have its own wind and gust limits; a zone left empty follows the general ones. | [F-035](../features/passes-and-safety.md#f-035-wind) |
| **Budget versus need**: how much of the zones' need your budget covers, shown as a plain fact, and what budget would meet all of it, or 80% of it. | [F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost) |
| **A summary notification** of what happened, at the month's end or also mid-month. | [F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened) |
| **The panel's settings view**: every setting, changed from the panel. Until then, use **Configure**. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| **Soil and sprinkler type**, optional, only to suggest values in help texts (such as the run before a soak): they change nothing the integration does. | [F-235](../features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only) |

## Proposed, not decided

None: every proposal has been decided.

## Parked

| What | Feature |
|---|---|
| Alternating zones pass by pass. | [F-208](../features/planned-night.md#f-208-alternate-zones-pass-by-pass) |
| Other ways to size waterings (fixed minutes, a minimum gap of several nights). | [F-218](../features/planned-budget.md#f-218-other-dose-policies) |
| Rain detected per zone, for a rain sensor that sits in one zone's spray. | [F-229](../features/planned-inputs.md#f-229-rain-detected-per-zone) |
