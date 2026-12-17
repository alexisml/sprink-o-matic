# Sprink-O-Matic features, not shipped: inputs, probes, setup and supply

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Proposed, decided and parked](../FEATURES.md#proposed-decided-and-parked-not-shipped).

### F-216 Rename before public (dropped)
- **Want:** I wanted a final public name before publishing.
- **Dropped 2026-12-17:** the name Sprink-O-Matic and the domain `sprink_o_matic` stay.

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
