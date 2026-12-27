# Sprink-O-Matic features: Modes, reporting and code rules

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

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
  - No valve moves and nothing is sent. Only the weekly reminder of the warnings not dismissed is (D-62).
  - **No memory between nights (decided, D-60, Q-9):** "B, its basically a one night simulator ish". Its waterings don't set "watered last night", so on paper a zone may water night after night where Live would rest it (F-005). Questions over several nights are the simulator's (F-217).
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
- **Status:** Shipped 2026.12.2. Live is offered (`AVAILABLE_MODES` = Off, Dry run, Live) and drives the valves through the actuator (F-210); only an administrator, or an automation, selects it (D-47). An install keeps its own mode through an update.
- **Settings:** mode select
- **Shows in:** message `night.open`
- **Tests:** `core/test_night.py::test_real_night_waits_for_the_valve`, `core/test_live.py`, `ha/test_e2e_live.py`, `ha/test_e2e_live_gate.py`, `ha/test_e2e_live_invariant.py`, `ha/test_permissions.py`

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
  - When a night is over, then every reason, stop and wait of it is told in the past, in the sensor, the logbook, the panel, the banner and a day's mark (D-75). An alert and its message are said as the night stops, so they speak of tonight.
- **Status:** Shipped 0.3.0; told in the past (D-75): not in 2026.12.7 yet
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_last_night` (attributes `night`, `dry_run`, `estimated`, `stopped`, `waits_min`, `zones`, `trace`)
- **Tests:**
  - `core/test_report.py::test_last_night`, `::test_last_night_dry_run_stopped_and_estimated`, `::test_what_a_finished_night_did_for_a_zone_is_what_it_gave`
  - `test_words.py`: every reason, in every language, of a night that is over
  - `core/test_night.py::test_the_summary_keeps_each_pass_and_a_row_per_zone`
  - `core/test_planner.py::test_each_verdict_says_what_held_the_zone_back`

### F-092 Debug trace
- **Want:** I want every reason behind a decision, raw, including the checks that didn't decide.
- **Rules:**
  - Every decision lists all its checks in order, each with its outcome in words.
  - The check that decided is marked. The ones after it say what they *would* have done.
  - The trace opens with the objectives, tonight's limit (F-200), the split (F-201), the weather, the inputs on their fallback, the window and the zones' order.
  - It then follows the night: each wait when it starts, each pass, each stop.
  - The night's part keeps at most 25 steps, plus the end.
  - The trace is never written to the recorder, and only the newest night keeps one.
- **Status:** Shipped 0.5.0
- **Settings:** none
- **Shows in:** attribute `trace` on the summary and last-night sensors (`inputs`, `zones`, `run`, `rules`)
- **Tests:**
  - `core/test_planner.py::test_every_check_is_shown_and_the_deciding_one_marked`, `::test_the_deciding_check_names_its_verdict_and_later_stops_are_would`, `::test_an_unknown_deficit_still_says_why_for_each_check`, `::test_the_night_opens_with_objectives_the_limit_and_the_split`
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
- **Tests:**
  - `core/test_report.py::test_translations_match_the_english_table`, `::test_every_message_key_used_exists`, `::test_join_and_fallback`
  - `ha/test_e2e_risks.py::test_the_nights_lines_are_in_spanish_when_home_assistant_is`

### F-094 Alerts
- **Want:** I want one alert when something needs me: a night stopped, a controller in trouble, missing data.
- **Rules:**
  - One alert at a time, the first that applies in this order; its text names what is wrong:
    1. a valve of ours is still on after 2 minutes of asking it to close (Live);
    2. the controller stopped the night, or there is no sunrise or sunset to set the window by;
    3. the controller closed a run early (F-204);
    4. a night reached the absolute maximum (F-200);
    5. rain is unknown (F-008);
    6. the station is missing hours (F-003);
    7. no usable soil probe for a day, then a probe far from the balance (F-221);
    8. the controller's own run limit may cut a pass short (F-030).
  - Else it is off.
- **Status:** Shipped ≤ 0.3.0 (rain unknown, station gaps); the controller, its limit, the window and the probes 2026.12.1; the valves in Live 2026.12.2; a run closed early and the absolute maximum 2026.12.3
- **Settings:** none
- **Shows in:** `binary_sensor.sprink_o_matic_alert` (attribute `text`)
- **Tests:** `core/test_alerts.py`; `ha/test_integration.py::test_entities_land_off_with_english_ids`, `::test_station_hours_move_the_deficit`; `ha/test_fallbacks.py`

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
  - For the whole system: this month's cost, the 12-month cost, money left, the tank (only with one, F-227), the extra cost of forced waterings (F-233), and when the window opens and closes (F-220).
- **Status:** Shipped ≤ 0.3.0; the window's times 2026.12.1; the extra cost 2026.12.3
- **Settings:** none
- **Shows in:** `sensor.sprink_o_matic_zone_deficit_<zone>`, `_zone_water_<zone>`, `_month_cost`, `_year_cost`, `_budget_left`, `_tank`, `_extra_cost`, `_window_start`, `_window_end`
- **Tests:**
  - `ha/test_integration.py::test_entities_land_off_with_english_ids`
  - `ha/test_e2e_risks.py::test_a_run_of_theirs_lowers_the_deficit_and_the_tank_and_costs_nothing`

### F-097 Entity ids and names
- **Want:** I want entity ids that never change with the language, and names in my language.
- **Rules:**
  - Ids are English: `<domain>.sprink_o_matic_<key>[_<zone>]`. `<zone>` comes from the zone's name when it is first added (F-225).
  - Names come from translations (en, es, es-419).
  - All entities sit on one service device.
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none (`const.EXPLICIT_ENTITY_IDS`)
- **Shows in:** all entities
- **Tests:** `ha/test_integration.py::test_entities_land_off_with_english_ids`, `test_source_rules.py::test_every_entity_key_has_a_translation`

### F-098 Diagnostics
- **Want:** I want a dump of the settings and state when something looks wrong.
- **Rules:**
  - When diagnostics are downloaded, then they hold the options, the whole stored state and the last simulation's summary (F-217).
- **Status:** Shipped ≤ 0.3.0
- **Settings:** none
- **Shows in:** HA's "Download diagnostics"
- **Tests:** not covered

### F-099 Setup and options in the UI
- **Want:** I want to set it up and change any setting from HA's UI, with my own values kept outside the code.
- **Rules:**
  - Setup is a form per group (site, tariff, budget, tank, waits, window), then the zones, each with its entities, then the global entities; or the settings pasted as one YAML object (F-226). Before 2026.12.1, only the YAML object.
  - Configure is a menu of the same forms (F-225, F-226).
  - When `/config/sprink_o_matic/defaults.json` exists, then both flows start from it.
  - Bad settings are refused with the reason. Since 2026.12.1 also the reading day, the window over the coming year, the tariff's last block and the doses' order (`fields.check`; DESIGN.md X-13).
  - The options flow shows every setting, defaults included.
  - An entry saved before a new setting existed gets that setting's default.
  - Only one entry is allowed.
- **Status:** Shipped ≤ 0.3.0; all defaults shown 0.5.0; forms 2026.12.1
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
- **Tests:** `test_source_rules.py`
