# Sprink-O-Matic architecture

As built on `main`. What isn't in the latest release says **not in 2026.12.11 yet**. Feature ids (`F-nnn`) refer to [FEATURES.md](FEATURES.md); the reasons behind each choice are in [DESIGN.md](DESIGN.md).

## In one paragraph

A Home Assistant custom integration that decides, once a night, whether and how much to water each zone. It then runs that night minute by minute: in Dry run on paper, in Live through the valves.

All rules live in a **pure core** (`core/`, plain Python, no Home Assistant, no I/O) that is tested on its own. A **thin HA layer** reads entities and the recorder, calls the core, stores its state and shows it as entities. Two files are the only ways out to the world: `actuator.py` (valves) and `notifier.py` (messages). Both are shut unless the mode is Live, with two exceptions: closing a valve of ours passes in every mode, and the weekly reminder (D-62) in every mode but Off.

## Components

```mermaid
flowchart LR
  subgraph HA["Home Assistant"]
    REC[(Recorder<br/>hourly statistics)]
    ENT[Entities read:<br/>station, forecast,<br/>valves, controller,<br/>pause/hold, soil]
    STORE[(.storage/<br/>sprink_o_matic.&lt,entry&gt,)]
    UI[Entities shown:<br/>sensors, selects,<br/>switches, buttons]
    LOG[Logbook / log]
  end
  subgraph LAYER["HA layer (custom_components/sprink_o_matic)"]
    RT[runtime.py<br/>timers, state, saves]
    IN[inputs.py<br/>snapshot + forecast]
    PLAT[sensor / select / switch /<br/>button / binary_sensor .py]
    CF[config_flow.py]
    SE[settings_edit.py]
    ACT[actuator.py<br/>valves: shut unless Live]
    NOT[notifier.py<br/>messages: shut unless Live]
  end
  subgraph CORE["core/ (pure)"]
    ST[state.py]
    PL[planner.py]
    NI[night.py]
    BU[budget.py / tariff.py]
    BA[balance.py / et0.py]
    TA[tank.py / water.py]
    RE[report.py / messages.py]
    TR[trace.py]
    CO[codec.py / stored.py / model.py]
  end
  REC --> RT
  ENT --> IN --> RT
  RT <--> ST
  ST --> PL & NI & BU & BA & TA
  PL & NI --> TR
  RT --> RE --> LOG
  RT --> PLAT --> UI
  RT <--> STORE
  RT --> ACT
  RT -.-> NOT
  CF --> SE --> RT
```

### Core modules: one job each

