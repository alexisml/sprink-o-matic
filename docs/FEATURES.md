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
| **Shipped x.y.z** | In the installed integration since that version. "≤ 0.3.0" means it was built in phases B0–B2, before the first installed version (0.3.0). |
| **Built, not wired** | The code and its tests exist in `core/`, but the Home Assistant layer doesn't call it yet. |
| **Decided** | Agreed, not built. |
| **Proposed** | Designed, not agreed. |
| **Parked** | Considered and set aside for now. |

Facts below were read from the code and tests at **0.6.0**. "Not covered" means no test checks the feature directly.

## Index

| Id | Want | Status |
|---|---|---|
| **When to water** | | |
| [F-001](features/watering.md#f-001-night-window) | Water only at night, finished before sunrise | Shipped ≤ 0.3.0 |
| [F-002](features/watering.md#f-002-soil-water-balance-the-deficit) | Know how dry each zone is, hour by hour | Shipped ≤ 0.3.0; rain from the forecast without a gauge, decided (D-42) |
| [F-003](features/watering.md#f-003-missing-station-hours) | Keep counting when the weather station misses hours | Shipped ≤ 0.3.0 |
| [F-004](features/watering.md#f-004-due-mark) | Water a zone only once it is dry enough | Shipped ≤ 0.3.0 |
| [F-005](features/watering.md#f-005-not-two-nights-running) | Never water the same zone two nights running | Shipped ≤ 0.3.0; rest nights a setting, decided (D-37) |
| [F-006](features/watering.md#f-006-soil-still-wet) | Skip a zone whose soil sensor says it is still wet | Shipped ≤ 0.3.0 |
| [F-007](features/watering.md#f-007-rain-forecast-hold) | Hold off when enough rain is forecast | Shipped ≤ 0.3.0 |
| [F-008](features/watering.md#f-008-rain-totals-unknown) | Don't water on guesswork when rain totals are unknown | Shipped ≤ 0.3.0; forecast gaps, decided (D-42); with probes, missing rain doesn't block watering, decided (D-60) |
| [F-009](features/watering.md#f-009-pause-a-zone-skip-it-tonight) | Pause a zone, or skip it just tonight | Shipped ≤ 0.3.0 |
| [F-010](features/watering.md#f-010-new-install-spin-up) | Start a new install with a sensible dryness | Shipped ≤ 0.3.0 |
| **How much** | | |
| [F-020](features/watering.md#f-020-dose) | Give a dose that follows the dryness, within limits | Shipped ≤ 0.3.0 |
| [F-021](features/watering.md#f-021-flow-sources) | Know each zone's flow, or don't water it | Shipped ≤ 0.3.0 (estimate); meters: Built, not wired |
| [F-022](features/watering.md#f-022-estimated-flag) | Say when numbers rest on an estimated flow | Shipped ≤ 0.3.0 |
| [F-023](features/watering.md#f-023-overspray-credit) | Credit a zone for water another zone throws on it | Shipped ≤ 0.3.0; removed (D-60), not released |
| [F-024](features/watering.md#f-024-every-real-run-counts) | Count every real valve run, whoever opened it | Shipped ≤ 0.3.0 |
| **Passes and waits** | | |
| [F-030](features/passes-and-safety.md#f-030-passes) | Water in short passes the controller allows | Shipped ≤ 0.3.0; bounded by the integration's own maximum, released in 2026.12.1 (D-42) |
| [F-031](features/passes-and-safety.md#f-031-one-zone-at-a-time-in-order) | Water zones one at a time, in order | Shipped ≤ 0.3.0 |
| [F-032](features/passes-and-safety.md#f-032-no-tiny-leftovers) | Don't start the pump for a tiny leftover | Shipped ≤ 0.3.0 |
| [F-033](features/passes-and-safety.md#f-033-soak-after-every-pass) | Wait after every pass so the water soaks in | Shipped 0.5.0; factor 0.6.0 |
| [F-034](features/passes-and-safety.md#f-034-tank-reserve) | Don't drain the tank below its reserve | Shipped ≤ 0.3.0 |
| [F-035](features/passes-and-safety.md#f-035-wind) | Don't water in wind | Shipped ≤ 0.3.0; per-zone limits decided (D-50) |
| [F-036](features/passes-and-safety.md#f-036-raining-now) | Don't water while it is raining | Shipped ≤ 0.3.0; change decided (D-35); measured rain alone waits, decided (D-60) |
| [F-037](features/passes-and-safety.md#f-037-pause-while-in-use) | Stop and hold while the house needs the water | Shipped ≤ 0.3.0 |
| [F-038](features/passes-and-safety.md#f-038-wait-while-in-use) | Wait while something else is going on | Shipped ≤ 0.3.0 |
| [F-039](features/passes-and-safety.md#f-039-someone-else-is-watering) | Never water over someone else's watering | Shipped ≤ 0.3.0 |
| [F-040](features/passes-and-safety.md#f-040-controller-limit-unknown) | Wait until the controller's limit is known | Shipped ≤ 0.3.0; removed, released in 2026.12.1 (D-42) |
| [F-041](features/passes-and-safety.md#f-041-waits-counted-once) | Count each waiting minute once, under its first reason | Shipped ≤ 0.3.0 |
| **Limits and safety** | | |
| [F-050](features/passes-and-safety.md#f-050-controller-trouble-stops-the-night) | Stop the night when the controller is in trouble | Shipped ≤ 0.3.0; a 15-minute wait first, released in 2026.12.1 (D-42) |
| [F-051](features/passes-and-safety.md#f-051-valve-that-never-opens) | Stop if a valve we opened never reports open | Built, not wired (Live) |
| [F-052](features/passes-and-safety.md#f-052-our-valve-closes) | Make sure our valve closes | Built, not wired (Live) |
| [F-053](features/passes-and-safety.md#f-053-cut-tonight) | End tonight by hand | Shipped ≤ 0.3.0 |
| [F-054](features/passes-and-safety.md#f-054-mode-change-ends-the-night) | End the night if the mode changes | Shipped ≤ 0.3.0 |
| [F-055](features/passes-and-safety.md#f-055-single-choke-points) | Only one place can open a valve or send a message | Shipped ≤ 0.3.0 |
| [F-056](features/passes-and-safety.md#f-056-restart-safe) | Pick up where it was after a restart | Shipped ≤ 0.3.0 |
| [F-057](features/passes-and-safety.md#f-057-mode-across-restarts) | Keep the mode across restarts, safely | Shipped ≤ 0.3.0 |
| **Money** | | |
| [F-060](features/money-and-tank.md#f-060-monthly-and-yearly-budget) | Stay inside a monthly and a yearly water budget | Shipped ≤ 0.3.0; forced waterings' extra kept apart (D-49, D-56), built with F-233, not released |
| [F-061](features/money-and-tank.md#f-061-tariff) | Price water as the utility bills it | Shipped ≤ 0.3.0 |
| [F-062](features/money-and-tank.md#f-062-money-shares-between-zones) | Split the month's money between zones | Shipped ≤ 0.3.0; removed by F-202, not released |
| [F-063](features/money-and-tank.md#f-063-money-pays-a-minimum-dose) | Don't water a zone its money can't pay for | Shipped ≤ 0.3.0 |
| [F-064](features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) | Space waterings out when money is tight | Shipped ≤ 0.3.0; one option of `budget.spread` (D-39), built, not released |
| [F-065](features/money-and-tank.md#f-065-yolo) | Switch money limits off when I choose (YOLO) | Shipped ≤ 0.3.0; drops the money limits only, the absolute maximum stays (D-58), built, not released |
| [F-066](features/money-and-tank.md#f-066-extreme-dry-spell) | Notice a long dry spell ("extreme") | Shipped ≤ 0.3.0; extreme shares removed with F-202, not released; the suggestion built (D-58), dismissed for good (D-62), not released |
| [F-067](features/money-and-tank.md#f-067-advice-on-the-zones-split) | Advice on the zones' split: a higher weight (D-58) | Decided (D-58, D-62); the pause advice went with the shares (F-202), not released; the rewrite built, a dismissable repair, not released |
| [F-068](features/money-and-tank.md#f-068-plan-cost) | Show what tonight's plan would cost | Shipped 0.4.0 |
| **Tank** | | |
| [F-070](features/money-and-tank.md#f-070-reckoned-tank) | Keep count of the tank without a level sensor | Shipped ≤ 0.3.0 |
| [F-071](features/money-and-tank.md#f-071-assumed-float-refill) | Assume the float refills the tank | Shipped ≤ 0.3.0 |
| [F-072](features/money-and-tank.md#f-072-dry-runs-own-tank) | Let a dry run draw from a tank of its own | Shipped 0.3.0 |
| [F-073](features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) | Learn refills and flows from a supply meter | Built, not wired (B5) |
| **Modes** | | |
| [F-080](features/modes-and-reporting.md#f-080-off) | Off: show what it would decide, do nothing | Shipped ≤ 0.3.0 |
| [F-081](features/modes-and-reporting.md#f-081-dry-run) | Dry run: run the night on paper, in real time | Shipped 0.3.0 |
| [F-082](features/modes-and-reporting.md#f-082-live) | Live: open the valves | Decided (B4). Released in 2026.12.2 |
| **Reporting** | | |
| [F-090](features/modes-and-reporting.md#f-090-plan-before-the-night) | See tonight's plan before the night | Shipped 0.4.0 |
| [F-091](features/modes-and-reporting.md#f-091-last-night) | See what happened last night, per zone | Shipped 0.3.0 |
| [F-092](features/modes-and-reporting.md#f-092-debug-trace) | See every reason behind a decision (debug trace) | Shipped 0.5.0 |
| [F-093](features/modes-and-reporting.md#f-093-logbook-in-my-language) | Read the night in the logbook, in my language | Shipped ≤ 0.3.0 |
| [F-094](features/modes-and-reporting.md#f-094-alerts) | Be told when weather data is missing | Shipped ≤ 0.3.0 |
| [F-095](features/modes-and-reporting.md#f-095-what-it-is-doing-now) | See what it is doing right now | Shipped ≤ 0.3.0 |
| [F-096](features/modes-and-reporting.md#f-096-sensors) | See dryness, water used, money and tank as sensors | Shipped ≤ 0.3.0 |
| [F-097](features/modes-and-reporting.md#f-097-entity-ids-and-names) | Stable English entity ids, translated names | Shipped ≤ 0.3.0 |
| [F-098](features/modes-and-reporting.md#f-098-diagnostics) | Download a diagnostics dump | Shipped ≤ 0.3.0 |
| [F-099](features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui) | Set it up and change it from the UI | Shipped ≤ 0.3.0; all defaults shown 0.5.0 |
| **Code rules** | | |
| [F-104](features/modes-and-reporting.md#f-104-clean-portable-code) | Keep the code clean and portable | Shipped (tests) |
| **Proposed and parked** (not shipped; see the end of this file) | | |
| [F-200](features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28) | A nightly limit calculated from the budget | Decided in part (D-28). Built, not released; writer's defaults listed under it |
| [F-201](features/planned-budget.md#f-201-a-weight-per-zone-weighted-water-filling-decided-in-part-d-27-d-29-d-30) | A weight per zone: weighted water-filling on a short night | Decided in part (D-27, D-29, D-30). Built, not released; writer's defaults listed under it |
| [F-202](features/planned-budget.md#f-202-remove-money-shares-one-pool-decided-d-27) | Remove per-zone money shares: one pool | Decided (D-27). Built, not released |
| [F-203](features/planned-budget.md#f-203-join-rule-decided-d-33-d-50) | A nearly-due zone joins a night another zone waters | Decided (D-33, D-50). Built, not released |
| [F-204](features/planned-night.md#f-204-blocks-of-continuous-watering-up-to-a-maximum-decided-in-part-d-31-d-32-d-42-d-43-d-60-released-in-2026121) | Blocks of continuous watering up to a maximum, a short gap between zones | Decided in part (D-31, D-32, D-42, D-43, D-60). Released in 2026.12.1 |
| [F-205](features/planned-night.md#f-205-full-blocks-first-decided-d-32) | Full blocks first | Decided (D-32) |
| [F-206](features/planned-budget.md#f-206-minimum-part-decided-d-58) | Never slice a shortage too thin | Decided (D-58), part of F-201. Built, not released |
| [F-207](features/planned-budget.md#f-207-next-night-after-a-capped-night-decided-d-58) | Water again the next night after a capped night | Decided (D-58). Built, not released |
| [F-208](features/planned-night.md#f-208-alternate-zones-pass-by-pass-parked) | Alternate zones pass by pass | Parked |
| [F-210](features/planned-night.md#f-210-actuator-decided-b4-released-in-2026122) | Drive the valves (actuator) | Decided (B4). Released in 2026.12.2 |
| [F-211](features/planned-night.md#f-211-another-valve-opens-during-our-pass-decided-b4-d-53-released-in-2026122) | Stop the night if another valve opens during our pass, or in the gap between zones | Decided (B4, D-53). Released in 2026.12.2 |
| [F-212](features/planned-night.md#f-212-notifications-decided-b4-d-51-d-52-released-in-2026122) | Events on the bus, a blueprint, an optional safety message | Decided (B4, D-51, D-52). Released in 2026.12.2 |
| [F-213](features/planned-night.md#f-213-outside-waterings-during-the-night-decided-b4-not-built) | Outside waterings lower what is still owed tonight | Decided (B4) |
| [F-214](features/planned-night.md#f-214-meters-decided-b5) | Meters (supply or per zone) | Decided (B5) |
| [F-215](features/planned-budget.md#f-215-show-the-advice-decided-d-58-not-built) | Show the advice: a higher weight for an uneven zone | Decided (D-58) |
| [F-216](features/planned-inputs.md#f-216-rename-before-public-dropped) | Rename before going public | Dropped 2026-12-17 |
| [F-217](features/planned-budget.md#f-217-simulator-decided-d-60-released-in-2026121) | Simulator | Decided (D-60). Released in 2026.12.1; reviewing its assumptions is future work |
| [F-218](features/planned-budget.md#f-218-other-dose-policies-parked) | Other dose policies | Parked |
| [F-219](features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-dropped-d-60) | The dry run and the plan respect the controller's daily limits | Dropped (D-60): the integration's own absolute maximum binds on paper and in Live |
| [F-220](features/planned-night.md#f-220-the-irrigation-window-of-my-choice-decided-d-25-d-40) | The irrigation window of my choice | Decided (D-25, D-40). Released in 2026.12.1; Q-116 to Q-119 accepted as built (D-60) |
| [F-221](features/planned-inputs.md#f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60) | Dryness from soil probes | Decided in part (D-26, D-41, D-50, D-60). Released in 2026.12.1; Q-120 to Q-123 accepted as built; Q-37 and Q-90 decided (D-60), not built |
| [F-222](features/planned-inputs.md#f-222-the-site-defaults-to-home-assistants-home-location-decided-d-42) | The site defaults to Home Assistant's home location | Decided (D-42). Released in 2026.12.1 |
| [F-223](features/planned-inputs.md#f-223-every-input-says-whether-it-is-needed-and-what-happens-without-it-decided-in-part-d-42) | Every input says whether it is needed, and what happens without it | Decided in part (D-42); help texts, the rain refusal and rain from the forecast released in 2026.12.1 |
| [F-224](features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale-decided-in-part-d-42) | Clear, safe fallbacks when an input is missing, unavailable or stale | Decided in part (D-42); age limits released in 2026.12.1 |
| [F-225](features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration-decided-d-60) | Every setting can be changed after adding the integration | Decided (D-60). Released in 2026.12.1, except the zone keys (by number, a required name): built, not released |
| [F-226](features/planned-inputs.md#f-226-every-setting-has-a-form-field-decided-d-42) | Every setting has a form field | Decided (D-42). Released in 2026.12.1 |
| [F-227](features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited-decided-d-60) | Water supply: unlimited by default, or a tank with a level sensor, a fill flow sensor or a fixed fill rate | Decided (D-60); built, not released |
| [F-228](features/planned-budget.md#f-228-budget-versus-need-what-the-budget-covers-and-what-a-full-or-a-good-budget-would-cost-decided-d-34-d-60) | Budget versus need: what the budget covers, and what a full or a good budget would cost | Decided (D-34, D-60), not built |
| [F-229](features/planned-inputs.md#f-229-rain-detected-per-zone-parked-a-note) | Rain detected per zone, when the rain sensor sits in a zone's spray | Parked (a note) |
| [F-230](features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone-decided-d-38-d-46-d-60-built-not-released) | Notification when the month's budget is gone, at most twice a month | Decided (D-38, D-46, D-60, D-62); built, not released; a repair too (D-62) |
| [F-231](features/planned-budget.md#f-231-top-up-for-the-month-dropped-folded-into-force-full-f-233-d-56) | Top-up for the month, with the counting mode chosen | Dropped (D-56): folded into Force full (F-233); its extra sensor (D-49) built with F-233 |
| [F-232](features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views-decided-in-part-d-45) | A panel of its own in the sidebar: simple, advanced and debug views | Decided in part (D-45); the warnings, the dismissed list and the weekly reminder decided (D-62); built in part, not released |
| [F-233](features/planned-night.md#f-233-force-irrigate-decided-d-55-d-56-built-not-released) | Force irrigate: now or tonight, force or force full | Decided (D-55, D-56). Built, not released; the defaults chosen in building it are with the owner |
| [F-234](features/planned-budget.md#f-234-summary-notification-of-what-happened-decided-d-60-not-built) | A summary notification of what happened, at the month's end or also mid-month | Decided (D-60), not built |
| [F-235](features/planned-inputs.md#f-235-soil-type-and-sprinkler-type-for-suggestions-only-decided-d-60-not-built) | Soil type and sprinkler type, for suggestions only | Decided (D-60), not built |

**Counts:**

| Status | Count | Ids |
|---|---|---|
| Shipped (integration) | 56 | |
| Shipped (tests) | 1 | F-104 |
| Built, not wired | 3 | F-051, F-052, F-073 |
| Decided | 31 | F-067 (built, not released), F-082, F-200–F-207 (F-200–F-203, F-206, F-207 built, not released), F-210–F-215, F-217, F-220–F-228 (F-227 built, not released), F-230 (built, not released), F-232–F-235 |
| Proposed | 0 | |
| Parked | 3 | F-208, F-218, F-229 |
| Dropped | 3 | F-216, F-219, F-231 |

F-021 counts once, as shipped. Its meter part is built, not wired. F-005, F-035, F-036 and F-060 count as shipped; F-005's setting (D-37, D-44), F-035's per-zone limits (D-50), F-036's change (D-35) and F-060's extras (D-49) are decided, not built. F-200, F-201, F-204, F-221, F-223, F-224 and F-230 count as decided: their core is the owner's decision, and the details written under them that he did not decide are still proposed ("decided in part"). F-002, F-008, F-030, F-040, F-050 and F-064 count as shipped; their changes (D-39, D-42) are decided, not built, except F-030's run maximum, F-040's removal and F-050's wait, released in 2026.12.1. F-062 counts as shipped until a release carries F-202, which removes it, and F-023 until a release carries its removal (D-60), built, not released. F-064's `budget.spread` and F-065's change are built, not released.

### Roadmap: what is not built yet

A suggested build order, **not a decision**: the statuses are those of the index, and the owner sets the order.

Many of the decided features lean on one another, so the order follows those links:

- The **block maximum** (F-204) is what bounds every run once the controller's limit is no longer read (D-42), so its setting comes with the safe inputs, before blocks chain zones.
- The **form fields** (F-226) carry every new setting that follows: rest nights, the raining-now minimum, the block maximum and gap, the window, `budget.spread`, weights, probe trust, the supply type, and the soil and sprinkler type.
- **Blocks** (F-204, F-205) and the **window** (F-220) set the shape of a night; Live drives that shape, and the split (F-201) is cut into blocks.
- The **nightly limit** with `budget.spread` (F-200, F-064) counts watering nights from the window, the rest nights (F-005) and the forecast; the budget-gone notice (F-230) reads the same one pool: what is left against the cheapest zone's proper watering.
- The **rain rule** (F-036) and the controller wait (F-050) are needed before valves open in Live.
- The **supply type** (F-227) decides whether blocks wait for the tank, and shares refill code with the meters (F-214).
- **Probe trust** (F-221) reads the dryness only: it can come at any point after the forms.
- The **panel** (F-232) reads what the sensors already carry, so its simple and debug views can come early; its settings view waits until the settings stop moving, and shares one field list with the forms (F-226).

| # | What | Features | Status | Why here |
|---|---|---|---|---|
| 1 | Safe inputs and fallbacks; rain from a sensor or the forecast; the integration's own run limit; the controller wait | F-223, F-224, with F-040, F-050 and F-204's block maximum as the run bound | Decided in part (D-42); help texts, age limits, the run maximum, the controller wait and rain from the forecast released in 2026.12.1 | Some inputs are silent or unsafe today. Everything after builds on it. |
| 2 | Easier setup: site from Home Assistant, change everything later, form fields | F-222, F-225, F-226 | Decided: F-222, F-226 (D-42); F-225 (D-60), released but for the zone keys, built since | Every later row adds settings; with the forms first, each arrives with its field. |
| 3 | Two changes to shipped rules: rest nights a setting, raining now only with measured rain | F-005, F-036 | Decided (D-37, D-35) | Small and independent; the rain rule is needed before Live. |
| 4 | The panel, first part: a simple view (read-only, with the everyday actions) and a debug view | F-232 (stages 1–3) | Decided in part (D-45) | Reads what the sensors already carry; gives the phone a clear page early, and lets the nights of rows 5–9 be checked by eye. |
| 5 | Blocks: chained zones, a short gap, the long wait after a block | F-204, F-205 | Decided in part (D-31, D-32, D-42, D-43); Decided (D-32). Released in 2026.12.1; Q-52 and Q-60–Q-64 accepted as built (D-60), Q-66 as proposed | Changes the night loop (a clock in seconds); before Live, so Live drives the final shape, and before the split, which is cut into blocks. |
| 6 | The irrigation window of my choice | F-220 | Decided (D-25, D-40). Released in 2026.12.1; Q-116 to Q-119 accepted as built (D-60) | Bounds the blocks; gives the watering nights the nightly limit counts. |
| 7 | Live mode: drive the valves, stop on another valve, notifications, outside waterings | F-082, F-210–F-213 | Decided (B4, D-51–D-54). Released in 2026.12.2, except F-213 (outside waterings), not built | Needs rows 1, 3 and 5: the controller wait, the rain rule, and the gap that waits for the close report. |
| 8 | Design E: one money pool, weights and water-filling, the join rule, the nightly limit with `budget.spread` | F-202, F-201, F-203, F-200, F-064; F-206, F-207 | Decided in part (D-27–D-33, D-36–D-39, D-58); F-206, F-207 decided (D-58). Built, not released, with writer's defaults listed under F-200 and F-201; F-066's suggestion built; F-067's rewrite built (D-62), not released | Needs rows 3, 5 and 6. The `expected` mode also needs the forecast's evaporation (D-58), built with it. Q-52 accepted as built (D-60); F-201's remaining rules as proposed. |
| 9 | Budget gone: a notification | F-230 | Decided (D-38, D-46, D-60); built, not released, with F-066's suggestion | Reads row 8's one pool; its button opens Force full's page (row 4, F-233). The top-up (F-231) is dropped for Force full (D-56). |
| 10 | Meters and the water supply | F-214 (with F-051, F-052, F-067, F-073), F-227 | Decided (B5); F-227 decided (D-60), built, not released; F-067 decided (D-62), built, not released; F-214 not built | Share the refill code; an unlimited supply, the default, drops the tank rule from blocks. |
| 11 | The panel's settings: the advanced view | F-232 (stage 4) | Decided in part (D-45) | Once the settings stop moving: after rows 5, 6, 8 and 10. Shares one field list with the forms of row 2. |
| 12 | Soil moisture probes, with one trust setting | F-221 | Decided in part (D-26, D-41, D-50, D-60). Released in 2026.12.1; Q-120 to Q-123 accepted as built; Q-37 and Q-90 decided (D-60), not built | Independent of the rest; trust 0 (observe only) can come earlier if wanted. |
| 13 | Budget versus need, the summary notification, and the simulator | F-228, F-234, F-217 | Decided (D-34, D-60); F-234 decided (D-60); F-217 decided (D-60), released in 2026.12.1 | Budget versus need runs on the simulator's engine (D-60); best after row 8, so the replay uses the final rules. The coverage statement could come first, from normals alone. The summary gives the coverage. |
| 14 | The advice | F-215 | Decided (D-58) | Small; the advice is rewritten for weights (D-58). Daily limits in the dry run (F-219) are dropped (D-60). |
| 15 | Soil type and sprinkler type, for suggestions | F-235 | Decided (D-60) | Help texts only; with the form fields (row 2) or after them. |

Parked: F-208 (alternate zones pass by pass), F-218 (other dose policies), F-229 (rain detected per zone).

---

## Where the features are

The index above links every feature. The bodies are in one file per area:

- [features/watering.md](features/watering.md): When to water and how much
- [features/passes-and-safety.md](features/passes-and-safety.md): Passes, waits, limits and safety
- [features/money-and-tank.md](features/money-and-tank.md): Money and the tank
- [features/modes-and-reporting.md](features/modes-and-reporting.md): Modes, reporting and code rules
- [features/planned-budget.md](features/planned-budget.md): not shipped: the budget, the nightly limit and the split
- [features/planned-night.md](features/planned-night.md): not shipped: blocks, Live mode and the watering window
- [features/planned-inputs.md](features/planned-inputs.md): not shipped: inputs, probes, setup and supply
- [features/planned-panel.md](features/planned-panel.md): not shipped: a panel of its own

## Proposed, decided and parked (not shipped)

Design E is DESIGN.md's D-23. **Its core was decided by the owner on 2026-12-17** (D-27–D-33): one money pool, a nightly limit calculated from the budget, and a weight per zone in a weighted water-filling split. F-200–F-205 carry what was decided; everything under them marked *proposed* is not decided yet. F-206 and F-207 were decided with D-58. D-60 settled the last open questions in DESIGN.md.

Examples in the not-shipped files use *Lawn*, 100 m² at 40 L/min (2.5 min per mm), and *Verge*, 40 m² at 20 L/min (2 min per mm), each with a dose band of 5–10 mm. All the numbers were checked with a short script of the rules as written.
