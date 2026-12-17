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
| [F-002](features/watering.md#f-002-soil-water-balance-the-deficit) | Know how dry each zone is, hour by hour | Shipped ≤ 0.3.0 |
| [F-003](features/watering.md#f-003-missing-station-hours) | Keep counting when the weather station misses hours | Shipped ≤ 0.3.0 |
| [F-004](features/watering.md#f-004-due-mark) | Water a zone only once it is dry enough | Shipped ≤ 0.3.0 |
| [F-005](features/watering.md#f-005-not-two-nights-running) | Never water the same zone two nights running | Shipped ≤ 0.3.0 |
| [F-006](features/watering.md#f-006-soil-still-wet) | Skip a zone whose soil sensor says it is still wet | Shipped ≤ 0.3.0 |
| [F-007](features/watering.md#f-007-rain-forecast-hold) | Hold off when enough rain is forecast | Shipped ≤ 0.3.0 |
| [F-008](features/watering.md#f-008-rain-totals-unknown) | Don't water on guesswork when rain totals are unknown | Shipped ≤ 0.3.0 |
| [F-009](features/watering.md#f-009-pause-a-zone-skip-it-tonight) | Pause a zone, or skip it just tonight | Shipped ≤ 0.3.0 |
| [F-010](features/watering.md#f-010-new-install-spin-up) | Start a new install with a sensible dryness | Shipped ≤ 0.3.0 |
| **How much** | | |
| [F-020](features/watering.md#f-020-dose) | Give a dose that follows the dryness, within limits | Shipped ≤ 0.3.0 |
| [F-021](features/watering.md#f-021-flow-sources) | Know each zone's flow, or don't water it | Shipped ≤ 0.3.0 (estimate); meters: Built, not wired |
| [F-022](features/watering.md#f-022-estimated-flag) | Say when numbers rest on an estimated flow | Shipped ≤ 0.3.0 |
| [F-023](features/watering.md#f-023-overspray-credit) | Credit a zone for water another zone throws on it | Shipped ≤ 0.3.0 |
| [F-024](features/watering.md#f-024-every-real-run-counts) | Count every real valve run, whoever opened it | Shipped ≤ 0.3.0 |
| **Passes and waits** | | |
| [F-030](features/passes-and-safety.md#f-030-passes) | Water in short passes the controller allows | Shipped ≤ 0.3.0 |
| [F-031](features/passes-and-safety.md#f-031-one-zone-at-a-time-in-order) | Water zones one at a time, in order | Shipped ≤ 0.3.0 |
| [F-032](features/passes-and-safety.md#f-032-no-tiny-leftovers) | Don't start the pump for a tiny leftover | Shipped ≤ 0.3.0 |
| [F-033](features/passes-and-safety.md#f-033-soak-after-every-pass) | Wait after every pass so the water soaks in | Shipped 0.5.0; factor 0.6.0 |
| [F-034](features/passes-and-safety.md#f-034-tank-reserve) | Don't drain the tank below its reserve | Shipped ≤ 0.3.0 |
| [F-035](features/passes-and-safety.md#f-035-wind) | Don't water in wind | Shipped ≤ 0.3.0 |
| [F-036](features/passes-and-safety.md#f-036-raining-now) | Don't water while it is raining | Shipped ≤ 0.3.0 |
| [F-037](features/passes-and-safety.md#f-037-pause-while-in-use) | Stop and hold while the house needs the water | Shipped ≤ 0.3.0 |
| [F-038](features/passes-and-safety.md#f-038-wait-while-in-use) | Wait while something else is going on | Shipped ≤ 0.3.0 |
| [F-039](features/passes-and-safety.md#f-039-someone-else-is-watering) | Never water over someone else's watering | Shipped ≤ 0.3.0 |
| [F-040](features/passes-and-safety.md#f-040-controller-limit-unknown) | Wait until the controller's limit is known | Shipped ≤ 0.3.0 |
| [F-041](features/passes-and-safety.md#f-041-waits-counted-once) | Count each waiting minute once, under its first reason | Shipped ≤ 0.3.0 |
| **Limits and safety** | | |
| [F-050](features/passes-and-safety.md#f-050-controller-trouble-stops-the-night) | Stop the night when the controller is in trouble | Shipped ≤ 0.3.0 |
| [F-051](features/passes-and-safety.md#f-051-valve-that-never-opens) | Stop if a valve we opened never reports open | Built, not wired (Live) |
| [F-052](features/passes-and-safety.md#f-052-our-valve-closes) | Make sure our valve closes | Built, not wired (Live) |
| [F-053](features/passes-and-safety.md#f-053-cut-tonight) | End tonight by hand | Shipped ≤ 0.3.0 |
| [F-054](features/passes-and-safety.md#f-054-mode-change-ends-the-night) | End the night if the mode changes | Shipped ≤ 0.3.0 |
| [F-055](features/passes-and-safety.md#f-055-single-choke-points) | Only one place can open a valve or send a message | Shipped ≤ 0.3.0 |
| [F-056](features/passes-and-safety.md#f-056-restart-safe) | Pick up where it was after a restart | Shipped ≤ 0.3.0 |
| [F-057](features/passes-and-safety.md#f-057-mode-across-restarts) | Keep the mode across restarts, safely | Shipped ≤ 0.3.0 |
| **Money** | | |
| [F-060](features/money-and-tank.md#f-060-monthly-and-yearly-budget) | Stay inside a monthly and a yearly water budget | Shipped ≤ 0.3.0 |
| [F-061](features/money-and-tank.md#f-061-tariff) | Price water as the utility bills it | Shipped ≤ 0.3.0 |
| [F-062](features/money-and-tank.md#f-062-money-shares-between-zones) | Split the month's money between zones | Shipped ≤ 0.3.0 |
| [F-063](features/money-and-tank.md#f-063-money-pays-a-minimum-dose) | Don't water a zone its money can't pay for | Shipped ≤ 0.3.0 |
| [F-064](features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care) | Space waterings out when money is tight | Shipped ≤ 0.3.0 |
| [F-065](features/money-and-tank.md#f-065-yolo) | Switch money limits off when I choose (YOLO) | Shipped ≤ 0.3.0 |
| [F-066](features/money-and-tank.md#f-066-extreme-dry-spell) | Notice a long dry spell ("extreme") | Shipped ≤ 0.3.0 |
| [F-067](features/money-and-tank.md#f-067-advice-to-pause-a-zone) | Suggest pausing a zone when money runs short | Built, not wired |
| [F-068](features/money-and-tank.md#f-068-plan-cost) | Show what tonight's plan would cost | Shipped 0.4.0 |
| **Tank** | | |
| [F-070](features/money-and-tank.md#f-070-reckoned-tank) | Keep count of the tank without a level sensor | Shipped ≤ 0.3.0 |
| [F-071](features/money-and-tank.md#f-071-assumed-float-refill) | Assume the float refills the tank | Shipped ≤ 0.3.0 |
| [F-072](features/money-and-tank.md#f-072-dry-runs-own-tank) | Let a dry run draw from a tank of its own | Shipped 0.3.0 |
| [F-073](features/money-and-tank.md#f-073-refills-and-flows-from-a-supply-meter) | Learn refills and flows from a supply meter | Built, not wired (B5) |
| **Modes** | | |
| [F-080](features/modes-and-reporting.md#f-080-off) | Off: show what it would decide, do nothing | Shipped ≤ 0.3.0 |
| [F-081](features/modes-and-reporting.md#f-081-dry-run) | Dry run: run the night on paper, in real time | Shipped 0.3.0 |
| [F-082](features/modes-and-reporting.md#f-082-live) | Live: open the valves | Decided (B4) |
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
| [F-200](features/planned-budget.md#f-200-night-cap-proposed-design-e) | A total cap on one night's watering | Proposed (design E) |
| [F-201](features/planned-budget.md#f-201-priority-as-a-weight-on-a-shortage-proposed-design-e) | Priority as a weight on a shortage | Proposed (design E) |
| [F-202](features/planned-budget.md#f-202-remove-money-shares-proposed-design-e) | Remove per-zone money shares | Proposed (design E) |
| [F-203](features/planned-budget.md#f-203-join-rule-proposed-design-e) | A nearly-due zone joins a night another zone opened | Proposed (design E) |
| [F-204](features/planned-night.md#f-204-maximum-pass-length-proposed-design-e) | A maximum pass length of my own | Proposed (design E) |
| [F-205](features/planned-night.md#f-205-even-or-greedy-passes-proposed-design-e) | Even or greedy passes | Proposed (design E) |
| [F-206](features/planned-budget.md#f-206-minimum-part-proposed-design-e) | Never slice a shortage too thin | Proposed (design E) |
| [F-207](features/planned-budget.md#f-207-next-night-after-a-capped-night-proposed-design-e) | Water again the next night after a capped night | Proposed (design E) |
| [F-208](features/planned-night.md#f-208-alternate-zones-pass-by-pass-parked) | Alternate zones pass by pass | Parked |
| [F-210](features/planned-night.md#f-210-actuator-decided-b4) | Drive the valves (actuator) | Decided (B4) |
| [F-211](features/planned-night.md#f-211-another-valve-opens-during-our-pass-decided-b4) | Stop the night if another valve opens during our pass | Decided (B4) |
| [F-212](features/planned-night.md#f-212-notifications-decided-b4) | Send notifications | Decided (B4) |
| [F-213](features/planned-night.md#f-213-outside-waterings-during-the-night-decided-b4) | Outside waterings lower what is still owed tonight | Decided (B4) |
| [F-214](features/planned-night.md#f-214-meters-decided-b5) | Meters (supply or per zone) | Decided (B5) |
| [F-215](features/planned-budget.md#f-215-show-the-advice-proposed) | Show the pause-a-zone advice | Proposed |
| [F-216](features/planned-inputs.md#f-216-rename-before-public-dropped) | Rename before going public | Dropped 2026-12-17 |
| [F-217](features/planned-budget.md#f-217-simulator-placeholder) | Simulator | Placeholder |
| [F-218](features/planned-budget.md#f-218-other-dose-policies-parked) | Other dose policies | Parked |
| [F-219](features/planned-night.md#f-219-daily-limits-in-the-dry-run-and-the-plan-proposed) | The dry run and the plan respect the controller's daily limits | Proposed |
| [F-220](features/planned-night.md#f-220-the-irrigation-window-of-my-choice-proposed) | The irrigation window of my choice | Proposed |
| [F-221](features/planned-inputs.md#f-221-dryness-from-an-external-sensor-proposed) | Dryness from an external sensor | Proposed |
| [F-222](features/planned-inputs.md#f-222-the-site-defaults-to-home-assistants-home-location-proposed) | The site defaults to Home Assistant's home location | Proposed |
| [F-223](features/planned-inputs.md#f-223-every-input-says-whether-it-is-needed-and-what-happens-without-it-proposed) | Every input says whether it is needed, and what happens without it | Proposed |
| [F-224](features/planned-inputs.md#f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale-proposed) | Clear, safe fallbacks when an input is missing, unavailable or stale | Proposed |
| [F-225](features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration-proposed) | Every setting can be changed after adding the integration | Proposed |
| [F-226](features/planned-inputs.md#f-226-every-setting-has-a-form-field-proposed) | Every setting has a form field | Proposed |

**Counts:**

| Status | Count | Ids |
|---|---|---|
| Shipped (integration) | 56 | |
| Shipped (tests) | 1 | F-104 |
| Built, not wired | 4 | F-051, F-052, F-067, F-073 |
| Decided | 6 | F-082, F-210–F-214 |
| Proposed | 17 | F-200–F-207, F-215, F-219–F-226 |
| Parked | 2 | F-208, F-218 |
| Dropped | 1 | F-216 |
| Placeholder | 1 | F-217 |

F-021 counts once, as shipped. Its meter part is built, not wired.

### Roadmap: what is not built yet

A suggested build order, **not a decision**: the statuses are those of the index, and the owner sets the order.

| # | What | Features | Status | Why here |
|---|---|---|---|---|
| 1 | Clear inputs and safe fallbacks | F-223, F-224 | Proposed | Some missing or unavailable inputs are silent or unsafe today (F-224); fix them before valves open. |
| 2 | Live mode: drive the valves, stop on another valve, notifications, outside waterings | F-082, F-210–F-213 | Decided (B4) | The next phase. |
| 3 | Easier setup: site from Home Assistant, change everything later, form fields | F-222, F-225, F-226 | Proposed | Small first (F-222, F-225), then the forms (F-226). |
| 4 | Meters, supply or per zone | F-214 (with F-051, F-052, F-067, F-073) | Decided (B5) | The learning code is built, not wired. |
| 5 | The irrigation window of my choice | F-220 | Proposed | Requirements decided (D-25). |
| 6 | Night cap and priority weights (design E); show the advice; daily limits in the dry run and plan | F-200–F-207, F-215, F-219 | Proposed | Design E is not decided (D-23). |
| 7 | Soil moisture probes and external dryness | [F-221](features/planned-inputs.md#f-221-dryness-from-an-external-sensor-proposed) | Proposed | Its observe-only first phase (step 0) can start as soon as probes are installed. |
| 8 | Simulator | F-217 | Placeholder | Needs a design. |

Parked: F-208 (alternate zones pass by pass), F-218 (other dose policies).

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

## Proposed, decided and parked (not shipped)

Design E is DESIGN.md's D-23. **Not decided: the owner has not said yes.** Its open questions are in DESIGN.md.