| Module | Its one job |
|---|---|
| `model.py` | The settings tree (`Settings`, `Zone`, `Budget`, `Night`, `Supply`, `TankSettings`, `Waits`, `Window`, …) and the enums `Mode`, `Care`. Plain data with generic defaults; anything house-specific has no default. |
| `fields.py` | Every setting as data: path, form group, kind, range, unit, required, whether a zone may override it (D-50). The Configure forms, their checks and dotted overrides come from it (F-226, D-45); `read` is the one rule for what a setting may be, whoever asks: `unusable` is what of it stops the setup, `usable` what of it no form can show; the site's default from Home Assistant's location (F-222). |
| `input_table.py` | Every input as data: entity domains, required or optional, how it is read (hourly statistic or current state), its age limit, its fallback. The form, the hourly statistics and the age checks come from it. |
| `codec.py` | Dataclasses to and from JSON by type hints, for both settings and stored state. Settings load strictly; state loads leniently (unknown old keys dropped, new fields defaulted). |
| `stored.py` | The state as it is saved: a way of stopping that an older release doesn't know is kept as the nearest one it does, with its own name beside it, so that going back never breaks the panel. Read back part by part (`PARTS`): one that can't be read starts over and is named (D-93). |
| `et0.py` | Hourly reference evapotranspiration (FAO-56 Penman-Monteith, ASCE coefficients by default). |
| `balance.py` | The per-zone deficit: hourly ET × kc − rain, clamped; credits for watering, to the watered zone alone (overspray removed, D-60). |
| `water.py` | A zone's flow (the median of its measured runs, bounded by its estimate; else the estimate), what a run is credited, the outliers, and the meters' warnings (F-214). |
| `meter.py` | A water meter's counter, fed by a running total or a flow, through resets, gaps and impossible readings; what a run used between two readings; which meter measures a zone, and which fills the tank (F-214). |
| `tank.py` | The tank, only with one (F-227): bookings, the house's draw, the reserve, the assumed float refill, refill cycles; its count from a level sensor, a fill flow sensor or a fixed rate. |
| `tariff.py` | The water bill: what irrigation adds, what more water would add (`added`, for plans, verdicts and bookings alike), and how much it can still afford. |
| `budget.py` | The ledger of runs, the billing month, ceilings, the one pool, pacing (care) and the "extreme" counter. |
| `limit.py` | Tonight's limit (F-200): the even night, the catch-up room, the absolute maximum. |
| `allot.py` | The split of a night between the zones (F-201, F-203, F-206): who joins, the water-filling, the minimum part, the rounding. |
| `force.py` | Forced waterings (F-233): what a press would water and cost, and the mark for tonight. |
| `dryness.py` | Soil probes (F-221): which readings count, which hours a probe learns from, what it still waits for, the blend with the balance. |
| `line.py` | The line a soil probe learns (D-98): kept as sums for each dry-down, the fit, how sure it is, a flat probe. |
| `events.py` | The events on the bus and what goes in the safety message (F-212). |
| `guard.py` | A valve of ours until it has closed (off for a minute): when to switch it off again, and when it stops being ours (F-052). |
| `coverage.py` | Whether the window and the tank can water an average day of the hottest month (D-61). |
| `need.py` | Budget versus need (F-228): the month replayed with money off, what is booked and what the money left will water, a normal year, the full and the good budget, what else keeps the need out of reach, and the statement. Runs in an executor. |
| `recap.py` | The month's summary (F-234): what is counted for it, when it is due, and what it says. |
| `uneven.py` | The advice on a zone's weight after uneven short nights (F-067). |
| `warn.py` | The warnings that hold now, the dismissed ones, and the weekly reminder's moment (D-62). |
| `units.py` | Units of the readings, converted to the core's. |
| `gone.py` | The month's money gone (F-230): checked at a window's start, at most twice a billing month; its event's data and words. |
| `planner.py` | Tonight's verdict per zone: every check evaluated in order, the first stop decides. Also the night-level trace inputs. |
| `night.py` | The night as a state machine: one `step` per minute returns a new state and actions (`Open`, `Close`, `Book`, `Log`, `Finished`). Also the per-minute readings' rules: which controller inputs say it can't be reached, the wind mean, a valve run's minutes. |
| `alerts.py` | The one alert, by priority, from the state, the settings and what is read now. |
| `failed.py` | A night that failed (F-236): which cause it is, its words, and when it is over. |
| `rain.py` | Where the rain that fell comes from (a gauge, or the forecast kept hour by hour), a gauge's hour, the forecast's hour, how much of a rain counts (`effective`), and the last rains and the one that falls now (`add`, `now`, D-95). |
| `hourly.py` | The station's hourly rows from the recorder's statistics: irradiance converted, the rain by its source. One builder for the runtime and the simulator. |
| `blocks.py` | Blocks of continuous watering (F-204): the night's zone order (Q-52, accepted as built, D-60) and `lay`, which cuts the zones' minutes into runs and blocks. The night and the planner both size with it. |
| `view.py` | The panel's data (D-45, D-57): the everyday view (the banner, tonight, zones, force irrigate, last night, the month's water and money, tank, alert), with each thing a person may press as an action that carries its label, its service call, what stands before it (nothing, a question, or a page of its own with the figures) and why it can't be pressed now; the debug view (whole traces, gaps, each input as read, the raw state without the runs or repeated traces) and the runs ledger, paged; `render` puts the words in. The page decides nothing. |
| `fine.py` | Every reason why tonight, or a zone, isn't fine (D-73), each with its tone (good, wait, bad, off), its sentence and the zones it is about, the worst first. The banner is green only when there is none. What a later release adds and isn't named here as fine counts as not fine. |
| `home.py` | What the panel's Home says at a glance (D-73): each zone's state as a tone with its words, the banner, a zone's last seven days, and the last rain and waterings (D-95), read from the nights, the runs and the rain that the state keeps. |
| `state.py` | Everything kept between restarts (`State`) and the pure steps that change it: hours, book, tank minute, new day, begin night, plan, simulate, and what a night's actions change (`apply_night`). |
| `sim.py` | The simulator (F-217): the same steps over many days, in Home Assistant's order of the day, on given weather; one result per day. Reached from Home Assistant through the simulate action (`simulate.py`). |
| `sim_report.py` | The simulator's rules around a run: the request and its limits, the hours it reads (`history_span`), that only a rain gauge can be replayed, its inputs from what the recorder gave. Then the run as a report (plain JSON): totals (nights by verdict, by stop, and what was assumed inside an hour), the live ledger's bookings in the same days beside it, gaps per day, notes, one row per day, with what its night did in Home's sentences (`home.dry`). `simulate.py` only fetches and maps. |
| `trace.py` | The decision trace: steps written by the code that decides, compacted for the sensors. |
| `clock.py` | When a daily wall-clock time comes on the days the clock jumps: a skipped time moves forward by the change, a repeated one comes once. The window's start and the new day are scheduled at these instants. A local time that is kept or counted from goes through `clock.local`, which fixes its offset, so that minutes are real ones across a change. The day's timings (the hourly balance's minute, the minute step's second, the new day's time) are defined here once, for the runtime and the simulator. |
| `report.py` / `messages.py` | Words: messages as keys + parameters, rendered from an English table or a language file. What a night that is over did is wrapped in `Past`, and the same sentences are then told in the past (D-75). |

### HA-layer files

| File | Its job |
|---|---|
| `__init__.py` | Set up and unload the entry; create the `Runtime`. The simulator's action at the integration's setup (so it exists before any entry loads), and what an update leaves behind removed (`GONE`, and the report older versions kept). |
| `runtime.py` | Owns the `State`. Runs the timers, calls the core, saves the state, fires the update signal and writes the logbook. Holds no rules of its own. |
| `inputs.py` | Reads entities by their input-table key, treating one past its age limit as unavailable, into the night's `Snapshot` (including a 10-minute wind mean and which set controller inputs say it can't be reached) and calls `weather.get_forecasts`. That is its only service call. |
| `history.py` | The recorder read of the station's hourly statistics (`values`), shared by the runtime and the simulator; the rows come from `core/hourly.py`. |
| `panel.py` | The panel: the sidebar page for every user, only when its built file (`panel/panel.js`, made by the release workflow) is there; the websocket commands `sprink_o_matic/subscribe` (the everyday view, pushed when its content changes, and through a reload, which leaves the page in the sidebar: Home Assistant throws an open page away when the panels change), `sprink_o_matic/words` (the page's own words) and `sprink_o_matic/force_figures` (Force full with an amount) for every user, `sprink_o_matic/debug` and `sprink_o_matic/ledger` (asked for, never pushed) for administrators; and `sprink_o_matic/dismiss` and `sprink_o_matic/restore` for the warnings, administrators too. Each answers in the asking user's language. |
| `panel_settings.py` | The commands of the panel's settings view (`frontend/src/settings.ts`; what each kind of value is typed in, `controls.ts`; Home Assistant's elements and their stand-ins, `ha.ts`, [UX.md](UX.md)): `sprink_o_matic/settings/get`, `/check`, `/preview` and `/save`, administrators only, reading included. A page is the rows of `core/fields.py` and `core/input_table.py`; what is refused and stored is `settings_edit.py`'s; the preview is the planner's. |
| `panel_simulator.py` | The commands of the panel's simulator page (`frontend/src/simulator.ts`, its charts drawn by `deficit.ts`, as Home's; administrators only): `sprink_o_matic/simulator` (D-80): the settings it can try, the billing months and days it can choose, and the code of today's settings (`made_with`), which tells a result made before a change. The runs are `simulate.py`'s. Since 2026.12.9. `simulator/apply` (D-82) makes a trial's changes the settings, with a save's rules, all at once. |
| `words.py` | The words in a language: the message tables and, for the panel, the translations' names and errors under their own path (for the settings view, Configure's labels, help, choices and errors too). |
| `actuator.py` | The only code that may move a valve (F-210): sets the zone's run-time number, switches its valve on and off. Opening is refused unless the mode is Live; closing a valve of ours passes in every mode. |
| `actions.py` | Registers the integration's actions: one that acts refuses a read-only user; one that only answers is for every user. The simulator's is for administrators (`simulate.py`). |
| `notifier.py` | The only code that may send: the safety message, in Live only (F-212), and the weekly reminder, in every mode but Off (D-62). |
| `config_flow.py` | Setup and options: a form per part made from `core/fields.py` and `core/input_table.py`, or the settings as one YAML object; prefilled from an optional defaults file if present. The forms' own fields refuse what can't be typed (a required input left empty, an entity of another kind); every check is `settings_edit.py`'s, which makes those again for what comes without a form, and Configure shows what it answers. Its Save asks what the panel's does (`Draft.asks`) and is refused when the entry was changed since it was opened (`Draft.stale`). |
| `settings_edit.py` | Editing the settings and the inputs: a `Draft`, a copy changed one part at a time, says what is refused (each problem by its setting's or input's path) and what is stored. Before it is stored, the runtime re-decides the rest of a night under way (`core/state.py` `replan`, D-68). The checks that need Home Assistant (its sun, states and actions) or both the settings and the inputs are here; the others are `core/fields.py`'s. Every way to edit the settings goes through it (D-45). |
| `sensor.py`, `select.py`, `switch.py`, `button.py`, `binary_sensor.py`, `entity.py` | The entities: one spec table each, English ids, translated names. |
| `simulate.py` | The simulator in Home Assistant (F-217): the admin-only `sprink_o_matic.simulate` action and websocket commands, a copy of the state and options, the run in the executor with a stop flag (unload, Home Assistant stopping, a 30-second deadline), the report answered and stored nowhere (D-78, since 2026.12.9). Imports neither the runtime nor the actuator nor the notifier (a test checks it). |
| `history.py` | The station's hourly statistics for the simulator, in as few recorder calls as the units allow, plus the gust's hourly maximum. Built as the runtime's hourly balance builds its rows (a test keeps them equal). |
| `diagnostics.py` | Options, state dump, and the summary of budget versus need. |
| `const.py` | Domain, version, offered modes, timings. |

