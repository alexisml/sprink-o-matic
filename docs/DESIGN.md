# Sprink-O-Matic design

The decisions behind the integration: what was chosen, what else was weighed and why it lost.

- The owner asked for the conversation to be recorded, not only the outcome.
- Feature ids are in [FEATURES.md](FEATURES.md); the structure is in [ARCHITECTURE.md](ARCHITECTURE.md).

Contents:
- [Decisions](#decisions) (D-nn)
- [Open questions](#open-questions) (Q-nn)
- [Code vs docs disagreements](#code-vs-docs-disagreements) (X-nn), as found at 0.6.0; the code wins
- [Changelog](#changelog-of-design-decisions)

## Decisions

### D-01 A custom integration, not YAML, AppDaemon or the controller's firmware
- **Chosen:** a Python custom integration with its own storage and entities, and zero YAML automations for its own job.
- **Weighed and rejected:**

| Option | Why not |
|---|---|
| A YAML package (drafted first) | Well over 100 helper entities and around 200 Jinja templates for one job. The replays couldn't share the logic. State sat in helpers anyone can edit. Its tests only rendered templates. |
| AppDaemon | Another runtime to keep alive. Entities without unique ids. Config in its own YAML. |
| pyscript | Not plain Python, hard to test outside HA, settings would still be helpers. |
| Logic in the controller's firmware | The device has no weather, forecast, history, cost or tank data. It keeps only its safety limits. |
| A blueprint, or `python_script` | No own state, storage or tests. |

- **Features:** all.

### D-02 Our own balance; Smart Irrigation only as a test oracle
- **Chosen:** our own hourly FAO-56 balance. Smart Irrigation's pure ET code is run offline next to ours in `tests/oracle/` (MIT notice kept).
- **Weighed:**
  - (a) use it as the balance engine;
  - (b) run both and compare live;
  - (d) fork it.
- **Why:** it fits exactly one idea (the per-zone bucket). Money, shares, backing off, the tank, waiting inside the window and the dose band are absent, and its runner can't call our controller's action. Its fast release pace and breaking changes would mean re-checking our numbers each release.
- **Reversal recorded:** an earlier plan said "both, in parallel". The owner later installed it live, separately, in "calculate only" mode. The integration doesn't read it.
- **Features:** F-002.

### D-03 A pure core and a thin HA layer
- **Chosen:** every rule lives in `core/`: no HA imports, no I/O, standard library only. The HA layer reads, calls, stores and shows.
- **Why:** the replays, the plan and the tests run the very same code as the live night, and it can be tested without HA.
- **Enforced by:** `test_source_rules.py::test_core_is_pure`.
- **Features:** F-104.

### D-04 Single choke points for valves and messages
- **Chosen:** only `actuator.py` may move a valve and only `notifier.py` may send. Both refuse unless the mode is Live **and** the build offers Live.
- **Why:** a dry run or a bug elsewhere cannot water or notify by accident. One place to review.
- **Enforced by:** `test_single_choke_points`, `test_the_gates_stay_shut_outside_live`.
- **Features:** F-055.

### D-05 One mode select; installed Off; the mode survives restarts
- **Chosen:** one select (Off / Dry run / Live). The entry is created in Off. After a restart the mode is exactly what it was; coming back in Live says so once.
- **Rejected:**
  - two booleans (the YAML package's);
  - a "back to Off after restart" option. It was proposed, and the owner chose instead to rely on the controller's own hardware limits as the safety net.
- **Features:** F-057, F-080–F-082.

### D-06 Hourly ET0, ASCE coefficients
- **Chosen:** FAO-56 Penman-Monteith hourly (Eq. 53), with ASCE-EWRI's Cd (0.24 by day, 0.96 by night) as the default. FAO-56's 0.34 is kept for checking against the published example.
- **Rejected:** daily ET0, because the night needs hour-level dryness and the station is hourly.
- **Recorded difference from Smart Irrigation:** at sunrise and sunset hours we clamp the solar angle to the horizon, as ASCE does. Over a year this gives about 2.5% more ET.
- **Features:** F-002.

### D-07 A dose that follows the deficit, inside a band
- **Chosen:**
  - due at a mark;
  - dose = deficit clamped to [min, max];
  - never two nights running;
  - a watering only "counts" once the day's real runs reach a minimum dose.
- **Rejected:**
  - Smart Irrigation's "refill to zero, capped only in time";
  - a fixed nightly target. It was parked as "other dose policies" (F-218) and is now being revisited by design E (D-23).
- **Features:** F-004, F-005, F-020.

### D-08 Money is what irrigation adds to the bill
- **Chosen:**
  - irrigation's cost = bill(house + irrigation) − bill(house);
  - a monthly ceiling by season, plus a 12-month ceiling, each planned to a margin below;
  - 12 months counted from install, from zero, with no backfill.
- **Rejected:** pricing irrigation at an average rate, which misses the block steps that make the last m³ expensive.
- **Features:** F-060, F-061.

### D-09 Money shares between zones, as ceilings
- **Chosen:**
  - each zone owns a share of the month's litres, with other shares on an extreme dry spell;
  - a paused zone's share goes to the others;
  - in the last week the first zone may use the leftovers;
  - advice, never automatic pausing.
- **Status:** shipped. **Design E proposes removing it** (D-23, F-202).
- **Features:** F-062, F-066, F-067.

### D-10 Pacing ("care") rather than hard stops
- **Chosen:** when the money pays fewer waterings than the month asks, raise tonight's due mark so the affordable waterings spread out, never past a floor.
- **Rejected:** watering until the money runs out, then nothing.
- **Care levels:** Strict, Normal, Relaxed, No brakes and YOLO set how cautious the estimate is.
- **Features:** F-064, F-065.

### D-11 A reckoned tank, no level sensor
- **Chosen:**
  - count the tank: full by a button, minus bookings and the house's assumed draw;
  - an assumed float refill (band + rate) until a meter sees refills;
  - a pass uses only what is above the reserve;
  - while it refills, wait for a whole pass.
- **Rejected:** buying a level sensor first.
- **Features:** F-034, F-070–F-073.

### D-12 Estimated flows allowed, and always flagged
- **Chosen:**
  - no meter for now; the user enters an estimated L/min per zone;
  - an estimate is refused where a meter covers the zone;
  - everything derived from it is flagged "estimated";
  - a zone with no flow at all never waters;
  - one `water.py` holds every source, so a pump power meter later is one more source.
- **Features:** F-021, F-022, F-214.

### D-13 The night is a resumable minute-level state machine
- **Chosen:** a decision at the window's start, then one pure `step` a minute that waits or opens the next pass. All of it lives in a stored `NightState`, so a restart mid-night carries on.
- **Rejected:** a single pass at the start with a skip when conditions are bad (Smart Irrigation's way). Waiting inside the window rescues nights a start-time skip would lose.
- **Features:** F-030–F-041, F-056.

### D-14 Wind is a wait, with limits as options
- **Chosen:** re-check before every pass (10-minute mean and gust; unknown counts as windy) and wait. The limits are options, not constants.
- **Recorded finding:** a replay of more than 400 nights showed nights are mostly calm or windy right through, so waiting rarely saves a night. It was kept because it costs almost nothing.
- **Features:** F-035.

### D-15 Rain forecast hold, bounded
- **Chosen:** hold when the probability-weighted 48 h forecast is at least a skip mark **and** at least half the deficit, at most N nights in a row.
- **Recorded finding:** over a year of history the skip mark between 1 and 4 mm made no difference, because the half-the-deficit test decides. The probability weighting is untested on history, since no forecast probabilities are archived.
- **Features:** F-007.

### D-16 A pause after every pass; the tank stays its own wait
- **0.5.0:** the owner asked for "each pass needs a wait after. Like always. This must be a setting". The result is `soak_min`: after every pass of any zone, 0–120 minutes, 0 = off. It overlaps other waits (the longer counts) and is shared by the plan, the night and the replays.
- **0.6.0:** the owner then asked for "a configurable minimum, and a way to make it proportional to previous run (to wait for fill)". Shipped: pause = max(minimum, factor × the pass's minutes).
- **Recorded discussion:** should "proportional" stand in for waiting for the tank? No:
  - A time factor ignores whether the float has opened. After one pass that draws less than the float band, no refill has started at all.
  - "Refill what the last pass drew" is already the tank wait, which checks the reckoned tank itself.
  - So the effective pause is the longest of minimum, proportional and tank, each named in the trace.
  - Recommended factor: 0, unless longer passes should soak longer for the soil's sake.
- **Features:** F-033, F-034.

### D-17 No overlap or cross-credit setting for picking splits
- **Decided 2026-12-17 (owner):** one zone's sprinklers wetting another matters only for the owner's own arithmetic when choosing numbers, "not for what the integration counts or does".
- **Conflict:** `Zone.overspray_to` / `overspray_pct` (F-023) has existed since B2, with default 0. See Q-10.
- **Features:** F-023, F-200–F-207.

### D-18 The trace is written by the code that decides
- **Chosen:**
  - the planner and the night emit `Step`s as they run;
  - every check is evaluated, even after the deciding one, and marked `would_…`;
  - every step carries its outcome in words;
  - the night-level picture comes first: objectives, money distribution, split, weather, window;
  - English only;
  - excluded from the recorder; under 16 KB (rules deduplicated, the night's part capped at 25 steps plus the end).
- **Rejected:**
  - a separate explainer that re-derives the reasons, because it would drift;
  - short-circuiting at the first "no". The owner: "when no, you just don't check but don't even say anything else, not fully clear".
- **Invariant:** the decision itself didn't change. It was checked by comparing old and new planner outputs on 40,000 random cases.
- **Features:** F-092.

### D-19 English code and entity ids; languages as data
- **Chosen:**
  - all code, keys, options, logs and the trace in English;
  - entity ids set explicitly in English so they don't follow HA's language;
  - names translated (en, es, es-419);
  - logbook sentences from `messages/<lang>.json`.
- **Rejected:** ids built from translated names. They change with the language and break dashboards.
- **Features:** F-093, F-097.

### D-20 No house values in the code
- **Chosen:**
  - places, tariff, zone sizes, money, tank and entity ids come from the options;
  - a local defaults file, if present, prefills them.
- **Why:** so the same code serves any garden.
- **Features:** F-099, F-104.

### D-22 The plan is the decision plus the same simulation
- **Chosen:** every hour, decide (without touching memory) and run the same `simulate` the replays use, calm, on the tank as reckoned now. The night's real decision replaces it at the window's start.
- **Rejected:** a separate estimate formula. It would disagree with the night.
- **Features:** F-090, F-068.

### D-23 Zone split, priority and night cap: design E (PROPOSED)
- **Status:** proposed 2026-12-17. **Not decided.**
- **The problem:** a dry-run night planned far more water for one zone than the owner wanted, while the other zone, a hair under its due mark, got nothing. The owner's own hand-set night had been a fixed total split between the zones, in short passes with a wait after each.
- **The conversation, in order:**
  1. **Design A:** per-zone caps through the existing `dose_max_mm`. Values only. Rejected as the long-term answer: no total cap, priority is just list order, and "not two nights running" halves a capped zone's rate.
  2. **Design B:** one night allowance split by a **share** per zone, with **priority** deciding shortages. First recommendation.
  3. The owner: "share itself might be dumb, as it competes with priority and the integration math". Analysis: share and priority both answer "who gets less", and the month's share and a night share would drift apart.
  4. **Design D:** no share. Split by need in proportion, bounded by caps. Finding: under a lasting shortage, a need-proportional split settles at the ratio of each zone's per-night cap × area, so the per-zone cap becomes a share in disguise.
  5. The owner: "with a max total, priority would have defined the share i did, approx".
  6. **Design E**, now the lead: a total night cap in minutes plus a **priority weight** per zone (equal by default) that only splits a **shortage**.
     - When there is enough, everyone gets their need.
     - Leftover from a zone that needs less goes to the others by weight.
     - A part too small for a minimum watering drops out.
     - A nearly-due zone joins a night another zone opened.
     - Shares are removed and the month's money becomes one pool.
     - Example: priorities 7 : 3 on a 40-minute cap give 28 / 12 minutes; equal gives 20 / 20.
  7. **Design C** (zones alternate pass by pass, so a cut-short night keeps the split) was parked (F-208).
- **Bad cases recorded for E, and their answers:**
  - Very little available slices into pointless passes → minimum-part rule, with a `strict` option as fallback.
  - A shortage that starts mid-night (wind) still follows sequence order → C later.
  - Weights ignore thirst → offered "priority × need" as an alternative.
- **Features:** F-200–F-208.

### D-24 Another valve opening during our pass stops the night (B4)
- **Decided 2026-12-16:** close ours, stop the night with its own reason, no resuming; the next night tries again. Between passes the "busy" wait stays. Dry run is unchanged.
- **Rejected:** waiting it out mid-pass and resuming.
- **Features:** F-211.

### D-25 The irrigation window may cross midnight and follow the sun (requirements)
- **Decided 2026-12-17 by the owner:** "it should support going from one day to the other; also, start and end based on sunrise and sunset, and with offsets".
  - A window may start on one day and end on the next.
  - Start and end are each a clock time, or sunrise or sunset plus a signed offset in minutes.
- **Settles** Q-14 (crossing midnight follows from the edges, no separate switch), Q-15 (each edge picks its own event, instead of one sun rule for the window) and Q-16 (a daytime window is any window whose edges say so; no extra guard). **Supersedes** Q-21: the old settings are migrated into the new shape (F-220).
- **Rejected:**
  - One sun rule for the whole window (before sunrise / after sunset / both / none): it can't say "2 h after sunset to 30 min before sunrise".
  - An explicit "crosses midnight" switch: the end is the first end event after the start event, so the crossing follows.
  - A second window a day (see F-220, "Why one window a day").
- **The design is not decided:** F-220 is Proposed.
- **Features:** F-220, F-001.

### D-26 Keep our own engine; the dryness source becomes a per-zone choice
- **Decided 2026-12-17 by the owner** ("yes, add it as proposed"): the engine stays our own. Each zone's dryness may come from our hourly balance (default), another integration's water-balance sensor, or soil moisture probes. Ordinary soil moisture probes reporting a percentage are in scope, possibly several per zone.
- **Weighed:** building on Smart Irrigation as the engine (D-02 (a), again). Rejected for the same reasons: the money, the tank, the night and the dose band would still be ours. Reading its per-zone balance as one possible source gives what it does well, without depending on it.
- **Added the same day by the owner:** "we need to have the ability to support sensors like that to enhance our calculations". Probes enhance the own calculation: they reset, nudge and calibrate the balance, and tune its settings over time. They are neither only an on/off gate nor a wholesale replacement. The gate (F-006) and an external balance stay as simpler modes of the same concept.
- **Rejected:** probes replacing the balance (they see one spot, on an uncalibrated scale); probes only as a gate (wastes what they measure).
- **The design is not decided:** F-221 is Proposed.
- **Features:** F-221, F-002, F-006.

## Open questions

All are for the owner unless marked.

| Id | Question | Suggested default | Features |
|---|---|---|---|
| Q-1 | Design E: night cap, total for all zones | a number of minutes, e.g. the last hand-set night's total | F-200 |
| Q-2 | Design E: priority weights per zone | the last hand-set split | F-201 |
| Q-3 | Drop money shares entirely (one pool)? | yes | F-202 |
| Q-4 | Join rule: does a nearly-due zone join a night another opened, and from how dry? | yes, at its `dose_min_mm` (lowered) | F-203 |
| Q-5 | Split a shortage by priority alone, or priority × need? | priority alone | F-201 |
| Q-6 | Passes greedy (20 + 4) or even (12 + 12)? | even | F-205 |
| Q-7 | After a night cut by the cap, may the zone water the next night? | yes | F-207 |
| Q-8 | Raise the controller's per-run limit so longer passes are possible? | not until the tank's behaviour is known | F-204 |
| Q-9 | Dry-run waterings never set "watered last night", so on paper a zone can water night after night where Live would skip. Make the dry run remember its own nights? | yes: dry-run memory, kept apart from the real one | F-005, F-081 |
| Q-10 | Remove `overspray_to`/`overspray_pct` (D-17), or keep it default-off for others? | keep default-off | F-023 |
| Q-11 | Daily limits in the dry run and the plan (F-219): read them from the controller if it exposes them, else mirror them as options? | read if exposed | F-219 |
| Q-12 | `Zone.share` defaults to 0.5 whatever the number of zones; for public use, "equal" should mean 1/N. Moot if Q-3 is yes. | 1/N | F-062 |
| Q-13 | Show the advice (F-067), or drop it with shares? (follows Q-3) | drop with shares | F-067, F-215 |
| Q-17 | More than one window a day? | no: one night a day keeps "watered last night", the daily limits and the plan simple | F-220 |
| Q-18 | Should "watered last night" and the day's minimum dose count by watering day (from one window start to the next) instead of calendar date? | yes | F-220, F-005 |
| Q-19 | When Home Assistant starts inside a window whose night never began, begin it then? (F-220's minute-driven start does it at no extra cost.) | yes | F-220, F-056 |
| Q-20 | Rename what says "night" (entity names "Last night", "Tonight", "Skip … tonight"; "Plan for tonight")? | keep ids and names; reword only `stop.no_time` to "no time left in the window" | F-220 |
| Q-22 | Window edge limits: offer `earliest` on the start and `latest` on the end? | yes: the migration needs `latest`, and they keep sun-based edges sensible at high latitudes | F-220 |
| Q-23 | No sunrise or sunset that day: use the edge's limit alone, and with no limit skip the night with "no sunrise or sunset today" and an alert? | yes | F-220 |
| Q-24 | A "daily limit reached" sensor during a window across the controller's midnight: stop the night (today), or wait for the controller's reset? | stop, as today; revisit with F-219 | F-220, F-050, F-219 |
| Q-25 | Options flow: refuse a window that is empty all year or runs into the next night, and only report days that are empty or too short? | yes | F-220 |
| Q-26 | Add the two window timestamp sensors (start, end)? | yes | F-220 |
| Q-27 | Zone modes `model` / `gate` / `enhance` / `external` as one setting, with `enhance` the lead for probes? | yes | F-221 |
| Q-28 | Reset the model to full when the settled probe reading reaches `full_pct`? | yes, when the model says more than 2 mm dry | F-221 |
| Q-29 | Nudges: gain and daily limit | gain 0.3, at most 2 mm a day | F-221 |
| Q-30 | Learn `full_pct` and `mm_per_point` automatically once enough events support them? | yes: 2 soakings, 3 waterings | F-221 |
| Q-31 | `kc` and `rain_factor`: suggest, or apply automatically? | suggest; apply only when `learn: apply` | F-221 |
| Q-32 | Probe and model far apart for days: stop nudging and alert? | yes: over 8 mm for 3 days; resume under 4 mm | F-221 |
| Q-33 | Several probes: median, and leave out a probe that stays far from the others? | yes: median; out when more than 5 mm off | F-221 |
| Q-34 | Reference hour for corrections and learning | the hour before the window's start | F-221, F-220 |
| Q-35 | Age limit and fallback alert | 180 min; alert after 24 h without usable probes | F-221 |
| Q-36 | Add `rain_factor` to the balance (how much rain reaches the roots)? | yes, default 1, only from suggestions | F-221, F-002 |
| Q-37 | An external balance sensor replaces the model's deficit for its zone? | yes, with the model alongside for fallback | F-221 |
| Q-38 | Require a state class on probe and external entities, so the simulator can replay them? | warn, don't require | F-221, F-217 |
| Q-39 | Start with an observe-only phase (probes shown next to the model, nothing corrected) to validate the proposed thresholds? | yes, some weeks through rain and waterings | F-221 |
| Q-40 | Site: keep `site` as an optional override of Home Assistant's home location, or always use Home Assistant's? | optional override, defaulting to Home Assistant's | F-222 |
| Q-41 | Require a rain sensor (daily total or rate) in the Inputs step? | yes: without one nothing ever waters | F-223 |
| Q-42 | The controller's run limit: required as an entity, or allow a fixed number of minutes instead? | either: an entity, or `controller.max_run_min` | F-223 |
| Q-43 | Controller entities (online, valve stuck, daily limits) unavailable for 5 minutes: stop the night (today: they count as fine)? | yes | F-224, F-050 |
| Q-44 | Age limits after which an input counts as unavailable | wind and gust 15 min, raining 60, controller 15, soil 180; to be checked on real sensors | F-224 |
| Q-45 | Setup problems (an entity gone, no statistics) as Home Assistant repair issues, in addition to the alert sensor? | yes | F-224 |
| Q-46 | Settings forms: a menu per group with YAML kept as an advanced step, or forms only? | menu per group, YAML as advanced | F-226 |

## Code vs docs disagreements

Found at 0.6.0. The code is right; the doc needs fixing. Ids are never reused; a missing number is retired.

| Id | Where | The doc says | The code does |
|---|---|---|---|
| X-1 | `custom_components/sprink_o_matic/__init__.py` docstring | "This build is B2: read-only … no actuator and no notifier" | **Resolved** at the move to this repository: the docstring now describes Off and Dry run, with `actuator.py` and `notifier.py` gated shut. |
| X-2 | `core/state.py` module docstring | lists `preview(state, settings, night, inputs)` | There is no `preview`. It is `begin_night` (and `plan` for the hourly preview). |
| X-4 | Modes | "Coming back in Live sends one notice (`report.after_restart`)" | `runtime.async_start` logs `restart.live` directly. `report.after_restart` is unused, and nothing is sent (notifier not built). |
| X-6 | `state.plan` vs `night._wait` | the plan is "the same night simulation" | When the controller's per-run limit is unknown, the plan assumes 15 min (`limit_min or 15`), while the real night waits (`no_limit`). The plan can show passes a night wouldn't run. |
| X-7 | The actuator's planned refusals (minutes ≤ limit, other zone closed, controller online, ceiling not passed) | described as the actuator's checks | Not in `actuator.py` (B4 not built). Today only the mode gate exists. |
| X-8 | Dry run "waits as Live would" | implies Live-equivalent decisions | The planner's `last_night` check never fires from dry-run nights (Q-9), and the controller's daily limits never trip on paper (F-219). |
| X-9 | `core/planner.py` `_advice` | advice is shown to the user | `begin_night` returns the advice and `runtime._window_start` drops it (`new, _advice = …`). |
| X-10 | `manifest.json` `documentation` | — | **Resolved** at the move: it points at this repository. |
| X-11 | `README.md` | — | **Resolved** at the move: the README holds no house-specific values or names. |
| X-12 | `planner._if_watered` vs the night | "if it watered" gives the night's passes | It sizes the passes from the litres and the controller's limit but not from the window's end, so a long night can show more passes than the window lets run. |
| X-13 | FEATURES.md F-099 | "Bad settings are refused with the reason" | Only what `Settings.from_dict` checks is refused. `budget.reading_day` outside 1–28 passes and then fails at start or in the money sensors; `window.start` after the end passes and never waters; zone keys aren't checked; a tariff whose last block isn't `inf` passes and fails once a month's total exceeds it. F-099 now says so. |

## Changelog of design decisions

| Date | Decision |
|---|---|
| 2026-12-15 | Automation design and implementation plan; the YAML package drafted. |
| 2026-12-16 | D-01 custom integration; D-02 Smart Irrigation as oracle; D-05 modes and restart rule; D-08 12 months from install; D-12 estimated flows; D-19 English ids; D-20 house values out of code. |
| 2026-12-16 | D-14 wind limits as options, from replays; D-15 rain skip, from replays; D-24 another valve during our pass stops the night (B4). |
| 2026-12-16 | 0.3.0 B3 Dry run installed; 0.4.0 the plan before the night (D-22). |
| 2026-12-16 | 0.5.0: D-16 soak after every pass; D-18 decision trace. |
| 2026-12-17 | 0.5.0 trace v2: objectives and distribution first, no short-circuit (D-18). |
| 2026-12-17 | 0.6.0: D-16 pause = max(minimum, factor × pass); `if_watered` sized like the night. |
| 2026-12-17 | D-17 no overlap setting for picking splits. D-23 designs A–E; E proposed, not decided. |
| 2026-12-17 | This doc set (FEATURES, ARCHITECTURE, DESIGN, DECISIONS). |
| 2026-12-17 | 0.6.0 was the last pre-public build. Public releases use CalVer (`YYYY.M.N`), from `2026.12.0`. |
| 2026-12-17 | The user manual (`docs/manual/`). F-220 (the irrigation window of my choice) proposed, Q-14–Q-21; X-13. |
| 2026-12-17 | D-25: the window may cross midnight and follow sunrise or sunset with offsets (owner). F-220 redesigned on it; Q-14–Q-16 settled, Q-21 superseded, Q-22–Q-26 added. |
| 2026-12-17 | D-26: keep our own engine; the dryness source becomes a per-zone choice, and probes enhance the own calculation (owner). F-221 proposed, Q-27–Q-39. |
| 2026-12-17 | Setup improvements from the owner's list: F-222–F-226 proposed, Q-40–Q-46. Roadmap view added to FEATURES.md. |
