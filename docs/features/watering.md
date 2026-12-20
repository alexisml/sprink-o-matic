# Sprink-O-Matic features: When to water and how much

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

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
  - **Released in 2026.12.1 (F-220's daylight-saving rule, D-40):** the window's start and the new day (00:00:10) are scheduled by instant (`core/clock.py`). On the day clocks go forward, a start the clock skips moves forward by the change (00:05 on a 00:00 → 01:00 day opens at 01:05); before, that day had no night and no new day. On the day clocks go back, a start in the repeated hour comes once.
  - **Released in 2026.12.1:** a night is its date: a second start for the night already begun changes nothing (`state.begin_night`). Before, the window's start in the repeated hour fired twice and the second reset what was owed, so a zone got its water twice. The next date's start is a new night; a restart inside the window doesn't start one (nothing but the window's start begins a night).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `window.start` 00:05; `window.latest_end` 07:00; `window.before_sunrise_min` 15
- **Shows in:** trace `window`, `end`; messages `stop.no_time`, `stop.window_closed`
- **Tests (daylight saving):** `core/test_clock.py`, `core/test_state.py::test_a_second_start_of_the_same_night_is_ignored`, `core/test_sim.py::test_a_skipped_midnight_moves_the_window_forward_by_the_change`, `::test_a_window_start_in_the_repeated_hour_opens_once`, `ha/test_clock.py`
- **Tests:**
  - `core/test_night.py::test_doesnt_fit_before_sunrise`
  - `::test_window_end_shortens_the_last_watering`
  - `::test_window_closes_with_water_still_owed`
  - `::test_windy_all_night_ends_with_the_reason`
  - `ha/test_e2e_risks.py::test_the_window_ends_before_home_assistants_sunrise`

### F-002 Soil-water balance (the deficit)
- **Want:** I want to know how dry each zone is, from my own weather station.
- **Rules:**
  - Every hour, the evaporation of the past hour, scaled for the zone's plants, makes the zone drier.
  - Rain makes it wetter, and so does watering (F-024). Rain comes from a rain sensor; a weather service's forecast in its place, when there is no gauge, is decided (D-42, F-223).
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
  - When an hour has no temperature, humidity or wind, then it uses the month's normal evaporation. Released in 2026.12.1: no solar figure too (F-224); before, the hour counted as dark.
  - When an hour has no rain figure, then it counts as no rain and is marked as a gap.
  - When more than 6 of the last 24 hours used the normal, then an alert says the station is missing data.
  - When hours were missed (a restart), then they are caught up from the recorder, at most 30 days back. Older ones use the normal.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** `budget.et0_normal` (12 values, no default)
- **Shows in:** `binary_sensor.sprink_o_matic_alert` (text `alert.station_gaps`); deficit attribute `filled_hours`
- **Tests:**
  - `core/test_state.py::test_gaps_fill_and_flag`, `::test_a_missing_solar_reading_fills_the_hour_from_the_normal`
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
- **Want:** I want no zone watered two nights in a row, and to choose how many nights it rests.
- **Today (2026.12.0):**
  - The rule is **per zone**, not per night: when a zone got at least its minimum dose yesterday (real runs added up over the day), then that zone is skipped tonight. Other zones may still water tonight.
  - There is no setting of its own: the threshold is the zone's `dose_min_mm`, and the one night of rest is fixed in the code.
  - A short test run doesn't count.
  - Dry-run waterings don't count, so on paper a zone may "water" night after night. **Kept so (D-60, Q-9):** the dry run keeps no memory between nights; questions over several nights are the simulator's (F-217).
  - Pacing (F-064) has the same rule built in a second time: it never asks for more than one watering every other night.
- **Decided (D-37): a setting.** "yes, setting, default as today". **Decided (D-44):** "yes, general number plus per-zone override".
- **Rules (proposed):**
  - **Rest nights:** after a night on which a zone got at least its minimum dose, that zone rests this many nights before it may water again.
  - The default 1 is today's behaviour: water, skip one night, water. 2 would be water, skip two, water. 0 turns the rule off: a zone due every night may water every night.
  - Each zone still rests on its own count, as today; "watered" keeps meaning at least `dose_min_mm` over the watering night (Q-18). **Decided (D-44):** one general number with an optional per-zone override; a zone left empty follows the general number.
  - Pacing's "at most one every other night" and the even night's count (F-200) follow it: at most one watering every rest nights + 1.
  - F-207 still applies on top: a zone cut short by the nightly limit or a shortage may water the next night whatever the setting. With 0 it has nothing to do.
- **Status:** Shipped ≤ 0.3.0 (one night, fixed); the setting is decided (D-37, D-44) and released in 2026.12.1. `waits.rest_nights` (0–14, default 1) and per zone `rest_nights` (empty: the general one), resolved by `Settings.zone_setting`, the one override mechanism (D-50). A zone resting past last night shows `resting`. Pacing asks at most one watering every rest nights + 1. F-207 isn't built, so a zone cut short has no exception yet. Tests: `core/test_planner.py::test_rest_nights`, `::test_a_zone_overrides_the_rest_nights`; `core/test_budget.py::test_pacing_asks_at_most_one_watering_per_rest_cycle`; `ha/test_e2e.py::test_rest_nights_general_and_per_zone`; in the simulator, `core/test_sim_report.py::test_rest_nights_by_zone_flow_through_the_replay_and_its_counts`.
- **Settings:** per zone `dose_min_mm` 5 (the threshold); decided: a general number, default 1, 0 = off, with an optional per-zone override (D-37, D-44); proposed names `waits.rest_nights` and per zone `rest_nights`
- **Shows in:** trace `last_night` (proposed: with `rest_nights` and the last watered night); message `why.watered_last_night`
- **Tests:**
  - `core/test_planner.py::test_never_two_nights_running`
  - `core/test_state.py::test_a_watering_counts_once_the_day_adds_up_to_a_minimum_dose`
  - proposed: `core/test_planner.py::test_rest_nights_2_skips_two_nights`, `::test_rest_nights_0_lets_a_zone_water_every_night`, `::test_pacing_asks_at_most_one_watering_per_rest_cycle`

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
- **Decided (D-42), released in 2026.12.1:** with the forecast as the rain source (F-223), an hour whose forecast couldn't be read is a gap, counted the same way. Hours before the forecast record began aren't counted (Q-93, accepted as built, D-60).
- **With soil probes (decided, D-60, Q-90; not built):** when a zone has usable probes, missing rain figures never block its automatic watering, at any trust above 0 (F-221). The missed hours count as no rain in the balance's part, so the error is at most (1 − trust) × the rain missed. The trace says when this applies.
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
- **Status:** Shipped ≤ 0.3.0, default off (0%). Design E's brief says not to use it for picking splits (DESIGN.md D-17). **Removal decided (D-60, Q-10):** "i believe it overcomplicates the math, so remove". `overspray_to` and `overspray_pct` go. **Removed, not released:** the settings and the credit code are gone; stored settings that still have them are refused like any unknown key (no migration, D-59). A watering credits only its own zone.
- **Settings:** per zone `overspray_to` none, `overspray_pct` 0 (removed, not released)
- **Shows in:** deficit sensors
- **Tests:** `core/test_balance_tariff.py::test_a_watering_credits_only_its_own_zone`, `::test_the_overspray_settings_are_refused_like_any_unknown_key`, `::test_credit_cannot_pass_surplus`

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
  - `ha/test_e2e_risks.py::test_a_real_run_lowers_the_deficit_and_shows_in_money_water_and_tank`
  - `ha/test_e2e_risks.py::test_live_a_night_opens_waters_and_closes_through_the_valves`