## Data flow

```mermaid
flowchart TD
  S1[Station hours<br/>from the recorder] -->|hourly :12| H[state.hours<br/>ET0, rain → deficits]
  V[Valve closes<br/>any source] -->|+5 s| B[state.book<br/>ledger, tank, money,<br/>deficit, last watered]
  H --> D[(State)]
  B --> D
  D -->|hourly and on any choice| P[state.plan<br/>decide + simulate, calm]
  P --> SUM[summary sensor:<br/>Plan for tonight]
  D -->|window start| BN[state.begin_night<br/>planner.decide → night.begin]
  F[Forecast 48 h,<br/>soil, controller limit] --> BN & P
  BN --> N[(NightState)]
  N -->|every minute| STEP[night.step<br/>Snapshot → state + actions]
  SNAP[inputs.snapshot<br/>wind, gust, rain, tank,<br/>pause/hold, valves, faults] --> STEP
  STEP -->|Open/Close, Live only| ACT[actuator]
  STEP -->|Book, Dry run| B
  STEP -->|Log| LB[logbook]
  STEP -->|Finished| LN[last_night sensor,<br/>nights kept 30]
```

**Inputs → decision → actuator → report:**

1. **Inputs.** Station statistics (hourly mean or change from the recorder); the forecast (hourly, 48 h, probability-weighted); per-minute entity states (wind, gust, raining, valves, controller online / stuck / daily limit / per-run limit, pause and hold entities); soil readings.
2. **Decision** (00:05 by default). `planner.decide` gives one verdict per zone (water N litres, or why not), with its trace. `night.begin` turns the verdicts into litres owed.
3. **Night.** Every minute, `night.step` first checks the stops (faults, mode), then tends the running pass, drops leftovers under a minimum pass and checks the window. It then either waits (first reason wins) or opens the next pass.
4. **Actuator.** Dry run: an `Open` is only a log line, and the pass "ends" by the clock and is booked as `dry_run`. Live: the actuator opens the valve, and the run is booked when it reports closed, by the same path as any outside run; whose it is, is whose valve it is (`core/guard.py`).
5. **Report.** The logbook gets each verdict, pass and stop. When the night ends, a `Summary` becomes the last-night sensor (text, per-zone rows, waits, trace).

