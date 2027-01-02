# Instructions for an AI assistant: set up, simulate and tune Sprink-O-Matic

> **For Sprink-O-Matic 2026.12.2 or later** (earlier releases have no Live).

> **For the person:** give this whole file to your AI assistant (paste it, or point it at this page) and say what you want: "help me set up Sprink-O-Matic", "simulate last summer", or "what should I change?". It works whether or not the assistant can reach your Home Assistant: where it can't, it asks you to look things up or paste them.

> **For the assistant:** what follows are goals, not a script. Reach each goal yourself where you can reach the user's Home Assistant (its states, history, settings and actions); where you can't, ask the user for exactly what you need, one thing at a time, and tell them where to find it. Every name set in code type below exists in the integration's main branch (a test checks the names, not what is said about them); the [force](manual/force.md) buttons, sensors and actions and the events `force_cancelled` and `budget_gone` come only in releases after 2026.12.2; the water supply (`supply.type`) and a tank's level and fill flow sensors come only in releases after 2026.12.3: in 2026.12.3 the garden always has a tank, its size is always required and it is counted by the fixed fill rate; the [user manual](manual/index.md) explains each one in full.

## Rules that always hold

- **Change nothing without the user's yes.** That covers any action on any entity of the integration or of the controller: a setting, an input, the mode, budget care, probe trust, a button (Cut, Tank full, the four force buttons), a zone's pause or skip switch, a valve, a controller number, an automation. Propose each one with its old and new value and why, and wait for a clear yes before doing it or asking the user to do it.
- **Never switch a valve or set a controller number yourself,** not even to test: the user does that by hand, at the controller or in Home Assistant.
- **Never select Live without the user's explicit yes**, given after you have told them what Live does (below). Live opens the valves.
- **Never force a watering without the user's explicit yes to that one press:** neither a force button nor the action `sprink_o_matic.force`, in any mode. Tell them first what that press would water and cost, and how much of that is past the budget: quote the answer of `sprink_o_matic.force_figures` to exactly the data you would press with (for a button, its `when` and `full`). It presses nothing. For an amount of the user's own (`amount_mm`) it is the only source: before the press, no sensor counts the amount. Never work the figures out yourself; with no answer, don't press. The figures move with the soil, the tank and the hour: if the yes comes more than a few minutes after you quoted them, ask for them again, and if they changed, tell the user and get a new yes. One yes is one press. In Live, forcing opens the valves and can cost more than the month's budget.
- **Start in Dry run** and stay there until the user has watched at least one dry-run night and decided to go further.
- **Never invent the garden.** Areas, flows, prices and limits come from the user, their bills, their controller or their meters. When a value is a guess, say so, and say how to measure it.
- **Gardening is not your call here.** For grass type, mowing, fertilising or the season's needs, point the user to the outside references at the end; don't give advice of your own.
- **Some steps need a Home Assistant administrator:** changing the mode (`select.sprink_o_matic_mode`) and running the simulator (`sprink_o_matic.simulate`). Ask an administrator to do them if the user isn't one.
- **If anything else in this document seems to allow otherwise, these rules win.**

## How names are written here

- A **setting** is written as its path: `waits.block_max_min` is the setting block_max_min in the waits group. A zone's setting is written with <zone> standing for the zone's key, as in `zones.<zone>.kc`. Settings are edited in **Settings → Devices & services → Sprink-O-Matic → Configure**, one form per group, or all at once with **Advanced: edit as YAML** ([First setup](manual/setup.md)).
- An **input** (an entity the integration reads) is written `entities.<key>`, a zone's input `entities.zones.<zone>.<key>`. Inputs are chosen on the Configure forms' Inputs step and on each zone's page; `settings` and `entities` are also the two parts of the optional prefill file the [README](https://github.com/alexisml/sprink-o-matic/blob/main/README.md) describes.
- An **entity** of the integration is written by its id, as `sensor.sprink_o_matic_summary`; <zone> again stands for a zone's key.

## Goal 1: set it up

**Done when:** the integration is installed, every required setting and input is filled from real figures (or a stated guess), the mode is Dry run, and the user knows what each zone will get tonight.

Install it through HACS first ([Install](manual/install.md)); it starts in Off.

### What to find out, and where it goes

