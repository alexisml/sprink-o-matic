# Sprink-O-Matic features: inputs, probes, setup and supply

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

Statuses, design E and the example zones are explained under [Design E and later](../FEATURES.md#design-e-and-later).

<a id="f-216-rename-before-public-dropped"></a>

### F-216 Rename before public
- **Want:** I wanted a final public name before publishing.
- **Status:** Dropped 2026-12-17: the name Sprink-O-Matic and the domain `sprink_o_matic` stay.

<a id="f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60"></a>

### F-221 Dryness from soil probes
- **Want:** I want soil moisture probes in the ground (any probe that reports soil moisture as a percentage) to make the integration's own calculation better.
- **Status:** Shipped 2026.12.1, with the proposals below as written; Q-120 to Q-123 accepted as built (D-60). Another integration's water-balance sensor as a probe (Q-37), and usable probes carrying a zone through missing rain figures (Q-90), decided in D-60: 2026.12.4. What a probe still waits for, on the panel (D-97), and a line learned as the soil dries instead of two points (D-98): not in 2026.12.11 yet. D-26: the own engine stays, and probes enhance it. D-41: one setting, probe trust, default 80%. The details below that are not the owner's words are proposals, marked so.

#### As built
- **Core:** `core/dryness.py` (pure): the conversion, which readings are usable, several probes, the hours a probe learns from, the alerts' conditions. `core/line.py` (pure): the line. `state.probes()` is the hourly step, `state.used()` the blend; the planner (tonight, the plan), the dry-spell count, the deficit sensor and the panel read `used()`. The balance (`State.deficits`) is unchanged.
- **State:** each probe's dry-downs as sums (`probe_memory`, by zone and entity, as the line is fitted to the zone's balance; up to 2026.12.11 by entity alone, and handed on as it loads), each zone's watch (`probe_watch`: wet, full, rain unknown, lost, apart), the probes' value now (`probe_now`) with the part of the trust it has (`probe_sure`) and the last 24 h of rain (`probe_rain`). A default install keeps them empty.
- **When it runs:** each hour after the station's hours (learning, with those hours' rain); before each plan and at the window's start (the value now, nothing learned). Real runs ended since the last step mark the zone wet; a dry run's neither wets the soil nor credits the balance, so it changes nothing.
- **Settings:** `probes.trust` (Configure → Soil probes) with a per-zone `trust` (D-50); per zone `soaked_pct` and `dry_pct`; the form refuses soaked at or below dry; `balance_negative_dry` for a water balance. Inputs: a zone's `probes` (several sensors). Up to 2026.12.4 `number.sprink_o_matic_probe_trust` wrote the same setting; removed since (D-69).
- **Shown:** the deficit sensor's state is the dryness used; `model_mm`, `probe_mm`, `trust`, `trust_used` and each probe are attributes, only in a zone with probes. The sensor follows a probe lost or back at once, one still learning too (in 2026.12.4 and before, that one was shown at the next hour; the night always read the probe itself). The night's trace has a `dryness` step before `deficit` in such a zone. Alerts `alert.probes_lost`, `alert.probe_disagrees` (after the station's gaps); logbook `log.probe_line.*`, each once for a probe.
- **The line** (D-98; not in 2026.12.11 yet): reading = full − slope × balance (mm), fitted by least squares inside the dry-downs.
  - **The hours:** `dryness.drying`: 24 hours after the last rain or real watering (`DRAINED`), the balance from 0 to under `cap_mm`, and not while `unknown_at` stands, which missing rain figures set, and a soaking or a week (`ADRIFT_FOR`) clears. `soil` keeps the watch; `take` adds the hour.
  - **A dry-down is kept as sums** (`line.Down`), 20 of them, each of an eighth of `due_mm` or more. Older drying counts half for each two due marks of drying after it.
  - **The slope** is the one inside the dry-downs, as the balance may begin each a little off. The level comes from those that heavy rain began (`Watch.full`), the others having a tenth of the say.
  - **Kinds:** `unclear` (under three quarters of `due_mm` dried and the reading not two of its steps lower), `first` (a quarter in one dry-down; a part of the trust: dried ÷ three quarters), `settled`, `flat` (one step worth more than 2 mm, or no fall), `unsteady` (more than 4 mm from the line, root mean square).
  - **The step** is the smallest change seen between raw readings, not between medians, which can fall in the middle of two.
  - **Typed readings win;** one typed sets the level and the line gives the slope.
  - **Missing rain (Q-90):** only a settled line, typed readings or a water balance carries a zone: there the probes decide alone.
  - **The past** (`state.probes_past`, `history.probes`): once for each probe, and again when the zone's `kc` changes (`Memory.past_kc`). The balance is worked out again from the station's hourly statistics and the real runs of the ledger, 30 days before the first hour learned, and the probe's hourly mean, lowest and highest go through the same `soil` and `take`. 90 days at most, none before the install (what watered the zones then isn't known), none without a gauge (the forecast's own past isn't kept). A read or a sum that fails is tried again the next hour, and stops nothing.
  - **What was stored before** (soaked and dry points, a soaking under way) is dropped as it loads.
  - Tests: `core/test_line.py`, `core/test_dryness.py`, `ha/test_probes.py`.
- **What a probe waits for** (D-97, its stages by D-98; not in 2026.12.11 yet): `dryness.wait` gives the stage of a moisture probe that doesn't count in full: `soaking` (after missing rain figures, and the day it ends at the latest), `draining` (hours left), `drying` (mm of those for a first line, and the day it gets there), `cap`, `unclear`, `first` (its part of the trust), `flat`, `unsteady`, or `order` when the typed readings are equal or the wrong way round.
  - The day comes from the evaporation the plan last read for the days ahead (`limit.Ahead`), else the month's normal, by the zone's `kc`. None past 30 days, without evaporation, or when `cap_mm` stops the balance before it.
  - On the panel, under More about the zone: a short line while it is closed, then each probe's readings, each wait once for the probes that share it, how it is worked out (closed), and for an administrator the way to type the readings. `core/view.py` makes the sentences (`panel.probes.*`).
  - Tests: `core/test_dryness.py` (the stages, the day), `core/test_view.py` (the sentences), `ha/test_probes.py::test_the_panel_says_what_a_probe_waits_for_by_the_plans_own_forecast`, `frontend/test/probes.spec.ts`.
- **The simulator** replays the balance alone: a state given to it loses `probe_now`, `probe_sure` and `probe_watch` (F-217, as planned in F-228).
- **Chosen in the build, accepted as built (D-60, Q-120 to Q-123):** typed points are per zone, for all its probes (learned ones per probe); the trust number exists only when a zone has probes (removed in 2026.12.5, D-69); the last hour of readings is kept in memory (after a restart the current state stands for the hour); a low battery is read from a battery binary sensor on the probe's own device, with no setting.