## State and storage

One `State` dataclass, saved as JSON through HA's `Store`. It is saved right away after a booking or a user choice, otherwise with a 10-second delay, and on unload. It holds:

| Part | Kept for |
|---|---|
| `mode`, `care`, `paused`, `skip` | The user's choices. |
| `deficits`, `last_hour`, `filled_hours`, `rain_gaps` | The balance and the last 24 h of data quality. |
| `runs` | The ledger: 400 days of runs (any source). |
| `closed`, `month_start` | The last 13 closed billing months. |
| `tank`, `dry_tank` | The tank's count, and the dry-run night's copy. |
| `learned` | Per zone: its last measured runs as L/min, which were outliers, the runs its meter was silent in, and the last change of flow (F-214). |
| `meters` | Each meter's counter and its month (F-214): saved every hour, after a run and at the new day. |
| `extreme`, `memory` | The dry-spell counter (and the day its spell began, for its suggestion, F-066); per zone the last night watered and the forecast holds. |
| `ours` | The valves switched on that haven't closed yet. |
| `gone` | This billing month's budget-gone notices (F-230): how many, and the money when the last went. |
| `night` | Tonight's `NightState`, including its trace. |
| `nights` | The last 30 `Summary`s; only the newest keeps its trace. |
| `plan` | The next night as simulated now (until it begins). |

