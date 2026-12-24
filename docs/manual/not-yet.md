# Not yet

What Sprink-O-Matic doesn't do yet, in two parts: what is **finished and comes with the next release**, and what is **not built**. Plans can change.

## Merged, not in 2026.12.4 yet

Built and tested on `main` after 2026.12.4. The other pages of this manual mark these with **Not in 2026.12.4 yet**.

| What | Feature |
|---|---|
| **The settings' coverage as a whole percent, rounded down**: 99.6% shows as 99%, and the 10 points that bring a dismissed warning back are counted between the figures shown. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |
| **What someone else waters** is watering done, and costs irrigation nothing: it lowers the zone's dryness and what the night still owes it, and counts towards neither the night's limit nor the budget, at any hour. Up to 2026.12.4 its cost counts in the month and the 12 months. | [F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night) |
| **The panel's pages have addresses**, and Back (the browser's, or the phone's back gesture) goes to the panel's first page, as its arrow does, instead of leaving the panel. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) |
| **The panel's settings**, all of them, for administrators. A warning that a setting settles has a button to its page. The panel stays open while the integration reloads. | [The settings](panel.md#the-settings) |
| **Saving settings asks first**, from the panel and from Configure, when it is watering or a force is set for later, which a change cancels. Configure opened before a change stored elsewhere no longer undoes it: it says so, and saves nothing. | [Changing anything later](setup.md#changing-anything-later) |
| **The *Probe trust* number entity is removed.** Its value is kept, and is set in the panel's settings or in Configure → Soil probes. An automation or a card that used it must go. | [`probes`: soil probes](setup.md#probes-soil-probes) |
| **Wind limits per zone**: a zone more exposed than the rest, or with fine spray, may have its own wind and gust limits; one left empty follows the general ones. A zone the wind holds lets the next one go first. | [F-035](../features/passes-and-safety.md#f-035-wind) |
| **Soil and sprinkler type**, optional: with them, the Waits page says how long a zone can typically water before a pause. They change nothing the integration does. | [F-235](../features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only) |
| **A night that fails is never silent**: when an error or a stored setting stops the nights, or the setup, the Alert, a repair and the panel say that watering doesn't run, and why. Before, only the log did. | [F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent) |
| **Free water**: a price of 0, or a budget no one could use up, no longer stops a night; the money then sets no limit. | [F-061](../features/money-and-tank.md#f-061-tariff) |
| **[Budget and need](budget-need.md)**: how much of the zones' need your budget covers, shown as a plain fact, what budget would meet all of it or 80% of it, and a repair when the window, the wind limits, the tank or the absolute maximum keeps full coverage out of reach. | [F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost) |
| **A tank with a fixed fill rate and no float band** refills as soon as water is drawn, in Live too. Before, only the **Tank full** button filled it. | [F-071](../features/money-and-tank.md#f-071-assumed-float-refill) |
| **The simulator with a tank that has no float band or no fixed fill rate**: it refills at the rate alone, or is left out, and the report says so. Before, it emptied once and nothing was watered after. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) |
| **A tank sensor that failed** (unavailable, or silent though the tank must have refilled): the tank goes on in fallback mode, counted by its fill rate, with the float band empty too (before, the count then held). A repair, the panel, the alert, the logbook and the night's and the month's summaries say so: the count is assumed, and the pump can run dry. With no fill rate, or when the level sensor last read low, they say that the watering ends at the reserve; after a low reading, **Tank full** carries on by the fill rate. Pressed while the level sensor still reads far less, **Tank full** makes the integration ignore that sensor until you save **Tank and meters**, in the panel's Settings or in Configure, with a warning that stays. Until the sensor failed the count holds, and any new reading counts at once: a level that didn't move for 10 minutes of watering is trusted again as soon as it does, not only the next night. The wait "tank refilling" is now "not enough water in the tank". | [F-071](../features/money-and-tank.md#f-071-assumed-float-refill) |
| **A dry run with a tank counted by a sensor** no longer stops watering after a night or two, and its evening plan shows the whole night. | [F-072](../features/money-and-tank.md#f-072-dry-runs-own-tank) |
| **A summary of the month**: the waterings, the money, how much of the need was covered and anything unusual, as an event the blueprint sends, at the month's end, also mid-month, or never. | [F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened) |
| **Home Assistant 2026.11.0 or newer is needed.** Up to 2026.12.4, 2026.10.0 is enough. | [Install](install.md#what-you-need) |

## Decided, not built

| What | Feature |
|---|---|

## Proposed, not decided

None: every proposal has been decided.

## Parked

| What | Feature |
|---|---|
| Alternating zones pass by pass. | [F-208](../features/planned-night.md#f-208-alternate-zones-pass-by-pass) |
| Other ways to size waterings (fixed minutes, a minimum gap of several nights). | [F-218](../features/planned-budget.md#f-218-other-dose-policies) |
| Rain detected per zone, for a rain sensor that sits in one zone's spray. | [F-229](../features/planned-inputs.md#f-229-rain-detected-per-zone) |