| Find out | Where it goes |
|---|---|
| **The zones:** each part of the garden watered by one valve, its name, its area in m², and which controller valve number feeds it. | `zones.<zone>.key` (permanent; from F-225, given by number and never typed: leave it out for a new zone), `zones.<zone>.name`, `zones.<zone>.area_m2`, `zones.<zone>.valve` |
| **Each zone's valve switch** in Home Assistant (the controller's switch entity for it). | `entities.zones.<zone>.valve` |
| **What grows there**, as a crop factor (how thirsty the planting is next to a reference grass; default 0.7, and the FAO reference below explains it), how dry the soil may get before watering, and the smallest and largest dose worth giving. | `zones.<zone>.kc`, `zones.<zone>.due_mm`, `zones.<zone>.dose_min_mm`, `zones.<zone>.dose_max_mm` |
| **Each zone's flow** in litres per minute: from a water meter read before and after a timed run, or the emitters' rated flow added up. A water meter in Home Assistant measures it from then on: one on the zone alone, or one on the supply of them all, each as a running total (L or m³), a flow (L/min) or both. The estimate is still required: it is what a zone starts from, and what tells a wrong meter. | `zones.<zone>.estimate_lpm`; `entities.zones.<zone>.meter_total`, `entities.zones.<zone>.meter_flow`, `entities.supply_total`, `entities.supply_flow`; with a tank and a supply meter, where the meter is, `supply_meter` (before the tank, or after its pump); the controller's own count of the last run's minutes, if it has one, `entities.zones.<zone>.last_run_minutes` |
| **The weather station's sensors:** temperature, humidity, wind, gusts, solar radiation, and air pressure if there is one. | `entities.temperature`, `entities.humidity`, `entities.wind`, `entities.gust`, `entities.solar`, `entities.pressure` |
| **Where rain comes from:** a rain gauge (a daily total, a rate, an on/off raining sensor) or, without one, a weather entity's hourly forecast. A gauge is much better (Goal 4). | `entities.rain_daily`, `entities.rain_rate`, `entities.raining`, `entities.forecast`; the hold for rain ahead, `waits.forecast_skip_mm` |
| **The evaporation ahead,** only if the user has a sensor that forecasts the coming day's ET0; otherwise the weather forecast's daily highs and lows stand in. | `entities.et0_forecast` |
| **The site:** left empty, it is Home Assistant's own location. | `site.latitude`, `site.longitude`, `site.elevation_m` |
| **The soil** (optional; since 2026.12.5), and each zone's sprinkler type: only for the longest passes the Waits page suggests. | `site.soil` (a zone may override it: `zones.<zone>.soil`), `zones.<zone>.sprinkler` |
| **The controller:** whether it reports being online, a stuck valve or a daily limit reached, its own per-run limit as a number entity, and per zone its run-time number entity (in Live the integration writes each pass's minutes to it; nobody sets it by hand). | `entities.device_online`, `entities.valve_stuck`, `entities.daily_cap`, `entities.device_limit`, `entities.zones.<zone>.run_time` |
| **Soil sensors**, if any: moisture probes blended with the calculated deficit, or one moisture sensor that skips a zone while the soil is still wet. | `entities.zones.<zone>.probes` and how much they count, `probes.trust`; `entities.zones.<zone>.soil` with its mark, `zones.<zone>.wet_mark` |
| **Things that should stop or delay watering:** a switch that pauses everything, or one to wait for (a pool pump, guests). | `entities.pause_while_on`, `entities.wait_while_on` |
| **The water bill:** the fixed charge, the flat steps (a whole month up to so many m³ costs one amount), the price per m³ of each block above them, and how the blocks apply. | `tariff.fixed`, `tariff.flat`, `tariff.blocks`, `tariff.whole_block_from` |
| **The budget:** what irrigation may add to a summer month's bill, a winter month's, and the last 12 months', which months count as summer, the bill's reading day, and the house's own monthly water. All zones share one pool of money. How the month's money is made to last (a nightly limit by default), and the most one night may ever give (filled in by itself; leave it). With more than one zone, an importance per zone only if one zone should end less dry on a short night (default 1 each). | `budget.summer`, `budget.winter`, `budget.year`, `budget.summer_months`, `budget.reading_day`, `budget.expected_house_m3`; `budget.spread`; `night.max_l`; each zone's importance, `zones.<zone>.weight` |
| **The local climate's normals:** the reference evapotranspiration per month (from a national weather service or the FAO reference below), and optionally the rain per month. | `budget.et0_normal`, `budget.rain_normal` |
| **The water supply:** unlimited (mains, or any supply that never runs out; the default) or a tank. With a tank: its size (required), the reserve to keep, and whether the house draws from it too, and how much; and how it is counted, at least one of: a sensor of its level (in litres or %), a flow sensor on what fills it (L/min; when a refill stops, the tank is full), or a fixed estimated fill rate with the float's band (how far the level drops before the float valve opens). The level sensor counts first, then the flow sensor, then the fixed rate. A tank never seen full or read counts as empty until `button.sprink_o_matic_tank_full` is pressed, and nights only wait. With an unlimited supply, leave the tank's settings out. | `supply.type`; `tank.capacity_l`, `tank.reserve_l`, `tank.house_on_tank`, `tank.house_lph`; `entities.tank_level`, `entities.tank_fill` (with it, `tank.refill_lpm` is the flow from which it counts as filling), `tank.float_band_l`, `tank.fill_lpm` |
| **When it may water:** the window's start and end, each a clock time or a sun event with an offset, and for a sun event a clock limit. | `window.start.at`, `window.start.sun`, `window.start.offset_min`, `window.start.earliest`, `window.end.at`, `window.end.sun`, `window.end.offset_min`, `window.end.latest` |
| **Wind and rain limits** that should hold a night. | `waits.wind_mean_kmh`, `waits.gust_kmh`, `waits.rain_min_mmh` (since 2026.12.5 a zone may set its own wind limits: `zones.<zone>.wind_mean_kmh`, `zones.<zone>.gust_kmh`) |
| **How long one pass may water without a rest**, the short gap between one valve closing and the next opening inside a pass, and the rest after a pass, for the water to soak in. | `waits.block_max_min`; the gap, `waits.zone_gap_s`; the rest, `waits.soak_min`, `waits.soak_factor` |
| **How many nights a zone rests** after watering. | `waits.rest_nights` (a zone may override it: `zones.<zone>.rest_nights`) |
| **Where to send the safety message** in Live: a notify action, or a script. | `entities.notify` |

What every setting means, its unit, range and default, is on the [setup page](manual/setup.md). Leave a setting at its default unless the user has a reason; say which ones you left.

**Leave these as they are,** whatever the user's hardware, unless the user gives a reason: `tank.pump_max_lpm`, `tank.refill_lpm` and `tank.refill_min_minutes`. The last two only matter with a flow sensor on what fills a tank, or a supply meter before it; the first is the most a zone can draw, over which a meter isn't believed. Leave `meter_factor` too: it keeps a wrong meter from watering for hours. Without a meter, `supply_meter` stays empty.

### Then

- Set the mode to `dry_run` on `select.sprink_o_matic_mode` (with the user's yes).
- Read the plan for tonight on `sensor.sprink_o_matic_summary` and each zone's deficit on `sensor.sprink_o_matic_zone_deficit_<zone>`, and explain them to the user in plain words.
- Check `binary_sensor.sprink_o_matic_alert` and Home Assistant's repairs: a missing or silent sensor shows there.

## Goal 2: be safe

**Done when:** the user knows what each mode does, the controller's own limits are set, and the first night was watched.

- **Off** keeps the books only. **Dry run** plays each night on paper, in real time: the logbook says what it would open; nothing opens. **Live** opens and closes the valves itself, through the controller ([Modes](manual/modes.md), [In Live](manual/controller.md#in-live)). Tell the user, before asking for Live, that in Live:
  - before each pass it writes the pass's minutes to the zone's run-time number (`entities.zones.<zone>.run_time`), if one is set, then switches the valve on; the controller's own timer then closes it. Without a run-time number it switches the valve off itself, and Home Assistant shows a repair for each such zone;
  - it checks that each valve reports open and closed, and stops the night, switching ours off, if not; another valve opening during a pass stops the night too;
  - it can send one plain-text safety message (`entities.notify`), only in Live, for a restart in Live, a night stopped early, and an alert;
  - while Home Assistant is down, nothing in it can close a valve (next point).
- **Set the controller's own run limit** before Live. While Home Assistant is stopped, restarting or can't reach the controller, only the controller's own timer or limit closes a valve. Keep the limit at least a minute above `waits.block_max_min`, or the controller may close a valve before a pass ends.
- **Before Live, the user checks each valve by hand,** at the controller or in Home Assistant, not you: that `entities.zones.<zone>.valve` really is that zone's valve, and that its state turns on and off with it. Ask them to do it and tell you what they saw.
- **Watch the first night** in Dry run, then the first in Live: `sensor.sprink_o_matic_phase` says what it is doing, `sensor.sprink_o_matic_last_night` what it did. `button.sprink_o_matic_cut` ends a night at once; `switch.sprink_o_matic_zone_skip_tonight_<zone>` and `switch.sprink_o_matic_zone_paused_<zone>` keep a zone dry.
- **Forcing a watering** (releases after 2026.12.2; without these buttons, skip this point). Each of the four buttons has a sensor of the same name that says what pressing it would water and cost: `button.sprink_o_matic_force_now` (`sensor.sprink_o_matic_force_now`), `button.sprink_o_matic_force_tonight` (`sensor.sprink_o_matic_force_tonight`), `button.sprink_o_matic_force_full_now` (`sensor.sprink_o_matic_force_full_now`) and `button.sprink_o_matic_force_full_tonight` (`sensor.sprink_o_matic_force_full_tonight`). Tell the user ([Force irrigate](manual/force.md)):
  - force waters each zone that is short by at least its minimum dose; force full waters each zone that is short at all, except that a watering shorter than the shortest pass (`waits.run_min`) is not run, so a zone short by a few tenths of a mm gets 0 L. Either way a zone gets at most its maximum dose that night. In mode Off the buttons are unavailable;
  - both go ahead through rest nights, rain, wind, the soil's wet mark and a spent budget; a paused or skipped zone, unknown rain totals (in releases after 2026.12.3, not where soil probes alone say the zone is due), the tank and a flow known for the zone, the "pause while on" and "wait while on" entities, someone else watering (it waits) and every safety limit (faults, the valve checks, the run maximum per block, the soak after each block) still hold. **In Live a press opens the valves, at any hour, and can cost more than the month's budget;** what goes past it shows on `sensor.sprink_o_matic_extra_cost`. In Dry run nothing opens;
  - any user of their Home Assistant who isn't read-only can press them, in Live too, not only administrators;
  - the action `sprink_o_matic.force` does the same (`when` is `now` or `tonight`; `full` for force full), and can give every zone an amount of the user's own instead (`amount_mm`, with `full`), whatever its dryness but still at most its maximum dose;
  - the action `sprink_o_matic.force_figures` takes the same data, waters nothing, and answers what that press would water and cost now (`litres`, `cost`, `extra_cost`, per zone in `zones`) and whether it would be `refused`;
  - `button.sprink_o_matic_cut` stops a forced watering that has begun. One set for tonight is cancelled before its night with `sprink_o_matic.cancel_force`, and a change of mode cancels it.
- **Messages:** the events on Home Assistant's bus (`sprink_o_matic_event`, by type: `night_started`, `pass_started`, `pass_ended`, `night_ended`, `alert_on`, `alert_off`, `live_restart`, `valve_switched_off`, `force_cancelled`, `budget_gone`, `summary`) can be sent anywhere with the blueprint `blueprints/automation/sprink_o_matic/messages.yaml`, imported from its address, <https://github.com/alexisml/sprink-o-matic/blob/main/blueprints/automation/sprink_o_matic/messages.yaml> ([Events](manual/events.md)). In Live, set the safety message too.

## Goal 3: simulate the user's own past

**Done when:** the user has seen what Sprink-O-Matic would have watered and cost over a real stretch of their past, with today's settings, and with the changes worth comparing.

- It needs a rain gauge (`entities.rain_daily` or `entities.rain_rate`) with history, and about a month more of station history than the days asked for. With rain from the forecast only, it refuses: say so, and why.
- The user can also try the budget care, the month's budget, the rest nights and each zone's deficit by themselves, a month at most, in the panel: Settings → Simulator (an administrator; since 2026.12.9). For anything else, or longer:
- Run `sprink_o_matic.simulate` (an administrator; "Return response" on). It waters nothing and changes no setting, and stores nothing (since 2026.12.9; up to 2026.12.8 each run replaces the last stored report): tell the user what each run is for before it. Start with today's settings over a recent stretch, then over the hottest month the recorder holds:

```yaml
action: sprink_o_matic.simulate
data:
  config_entry_id: <the installation>
  days: 30
  start: "2026-06-01"         # the first day; the last must be before today
  accounting: as_if_watered
  forecast: none
```

- **Read the report** before anything else: `notes` say what the replay assumed. Then `totals` (litres per zone; cost, nights watered and nights stopped early, for the whole run; each zone's nights by verdict, `totals.verdicts`; the days each zone spent past its due mark), `real` (what the integration's own records hold for the same days), `gaps` (missing station hours), and `days` (one row per day; since 2026.12.9, in each, `days.says` tells that night in words, zone by zone).
- **Compare a few settings,** one change per run, all else the same: pass them in `settings` by path, as in the example below, and a budget care in `care`. Run each twice, with `forecast` `none` and `perfect`: the truth lies between.

```yaml
action: sprink_o_matic.simulate
data:
  config_entry_id: <the installation>
  days: 30
  settings:
    zones.lawn.kc: 0.7          # lawn: the zone's key
    waits.rest_nights: 2
  care: normal
```

- Say what a replay can't see: today's settings and tariff apply to every past day; wind and rain inside an hour are averaged; past forecasts aren't kept. The notes count where it mattered. Note the figures you compare: no report is kept (since 2026.12.9; up to 2026.12.8 the last one is, and shows on the simulation sensor). The [simulator page](manual/simulator.md) has the rest.

## Goal 4: recommend

**Done when:** the user has a short list of changes, each with its reason and its evidence, and has said yes or no to each.

**Settings.** Recommend a setting change only with a simulator run behind it, the run with it set against the run without: water, cost, the days a zone spent past its due mark. Typical questions worth a run:

- Is the budget enough for the zones' need in the hottest month (`budget.summer`, `budget.winter`, `budget.year`)? A budget below the need is the user's choice, but they should see it. Budget care (`select.sprink_o_matic_budget_care`: `strict`, `normal`, `relaxed`, `no_brakes`, `yolo`) sets how early the money backs off.
- Does a zone spend days past its due mark while another never does: its crop factor (`zones.<zone>.kc`), due mark (`zones.<zone>.due_mm`) or doses (`zones.<zone>.dose_min_mm`, `zones.<zone>.dose_max_mm`)?
- Do nights stop short (see `totals` in the report): the window (`window.start.at`, `window.end.latest`), the longest pass (`waits.block_max_min`), the rest (`waits.soak_factor`)?
- Do wind or rain holds stop too many nights, or too few (`waits.gust_kmh`, `waits.wind_mean_kmh`, `waits.forecast_skip_mm`, `waits.rest_nights`)?

**Hardware and site.** These are worth saying even without a run:

- **A rain gauge versus the forecast:** a gauge measures the rain that fell in the garden; the forecast only estimates it, and the simulator can't replay forecast rain. A gauge that reports a daily total (`entities.rain_daily`) is the most useful.
- **Soil probes:** they correct the calculated deficit with what the soil says; `probes.trust` sets how much. Each probe calibrates itself first, against the calculated deficit as the soil dries, unless its readings are typed (`zones.<zone>.soaked_pct`, `zones.<zone>.dry_pct`): so a wrong crop coefficient gives wrong probes too. In 2026.12.11 and before it learns a soaked and a dry reading instead.
- **The panel's Home** (in releases after 2026.12.6) shows up to four figures of the user's choice (`home.card_1` to `home.card_4`): a matter of taste, which changes nothing in the watering. So is `home.decimals`, the decimals of money on the panel (in releases after 2026.12.9).
- **The controller's own run limit,** and a run-time number per zone (`entities.zones.<zone>.run_time`): the only protection while Home Assistant is down.
- **The flow figures:** a flow measured once (a meter read before and after a timed run, into `zones.<zone>.estimate_lpm`) beats a rated one; flows decide every litre and every cost.
- **A tank and its pump** (a tank as `supply.type`): the tank's size, its reserve and how fast it refills (`tank.capacity_l`, `tank.reserve_l`, a level or fill flow sensor, `tank.float_band_l`, `tank.fill_lpm`) limit how much a night can water; while it refills, the night waits. The pump must deliver the zones' flows; if it can't, the real flow is lower than the figure and every zone gets less than it is booked.

## Outside references to consider

Sprink-O-Matic gives no gardening advice of its own. For the plants, the soil and the season, these public sources are suggestions for the user to consider; each was checked to load when this file was written (`scripts/check_ai_links.py` checks them again):

- FAO Irrigation and Drainage Paper 56, *Crop evapotranspiration*, the method behind the reference evapotranspiration and crop factors: <https://www.fao.org/4/x0490e/x0490e00.htm>
- US EPA WaterSense, outdoor water use and watering tips: <https://www.epa.gov/watersense/outdoors>, <https://www.epa.gov/watersense/watering-tips>
- Purdue University Extension, *Irrigation Practices for Homelawns* (AY-7): <https://ag.purdue.edu/department/hla/extension/extension-publications-library/ext-pubs/ay-7-w.html>
- Penn State Extension, *Principles of Turfgrass Irrigation*: <https://extension.psu.edu/principles-of-turfgrass-irrigation>
- Utah State University Extension, *Watering the Landscape: Make It Easier With Evapotranspiration (ET)*: <https://extension.usu.edu/cwel/research/watering-the-landscape-make-it-easier-with-et>
- Colorado State University Extension, lawn care basics: <https://extension.colostate.edu/resource/lawn-care-basics/>

Local sources are usually better: the user's national weather service (for evapotranspiration normals) and a local university extension or agricultural service (for local grasses and seasons).

## Where to read more

The [user manual](manual/index.md): [Entities](manual/entities.md), [Plans, summaries and messages](manual/messages.md), [the debug trace](manual/trace.md), [Troubleshooting](manual/troubleshooting.md).