Settings and the entity map live in the config entry's options, not in the state. A setting added in a new version is filled with its default when an old entry loads (`codec` with defaults; the options flow shows it).

## What runs when

```mermaid
gantt
  title A day and a night (default times)
  dateFormat HH:mm
  axisFormat %H:%M
  section Every hour
  Balance from the recorder at minute 12, then the plan :h1, 00:12, 1m
  section Every minute
  Tank refill step and night step while a night runs :m1, 00:00, 24h
  section Once a day
  New day - extreme counter and billing month :d1, 00:00, 1m
  Window start - decide and begin the night :d2, 00:05, 1m
  Night runs until done, stopped or window end :d3, 00:05, 330m
```

- **On any choice** (mode, care, a pause or skip switch): the state is saved and the plan is redone.
- **On a meter's report**, every minute, and as a valve opens or closes: the meter's counter is read (F-214).
- **On a valve closing** (any source): booked 5 seconds later, so the controller's "last run minutes" and the meter have updated.
- **While a night runs**, the plan is not refreshed. The night's own state is what shows.

## Entities

| Entity | What |
|---|---|
| `select.sprink_o_matic_mode` | Off / Dry run / Live |
| `select.sprink_o_matic_budget_care` | Conservative / Balanced / Flexible / No reserve / No limit (`strict`, `normal`, `relaxed`, `no_brakes`, `yolo`) |
| `switch.sprink_o_matic_zone_paused_<zone>` | Pause a zone |
| `switch.sprink_o_matic_zone_skip_tonight_<zone>` | Skip a zone tonight |
| `button.sprink_o_matic_cut` | End tonight |
| `button.sprink_o_matic_tank_full` | The tank is full now (only with a tank) |
| `button.sprink_o_matic_force_now`, `_force_tonight`, `_force_full_now`, `_force_full_tonight` | Force irrigate (F-233) |
| `sensor.sprink_o_matic_phase` | idle / waiting / watering / refilling / done, with `reason` |
| `sensor.sprink_o_matic_summary` | The plan (before the night) or tonight's verdicts; `soak_min`, `soak_factor`, `trace` |
| `sensor.sprink_o_matic_last_night` | Last night's text; per-zone rows, waits, `trace` |
| `sensor.sprink_o_matic_zone_deficit_<zone>` | mm short |
| `sensor.sprink_o_matic_zone_water_<zone>` | All-time litres |
| `sensor.sprink_o_matic_month_cost`, `_year_cost`, `_budget_left` | Money |
| `sensor.sprink_o_matic_extra_cost` | Forced waterings' cost past the month's money |
| `sensor.sprink_o_matic_budget_coverage`, `_budget_full`, `_budget_good` | Budget versus need (F-228) |
| `sensor.sprink_o_matic_window_start`, `_window_end` | When the window opens and closes |
| `sensor.sprink_o_matic_force_now`, `_force_tonight`, `_force_full_now`, `_force_full_tonight` | What each force button would water and cost |
| `sensor.sprink_o_matic_tank` | The tank's litres (only with a tank) |
| `binary_sensor.sprink_o_matic_alert` | One alert with `text` |
| `binary_sensor.sprink_o_matic_yolo` | Care is No limit |

