# Entities

All entities sit on one device, **Sprink-O-Matic** (Settings → Devices & services → Sprink-O-Matic). Their ids are always in English and never change with your language. Their names follow your Home Assistant language (English or Spanish) ([F-097](../features/modes-and-reporting.md#f-097-entity-ids-and-names)).

In the ids below, `<zone>` is the zone's name as Home Assistant writes it in ids ("Back yard" → `back_yard`), taken when the zone is added; renaming the zone keeps the ids. A zone added before 2026.12.3 keeps the ids it had, made from its key. With two zones and a tank there are 33 entities, and one more with soil probes (the probe trust). Without a tank, 31. **Not in 2026.12.4 yet:** three more, the budget coverage and the full and the good budget.

## Controls

| Entity | Name | What it does |
|---|---|---|
| `select.sprink_o_matic_mode` | Mode | Off, Dry run or Live. Only an administrator changes it. See [Modes](modes.md). |
| `select.sprink_o_matic_budget_care` | Budget care | Strict, Normal, Relaxed, No brakes or YOLO. See [Budget care](modes.md#budget-care). |
| `switch.sprink_o_matic_zone_paused_<zone>` | *Zone* paused | On: the zone never waters until you turn it off. The month's money is one pool, so the others can use it ([F-009](../features/watering.md#f-009-pause-a-zone-skip-it-tonight)). |
| `switch.sprink_o_matic_zone_skip_tonight_<zone>` | Skip *zone* tonight | On: the zone doesn't water at the next window. It turns itself off at the window's start. |
| `button.sprink_o_matic_cut` | Cut | Ends tonight's night: nothing more is owed ([F-053](../features/passes-and-safety.md#f-053-cut-tonight)). The last-night summary says "cut by hand". |
| `number.sprink_o_matic_probe_trust` | Probe trust | Only when a zone has soil probes. How much they count, 0–100 %; the same setting as Configure → Soil probes ([Soil probes](setup.md#soil-probes)). |
| `button.sprink_o_matic_tank_full` | Tank full | Tells it the tank is full now. A new tank cycle starts ([F-070](../features/money-and-tank.md#f-070-reckoned-tank)). Only with a tank; with a level sensor, until its next report. A level sensor that still reads far less is ignored from then on, until you save **Configure → Tank and meters** (not in 2026.12.4 yet). |
| `button.sprink_o_matic_force_now`, `_force_tonight`, `_force_full_now`, `_force_full_tonight` | Force now, Force tonight, Force full now, Force full tonight | Water through rest nights, rain and wind, and past the month's budget, now or at the next window. Unavailable in Off. See [Force irrigate](force.md). |

## What it is doing

### `sensor.sprink_o_matic_phase` (Phase)

| State | Meaning |
|---|---|
| `idle` | No night is running: before the first window, between nights in Off, or a night begun in Off. |
| `waiting` | A night is running and waiting: for the soak pause, the wind, rain, a pause entity, someone else's watering, or the controller. |
| `watering` | A pass is running (on paper, in Dry run). |
| `refilling` | A night is waiting for the tank, whether or not it is refilling. |
| `done` | Tonight's night has ended. |

Attribute `reason`: while waiting, the wait's name (`soak`, `busy`, `pause`, `hold`, `rain`, `wind`, `tank`, `unreachable`), or `zone_gap`, the short gap between zones inside a block. While watering, the zone's key. Once done, the stop's name if it stopped early (see [the stop reasons](messages.md#why-a-night-stopped)).

### `sensor.sprink_o_matic_summary` (Tonight)

Before a night: the **plan** for the next night, as a sentence. Once the window starts: tonight's **verdict** per zone. Both are explained in [Plans, summaries and messages](messages.md). The state is cut at 255 characters, the most Home Assistant allows; the attributes hold everything.

| Attribute | When | Meaning |
|---|---|---|
| `plan` | always | `true` while it shows a plan, `false` while it shows tonight. |
| `soak_min`, `soak_factor` | always | The pause after each block, from the settings. |
| `as_of` | plan | When the plan was made. |
| `night` | always | The date of the night shown (the date its window starts). |
| `cost` | plan | What the planned watering would add to this month's bill. |
| `assumes` | plan | Always "calm, the tank as reckoned now". |
| `zones` | plan | One row per zone, as in [the zone rows](#the-zone-rows). |
| `trace` | always | How the plan, or tonight's decision, was reached. See [The debug trace](trace.md). |
| `budget_gone_at` | always | When this billing month's money was first seen gone, at a window's start ([F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone)); none otherwise. |
| `need` | always | **Not in 2026.12.4 yet:** how much of the zones' need this month's budget covers, as a sentence ([Budget and need](budget-need.md)); `null` while unknown. |
| `need_limit`, `need_hint` | always | **Not in 2026.12.4 yet:** what cuts that coverage most, as a word (`limited_by` on the budget coverage sensor) and in words; `null` when nothing does. |
| `window` | always | The window of the night under way, else of the next night: `night`, `start`, `end` (local times), `set_by` (what set each edge: `event`, `earliest`, `latest`, `next_night` or `limit`) and `problem` (`window_empty`, `no_sun_times` or `null`). |

### `sensor.sprink_o_matic_window_start` and `sensor.sprink_o_matic_window_end` (Window start, Window end)

Timestamps: when the window of the night under way, else of the next night, opens and closes ([F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice)). Unknown when that night has no window (empty, or no sunrise or sunset). Attributes: `night`, `set_by` and `problem`, as in the Tonight sensor's `window`.

### `sensor.sprink_o_matic_last_night` (Last night)

The last night that ran, as a sentence. Empty until the first night has run (Off never runs one).

| Attribute | Meaning |
|---|---|
| `night` | The night's date. |
| `dry_run` | `true` if it ran on paper. |
| `estimated` | `true` if some litres come from an estimated flow. |
| `stopped` | Why it stopped early, or `null` if it ended normally. |
| `waits_min` | Minutes spent on each kind of wait, for example `{"soak": 90, "wind": 12}`. |
| `tank_fallback` | `true` if the tank was in fallback mode at some time that night: its sensor failed, and its fill rate counted it. The sentence says so too. Not in 2026.12.4 yet. |
| `tank_ignored` | `true` when the tank's level sensor was ignored during it ([F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). Not in 2026.12.4 yet. |
| `zones` | One row per zone. |
| `trace` | The whole night's trace. |

The last 30 nights are kept internally; the sensor shows the newest. Use the recorder's history to look further back.

### The zone rows

Both `zones` attributes hold one row per zone, by key:

| Key | Meaning |
|---|---|
| `why` | The zone's verdict: `water`, `paused`, `skipped`, `no_deficit`, `rain_unknown`, `not_due`, `watered_last_night`, `resting` (watered on an earlier night, within its rest nights), `soil_wet`, `rain_forecast`, `no_budget`, `spaced_out`, `too_small` (its part of a short night was too small to count) or `no_flow`; on a forced night also `under_minimum`, `nothing_short` or `night_max` ([Force irrigate](force.md)). |
| `limited_by` | One word for what held the zone back. For a watering: `deficit` (it got what it needed), `dose_max` (its maximum dose), or `money`. For no watering: `deficit`, `money`, `rain`, `spacing`, `user` or `flow`. For a watering left short: the night's stop, or its longest wait. |
| `passes` | Number of passes. |
| `minutes` | Total minutes. |
| `litres` | Total litres. |
| `mm` | Litres ÷ area. |
| `start`, `end` | Start of the first pass and end of the last. |
| `short_l` | Litres owed but not given. |
| `outside_l` | **Not in 2026.12.4 yet.** Litres someone else gave the zone during the night ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)); not in `litres`, nor in the night's limit. |

## Water need

### `sensor.sprink_o_matic_zone_deficit_<zone>` (*Zone* deficit)

How many millimetres of water the zone's soil is short of full ([F-002](../features/watering.md#f-002-soil-water-balance-the-deficit)). It rises with evaporation and falls with rain and watering. 0 or below means full. It moves once an hour.

| Attribute | Meaning |
|---|---|
| `due_mm` | The zone's due mark: it waters from here. |
| `rain_known` | `false` when more than 2 of the last 24 hours had no rain figure. Then nothing waters automatically. |
| `filled_hours` | How many of the last 24 hours had no station data and used the month's normal instead. |
| `extreme` | `true` during a long dry spell. |
| `last_hour` | The start of the last station hour applied. |

In a zone with soil probes, the state is the dryness used: the balance blended with the probes by the probe trust ([F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes)). The balance alone stays in `model_mm`, and these attributes are added:

| Attribute | Meaning |
|---|---|
| `model_mm` | The built-in balance. |
| `probe_mm` | What the probes say, in mm; empty when none counts (missing, stale, stuck, on a low battery, or still learning). |
| `trust`, `trust_used` | The probe trust set, and the trust used now (0 when no probe counts). |
| `probes` | Each probe: its reading, age in minutes, mm, its two points and its status (`used`, `learning`, `no_reading`, `stale`, `stuck`, `spike`, `battery`). Its `kind`, `moisture` or `balance`; a balance has no points. |

### `sensor.sprink_o_matic_zone_water_<zone>` (*Zone* water)

All the litres the zone has had from real runs, since install, in litres. It only grows, so a Statistic or Statistics graph card can show it per day or per month. Dry-run waterings are not counted. Attribute `estimated`: `true` if any of it came from an estimated flow. Attributes `flow_lpm` (the zone's flow in use) and `flow_from`: `meter` or `estimate` ([Water meters](setup.md#water-meters)).

## Money

All amounts are in your Home Assistant currency, and are irrigation's **extra** on the bill ([F-060](../features/money-and-tank.md#f-060-monthly-and-yearly-budget)).

### `sensor.sprink_o_matic_month_cost` (Month cost)

What irrigation has added to this billing month so far, never under 0: it is 0 until something is irrigated. After that it is unknown while the bill needs a [lost price](../features/money-and-tank.md#f-061-tariff), and so are the 12-month cost and Budget left. When the house's own use already needs the lost price, nothing irrigated yet, Budget left is still the whole budget, but it buys no water (`litres` is 0) and the money counts as gone. What someone else watered isn't in it, nor in the 12-month cost or the budget left ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night); **not in 2026.12.4 yet**, which counts it).

| Attribute | Meaning |
|---|---|
| `month_start` | The first day of this billing month. |
| `ceiling` | This month's ceiling (summer or winter). |
| `cap` | What irrigation may cost in all this month: the ceiling less the margin, or less if the 12-month cap is closer. Empty under YOLO. |
| `limited_by` | `month`, `12_months` or `yolo`: which limit set `cap`. |
| `irrigation_m3` | Our irrigation's water this month. |
| `house_m3` | The house's water counted for this month (`expected_house_m3`, or the supply meter's when it is more), with what someone else watered. |
| `outside_m3` | **Not in 2026.12.4 yet.** What someone else watered this month: in `house_m3`, never in the cost. |
| `estimated` | `true` because the house's water is assumed, or some litres are estimated. |

### `sensor.sprink_o_matic_year_cost` (12-month cost)

This month plus the 11 closed months before it.

### `sensor.sprink_o_matic_budget_left` (Budget left)

What is left of `cap` this month. Unknown under YOLO.

| Attribute | Meaning |
|---|---|
| `litres` | The water the money left still buys, all zones together. |
| `spread`, `night_max_l` | `budget.spread`, and the absolute maximum per night in litres. |
| `night_limit_l`, `night_limit_min`, `night_limit_off`, `night_even_l`, `night_even_min`, `night_nights`, `night_room_l`, `night_room_min`, `night_room_by` | Tonight's limit (from the plan, else the night under way): the limit and its minutes, why there is none (`pacing`, `no_brakes`, `yolo`, `force`; `unlimited`, **not in 2026.12.4 yet**: the money left pays any amount of water), the even night, the watering nights left, what the night may use and what set it. Also on the summary sensor. |
| `yolo` | `true` under YOLO. |
| `unlimited` | `true` when the money sets no limit: under YOLO, or when what is left pays any amount of water ([a price of 0](setup.md#tariff-how-your-water-is-billed)); `litres` is then empty. **Not in 2026.12.4 yet.** |
| `estimated` | As above. |

### `sensor.sprink_o_matic_extra_cost` (Extra cost this month)

What forced waterings cost this billing month past the month's money. It is not in `month_cost`, `year_cost` or `budget_left`. Attributes: `month_start`, `litres` (this month's extra litres), `last_12_months`, `last_12_months_litres`. See [Force irrigate](force.md#the-money-extra).

### `sensor.sprink_o_matic_budget_coverage` (Budget coverage)

**Not in 2026.12.4 yet.** How much of the water the zones need this billing month the budget covers, in %, to the month's end. A choice you made, not a fault: see [Budget and need](budget-need.md). Unknown until it is first worked out, and when it can't be (`problem`).

| Attribute | Meaning |
|---|---|
| `month_so_far`, `month_projected`, `normal_year` | Each with `need_l`, `covered_l`, `coverage_pct`, `shortfall_l`, `shortfall_cost` (what the missing water would add to the bill), and `shortfall_mm` for each zone. `normal_year` also has `upper_bound`: `true` without `rain_normal`. |
| `limited_by`, `hint` | What cuts this month's coverage, the most first: `budget`, `year`, `lost_price`, `care`, `lost_nights`, `short_nights`, `window`, `tank`, `night_max`, or `missing_data` ([what each means](budget-need.md#what-it-says)). Empty: nothing. And the same in words. |
| `as_of`, `since` | When it was worked out, and the first day counted (the month's, or the day you installed). |
| `problem`, `missing_hours` | Why the month is unknown: `missing_hours` (too many hours without weather) or `no_rain_history` (rain from the forecast only); and how many hours lack a value. |
| `tank_left_out` | `true`: the tank has no fixed fill rate, so the month is worked out as if it never ran short. |
| `estimated`, `on_paper`, `model_only` | `true`: normals or estimated flows are in it; in Dry run, the month is what Live would have covered; soil probes are set, but the replay uses the weather's balance alone. |

### `sensor.sprink_o_matic_budget_full` and `sensor.sprink_o_matic_budget_good` (Full budget, Good budget)

**Not in 2026.12.4 yet.** The monthly budget that would meet all of the need in a normal year (full), or `good_pct` of its water (good), for the current season. Attributes: `summer`, `winter` and `year`, to compare with `budget_summer`, `budget_winter` and `budget_year`, your own; `upper_bound`; `as_of`; and `good_pct` on the good one. Unknown when the need costs a lost price of the tariff, or lies past one: no money gets there ([F-061](../features/money-and-tank.md#f-061-tariff)). Nothing changes your budget by itself.

## Force irrigate

### `sensor.sprink_o_matic_force_now`, `_force_tonight`, `_force_full_now`, `_force_full_tonight`

One per force button: the litres pressing it would water, with the minutes, the cost split between budget and extra, and each zone's figures in the attributes. See [the figures](force.md#the-figures-one-sensor-per-button).

## Tank

### `sensor.sprink_o_matic_tank` (Tank estimate)

The reckoned water in the tank, in litres, less the house's assumed use since it was last full (or since the level sensor's last report) ([F-070](../features/money-and-tank.md#f-070-reckoned-tank)). It is a count, not a measurement. Only with a tank as the water supply; an unlimited supply has no Tank sensor or **Tank full** button. A tank level sensor sets the count at each report ([F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited)).

| Attribute | Meaning |
|---|---|
| `available` | What a watering may use now: the estimate less the reserve. |
| `reserve` | `tank.reserve_l`. |
| `full_at` | When it was last full (the button, or the assumed refill; or the end of a refill the fill flow sensor saw). `null` = never: the tank counts as empty (unless a level sensor's report set the count). |
| `filling` | `true` while an assumed refill is under way (or while the fill flow sensor reads a refill). |
| `assumed_refill` | `true` if the refill is assumed (`fill_lpm` set). Not while a level or fill flow sensor counts, nor while the count holds for a silent one: until it failed, with no fill rate, or with the tank last seen low. |
| `source` | What sets the count now: `level` (the tank level sensor), `flow` (the tank fill flow sensor), `rate` (the fixed fill rate) or `none` (only the runs and the button; with a tank sensor set, it is silent or not trusted, and the count holds: until it failed, with no fill rate, or with the tank last seen low). |
| `calculated` | `true` when a better way is set but stale or not trusted, so the next one carries on from the last good figure, or the count holds there (`source: none`) until the sensor failed. |
| `sensor_ignored_since` | Since when the level sensor is ignored, because **Tank full** was pressed while it read far less; empty when it isn't. `calculated` is then `true`. Not in 2026.12.4 yet. |
| `fill_lpm`, `fill_from` | The fill rate in use, in L/min, and where it comes from: `flow` (the sensor, while it fills) or `rate` (the fixed one); both `null` otherwise. |

During a dry run the night draws on its own copy of the tank, so this sensor doesn't drop with dry-run passes.

## Alerts

### `binary_sensor.sprink_o_matic_alert` (Alert)

On when something needs your attention; it shows one alert at a time ([F-094](../features/modes-and-reporting.md#f-094-alerts)). Attribute `text` holds the alert, or is empty. The alerts are listed in [Plans, summaries and messages](messages.md#alerts).

### `binary_sensor.sprink_o_matic_yolo` (YOLO on)

On while Budget care is YOLO, so a dashboard can warn that money limits are off.

## Simulation

### `sensor.sprink_o_matic_simulation` (Simulation)

The last [simulation](simulator.md)'s cost, in your currency; unknown until one has run. Attributes: `as_of`, `period`, `notes` (what it assumed, in words), `totals`, `real`, `settings_changed`, `request` and the gap counts. The day rows are only in the action's response and the stored report. Only `as_of` and `period` are recorded in history.

## Diagnostics

From the device page, **⋮ → Download diagnostics** saves the settings, the entity map and everything the integration has stored ([F-098](../features/modes-and-reporting.md#f-098-diagnostics)). **It contains your location, tariff and entity ids.** Remove them before sharing it.
