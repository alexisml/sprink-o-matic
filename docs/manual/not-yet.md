# Not yet

What Sprink-O-Matic doesn't do yet, in two parts: what is **finished and comes with the next release**, and what is **not built**. Plans can change.

## Merged, not in 2026.12.4 yet

Built and tested on `main` after 2026.12.4. The other pages of this manual mark these with **Not in 2026.12.4 yet**.

| What | Feature |
|---|---|
| **The settings' coverage as a whole percent, rounded down**: 99.6% shows as 99%, and the 10 points that bring a dismissed warning back are counted between the figures shown. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |
| **What someone else waters** is watering done, and costs irrigation nothing: it lowers the zone's dryness and what the night still owes it, and counts towards neither the night's limit nor the budget, at any hour. Up to 2026.12.4 its cost counts in the month and the 12 months. | [F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night) |
| **The panel's pages have addresses**, and Back (the browser's, or the phone's back gesture) goes to the panel's first page, as its arrow does, instead of leaving the panel. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| **Free water**: a price of 0, or a budget no one could use up, no longer stops a night; the money then sets no limit. | [F-061](../features/money-and-tank.md#f-061-tariff) |
| **[Budget and need](budget-need.md)**: how much of the zones' need your budget covers, shown as a plain fact, what budget would meet all of it or 80% of it, and a repair when the window, the tank or the absolute maximum keeps full coverage out of reach. | [F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost) |
| **The simulator with a tank that has no float band or no fixed fill rate**: it refills at the rate alone, or is left out, and the report says so. Before, it emptied once and nothing was watered after. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |

## Decided, not built

| What | Feature |
|---|---|
| **Wind limits per zone**: a zone more exposed than the rest, or with fine spray, may have its own wind and gust limits; a zone left empty follows the general ones. | [F-035](../features/passes-and-safety.md#f-035-wind) |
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