The `trace` attribute is excluded from the recorder (`_unrecorded_attributes`) and kept under HA's 16 KB attribute limit.

## Errors and restarts

| Situation | Behaviour |
|---|---|
| The hourly balance fails | Logged. The next hour catches up (at most 30 days back; older hours use the month's normal). |
| The plan fails | Logged ("tried again next hour"). Everything else keeps running. |
| No forecast (none set, or too short) | Counts as "no forecast"; the forecast check passes. |
| The forecast call fails | "forecast unavailable" in the trace and its `fallback` step; the forecast check passes (F-224). |
| An input entity is gone, or an hourly sensor has no state class | A Home Assistant repair issue names it (`input_table.issues`); checked once the wait after a start is over (D-91), and hourly; a disabled entity is named as such (F-224). |
| A zone valve can't be read during a night | Counts as the controller not being reachable: the night waits up to 15 minutes, once, then stops; the alert names it (F-224, D-42). |
| What a night reads has no value after a start | A night that would begin waits, 5 minutes at most (`runtime._settle`, D-91). |
| A stored setting can't be used | The last settings that worked (`State.options`) run, with the mode Off when watering rests on it; a repair names it (D-93). With none, the setup stops. |
| A part of the stored state can't be read | It starts over, the rest stays (`stored.load`), and a repair names it; the mode is Off when watering rests on it (D-93). |
| A zone is gone from the settings | Its part of the state and its entities go; its water stays in the books under its name (D-92). |
| Restart, including mid-night | State reloads. The night continues from its stored `NightState` on the next minute. The mode stays as it was, unless this build doesn't offer it (then Off). |
| The controller can't be reached | The night waits up to 15 minutes, once a night, then stops (F-050). |
| Valve stuck, daily limit reached | The night stops with that reason; our valve is asked to close. |
| A valve doesn't report open within 2 min (Live) | The night stops; the valve is asked to close in case it opens late. |
| Our valve still open past its end (Live) | Asked to close every 30 seconds for 2 minutes, then the night stops, with an alert (F-052). |
| Mode changed mid-night | The night ends "the mode changed". |

## The dry-run / live seam

```mermaid
flowchart LR
  NS[night.step] -->|Open/Close dry_run=True| L[log line only]
  NS -->|Book| BK[state.book source=dry_run<br/>ledger + dry tank only]
  NS -->|Open/Close dry_run=False| G{actuator gate:<br/>mode Live, or<br/>closing ours?}
  G -->|no| R[refused, logged]
  G -->|yes| V[controller service]
  V -.->|valve closes| BOOK[state.book source=auto<br/>same path as manual runs]
```

The engine is the same in both modes; only these differ:
- what an `Open` does;
- how a pass ends: by the clock in Dry run, by the valve reporting closed in Live;
- where the litres are booked: the ledger and the dry tank in Dry run, everything in Live.

## Deliberately not there

- **No HA imports or I/O in `core/`.** A source test enforces it.
- **No service calls** except the forecast read, the actuator and the notifier. A source test enforces it.
- **No house values in code.** Tariff, places, zone sizes, entity ids and money come from options or an optional defaults file.
- **No automatic pausing of zones.** Advice only (F-067).
- **No forced Off after a restart.** The mode stays; the controller's own limits are the safety net.
- **No cloud, no external API** besides HA's own weather entity.
- **No `configuration.yaml`.** Everything goes through the config entry; its YAML editor is one form of it.