#### A water balance as a probe, and missing rain (Q-37, Q-90; since 2026.12.4)
- **One path, two kinds.** `dryness.Kind` is `moisture` or `balance`, told by the entity's unit (`probes.kind`): % or the moisture device class; mm, cm or in, unless its device class is precipitation or its state class `total_increasing` (a rain total: the form refuses it). Only the step from a reading to mm differs: by its line or the typed readings, or as it is. The median, the blend, the trust, the memory, the watch, the alerts, the sensor and the panel are the same code. A zone may have both kinds.
- **A balance's mm:** positive is dry, or negative is with the zone's `balance_negative_dry` on; the other side (water to spare) is 0; at most the zone's `cap_mm`, as our own balance. So whatever the sensor says, a night is at most the zone's maximum dose and within the nightly limit.
- **It learns nothing:** no line, never "learning"; the zone's typed readings are for its moisture probes.
- **Missing rain, two rules:**
  - **Any kind of probe carries its zone.** Decided 2026-12-22 by the owner ("B"), told the risk below. Rejected: moisture probes only, a water balance counting in the blend but not lifting the hold. It was the safer reading, since only a moisture probe measures the soil; the owner keeps a balance "the same" as any probe (Q-37).
  - **The risk: a balance that takes its rain from the same gauge is blind with it.** It counts the missing hours as no rain, as ours does, so it says "due" over wet soil and the next rule doesn't stop it: in a review's simulation, 70 mm watered in 14 rainy days, at trust 80 and 100 %. Pick one with its own rain source, or leave it out. The maximum dose and the nightly limit still bound each night.
  - **They must say by themselves that the zone is due** (`dryness.due_alone`). Decided 2026-12-22 by the owner: only while rain is really unknown must the probes alone say so; with a rain figure, the trust does its job as before. Rejected: no extra condition, any trust above 0 being enough. The probes' own value (the median of those usable, of either kind), without our balance or the trust, reaches `due_mm`. Otherwise the zone waits, with the reason "no rain data". The blend must reach the due mark too, and still sets the amount. It protects a zone whose probe saw the rain or feels the soil; a blind balance passes it by itself, and beside one moisture probe pulls the pair's mean up. Beside two or more that read wet, their median holds the zone, while their readings keep changing: in a review's simulation of 14 rainy days, 60 mm watered with one, 0 with two, and 70 with two whose readings went flat and counted as stuck.
  - It needs a trust above 0. `state.carried` gives the zones carried, to the planner's `rain_known` check (the night, the plan, a forced night) and to the alert, which names the others. A probe that becomes unusable stops carrying the zone at once.
  - In a zone its probes carry, they decide a long dry spell's night too: F-008's exception for the watched zone applies only where no probe carries it.
  - **How wrong it can be:** *when* to water rests on the probes alone. *How much*: at most (1 − trust) × the rain missed too dry, if the probes themselves are right. A blind balance is not: its share is wrong by the rain missed too, so there the error can be all of it, at any trust. The maximum dose bounds both.
  - Rejected: letting the blend decide the night (with a soaked probe, a review's simulation watered 69 mm in 14 days at trust 10 %, 60 mm at 50 %).
- **What it doesn't change:** measured rain, the raining flag and the forecast hold; the zones without usable probes; the balance, where the missing hours count as no rain.
- **Writer's defaults:**
  - The unit decides the kind. Rejected: a second input, or a setting for the kind (the owner: "we pick a sensor, that's it"). The entity selector lists every sensor, as for the other inputs; the form refuses a wrong unit after the pick. A rain total without those two attributes can't be told apart: the help text warns.
  - The checkbox is per zone, for all its balance sensors, as the typed points are.
  - A balance is stale after 26 hours, not 3: some are worked out once a day. Stuck is unchanged for 48 hours, not 24, while ours moved more than 3 mm. No 0-to-100 range, no "stuck at 0" (a full soil is 0 mm) and no spike check (a day's worth comes in one step).
  - A forced night follows the same two rules: with rain unknown a press waters only the zones whose probes alone say they are due. An amount given with the press is the user's own figure and needs none of it, as before.
  - While rain totals are unknown, and until a soaking after that or a week, a probe learns nothing: the balance may say "due" over a wet soil, and the probe would read too dry from then on.
  - The rain alert stays on when every zone is carried, saying so: the figures are still missing. It names only the zones held when some are.
  - The simulator has no probe readings, so in a replay missing rain holds every zone.
- **Rejected for the blend without rain figures:** the probes at 100 % while rain is missing (the trust is the owner's, and it would jump when the gauge comes back); the balance frozen at its last good value (it would hide the evaporation since). The balance's part stays as it is.

#### Before the probes (2026.12.0)
- **One soil sensor per zone, as a gate only (F-006).**
  - The zone step has an optional `soil` entity (`core/input_table.py`): one entity, not several.
  - Per zone, `wet_mark` (%, default none) is the reading at or above which the zone is "still wet".
  - The reading is taken at the window's start and for each plan (`runtime.async_outlook`), as a plain number, with no unit or age check. Unavailable or non-numeric reads as "no reading", and the check passes.
  - The planner's `soil` check stops the zone with `soil_wet` (`planner._zone`). The reading never changes the deficit, the dose or anything else.
- **Tests:** only `core/test_planner.py::test_skips` (a reading of 55 over a mark of 50).
- **The deficit comes only from the own balance:**
  - The balance is `deficit += ET0 × kc − rain − watering`, hourly (`balance.hour`, `balance.credit`, `state.hours`), kept in `State.deficits`.
  - Positive means mm short of full. It is clamped to [−`surplus_mm`, `cap_mm`].
  - Everything downstream reads it: the planner's checks, the dose, the dry-spell count and the deficit sensors.
- **What the balance does not have:**
  - It has no measure of how much rain or watering actually reached the roots. Every mm counts fully.
  - Nothing tunes `kc`.
- Smart Irrigation is used only as a test oracle (D-02).

#### Decided: one setting, probe trust (D-41)
- **The owner's words:** "I think you should trust the sensors 80% and 20% the rain things. But will this be configurable? Looks cumbersome", then: "yes, one setting, probe trust 80%".
- **The rule:** whenever a zone has usable probe readings,

  `dryness used = trust × what the probes say + (1 − trust) × the own balance`

  and the own balance alone otherwise.
- **The setting:** `probes.trust`, 0–100 %, default **80**, shown in the settings (and, up to 2026.12.4, as a number entity: D-69). **Decided (D-50):** each zone may override it (a probe in a bed set deeper than the lawn's, say); a zone left empty follows the general value.
  - **0 %** = observe only: the probes are read, converted and shown next to the balance; nothing they say is used. There is no separate observe-only stage or mode: it is trust at 0, raised when the owner likes what he sees.
  - **100 %** = the probes alone, whenever they are usable.
- **Why the balance keeps a share:** a probe sees one spot; the balance covers the whole zone. Below 100 % it limits how far a wrong probe moves the dryness used; it does not stop a probe gone wrong (a probe stuck dry on a still balance, for example, is only flagged by the 8 mm "apart" alert, which stops nothing, D-41).
- **Everything else is built in, not a setting** (below): how a probe's reading becomes mm, which readings are usable, several probes, telling the user when something is off.

#### How the blend works over time
- **The own balance runs on its own, exactly as today,** and is never corrected by the probes. Rain, evaporation and waterings go into it once, as now.
- **The blend is made where the dryness is read,** not stored: at the window's start, for each plan, and each hour for the sensor, the used dryness is worked out afresh from the balance at that moment and the probes' current value.
- **Why not blend into the balance once a day** (the state itself, as the earlier "nudge" design did):
  - Each day's blend would feed the next day's balance, so the balance would soon be the probe's copy: after a few days its own share would be far under 20%, and it could no longer catch a probe gone wrong. The owner's 80/20 would not hold.
  - The used value would depend on when the blend last ran, not only on the two estimates now.
- **No double counting:** the used dryness is a weighted average of two estimates of the same thing, not a sum. A watering is credited once, to the balance; the probe sees the same water in the soil. Both estimates fall, and so does their average.
- **The cost:** the balance alone can drift (a rain gauge under a tree, missed rain). That error now weighs only (1 − trust) of the used value, and the trace and the sensor show both values side by side.
- **Everything downstream reads the used dryness:** due marks, the join rule, the dose, the water-filling, the dry-spell count (F-066), the plan. Money, the tank and the limits apply to it as to any other dryness.
- **A probe can water a zone the balance alone would not** (the bound is an owner choice): a probe that reads dry raises the dryness used, so the zone can be due and water when the balance says it isn't. It is bounded only as any watering is:
  - **per night** by the dose (`dose_max_mm` × the area), as every night;
  - **over time** by the month's money and the nightly limit (F-200), in Live; **a dry run bills nothing,** so there nothing limits how often it "waters" on paper;
  - at trust 0 not at all (it waters nothing); at 80 % a probe stuck at a dry reading makes the zone due night after night.
  - **The dry-spell count (F-066) reads the dryness used too,** so a dry probe on the watched zone can switch "extreme" on, and with it the suggestion to force or to weigh that zone more.
- **Readings outside 0–100 % are no reading** (after review): a soil moisture is a percentage; a probe must report in % or be a moisture sensor (or be a water balance, above), the zone's form refuses one that doesn't, and an unavailable or unknown probe counts as no reading from that moment.
- **Removing a zone's probes brings back the balance alone at once,** and a probe taken off, or a zone removed, forgets its points and its watch (after review).

#### From a probe reading to mm: two reference points
A probe reports a percentage (θ) on its own scale. Each probe needs **two reference points**, and this can't be left out:
- **Soaked** (`soaked_pct`): its reading when the soil is full, a day after a soaking. This is 0 mm of dryness.
- **Dry** (`dry_pct`): its reading when the zone has dried to its due mark. This is `due_mm` of dryness.
- **Conversion:** `probe_mm = due_mm × (soaked_pct − θ) / (soaked_pct − dry_pct)`, never below 0 (wetter than soaked is drainage, not storage). Readings drier than `dry_pct` are extrapolated on the same line, up to the balance's cap.
- **Learned automatically,** or typed in:
  - `soaked_pct`: the settled reading (at least 12 h later, no rain or watering since) after the first heavy rain (more than 20 mm) or a watering that fills the zone; updated with later soakings (the median of the last 5).
  - `dry_pct`: the reading on the dry days after that soaking, when the balance's dryness since the soaking reaches the zone's due mark, with no rain or watering in between.
  - Typed values win until the owner clears them.
- **Until a probe has both points,** it is shown with its reading but not counted, and the sensor says "learning". So a fresh install counts nothing from a probe until a soaking and the dry days after have happened.
- Each probe has its own two points, because two probes in one lawn rarely read alike.

#### Built in (not settings; starting values, to be checked at trust 0)
- **Usable reading:** younger than 180 min (from its last report); not stuck (unchanged for 24 h while the balance moved more than 3 mm, or exactly 0 or 100); not a spike (more than 10 points in one step with no rain or watering); not on a low battery, when the probe's integration exposes one. The value used is the median of the probe's readings over the last hour.
- **Several probes in a zone:** each converted with its own points, then the **median** of the usable ones (two: their mean).
- **A silent, stale or dead probe** is left out; with none left the zone runs on the balance alone. After 24 h without a usable probe, the user is told (alert `alert.probes_lost`).
- **Probe and balance far apart:** more than 8 mm for 3 days in a row tells the user (`alert.probe_disagrees`, naming the zone and both values). **Nothing stops**: the trust stands until the owner changes it.
- **Nothing jumps** when probes come back: the used value moves to the blend at once, which is the decided rule.

#### How the earlier modes map
| Earlier mode | Now |
|---|---|
| `model` | trust 0, or no probes set |
| `enhance` | any trust above 0 |
| `gate` | kept as shipped: F-006's optional `wet_mark` skips a zone that is still wet, on the raw reading, whatever the trust. It is a shipped feature and costs nothing. |
| `external` (another integration's water-balance sensor) | one more probe input (D-60, Q-37), picked like any sensor, with no reference points, weighed by the same trust. **Writer's default:** read as mm dry (positive = dry), with a "negative means dry" checkbox for balance-style sensors. |

#### Where it shows
- **Deficit sensor** (`sensor.sprink_o_matic_zone_deficit_<zone>`): the state is the dryness used. Attributes:
  - `model_mm`: the own balance;
  - `probe_mm`: the probes' value (none when not usable or not calibrated);
  - `trust`: the setting, and `trust_used`: what was applied (0 when no usable probe);
  - `probes`: each probe's reading, age, mm, `soaked_pct`, `dry_pct`, "used", "learning" or why not, and its kind.
- **Trace:** a `dryness` step per zone, before `deficit`: each probe, the median, the balance, the trust, the used value, and why a probe wasn't counted.
- **Messages:** `alert.probes_lost`, `alert.probe_disagrees`, `log.probe_point_learned` (a reference point learned or updated).

#### Effects elsewhere
- **"Rain totals unknown" (F-008):** with usable probes that alone say the zone is due, it no longer blocks automatic watering, at any trust above 0 (D-60, Q-90). The missed hours count as no rain in the balance's part (how far that can be wrong is above); the trace says when this applies. Without usable probes, or at trust 0, it applies as before.
- **Dry run:** paper waterings are credited to the balance only; the probe shows the soil still dry, which is the truth, and the used value is between the two. Paper waterings are never used to learn a reference point.
- **Budget versus need (F-228) and the simulator (F-217):** they replay the balance alone; probe history is shown beside it when the recorder has it (it needs a state class on the probe entity: the options flow warns, doesn't require).

#### Settings
```yaml
probes:
  trust: 80                  # %, 0 = observe only, 100 = probes alone
zones:
  - name: Lawn
    trust: null              # this zone's own trust; empty: the general one
    soaked_pct: 42           # optional; learned from the first soaking
    dry_pct: 28              # optional; learned from the dry days after
    balance_negative_dry: false   # a water balance as a probe: negative is dry
    wet_mark: null           # F-006, unchanged
```

The probes themselves are picked with the zone's inputs, one or more moisture or water-balance sensors.

#### Rejected: the earlier, more elaborate design
- **What it was:** per-zone modes (`model`, `gate`, `enhance`, `external`); daily resets to full and nudges with a gain and a daily limit; a confidence from calibration, agreement and freshness; a disagreement stop; learning `mm_per_point`, `kc` and a `rain_factor` with "apply suggestions"; placement offsets; an observe-only phase before any correction; about a dozen settings and thirteen open questions (Q-27–Q-39).
- **Why rejected:** the owner's word, "cumbersome". One weight he understands replaces the gain, the limits, the confidence and the stop; trust 0 replaces the observe-only phase. Tuning `kc` and `rain_factor` from probes is dropped for now; it could come back as its own feature.

#### Size (estimate)
- **Code:** about 260 lines: a pure `core/dryness.py` (reading, checks, median, conversion, blend, ~110); learning the two points (~60); HA reads with ages, the trust number and the options (~50); trace and sensor attributes (~40).
- **Tests:** about 20: the blend at 0, 80 and 100%; no double counting after a watering; a probe without both points not counted; learning soaked and dry from a synthetic soaking and dry-down; typed points win; median of three; stale, stuck, spike and battery; the two alerts, and that disagreement stops nothing; the dry run never learning; the external sensor as a probe in mm.
- **Decisions:** DESIGN.md D-26, D-41, D-50 and D-60 (decided).

<a id="f-222-the-site-defaults-to-home-assistants-home-location-decided-d-42"></a>

### F-222 The site defaults to Home Assistant's home location
- **Want:** I want the garden's location filled in from Home Assistant's own home location when I leave it empty.
- **Status:** Shipped 2026.12.1 (D-42), except that the trace doesn't name where the site came from
- **Before (2026.12.0):**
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
- **Shows in:** the site form, with the values in use and their source. Not built: the site in the trace.
- **Size (estimate):** about 30 lines; 5 tests (empty site, partial site, given site, the distance warning, the dump showing the source).
- **As built:** `fields.resolve` fills each site value left out from Home Assistant's location, in the runtime and the flows; the site form shows the values in use and their source, and warns once past 10 km (`fields.site_far`). Tests: `core/test_fields.py::test_the_site_defaults_to_home_assistants_location`, `::test_a_site_far_from_home_is_flagged`; `ha/test_forms.py::test_the_site_left_empty_is_home_assistants`, `::test_a_site_far_from_home_is_said_once_then_kept`, `::test_a_new_entry_by_forms`.

<a id="f-223-every-input-says-whether-it-is-needed-and-what-happens-without-it-decided-in-part-d-42"></a>

### F-223 Every input says whether it is needed, and what happens without it
- **Want:** I want each input field to say whether it is required, and, if it is optional, what Sprink-O-Matic does without it.
- **Status:** Shipped 2026.12.1 (D-42)
- **Before (2026.12.0):**
  - The Inputs step marks five fields required (temperature, humidity, wind, gust, solar) and every zone's valve. Every other field is optional, with no help text: the form shows only the field names.
  - Two optional fields are needed in practice:
    - Without a rain sensor (daily total or rate), every hour is "rain unknown": the alert turns on and every zone is skipped "rain unknown", every night.
    - Without the controller's run limit, a night waits "controller limit unknown" until the window closes, and never waters. **Gone since 2026.12.1 (D-42):** passes are bounded by `waits.block_max_min`.
  - Only the manual says this (setup step 2, troubleshooting).
- **Rules:**
  - When the form shows an input, then the field's help text says what it is for, and for an optional field what happens without it (the "If not provided" column of F-224's table).
  - **Rain (decided, D-42, changing Q-41):** "Rain sensor or forecast". When neither a rain sensor (daily total or rate) nor a weather entity is set, then the Inputs step refuses with "set a rain sensor, or a weather service for rain". An install saved without either still loads, and its rain stays unknown (`core/rain.py` `source`).
  - **The run limit (decided, D-42, changing Q-42):** not needed and not refused. Runs are bounded by the integration's own block maximum (F-204). `device_limit` stays optional, information only. Its help text says it is optional and information only, to be set at least 1 minute above `waits.block_max_min`, and that an alert warns otherwise.
  - When an input is saved, then its entity must exist, and a sensor read through the recorder (temperature, humidity, wind, solar, pressure, rain) must have a state class. **As built:** not checked in the form; the repairs `missing_entity` and `no_statistics` say it (F-224).
- **Rain from the forecast (Q-91–Q-94, accepted as built, D-60):**
  - **The order:** a rain sensor when one is set; the weather entity only when there is none. One source at a time, never mixed (Q-92). The weather entity is the same input that already gives the rain ahead (F-007).
  - **What it is:** Home Assistant's weather entities give no rain that fell, only forecasts. So once an hour the integration asks the entity for its hourly forecast (`weather.get_forecasts`, as `inputs.rain_ahead` does) and keeps the amount for the hour just ending as that hour's rain (Q-91). **As built:** it keeps the figures for the current hour and the next, the fresher replacing the older, so a service whose list starts at the next hour still works and one missed hour still has a figure (`state.record_forecast`, `rain.forecast_hour`). The recorder keeps no such history, so the integration keeps its own hourly record, as long as the balance looks back.
  - **Its quality:** a forecast's rain is a model's estimate for an area, not a measurement in the garden. It misses local showers and counts some that never fell, most in summer storms. The balance, and anything that reads it, is less sure. Soil probes (F-221) help most here.
  - **Gaps:** an hour whose forecast can't be read, or missed while Home Assistant was down, is a rain gap (F-008), the same as a gauge's, unless the hour before kept a figure for it. Past hours can't be fetched later. Hours before the record began aren't counted (Q-93, `state.forecast_rain`).
  - **Raining now** (nothing to build): the forecast doesn't make a night wait; the rain ahead already holds zones (F-007). A "raining" flag, if one is set, counts alone, as D-35 says for a flag without a measured input (Q-94).
  - **Said where:** the Inputs step's help text says a rain gauge is better, and that without one the weather entity is used; the manual's setup page says the same. The trace's `weather` step (the night's rain inputs) gives `rain_source` and `rain_record_short`, and the zone deficit sensors carry `rain_source`, next to `rain_known`.
- **Shows in:** the Inputs and Zone steps' help texts (`data_description` in `strings.json` and the translations); `rain_source` in the trace and on the deficit sensors.
- **Size (estimate):** about 40 lines and three translated help-text tables, plus about 60 lines for the forecast record; 12 tests (each refusal and warning, the help texts present in every language, the forecast hour kept, a missed hour a gap, the source shown, a gauge preferred).
- **Decided (D-42):** Q-41 and Q-42, both changed by the owner. The forecast's details were proposed (Q-91–Q-94) and accepted as built (D-60).
- **As built:** every field's help text, in English and Spanish, from one input table (`core/input_table.py`), says what the field is for, and for many what happens without it. The form marks the required ones, and since 2026.12.6 the help no longer repeats it (D-71).

<a id="f-224-clear-safe-fallbacks-when-an-input-is-missing-unavailable-or-stale-decided-in-part-d-42"></a>

### F-224 Clear, safe fallbacks when an input is missing, unavailable or stale
- **Want:** I want each input to have one clear fallback for when it isn't set, is unavailable or has stopped reporting, and to be told when a fallback is in use.
- **Status:** Shipped 2026.12.1 (D-42); the soil probes' false `missing_entity` repair fixed in 2026.12.3; the repairs name the entity: 2026.12.10; a night waits up to 5 minutes for the sensors after a start (D-91): 2026.12.10
- **Before (2026.12.0),** read from `config_flow.py`, `const.py`, `inputs.py`, `runtime.py`, `core/state.py`, `core/night.py` and `core/planner.py`. Nothing checked an input's age except "Last run" (within 2 minutes of the own count). A cell in **bold** is silent or surprising.

| Input | Required? | If not provided | If unavailable or unknown | Where you are told |
|---|---|---|---|---|
| Temperature, humidity, wind (hourly) | yes | (can't save) | The hour's ET0 comes from the month's normal (`budget.et0_normal`). | The alert after more than 6 such hours in 24 (`alert.station_gaps`); `filled_hours` on the summary sensor. |
| Solar radiation (hourly) | yes | (can't save) | **The hour counts as dark (0 W/m²): evaporation too low, with no gap counted.** Since 2026.12.1: the hour is filled from the month's normal and counts in `filled_hours`. | **Nowhere.** |
| Any hourly sensor without a state class | n/a | n/a | **No statistics, so every hour is missing (normal ET0, or rain unknown).** | The alerts above, which don't name the cause. |
| Pressure | no | Worked out from `site.elevation_m` (default 0, **not Home Assistant's elevation**). | The same. | Nowhere (minor). |
| Rain today / rain rate | no, but **needed** | **Every hour is a rain gap: no automatic watering at all.** | The hour is a rain gap; more than 2 in 24 h: no automatic watering. | `alert.rain_unknown`; trace `rain_known`; zone verdict "rain unknown". |
| Wind (night wait) | yes | (can't save) | Counts as windy: the night waits. | Trace `wind` wait. **If it lasts, the night ends "window closed".** |
| Gust | yes | (can't save) | Counts as windy: the night waits. | The same. |
| Raining now | no | No rain wait. | Unknown is not a wait. **On with no rain measured: a wait in 2026.12.0; ignored since 2026.12.1** (F-036). | Trace `rain` wait. |
| Weather forecast | no | No forecast hold. | **A failed forecast call is treated as "no forecast".** Since 2026.12.1: "forecast unavailable", no hold. | Trace `rain_forecast`: "no forecast". |
| Controller online | no | Always online. | **Unknown or unavailable counts as online.** | Nowhere. |
| A valve didn't close | no | Never stuck. | **Unknown counts as not stuck.** | Nowhere. |
| Daily limits reached | no | Never reached. | **Unknown counts as not reached.** | Nowhere. |
| Controller's run limit | no | Nothing changes: information only (D-42, since 2026.12.1). | The same. | The alert, when set and not a minute above `waits.block_max_min`. |
| Pause / wait while on | no | No pause or wait. | Unknown counts as off. | Trace `pause` / `hold`. |
| Zone valve | yes | (can't save) | Unknown counts as closed (not "someone else watering"); a run is booked only on a change from on. Since 2026.12.1: during a night, it also counts as the controller not being reachable (the night waits, then stops). | Nowhere. Since 2026.12.1: the trace's `unreachable` wait, and the alert names the valve. |
| Zone last run (minutes) | no | The own count of minutes. | The own count. | Nowhere (harmless). |
| Zone soil moisture | no | The soil check passes. | The soil check passes. | Trace `soil`: "no soil reading". Probes: F-221. |

- **Rules (Q-43–Q-45, D-42):**
  - Each input has one fallback, written in the table the form's help text uses (F-223). The cases in bold change as follows:
    - A missing solar figure fills the hour from the month's normal, like a missing temperature, and counts in `filled_hours`. With the sun down (the hour's extraterrestrial radiation is 0, from the site's coordinates) it is 0, not a gap: a sensor unavailable overnight doesn't fill the night with daytime evaporation or trip the station alert (`state._et0`; tests `core/test_state.py::test_a_missing_solar_reading_at_night_is_dark_not_a_gap`, `::test_a_missing_solar_reading_fills_the_hour_from_the_normal`). Before, a summer day with no solar figure lost most of its evaporation.
    - "Controller online" off, unknown, unavailable or stale, and "A valve didn't close" or "Daily limits reached" unreadable: the night waits up to 15 minutes, once a night, then stops with an alert (D-42, changing Q-43; F-050). Built without "stale": on/off entities have no age limit.
    - Rain: a rain sensor, or the weather entity's forecast when there is no gauge; one of the two is required (D-42, F-223).
    - The controller's run limit: no longer needed; unset or unavailable changes nothing (D-42, F-040).
    - A zone valve unavailable during a night stops the night with a new reason "the valve can't be read". **Built differently:** it counts as the controller not being reachable, so the night waits up to 15 minutes, once, then stops with `device_unreachable` and an alert naming the valve. When the controller drops, its valves turn unavailable with it; a stop at once would undo the decided wait (D-42).
    - A forecast call that fails is "forecast unavailable" in the trace, not "no forecast".
  - **Stale.** When an input's last report (`last_reported`) is older than its age limit, then it counts as unavailable. The limits: wind and gust 15 min; rain rate and rain today 15 min (D-35); soil 180 min, as in F-221; a tank's level and fill flow 6 hours (F-227). On/off entities have none (below). Hourly inputs are already covered by the recorder's statistics.
  - **Told.** When a fallback is in use, then the trace says which input and which fallback. When it lasts longer than its alert time, then the alert sensor names it:
    - rain unknown at the window's start;
    - the controller unreadable;
    - more than 6 hours of station gaps, now naming the sensor.
  - **Repairs.** When a configured entity no longer exists, or a statistics sensor has no state class, then a Home Assistant repair issue names it (Q-45).
- **Shows in:** trace inputs `fallback`; `alert.*` keys for each; repair issues `missing_entity`, `disabled_entity`, `no_statistics` and `no_hourly_forecast`.
- **Fixed in 2026.12.3:** in 2026.12.2 a zone's soil probes always raised `missing_entity`, though they were read: the check gathered a zone's inputs only when they held one entity, and probes are a list. The check and the rule now walk the input table together (`input_table.chosen`). Tests: `ha/test_repairs.py::test_every_input_s_repair_follows_its_entity` (each input of the table), `::test_probes_added_in_the_form_raise_no_repair`, `::test_a_missing_probe_raises_a_repair_that_clears_when_it_appears`.
- **Size (estimate):** about 120 lines; 18 tests (one per changed fallback, the age limits, each alert, the repairs).
- **Decided (D-42):** Q-43 (changed by the owner), Q-44 (the age limits, to be checked on real sensors) and Q-45 (repair issues).
- **As built:** the age limits, kept in the input table with each input's fallback and kind; past its limit (measured from its last report) a measurement reads as unavailable and today's fallback applies. Only measurements that report periodically have one: wind and gust 15 min, rain 15 min, soil 180 min. **Not applied, against Q-44's list:** raining now (60 min) and the controller's sensors (15 min). They are on/off states, which report only when they change, so a flag that turned on and stays quiet would have been read as off: a stuck valve or a reached daily limit would stop stopping the night. For the controller, "can't be reached" comes from its entities turning unavailable (F-050). Also built: the controller wait (F-050); the trace's `fallback` step after the weather (each input on its fallback tonight, `planner.inputs`), and a wind wait that says when the reading is missing; the alerts naming the input by its entity's name (station gaps, most often missing first; the rain source; what couldn't be read when the controller stopped the night; `alerts.names`, `alerts.current`); the repairs `missing_entity`, `no_statistics` and `no_hourly_forecast` (`input_table.issues`), checked once Home Assistant has started and every hour, cleared when fixed and when the integration unloads. Not built: the alert for rain unknown *at the window's start* only (the rain alert still shows whenever rain is unknown); a fallback line for soil (the zone's `soil` check already says "no soil reading").
- **Tests (built):** `core/test_alerts.py::test_the_alerts_name_the_input`, `::test_names_come_from_the_entities`; `core/test_state.py::test_gaps_keep_which_input_was_missing`, `::test_tonight_lists_the_inputs_on_their_fallback`; `core/test_planner.py::test_a_forecast_that_cant_be_read_is_named_not_taken_for_none`, `::test_inputs_on_their_fallback_get_a_step`; `core/test_night.py::test_the_night_remembers_what_couldnt_be_read`, `::test_a_wind_reading_that_cant_be_read_says_so`; `core/test_input_table.py::test_repairs_name_a_missing_entity_and_a_sensor_without_statistics`; `ha/test_fallbacks.py`, `ha/test_repairs.py`, `ha/test_controller_reach.py`

<a id="f-225-every-setting-can-be-changed-after-adding-the-integration-decided-d-60"></a>

### F-225 Every setting can be changed after adding the integration
- **Want:** I want to change, add and remove any setting or input after the integration is set up, without deleting and re-adding it.
- **Status:** Shipped 2026.12.1 (D-60); the zone keys by number and the names 2026.12.3; a removed zone's entities go and its name stays in the books (D-92): 2026.12.10
- **Decided (D-60):** on zone keys, "B" (a key change is refused in the YAML editor too), and "lets call the internal key by zone number or something like that, then the key needs a zone name".
- **Before (2026.12.0):**
  - **Configure** (the options flow) opened the same three steps, prefilled with every setting, those left at their defaults included. Saving reloads the integration. So every setting can already be edited after creation.
  - Only the prefill file (`/config/sprink_o_matic/defaults.json`) is read at creation alone.
  - The mode and budget care are select entities, not settings.
  - **An optional input, once set, can't be removed.** The options form prefills each input as the field's default. Home Assistant puts a cleared field's default back, so clearing it and saving keeps the old entity.
  - **A zone's `key` can be changed in the settings, which makes a new zone.** The old key's deficit, water and memory stay stored under it, unused, and the new zone starts at 0, without a word.
- **Rules:**
  - When an optional input is cleared and saved, then it is removed (prefill as a suggested value, not a default).
  - **Zone keys (decided, D-60):** a zone's key is internal and automatic, by number (`zone_1`, `zone_2`, …), never shown or edited. Every zone requires a name.
  - When the YAML step changes a zone's key, then it is refused. Renaming a zone is removing it and adding it again.
  - No migration: existing installs aren't handled (D-59).
  - **Rejected (D-60):** asking whether a renamed key is the same zone (the proposal).
  - When a zone is removed, then its stored state is dropped after saving, and its entities are removed (as today for the zone's inputs).
- **Size (estimate):** about 50 lines; 6 tests (clear an optional input, keys by number, a zone without a name refused, a key change refused in YAML, remove a zone, add a zone).
- **Built in 2026.12.1:** a cleared optional input is removed (`ha/test_forms.py::test_a_cleared_optional_input_is_removed`); the forms don't edit a zone's key, so a rename can't happen there; a removed zone's inputs go with it, and its stored state is dropped when the settings load (`core/state.without_removed_zones`, a `zone_removed` step in the trace; `core/test_state.py::test_a_zone_removed_from_the_settings_is_dropped_from_the_state`). **Built in 2026.12.3 (the zone keys, D-60):**
  - A new zone's key is `zone_<n>`, the next number; the forms never show or ask for a key, and the zone list shows names. `core/fields.next_zone_key`, `number_zones`.
  - The YAML step refuses a key that isn't one of the zones there, with the reason (to rename, remove the zone and add it again); a zone pasted without a key gets the next number.
  - Every zone needs a name, in the forms and the YAML step alike, and no two zones may share one (case and spaces ignored) or two that give the same entity ids ("Back yard" and "back-yard"): the names are what tell zones apart now. Malformed pasted zones (not a list of mappings, a key that isn't text) are refused with the reason.
  - A zone's entity ids are made from its name when it is first added (`switch.sprink_o_matic_zone_paused_back` for "Back"), so they stay readable; renaming the zone later keeps them, as Home Assistant does.
  - **Writer's defaults:**
    - A removed zone's number is never given again, so a new zone never takes its stored history. The highest number given is stored beside the settings (`zones_numbered` in the entry's options), and a number already in the settings counts too.
    - On a new entry, keys in pasted settings or in the defaults file are kept as written (settings copied from another install; there is no history to keep apart); zones without one are numbered. Installs from before keep their keys (no migration, D-59).
    - The YAML step still shows the keys: it is the stored settings, and the keys say which zone is which. Changing one is refused.
    - A name that gives no id (only symbols) uses the key in the entity ids instead.
    - The debug view shows a zone's key only for a zone removed since, whose name is gone.
    - Not covered: swapping two zones' keys in the YAML step (both are keys already there) swaps their histories; it isn't refused.
  - Tests: `core/test_fields.py::test_zone_keys_are_numbered_and_no_number_is_given_twice`, `::test_a_pasted_zone_without_a_key_is_numbered_and_a_new_key_refused`, `::test_two_zones_with_one_name_are_refused`, `::test_malformed_zones_and_a_missing_name_are_refused_not_a_crash`; `ha/test_integration.py::test_a_defaults_files_zone_without_a_key_is_numbered`; `ha/test_forms.py::test_zones_are_added_moved_and_removed` (numbered, id from the name, a name used twice refused), `::test_the_yaml_step_refuses_a_changed_key_and_numbers_a_new_zone`, `::test_a_removed_zones_number_is_not_given_again`, `::test_a_zone_needs_a_name`, `::test_the_zone_list_shows_names_not_keys`, `::test_the_yaml_step_refuses_a_key_that_isnt_text_and_names_giving_one_id`, `::test_a_zone_is_named_in_its_forms_title_and_a_name_giving_its_ids_twice_refused`, `::test_names_clashing_before_dont_block_saving_another_zone`, `::test_every_setting_has_a_form_field`.

<a id="f-226-every-setting-has-a-form-field-decided-d-42"></a>

### F-226 Every setting has a form field
- **Want:** I want to set everything through normal form fields, not by writing YAML.
- **Status:** Shipped 2026.12.1 (D-42); Configure opens on any stored settings, and plainer names (D-74): 2026.12.7; whole numbers stored as typed: 2026.12.10
- **Before (2026.12.0):** the settings were one YAML object (`ObjectSelector`); only the inputs were form fields. A typo was caught only as "unknown settings", and a time typed without quotes failed (X-13).
- **Rules:**
  - When Configure opens, then a menu shows the groups:
    - site;
    - tariff;
    - zones (add, edit, remove, reorder);
    - budget;
    - tank;
    - waits;
    - window;
    - soil probes;
    - inputs.
  - Each group is a form of typed fields: numbers with units and ranges, times as time fields, months as a multi-select, the tariff steps as rows.
  - When a field is saved, then it is checked at once and the reason shown under the field. The checks include those X-13 lists as missing before: `reading_day` 1–28, a tariff whose last block is `inf`, unique zone keys, the window resolving.
  - When I want to paste or copy all settings, then an "Advanced: edit as YAML" step keeps today's editor, with the same checks.
  - The prefill file stays, for first setup.
- **Size (estimate):** the largest of these: about 350 lines (one schema per group, the zone list, the tariff rows, the checks) and translated labels and help texts for about 60 fields in three languages; 25 tests (each group's round trip, each check, YAML and forms agreeing).
- **Decided (D-42):** Q-46 accepted as proposed: a menu per group, with YAML kept as an advanced step.
- **As built:** `core/fields.py` holds every setting as one table (path, group, kind, range, unit, required, the D-50 override mark; defaults read from the model). The forms, their checks and the simulator's dotted overrides (`fields.override`) come from it. The tariff rows and the twelve monthly numbers are text fields, one row per line. What a form refuses and what is stored is decided apart from the forms, in `settings_edit.py`, so the panel's settings view can use the same checks. Tests: `core/test_fields.py` (every setting in the table, each check, overrides), `ha/test_settings_edit.py` (each part taken or refused, and where), `ha/test_forms.py` (every setting reachable in a form, each group's round trip, the zones, a new entry by forms, the help texts).
- **Why a value is refused** is in Home Assistant's language everywhere. A problem carries its reason as a message, not as text, so the forms, the YAML step, the panel and the simulator say the same sentence.
  - The forms name the setting as its label does, and the zone by its name (F-225). The YAML step and the simulator name it by path, which is what is written there.
  - A number is refused with its whole range, not only the side it is past.
  - **One rule says what a setting may be** (`fields.read`): its type, range, length, words and shape are declared once, in its row of the field list, with the few checks across settings beside. The setup, Configure, Save, the panel, a paste and the simulator all ask it. It gives back the settings in the form they are stored in, which the model gets, and each problem with where it is. So whatever is pasted or stored is refused by its row and its path, never by an exception of Python's: a required setting left out or empty, an empty optional one, a section that is no mapping, a misspelt name. What it takes works in every plan and night, so nothing after it checks a setting again.
    - *Rejected: each reader deciding for itself* (as built first): one said what a page can show, one what stops the setup, one what Save refuses, and the model had ranges of its own. They disagreed on many settings, and what fell between them broke a plan or stopped the setup with nothing named. *A guard in each figure that a setting could break:* it has to be remembered at the next one.
  - **An empty value is refused** (writer's default) unless empty is a value of its own there, as for `tank.fill_lpm`, or `budget.summer_months: []` (the winter budget all year). The YAML step used to take `null` for any setting and store it. One stored so now stops the setup by name (below), where some made every night fail and some did nothing. Its form shows the default, and sending it is enough. *Rejected: reading it as left out,* as the forms do: in a file, a name with nothing after it is as likely a slip.
  - *Rejected: the model's own English text inside the sentence* (as built first), which was Python's for a setting left out; *paths in the forms too* (as built first), which a form shows nowhere; *an English detail beside the translated reason* (as the panel had), the same thing said twice.
- **Configure opens on whatever is stored** (since 2026.12.7). Until 2026.12.6 it loaded the settings first, so settings that stop the setup stopped it too, although the setup's repair sends the person there. They come from a file edited by hand, a damaged backup, or a newer release after going back.
  - **The rule: no stored settings or inputs, whatever they are, make the setup, Configure or the panel fail with an error, and each thing that can't be used is named.** It is held by tests made from the field list, not by a list of cases (below).
  - **What no field can show is left out** (`fields.usable`): a value of the wrong kind, a name nobody knows, a section or a zone that isn't one. The menu names each, with why and what was stored, until its part is taken; an unknown name has no part, so it is named until Save. A value left out can leave its part incomplete, which Save then names too: a window's edge without its time.
  - **What a field can show stays,** though refused: out of range, empty, a price lost. Save names it, as before. So does it name what is missing.
  - **A number is finite and has a range with two ends,** at every setting (`fields.FIELDS`; a budget goes to 1e12, a volume to 1e9 m³). Infinity and "not a number" are a wrong kind of value but in the last price step, whose end it is, so they are left out and named. A number out of its range stays in its field and Save names it. An area starts at 0.01 m² (writer's default): when every zone's is next to nothing, the number of waterings the budget pays has no end. A number nearer zero than 10^-9, at any setting, is read as 0, for the same reason.
  - **What a page tells of the settings as a whole** (the window over the year, the coverage, the plan before and after a change) isn't told while one of them is refused: it never keeps a page from opening.
  - **All that is refused holds the watering** (`fields.unusable`; up to 2026.12.9, and when no settings that worked are kept, it stops the setup; D-93), every fault named at once by a repair: a value of another kind, one out of its range, one that is empty, or must be given and isn't, two that contradict each other, a name nobody knows, a part of another shape, two zones with one key, an input that isn't an entity. Many of them used to load, and then broke a plan, the panel (which stayed on "Loading…") or a night, some with nothing named. What is inside a part of another shape can't be read, so that part is named and not what it lacks.
    - **Three of the settings' own values are refused and load all the same** (`Problem.loads`), because an earlier release's forms stored them and they work: a price lost (F-061), a flow estimate under the minimum that came later (down to 0.00005 L/min), and two zones with one name. Save names them.
    - **What takes more than the settings to tell loads too,** though the forms refuse it, as they did before: a tank with nothing to count it or a meter without its place or its zone's estimate (they need the inputs), a window that is empty all year or runs into the next night (the calendar), and two zone names that make one entity id (Home Assistant).
    - Whatever is accepted loads, however it is written: text for the tariff's rows, a month alone, a number in quotes.
    - *Rejected: loading a number out of its range* (up to 2026.12.6): which ones are harmless isn't known, and a window's offset of 10^8 minutes made one plan step through 190 years. *Watering on with such a value and telling it beside. The default for an empty value* (F-236): a limit the owner believes is set would silently be another.
    - **A plan is bounded on its own account too:** it steps through two days at most, whatever its window's end (`state.LONGEST_NIGHT`).
  - **A problem knows where it is** (`Problem.place`: the names and the places in lists that lead to it), beside the path it is told by. Two zones copied by hand share a path, so by it alone the wrong one's value was taken out. *Rejected:* a path with the zone's place in it, which would be shown to people; finding the value again by trying each zone.
  - **Nothing stored changes until Save,** which stores the settings without what was left out. The entry reloads and the repair goes. An input that was left out and is needed is asked for by Save. One whose name this release doesn't know is no reason to refuse.
  - **A zone without a key,** or with one that isn't text, is only spaces or is another zone's (a zone copied by hand: the first keeps it), gets the next number, so its values can be seen; its entities are chosen again. So does one that is text no form has ever given (a capital, a hyphen, a space or a dot in it), which the YAML editor of 2026.12.0 took and releases up to 2026.12.6 load. *Rejected: loading it still,* since a dot or a space breaks the path its settings are told by, and one rule for a key is easier to hold than two.
  - **Every refusal says where and why** (`Draft.says`): the setting's or the input's name in the forms, its zone's, and the reason; for an input of the wrong kind, the kinds it takes.
  - **A value is emptied after the others are set** (`fields.emptied_last`). A window edge emptied of its clock time on the way to a sun event became the default edge, whose 00:05 then stood beside the event, and the form refused the two. Left with neither, the edge gets the default one's (00:05, or sunrise), and keeps the offset and the limit sent (`fields.fill_edge`): the form always sends the offset it shows.
  - **The panel** shows settings that load, so little is left out there; when something is, its Save asks first, with the same sentence.
  - The inputs are read the same way, by their shape only: an entity that is gone, or of another kind, is shown in its field. An input's name this release doesn't know is never read, whatever is stored under it.
  - **Writer's defaults. Rejected:** *Configure opens empty, or on the defaults, when the settings don't load,* which loses every good value for one bad one; *leaving out the whole group a bad value is in,* the same on a smaller scale; *leaving out the bad values without a word,* as Save would then lose them unseen; *a form of its own to repair with,* a second way to edit the same settings; *the setup itself leaving out what it can't use and watering with the rest,* because a garden mustn't water by settings nobody chose; *a backup of what was left out,* since the menu shows it and the entry keeps it until Save.
  - **Tests:** `tests/damage.py` makes the shapes from the field list and the inputs' table: every kind of wrong thing (the wrong type, empty, spaces, null, not finite, missing, nested, in a list, one part too high or low, a name nobody knows, and all of it in a zone copied by hand) at every place, and several at once. A setting added to the list is covered with nothing to write. Each number gets every size, from just past each end of its range to 10^15 and 1e308, either sign; each list, too few and too many. `core/test_damage.py` puts all of them through every reader and checks that nothing raises, that the setup, Configure and Save name the same faults, each where it is, and that every other value stays; and that whatever loads has its next night and one forced now planned, begun and told, in January, June and December, against the clock. `ha/test_damage.py` puts them through the setup, a night, the panel, the diagnostics and every page of Configure, one in twelve on a usual run and all with `EVERY_DAMAGE=1`. Besides, `core/test_fields.py` (known and unknown names repeated and misplaced at every depth, against the clock; infinity, "not a number" and 1e308 at every number), `ha/test_stored_settings.py` (wrong values put right and saved, and every page on a number nothing has), `ha/test_panel_settings.py::test_a_save_asks_before_it_loses_what_it_cant_read`.
- **See F-232 (decided in part, D-45):** the panel is the main way to edit settings once its settings view (stage 4, merged) ships; these forms stay, generated from the same field list as the panel's, not written by hand.

<a id="f-227-water-supply-a-tank-or-unlimited-decided-d-60"></a>

### F-227 Water supply: a tank or unlimited
- **Want:** the owner's words: "we should have it, like a tank option and a no limit option, if tank, then support a size and a filling flow rate, with a sensor or hardcoded, and also a tank sensor".
- **Decided (D-60):** "this should be a setting yes, and in my case the tank is filled from mains, but the thing is that the pump is faster than mains, more flow; existing installs dont matter, but default to unlimited", then "the tank can have: a level sensor; a flow sensor from other place that tells us when its filling (and speed), and we know its full when no flow; or a hardcoded sensor of estimated flow and we calculate".
- **Status:** Shipped 2026.12.4 (D-60, D-61), with the writer's defaults below. The meters (F-214) were built after it. The coverage warning (Q-73) is split by D-61: a settings check, built with it (below); the nightly warning stays with F-228. D-62 makes the settings check a repair too, while the saved settings fall short: saving a form past its warning dismisses it at once (the panel's dismissed list); short with no form saved, or in a new entry, it is an active repair. Tests: `ha/test_warnings.py::test_a_new_entry_short_of_coverage_is_warned_from_day_one`, `::test_coverage_short_without_a_save_is_an_active_repair`, `ha/test_forms.py::test_a_tank_or_window_short_of_the_hottest_day_is_warned_once`.

#### As built: writer's defaults
- **Where the sensors are picked:** with the other entities, in the inputs step, as `entities.tank_level` and `entities.tank_fill` (the spec's `tank.level_entity` and `tank.fill_entity`): the settings hold no entity ids, and the inputs table gives each its help text, age limit and fallback (F-223).
- **"A tank needs a level, a flow or a rate"** is refused where both the settings and the inputs are known: at the inputs step (a new entry, and the YAML route) and at **Save**. A tank without its size is refused at the tank form, and stored settings with one don't load.
- **The fill flow sensor's staleness:** like the level, silent for 6 hours or unavailable. A flow sensor that reports only when it changes may read 0 for hours on a full tank: it then goes stale, and the count holds; if it had shown water since the last run, the tank is full. That silence alone isn't a failure (F-071); once it is one, the fixed rate counts. **Changed in 2026.12.5;** before, the fixed rate counted at once.
- **A new install with a fill flow sensor starts full,** as with a fixed rate: the flow says nothing until the next refill, and a float keeps the tank full meanwhile. With a level sensor alone, its first report sets the count.
- **A tank added later** (an unlimited supply changed to a tank in Configure) follows the same rule at its first minute: never known, it starts full with a fixed rate or a fill flow sensor; with a level sensor alone, its first report sets it.
- **A run and the level sensor:** a run is booked when it ends. Only its part after the level last moved comes off the count (a report that moved already saw the rest; a stuck one that keeps reporting saw none of it), and only those minutes count towards the 10 minutes of the freeze test. A known limit: a stuck sensor that keeps reporting puts the count back to its value after a run shorter than those 10 minutes, so up to 10 minutes of runs can be missed before it is no longer trusted.
- **The replays** (the simulator, F-217, and budget versus need, F-228) don't read the tank's sensors. A tank with a fixed fill rate starts full and refills at that rate, whatever counts the real one; with no float band, as soon as water is drawn (F-071). Without a rate they leave the tank out, as an unlimited supply, and the simulator's report says so. One rule (`tank_refills`) decides it, for the coverage check too. *Rejected (built first, in the simulator since 2026.12.4): a tank that starts full and never refills;* it emptied once and nothing was watered after. **Changed in 2026.12.5.** *Open:* replaying a level or fill flow sensor from its recorded history.
- **Existing installs (D-59):** stored settings with a tank but no `supply` load as an unlimited supply: the tank, its reserve and its wait no longer count, with no message. Set `supply.type: tank` on such an install.
- **The house's draw** counts from the count's last known moment: full, or the level's last report (the level sees the house's use).
- **"Didn't move"** is the same reading reported again; any change, up or down, counts as moving. The 10 minutes are the real runs booked since the level last moved; they start again when the next night begins. A level whose next report isn't due yet, by its own habits, isn't frozen. A frozen one is trusted again as soon as it reports something else, or, once the next night began or after it was out, whatever it reports; one that reports so seldom that the tank may have filled up in between is believed near full too. **Changed in 2026.12.5;** before, it wasn't trusted for the rest of the night, whatever it said.
- **A dry run's own tank (F-072)** is calculated only, from the fixed rate: a reading of the real tank would undo what it drew on paper. With a sensor and no fixed rate it is left out, as an unlimited supply. In Live, tonight's plan starts from the real count, and without a fixed rate assumes no refill.
- **The Tank sensor's attributes:** `source` is `level`, `flow`, `rate` or `none` (only the runs and the button); `calculated` is a separate `true`/`false`, so `source` always says which way counts; `fill_lpm` with `fill_from` (`flow` while the sensor reads a refill, `rate` for the fixed one).
- **The trace:** with an unlimited supply, each pass step reads "no tank" (input `tank`), and its text "no tank" where it gave the tank's litres.
- **Units:** a level in litres or another volume Home Assistant reports (m³, gal, ft³, CCF), or in %; a flow in L/min or another flow (L/h, L/s, m³/h, gal/min, …). Another unit reads as unavailable.
- **Changing a tank to unlimited:** the Tank sensor and the **Tank full** button are no longer provided; Home Assistant lists them as such until they are removed by hand.
- **The settings coverage check (D-61, decided; its details are the writer's, listed in D-61):** saving the tank or the window works out an average day of the hottest month (`core/coverage.py`): the zones' need (crop factor × the month's normal ET0 × area) against the window alone, or the window and the tank (full above its reserve, plus `fill_lpm` over the window, less the house). Below 100%, the form says once which: "the window is too short" or "the tank fills too slowly"; the same settings sent again are kept. Dismissed, the repair (D-62) comes back when coverage is 10 points or more below the figure it was dismissed at; at 100% it leaves the dismissed list (`coverage.follow`). Tests: `core/test_coverage_settings.py`, `ha/test_warnings.py::test_a_dismissed_coverage_warning_comes_back_10_points_lower`, `::test_coverage_at_100_leaves_the_list_and_99_is_a_new_warning`, `ha/test_forms.py::test_a_tank_or_window_short_of_the_hottest_day_is_warned_once`.
- **The pinned AI-instructions tank row** (F-212's reviewed text) changes with it: it now tells the AI about the supply type and the three ways to count a tank; its test checks for "unlimited" in place of the "No tank at all" workaround.

#### Up to 2026.12.3
- **There is always a tank.** `tank.capacity_l` is required: settings without it don't load. No setting says "no tank", and leaving the size empty doesn't mean "no tank":
  - with no `capacity_l` at all, the settings don't load (a required argument is missing);
  - with `capacity_l: null`, the settings load, and the tank's arithmetic then fails as soon as the tank has been counted full: after the Tank full button or, with `fill_lpm` set, from install (X-14).
- **No tank at all:** a workaround, untested: a very large `capacity_l`, `house_on_tank: false`, a small `float_band_l` and a large `fill_lpm`.
- **Size:** `capacity_l`, with `reserve_l`, `house_on_tank` and `house_lph` (F-034).
- **Fill rate:** a fixed number only, `fill_lpm`, used with `float_band_l` to assume the float's refill (F-071). No sensor.
- **Level:** no sensor. The tank is reckoned (F-070, D-11): full by the Tank full button, minus every booked run and the house's assumed use.
- **Refills from a meter:** a supply meter can tell refills (F-073). Not wired in 2026.12.0; built since, with F-214.

#### Rules (decided, D-60)
- **Supply type**, one setting: `tank` or `unlimited`, **default `unlimited`** (Q-54). A new entry needn't choose.
- **No migration:** existing installs aren't handled (D-59's standing rule).
- **Unlimited:**
  - no tank count, no tank wait and no reserve;
  - runs are bounded by what is owed, the window and the block maximum (F-204, D-42);
  - the long wait after each block stays (F-033, F-204);
  - the Tank sensor and the Tank full button are not created; the trace's `tank` step reads "no tank".
- **Tank:**
  - the size, `capacity_l`, is required and above 0;
  - `reserve_l`, `house_on_tank` and `house_lph` as today;
  - **at least one of these is required,** and the form refuses a tank with none: a level sensor, a fill flow sensor, or a fixed estimated fill rate (below);
  - `float_band_l` for the calculated refill; empty or 0: the tank refills as soon as water is drawn (F-071). So it is too once a level or fill flow sensor failed.
- **Which one counts (writer's defaults, accepted):** the level sensor first, then the fill flow sensor, then the fixed rate. When the level sensor is stale or not trusted, the flow sensor counts. When none counts, the count holds until the sensor failed, and then the fixed rate counts (F-071). **Changed in 2026.12.5;** before, the fixed rate counted at once.
- **Tank level sensor** (`tank.level_entity`):
  - in litres, or in % of `capacity_l` (read from the sensor's unit);
  - while it is fresh, the tank's level is the sensor's reading; the count is set to it at every reading, and booked runs are still taken off between readings;
  - **stale (Q-55):** unavailable, or no report for 6 hours;
  - **frozen (Q-55):** when a zone ran 10 minutes and the level didn't move, it is not trusted until it reports something else (for the rest of that night up to 2026.12.4);
  - stale or frozen: the fill flow sensor counts, else the count holds until the sensor failed and the fixed rate counts (F-071), carrying on from the last good reading, and the tank is marked as calculated (F-224);
  - with it, the Tank full button is a fallback only, and a sensor that contradicts it is ignored until the tank's settings are saved (F-071).
- **Fill flow sensor** (`tank.fill_entity`), in L/min:
  - it says whether the tank is filling, and how fast: while it reads at or over the refill rate (`refill_lpm`, F-073), the tank is filling, and the litres it reports are added to the count; the waits use its reading in place of the fixed rate;
  - **full when the flow stops,** but only after a refill was flowing and then stopped while the sensor stayed available (writer's default, accepted). A mains cut that drops the sensor to unavailable falls back to calculating;
  - unavailable or stale: the count holds until it failed, and then the fixed rate counts; without one it holds on (F-071, F-224);
  - it reuses F-073's refill code, built with the meters (F-214, Q-56).
- **Fixed fill rate** (`fill_lpm`): the estimated rate, calculated as today (F-071).
- **Settings:** `supply.type` (`tank` / `unlimited`, default `unlimited`); `tank.level_entity` none; `tank.fill_entity` none; the rest of `tank.*` as today. A tank needs at least one of `level_entity`, `fill_entity` and `fill_lpm`.
- **Shows in:** tank sensor attributes `source` (`level` / `flow` / `rate` / `none`), `calculated`, `fill_lpm`, `fill_from`; trace `tank`.
- **Tests:**
  - `core/test_tank.py::test_unlimited_supply_never_waits_for_the_tank`, `::test_the_fill_sensor_marks_a_refill_and_adds_its_litres`, `::test_the_flow_stopping_is_full_only_after_a_refill_while_available`, `::test_a_silent_fill_sensor_holds_the_count_until_it_failed`, `::test_the_level_sensor_sets_the_count`, `::test_a_level_or_a_flow_in_another_unit_is_converted`, `::test_a_level_silent_for_6_hours_is_stale`, `::test_a_level_that_doesnt_move_while_a_zone_runs_10_minutes_is_not_trusted_until_it_does`, `::test_the_level_wins_then_the_flow_then_the_count_holds`
  - `core/test_tank.py::test_a_level_that_moves_during_a_run_stays_trusted_and_the_run_is_not_taken_off_twice`, `::test_a_tank_added_to_an_unlimited_supply_starts_full_like_a_new_install`, `::test_a_replay_counts_only_a_tank_it_can_refill`, `::test_a_stuck_level_that_keeps_reporting_has_the_run_taken_off_then_is_not_trusted`
  - `core/test_settings.py::test_a_tank_without_a_size_is_refused`, `::test_the_supply_is_unlimited_by_default`
  - `ha/test_integration.py::test_unlimited_creates_no_tank_entities`, `::test_a_tank_level_in_percent_sets_the_count_and_says_so`
  - `ha/test_forms.py::test_a_new_entry_defaults_to_unlimited`, `::test_a_tank_needs_a_level_a_flow_or_a_rate`
- **Owner's decisions:** D-60 (Q-54–Q-56).

<a id="f-229-rain-detected-per-zone-parked-a-note"></a>

### F-229 Rain detected per zone
- **Want:** the owner's words: "leave a note for maybe accounting for rain detected by zone, if the sensor is part of a zone (else use forecast)."
- **The note:** a rain sensor may sit inside a zone's spray. The integration could know which zone the sensor belongs to and account for what it detects per zone, telling our own water from rain. Where no trustworthy sensor applies, it would use the forecast.
- **Status:** Parked 2026-12-17: kept as a note, not designed. D-35 (F-036) already stops the spray from making a night wait.

<a id="f-235-soil-type-and-sprinkler-type-for-suggestions-only-decided-d-60-not-built"></a>

### F-235 Soil type and sprinkler type, for suggestions only
- **Want:** the owner's words: "should we have a soil type selector for the entire integration, so we can give better suggestions??? only for suggestions, not because it might do anything differently", then "yes".
- **Status:** Decided 2026-12-20 (D-60). Shipped 2026.12.5.
- **Rules:**
  - **Soil type:** one general value, with an optional per-zone override; a zone left empty follows the general value (D-50's rule). Clay, clay loam, loam, sandy loam or sand.
  - **Sprinkler type:** per zone, spray or rotor.
  - Both are optional and unset by default.
  - They feed help-text suggestions only: the block maximum (F-204), the soak wait (F-033), later the doses (F-020).
  - **Unset shows the whole table** below. **Writer's default:** with the soil set, its row; with the sprinkler type set too, that one figure.
  - They never change what the integration does: no rule reads them.
- **The table (D-60, Q-58):** typical maximum run times before a soak, on flat ground, for spray heads that give about 38 mm/h (1.5 in/h) and rotors that give about 25 mm/h (1 in/h). Longer at a lower rate, shorter on slopes. The page and the manual state both rates. The soak between: 30–60 minutes, at least 60 on clay.

| Soil | Spray heads | Rotors |
|---|---|---|
| Clay | 6–8 min | about 13 min |
| Clay loam | about 12 min | about 19 min |
| Loam | about 15 min | about 27 min |
| Sandy loam | about 18 min | about 33 min |
| Sand | about 26 min | about 60 min |

- **Where each figure comes from** (`core/soil.py` has it beside each):
  - **[A sprinkler maker's cycle-and-soak guide](https://support.rachio.com/en_us/cycle-and-soak-features-for-rachio-irrigation-devices-r1_FwL1Kw.md): every figure but one,** its flat-ground rows at 1.5 in/h (spray heads) and 1 in/h (rotors).
  - **[A city's cycle-and-soak page](https://www.friscotexas.gov/1157/Cycle-and-Soak): the 6 of clay's 6–8,** no more than six minutes for a spray zone on the city's clay. It gives neither slope nor rate.
  - **[A runoff leaflet of the Texas A&M AgriLife Extension Service (AGEN-PU-218, PDF)](https://www.heathtx.com/wp-content/uploads/2023/04/preventing-runoff-with-cycle-and-soak-irrigation.pdf): the soak,** 30 to 60 minutes, at least 60 on clay. The guide's own minimum is 30.
- **Where they differ:** the leaflet's table, for flat ground at the same rates, is shorter on clay, and longer on loam and on sand up to its limit of 60 minutes. It has only three soils. Its graphs, for clay and sandy loam, agree with the guide (about 8 and 13 minutes on clay). The guide is used throughout, since it has all five soils. On clay, the shorter figure is the safer one.

| Soil in the leaflet's table | At 1.5 in/h | At 1 in/h |
|---|---|---|
| Clay | 5 min | 7 min |
| Loamy | 24 min | 35 min |
| Sandy | 47 min | 60 min (its limit) |

- **Corrected 2026-12-23:** rotors on clay loam said 20 and on loam 25 (D-60). No source that could be read gives those, so both now follow the guide: 19 and 27. [A city's watering guide](https://bozeman.net/home/showpublisheddocument/6901/638584474561200000), also listed in D-60, couldn't be read and is no source of any figure.
- **Settings:** `site.soil` none; per zone `soil` none (the override) and `sprinkler` none. All three under Advanced (writer's default): they change nothing the integration does.
- **Shows in:** the top of the Waits page, in Configure and in the panel's settings, in English or Spanish; the manual's [blocks page](../manual/blocks.md#suggested-longest-passes-by-soil).
- **As built (writer's defaults):**
  - **The suggestions stand above the page's fields**, not inside the help of the block maximum and the soak. A help text is a fixed translation, the same for everyone, and it is closed until asked for; the page's own sentences follow the settings, as the window page's do.
  - **Each zone with a soil has its line,** its own soil or the general one: the soil's row, or one figure when its sprinkler type is set. While any zone has no soil, the whole table follows.
  - **The doses** get no suggestion yet (F-020).
  - `core/soil.py` holds the table and makes the sentences, from the stored settings. No other module reads the two settings, and a test replays the same days with and without them.
  - **The site's distance warning** (F-222) is no longer said again when the site is as far from Home Assistant's location as before: setting only the soil would have repeated it.
- **Rejected:** filling in the block maximum from the soil: the owner wants suggestions only.
- **Tests:** `core/test_soil.py`; `ha/test_forms.py::test_the_waits_form_suggests_runs_by_soil`; `ha/test_panel_settings.py::test_soil_and_sprinkler_types_only_change_what_the_waits_page_suggests`.
