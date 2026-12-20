# Not yet

> **None of this is in release 2026.12.0.** It is listed so you know what is coming or being discussed. Plans can change, and *proposed* items may never be built.

## Decided, not built

| What | Feature |
|---|---|
| **A panel of its own** in the sidebar: a simple view of tonight, the zones, the month and the tank with the everyday actions; an advanced view with every setting; a debug view with the trace and the inputs' ages. | [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views-decided-in-part-d-45) |
| **Live**: opening and closing the valves itself, through the controller, with Live offered in the Mode select. | [F-082](../features/modes-and-reporting.md#f-082-live), [F-210](../features/planned-night.md#f-210-actuator-decided-b4-released-in-2026122) |
| In Live, stopping the night if another valve opens during one of its passes, or in the short gap between two zones. | [F-211](../features/planned-night.md#f-211-another-valve-opens-during-our-pass-decided-b4-d-53-released-in-2026122) |
| In Live, stopping if a valve it opened never reports open, and making sure its valve closes: switched off again every 30 seconds for 2 minutes, then the night stops. | [F-051](../features/passes-and-safety.md#f-051-valve-that-never-opens), [F-052](../features/passes-and-safety.md#f-052-our-valve-closes) |
| **Events and a safety message**: what happens, as events on the bus in every mode, with a blueprint that sends them with the actions you choose; and, in Live, one optional plain-text message for a restart, a night stopped and an alert ([Events](events.md)). | [F-212](../features/planned-night.md#f-212-notifications-decided-b4-d-51-d-52-released-in-2026122) |
| **Force irrigate** (built, not released): "now" and "tonight" buttons, force and force full, through rest nights, rain and wind and past the month's budget, with a sensor per button showing what it would water ([Force irrigate](force.md)). | [F-233](../features/planned-night.md#f-233-force-irrigate-decided-d-55-d-56-built-not-released) |
| A watering someone else does during the night lowers what is still owed. | [F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night-decided-b4-not-built) |
| **Water meters**: measured flows and tank refills, replacing estimates. | [F-214](../features/planned-night.md#f-214-meters-decided-b5), [F-073](../features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) |
| **Blocks**: continuous watering up to a maximum of your own, always filled to the maximum, with zones following one another after a short gap (30 seconds by default) and the long wait only after a block. | [F-204](../features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43-d-60-released-in-2026121), [F-205](../features/planned-night.md#f-205-full-blocks-first-decided-d-32), [how it works](blocks.md) |
| **Joining**: a zone that is nearly due (80% of its due mark by default, a setting) is watered on a night another zone waters. | [F-203](../features/planned-budget.md#f-203-join-rule-decided-d-33-d-50) |
| **Raining now, checked against measured rain**: the on/off rain sensor makes the night wait only when a rain rate or a rising rain total also shows rain (at least 0.2 mm/h by default), so sprinkler spray on the sensor doesn't stop a night. | [F-036](../features/passes-and-safety.md#f-036-raining-now) |
| **Rest nights**: how many nights a zone rests after watering, 1 by default (today's fixed rule), 0 to let it water every night it is due; one number for all zones, which a zone can override. | [F-005](../features/watering.md#f-005-not-two-nights-running) |
| **Wind limits per zone**: a zone more exposed than the rest, or with fine spray, may have its own wind and gust limits; a zone left empty follows the general ones. | [F-035](../features/passes-and-safety.md#f-035-wind) |
| **One choice for making the month's money last**: a nightly limit with the nights counted from the waterings expected (the new default) or from the calendar, or today's pacing. Never two at once. | [F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28), [F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) |
| **Budget gone** (built, not released): a notification when the month's money runs out, opening Force full, at most twice a month; and a suggestion when a long dry spell begins. (The top-up planned earlier is dropped: Force full replaces it, [F-231](../features/planned-budget.md#f-231-top-up-for-the-month-dropped-folded-into-force-full-f-233-d-56).) | [F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone-decided-d-38-d-46-d-60-built-not-released) |
| **One money pool** for all zones, replacing per-zone money shares. Built, not released. | [F-202](../features/planned-budget.md#f-202-remove-money-shares-one-pool-decided-d-27) |
| **A nightly limit calculated from the budget**: about the money left over the watering nights left, with a little room to catch up (at most 20 % and at most 20 minutes more), and a mandatory absolute maximum per night with a default. Built, not released; the details not decided are listed as writer's defaults. | [F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28) |
| **A short night split by need**: the driest zone first until the zones are level, with a weight per zone (equal by default) that leaves a more important zone less dry. Built, not released. | [F-201](../features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30), [how it works](short-nights.md) |
| The irrigation window of your choice: a start and an end each at a clock time or before or after sunrise or sunset, and a window that runs from one day into the next. | [F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice-decided-d-25-d-40) |
| Soil moisture probes: one setting, **probe trust** (80% by default), blends what the probes say with the built-in balance; 0% only shows them, 100% uses them alone. Each zone may override it; a zone left empty follows the general value. Each probe learns its soaked and dry readings first. Built, not released: see [Soil probes](setup.md#soil-probes). | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60) |
| Easier setup: the site from Home Assistant's home location, help text on every input, safe and visible fallbacks for missing or unavailable sensors, and form fields instead of YAML. Some details are still proposed. | [F-222](../features/planned-inputs.md#f-222-the-site-defaults-to-home-assistants-home-location-decided-d-42)–[F-226](../features/planned-inputs.md#f-226-every-setting-has-a-form-field-decided-d-42) |
| Repairs and alerts naming the input that is missing. | [F-224](../features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale-decided-in-part-d-42) |
| **Budget versus need**: how much of the zones' need your budget covers, shown as a plain fact (for the month so far, the month projected and a normal year), and what budget would meet all of it, or 80% of it, worked out after each night and at midday. A warning says when the window, the tank's fill or the absolute maximum, not money, keeps full coverage out of reach. With it, a summary notification of what happened, at the month's end or also mid-month. | [F-228](../features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost-decided-d-34-d-60), [F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened-decided-d-60-not-built) |
| **Water supply: unlimited or a tank.** Unlimited by default. A tank needs at least one of: a level sensor (litres or %), a fill flow sensor (full when the flow stops), or a fixed fill rate. | [F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited-decided-d-60) |
| **Zone keys by number**: a zone's key becomes internal (`zone_1`, `zone_2`, …), never shown or edited, and every zone needs a name. Renaming a zone's key isn't possible; remove the zone and add it again. | [F-225](../features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration-decided-d-60) |
| **Soil and sprinkler type**, optional, only to suggest values in help texts (such as the run before a soak): they change nothing the integration does. | [F-235](../features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only-decided-d-60-not-built) |
| Measured rain alone makes the night wait when no raining flag is set. | [F-036](../features/passes-and-safety.md#f-036-raining-now) |
| With usable soil probes, missing rain figures no longer stop automatic watering. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60) |
| Another integration's water-balance sensor can be picked as a probe input. | [F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60) |
| The overspray credit (`overspray_to`, `overspray_pct`) is removed. | [F-023](../features/watering.md#f-023-overspray-credit) |
| The rest of "design E": watering again the night after a night cut short. | [F-207](../features/planned-budget.md#f-207-next-night-after-a-capped-night-decided-d-58) |
| Showing the advice to raise a zone's weight when short nights keep leaving it drier than its weight asks. | [F-215](../features/planned-budget.md#f-215-show-the-advice-decided-d-58-not-built) |

## Proposed, not decided

None: every proposal has been decided.

## Parked

| What | Feature |
|---|---|
| Alternating zones pass by pass. | [F-208](../features/planned-night.md#f-208-alternate-zones-pass-by-pass-parked) |
| Other ways to size waterings (fixed minutes, a minimum gap of several nights). | [F-218](../features/planned-budget.md#f-218-other-dose-policies-parked) |
