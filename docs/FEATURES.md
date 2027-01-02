# Sprink-O-Matic features

Each feature has a stable id (`F-nnn`) for code comments, tests, trace steps and later docs. Ids are never reused. A feature that changes keeps its id, and a feature that is dropped stays listed as **Dropped**.

Every entry has two plain-English parts: a **want** (what the person asks for) and **rules** (one "when …, then …" per line). Below them:

- **Status:** see the legend.
- **Settings:** the setting path in the options object, with its code default.
- **Shows in:** entity, attribute, trace check name, or message key.
- **Tests:** `file::test`. All paths are under `tests/`.

Examples use two neutral zones, *Lawn* and *Verge*, as the tests do.

**Status legend**

| Status | Meaning |
|---|---|
| **Shipped x.y.z** | In every release since that version. "≤ 0.3.0" means it was built in phases B0–B2, before the first installed version (0.3.0); everything up to 0.6.0 is in 2026.12.0, the first public release. A change made later follows with its own version. |
| **Merged, not in x.y.z yet** | On `main` and tested, after the latest release (x.y.z): it comes with the next one. |
| **Built, not wired** | The code and its tests exist in `core/`, but the Home Assistant layer doesn't call it yet. |
| **Decided** | Agreed, not built |
| **Proposed** | Designed, not agreed. |
| **Parked** | Considered and set aside for now. |
| **Dropped** | Won't be built, or was removed. |

The statuses were checked against the code at each release's tag, up to 2026.12.11, and on `main`. "Not covered" means no test checks the feature directly. `tests/test_docs.py` checks that every link and anchor resolves, that every test named exists, and that "not in x.y.z yet" names the latest release, so a release can't go out with these statuses unread.

## Index

