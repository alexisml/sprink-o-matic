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
| F-001 | Water only at night, finished before sunrise | Shipped ≤ 0.3.0 |
| F-002 | Know how dry each zone is, hour by hour | Shipped ≤ 0.3.0 |
| F-003 | Keep counting when the weather station misses hours | Shipped ≤ 0.3.0 |
| F-004 | Water a zone only once it is dry enough | Shipped ≤ 0.3.0 |
| F-005 | Never water the same zone two nights running | Shipped ≤ 0.3.0 |
| F-006 | Skip a zone whose soil sensor says it is still wet | Shipped ≤ 0.3.0 |
| F-007 | Hold off when enough rain is forecast | Shipped ≤ 0.3.0 |
| F-008 | Don't water on guesswork when rain totals are unknown | Shipped ≤ 0.3.0 |
| F-009 | Pause a zone, or skip it just tonight | Shipped ≤ 0.3.0 |
| F-010 | Start a new install with a sensible dryness | Shipped ≤ 0.3.0 |
| **How much** | | |
| F-020 | Give a dose that follows the dryness, within limits | Shipped ≤ 0.3.0 |
| F-021 | Know each zone's flow, or don't water it | Shipped ≤ 0.3.0 (estimate); meters: Built, not wired |
| F-022 | Say when numbers rest on an estimated flow | Shipped ≤ 0.3.0 |
| F-023 | Credit a zone for water another zone throws on it | Shipped ≤ 0.3.0 |
| F-024 | Count every real valve run, whoever opened it | Shipped ≤ 0.3.0 |
| **Passes and waits** | | |
| F-030 | Water in short passes the controller allows | Shipped ≤ 0.3.0 |
| F-031 | Water zones one at a time, in order | Shipped ≤ 0.3.0 |
| F-032 | Don't start the pump for a tiny leftover | Shipped ≤ 0.3.0 |
| F-033 | Wait after every pass so the water soaks in | Shipped 0.5.0; factor 0.6.0 |
| F-034 | Don't drain the tank below its reserve | Shipped ≤ 0.3.0 |
| F-035 | Don't water in wind | Shipped ≤ 0.3.0 |
| F-036 | Don't water while it is raining | Shipped ≤ 0.3.0 |
| F-037 | Stop and hold while the house needs the water | Shipped ≤ 0.3.0 |
| F-038 | Wait while something else is going on | Shipped ≤ 0.3.0 |
| F-039 | Never water over someone else's watering | Shipped ≤ 0.3.0 |
| F-040 | Wait until the controller's limit is known | Shipped ≤ 0.3.0 |
| F-041 | Count each waiting minute once, under its first reason | Shipped ≤ 0.3.0 |
| **Limits and safety** | | |
| F-050 | Stop the night when the controller is in trouble | Shipped ≤ 0.3.0 |
| F-051 | Stop if a valve we opened never reports open | Built, not wired (Live) |
| F-052 | Make sure our valve closes | Built, not wired (Live) |
| F-053 | End tonight by hand | Shipped ≤ 0.3.0 |
| F-054 | End the night if the mode changes | Shipped ≤ 0.3.0 |
| F-055 | Only one place can open a valve or send a message | Shipped ≤ 0.3.0 |
| F-056 | Pick up where it was after a restart | Shipped ≤ 0.3.0 |
| F-057 | Keep the mode across restarts, safely | Shipped ≤ 0.3.0 |
| **Money** | | |
| F-060 | Stay inside a monthly and a yearly water budget | Shipped ≤ 0.3.0 |
| F-061 | Price water as the utility bills it | Shipped ≤ 0.3.0 |
| F-062 | Split the month's money between zones | Shipped ≤ 0.3.0 |
| F-063 | Don't water a zone its money can't pay for | Shipped ≤ 0.3.0 |
| F-064 | Space waterings out when money is tight | Shipped ≤ 0.3.0 |
| F-065 | Switch money limits off when I choose (YOLO) | Shipped ≤ 0.3.0 |
| F-066 | Notice a long dry spell ("extreme") | Shipped ≤ 0.3.0 |
| F-067 | Suggest pausing a zone when money runs short | Built, not wired |
| F-068 | Show what tonight's plan would cost | Shipped 0.4.0 |
| **Tank** | | |
| F-070 | Keep count of the tank without a level sensor | Shipped ≤ 0.3.0 |
| F-071 | Assume the float refills the tank | Shipped ≤ 0.3.0 |
| F-072 | Let a dry run draw from a tank of its own | Shipped 0.3.0 |
| F-073 | Learn refills and flows from a supply meter | Built, not wired (B5) |
| **Modes** | | |
| F-080 | Off: show what it would decide, do nothing | Shipped ≤ 0.3.0 |
| F-081 | Dry run: run the night on paper, in real time | Shipped 0.3.0 |
| F-082 | Live: open the valves | Decided (B4) |
| **Reporting** | | |
| F-090 | See tonight's plan before the night | Shipped 0.4.0 |
| F-091 | See what happened last night, per zone | Shipped 0.3.0 |
| F-092 | See every reason behind a decision (debug trace) | Shipped 0.5.0 |
| F-093 | Read the night in the logbook, in my language | Shipped ≤ 0.3.0 |
| F-094 | Be told when weather data is missing | Shipped ≤ 0.3.0 |
| F-095 | See what it is doing right now | Shipped ≤ 0.3.0 |
| F-096 | See dryness, water used, money and tank as sensors | Shipped ≤ 0.3.0 |
| F-097 | Stable English entity ids, translated names | Shipped ≤ 0.3.0 |
| F-098 | Download a diagnostics dump | Shipped ≤ 0.3.0 |
| F-099 | Set it up and change it from the UI | Shipped ≤ 0.3.0; all defaults shown 0.5.0 |
| **Code rules** | | |
| F-104 | Keep the code clean and portable | Shipped (tests) |
| **Proposed and parked** (not shipped; see the end of this file) | | |
| F-200 | A total cap on one night's watering | Proposed (design E) |
| F-201 | Priority as a weight on a shortage | Proposed (design E) |
| F-202 | Remove per-zone money shares | Proposed (design E) |
| F-203 | A nearly-due zone joins a night another zone opened | Proposed (design E) |
| F-204 | A maximum pass length of my own | Proposed (design E) |
| F-205 | Even or greedy passes | Proposed (design E) |
| F-206 | Never slice a shortage too thin | Proposed (design E) |
| F-207 | Water again the next night after a capped night | Proposed (design E) |
| F-208 | Alternate zones pass by pass | Parked |
| F-210 | Drive the valves (actuator) | Decided (B4) |
| F-211 | Stop the night if another valve opens during our pass | Decided (B4) |
| F-212 | Send notifications | Decided (B4) |
| F-213 | Outside waterings lower what is still owed tonight | Decided (B4) |
| F-214 | Meters (supply or per zone) | Decided (B5) |
| F-215 | Show the pause-a-zone advice | Proposed |
| F-216 | Rename before going public | Dropped 2026-12-17 |
| F-217 | Simulator | Placeholder |
| F-218 | Other dose policies | Parked |
| F-219 | The dry run and the plan respect the controller's daily limits | Proposed |
| F-220 | The irrigation window of my choice | Proposed |
| F-221 | Dryness from an external sensor | Proposed |
| F-222 | The site defaults to Home Assistant's home location | Proposed |
| F-223 | Every input says whether it is needed, and what happens without it | Proposed |
| F-224 | Clear, safe fallbacks when an input is missing, unavailable or stale | Proposed |
| F-225 | Every setting can be changed after adding the integration | Proposed |
| F-226 | Every setting has a form field | Proposed |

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
| 7 | Soil moisture probes and external dryness | [F-221](#f-221-dryness-from-an-external-sensor-proposed) | Proposed | Its observe-only first phase (step 0) can start as soon as probes are installed. |
| 8 | Simulator | F-217 | Placeholder | Needs a design. |

Parked: F-208 (alternate zones pass by pass), F-218 (other dose policies).

---

## When to water

### F-001 Night window
- **Want:** I want the garden watered only at night, and finished before sunrise.
- **Rules:**
  - When the clock reaches the window's start, then tonight is decided.
  - The window ends at the latest end, or a set time before sunrise, whichever comes first.
  - A pass must end 2 minutes before the window does.
  - When a pass would run past the end, then it is shortened.
  - When not even a minimum pass fits, then the night stops ("no time").
  - When water is still owed at the end, then the night stops ("the window closed with water still owed").
  - Start and end fall on the same date. A window across midnight, or starting after sunrise, never waters (proposed fix: F-220).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `window.start` 00:05; `window.latest_end` 07:00; `window.before_sunrise_min` 15
- **Shows in:** trace `window`, `end`; messages `stop.no_time`, `stop.window_closed`
- **Tests:**
  - `core/test_night.py::test_doesnt_fit_before_sunrise`
  - `::test_window_end_shortens_the_last_watering`
  - `::test_window_closes_with_water_still_owed`
  - `::test_windy_all_night_ends_with_the_reason`
  - The sunrise calculation (`night.window`) is not covered.

### F-002 Soil-water balance (the deficit)
- **Want:** I want to know how dry each zone is, from my own weather station.
- **Rules:**
  - Every hour, the evaporation of the past hour, scaled for the zone's plants, makes the zone drier.
  - Rain makes it wetter, and so does watering (F-024).
  - A zone never counts as drier than its cap, or wetter than a small surplus (the rest drains away).
  - Evaporation is computed with the standard reference method (FAO-56 Penman-Monteith, hourly, ASCE coefficients).
- **Status:** Shipped ≤ 0.3.0
- **Settings:**
  - `site.latitude`, `site.longitude`, `site.elevation_m` (no default)
  - per zone `kc` 0.7, `cap_mm` 25, `surplus_mm` 3
  - station entities in the entity map
- **Shows in:** `sensor.sprink_o_matic_zone_deficit_<zone>`; trace `weather.deficits_mm`
- **Tests:**
  - `core/test_et0.py` (all 8)
  - `core/test_balance_tariff.py::test_hour_adds_loss_and_takes_rain`, `::test_hour_is_clamped`
  - `core/test_state.py::test_hours_apply_once_in_order`
  - `ha/test_integration.py::test_station_hours_move_the_deficit`
  - `oracle/test_smart_irrigation.py` (3)

### F-003 Missing station hours
- **Want:** I want the count to keep going when the station drops out.
- **Rules:**
  - When an hour has no temperature, humidity or wind, then it uses the month's normal evaporation.
  - When an hour has no rain figure, then it counts as no rain and is marked as a gap.
  - When more than 6 of the last 24 hours used the normal, then an alert says the station is missing data.
  - When hours were missed (a restart), then they are caught up from the recorder, at most 30 days back. Older ones use the normal.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `budget.et0_normal` (12 values, no default)
- **Shows in:** `binary_sensor.sprink_o_matic_alert` (text `alert.station_gaps`); deficit attribute `filled_hours`
- **Tests:**
  - `core/test_state.py::test_gaps_fill_and_flag`
  - `core/test_et0.py::test_normal_hour`
  - The station-gaps alert threshold is not covered.

### F-004 Due mark
- **Want:** I want a zone watered only once it is dry enough to be worth it.
- **Rules:**
  - When a zone's deficit reaches its due mark, then it is due.
  - When it is under the mark, then it is not watered tonight. The trace says how many mm and about how many days are left.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** per zone `due_mm` 8
- **Shows in:** trace `due`; message `why.not_due`
- **Tests:**
  - `core/test_planner.py::test_due_zone_waters_a_dose_that_follows_the_deficit`
  - `::test_every_check_is_shown_and_the_deciding_one_marked`

### F-005 Not two nights running
- **Want:** I want no zone watered two nights in a row.
- **Rules:**
  - When a zone got at least a minimum dose yesterday (real runs added up over the day), then it is skipped tonight.
  - A short test run doesn't count.
  - Dry-run waterings don't count, so on paper a zone may "water" night after night (see DESIGN.md, open question Q-9).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** per zone `dose_min_mm` 5 (the threshold)
- **Shows in:** trace `last_night`; message `why.watered_last_night`
- **Tests:**
  - `core/test_planner.py::test_never_two_nights_running`
  - `core/test_state.py::test_a_watering_counts_once_the_day_adds_up_to_a_minimum_dose`

### F-006 Soil still wet
- **Want:** I want a zone with a soil sensor skipped while the soil is still wet.
- **Rules:**
  - When a zone has a wet mark and its sensor reads at or above it, then it is skipped tonight.
  - When there is no sensor or no mark, then this check passes.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** per zone `wet_mark` none; entity map `zones.<zone>.soil`
- **Shows in:** trace `soil`; message `why.soil_wet`
- **Tests:** `core/test_planner.py::test_skips`

### F-007 Rain forecast hold
- **Want:** I want it to wait for rain that is coming, but not forever.
- **Rules:**
  - When the next 48 hours' forecast (each hour weighted by its chance of rain) is at least the skip mark and at least half the zone's deficit, then the zone waits.
  - When a zone has already waited the maximum number of nights in a row, then it waters anyway.
  - When there is no forecast, then this check passes.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.forecast_skip_mm` 2; `waits.forecast_max_holds` 2; entity map `forecast`
- **Shows in:** trace `rain_forecast`, `weather`; message `why.rain_forecast`
- **Tests:**
  - `core/test_planner.py::test_forecast_hold_has_limits`
  - `::test_forecast_threshold_is_an_option`

### F-008 Rain totals unknown
- **Want:** I want no automatic watering when the rain figures are missing, unless the garden is in a long dry spell.
- **Rules:**
  - When more than 2 of the last 24 hours have no rain figure, then rain counts as unknown, no zone waters, and an alert shows.
  - When it is an extreme dry spell (F-066) and the zone is the one being watched, then it waters anyway.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none (threshold 2 hours in code)
- **Shows in:** trace `rain_known`; message `why.rain_unknown`; alert `alert.rain_unknown`
- **Tests:**
  - `core/test_planner.py::test_rain_unknown_is_overridden_in_extreme`
  - `ha/test_integration.py::test_entities_land_off_with_english_ids` (alert on with no station data)

### F-009 Pause a zone, skip it tonight
- **Want:** I want to stop a zone for a while, or just for tonight.
- **Rules:**
  - When a zone's "paused" switch is on, then it never waters, and its money share goes to the others.
  - When its "skip tonight" switch is on, then it doesn't water tonight. The switch turns itself off once read at the window's start.
  - When either switch changes, then the plan is redone.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:**
  - `switch.sprink_o_matic_zone_paused_<zone>`, `switch.sprink_o_matic_zone_skip_tonight_<zone>`
  - trace `paused`, `skip_tonight`
- **Tests:**
  - `core/test_planner.py::test_skips`
  - `core/test_budget.py::test_extreme_and_paused_shares`

### F-010 New install spin-up
- **Want:** I want a new install to start from a sensible dryness, not from zero.
- **Rules:**
  - When installed, then the balance starts full 30 days back and catches up on the recorder's history.
  - Money starts at zero on the install day, and the 12-month count starts then.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** deficit sensors
- **Tests:** `core/test_state.py::test_new_install_spins_up_from_history`

## How much

### F-020 Dose
- **Want:** I want each watering sized to how dry the zone is, but never too small or too big.
- **Rules:**
  - When a zone waters, then it gets its deficit, at least the minimum dose and at most the maximum dose.
  - When its money can't pay all of that, then it gets what the money pays (F-063).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** per zone `dose_min_mm` 5, `dose_max_mm` 10, `area_m2` (no default)
- **Shows in:** trace `dose`, `size`, `if_watered`; message `why.water`
- **Tests:**
  - `core/test_planner.py::test_dose_is_clamped`
  - `::test_due_zone_waters_a_dose_that_follows_the_deficit`
  - `core/test_state.py::test_if_watered_says_what_the_night_then_does`

### F-021 Flow sources
- **Want:** I want litres worked out from the best source available, and no watering when there is none.
- **Rules:**
  - A zone's flow comes from its own meter, else a supply meter for all zones, else an estimate I enter.
  - An estimate is refused where a meter covers the zone.
  - When a zone has no flow (or its meter hasn't learned one yet), then it is not watered and says why.
- **Status:**
  - Estimates: Shipped ≤ 0.3.0.
  - Meters: the learning code is Built, not wired. The HA layer reads no meter yet (B5, F-214).
- **Settings:** per zone `meter` false, `estimate_lpm` none; `supply_meter` none ("mains" or "pump")
- **Shows in:** trace `flow`; messages `why.no_flow`, `night.drop_no_flow`
- **Tests:**
  - `core/test_water.py` (all 8)
  - `core/test_planner.py::test_unknown_flow_never_waters_and_says_why`
  - `core/test_night.py::test_unknown_flow_is_dropped_not_guessed`

### F-022 Estimated flag
- **Want:** I want to see when numbers rest on a guessed flow.
- **Rules:**
  - When litres come from an estimate, then the verdict, the night's log, the run, the month's money and the sensors say "(estimated)".
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** message suffix `estimated`; attributes `estimated` on several sensors
- **Tests:**
  - `core/test_planner.py::test_an_estimated_flow_waters_flagged`
  - `core/test_night.py::test_an_estimated_flow_waters_and_says_so`
  - `core/test_budget.py::test_estimated_litres_flag_the_month`
  - `ha/test_integration.py::test_a_valve_run_is_booked_estimated`

### F-023 Overspray credit
- **Want:** I want a zone credited for water another zone's sprinklers throw on it.
- **Rules:**
  - When a zone is watered, then the zone it oversprays gets the set percentage of its mm as well.
- **Status:** Shipped ≤ 0.3.0, default off (0%). Design E's brief says not to use it for picking splits (DESIGN.md D-17).
- **Settings:** per zone `overspray_to` none, `overspray_pct` 0
- **Shows in:** deficit sensors
- **Tests:** `core/test_balance_tariff.py::test_credit_with_overspray`, `::test_credit_cannot_pass_surplus`

### F-024 Every real run counts
- **Want:** I want every watering counted, whether it was mine, the controller's own program, or a dry run.
- **Rules:**
  - When a zone's valve closes, then the run is booked from the controller's "last run minutes", or from the time it was open if that figure is missing or more than 2 minutes off.
  - A real run lowers the deficit, adds to the zone's water and the month's money, and draws on the tank.
  - A dry-run pass is written to the ledger only. It changes no money, no deficit, and only the dry run's own tank (F-072).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `zones.<zone>.valve`, `zones.<zone>.last_run_minutes`
- **Shows in:** `sensor.sprink_o_matic_zone_water_<zone>`
- **Tests:**
  - `core/test_state.py::test_a_run_books_estimated_water`
  - `::test_a_zone_without_a_source_counts_minutes_only`
  - `::test_dry_run_runs_are_ledger_only`
  - `core/test_budget.py::test_dry_run_runs_never_count`
  - `ha/test_dry_run.py::test_an_outside_watering_is_booked_and_holds_the_dry_run`

## Passes and waits

### F-030 Passes
- **Want:** I want a night watered in short passes that the controller allows.
- **Rules:**
  - A pass is one valve for a whole number of minutes.
  - A pass is at most the controller's per-run limit minus one minute, and at most what is still owed.
  - It is also limited by what the tank holds above its reserve and by the time left in the window.
  - The trace says which of these set each pass.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `device_limit` (the controller's per-run limit)
- **Shows in:** trace `pass` ("set by owed / device_limit / tank / window"); message `night.open_dry_run`
- **Tests:**
  - `core/test_night.py::test_dry_run_night_in_waterings`
  - `::test_the_summary_keeps_each_pass_and_a_row_per_zone`

### F-031 One zone at a time, in order
- **Want:** I want zones watered one after the other.
- **Rules:**
  - When several zones are owed water, then the first one in the settings' zone list runs until done, then the next.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** the order of `zones`
- **Shows in:** trace `pass`
- **Tests:** `core/test_night.py::test_zones_in_order`

### F-032 No tiny leftovers
- **Want:** I want the pump not started just for a minute or two.
- **Rules:**
  - When what is left for a zone is less than a minimum pass, then that zone is done for tonight.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.run_min` 3
- **Shows in:** trace `remainder`, `if_watered` ("the last N L is under a 3-min pass and is dropped"); message `night.drop_remainder`
- **Tests:**
  - `core/test_planner.py::test_every_check_is_shown_and_the_deciding_one_marked`
  - `core/test_state.py::test_if_watered_says_what_the_night_then_does`

### F-033 Soak after every pass
- **Want:** I want a wait after every pass, always, so the water soaks in.
- **Rules:**
  - When any pass of any zone ends, then the next pass waits at least the minimum.
  - When a factor is set, then it waits the factor times the pass's minutes instead, if that is longer.
  - When the tank also needs time, then the longer wait counts, not both added.
  - The plan and the night use the same rule.
- **Status:** Shipped 0.5.0 (minimum); 0.6.0 (factor)
- **Settings:** `waits.soak_min` 30 (0–120, 0 = off); `waits.soak_factor` 0 (0–10, 0 = off)
- **Shows in:**
  - trace `soak` ("set by the 30-min minimum" or "set by 2.5 x the 14-min pass")
  - summary attributes `soak_min`, `soak_factor`; `waits_min.soak`; message `wait.soak`
- **Tests:**
  - `core/test_night.py::test_every_pass_of_any_zone_is_followed_by_the_soak`
  - `::test_the_pause_grows_with_the_pass_it_follows`
  - `::test_the_soak_and_the_tank_overlap_rather_than_add`
  - `::test_the_soak_is_an_option_from_0_to_120_minutes`
  - `ha/test_integration.py::test_an_entry_from_before_the_soak_gets_it_and_can_set_it`

### F-034 Tank reserve
- **Want:** I want the tank never drawn below its reserve.
- **Rules:**
  - A pass uses only what the tank holds above its reserve (and above the house's assumed use since it was last full).
  - When the tank is refilling, then it waits until a whole pass fits.
  - When no refill is coming, then it takes what is there, if that is at least a minimum pass.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `tank.capacity_l` (no default), `tank.reserve_l` 0, `tank.house_on_tank` true, `tank.house_lph` 0
- **Shows in:** trace `tank`; message `wait.tank`; phase `refilling`
- **Tests:**
  - `core/test_night.py::test_tank_short_waits_for_the_refill`
  - `::test_no_water_ends_short`
  - `::test_a_low_tank_still_gives_a_shorter_pass`
  - `::test_while_refilling_it_waits_for_a_whole_pass`

### F-035 Wind
- **Want:** I want no watering while it is windy.
- **Rules:**
  - Before each pass, the 10-minute mean wind and the gust must both be under their limits, or it waits.
  - Unknown wind counts as windy.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.wind_mean_kmh` 12, `waits.gust_kmh` 25; entity map `wind`, `gust`
- **Shows in:** trace `wind`; message `wait.wind`
- **Tests:** `core/test_night.py::test_delays`, `::test_wind_limits_are_options`, `::test_windy_all_night_ends_with_the_reason`

### F-036 Raining now
- **Want:** I want no pass started while it is raining.
- **Rules:**
  - When the "raining" sensor is on, then it waits.
  - When that sensor is unknown, then it doesn't wait (the rain totals and forecast already count).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `raining`
- **Shows in:** trace `rain`; message `wait.rain`
- **Tests:** `core/test_night.py::test_delays`

### F-037 Pause while in use
- **Want:** I want watering to stop while someone in the house needs the water.
- **Rules:**
  - When any "pause while on" entity turns on during a pass, then that pass ends.
  - No new pass starts until those entities have been off for the hold time.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `waits.pause_hold_min` 10; entity map `pause_while_on`
- **Shows in:** trace `pause`; messages `wait.pause`, `night.close_pause`
- **Tests:** `core/test_night.py::test_pause_cuts_a_running_watering_and_holds`, `::test_pause_on_paper_too`

### F-038 Wait while in use
- **Want:** I want watering delayed while something else is going on, without cutting a pass.
- **Rules:**
  - When any "wait while on" entity is on, then no new pass starts. A running pass continues.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `wait_while_on`
- **Shows in:** trace `hold`; message `wait.hold`
- **Tests:** `core/test_night.py::test_delays`

### F-039 Someone else is watering
- **Want:** I want it never to water over another watering.
- **Rules:**
  - When a zone valve is open that this night didn't open, then it waits.
  - The other watering is booked like any run (F-024).
- **Status:** Shipped ≤ 0.3.0. Stopping the night when this happens during our pass is F-211, decided for B4.
- **Settings:** entity map `zones.<zone>.valve`
- **Shows in:** trace `busy`; message `wait.busy`
- **Tests:** `ha/test_dry_run.py::test_an_outside_watering_is_booked_and_holds_the_dry_run`

### F-040 Controller limit unknown
- **Want:** I want no pass started without knowing the controller's own limit.
- **Rules:**
  - When the controller's per-run limit can't be read, then the night waits.
- **Status:** Shipped ≤ 0.3.0. The hourly plan assumes 15 min in that case (see DESIGN.md, disagreement X-6).
- **Settings:** entity map `device_limit`
- **Shows in:** trace `no_limit`; message `wait.no_limit`
- **Tests:** `core/test_night.py::test_delays` (`limit=None`)

### F-041 Waits counted once
- **Want:** I want to see how long the night waited, and for what, without double counting.
- **Rules:**
  - Each waiting minute is counted under the first reason that applies, in this order: soak, someone else watering, pause, wait while on, rain, wind, controller limit unknown, then tank.
  - The trace also lists the other reasons that were true at the same time.
- **Status:** Shipped ≤ 0.3.0; soak added 0.5.0
- **Settings:** none
- **Shows in:** `waits_min` on the last-night sensor; trace wait steps ("would also wait for: …")
- **Tests:** `core/test_night.py::test_the_soak_and_the_tank_overlap_rather_than_add`

## Limits and safety

### F-050 Controller trouble stops the night
- **Want:** I want the night stopped when the controller is offline, a valve is stuck, or the controller's daily limit is reached.
- **Rules:**
  - When the controller has been offline for 5 minutes, then the night stops.
  - When the "valve stuck" sensor is on, then the night stops.
  - When any "daily limit reached" sensor is on, then the night stops.
  - Any valve we opened is asked to close.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** entity map `device_online`, `valve_stuck`, `daily_cap`
- **Shows in:** trace `end`; messages `stop.device_offline`, `stop.valve_stuck`, `stop.daily_cap`
- **Tests:** `core/test_night.py::test_faults_stop_the_night`, `::test_a_fault_closes_our_open_valve`

### F-051 Valve that never opens
- **Want:** I want the night stopped if a valve we asked to open doesn't.
- **Rules:**
  - When a valve hasn't reported open 2 minutes after we asked, then the night stops and it is asked to close, in case it opens late.
- **Status:** Built, not wired. The engine does it; it applies only in Live (F-082).
- **Settings:** none
- **Shows in:** trace `end`; message `stop.valve_did_not_open`
- **Tests:** `core/test_night.py::test_valve_that_never_opens_stops_the_night`, `::test_real_night_waits_for_the_valve`

### F-052 Our valve closes
- **Want:** I want our valve closed, even if the controller misses it.
- **Rules:**
  - When a pass is 2 minutes past its end and the valve is still open, then we ask it to close.
  - We keep asking while it stays open.
- **Status:** Built, not wired (Live only)
- **Settings:** none
- **Shows in:** message `night.close_overdue`
- **Tests:**
  - `core/test_night.py::test_close_is_asked_again_while_the_valve_stays_open`
  - `::test_switching_off_mid_watering_closes_ours`

### F-053 Cut tonight
- **Want:** I want a button that ends tonight.
- **Rules:**
  - When "cut" is pressed, then our pass ends, nothing more is owed tonight, and the night ends "cut by hand".
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** `button.sprink_o_matic_cut`; message `stop.cut`
- **Tests:** `core/test_night.py::test_cut`

### F-054 Mode change ends the night
- **Want:** I want a mode change mid-night to end that night cleanly.
- **Rules:**
  - When the mode changes during a night (or is set to Off), then the night ends "the mode changed" and our valve is asked to close.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** message `stop.mode_changed`
- **Tests:** `core/test_night.py::test_mode_change_mid_night_ends_it`, `::test_switching_off_mid_watering_closes_ours`

### F-055 Single choke points
- **Want:** I want exactly one piece of code able to open a valve, and one able to send a message, and both shut unless Live.
- **Rules:**
  - Only the actuator may move a valve, and only the notifier may send.
  - Both refuse unless the mode is Live **and** this build offers Live.
  - The only outside service the integration calls is the weather forecast.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none (`const.AVAILABLE_MODES`)
- **Shows in:** log "valve action refused in mode …"
- **Tests:**
  - `test_source_rules.py::test_single_choke_points`
  - `ha/test_dry_run.py::test_the_gates_stay_shut_outside_live`, `::test_a_dry_run_night_plans_logs_and_opens_nothing`
  - `ha/test_integration.py::test_it_calls_no_service_of_its_own`

### F-056 Restart safe
- **Want:** I want a restart, even mid-night, to carry on where it was.
- **Rules:**
  - Everything it keeps is saved: right away after a booking or a choice, otherwise within 10 seconds.
  - When it starts again, then it reloads that state and the night continues minute by minute.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** storage file `.storage/sprink_o_matic.<entry>`
- **Tests:**
  - `core/test_night.py::test_restart_mid_watering`
  - `core/test_state.py::test_the_whole_state_round_trips_through_json`
  - `ha/test_integration.py::test_state_survives_a_reload`

### F-057 Mode across restarts
- **Want:** I want the mode kept as it was after a restart, but never one this build can't run.
- **Rules:**
  - When it restarts, then the mode is what it was.
  - When that mode isn't offered by this build, then it goes back to Off.
  - When it comes back in Live, then it says so once.
- **Status:** Shipped ≤ 0.3.0. The Live notice is only written to the log; sending it is F-212.
- **Settings:** none
- **Shows in:** `select.sprink_o_matic_mode`; message `restart.live`
- **Tests:** `core/test_report.py::test_restart_notice_only_in_live`. The fall back to Off is not covered.

## Money

### F-060 Monthly and yearly budget
- **Want:** I want irrigation to cost no more than a set amount a month, and a set amount over 12 months.
- **Rules:**
  - The month follows the meter's reading day.
  - Summer months have one ceiling and the rest another.
  - It plans to the ceiling less a safety margin.
  - When the 12-month total would pass its own ceiling (less the margin), then that becomes the month's limit.
  - What irrigation costs is only what it adds to the bill on top of the house's own use.
- **Status:** Shipped ≤ 0.3.0
- **Settings:**
  - `budget.summer`, `budget.winter`, `budget.year` (no default)
  - `budget.margin` 0.15, `budget.summer_months` {11, 12, 1, 2, 3}, `budget.reading_day` 1, `budget.expected_house_m3` 10
- **Shows in:**
  - `sensor.sprink_o_matic_month_cost`, `_year_cost`, `_budget_left`
  - trace `objectives`
- **Tests:**
  - `core/test_budget.py::test_billing_month_calendar`, `::test_billing_month_from_a_reading_day`, `::test_reading_day_must_exist_every_month`, `::test_ceiling_by_season`, `::test_month_allowance_is_the_tariff_edge_under_the_margin`, `::test_spent_is_irrigations_extra`, `::test_twelve_months_can_be_the_limit`, `::test_only_the_last_eleven_closed_months_count`, `::test_mains_meter_plans_against_at_least_the_usual_house`
  - `core/test_state.py::test_new_day_closes_the_billing_month`

### F-061 Tariff
- **Want:** I want water priced the way the utility bills it.
- **Rules:**
  - The bill is a fixed charge, then flat steps, then per-m³ blocks.
  - Optionally, once the month passes a set volume, every m³ above it is billed at the price of the block the total reached.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `tariff.fixed`, `tariff.flat`, `tariff.blocks`, `tariff.whole_block_from` (no defaults)
- **Shows in:** costs everywhere
- **Tests:** `core/test_balance_tariff.py` (tariff tests, 9)

### F-062 Money shares between zones
- **Want:** I want the month's money split between zones.
- **Rules:**
  - Each zone gets its share of the month's litres, as a ceiling.
  - On an extreme dry spell, then the extreme shares apply.
  - A paused zone's share goes to the others.
  - A share not used tonight stays the zone's own.
  - In the last 7 days of the month, the first zone may use what the others left.
- **Status:** Shipped ≤ 0.3.0. Design E proposes removing it (F-202).
- **Settings:** per zone `share` 0.5, `share_extreme` none
- **Shows in:** `budget_left` attributes `shares`, `zone_litres`; trace `distribution`, `split`
- **Tests:**
  - `core/test_budget.py::test_shares_are_ceilings_in_litres`, `::test_extreme_and_paused_shares`, `::test_last_week_the_first_zone_takes_what_is_left`
  - `core/test_planner.py::test_the_first_zone_spends_from_the_same_allowance`

### F-063 Money pays a minimum dose
- **Want:** I want no watering a zone's money can't pay for.
- **Rules:**
  - When what is left for a zone is less than one minimum dose, then it doesn't water.
  - When it is less than the full dose, then the dose is cut to the money.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** see F-060, F-062
- **Shows in:** trace `money`, `size`; message `why.no_budget`
- **Tests:** `core/test_planner.py::test_no_money`

### F-064 Spacing out when money is tight (care)
- **Want:** I want waterings spread out over the month when the money won't cover them all, never leaving a zone too dry.
- **Rules:**
  - Each night, it compares the waterings the rest of the month asks for with the waterings the zone's money pays.
  - When the money pays fewer, then tonight's due mark is raised so they spread evenly, but never above the floor.
  - At most one watering every other night is asked for.
  - The care level sets how cautious it is:
    - Strict assumes 20% more evaporation and ignores the forecast.
    - Normal uses the forecast.
    - Relaxed also counts normal rain, if monthly normals are set.
    - No brakes never spaces out.
    - YOLO drops money limits (F-065).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `budget.floor_mm` 18, `budget.rain_normal` none; care via `select.sprink_o_matic_budget_care` (Normal)
- **Shows in:** trace `pace`, `spacing`; message `why.spaced_out`
- **Tests:**
  - `core/test_budget.py` pace tests (8)
  - `core/test_planner.py::test_backing_off_spaces_waterings`

### F-065 YOLO
- **Want:** I want to be able to switch every money limit off.
- **Rules:**
  - When care is YOLO, then no money check, no spacing and no shares apply.
  - Everything else (weather, tank, waits) still does.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** care select
- **Shows in:** `binary_sensor.sprink_o_matic_yolo`
- **Tests:** `core/test_budget.py::test_yolo_lifts_every_money_limit`, `core/test_planner.py::test_yolo_waters_past_the_money`

### F-066 Extreme dry spell
- **Want:** I want a long dry spell noticed, so the zone I care most about is protected.
- **Rules:**
  - When the watched zone's deficit has been at or over the extreme mark for 5 days, then "extreme" turns on.
  - After 3 days under it, it turns off.
  - While on, extreme shares apply (F-062) and missing rain figures don't stop the watched zone (F-008).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `extreme.mm` 15, `extreme.days_in` 5, `extreme.days_out` 3; per zone `watch_extreme` false (none set = the first zone)
- **Shows in:** deficit attribute `extreme`; trace `weather.extreme`
- **Tests:** `core/test_budget.py::test_extreme_on_after_five_days_off_after_three`, `::test_extreme_run_breaks`

### F-067 Advice to pause a zone
- **Want:** I want to be told when, in a dry spell, pausing the other zones would let the watched one get what it needs.
- **Rules:**
  - When it is extreme and the watched zone's money pays fewer waterings than asked, then it suggests pausing the others and says how many litres that frees.
  - It never pauses a zone itself.
- **Status:** Built, not wired. `planner.decide` returns it and `report.advice` words it, but the runtime drops it (`_advice` is unused).
- **Settings:** none
- **Shows in:** nothing yet (message `advice.pause`)
- **Tests:** `core/test_planner.py::test_advice_to_pause_the_other_zone`

### F-068 Plan cost
- **Want:** I want to see what tonight's plan would add to the bill.
- **Rules:**
  - When there is a plan, then its cost is what its litres would add to this month's bill.
- **Status:** Shipped 0.4.0
- **Settings:** none
- **Shows in:** summary attribute `cost`, text "~$ …"; trace `if_watered.cost`
- **Tests:** `core/test_state.py::test_a_plan_is_the_next_night_simulated_and_saves_nothing`

## Tank

### F-070 Reckoned tank
- **Want:** I want to know roughly how much water is in the tank without a level sensor.
- **Rules:**
  - When "Tank full" is pressed, then it counts as full.
  - Every booked run takes its litres off.
  - The house's assumed use since it was last full is taken off too.
  - Never seen full counts as empty.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `tank.*`
- **Shows in:**
  - `sensor.sprink_o_matic_tank` (attributes `available`, `reserve`, `full_at`, `filling`, `assumed_refill`)
  - `button.sprink_o_matic_tank_full`
- **Tests:**
  - `core/test_tank.py::test_never_seen_full_is_empty`, `::test_available_leaves_reserve_and_house_draw`, `::test_irrigation_only_tank`, `::test_book_and_inflow`
  - `core/test_state.py` (tank_full)

### F-071 Assumed float refill
- **Want:** I want the tank's float refill assumed when no meter sees it.
- **Rules:**
  - When the tank is down by the float's band, then it starts refilling at the set rate until full.
  - Without those two settings, it only refills by the button.
  - A new install with a refill rate (and no supply meter) starts full.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `tank.float_band_l` none, `tank.fill_lpm` none
- **Shows in:** tank attribute `filling`
- **Tests:** `core/test_tank.py::test_assumed_fill_follows_the_float`, `::test_no_assumption_without_its_settings`

### F-072 Dry run's own tank
- **Want:** I want a dry run to show what the tank would have done, without changing the real count.
- **Rules:**
  - When a dry-run night begins, then it copies the real tank and draws on the copy.
  - The real tank only sees real runs.
- **Status:** Shipped 0.3.0
- **Settings:** none
- **Shows in:** trace `tank` inputs
- **Tests:** `core/test_state.py::test_dry_run_runs_are_ledger_only`

### F-073 Refills and flows from a supply meter
- **Want:** I want a supply meter to tell when the tank refilled and what each zone really draws.
- **Rules:**
  - When the meter shows inflow at or over the refill rate for some minutes, then a refill has started. It ends at the first minute under the rate.
  - When a refill ends after a cycle where only one zone ran, then that zone's flow is learned.
  - When far more came in than was booked, then the cycle is suspicious.
- **Status:** Built, not wired (B5, F-214)
- **Settings:** `tank.refill_lpm` 12, `tank.refill_min_minutes` 5, `tank.pump_max_lpm` 80, `tank.flow_samples` 7; `supply_meter`
- **Shows in:** nothing yet
- **Tests:** `core/test_tank.py` (cycle and refill tests, 6); `core/test_water.py` (meter learning)

## Modes

### F-080 Off
- **Want:** I want it installed safely, doing nothing but showing what it would decide.
- **Rules:**
  - A new install starts in Off, and there is no way to create it in another mode.
  - In Off, tonight's verdicts are shown and the plan says "If it were on", but nothing is owed and nothing runs.
  - A preview in Off teaches the planner nothing (no forecast-hold count).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `select.sprink_o_matic_mode`
- **Shows in:** summary ("Off. If it were on: …")
- **Tests:**
  - `core/test_night.py::test_off_owes_nothing`
  - `core/test_state.py::test_off_previews_tonight_without_learning`
  - `ha/test_integration.py::test_entities_land_off_with_english_ids`

### F-081 Dry run
- **Want:** I want the night run on paper, in real time, exactly as Live would, to compare against what really happens.
- **Rules:**
  - In Dry run, the night runs minute by minute with every wait and stop.
  - Each pass it would make is written to the logbook as "would open …" and booked as a dry-run run.
  - No valve moves and nothing is sent.
- **Status:** Shipped 0.3.0
- **Settings:** mode select
- **Shows in:** logbook; last-night sensor `dry_run: true`; message `night.open_dry_run`
- **Tests:**
  - `ha/test_dry_run.py::test_a_dry_run_night_plans_logs_and_opens_nothing`
  - `core/test_night.py::test_dry_run_night_in_waterings`

### F-082 Live
- **Want:** I want the valves opened for real once the dry run has earned trust.
- **Rules:**
  - Same as Dry run, but `Open`/`Close` go to the actuator (F-210).
  - A pass ends when the valve reports closed, and it is booked like any run.
- **Status:** Decided (B4). The engine handles Live; the build doesn't offer it (`AVAILABLE_MODES` = Off, Dry run).
- **Settings:** mode select
- **Shows in:** message `night.open`
- **Tests:** `core/test_night.py::test_real_night_waits_for_the_valve` (engine only)

## Reporting

### F-090 Plan before the night
- **Want:** I want to see, before the night, what it is going to do.
- **Rules:**
  - Every hour, and whenever the mode, care, a pause or a skip changes, the next night is decided and simulated. It assumes calm weather and the tank as reckoned now.
  - The summary then reads "Plan for tonight (as of HH:MM)": per zone, the minutes, passes, times, litres and cost.
  - When the night begins, then the night's own state replaces the plan.
  - When the plan fails, then the rest keeps running and it is tried again next hour.
- **Status:** Shipped 0.4.0
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_summary` (attributes `plan`, `as_of`, `night`, `cost`, `assumes`, `zones`, `trace`)
- **Tests:**
  - `ha/test_dry_run.py::test_the_plan_shows_before_the_night_and_gives_way_to_it`, `::test_a_failing_plan_leaves_the_rest_running`
  - `core/test_state.py::test_a_plan_is_the_next_night_simulated_and_saves_nothing`

### F-091 Last night
- **Want:** I want to see what happened last night, per zone.
- **Rules:**
  - When a night ends, then a one-line text and per-zone rows are kept. The rows give why, what limited it, passes, minutes, litres, mm, start, end and litres short.
  - The last 30 nights are kept.
- **Status:** Shipped 0.3.0
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_last_night` (attributes `night`, `dry_run`, `estimated`, `stopped`, `waits_min`, `zones`, `trace`)
- **Tests:**
  - `core/test_report.py::test_last_night`, `::test_last_night_dry_run_stopped_and_estimated`
  - `core/test_night.py::test_the_summary_keeps_each_pass_and_a_row_per_zone`
  - `core/test_planner.py::test_each_verdict_says_what_held_the_zone_back`

### F-092 Debug trace
- **Want:** I want every reason behind a decision, raw, including the checks that didn't decide.
- **Rules:**
  - Every decision lists all its checks in order, each with its outcome in words.
  - The check that decided is marked. The ones after it say what they *would* have done.
  - The trace opens with the objectives, the money's distribution and split, the weather and the window.
  - It then follows the night: each wait when it starts, each pass, each stop.
  - The night's part keeps at most 25 steps, plus the end.
  - The trace is never written to the recorder, and only the newest night keeps one.
- **Status:** Shipped 0.5.0
- **Settings:** none
- **Shows in:** attribute `trace` on the summary and last-night sensors (`inputs`, `zones`, `run`, `rules`)
- **Tests:**
  - `core/test_planner.py::test_every_check_is_shown_and_the_deciding_one_marked`, `::test_the_deciding_check_names_its_verdict_and_later_stops_are_would`, `::test_an_unknown_deficit_still_says_why_for_each_check`, `::test_the_night_opens_with_objectives_distribution_and_split`
  - `core/test_night.py::test_the_trace_follows_the_night`, `::test_the_trace_keeps_a_bounded_run`
  - `core/test_state.py::test_only_the_newest_night_keeps_its_trace`
  - `ha/test_dry_run.py::test_the_trace_shows_how_each_decision_was_reached`

### F-093 Logbook in my language
- **Want:** I want the night's lines in the logbook in my language.
- **Rules:**
  - Each verdict, pass, stop and night summary goes to the logbook in HA's language (English or Spanish), and to HA's log in English.
  - The trace stays English.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** HA language
- **Shows in:** logbook (name "Sprink-O-Matic")
- **Tests:** `core/test_report.py::test_translations_match_the_english_table`, `::test_every_message_key_used_exists`, `::test_join_and_fallback`

### F-094 Alerts
- **Want:** I want one alert when weather data is missing.
- **Rules:**
  - When rain is unknown (F-008), then the alert is on with that text.
  - Else, when the station is missing hours (F-003), then it is on with that text.
  - Else it is off.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** `binary_sensor.sprink_o_matic_alert` (attribute `text`)
- **Tests:** `ha/test_integration.py::test_entities_land_off_with_english_ids`, `::test_station_hours_move_the_deficit`

### F-095 What it is doing now
- **Want:** I want to see whether it is idle, waiting, watering, refilling or done, and why.
- **Rules:**
  - The phase follows the night.
  - While waiting, the reason is the wait. While watering, it is the zone.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_phase` (attribute `reason`)
- **Tests:** `core/test_night.py` (phase assertions)

### F-096 Sensors
- **Want:** I want dryness, water used, money and the tank available as sensors with history.
- **Rules:**
  - Per zone: the deficit (mm) and all-time water (L).
  - For the whole system: this month's cost, the 12-month cost, money left, and the tank.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_zone_deficit_<zone>`, `_zone_water_<zone>`, `_month_cost`, `_year_cost`, `_budget_left`, `_tank`
- **Tests:** `ha/test_integration.py::test_entities_land_off_with_english_ids`

### F-097 Entity ids and names
- **Want:** I want entity ids that never change with the language, and names in my language.
- **Rules:**
  - Ids are English: `<domain>.sprink_o_matic_<key>[_<zone>]`.
  - Names come from translations (en, es, es-419).
  - All entities sit on one service device.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none (`const.EXPLICIT_ENTITY_IDS`)
- **Shows in:** all entities
- **Tests:** `ha/test_integration.py::test_entities_land_off_with_english_ids`, `test_source_rules.py::test_every_entity_key_has_a_translation`

### F-098 Diagnostics
- **Want:** I want a dump of the settings and state when something looks wrong.
- **Rules:**
  - When diagnostics are downloaded, then they hold the options and the whole stored state.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** HA's "Download diagnostics"
- **Tests:** not covered

### F-099 Setup and options in the UI
- **Want:** I want to set it up and change any setting from HA's UI, with my own values kept outside the code.
- **Rules:**
  - Setup has three steps: the settings as one object, then the global entities, then the entities per zone.
  - When `/config/sprink_o_matic/defaults.json` exists, then both flows start from it.
  - Bad settings are refused with the reason. Some are not checked: `budget.reading_day` (1–28), the order of `window.start` and `window.latest_end`, zone keys, and the tariff's last block (DESIGN.md X-13).
  - The options flow shows every setting, defaults included.
  - An entry saved before a new setting existed gets that setting's default.
  - Only one entry is allowed.
- **Status:** Shipped ≤ 0.3.0; all defaults shown 0.5.0
- **Settings:** `/config/sprink_o_matic/defaults.json` (optional)
- **Shows in:** Settings › Devices & services
- **Tests:** `ha/test_integration.py::test_config_flow_prefills_from_the_defaults_file`, `::test_an_entry_from_before_the_soak_gets_it_and_can_set_it`

## Code rules

### F-104 Clean, portable code
- **Want:** I want the code clean enough for anyone to read and run.
- **Rules:**
  - The core imports nothing from Home Assistant and does no I/O.
  - Code is English only, and other languages are data files.
  - Only the actuator and the notifier may call services; the forecast read is the one exception.
  - Every entity has a translation in every language.
- **Status:** Shipped (tests)
- **Tests:** `test_source_rules.py` (all 4)

---

## Proposed, decided and parked (not shipped)

Design E is DESIGN.md's D-23. **Not decided: the owner has not said yes.** Its open questions are in DESIGN.md.

### F-200 Night cap (proposed, design E)
- **Want:** I want a limit on how much one night may make up, however dry the zones are.
- **Rules:**
  - When the zones together need more than the cap, then the night gives only the cap.
  - When they need less, then each zone simply gets its need.
- **Settings (proposed):** `night.cap_min` (minutes, all zones; none = off)

### F-201 Priority as a weight on a shortage (proposed, design E)
- **Want:** I want to say which zone matters more, so that when there isn't enough, it gets more, without the other getting nothing.
- **Rules:**
  - When there is enough for everyone, then priority does nothing.
  - When there isn't, then each zone gets its priority's part of what there is (for example 7 : 3 gives 70/30).
  - A zone never gets more than its need. What it doesn't need goes to the others by priority.
  - Zones run highest priority first.
  - "What there is" is the smallest of the cap, the money, the controller's daily limits, the window and the tank.
- **Settings (proposed):** per zone `priority` 1 (equal)

### F-202 Remove money shares (proposed, design E)
- **Want:** I want one pot of money for the month, not a split I have to keep in line with priority.
- **Rules:**
  - All zones draw from one monthly pool.
  - Priority (F-201) decides only when there isn't enough.
- **Replaces:** F-062. The last-week rule and F-067 go with it.

### F-203 Join rule (proposed, design E)
- **Want:** I want a zone that is nearly due to be watered on a night another zone opened.
- **Rules:**
  - When a night opens because one zone is due, then any zone that passes every other check and is at least its minimum dose dry joins.
- **Settings (proposed):** on, at `dose_min_mm`

### F-204 Maximum pass length (proposed, design E)
- **Want:** I want no single run longer than a length I choose.
- **Rules:**
  - A pass is at most this long, and still at most the controller's limit minus one minute.
- **Settings (proposed):** `waits.pass_max_min` (none = the controller's limit − 1)

### F-205 Even or greedy passes (proposed, design E)
- **Want:** I want a zone's time split into passes the way I'd split it by hand.
- **Rules:**
  - Greedy: full-length passes, then the rest (30 min at a 20-min maximum = 20 + 10).
  - Even: equal passes (30 = 15 + 15). Even never leaves a leftover too short to run.

### F-206 Minimum part (proposed, design E)
- **Want:** I want a shortage never sliced so thin that each zone gets a pointless few minutes.
- **Rules:**
  - When a zone's part is under one minimum watering, then it drops out and its part goes to the others.
  - When only one zone is left, then it takes what there is.

### F-207 Next night after a capped night (proposed, design E)
- **Want:** I want a zone cut short by the cap allowed to water again the next night.
- **Rules:**
  - When a zone's last night was cut by the cap or a shortage, then "not two nights running" (F-005) doesn't hold it back.

### F-208 Alternate zones pass by pass (parked)
- **Want:** I want a night that gets cut short to keep the split, rather than the later zone getting nothing.
- **Rules:**
  - Each next pass goes to the zone furthest below its part.
  - Parked until real windy nights show the need.

### F-210 Actuator (decided, B4)
- **Want:** I want the integration to open and close the valves itself.
- **Rules:**
  - When the night opens a pass, then the controller is told the zone and the minutes, and the valve must report open.
  - Closing is switching the valve off.
  - Then Live is added to the offered modes.

### F-211 Another valve opens during our pass (decided, B4)
- **Want:** I want our watering to give way to anyone else's.
- **Rules:**
  - When a valve we didn't open opens during one of our passes, then ours closes and the night stops ("another valve opened"). It doesn't resume; the next night tries again.
  - Between passes the "busy" wait (F-039) stays as it is.
  - Dry run is unchanged.

### F-212 Notifications (decided, B4)
- **Want:** I want to be told when it comes back in Live after a restart, when a night stops, and about alerts.
- **Rules:**
  - Messages go only through the notifier (F-055), to a person set in the options.
  - Only the owner gets them while testing.

### F-213 Outside waterings during the night (decided, B4)
- **Want:** I want a watering someone else did tonight taken off what is still owed.
- **Rules:**
  - When an outside run is booked during a night, then that zone's owed litres drop by its litres.

### F-214 Meters (decided, B5)
- **Want:** I want real litres instead of estimates.
- **Rules:**
  - Wire F-073 and a zone or supply meter into the HA layer.
  - Measured flows replace the estimates, and the "estimated" flags go away.

### F-215 Show the advice (proposed)
- **Want:** I want to see F-067's suggestion on the dashboard or in a notification.
- **Note:** moot if F-202 removes shares.

### F-216 Rename before public (dropped)
- **Want:** I wanted a final public name before publishing.
- **Dropped 2026-12-17:** the name Sprink-O-Matic and the domain `sprink_o_matic` stay.

### F-217 Simulator (placeholder)
- **Want:** not written yet. Kept here so it has an id.

### F-218 Other dose policies (parked)
- **Want:** I want other ways to size waterings than "follow the deficit".
- **Rules (ideas):**
  - A fixed-minutes policy per zone.
  - A minimum gap of N nights instead of "not two nights running".
  - Water at the minimum dose after N days regardless.
  - A loss per watering for small doses.
- **Status:** Parked; largely superseded by design E.

### F-219 Daily limits in the dry run and the plan (proposed)
- **Want:** I want the dry run and the plan to stop where the controller's own daily limits would stop a real night.
- **Rules:**
  - When a zone's minutes tonight reach the controller's per-zone daily limit, or all zones reach the total, then that zone or the night stops, on paper as in Live.
- **Why:** today only the controller's "limit reached" sensors stop a night (F-050). On paper they never trip, so a dry run can show more minutes than a live night could give.

### F-220 The irrigation window of my choice (proposed)
- **Want:** I want to choose when watering may happen: a start and an end, each at a clock time or a set number of minutes before or after sunrise or sunset, and a window that may run from one day into the next.
- **Status:** Proposed. The requirements are decided (DESIGN.md D-25); the design below is not.
- **Today (2026.12.0, F-001):**
  - Settable: `window.start` 00:05, `window.latest_end` 07:00, `window.before_sunrise_min` 15. Saving them reloads the entry, and the start timer follows.
  - Fixed in code:
    - The end is always min(`latest_end`, sunrise − `before_sunrise_min`) (`core/night.py` `window`). The sun can't be switched off, and the start can't follow the sun.
    - Start and end are put on the same date. A window that crosses midnight, or starts after that day's sunrise, ends before it starts: it never waters, and nothing warns when saved.
    - Nothing checks that `start` is before the end.
    - Sunrise comes from Home Assistant's home location (`runtime.window` calls `homeassistant.helpers.sun.get_astral_event_date`), not from `site`. When there is no sunrise that day, the end is `latest_end`.
    - The night begins on a fixed time-of-day timer (`runtime.async_start`, `async_track_time_change` at `start`). A start missed because Home Assistant was down that minute is not caught up.
    - A pass ends 2 minutes before the window (`WINDOW_MARGIN_MIN`). New day at 00:00:10, the hourly balance and plan at minute 12, the night's step at second 30.

#### Settings (proposed)

Each edge of the window is an **event** (a clock time, sunrise or sunset), a signed **offset** in minutes, and an optional clock **limit**:

```yaml
window:
  start: {sun: sunset, offset_min: 120, earliest: "21:00"}   # 2 h after sunset, not before 21:00
  end:   {sun: sunrise, offset_min: -30, latest: "07:00"}    # 30 min before sunrise, not after 07:00
```

| Key | Meaning | Default |
|---|---|---|
| `at` | A clock time, `"HH:MM"`. Exactly one of `at` and `sun`. | |
| `sun` | `sunrise` or `sunset`. | |
| `offset_min` | Minutes after the event (negative = before), −720 to 720. | 0 |
| `earliest` (start only), `latest` (end only) | A clock time the edge may not cross: the start is never before it, the end never after it. | none |

A plain `"HH:MM"` is short for `{at: "HH:MM"}`. The defaults reproduce today's window exactly: `start: {at: "00:05"}`, `end: {sun: sunrise, offset_min: -15, latest: "07:00"}`.

#### Rules (proposed)
- **Which night.** Night *D* is the one whose start event falls on date *D*: the clock time on *D*, or that date's sunrise or sunset. A night keeps the name *D* even when its start, after the offset, falls on *D* + 1.
- **The start** is the start event plus its offset, moved forward to `earliest` if it is before it.
- **The end** is the first end event *after the start event*, plus its offset, moved back to `latest` if it is after it. So `sunset + 120 → sunrise − 30` ends the next morning, and `00:05 → sunrise − 15` ends the same morning.
- **A limit is placed nearest the time it limits:** the occurrence of that clock time within 12 hours of the edge's own time. "Not after 07:00" means that morning's 07:00, whatever the date.
- **No crossing into the next night.** When the end is after the next night's start, it moves back to it. The options flow refuses settings where this happens on any day of the year.
- **An empty night.** When the end is at or before the start (the offsets cross over, as on short summer nights far from the equator), the night records that it had no window, owes nothing, and stops at once with a new reason "the window is empty tonight". The zones still get their verdicts, for the summary.
- **A short night.** When the window holds less than one minimum pass (`waits.run_min` + 2 min), the night stops "no time", as today.
- **No sun that day** (polar day or night: Home Assistant gives no sunrise or sunset): the edge uses its limit alone, the start's `earliest` on date *D* and the end's first `latest` after the start. An end with no limit, or a start with no `earliest`, leaves that night without a window: it stops at once with a new reason "no sunrise or sunset today". The alert sensor says so while it lasts.
- **Daylight-saving days.** Clock edges are local times, sun events real instants. A clock time that doesn't exist that day moves forward by the change; the window's length is real minutes.
- **The night begins on the minute step**, not on a fixed timer: at the first step at or after the start, while the night hasn't begun and its end hasn't passed. A restart inside the window therefore begins a missed night late (DESIGN.md Q-19).
- **One window a day** (DESIGN.md Q-17).

#### Worked example

`start: {sun: sunset, offset_min: 120}`, `end: {sun: sunrise, offset_min: -30}`, sun times computed for made-up sites:

| Site | Night | Sunset | Start | Next sunrise | End | Window |
|---|---|---|---|---|---|---|
| 30° S | 21 Jun | 18:07 | 20:07 | 07:55 | 07:25 | 11 h 18 min |
| 30° S | 21 Dec | 20:00 | 22:00 | 05:56 | 05:26 | 7 h 26 min |
| 65° N | 21 Dec | 15:04 | 17:04 | 11:31 | 11:01 | 17 h 57 min |
| 65° N | 21 Jun | 00:21 (22 Jun) | 02:21 | 02:22 | 01:52 | **empty** (end before start) |
| 70° N | 21 Jun | none | | none | | **no sun times**: limits alone, or no night |

At 65° N the June night is empty because the sun is down for only two hours. With `latest: "07:00"` on the end, the 21 December window would end at 07:00 instead.

#### What belongs to which night
- **"Watered last night" and the day's minimum dose (F-005)** count by **watering night**, not calendar date: a run belongs to the night whose start is the latest at or before it. A manual run at 18:00 before a 22:00 window belongs to the previous night, so tonight skips the zone, as one expects. With today's 00:05 window this gives the same result as the calendar date.
- **The balance** stays hourly: the night reads the deficits at its start, whatever time that is.
- **Money** stays by the run's own date: a night across the billing month's first day bills each run to its month.
- **The new day** (the dry-spell count, the billing month) stays at midnight: both are calendar things.
- **The controller's daily limits** reset at the controller's own midnight, so a window across midnight spans two controller days. Today a "daily limit reached" sensor stops the night; that stays, and DESIGN.md Q-24 asks whether to wait for the reset instead. F-219, when built, must count per controller day.
- **The tank** is reckoned every minute; nothing changes.

#### How it shows
- **Trace:** the `window` step says how each edge was resolved, for example "waters from 22:00 (sunset 20:00 + 120) to 05:26 (sunrise 05:56 − 30)", with `start`, `end`, `sunrise`, `sunset` and what set each edge (`event`, `earliest`, `latest`, `next_night`) as inputs.
- **Entities:** two new timestamp sensors, `sensor.sprink_o_matic_window_start` and `sensor.sprink_o_matic_window_end`, for the next or current night. The Tonight sensor gains a `window` attribute (`start`, `end`, `set_by`) for the plan and for tonight.
- **Plan:** the plan simulates the resolved window. An empty night or no sun times shows as such instead of zone lines.
- **Messages:** new stops `stop.window_empty` ("the window is empty tonight") and `stop.no_sun_times` ("no sunrise or sunset today"). `stop.no_time` is reworded "no time left in the window" (DESIGN.md Q-20).

#### Validation in the options flow
- Each edge has exactly one of `at` and `sun`; `sun` is `sunrise` or `sunset`; `offset_min` is between −720 and 720.
- Every clock time is a quoted `"HH:MM"` string. A number is refused with "write times in quotes", which also fixes today's crash on an unquoted `21:30`.
- `earliest` only on the start, `latest` only on the end.
- The window is resolved for every day of the coming year at Home Assistant's location. Refused when it is empty on every day, or runs into the next night on any day. Accepted otherwise; the form's description then says on how many days it is empty or shorter than a minimum pass.

#### Code reused and changed
- `core/night.py` `window()` stays the single place a window is resolved. It becomes pure over a table of sun times (sunrise and sunset for *D* and *D* + 1, each possibly missing) that the HA layer passes in, so the core still imports nothing from Home Assistant.
- `runtime.window()` keeps using `get_astral_event_date`, now for sunrise and sunset on *D* and *D* + 1.
- `state.next_night()` becomes "the first night whose window hasn't ended and hasn't begun".
- `runtime._window_start`'s timer goes; `_minute` begins the night instead.
- `state.book()` and `planner` use the watering night for `last_watered` and the day's dose.

#### Migration (the installed instance)
- A config entry minor version 2 with `async_migrate_entry` turns the stored `start`, `latest_end` and `before_sunrise_min` into `start: {at: start}` and `end: {sun: sunrise, offset_min: −before_sunrise_min, latest: latest_end}`. An entry with none of them gets the new defaults, which are the same.
- **No behaviour change:** for every night where sunrise minus the offset comes after the start (everywhere sunrise is after 00:20), the resolved window is identical to today's. On days with no sunrise, both end at `latest_end`. The night's name, the stored nights and `last_watered` dates keep their meaning.
- The one difference: the night now begins on the minute step, so it may begin up to a minute later than today's timer (at second 30 instead of 0), and a missed start inside the window is caught up.

#### Why one window a day
A second window doesn't earn its place yet:
- The deficit is credited once; two windows would only split one night's dose in two, which passes and the soak pause already do.
- "Watered last night", the day's minimum dose and the controller's daily limits are all per day, and would each need a per-window rule.
- Evening and morning together can be had with one window across midnight.
- A use that would need it (a short cooling spray on hot afternoons) is a different feature, not a second night.

#### Size (estimate)
- Code about 240 lines:
  - the edge settings and their checks (~40);
  - resolving the window from the sun table (~60);
  - the sun table, the minute-driven start and the next night in the HA layer (~40);
  - the watering night in `state.book` and the planner (~30);
  - the migration (~25);
  - the year scan in the options flow (~30);
  - the two window sensors (~15).
- Two new messages and one reworded, in three tables.
- About 25 tests (~350 lines):
  - each edge kind, offsets of both signs, both limits;
  - crossing midnight;
  - the worked example's rows (empty night, no sun times);
  - no crossing into the next night;
  - daylight-saving days;
  - "watered last night" by watering night, including a manual evening run;
  - the plan and the trace for a window across midnight;
  - a restart inside the window;
  - the migration giving today's window on a year of dates;
  - the options flow refusing bad windows.
- **Decisions:** DESIGN.md D-25 (decided), Q-17–Q-20 and Q-22–Q-25 (open).

### F-221 Dryness from an external sensor (proposed)
- **Want:** I want soil moisture probes in the ground (any probe that reports soil moisture as a percentage) to make the integration's own calculation better: correct its balance, calibrate it, and tune its settings over time. I also want to be able to use a probe as a simple "still wet" check, or another integration's water-balance sensor in place of the own balance.
- **Status:** Proposed. Decided by the owner (DESIGN.md D-26):
  - the own engine stays;
  - the dryness source is a per-zone choice;
  - probes **enhance** the own calculation ("we need to have the ability to support sensors like that to enhance our calculations"); they are neither only an on/off gate nor a wholesale replacement;
  - the modes `model`, `gate`, `enhance` and `external` are one concept.

  The design below is not decided.
- **The numbers are proposals, not evidence.** Every threshold and default in this entry is a proposed starting value, chosen by reasoning, not measured: the 12 h settling time, the reference hour, `wet_band` 1, `reset_mm` 2, `gain` 0.3, `max_nudge_mm` 2, the confidence bands (3 and 10 mm), the disagreement stop (8 mm for 3 days, resume under 4 mm), the placement flag (5 mm), the spike (10 points), the stuck test (24 h, 3 mm), the age limit (180 min), the event counts (2 soakings, 3 waterings), the soaking size (20 mm), and the learning bounds (0.2×–5×, 0.3–1.2). Each is to be checked against real probe data before it becomes a default (see "Phasing", step 0).

#### What exists today (2026.12.0)
- **One soil sensor per zone, as a gate only (F-006).**
  - The zone step has an optional `soil` entity (`const.ZONE_INPUTS`): one entity, not several.
  - Per zone, `wet_mark` (%, default none) is the reading at or above which the zone is "still wet".
  - The reading is taken at the window's start and for each plan (`runtime.async_outlook`), as a plain number, with no unit or age check. Unavailable or non-numeric reads as "no reading", and the check passes.
  - The planner's `soil` check stops the zone with `soil_wet` (`planner._zone`). The reading never changes the deficit, the dose or anything else.
- **Tests:** only `core/test_planner.py::test_skips` (a reading of 55 over a mark of 50). No HA-side test reads a soil entity.
- **The deficit comes only from the own balance:**
  - The balance is `deficit += ET0 × kc − rain − watering`, hourly (`balance.hour`, `balance.credit`, `state.hours`), kept in `State.deficits`.
  - Positive means mm short of full. It is clamped to [−`surplus_mm`, `cap_mm`].
  - Everything downstream reads it: the planner's checks, the dose, the dry-spell count and the deficit sensors.
- **What the balance does not have:**
  - It has no measure of how much rain or watering actually reached the roots. Every mm counts fully.
  - Nothing tunes `kc`.
- Smart Irrigation is used only as a test oracle (D-02).

#### One concept: the model, plus evidence
Every zone always runs the own balance: the **model**. A zone may also have **evidence**, which one place (`core/dryness.py`) turns into the **deficit in use**. Per zone, `dryness.mode` is one of:

| Mode | Evidence | What it does | Needs |
|---|---|---|---|
| `model` (default) | none | today's balance | nothing |
| `gate` | probes | F-006 as today: "still wet" skips the zone; the deficit is the model's | `wet_mark` |
| `enhance` (lead) | probes | resets, nudges and calibrates the model; also gates | `full_pct` at least; the rest is learned or optional |
| `external` | one water-balance sensor | its value is the deficit in use; the model runs alongside for comparison and fallback | `sign`, `scale` |

The modes share one pipeline, with no duplicated logic:
1. **Read:** each source gives evidence as mm of deficit, with an age and a confidence.
   - Probes: per probe, converted with that probe's own calibration.
   - External: sign and scale applied.
2. **Check:** stale, stuck, noisy, low-battery and out-of-range evidence is dropped (below).
3. **Combine:** several probes become one value per zone.
4. **Apply:** the mode decides what the evidence may do.
   - `gate` may only say "still wet".
   - `enhance` may also reset and nudge.
   - `external` replaces.
   - No usable evidence → the model alone, and the trace says so.

The planner keeps one `soil` check and one `deficit`. The `gate` mode is `enhance` with resets, nudges and learning turned off. `external` is `enhance` with full confidence and no limits.

#### From a probe reading to mm
A probe reports a percentage (θ). The deficit it implies is:

`probe_mm = (full_pct − θ) × mm_per_point`, never below 0 (wetter than full is drainage, not storage)

- **`full_pct`** is the probe's reading at field capacity: the soil a day after a soaking, once free water has drained.
- **`mm_per_point`** is how many mm of water in the root zone one point of the probe's reading stands for.
  - For a probe reading true volumetric moisture it is `root_depth_mm / 100`.
  - Consumer probes report on their own scale, which depends on the soil, the probe and how it sits. So it is better learned than computed (below).
  - Until learned, it starts at `root_depth_mm / 100` (`root_depth_mm` default 150, a lawn's working roots).
- **`refill_pct`** (optional) is the reading at which the grass starts to suffer. It gives a check on `due_mm`: `(full_pct − refill_pct) × mm_per_point`. It doesn't replace `due_mm`; the trace shows both.
- Each probe has its own `full_pct` and `mm_per_point`, because two probes in one lawn rarely read alike.

#### Learning the calibration
Learning uses **events**, and only real ones:
- rain the station saw;
- waterings with known litres (a meter, or the zone's flow estimate), own or outside (F-213).

The probe's response to each event is measured once it has **settled**:
- the first reading after the event at least `settle_h` (default 12 h) later;
- with no rain or watering since;
- read at the **reference hour** (default the hour before the window's start), because capacitive probes drift with soil temperature over the day.

| Learned | From | How |
|---|---|---|
| `full_pct` | a soaking: an event of more than `cap_mm` + `surplus_mm`, or rain of more than 20 mm | The settled reading after it. A median of the last 5 soakings, so one odd night doesn't move it. Until there are 2, the set value (or the first soaking) is used. |
| `mm_per_point` | a watering that doesn't fill the zone (the settled reading stays under `full_pct`) | `applied_mm / (θ_after − θ_before)`. A median of the last 10 waterings, within 0.2×–5× of the starting value. |
| how much rain reaches the roots (`rain_factor`, new, default 1) | rain events that don't fill the zone | `(θ_after − θ_before) × mm_per_point / rain_mm`. Bounded 0.3–1.2. |
| `kc` | dry spells: 3 or more days without rain or watering | `(Δprobe_mm per day) / (ET0 per day)` over the spell, with the reference-hour readings. |

**What can't be told apart.** A raw consumer probe can't separate "how much of a watering reached the roots" from "how much water one point stands for": both come from the same rise in the reading. So:
- `mm_per_point` is learned from waterings, assuming all the water reached the roots (what the model already assumes). It absorbs any loss, which is the right thing for the balance: it then credits the water the probe saw.
- Rain is then measured against waterings (`rain_factor`), which is well defined.
- `kc` is measured against the learned `mm_per_point`.

A true loss from a watering (run-off, overspray) shows only as a `mm_per_point` lower than the starting value, and the trace says so when it is under half.

**Learned values change the settings only when asked.** Each learned value is shown with how many events support it. `full_pct` and `mm_per_point` are calibration of the probe: they are used once supported by enough events (2 soakings, 3 waterings). `kc` and `rain_factor` change how the model itself behaves, so they are only **suggested**: an "Apply suggestions" button on the zone, or in the options flow, until the owner chooses automatic use (Q-31).

#### How the probe corrects the model
Corrections happen once a day, at the reference hour, and after each settled event. Two kinds:

- **Reset to full.**
  - When: the zone's settled reading is at or above `full_pct` − `wet_band` (default 1 point), and the model says drier than `reset_mm` (default 2 mm).
  - What: the model's deficit is set to 0.
  - This is the strongest evidence a probe gives and needs only `full_pct`. It fixes missed rain, a rain gauge under a tree, and the model's slow drift.
- **Nudge.** Otherwise, when the zone's probes agree and are calibrated:
  - `correction = clamp(confidence × gain × (probe_mm − model_mm), ±max_nudge_mm)`
    - `gain` default 0.3, so a lasting difference closes over a few days instead of at once;
    - `max_nudge_mm` default 2 mm a day.
  - Applied to the model's deficit, within its clamps.

**Confidence (0–1)** is the product of:
- **calibration:** 0 until `full_pct` is known; then up to 1 as `mm_per_point` gathers events;
- **agreement:** 1 when the zone's fresh probes are within 3 mm of each other, falling to 0 at 10 mm;
- **freshness:** 1 up to half the age limit, falling to 0 at the limit.

**When probe and model disagree for long.** If the difference stays over 8 mm for 3 reference hours in a row while nudging, something is off: a probe in a wet or dry spot, a bad setting, a leak, a sensor out of the ground. The nudges stop, an alert names the zone and both values, and the model alone decides until the readings come back within 4 mm, or the owner recalibrates. A probe is not followed blindly into a wrong answer.

**A probe never waters a zone by itself.** Due marks, dose band, money, tank and caps all apply to the corrected deficit as to any other. A reading never forces a night.

#### Several probes, placement, noise
- **Each probe gets its own calibration**, then its own mm. The zone value is the **median** of the usable probes' mm (with two, their mean).
- **Placement bias.** Each probe's long-run offset from the zone median is learned and shown. A probe that stays more than 5 mm from the others is flagged "in an unusual spot" and left out of the median while flagged, but still shown. With one probe nothing can be compared: the zone's confidence is capped at 0.7.
- **Noise.** The value used at the reference hour is the median of the probe's readings over the hour before it. A jump of more than 10 points between two readings with no rain or watering is ignored.
- **Stuck.** A reading unchanged for 24 h while the model moved more than 3 mm, or exactly 0 or 100, marks the probe stuck. It is left out until it changes.
- **Battery and signal.** When the probe's integration exposes a low-battery or signal entity, set it on the probe and a low battery drops the probe. Without one, staleness catches a flat probe.
- **Age.** A reading is fresh while younger than `max_age_min` (default 180), from the entity's last report.
- **Too few probes** (fewer than `min_probes`, default 1): the zone has no usable evidence.

#### Dropout and fallback
- With no usable evidence, the zone runs on the model alone. Corrections already made stay: they are in the model's deficit.
- Nothing jumps when the probes come back. The first reset or nudge happens at the next reference hour or settled event, within the usual limits.
- After 24 h without usable evidence, the alert sensor names the zone.
- An `external` zone without a fresh value falls back to the model the same way.

#### Where it shows
- **Deficit sensor** (`sensor.sprink_o_matic_zone_deficit_<zone>`): the state is the deficit in use. New attributes:
  - `mode`;
  - `model_mm`: the model before today's correction;
  - `probe_mm`: the zone's evidence;
  - `correction_mm` and `correction_why`: `reset`, `nudge`, `none`, or why not;
  - `confidence`;
  - `last_correction`.
- **Probe calibration** (one diagnostic sensor per zone with probes): learned `full_pct`, `mm_per_point` and their event counts, the suggested `kc` and `rain_factor`, and each probe's offset, flags and age.
- **Trace:** a new `dryness` step per zone, before `deficit`. It gives the mode, each probe (reading, age, mm, used or why not), the combined value, the model value, the confidence, and the correction made today and why. A `calibration` step logs each settled event and what it taught.
- **Plan:** uses the deficit in use; the plan's trace shows the model and probe values side by side.
- **Messages:**
  - `alert.probes_lost`: no usable probes for 24 h;
  - `alert.probe_disagrees`: model and probe apart for 3 days, nudges stopped;
  - `log.probe_reset`: reset to full;
  - `log.calibration_learned`: a learned value updated.

#### Effects elsewhere
- **Dose, due mark, money, tank:** unchanged; they read the deficit in use.
- **"Rain totals unknown" (F-008):** still applies in `model`, `gate` and `enhance`, because the model needs rain. Skipped for `external`.
- **The dry-spell count (F-066):** reads the deficit in use.
- **Dry run:** real probes see real soil and real rain, so resets and nudges work as in a live night. Dry-run waterings are on paper: they are never calibration events, and the probe will show the zone still dry afterwards, which is the truth.
- **Simulator (F-217):** probes can be replayed only from their recorded history: hourly statistics from the recorder, which need a state class on the probe entity. A replay starts from the calibration stored at the replay's start and uses hourly means instead of the hour's median. Without history, the simulator runs the model alone and says so.

#### Settings (proposed)

```yaml
zones:
  - key: lawn
    dryness:
      mode: enhance            # model (default) | gate | enhance | external
      probes:                  # gate and enhance: one or more soil moisture sensors
        - sensor: sensor.lawn_moisture_1
          battery: binary_sensor.lawn_moisture_1_battery   # optional
          full_pct: 42         # optional starting value; learned from soakings
      root_depth_mm: 150       # starting mm_per_point = root_depth_mm / 100
      refill_pct: 30           # optional, a check on due_mm
      external: sensor.lawn_balance      # external only
      sign: dry_positive       # external: dry_positive | dry_negative
      scale: 1                 # external: unit factor
      max_age_min: 180
      min_probes: 1
      learn: suggest           # suggest (default) | apply  (for kc and rain_factor)
```

Advanced values with defaults (not shown in the form): `settle_h` 12, the reference hour (the hour before the start), `wet_band` 1, `reset_mm` 2, `gain` 0.3, `max_nudge_mm` 2. `wet_mark` (F-006) stays, and is the gate's mark in `gate` mode. In `enhance` mode "still wet" is `full_pct` − `wet_band`, unless `wet_mark` is set.

#### Phasing
Each phase is usable alone:

0. **Observe only.**
   - Read the probes, convert them with the starting calibration, and show `probe_mm` next to `model_mm`, with the settled events logged.
   - No corrections, no learning applied.
   - Run for some weeks through rain and waterings. Use what it records to confirm or replace the proposed numbers above before phase 1 corrects anything.
1. **Evidence and resets.**
   - The pipeline, several probes, the checks, fallback, reset to full, `external`, the gate.
   - The trace, the attributes, the alerts.
2. **Calibration and nudges.**
   - Settled events, learned `full_pct` and `mm_per_point`, per-probe offsets, confidence, nudges, the disagreement stop.
3. **Model tuning.**
   - Suggested `kc` and `rain_factor`, the "Apply suggestions" action, the calibration sensor's suggestions.

#### Size (estimate)
- **Code:** about 520 lines.
  - Phase 1 (~220):
    - settings and checks (~50);
    - a pure `core/dryness.py`: reading, checking, combining, resets, fallback (~90);
    - HA reads of probe states with their ages (~35);
    - the planner, trace and sensor attributes (~45).
  - Phase 2 (~190):
    - a pure `core/calibrate.py`: events, settling, learning, offsets, confidence (~120);
    - nudges and the disagreement stop (~30);
    - storing calibration in `State`, with a store version bump (~40).
  - Phase 3 (~110):
    - `rain_factor` in `balance.hour` (~10);
    - the `kc` and rain suggestions (~40);
    - the calibration sensor (~30);
    - the apply action (~30).
- **Messages:** four new ones, in three tables.
- **Tests:** about 45 (~700 lines).
  - Conversion, both external sign conventions.
  - Median and outliers, stuck, spikes, stale probes, battery.
  - Fallback and recovery without a jump.
  - Reset to full: yes and no.
  - Nudge bounds and confidence.
  - The disagreement stop and its release.
  - Settled-event detection, including a second event before settling.
  - Learning `full_pct` and `mm_per_point` from synthetic curves.
  - `kc` from a dry-down; `rain_factor` from rain.
  - Learned values only suggested by default.
  - The dry run never learning from paper waterings.
  - The plan and the trace with probes.
  - The calibration store's migration.
  - An HA-side test with two probes and an external sensor.
- **Decisions:** DESIGN.md D-26 (decided), Q-27–Q-39 (open).
### F-222 The site defaults to Home Assistant's home location (proposed)
- **Want:** I want the garden's location filled in from Home Assistant's own home location when I leave it empty.
- **Today (2026.12.0):**
  - `site.latitude` and `site.longitude` are required in the settings, with no default. `site.elevation_m` defaults to 0, not to Home Assistant's elevation.
  - The time zone already comes from Home Assistant (`hass.config.time_zone`).
  - Sunrise for the window already comes from Home Assistant's home location (`runtime.window`, `get_astral_event_date`), not from `site`.
  - So one install can use two locations, the site's for evaporation and Home Assistant's for sunrise, and nothing warns when they differ.
- **Rules:**
  - When `site` (or any of its values) is left out, then it is taken from Home Assistant's home location: latitude, longitude and elevation.
  - When `site` is given, then it is used for evaporation, as today.
  - When a given `site` is more than about 10 km from Home Assistant's home location, then the settings step says so, without refusing (sunrise still comes from Home Assistant).
  - When Home Assistant's elevation is unset (0) and there is no pressure sensor, then nothing changes: pressure from 0 m, as today.
  - The options flow shows the values in use, and where they came from.
  - The manual's example leaves `site` out.
- **Settings:** `site` becomes optional; each of `latitude`, `longitude` and `elevation_m` defaults to Home Assistant's.
- **Shows in:** the trace's `balance` step gives the site used and its source; the options form shows it.
- **Size (estimate):** about 30 lines; 5 tests (empty site, partial site, given site, the distance warning, the dump showing the source).
- **Owner's decision:** Q-40 (keep `site` as an override, or always use Home Assistant's location).

### F-223 Every input says whether it is needed, and what happens without it (proposed)
- **Want:** I want each input field to say whether it is required, and, if it is optional, what Sprink-O-Matic does without it.
- **Today (2026.12.0):**
  - The Inputs step marks five fields required (temperature, humidity, wind, gust, solar) and every zone's valve. Every other field is optional, with no help text: the form shows only the field names.
  - Two optional fields are needed in practice:
    - Without a rain sensor (daily total or rate), every hour is "rain unknown": the alert turns on and every zone is skipped "rain unknown", every night.
    - Without the controller's run limit, a night waits "controller limit unknown" until the window closes, and never waters.
  - Only the manual says this (setup step 2, troubleshooting).
- **Rules:**
  - When the form shows an input, then the field's help text says what it is for, and for an optional field what happens without it (the "If not provided" column of F-224's table).
  - When neither rain field is set, then the Inputs step refuses with "set a daily rain total or a rain rate".
  - When the run limit is not set, then the Inputs step refuses, unless a fixed run limit is set instead (Q-42).
  - When an input is saved, then its entity must exist, and a sensor read through the recorder (temperature, humidity, wind, solar, pressure, rain) must have a state class, or the step warns "this sensor keeps no hourly statistics; the balance can't read it".
- **Shows in:** the Inputs and Zone steps' help texts (`data_description` in `strings.json` and the translations).
- **Size (estimate):** about 40 lines and three translated help-text tables; 8 tests (each refusal and warning, the help texts present in every language).
- **Owner's decisions:** Q-41, Q-42.

### F-224 Clear, safe fallbacks when an input is missing, unavailable or stale (proposed)
- **Want:** I want each input to have one clear fallback for when it isn't set, is unavailable or has stopped reporting, and to be told when a fallback is in use.
- **Today (2026.12.0),** read from `config_flow.py`, `const.py`, `inputs.py`, `runtime.py`, `core/state.py`, `core/night.py` and `core/planner.py`. Nothing checks an input's age except "Last run" (within 2 minutes of the own count). A cell in **bold** is silent or surprising.

| Input | Required? | If not provided | If unavailable or unknown | Where you are told |
|---|---|---|---|---|
| Temperature, humidity, wind (hourly) | yes | (can't save) | The hour's ET0 comes from the month's normal (`budget.et0_normal`). | The alert after more than 6 such hours in 24 (`alert.station_gaps`); `filled_hours` on the summary sensor. |
| Solar radiation (hourly) | yes | (can't save) | **The hour counts as dark (0 W/m²): evaporation too low, with no gap counted.** | **Nowhere.** |
| Any hourly sensor without a state class | n/a | n/a | **No statistics, so every hour is missing (normal ET0, or rain unknown).** | The alerts above, which don't name the cause. |
| Pressure | no | Worked out from `site.elevation_m` (default 0, **not Home Assistant's elevation**). | The same. | Nowhere (minor). |
| Rain today / rain rate | no, but **needed** | **Every hour is a rain gap: no automatic watering at all.** | The hour is a rain gap; more than 2 in 24 h: no automatic watering. | `alert.rain_unknown`; trace `rain_known`; zone verdict "rain unknown". |
| Wind (night wait) | yes | (can't save) | Counts as windy: the night waits. | Trace `wind` wait. **If it lasts, the night ends "window closed".** |
| Gust | yes | (can't save) | Counts as windy: the night waits. | The same. |
| Raining now | no | No rain wait. | Unknown is not a wait. | Trace `rain` wait. |
| Weather forecast | no | No forecast hold. | **A failed forecast call is treated as "no forecast".** | Trace `rain_forecast`: "no forecast". |
| Controller online | no | Always online. | **Unknown or unavailable counts as online.** | Nowhere. |
| A valve didn't close | no | Never stuck. | **Unknown counts as not stuck.** | Nowhere. |
| Daily limits reached | no | Never reached. | **Unknown counts as not reached.** | Nowhere. |
| Controller's run limit | no, but **needed** | **The night waits "controller limit unknown" until the window closes.** | The same. | Trace `no_limit` wait; the night's stop "window closed". **No alert.** |
| Pause / wait while on | no | No pause or wait. | Unknown counts as off. | Trace `pause` / `hold`. |
| Zone valve | yes | (can't save) | Unknown counts as closed (not "someone else watering"); a run is booked only on a change from on. | Nowhere. |
| Zone last run (minutes) | no | The own count of minutes. | The own count. | Nowhere (harmless). |
| Zone soil moisture | no | The soil check passes. | The soil check passes. | Trace `soil`: "no soil reading". (F-221 proposes several probes per zone, with age limits and fallback.) |

- **Rules (proposed):**
  - Each input has one fallback, written in the table the form's help text uses (F-223). The cases in bold change as follows:
    - A missing solar figure fills the hour from the month's normal, like a missing temperature, and counts in `filled_hours`.
    - "Controller online" unavailable for 5 minutes counts as **offline**: the night stops (Q-43).
    - "A valve didn't close" and "Daily limits reached" unavailable for 5 minutes stop the night, like "on" (Q-43).
    - A zone valve unavailable during a night stops the night with a new reason "the valve can't be read".
    - A forecast call that fails is "forecast unavailable" in the trace, not "no forecast".
  - **Stale.** When an input's last report (`last_reported`) is older than its age limit, then it counts as unavailable. Proposed limits, to be validated: wind and gust 15 min; raining now 60 min; controller entities 15 min; soil 180 min, as in F-221 (Q-44). Hourly inputs are already covered by the recorder's statistics.
  - **Told.** When a fallback is in use, then the trace says which input and which fallback. When it lasts longer than its alert time, then the alert sensor names it:
    - rain or the run limit unknown at the window's start;
    - the controller unreadable;
    - more than 6 hours of station gaps, now naming the sensor.
  - **Repairs.** When a configured entity no longer exists, or a statistics sensor has no state class, then a Home Assistant repair issue names it (Q-45).
- **Shows in:** new trace inputs `fallback`; `alert.*` keys for each; repair issues `missing_entity` and `no_statistics`.
- **Size (estimate):** about 120 lines; 18 tests (one per changed fallback, the age limits, each alert, the repairs).
- **Owner's decisions:** Q-43, Q-44, Q-45.

### F-225 Every setting can be changed after adding the integration (proposed)
- **Want:** I want to change, add and remove any setting or input after the integration is set up, without deleting and re-adding it.
- **Today (2026.12.0):**
  - **Configure** (the options flow) opens the same three steps, prefilled with every setting, those left at their defaults included. Saving reloads the integration. So every setting can already be edited after creation.
  - Only the prefill file (`/config/sprink_o_matic/defaults.json`) is read at creation alone.
  - The mode and budget care are select entities, not settings.
  - **An optional input, once set, can't be removed.** The options form prefills each input as the field's default. Home Assistant puts a cleared field's default back, so clearing it and saving keeps the old entity.
  - **A zone's `key` can be changed in the settings, which makes a new zone.** The old key's deficit, water and memory stay stored under it, unused, and the new zone starts at 0, without a word.
- **Rules:**
  - When an optional input is cleared and saved, then it is removed (prefill as a suggested value, not a default).
  - When the settings rename a zone key, then the step asks whether it is the same zone with a new key (keep its deficit, water and memory) or a new zone.
  - When a zone is removed, then its stored state is dropped after saving, and its entities are removed (as today for the zone's inputs).
- **Size (estimate):** about 50 lines; 6 tests (clear an optional input, rename a key both ways, remove a zone, add a zone).
- **Owner's decision:** none; this fixes behaviour nobody chose.

### F-226 Every setting has a form field (proposed)
- **Want:** I want to set everything through normal form fields, not by writing YAML.
- **Today (2026.12.0):** the settings are one YAML object (`ObjectSelector`); only the inputs are form fields. A typo is caught only as "unknown settings", and a time typed without quotes fails (X-13).
- **Rules:**
  - When Configure opens, then a menu shows the groups:
    - site;
    - tariff;
    - zones (add, edit, remove, reorder);
    - budget;
    - tank;
    - waits;
    - window;
    - inputs.
  - Each group is a form of typed fields: numbers with units and ranges, times as time fields, months as a multi-select, the tariff steps as rows.
  - When a field is saved, then it is checked at once and the reason shown under the field. The checks include those X-13 lists as missing today: `reading_day` 1–28, a tariff whose last block is `inf`, unique zone keys, the window resolving.
  - When I want to paste or copy all settings, then an "Advanced: edit as YAML" step keeps today's editor, with the same checks.
  - The prefill file stays, for first setup.
- **Size (estimate):** the largest of these: about 350 lines (one schema per group, the zone list, the tariff rows, the checks) and translated labels and help texts for about 60 fields in three languages; 25 tests (each group's round trip, each check, YAML and forms agreeing).
- **Owner's decision:** Q-46 (menu per group with YAML as an advanced step, or forms only).