| Id | Want | Status |
|---|---|---|
| **When to water** | | |
| [F-001](features/watering.md#f-001-night-window) | Water only at night, finished before sunrise | Shipped ≤ 0.3.0; a pass keeps its minutes as the clocks change: not in 2026.12.11 yet |
| [F-002](features/watering.md#f-002-soil-water-balance-the-deficit) | Know how dry each zone is, hour by hour | Shipped ≤ 0.3.0; rain from the forecast without a gauge 2026.12.1; "to spare" (D-94): 2026.12.10 |
| [F-003](features/watering.md#f-003-missing-station-hours) | Keep counting when the weather station misses hours | Shipped ≤ 0.3.0; the hour of a restart is counted once the recorder has it (D-91): 2026.12.10; where the clocks are part of an hour off UTC's: not in 2026.12.11 yet |
| [F-004](features/watering.md#f-004-due-mark) | Water a zone only once it is dry enough | Shipped ≤ 0.3.0 |
| [F-005](features/watering.md#f-005-not-two-nights-running) | Never water the same zone two nights running | Shipped ≤ 0.3.0; rest nights a setting 2026.12.1 |
| [F-006](features/watering.md#f-006-soil-still-wet) | Skip a zone whose soil sensor says it is still wet | Shipped ≤ 0.3.0 |
| [F-007](features/watering.md#f-007-rain-forecast-hold) | Hold off when enough rain is forecast | Shipped ≤ 0.3.0 |
| [F-008](features/watering.md#f-008-rain-totals-unknown) | Don't water on guesswork when rain totals are unknown | Shipped ≤ 0.3.0; forecast gaps 2026.12.1; with probes, missing rain doesn't block watering (D-60) 2026.12.4 |
| [F-009](features/watering.md#f-009-pause-a-zone-skip-it-tonight) | Pause a zone, or skip it just tonight | Shipped ≤ 0.3.0 |
| [F-010](features/watering.md#f-010-new-install-spin-up) | Start a new install with a sensible dryness | Shipped ≤ 0.3.0 |
| **How much** | | |
| [F-020](features/watering.md#f-020-dose) | Give a dose that follows the dryness, within limits | Shipped ≤ 0.3.0 |
| [F-021](features/watering.md#f-021-flow-sources) | Know each zone's flow, or don't water it | Shipped ≤ 0.3.0 (estimate); meters (F-214) 2026.12.4 |
| [F-022](features/watering.md#f-022-estimated-flag) | Say when numbers rest on an estimated flow | Shipped ≤ 0.3.0; one mark, "about" before the figure (D-74): 2026.12.7. Costs says why (D-76): 2026.12.8 |
| [F-023](features/watering.md#f-023-overspray-credit) | Credit a zone for water another zone throws on it | Shipped ≤ 0.3.0; removed in 2026.12.3 (D-60) |
| [F-024](features/watering.md#f-024-every-real-run-counts) | Count every real valve run, whoever opened it | Shipped ≤ 0.3.0 |
| **Passes and waits** | | |
| [F-030](features/passes-and-safety.md#f-030-passes) | Water in short passes the controller allows | Shipped ≤ 0.3.0; bounded by the integration's own maximum 2026.12.1 |
| [F-031](features/passes-and-safety.md#f-031-one-zone-at-a-time-in-order) | Water zones one at a time, the driest first | Shipped ≤ 0.3.0; the driest first 2026.12.1, times its weight 2026.12.3 |
| [F-032](features/passes-and-safety.md#f-032-no-tiny-leftovers) | Don't start the pump for a tiny leftover | Shipped ≤ 0.3.0 |
| [F-033](features/passes-and-safety.md#f-033-soak-after-every-block) | Wait after every block so the water soaks in | Shipped 0.5.0; factor 0.6.0; after a block instead of every pass 2026.12.1 |
| [F-034](features/passes-and-safety.md#f-034-tank-reserve) | Don't drain the tank below its reserve | Shipped ≤ 0.3.0; only with a tank (F-227) 2026.12.4 |
| [F-035](features/passes-and-safety.md#f-035-wind) | Don't water in wind | Shipped ≤ 0.3.0; limits per zone (D-50) 2026.12.5 |
| [F-036](features/passes-and-safety.md#f-036-raining-now) | Don't water while it is raining | Shipped ≤ 0.3.0; the flag checked against measured rain 2026.12.1; measured rain alone waits 2026.12.3 |
| [F-037](features/passes-and-safety.md#f-037-pause-while-in-use) | Stop and hold while the house needs the water | Shipped ≤ 0.3.0 |
| [F-038](features/passes-and-safety.md#f-038-wait-while-in-use) | Wait while something else is going on | Shipped ≤ 0.3.0 |
| [F-039](features/passes-and-safety.md#f-039-someone-else-is-watering) | Never water over someone else's watering | Shipped ≤ 0.3.0 |
| [F-040](features/passes-and-safety.md#f-040-controller-limit-unknown) | Wait until the controller's limit is known | Shipped ≤ 0.3.0; removed in 2026.12.1 (D-42) |
| [F-041](features/passes-and-safety.md#f-041-waits-counted-once) | Count each waiting minute once, under its first reason | Shipped ≤ 0.3.0; controller unreachable 2026.12.1 |
| **Limits and safety** | | |
| [F-050](features/passes-and-safety.md#f-050-controller-trouble-stops-the-night) | Stop the night when the controller is in trouble | Shipped ≤ 0.3.0; a 15-minute wait first 2026.12.1 |
| [F-051](features/passes-and-safety.md#f-051-valve-that-never-opens) | Stop if a valve we opened never reports open | Shipped 2026.12.2 (Live) |
| [F-052](features/passes-and-safety.md#f-052-our-valve-closes) | Make sure our valve closes | Shipped 2026.12.2 (Live) |
| [F-053](features/passes-and-safety.md#f-053-cut-tonight) | End tonight by hand | Shipped ≤ 0.3.0 |
| [F-054](features/passes-and-safety.md#f-054-mode-change-ends-the-night) | End the night if the mode changes | Shipped ≤ 0.3.0 |
| [F-055](features/passes-and-safety.md#f-055-single-choke-points) | Only one place can open a valve or send a message | Shipped ≤ 0.3.0 |
| [F-056](features/passes-and-safety.md#f-056-restart-safe) | Pick up where it was after a restart | Shipped ≤ 0.3.0 |
| [F-057](features/passes-and-safety.md#f-057-mode-across-restarts) | Keep the mode across restarts, safely | Shipped ≤ 0.3.0; the notice sent (F-212) 2026.12.2 |
| **Money** | | |
| [F-060](features/money-and-tank.md#f-060-monthly-and-yearly-budget) | Stay inside a monthly and a yearly water budget | Shipped ≤ 0.3.0; forced waterings' extra kept apart 2026.12.3 |
| [F-061](features/money-and-tank.md#f-061-tariff) | Price water as the utility bills it | Shipped ≤ 0.3.0; free water 2026.12.5 |
| [F-062](features/money-and-tank.md#f-062-money-shares-between-zones) | Split the month's money between zones | Shipped ≤ 0.3.0; removed in 2026.12.3 by F-202 |
| [F-063](features/money-and-tank.md#f-063-money-pays-a-minimum-dose) | Don't water a zone the money can't pay for | Shipped ≤ 0.3.0; on the one pool (F-202) 2026.12.3 |
| [F-064](features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) | Space waterings out when money is tight | Shipped ≤ 0.3.0; one option of `budget.spread`, not the default, 2026.12.3; the levels' names and texts (D-76): 2026.12.8 |
| [F-065](features/money-and-tank.md#f-065-no-limit) | Switch money limits off when I choose (No limit) | Shipped ≤ 0.3.0; the absolute maximum still applies 2026.12.3; its name (D-76): 2026.12.8 |
| [F-066](features/money-and-tank.md#f-066-extreme-dry-spell) | Notice a long dry spell ("extreme") | Shipped ≤ 0.3.0; a suggestion instead of extreme shares 2026.12.3; dismissed for good (D-62) 2026.12.4 |
| [F-067](features/money-and-tank.md#f-067-advice-on-the-zones-split) | Advice on the zones' split: a higher weight (D-58) | Shipped 2026.12.4 (D-58, D-62) |
| [F-068](features/money-and-tank.md#f-068-plan-cost) | Show what tonight's plan would cost | Shipped 0.4.0 |
| **Tank** | | |
| [F-070](features/money-and-tank.md#f-070-reckoned-tank) | Keep count of the tank without a level sensor | Shipped ≤ 0.3.0; no count with an unlimited supply, and a tank's sensors (F-227) 2026.12.4 |
| [F-071](features/money-and-tank.md#f-071-assumed-float-refill) | Assume the float refills the tank | Shipped ≤ 0.3.0; an empty float band as 0, a tank sensor that failed told, and its fallback mode, 2026.12.5 |
| [F-072](features/money-and-tank.md#f-072-dry-runs-own-tank) | Let a dry run draw from a tank of its own | Shipped 0.3.0; a tank counted by a sensor 2026.12.5 |
| [F-073](features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) | Learn refills and flows from a supply meter | Shipped 2026.12.4 (D-63) |
| **Modes** | | |
| [F-080](features/modes-and-reporting.md#f-080-off) | Off: show what it would decide, do nothing | Shipped ≤ 0.3.0 |
| [F-081](features/modes-and-reporting.md#f-081-dry-run) | Dry run: run the night on paper, in real time | Shipped 0.3.0 |
| [F-082](features/modes-and-reporting.md#f-082-live) | Live: open the valves | Shipped 2026.12.2 |
| **Reporting** | | |
| [F-090](features/modes-and-reporting.md#f-090-plan-before-the-night) | See tonight's plan before the night | Shipped 0.4.0 |
| [F-091](features/modes-and-reporting.md#f-091-last-night) | See what happened last night, per zone | Shipped 0.3.0; told in the past (D-75): 2026.12.8 |
| [F-092](features/modes-and-reporting.md#f-092-debug-trace) | See every reason behind a decision (debug trace) | Shipped 0.5.0 |
| [F-093](features/modes-and-reporting.md#f-093-logbook-in-my-language) | Read the night in the logbook, in my language | Shipped ≤ 0.3.0 |
| [F-094](features/modes-and-reporting.md#f-094-alerts) | Be told when something is wrong or data is missing | Shipped ≤ 0.3.0; the controller, its limit, the window and the probes 2026.12.1; the valves 2026.12.2; a run closed early and the absolute maximum 2026.12.3 |
| [F-095](features/modes-and-reporting.md#f-095-what-it-is-doing-now) | See what it is doing right now | Shipped ≤ 0.3.0 |
| [F-096](features/modes-and-reporting.md#f-096-sensors) | See dryness, water used, money and tank as sensors | Shipped ≤ 0.3.0; the window's times 2026.12.1; the extra cost 2026.12.3 |
| [F-097](features/modes-and-reporting.md#f-097-entity-ids-and-names) | Stable English entity ids, translated names | Shipped ≤ 0.3.0 |
| [F-098](features/modes-and-reporting.md#f-098-diagnostics) | Download a diagnostics dump | Shipped ≤ 0.3.0 |
| [F-099](features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui) | Set it up and change it from the UI | Shipped ≤ 0.3.0; all defaults shown 0.5.0; forms (F-226) 2026.12.1 |
| **Code rules** | | |
| [F-104](features/modes-and-reporting.md#f-104-clean-portable-code) | Keep the code clean and portable | Shipped (tests) |
| **Design E and later** (see the end of this file) | | |
| [F-200](features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget) | A nightly limit calculated from the budget | Shipped 2026.12.3 |
| [F-201](features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling) | A weight per zone: weighted water-filling on a short night | Shipped 2026.12.3 |
| [F-202](features/planned-budget.md#f-202-remove-money-shares-one-pool) | Remove per-zone money shares: one pool | Shipped 2026.12.3 |
| [F-203](features/planned-budget.md#f-203-join-rule) | A nearly-due zone joins a night another zone waters | Shipped 2026.12.3 |
| [F-204](features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum) | Blocks of continuous watering up to a maximum, a short gap between zones | Shipped 2026.12.1; a run the controller ends early 2026.12.3 |
| [F-205](features/planned-night.md#f-205-full-blocks-first) | Full blocks first | Shipped 2026.12.1 |
| [F-206](features/planned-budget.md#f-206-minimum-part) | Never slice a shortage too thin | Shipped 2026.12.3, part of F-201 |
| [F-207](features/planned-budget.md#f-207-next-night-after-a-capped-night) | Water again the next night after a capped night | Shipped 2026.12.3 |
| [F-208](features/planned-night.md#f-208-alternate-zones-pass-by-pass) | Alternate zones pass by pass | Parked |
| [F-210](features/planned-night.md#f-210-actuator) | Drive the valves (actuator) | Shipped 2026.12.2 |
| [F-211](features/planned-night.md#f-211-another-valve-opens-during-our-pass) | Stop the night if another valve opens during our pass, or in the gap between zones | Shipped 2026.12.2 |
| [F-212](features/planned-night.md#f-212-notifications) | Events on the bus, a blueprint, an optional safety message | Shipped 2026.12.2; the weekly reminder (D-62) 2026.12.4 |
| [F-213](features/planned-night.md#f-213-outside-waterings-during-the-night) | Outside waterings: watering done, not in the limit or the budget | Shipped 2026.12.5 (B4, D-66), with writer's defaults |
| [F-214](features/planned-night.md#f-214-meters) | Meters (supply or per zone): real litres, outliers set aside, a wrong or silent meter kept in bounds | Shipped 2026.12.4 (D-63), with writer's defaults |
| [F-215](features/planned-budget.md#f-215-show-the-advice) | Show the advice: a higher weight for an uneven zone | Shipped 2026.12.4, with F-067 |
| [F-216](features/planned-inputs.md#f-216-rename-before-public) | Rename before going public | Dropped 2026-12-17 |
| [F-217](features/planned-budget.md#f-217-simulator) | Simulator | Shipped 2026.12.1; its report kept nowhere, without the sensor (D-78), and its page in the panel (D-81 to D-87): 2026.12.9; reviewing its assumptions is future work |
| [F-218](features/planned-budget.md#f-218-other-dose-policies) | Other dose policies | Parked |
| [F-219](features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan) | The dry run and the plan respect the controller's daily limits | Dropped (D-60): the integration's own absolute maximum binds on paper and in Live |
| [F-220](features/planned-night.md#f-220-the-irrigation-window-of-my-choice) | The irrigation window of my choice | Shipped 2026.12.1; a start or an end by the sun once its time is emptied in the form: 2026.12.7 |
| [F-221](features/planned-inputs.md#f-221-dryness-from-soil-probes) | Dryness from soil probes | Shipped 2026.12.1; a water-balance sensor as a probe (Q-37) and probes over missing rain (Q-90) 2026.12.4; a line learned as the soil dries (D-98), and what a probe still waits for, on the panel (D-97): not in 2026.12.11 yet |
| [F-222](features/planned-inputs.md#f-222-the-site-defaults-to-home-assistants-home-location) | The site defaults to Home Assistant's home location | Shipped 2026.12.1 |
| [F-223](features/planned-inputs.md#f-223-every-input-says-whether-it-is-needed-and-what-happens-without-it) | Every input says whether it is needed, and what happens without it | Shipped 2026.12.1 |
| [F-224](features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale) | Clear, safe fallbacks when an input is missing, unavailable or stale | Shipped 2026.12.1; the repairs name the entity: 2026.12.10; a night waits up to 5 minutes for the sensors after a start (D-91): 2026.12.10 |
| [F-225](features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration) | Every setting can be changed after adding the integration | Shipped 2026.12.1; zone keys by number, a required name 2026.12.3; a removed zone's entities go and its name stays in the books (D-92): 2026.12.10 |
| [F-226](features/planned-inputs.md#f-226-every-setting-has-a-form-field) | Every setting has a form field | Shipped 2026.12.1; Save asks what it does to tonight, and undoes no change made elsewhere (D-68): 2026.12.5; Configure opens on any stored settings, and plainer names (D-74): 2026.12.7; whole numbers stored as typed: 2026.12.10 |
| [F-227](features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited) | Water supply: unlimited by default, or a tank with a level sensor, a fill flow sensor or a fixed fill rate | Shipped 2026.12.4 (D-60, D-61); the coverage shown as a whole percent, rounded down (D-62), 2026.12.5 |
| [F-228](features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost) | Budget versus need: what the budget covers, and what a full or a good budget would cost | Shipped 2026.12.5 (D-34, D-60, D-61) |
| [F-229](features/planned-inputs.md#f-229-rain-detected-per-zone) | Rain detected per zone, when the rain sensor sits in a zone's spray | Parked (a note) |
| [F-230](features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone) | Notification when the month's budget is gone, at most twice a month | Shipped 2026.12.3; a repair too (D-62) 2026.12.4 |
| [F-231](features/planned-budget.md#f-231-top-up-for-the-month) | Top-up for the month, with the counting mode chosen | Dropped (D-56): folded into Force full (F-233); its extra sensor (D-49) built with F-233 |
| [F-232](features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views) | A panel of its own in the sidebar: simple, advanced and debug views | Shipped in part: its data 2026.12.1; the simple and debug views 2026.12.3; design E on its pages, the warnings and the dismissed list (D-62) 2026.12.4. Pages with addresses, and Back, and the settings view with every setting (D-68, D-69): 2026.12.5. Tabs, and the mode in the settings (D-70), and the UX protocol on Home Assistant's own elements (D-71): 2026.12.6. The tab Costs, with the month's water (D-72), Home at a glance (D-73), and plainer words (D-74): 2026.12.7. A day's sentence on hover, and the chart under 0% (D-75): 2026.12.8. What the water and the last days are called (D-77): 2026.12.9; a mark of their own for the 12 months (D-76): 2026.12.10; every figure as Home Assistant writes it for the user, and the last rain and the last watering on Home (D-95): 2026.12.10; on a phone, the bars where Home Assistant's own are: 2026.12.11; the bar with Save above a phone's own bar on a wide screen: not in 2026.12.11 yet |
| [F-233](features/planned-night.md#f-233-force-irrigate) | Force irrigate: now or tonight, force or force full | Shipped 2026.12.3; a now that gives up just before the window uses up that night: 2026.12.10 |
| [F-234](features/planned-budget.md#f-234-summary-notification-of-what-happened) | A summary notification of what happened, at the month's end or also mid-month | Shipped 2026.12.5 (D-60); no sum of money: 2026.12.10 |
| [F-235](features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only) | Soil type and sprinkler type, for suggestions only | Shipped 2026.12.5 (D-60) |
| [F-236](features/planned-night.md#f-236-a-night-that-fails-is-never-silent) | A night that fails is never silent | Shipped 2026.12.5; something stored that can't be used is named and the rest goes on (D-93): 2026.12.10 |

**Counts,** each feature once, by the first word of its status:

| Status | Count | Ids |
|---|---|---|
| Shipped | 90 |  |
| Shipped in part | 1 | F-232 |
| Shipped (tests) | 1 | F-104 |
| Merged | 0 |  |
| Built, not wired | 0 |  |
| Decided | 0 |  |
| Proposed | 0 |  |
| Parked | 3 | F-208, F-218, F-229 |
| Dropped | 3 | F-216, F-219, F-231 |

A feature counts as shipped once its main part is in a release; what of it is merged later, or decided and not built, is in its row. F-023, F-040 and F-062 count as shipped, though later releases removed them. F-021's meter part came with 2026.12.4.

### Roadmap: what was built, and what is left

The order the owner's decisions were taken up in, and what is left. The order of what is left is a suggestion, **not a decision**.

| # | What | Features | Status | Why here |
|---|---|---|---|---|
| 1 | Safe inputs and fallbacks; rain from a sensor or the forecast; the integration's own run limit; the controller wait | F-223, F-224, F-040, F-050, F-030 | Shipped 2026.12.1 | Everything after builds on it. |
| 2 | Easier setup: site from Home Assistant, change everything later, form fields | F-222, F-225, F-226 | Shipped 2026.12.1; the zone keys 2026.12.3 | Every later row adds settings; with the forms first, each arrives with its field. |
| 3 | Rest nights a setting; raining now only with measured rain | F-005, F-036 | Shipped 2026.12.1 | Small and independent; the rain rule was needed before Live. |
| 4 | The panel, first part: a simple view with the everyday actions, and a debug view | F-232 (stages 1–3) | Shipped 2026.12.3 | Reads what the sensors already carry, and lets the nights of the later rows be checked by eye. |
| 5 | Blocks: chained zones, a short gap, the long wait after a block | F-204, F-205 | Shipped 2026.12.1 | Before Live, so Live drives the final shape, and before the split, which is cut into blocks. |
| 6 | The irrigation window of my choice | F-220 | Shipped 2026.12.1 | Bounds the blocks; gives the watering nights the nightly limit counts. |
| 7 | Live mode: drive the valves, stop on another valve, notifications, outside waterings | F-082, F-210–F-213 | Shipped 2026.12.2; F-213 (outside waterings) 2026.12.5 | Needs rows 1, 3 and 5: the controller wait, the rain rule, and the gap that waits for the close report. |
| 8 | Design E: one money pool, weights and water-filling, the join rule, the nightly limit with `budget.spread` | F-200–F-203, F-206, F-207, F-064 | Shipped 2026.12.3; F-067's advice 2026.12.4 | Needs rows 3, 5 and 6. |
| 9 | Budget gone: a notification; Force irrigate | F-230, F-233 | Shipped 2026.12.3 | Reads row 8's one pool; its button opens Force full's page. The top-up (F-231) is dropped for Force full (D-56). |
| 10 | Meters and the water supply | F-214 (with F-051, F-052, F-067, F-073), F-227 | Shipped 2026.12.4 | Share the refill code; an unlimited supply, the default, drops the tank rule from blocks. |
| 11 | The panel's settings: the advanced view | F-232 (stage 4) | Shipped 2026.12.5 (D-45, D-68, D-69) | Once the settings stopped moving: after rows 5, 6, 8 and 10. Shares one field list, its checks and its question with the forms of row 2, so rows 14 and 15 need no page of their own. |
| 12 | Soil moisture probes, with one trust setting | F-221 | Shipped 2026.12.1; Q-37 and Q-90 (D-60) 2026.12.4 | Independent of the rest. |
| 13 | The simulator; budget versus need; the summary notification | F-217, F-228, F-234 | F-217 shipped 2026.12.1; F-228 and F-234 2026.12.5 | Budget versus need runs on the simulator's engine (D-60). The summary gives its coverage. |
| 14 | Wind limits per zone | F-035 | Shipped 2026.12.5 (D-50) | Small; the rows above don't need it. |
| 15 | Soil type and sprinkler type, for suggestions | F-235 | Shipped 2026.12.5 (D-60) | Suggestions only. |

Parked: F-208 (alternate zones pass by pass), F-218 (other dose policies), F-229 (rain detected per zone).

---

## Where the features are

The index above links every feature. The bodies are in one file per area (the `planned-` in four names is from before their features were built; the names stay so links keep working):

- [features/watering.md](features/watering.md): When to water and how much
- [features/passes-and-safety.md](features/passes-and-safety.md): Passes, waits, limits and safety
- [features/money-and-tank.md](features/money-and-tank.md): Money and the tank
- [features/modes-and-reporting.md](features/modes-and-reporting.md): Modes, reporting and code rules
- [features/planned-budget.md](features/planned-budget.md): The budget, the nightly limit and the split, with the simulator
- [features/planned-night.md](features/planned-night.md): Blocks, Live mode, the watering window and Force irrigate
- [features/planned-inputs.md](features/planned-inputs.md): Inputs, probes, setup and supply
- [features/planned-panel.md](features/planned-panel.md): A panel of its own

<a id="proposed-decided-and-parked-not-shipped"></a>

## Design E and later

Features from F-200 on were designed after the first installed versions. Most have shipped since; the index above says which release has each.

Design E is DESIGN.md's D-23. **Its core was decided by the owner on 2026-12-17** (D-27–D-33): one money pool, a nightly limit calculated from the budget, and a weight per zone in a weighted water-filling split. F-206 and F-207 were decided with D-58, and D-60 settled the last open questions in DESIGN.md. It is in 2026.12.3. What was chosen in building it, and not by the owner, is marked *writer's default*.

Examples in the files from F-200 on use *Lawn*, 100 m² at 40 L/min (2.5 min per mm), and *Verge*, 40 m² at 20 L/min (2 min per mm), each with a dose band of 5–10 mm. All the numbers were checked with a short script of the rules as written.
