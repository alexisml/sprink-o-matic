"""Every sentence the integration shows or logs, as a key plus parameters.

The core never builds text in a language: it returns `Message`s. `render`
turns one into text with a template table: English here (the source),
other languages from `messages/<lang>.json` beside the integration, which
the HA layer loads by `hass.config.language`. A key missing from a table
falls back to English.
"""
from __future__ import annotations

import datetime as dt
import re
import string
from dataclasses import dataclass, field
from typing import Any, Callable

# how a level sensor ignored is put right (F-071)
_TANK_AGAIN = ("In the panel's Settings → Tank and meters, remove the level sensor, or fix it and save to use it "
               "again. In Configure, it is removed in Inputs and saved in Tank and meters.")

EN: dict[str, str] = {
    # verdicts at the window's start: "{zone}: {why}"
    "zone_litres": "{zone} {litres} L",
    "verdict": "{zone}: {why}",
    "why.water": "[water|was to water] {estimated}{litres} L ({mm} mm)",
    "why.outside": "{why}: {estimated}{litres} L by someone else since [last night|the night before]",
    "why.paused": "[paused|was paused]",
    "why.skipped": "[skipped tonight|was skipped]",
    "why.no_deficit": "no deficit [calculated yet|had been calculated yet]",
    "why.rain_unknown": "[no|there was no] rain data",
    "why.not_due": "[not needed|wasn't needed] ({deficit})",
    "why.watered_last_night": "[watered last night|had watered the night before]",
    "why.resting": "[resting|was resting] after a watering",
    "why.soil_wet": "the soil [is|was] still wet",
    "why.rain_forecast": "rain [expected|was expected]",
    "why.no_budget": "the budget [doesn't|didn't] reach ({left_estimated}{left} of {estimated}{litres} L)",
    "why.spaced_out": "[spaced|was spaced] out ({deficit})",
    "why.no_flow": ("[no flow known: give the zone an estimated flow (would need|its flow wasn't known (it needed] "
                    "{estimated}{litres} L)"),
    "why.under_minimum": "[under|was under] the minimum dose ({deficit})",
    "why.nothing_short": "nothing [short|was short]",
    "why.night_max": "[already had|had already had] its maximum dose that night",
    "why.too_small": "its part of a short night was too small to count ({estimated}{litres} L)",
    "force.kind.force": "Force",
    "force.kind.full": "Force full",
    "deficit.of": "{mm} of {due} mm",
    "deficit.card": "Deficit {mm} of {due} mm",
    "deficit.alone": "{mm} mm",
    "deficit.left": "left {mm} mm short",
    "deficit.over": "{mm} mm to spare",
    "deficit.over_one": "{mm} mm to spare",
    "force.kind.amount": "Force full, {mm} mm",
    "force.pressed_now": "{force}: a forced watering begins now",
    "force.pressed_tonight": "{force}: the night of {night} will water by the force rules",
    "force.cancelled": "Force for tonight cancelled",
    "force.dropped_mode": ("Force for the night of {night} cancelled: the mode changed. "
                           "Press it again to force in this mode"),
    "force.dropped_settings": ("Force for the night of {night} cancelled: the settings changed. "
                               "Press it again to force with the new ones"),
    "plan.forced": "Forced. ",
    "estimated": "about ",       # the one mark of an estimate, before its figure (`about`, `panel.page.about`)
    "joiner": " · ",
    # the night
    "night.open": "opens {zone} (zone {valve}) {minutes} min, {estimated}{litres} L",
    "night.open_dry_run": "would open {zone} (zone {valve}) {minutes} min, {estimated}{litres} L",
    "night.close_pause": "closes zone {valve}: paused while in use",
    "night.close_overdue": "closes zone {valve}: past its time",
    "night.ended_early": "zone {valve} closed before its end: open {ran} of {minutes} min (booked as run)",
    "night.drop_no_flow": "{zone}: no flow known, not watered",
    "night.drop_remainder": "{zone}: {estimated}{litres} L left, less than the shortest pass",
    "night.outside": ("{zone}: someone else watered {estimated}{litres} L, which doesn't count towards tonight's limit "
                      "or the budget; {left}"),
    "night.replanned": "The settings changed: the rest of the night follows the new ones.",
    "night.late": ("{zone}: a late run of ours gave it {estimated}{litres} L, which counts towards tonight's limit "
                   "and the budget; {left}"),
    "night.late_open": ("{zone}: its valve reported on {minutes} min after Sprink-O-Matic switched it on, once its "
                        "watering had been given up. The run counts as ours, in the budget; the valve isn't "
                        "switched off."),
    "night.outside_left": "{estimated}{litres} L still owed there tonight",
    "night.outside_none": "nothing more is owed there tonight",
    "night.stopped": "night stopped: {reason}",
    "night.taken": "the regular night doesn't water: {why}",
    "stop.device_offline": "the controller [is|was] offline",          # nights kept from before the controller wait
    "stop.device_unreachable": "the controller couldn't be reached for 15 minutes, or dropped out twice",
    "stop.valve_stuck": "a valve didn't close",
    "stop.daily_cap": "the controller's daily limit was reached",
    "stop.valve_did_not_open": "the valve didn't open",
    "stop.valve_did_not_close": "the valve did not report closed",
    "stop.failed": "an error",
    "stop.another_valve": "another valve opened (someone else [is|was] watering)",
    "stop.no_time": "no time left in the window",
    "stop.window_empty": "the window [is empty tonight|was empty that night]",
    "stop.no_sun_times": "no sunrise or sunset [today|that day]",
    "stop.window_closed": "the window closed with water still owed",
    "stop.force_gave_up": "the forced watering couldn't finish in 6 hours",            # `force.GIVES_UP_H`
    "stop.cut": "cut by hand",
    "stop.mode_changed": "the mode changed",
    "wait.busy": "another watering running",
    "wait.pause": "paused while in use",
    "wait.hold": "waiting while in use",
    "wait.rain": "raining",
    "wait.wind": "wind",
    "wait.tank": "not enough water in the tank",
    "wait.unreachable": "controller unreachable",
    "wait.soak": "resting between passes",
    "wait.no_limit": "controller limit unknown",     # nights kept from before 1b; no longer a wait
    # last night
    "last_night.text": "{dry_run}{tank}{zones}.{stopped}{waits}{all}",
    "plan.text": "{off}{forced}Plan for tonight (as of {at}): {zones}{cost}",
    "plan.off": "Off. If it were on: ",
    "plan.zone": "{zone} {minutes} min in {passes} passes, {start}-{end}, {estimated}{litres} L",
    "plan.cost": ", {estimated}{cost}",
    "last_night.zone": "{zone} {estimated}{litres} L{short}{outside}",
    "last_night.outside": ", and {outside}",
    "last_night.only_theirs": "{why}, and {outside}",
    "last_night.all": " {all}",
    "outside": "{estimated}{litres} L by someone else",
    "outside.all": ("In all {estimated}{total} L: {ours_estimated}{ours} L ours and {theirs_estimated}{theirs} L "
                    "by someone else, which doesn't count towards the limit or the budget."),
    "last_night.short": " ({estimated}{litres} L short)",
    "last_night.watered": "watered {estimated}{litres} L{short}",
    "last_night.paper": "would have watered {estimated}{litres} L{short}",
    "last_night.didnt_water": "didn't water",
    "last_night.dry_run": "Dry run. ",
    "last_night.tank_fallback": "Tank in fallback mode: its fill rate counted it, not its sensor. ",
    "last_night.tank_ignored": "Tank's level sensor ignored: Tank full was pressed against it. ",
    "last_night.waits": " Waits: {waits}.",
    "last_night.wait": "{wait} {minutes} min",
    "last_night.stopped": " Stopped: {reason}.",
    # alerts
    "alert.rain_unknown": ("No rain data from {input} for more than 2 of the last 24 hours: no automatic watering "
                           "tonight."),
    # Q-90: zones whose soil probes count go on without the rain figures
    "alert.rain_unknown_some": ("No rain data from {input} for more than 2 of the last 24 hours: no automatic "
                                "watering tonight in {zones}. The other zones go by their soil probes: they water "
                                "only if those say they are due."),
    "alert.rain_unknown_probes": ("No rain data from {input} for more than 2 of the last 24 hours: the zones go by "
                                  "their soil probes and water only if those say they are due."),
    "alert.no_rain_input": "no rain sensor or forecast set",
    "alert.night_stopped": "Tonight's watering stopped: {reason}.",
    "alert.night_failed": "Watering has not run since the night of {night}: {why}.",
    "alert.night_broke": "The night of {night} started but couldn't go on: {why}.",
    # told by 2026.12.5 and 2026.12.6, whose stored failure may stand until a night works
    "failed.settings": "stored settings can't be used ({settings})",
    "failed.error": "the cause isn't known, Home Assistant's log has the error",
    "alert.force_gave_up": "The forced watering stopped: it couldn't finish in 6 hours. Still to water: {left}.",
    "alert.run_ended_early": ("{zone}'s run closed before its end: open {ran} of {minutes} min. If the controller "
                              "has its own run limit, raise it, or lower the longest pass without a "
                              "rest (Configure → Waits)."),
    "alert.night_max_reached": "Tonight reached the absolute maximum per night ({max_l} L): check the settings.",
    "alert.tank_assumed": ("The tank is in fallback mode: no sensor has counted it since {since}, so its fill rate "
        "counts it. That count is assumed: if the tank isn't really filling, the pump can run dry."),
    "tank.fallback_over": ("The tank is out of fallback mode: its sensor counts it again. It says {now} L; the fill "
        "rate had it at {estimated}{was} L."),
    "tank.ignored": ("Tank full was pressed while the tank's level sensor read {read} L: the sensor is ignored "
        "from now "
        "on, until the tank's settings are saved."),
    "tank.ignored_over": "The tank's level sensor agrees that the tank is full: it counts the tank again.",
    "tank.ignored_saved": "The tank's settings were saved: its level sensor is no longer ignored.",
    "alert.tank_held": ("No sensor has counted the tank since {since}: only the water counted until then is used, "
        "down to the reserve."),
    "alert.tank_held_low": ("The tank's sensor has been silent since {since}, and its last reading was low "
        "({read} L): the count "
        "holds and the watering ends at the reserve. If the tank has water, press Tank full to carry on by "
        "the fill rate."),
    "alert.tank_ignored": ("The tank's level sensor is ignored since {since}: Tank full was pressed while it "
        "read {read} L. The "
        "fill rate counts the tank: if it isn't really filling, the pump can run dry."),
    "alert.tank_ignored_flow": ("The tank's level sensor is ignored since {since}: Tank full was pressed while "
        "it read {read} L. While "
        "it works, the fill flow sensor counts the tank: if that is wrong too, the pump can run dry."),
    "alert.tank_ignored_held": ("The tank's level sensor is ignored since {since}: Tank full was pressed while "
        "it read {read} L. No "
        "fill rate is set, so the count only falls: nothing refills it but the Tank full button."),
    "alert.tank_ignored_again": ("The tank's level sensor is ignored since {since}, when Tank full was pressed "
        "while it read {read} L."
        " It seems to work again. To put it back in use, save the page Tank and meters, in the panel's Settings or "
        "in Configure; until then the tank is counted without it."),
    "alert.valve_left_open": ("{zones}: a valve Sprink-O-Matic opened is still on after 2 minutes of switching it "
                              "off. Check it now: only the controller's own timer can close it."),
    "alert.night_unreachable": ("Tonight's watering stopped: {inputs} couldn't be read for 15 minutes, or dropped "
                                "out twice."),
    "alert.controller_limit": ("The controller stops a run after {limit} min, too soon for passes of up to "
                               "{block_max} min: keep the longest pass without a rest (Configure → Waits) at least "
                               "a minute under its limit."),
    "alert.station_gaps_unnamed": ("The weather station is missing data: {hours} of the last 24 hours use the "
                                   "month's normal."),
    "alert.station_gaps": ("The weather station is missing data: {hours} of the last 24 hours use the month's normal "
                           "(missing: {inputs})."),
    # soil probes (F-221)
    "alert.probes_lost": "No soil probe has given a usable reading for a day ({zones}): the own balance alone.",
    "alert.probe_disagrees": ("Soil probes and the balance disagree in {zone}: probes {probe}, balance {model}, "
                              "for 3 days. Nothing stops; check the probes or lower the trust."),
    "log.probe_line.first": (
        "Soil probe {probe} in {zone}: first calibration, {soaked}% with the soil soaked and {dry}% when it is "
        "time to water. It counts for part of the trust."),
    "log.probe_line.settled": (
        "Soil probe {probe} in {zone}: calibrated, {soaked}% with the soil soaked and {dry}% when it is time to "
        "water."),
    "log.probe_line.flat": (
        "Soil probe {probe} in {zone}: its reading hardly changes as the soil dries, so it doesn't count."),
    "log.probe_line.unsteady": (
        "Soil probe {probe} in {zone}: its readings don't follow the balance, so it doesn't count."),
    # events (D-51): the `text` of each
    "event.night_started": "Tonight's watering begins.",
    "event.night_done": "Tonight's watering is done.",
    # the month's money gone (F-230): proposed wording, a writer's default
    "notify.budget_gone": "This month's irrigation budget is used up, with {days} days left. {zones}",
    "notify.budget_gone.zone": "{zone}: {now} now, {month_end} by the month's end without water",
    "event.pass_started": "{zone}: watering {minutes} min, until {end}.",
    "event.pass_ended": "{zone}: watered {minutes} min, {estimated}{litres} L.",
    "event.alert_off": "Cleared: {alert}",
    "event.valve_switched_off.late_open": ("{zone}: its valve turned on after Sprink-O-Matic's switch-on had "
                                           "failed, so it was switched off. Until {until}, any turning on of this "
                                           "valve is taken the same way, by hand too."),
    "event.valve_switched_off.left_on": ("{zone}: its valve, opened by Sprink-O-Matic, was on with no watering of "
                                         "ours running, so it was switched off."),
    "event.valve_switched_off.back_on": ("{zone}: its valve turned on again within a minute of our run's end, so it "
                                         "was taken for ours and switched off. Turned on by hand, it is left alone "
                                         "once it has been off for a full minute."),
    # restart
    "zone.removed": "{zone} (removed)",
    "alert.settings_held": "Nothing is watered: these stored settings can't be used. {why}. Set them in Settings "
                           "and save: then the mode you had comes back.",
    "alert.settings_held_off": "Nothing is watered: these stored settings can't be used. {why}. Set them in Settings "
                               "and save. The mode stays Off.",
    "alert.state_lost": "Nothing is watered: a part of what was saved couldn't be read, and starts over: {parts}. "
                        "Look at it, then choose the mode again.",
    "stored.mode": "the mode",
    "stored.dryness": "how dry each zone is",
    "stored.watered": "when each zone was last watered",
    "stored.books": "the water and the money used",
    "stored.tank": "the tank's level",
    "stored.night": "the last nights",
    "stored.valves": "the valves it had opened",
    "stored.choices": "the pauses, the skips and the budget's care",
    "stored.flows": "the meters' counts and the flows learned",
    "stored.probes": "the soil probes' calibration",
    "stored.weather": "the last days' weather",
    "stored.notices": "the notices and the dismissed warnings",
    "stored.all": "everything",
    "restart.without": "{min} minutes after the start these had no value yet: {names}. Watering goes on without them.",
    "restart.live": "Sprink-O-Matic restarted in Live mode: tonight's watering will run as planned.",
    # names
    # budget versus need (F-228): a statement, not an alert
    "need.by_design": ("By design, this month's budget covers about {pct}% of what the zones need. Meeting all of it "
                       "would take about {full} a month, and {good_pct}% about {good}."),
    "need.on_course": "This month is on course to cover about {pct}% of what the zones need.",
    "need.covered": "This month's budget covers what the zones need.",
    # what cuts it (D-64)
    "need.deliverable": "This month's budget covers all the water that can be delivered, less than the zones need.",
    "need.unlimited": "Money sets no limit this month: the zones get all the water they need.",
    "need.unlimited_deliverable": ("Money sets no limit this month: the zones get all the water that can be delivered, "
                                   "less than they need."),
    "need.limit.budget": "What cuts it most is this month's budget, {budget}: your setting, in Configure → Budget.",
    "need.limit.year": ("What cuts it most is the limit for 12 months, {year}: the money of the last 12 is "
                        "nearly used up. It is your setting, in Configure → Budget."),
    "need.limit.lost_price": ("What cuts it most is a lost price of the water tariff: no budget pays for water that "
                              "needs it. Type it again in Configure → Tariff, where it shows as ?."),
    "need.limit.care": ("What cuts it most is the budget care, {care}: it holds water back to make the money "
                        "last. It is your setting, the Budget care select."),
    "need.limit.lost_nights": ("What cuts it most is the nights already lost: the watering began late in the "
                               "month, or nights were off, in Dry run or stopped."),
    "need.limit.short_nights": ("What cuts it most is that the nights gave less water than worked out: they waited for "
                                "the tank, the wind or the rain, or a zone gave less than its flow."),
    "need.limit.window": ("What cuts it most is the window: it closes before the watering is done, whatever the"
                          " budget. Lengthen it in Configure → Watering window."),
    "need.limit.wind": ("What cuts it most is the wind: zones wait for calm until the window closes, whatever the "
                        "budget. The limits are in Configure → Waits, and a zone's own in Configure → Zones."),
    "need.limit.tank": ("What cuts it most is the tank: it fills too slowly, whatever the budget. Check its "
                        "fill in Configure → Tank and meters."),
    "need.limit.night_max": ("What cuts it most is the absolute maximum per night, {max_l} L, whatever the "
                             "budget: your setting, in Configure → Budget."),
    "need.limit.missing_hours": ("How much of the need is covered isn't known: {hours} hours of this month's "
                                 "weather are missing."),
    "need.limit.no_rain_history": ("How much of the need is covered isn't known: without a rain gauge, the past"
                                   " rain isn't kept."),
    "need.limit_and": "{first} Less so: {others}.",
    "need.limit_name.budget": "this month's budget",
    "need.limit_name.year": "the limit for 12 months",
    "need.limit_name.lost_price": "a lost price of the water tariff",
    "need.limit_name.care": "the budget care",
    "need.limit_name.lost_nights": "the nights already lost",
    "need.limit_name.short_nights": "nights that gave less water than worked out",
    "need.limit_name.window": "the window",
    "need.limit_name.wind": "the wind limits",
    "need.limit_name.tank": "the tank",
    "need.limit_name.night_max": "the absolute maximum per night",
    "need.tank_left_out": ("The tank isn't counted here, so less water may be delivered: set its fixed fill rate in "
                           "Configure → Tank and meters."),
    "need.said": "{statement} {hint}",
    "month.1": "January", "month.2": "February", "month.3": "March", "month.4": "April",
    "month.5": "May", "month.6": "June", "month.7": "July", "month.8": "August",
    "month.9": "September", "month.10": "October", "month.11": "November", "month.12": "December",
    "care.strict": "Conservative",
    "care.normal": "Balanced",
    "care.relaxed": "Flexible",
    "care.no_brakes": "No reserve",
    "care.yolo": "No limit",
    "and": " and ",
    "list": "; ",
    "comma": ", ",
    "sim.note.settings_now": ("Today's settings and tariff are applied to every day of the period, not the ones in "
        "force then."),
    "sim.note.wind_hour_mean": ("The wind is the hour's mean every minute: a replay can't see a windy or calm "
        "spell inside an hour. Nights where that may have changed the decision (the hour's lowest and highest "
        "readings fall on both sides of the limit, or weren't kept): {nights}."),
    "problem": "{path}: {reason}",
    "problem.unknown": "no such setting",
    "problem.bad_key": "a zone's key: lower-case letters, digits and _ only, and it can't be changed",
    "problem.unknown_zone": "names no zone of these settings (name a zone by its key)",
    "problem.bad_value": "not a valid value",
    "problem.bad_choice": "one of {choices}",
    "problem.out_of_range": "out of range (from {low} to {high}{unit})",
    "problem.out_of_range_above": "out of range (above {low}, up to {high}{unit})",
    "problem.number": "a number",
    "problem.whole_number": "a whole number",
    "problem.text": "text",
    "problem.on_or_off": "on or off",
    "problem.time": "a time, as H:MM",
    "problem.time_in_quotes": 'write times in quotes, as "21:30"',
    "problem.months": "months 1 to 12",
    "problem.mapping": "a mapping of its settings",
    "problem.zone_list": "a list of zones, each a mapping of its settings",
    "problem.twelve_numbers": "12 numbers, January to December",
    "problem.two_numbers": "each row two numbers: up to, and the price",
    "problem.rows_rising": "each row's upper limit above the one before",
    "problem.rows_negative": "no negative numbers",
    "problem.rows_price": "each price a number up to {max}",
    "problem.required": "required",
    "problem.empty": "empty: give a value, or leave it out for its default",
    "problem.last_block_inf": "the last block's upper limit must be inf",
    "problem.window_edge": "a clock time or a sunrise or sunset: exactly one of the two",
    "problem.window_empty_all_year": "the window is empty every night of the year",
    "problem.window_into_next_night": "the window runs into the next night's start on some nights of the year",
    "problem.dose_order": "the smallest dose is above the largest",
    "problem.probe_points_order": "the soaked reading must be above the dry one",
    "problem.duplicate_key": "zone keys used twice: {keys}",
    "problem.no_zones": "at least one zone is needed",
    "problem.duplicate_name": "another zone has this name",
    "problem.same_ids": "another zone's name gives the same entity ids",
    "problem.valve_shared": "the same valve as {other}",
    "problem.missing_name": "every zone needs a name",
    "problem.stored": "{why} (stored: {value})",
    "problem.entity": "one entity",
    "problem.entity_list": "a list of entities",
    "problem.entity_id": "an entity's id: its kind, a dot and its name, in lower case",
    "problem.entity_kind": "an entity of one of these kinds: {kinds}",
    "problem.new_key": "its key can't be used, so it gets a new one: choose its entities again",
    "problem.key_given": ("a zone's key is given by number: leave it out for a new zone; to rename one, remove the "
                          "zone and add it again"),
    "sim.note.rain_in_hour": ("Nights with rain in their window: {nights}. There the replay takes each hour's rain "
        "as a steady rate and the raining flag as on whenever it rained; the real rule reads the flag and the "
        "last minutes' rain, so it may have decided otherwise."),
    "sim.note.cost_estimated": "Costs are estimates: the house is taken at its expected month.",
    "sim.note.gust_recorded": "Gusts are each hour's recorded maximum; an hour without one uses its mean wind.",
    "sim.note.gust_estimated": "No gust history: each hour's mean wind stands in for the gust.",
    "sim.note.forecast_none": "No forecast: rain ahead never holds a night, so the replay waters more than with one.",
    "sim.note.forecast_perfect": ("A perfect forecast: the rain that fell is foreseen exactly, so the replay waters "
        "less than with a real one."),
    "sim.note.start_fresh": "Starts as a new install, its balance run from {spin_up_from}.",
    "sim.note.start_mid_month": ("It starts inside a billing month: the replay has that whole month's money for the "
                                 "days that are left of it."),
    "sim.note.dry_run_books_nothing": (
        "Counted as a dry run: no night lowers the water deficit, so every night waters again."),
    "sim.note.tank_left_out": ("The tank isn't counted: with no fixed fill rate the replay can't refill it. It waters "
                               "as from an unlimited supply."),
    "sim.note.station_gaps": "The station's history has gaps: see the days and months listed.",
    "sim.note.station_gaps_many": ("More than a fifth of the hours lack some of the station's data: take these figures "
                                   "with care."),
    "sim.note.solar_by_normal": "A missing solar reading by day takes the hour's evaporation from the month's "
                                "normal; at night it is 0.",
    "sim.note.ledger_dry_run": ("The integration was in dry run in this period: beside the replay is what a dry run "
        "booked, not water used."),
    "sim.note.ledger_mixed": "In this period the integration watered on some days and ran a dry run on others.",
    # editing the settings (F-226, F-232): what the window's form and page say, what a save asks first
    "settings.inputs": "Weather and controller",
    "settings.site": "In use: {latitude}, {longitude}, {elevation_m} m. What is left empty here is Home Assistant's "
                     "own location, where sunrise always comes from.",
    "settings.site.settings": "{name} {value} (set here)",
    "settings.site.home": "{name} {value} (Home Assistant)",
    "settings.window.enough": "Over the coming year it has time to water every night.",
    "settings.window.short": ("Over the coming year it is empty on {empty} nights and shorter than the shortest pass "
                              "on {short} nights."),
    "settings.window.long": "It is longer than 16 hours on {long} nights: check it isn't meant to be shorter.",
    # suggestions by soil and sprinkler type (F-235)
    "soil.intro": ("Typical longest passes before the water needs a rest to soak in, on flat ground, for "
                   "spray heads that give about {spray} mm an hour and rotors that give {rotor}; longer where less "
                   "falls, shorter on slopes. The rest between: 30 to 60 minutes, at least 60 on clay. Only a "
                   "suggestion: nothing here is set by it."),
    "soil.row": "{soil}: about {runs}.",
    "soil.zone": "{zone} ({soil}): about {runs}.",
    "soil.runs.both": "{spray} min with spray heads, {rotor} min with rotors",
    "soil.runs.spray": "{spray} min with spray heads",
    "soil.runs.rotor": "{rotor} min with rotors",
    "soil.clay": "Clay",
    "soil.clay_loam": "Clay loam",
    "soil.loam": "Loam",
    "soil.sandy_loam": "Sandy loam",
    "soil.sand": "Sand",
    "soil.of.clay": "clay",
    "soil.of.clay_loam": "clay loam",
    "soil.of.loam": "loam",
    "soil.of.sandy_loam": "sandy loam",
    "soil.of.sand": "sand",
    "settings.left_out": ("Some stored settings can't be used, and are left out here: {problems}. Set what you "
                          "need in its part. Nothing changes until you save, and then what is left out is gone."),
    "settings.ask.watering": "It is watering now. The change applies at once, for the rest of the night too; the pass "
                             "under way ends as planned.",
    "settings.ask.night": "Tonight's watering isn't over. The change applies at once, for the rest of the night too.",
    "settings.ask.watering_ends": "It is watering now, and the new window isn't open at this hour: tonight's "
                                  "watering stops after this pass. What is left waits for the next night: the night "
                                  "of {night} isn't begun again.",
    "settings.ask.night_ends": "Tonight's watering isn't over, and the new window isn't open at this hour: it stops as "
                               "you save. What is left waits for the next night: the night of {night} isn't begun "
                               "again.",
    "settings.ask.new_zone": "The new zone waters from the next night on, not tonight.",
    "settings.ask.deciding": "A sensor that says how dry a zone is, or what the weather does, counts for the next "
                             "night: this one is already decided.",
    "settings.preview.inputs": "The plan can't be worked out with an entity just changed: it shows after saving.",
    "settings.ask.force": "{force} is set for the night of {night}. Saving cancels it.",
    "settings.ask.since_run": "Your settings changed after this simulation. What you tried is applied, but the result "
                              "can be different from the one you saw.",
    "settings.refused.zone_gone": "A zone of this trial isn't in your settings any more. Nothing was changed.",
    "settings.ask.remove": "Remove {zone}? Its settings and entities go, and what is known of its deficit. Its past "
                           "runs stay in the books.",
    "settings.coverage.need": "On an average day of the hottest month the zones need about {need_l} L.",
    "settings.coverage.window": "The window is too short: it is {window_pct} of the time that takes.",
    "settings.coverage.tank": "The tank fills too slowly: it can give {tank_pct} of it.",
    "settings.coverage.left_out": "Left out, with no flow estimate: {zones}.",
    "settings.ask.site_far": "The site is {km} km from Home Assistant's location, where sunrise comes from.",
    # the panel (F-232): what its buttons say and ask, and short states
    "panel.off": "Off: no night runs. This is what tonight would be.",
    "panel.dry_run.plan": "Dry run: no valve opens. This is what tonight would be.",
    "panel.dry_run.night": "Dry run: no valve opens.",
    "panel.dry_run.says": "Dry run, no valve opens: {says}.",
    "panel.force.off": "Off: nothing can be forced.",
    "panel.force.dry_run": "Dry run: forcing waters on paper only. No valve opens and nothing is spent.",
    "panel.force.live": "Live: forcing opens the valves.",
    "panel.off.no_plan": "Off: no night runs.",
    "panel.mode_changed": "{mode}: the mode changed, so the night under way ends.",
    "panel.last_stopped.dry_run": "The last dry run stopped: {says}.",
    "panel.last_stopped.live": "The last night stopped: {says}.",
    "panel.and_last": "{says} {last}",
    "panel.limit.12_months": "the last 12 months' limit holds this month's down",
    "panel.doing.dry_run": "Dry run, no valve opens: {zone} would water {minutes} min, until {end}.",
    "panel.confirm.cut_dry_run": "Nothing more is simulated tonight.",
    "panel.confirm.ends_dry_night": " The dry-run night under way ends.",
    "panel.skip": "Skip tonight",
    "panel.unskip": "Don't skip",
    "panel.pause": "Pause",
    "panel.resume": "Resume",
    "panel.held.tank": "The tank doesn't hold enough for the rest.",
    "panel.held.time": "There isn't time for the rest.",
    "panel.held.shortest": "Too little for the shortest pass.",
    "panel.cancel_force": "Cancel the watering",
    "panel.go_back": "Go back",              # instead of "Cancel", where that could mean the watering (D-88)
    "panel.confirm.cut": "Nothing more is watered tonight.",
    "panel.confirm.cut_now": "Only this one ends. The next night goes on as planned.",
    "panel.confirm.tank_full": (
        "Only when you have seen it full: the estimate goes to {litres} L. A level sensor that still reads far "
        "less is then ignored, until you save the tank's settings."),
    "panel.confirm.mode.off": "No night runs until you change it back.{ends}{forced}",
    "panel.confirm.mode.dry_run": "Nights run on paper only: no valve opens.{ends}{forced}",
    "panel.confirm.mode.live": "From then on Sprink-O-Matic opens the valves by itself.{ends}{forced}",
    "panel.confirm.ends_night": " The watering under way ends.",
    "panel.confirm.drops_force": " The forced watering set for tonight is cancelled.",
    "panel.confirm.cancel_force": (
        "The forced watering set for tonight is cancelled. Tonight is then watered as planned."),
    "panel.confirm.budget_care": "Budget care goes from {was} to {care}. {says}",
    "panel.refused.read_only": "Your user may look, but not change anything.",
    "panel.refused.no_entity": "Its entity is disabled or gone in Home Assistant.",
    "panel.valve.closing": "its valve is being switched off",
    "panel.valve.left_open": "its valve is still on",
    "panel.probe.used": "used",
    "panel.probe.first": "used in part, on a first calibration",
    "panel.probe.learning": "doesn't count yet, still calibrating",
    "panel.probe.flat": "doesn't count, its reading hardly changes as the soil dries",
    "panel.probe.unsteady": "doesn't count, its readings don't follow the balance",
    "panel.probe.order": "doesn't count, its soaked and dry readings don't fit together",
    "panel.probe.no_reading": "no reading",
    "panel.probe.stale": "its last reading is too old",
    "panel.probe.stuck": "its reading never moves",
    "panel.probe.spike": "its reading jumped",
    "panel.probe.battery": "its battery is low",
    # its two readings, and what it waits for to count in full (`dryness.Wait`), by its stage
    "panel.probe.points": "Soaked: {soaked} · Dry: {dry}",
    "panel.probe.point.typed": "{value}% (typed)",
    "panel.probe.point.learned": "{value}% (worked out)",
    "panel.probe.point.none": "not yet",
    "panel.probes.short.soaking": "Soil probes: waiting for a soaking",
    "panel.probes.short.draining": "Soil probes: waiting for the soil to drain",
    "panel.probes.short.drying": "Soil probes: calibrating, {dried} of {of} mm",
    "panel.probes.short.cap": "Soil probes: waiting for rain or a watering",
    "panel.probes.short.unclear": "Soil probes: calibrating, {dried} of {of} mm",
    "panel.probes.short.first": "Soil probes: first calibration, {part}% of their trust",
    "panel.probes.short.flat": "Soil probes: one can't tell how dry the soil is",
    "panel.probes.short.unsteady": "Soil probes: one doesn't follow the balance",
    "panel.probes.short.order": "Soil probes: readings to correct",
    "panel.probes.wait.soaking": (
        "Rain figures went missing, so the balance may be off. Calibrating goes on after a soaking: at least "
        "{rain} mm of rain in 24 hours, or a real watering, that leaves no deficit. Without one, about {date}."),
    "panel.probes.wait.dry_run": "A dry run's waterings don't count.",
    "panel.probes.wait.draining": (
        "Readings count once the soil has drained, {drained} hours after the last rain or watering. Hours left: "
        "{hours}."),
    "panel.probes.wait.first_after": "The first calibration comes once the zone has then dried {of} mm.",
    "panel.probes.wait.drying": "Calibrating as the soil dries: {dried} of {of} mm for a first calibration.",
    "panel.probes.wait.by": "With no rain or watering, it gets there about {date}.",
    "panel.probes.wait.cap": (
        "The balance is at its driest, {cap} mm, and can't follow the soil any further. Calibrating goes on after "
        "rain or a watering."),
    "panel.probes.wait.unclear": (
        "The soil has dried {dried} mm and the reading hasn't clearly fallen with it. At {of} mm it will be known "
        "whether the probe can tell."),
    "panel.probes.wait.first": (
        "First calibration, from {dried} mm of drying. It counts for {part}% of the trust set for the probes, and "
        "for all of it at {of} mm, in one dry spell or several."),
    "panel.probes.wait.flat": (
        "One step of its reading is worth {step} mm of deficit, too much to tell how dry the soil is."),
    "panel.probes.wait.flat.none": (
        "Its reading doesn't fall as the soil dries, so it can't tell how dry the soil is."),
    "panel.probes.wait.flat.do": (
        "Nothing stops for it. Check that it is well in the soil, or move it to another spot."),
    "panel.probes.wait.unsteady": (
        "Its readings are {off} mm away from the balance on average, too far to use. If the probe was moved, it "
        "calibrates itself again as the soil dries."),
    "panel.probes.wait.order": (
        "The soaked reading must be higher than the dry one, and it isn't. Waiting doesn't solve it: check that "
        "the probe is well in the soil, and type both readings in the zone's settings."),
    "panel.probes.until.balance": "Meanwhile the zone goes by the balance alone.",
    "panel.probes.until.others": "Meanwhile the zone goes by its other probes and the balance.",
    "panel.probes.skip_wait": "To skip the wait, type both readings in the zone's settings.",
    "panel.probes.how": (
        "From {drained} hours after the last rain or watering, each hour's reading is set against the balance, "
        "which is this integration's own count of how dry the soil is. That tells what a point of the reading is "
        "worth. More drying makes it surer, and the latest counts most, so a probe that was moved corrects itself."),
    "panel.probes.how.limit": (
        "A probe is calibrated against the balance, so a wrong balance gives wrong probes. If the plants look "
        "thirsty or the soil stays wet, correct the zone's crop coefficient in its settings."),
    # the page itself (F-232, D-57): its headings, lines and buttons
    # Home at a glance (D-73, core/home.py): a zone's state, the banner, a day's mark, and the page's own
    "panel.state.watering": "Watering until {until}",
    "panel.state.watered": "Watered tonight",
    "panel.state.water": "Waters tonight",
    "panel.state.no_water": "Doesn't water tonight",
    "panel.state.held": "Waits: {why}",
    "panel.state.wont_water": "Doesn't water: {why}",
    "panel.state.paused": "Paused",
    "panel.state.skipped": "Skipped tonight",
    "panel.state.dropped": "Didn't get water tonight",
    "panel.state.off": "Off",
    "panel.state.no_plan": "No plan yet",
    "panel.state.paper": "{says} (dry run)",
    "panel.state.later.paused": "{says}. Paused from the next night",
    "panel.state.later.skipped": "{says}. The next night is skipped",
    "panel.why.no_plan": "no plan yet",
    "panel.why.dropped": "got no water in the end",
    "panel.why.no_wind": "no wind data",
    "panel.why.unreachable": "the controller can't be reached",
    "panel.lack.no_wind": "{names} can't be read: no zone waters without knowing the wind.",
    "panel.lack.unreachable": "The controller can't be reached ({names}): no zone waters until it can.",
    "panel.lack.starting": "Just started. These have no value yet: {names}.",
    "panel.lack.unread": "Can't be read: {names}.",
    "panel.lack.missing_entity": "Doesn't exist: {names}.",
    "panel.lack.disabled_entity": "Disabled: {names}.",
    "panel.lack.no_statistics": "Without the statistics that its input needs: {names}.",
    "panel.lack.no_hourly_forecast": "Without an hourly forecast: {names}.",
    "panel.lack.no_run_time": "Valves that only Home Assistant closes, for lack of a run-time number: {names}.",
    "panel.state.wait.busy": "Waits for another watering",
    "panel.state.wait.pause": "Waits: paused while in use",
    "panel.state.wait.hold": "Waits while in use",
    "panel.state.wait.rain": "Waits for the rain",
    "panel.state.wait.wind": "Waits for the wind",
    "panel.state.wait.tank": "Waits for the tank",
    "panel.state.wait.unreachable": "Waits for the controller",
    "panel.banner.good": "All in order",
    "panel.banner.watering": "Watering",
    "panel.banner.waiting": "Waiting",
    "panel.banner.held": "Waiting",
    "panel.banner.some": "Not every zone waters tonight",
    "panel.banner.paused": "Paused",
    "panel.banner.short": "The last night ended early",
    "panel.banner.warned": "Something to look at",
    "panel.banner.problem": "There is a problem",
    "panel.banner.wont_water": "It won't water tonight",
    "panel.banner.off": "Off",
    "panel.banner.dry_run": "Dry run",
    "panel.banner.says.off": "No night runs.",
    "panel.banner.says.dry_run": "No valve opens.",
    "panel.banner.mode.off": "Off: no night runs.",
    "panel.banner.mode.dry_run": "Dry run: no valve opens.",
    "panel.banner.waters_from": "Tonight's watering, from {start}: {zones}.",
    "panel.banner.waters": "Tonight's watering: {zones}.",
    "panel.banner.would_water_from": "Tonight would water, from {start}: {zones}.",
    "panel.banner.would_water": "Tonight would water: {zones}.",
    "panel.banner.would": "{zone} would water {minutes} min, until {end}.",
    "panel.banner.between": "The night is under way, between waterings.",
    "panel.banner.sentence": "{says}.",
    "panel.banner.no_window": "No watering tonight: {why}.",
    "panel.banner.plan_failed": ("The plan for the next night couldn't be made. It is tried again every hour; Home "
                                 "Assistant's log says why."),
    "panel.banner.no_plan": "There is no plan for the next night yet.",
    "panel.banner.none": "No zone needs water tonight.",
    "panel.banner.none_held": "No watering tonight. {why}.",
    "panel.day.watered": "watered, {what}",
    "panel.day.theirs": "watered by someone else, {what}",
    "panel.day.part": "watered, {what}, of it {estimated}{theirs} L by someone else",
    "panel.day.paper": "dry run: would have watered {what}",
    "panel.day.litres": "{estimated}{litres} L",
    "panel.day.minutes": "{minutes} min of unknown litres",
    "panel.day.rained": "rained {mm} mm",
    "panel.day.waited": "waited: {why}",
    "panel.day.stopped": "the night stopped: {why}",
    "panel.day.wont_water": "didn't water: {why}",
    "panel.day.paused": "{why}",
    "panel.day.taken": "a forced watering took its place",
    "panel.day.nothing": "didn't need water",
    "panel.day.none": "no record",
    "panel.sim.night.watered": "Watered",
    "panel.sim.night.problem": "There was a problem",
    "panel.sim.night.money": "No money left",
    "panel.sim.night.rain": "Waited for the rain",
    "panel.sim.night.waited": "Waited",
    "panel.sim.night.rested": "Rested",
    "panel.sim.night.not_needed": "Not needed",
    "panel.page.days": "Last {days} days",
    "panel.page.day": "{day}: {says}",
    "panel.page.days_more": "See more: the deficit in a chart",
    "panel.page.days_chart": (
        "Each zone's deficit over the last {days} days, as a share of the deficit at which it waters: at 100% it "
        "needs water. The dots are its waterings."),
    "panel.page.days_none": "There is no history yet. It fills in by itself, hour by hour.",
    "panel.page.days_failed": "Home Assistant's history couldn't be read: {error}",
    "panel.page.days_spare": "Under 0% it has water to spare.",
    "panel.page.days_over": "more than {percent}%",
    "panel.page.days_under": "less than {percent}%",
    "panel.page.days_limit": "Needs water",
    "panel.page.days_waterings": "{name}, waterings",
    "panel.page.days_day": "Day",
    "panel.page.zone_more": "More about {name}",
    "panel.page.plan_open": "See the night",
    "panel.page.plan_now": "now",
    "panel.page.plan_so_far": "So far. What comes next depends on the night: the wind, the rain and the tank.",
    "panel.page.plan_none": "No watering in this night.",
    "panel.page.row_window": "Watering window",
    "panel.page.row_cost": "Cost",
    "panel.page.row_zone": "{minutes} min · {litres} L",
    "panel.last.mm": "{mm} mm",
    "panel.last.ended": "ended {at}",
    "panel.last.raining": "raining now",
    "panel.last.so_far": "raining now, so far",
    "panel.last.by_forecast": "by the forecast",
    "panel.last.no_rain": "none of {mm} mm or more recorded",
    "panel.last.no_watering": "none recorded",
    "panel.last.zone": "Last watering: {says}",
    "panel.last.with_mm": "{what} ({mm} mm)",
    "panel.last.regular": "regular night",
    "panel.last.forced": "forced watering",
    "panel.last.theirs": "by someone else",
    "panel.page.figure.last_rain": "Last rain",
    "panel.page.figure.last_watering": "Last watering",
    "panel.page.figure.limit": "What limits tonight",
    "panel.page.figure.water": "Water planned for tonight",
    "panel.page.figure.zones": "Zones tonight",
    "panel.page.figure.tank": "Tank",
    "panel.page.figure.month_cost": "Month's cost",
    "panel.page.figure.month_litres": "Month's water",
    "panel.page.figure_of": "of {total}",
    "panel.page.figure_litres": "{litres} L",
    "panel.page.figure_minutes": "{minutes} min",
    "panel.page.figure_no_plan": "no plan yet",
    "panel.page.figure_water_given": "Water tonight",
    "panel.page.figure_so_far": "given so far",
    "panel.page.figure_no_level": "level not known yet",
    "panel.page.figure_spent": "spent, with no limit",
    "settings.about.home": (
        "Which figures the panel's Home shows at its top, up to four of them, and with how many decimals the panel "
        "writes money. It changes nothing in the watering."),
    "panel.page.title": "Irrigation",
    "panel.page.loading": "Loading…",
    "panel.page.unloaded": "Sprink-O-Matic isn't loaded. This page comes back by itself once it is.",
    "panel.page.too_old": "This page is older than the integration. Reload the page.",
    "panel.page.lost": "Lost the connection to Home Assistant. Trying again…",
    "panel.page.lost_answer": "The connection to Home Assistant was lost before the answer.",
    "panel.page.lost_done": "It isn't known whether it was done.",
    "panel.page.failed": "Couldn't do it: {error}",
    "panel.page.mode": "Mode",
    "panel.page.alert": "Alert",
    "panel.page.tonight": "Tonight",
    "panel.page.window": "Watering window: {start} – {end}",
    "panel.page.cost": "Cost: {cost}",
    "panel.page.zones": "Zones",
    "panel.page.about": "about {figure}",
    "panel.page.force_open": "Force…",
    "panel.page.force_title": "Force irrigate",
    "panel.page.force_set": "Set for tonight: {label}",
    "panel.page.force_zone": "{mm} mm · {litres} L · {minutes} min",
    "panel.page.force_total": "In all {litres} L, {minutes} min",
    "panel.page.force_cost": "Cost {cost}: {budget} from the budget, {extra} extra",
    "panel.page.force_starts": "Starts {when}",
    "panel.page.amount": "Water this much instead",
    "panel.page.amount_hint": "Empty: what each zone is short",
    "panel.page.last_night": "Last night",
    "panel.page.no_night": "No night yet.",
    "panel.page.costs": "Costs",
    "panel.page.water": "Water",
    "panel.page.water_month": "{litres} L this month",
    "panel.page.water_none": "Sprink-O-Matic hasn't watered yet this month.",
    "panel.page.water_zone": "{litres} L",
    "panel.page.water_last": "Last night ({when}): {litres} L",
    "panel.page.water_last_dry": "Last night ({when}), a dry run: {litres} L on paper",
    "panel.page.water_paper": "Nights of a dry run aren't in this month's litres: no valve opened.",
    "panel.page.water_from": "Litres worked out from the flow and the minutes watered.",
    "panel.page.water_outside": "{litres} L watered by someone else this month: not in these litres, nor in the cost",
    "panel.page.water_free": ("By your tariff this water costs nothing, so there is no cost to show, and budget care "
                              "changes nothing."),
    "panel.page.money": "Money",
    "panel.page.money_spent": "{spent} of {cap} · {days} days left",
    "panel.page.money_spent_open": "{spent} spent · {days} days left",
    "panel.page.money_left": "{left} left this month",
    "panel.page.money_year": "Last 12 months: {spent} of {year}",
    "panel.page.money_extra": "Extra past the budget: {extra} this month, {extra_12} in 12 months",
    "panel.page.money_by_house": "Worked out from the house's use you set in the {budget}. The bill may differ.",
    "panel.page.money_by_flow": "Worked out from the flow and the minutes watered. The bill may differ.",
    "panel.page.money_by_house_flow": (
        "Worked out from the house's use you set in the {budget}, and the flow and the minutes watered. The bill may "
        "differ."),
    "panel.page.money_by_before": "Some of those months were worked out. Their bills may differ.",
    "panel.page.money_by_budget": "budget",
    "panel.page.care": "Budget care",
    "panel.page.tank": "Tank",
    "panel.page.tank_level": "{level} of {capacity} L",
    "panel.page.tank_unknown": "level not known yet; it holds {capacity} L",
    "panel.page.tank_unknown_means": "Until it is known, no water from it is counted.",
    "panel.page.tank_available": "{available} L to water with, above the {reserve} L reserve",
    "panel.page.tank_filling": "filling",
    "panel.page.tank_full_at": "Last set full {when}",
    "panel.page.back": "Back",
    "panel.page.cancel": "Cancel",
    "panel.page.close": "Close",
    "panel.page.settings": "Settings",
    "panel.page.settings_rest": "These are in Configure too, with the editor for all of them as YAML: Settings, "
                               "Devices & services, Sprink-O-Matic.",
    "panel.page.settings_all_advanced": "All of this page is advanced: the switch above shows it.",
    "panel.page.settings_zone_add": "Add a zone",
    "panel.page.settings_zone_up": "Move up",
    "panel.page.settings_zone_remove": "Remove",
    "panel.page.settings_clear": "Clear: {label}",
    "panel.page.settings_row_upto": "Up to ({unit})",
    "panel.page.settings_row_price": "Price",
    "panel.page.settings_row_add": "Add a row",
    "panel.page.settings_row_remove": "Remove row {row}",
    "panel.page.settings_unsaved": "not saved",
    "panel.page.settings_advanced": "Advanced",
    "panel.page.settings_advanced_help": "Also shows the settings most gardens never need to change.",
    "panel.page.settings_hidden": "{count} of them are changed.",
    "panel.page.settings_hidden_one": "1 of them is changed.",
    "panel.page.settings_entities": "Entities",
    "panel.page.settings_now": "Now: {value}",
    "panel.page.settings_default": "Default: {value}",
    "panel.page.settings_on": "on",
    "panel.page.settings_off": "off",
    "panel.page.settings_discard": "Discard",
    "panel.page.settings_preview": "See tonight's plan",
    "panel.page.settings_save": "Save",
    "panel.page.settings_anyway": "Save anyway",
    "panel.page.settings_saved": "Saved.",
    "panel.page.settings_refused": "Not saved: see what is marked.",
    "panel.page.settings_unplanned": "No plan with these values: see what is marked.",
    "panel.page.settings_zone_gone": "This zone isn't in your settings any more.",
    "panel.page.settings_stale": "This page was changed elsewhere meanwhile. It shows the new values. What you typed "
                                 "is kept but not saved: check it, then save.",
    "panel.page.settings_plan_now": "Tonight as it is",
    "panel.page.settings_plan_changed": "With your changes",
    "panel.page.simulator": "Simulator",
    "panel.page.sim_about": (
        "Replays past days with other settings: how much water it would have used, what it would have cost "
        "and how many nights it would have watered. It opens no valve, and your settings change only if you "
        "apply a trial."),
    "panel.page.sim_when": "1. Which past days to replay",
    "panel.page.sim_when_hint": "They are days already gone, with their weather. It isn't a setting.",
    "panel.page.sim_which": "Days to replay",
    "panel.page.sim_month": "A whole billing month.",
    "panel.page.sim_month_short": "The rain gauge's history doesn't reach these days with enough before them.",
    "panel.page.sim_dates": "Choose dates",
    "panel.page.sim_dates_hint": "Up to {days} days.",
    "panel.page.sim_first": "First day",
    "panel.page.sim_last": "Last day",
    "panel.page.sim_limits": "Between {first} and {last}.",
    "panel.page.sim_order": "The last day comes before the first one.",
    "panel.page.sim_what": "2. Which settings to try on those days",
    "panel.page.sim_what_hint": (
        "You can change just one or several at once: they are all tried together, in one simulation. "
        "Simulating doesn't touch yours."),
    "panel.page.sim_year": "The most for 12 months, {value}, still counts.",
    "panel.page.sim_own_rest": "With their own, which don't change: {zones}.",
    "panel.page.sim_number": "Type a number.",
    "panel.page.sim_whole": "Type a whole number.",
    "panel.page.sim_least": "{least} or more.",
    "panel.page.sim_between": "From {least} to {most}.",
    "panel.page.sim_none": "You haven't changed anything yet: it is simulated as it is today.",
    "panel.page.sim_one": "You will try 1 change.",
    "panel.page.sim_many": "You will try {count} changes together.",
    "panel.page.sim_run": "Simulate",
    "panel.page.sim_reset": "Back to today's",
    "panel.page.sim_running": "Simulating {period}…",
    "panel.page.sim_part": "{at} of {of}",
    "panel.page.sim_stop": "Stop",
    "panel.page.sim_shorter": "Try a shorter period.",
    "panel.page.sim_nothing": "No simulation yet.",
    "panel.page.sim_done": "Simulation done.",
    "panel.page.sim_period": "Replayed: {period}",
    "panel.page.sim_result": "Result",
    "panel.page.sim_today": "As it is today",
    "panel.page.sim_try": "Trial {n}",
    "panel.page.sim_tried": "What you tried",
    "panel.page.sim_changed": "changed",
    "panel.page.sim_would": "What would have happened",
    "panel.page.sim_water": "Water, about",
    "panel.page.sim_cost": "Cost, about",
    "panel.page.sim_nights": "Nights watered",
    "panel.page.sim_needed": "Days when some zone needed water",
    "panel.page.sim_needed_hint": (
        "Some are normal: a zone reaches its deficit before each watering. Many in a row mean the water "
        "wasn't enough."),
    "panel.page.sim_same_one": "This change moved nothing in this period.",
    "panel.page.sim_same_many": "These {count} changes together moved nothing in this period.",
    "panel.page.sim_real": "What really happened:",
    "panel.page.sim_real_watered": "{litres} L, {cost}. Nights watered: {nights}.",
    "panel.page.sim_real_outside": "Of those, {litres} L came from someone else and aren't in the cost.",
    "panel.page.sim_real_dry": "What it noted in dry run:",
    "panel.page.sim_real_dry_says": "{litres} L. It isn't water used.",
    "panel.page.sim_real_none": "There are no records of this period.",
    "panel.page.sim_each": "What each night did",
    "panel.page.sim_each_hint": "One mark for each night, on the day it began. Press a day to see what each zone did.",
    "panel.page.sim_whose": "Which result",
    "panel.page.sim_open_night": "The days replayed end before this night does.",
    "panel.page.sim_chart": (
        "Each zone's deficit at the end of each day, as a share of the deficit at which it waters in that result: at "
        "100% it needs water. The dots are its waterings."),
    "panel.page.sim_gaps": "Days with some of the station's data missing: {days}.",
    "panel.page.sim_old": "Your settings changed after this simulation. Simulate again to see it with today's.",
    "panel.page.sim_keep": "Keep to compare",
    "panel.page.sim_unkept": "{name} isn't kept: the next simulation takes its place.",
    "panel.page.sim_kept": "Trials kept",
    "panel.page.sim_kept_where": "They are only in this page. Loading it again or closing the app deletes them.",
    "panel.page.sim_full": "There are two to compare already. Remove one to try another.",
    "panel.page.sim_remove": "Remove",
    "panel.page.sim_elsewhere": "{period}. It isn't in the table, which has other days.",
    "panel.page.sim_against": "{name}: {value} (today {today})",
    "panel.page.sim_kept_old": "Made with your earlier settings. To see it with today's, simulate it again.",
    "panel.page.sim_apply": "Apply to my settings",
    "panel.page.sim_apply_ask": "Apply {name}?",
    "panel.page.sim_apply_says": "The values you tried become the real ones, from now on.",
    "panel.page.sim_apply_summer": "It counts in the summer months.",
    "panel.page.sim_apply_winter": "It counts in the winter months.",
    "panel.page.sim_apply_rest": "The rest of your settings stay as they are.",
    "panel.page.sim_apply_no_back": "How it is now won't be kept on this page to go back to.",
    "panel.page.sim_lost_apply": "It isn't known whether {name} was applied. Once connected, if it was, it says that "
                                 "these are your settings already.",
    "panel.page.sim_apply_yes": "Apply",
    "panel.page.sim_applied_one": "Done: the change of {name} is in your settings now.",
    "panel.page.sim_applied_many": "Done: the {count} changes of {name} are in your settings now.",
    "panel.page.sim_mine": "These are your settings already.",
    "panel.page.sim_before": "As it was before",
    "panel.page.sim_back_ask": "Go back to before?",
    "panel.page.sim_back_says": "The values from before become the real ones again, from now on.",
    "panel.page.sim_back_done": "Done: the values from before are in your settings again.",
    "panel.page.sim_no_gauge": "The simulator needs a rain gauge's history, and no rain gauge is set.",
    "panel.page.sim_inputs": "Set the rain gauge",
    "panel.page.sim_no_history": "The rain gauge has no history yet. The simulator needs a month of it.",
    "panel.page.sim_from_day": "The rain gauge's history is still short. The simulator can be used from {day} on.",
    "panel.page.sim_not_dry": (
        "It isn't the dry run: that is a mode, which goes through each night as it comes without opening a "
        "valve. This replays days already gone."),
    "panel.page.sim_alone": (
        "If you change several at once, the result is of all of them together. To know what one does, try it "
        "alone."),
    "panel.page.debug": "Debug",
    "panel.page.debug_hint": "Why it decided what it decided",
    "panel.page.debug_tonight": "Tonight",
    "panel.page.debug_plan": "The plan: tonight has not begun",
    "panel.page.debug_last_night": "Last night",
    "panel.page.debug_inputs": "Inputs",
    "panel.page.debug_gaps": "Gaps",
    "panel.page.debug_runs": "Runs",
    "panel.page.debug_state": "State",
    "panel.page.debug_refresh": "Refresh",
    "panel.page.debug_as_of": "As of {when}",
    "panel.page.debug_checks": "Checks",
    "panel.page.debug_run": "The night",
    "panel.page.debug_dropped": "{count} older steps left out",
    "panel.page.debug_none": "Nothing",
    "panel.page.debug_rule": "Rule",
    "panel.page.debug_effect": "Effect",
    "panel.page.debug_at": "At",
    "panel.page.debug_fresh": "ok",
    "panel.page.debug_stale": "stale (limit {limit} min)",
    "panel.page.debug_unavailable": "unavailable",
    "panel.page.debug_age": "{minutes} min ago",
    "panel.page.debug_unset": "not set",
    "panel.page.debug_last_hour": "Last hour counted: {when}",
    "panel.page.debug_filled": "Hours filled from the month's normals",
    "panel.page.debug_rain_gaps": "Hours with no rain reading",
    "panel.page.debug_missing": "Hours missing an input",
    "panel.page.debug_runs_shown": "{shown} of {total}, newest first",
    "panel.page.debug_more": "More",
    "panel.page.debug_failed": "The debug view couldn't be read: {error}",
    "panel.page.menu": "Menu",
    "panel.page.home": "Home",
    "panel.page.waited": "Waited {minutes} min: {says}",
    "panel.probes": "Soil probes: {probe} by the probes, {model} by the balance",
    "panel.page.probe": "{name}: {says}",
    "panel.page.probes_how": "How this is worked out",
    "panel.page.probe_readings": "Type the readings",
    "panel.page.stopped": "Stopped early: {says}",
    "panel.page.forced_night": "A forced watering.",
    "panel.limit_off.pacing": "pacing spreads the waterings instead",
    "panel.limit_off.no_brakes": "budget care is No reserve",
    "panel.limit_off.yolo": "budget care is No limit",
    "panel.limit_off.force": "a forced night",
    "panel.limit_off.unlimited": "the money left pays any amount of water",
    "panel.room_by.budget": "tonight's limit",
    "panel.room_by.money": "the money left this month",
    "panel.room_by.absolute_max": "the absolute maximum",
    "panel.room_by.none": "nothing",
    "settings.option.budget_spread.expected": (
        "A nightly limit: the month's money over the waterings the weather will ask for."),
    "settings.option.budget_spread.calendar": "A nightly limit: the month's money over the nights left.",
    "settings.option.budget_spread.pacing": "No nightly limit: the waterings wait longer when the money is short.",
    "panel.gone.0": "not sent this month",
    "panel.gone.1": "sent once this month",
    "panel.gone.2": "sent twice this month, the most there is",
    "panel.gone.off": "off, by its setting in Budget",
    "panel.page.weight": "importance {weight}",
    "panel.page.short_night": "Last short night, {night}: {litres} L shared by zone importance",
    "panel.page.short_night_min": ("Last short night, {night}: {litres} L (about {minutes} min) shared by zone "
                                   "importance"),
    "panel.page.short_night_zone": "{name}, importance {weight}: {litres} L, {left}",
    "panel.page.short_night_dropped": "{name}, importance {weight}: nothing, its part was under its minimum dose",
    "panel.page.night_limit": "Nightly limit {litres} L",
    "panel.page.night_limit_min": "Nightly limit {litres} L (about {minutes} min)",
    "panel.page.night_no_limit": "No nightly limit: {why}",
    "panel.page.night_room": "Tonight may use {litres} L, set by {by}",
    "panel.page.night_room_min": "Tonight may use {litres} L (about {minutes} min), set by {by}",
    "panel.page.night_room_open": "No limit on tonight's water",
    "panel.page.night_max": "Absolute maximum {litres} L a night",
    "panel.page.spread": "Making the money last",
    "panel.page.gone": "Money-gone notice: {says}",
    "panel.page.gone_first": "the first {when}",
    "panel.warn.settings_held": ("These stored settings can't be used, so nothing is watered: {why}. The rest goes "
                                 "on with the last ones that worked. Set them here and save: then the mode you had "
                                 "comes back by itself."),
    "panel.warn.settings_held_off": ("These stored settings can't be used, so nothing is watered: {why}. The rest goes "
                                     "on with the last ones that worked. Set them here and save. The mode stays Off "
                                     "until you choose another."),
    "panel.keep_off": "Leave it Off",
    "panel.ask.keep_off": "Leave the mode Off?",
    "panel.confirm.keep_off": "It stays Off after the settings are put right, until you choose another.",
    "panel.warn.settings_passed": ("These stored settings can't be used: {why}. The watering doesn't depend on them "
                                   "and goes on. Set them here and save."),
    "panel.warn.state_lost": ("This part of what was saved couldn't be read, and starts over: {parts}. Watering "
                              "depends on it, so the mode is Off. Look at what is shown now (press Tank full when "
                              "the tank is full), then choose the mode again."),
    "panel.warn.state_restarted": ("This part of what was saved couldn't be read, and starts over: {parts}. Watering "
                                   "goes on, and there is nothing to do."),
    "panel.warn.night_max_under_doses": ("The absolute maximum per night, {max_l} L, is under the sum of "
        "the zones' minimum doses, {than_l} L."),
    "panel.warn.night_max_under_largest_dose": ("The absolute maximum per night, {max_l} L, is under the "
        "largest zone's minimum dose, {than_l} L."),
    "panel.warn.night_max_over_window": ("The absolute maximum per night, {max_l} L, is more than the "
        "window can deliver, about {than_l} L."),
    "panel.warn.night_max_reached": ("The night of {night} reached the absolute maximum per night, "
        "{max_l} L: a wrong setting or a bug."),
    "panel.warn.night_failed": "Watering has not run since the night of {night}: {why}.",
    "panel.warn.night_broke": "The night of {night} started but couldn't go on: {why}.",
    "panel.warn.extreme_suggest": ("{zone} has been at or past the extreme deficit ({mm} mm) since "
        "{since}: Force full, or more importance for it, may help."),
    "panel.warn.need_window": ("The window is too short for what the zones need: on most of the last nights that "
                               "owed water, watering didn't end inside it, whatever the budget."),
    "panel.warn.need_wind": ("The wind limits leave too little calm for what the zones need: on most of the last "
                             "nights that owed water, watering waited for calm until the window ended, whatever "
                             "the budget."),
    "panel.warn.need_tank": ("The tank fills too slowly for what the zones need: on most of the last nights that "
                             "owed water, watering waited for it until the window ended, whatever the budget."),
    "panel.warn.need_night_max": ("The absolute maximum per night is under what the zones need: it cut most of the "
                                  "last nights that owed water, whatever the budget."),
    "panel.warn.budget_gone": "This month's money is gone: {estimated}{spent} of {cap} spent.",
    "panel.warn.price_lost": ("A price of the water tariff is lost ({prices}): the money pays for no water that needs "
                              "it. Type it again in Configure → Tariff, where it shows as ?."),
    "panel.warn.coverage_short": ("On an average day of the hottest month the zones need about {need_l} "
        "L: the window is {window_pct} of the time that takes; the tank "
        "can give {tank_pct} of it."),
    "panel.warn.uneven_weight": ("{zone} was left drier than the other zones on {nights} of the "
        "last {of} short nights: an importance of {suggested} (now {weight}) "
        "would have evened them."),
    "panel.warn.flow_changed": ("{zone}'s flow changed: it was {was} L/min and now looks like {now} L/min. "
        "It is being learned again."),
    "panel.warn.meter_silent": ("{zone}'s meter didn't report in its last {runs} runs: they counted its "
        "flow x the minutes."),
    "panel.warn.meter_off": ("{zone}'s meter says {measured} L/min; between {least} and {most} was expected: "
        "check the meter or the estimate."),
    "panel.warn.estimate_missing": "{zone} has a meter but no estimated flow: it isn't watered until it has one.",
    "panel.warn.tank_assumed": ("The tank is in fallback mode: no sensor has counted it since {since}, so its fill "
        "rate counts it. That count is assumed: if the tank isn't really filling, the pump can run dry. Check the tank "
        "and its sensor."),
    "panel.warn.tank_held": ("No sensor has counted the tank since {since}: the watering stops once the count is at "
        "the reserve. Check the tank and its sensor, or press Tank full if the tank is full."),
    "panel.warn.tank_held_low": ("The tank's sensor has been silent since {since}, and its last reading was low"
        " ({read} L): the count "
        "holds and the watering ends at the reserve. If the tank has water, press Tank full to carry on by "
        "the fill rate."),
    "panel.warn.tank_ignored": ("The tank's level sensor is ignored since {since}: Tank full was pressed while "
        "it read {read} L. The "
        "fill rate counts the tank: if it isn't really filling, the pump can run dry. " + _TANK_AGAIN),
    "panel.warn.tank_ignored_flow": ("The tank's level sensor is ignored since {since}: Tank full was pressed "
        "while it read {read} L. While "
        "it works, the fill flow sensor counts the tank: if that is wrong too, the pump can run dry. "
        + _TANK_AGAIN),
    "panel.warn.tank_ignored_held": ("The tank's level sensor is ignored since {since}: Tank full was pressed "
        "while it read {read} L. No "
        "fill rate is set, so the count only falls: nothing refills it but the Tank full button. "
        + _TANK_AGAIN),
    "panel.warn.tank_ignored_again": ("The tank's level sensor is ignored since {since}, when Tank full was "
        "pressed while it read {read} L."
        " It seems to work again. To put it back in use, save the page Tank and meters, in the panel's Settings or "
        "in Configure; until then the tank is counted without it."),
    "panel.warn.refill_small": ("The tank may not be filling: look at it first, the pump can run dry. For {nights} "
        "nights it wasn't counted full, and the watering can be held. If it is full, correct the zones' estimates "
        "or the house's assumed use, and press Tank full: both."),
    "panel.flow.meter": "Flow {lpm} L/min, measured",
    "panel.flow.estimate": "Flow about {lpm} L/min",
    "panel.page.warnings": "Warnings",
    "panel.page.dismiss": "Dismiss",
    "panel.page.site_settings": "Site settings",
    "panel.page.probes_settings": "Probe settings",
    "panel.page.tank_settings": "Tank settings",
    "panel.page.window_settings": "Watering window settings",
    "panel.page.waits_settings": "Waits settings",
    "panel.page.budget_settings": "Budget settings",
    "panel.page.tariff_settings": "Tariff settings",
    "panel.page.zones_settings": "Zone settings",
    "panel.page.home_settings": "Home settings",
    "panel.page.inputs_settings": "Inputs",
    "panel.page.restore": "Restore",
    "panel.page.dismissed": "Dismissed warnings",
    "panel.page.dismissed_none": "No dismissed warnings.",
    "panel.page.dismissed_at": "Dismissed {at}",
    "panel.page.not_holding": "doesn't hold now",
    # the summary of what happened (F-234)
    "recap.end": "Irrigation from {first} to {last}.",
    "recap.mid": "Irrigation so far this month, from {first} to {last}.",
    "recap.day": "{month} {day}",
    "recap.watered": "Watered: {zones}.",
    "recap.watered_paper": "On paper (dry run), it would have watered: {zones}.",
    "recap.paper_unknown": ("On paper (dry run): what Live would have watered isn't known, because the month's weather "
                            "couldn't be replayed."),
    "recap.zone": "{zone} on {nights} nights, {estimated}{litres} L",
    "recap.zone_once": "{zone} on 1 night, {estimated}{litres} L",
    "recap.none": "No zone was watered.",
    "recap.none_ours": "Sprink-O-Matic watered no zone.",
    "recap.outside": "Someone else watered {estimated}{litres} L, which isn't in these figures.",
    "recap.covered_end": "About {pct}% of what the zones needed was covered.",
    "recap.covered_mid": "This month is on course to cover about {pct}% of what the zones need.",
    "recap.gone": "The month's money ran out on {day}.",
    "recap.stopped": "Nights stopped early: {reasons}.",
    "recap.alerts": "Alerts: {alerts}.",
    "recap.calm": "Nothing unusual.",
    "recap.alert.rain_unknown": "no rain data",
    "recap.alert.rain_unknown_some": "no rain data, some zones held",
    "recap.alert.rain_unknown_probes": "no rain data, going by the soil probes",
    "recap.alert.force_gave_up": "a forced watering that couldn't finish",
    "recap.alert.run_ended_early": "a run closed before its end",
    "recap.alert.night_max_reached": "the absolute maximum per night reached",
    "recap.alert.night_failed": "nights that didn't start",
    "recap.alert.night_broke": "nights that couldn't go on",
    "recap.alert.valve_left_open": "a valve left open",
    "recap.alert.state_lost": "something saved that couldn't be read",
    "recap.alert.settings_held": "stored settings that couldn't be used",
    "recap.alert.settings_held_off": "stored settings that couldn't be used",
    "recap.alert.controller_limit": "the controller's run limit too short",
    "recap.alert.station_gaps_unnamed": "weather data missing",
    "recap.alert.station_gaps": "weather data missing",
    "recap.alert.tank_assumed": "the tank in fallback mode, counted by its fill rate",
    "recap.alert.tank_held": "no sensor counting the tank, and its count held",
    "recap.alert.tank_held_low": "the tank's sensor silent after a low reading, and its count held",
    "recap.alert.tank_ignored": "the tank's level sensor ignored, counted by its fill rate",
    "recap.alert.tank_ignored_flow": "the tank's level sensor ignored, counted by its fill flow",
    "recap.alert.tank_ignored_held": "the tank's level sensor ignored, and nothing refilling the count",
    "recap.alert.tank_ignored_again": "the tank's level sensor still ignored, though it seems to work",
    "recap.alert.probes_lost": "no usable soil probe",
    "recap.alert.probe_disagrees": "soil probes and the balance disagree",
    "space": " ",
    "nothing": "",
    "notify.weekly": "Sprink-O-Matic: warnings not dismissed: {count}. They are in the panel: {url}",
    "panel.limit_plan_max": "The plan is held at the absolute maximum per night ({max_l} L): check the settings.",
    # what each question asks: its title (docs/UX.md, 5)
    "panel.ask.mode": "Change to {mode}?",
    "panel.ask.budget_care": "Change to {care}?",
    "panel.ask.cut": "End the watering now?",
    "panel.ask.cut_dry_run": "End tonight's dry run now?",
    "panel.ask.tank_full": "Set the tank to full?",
    "panel.ask.cancel_force": "Cancel the forced watering?",
    # what each mode does, and each care: true for the way the money is spread
    "panel.mode.off": "No night runs. The deficit, the money and the tank are still kept up to date.",
    "panel.mode.dry_run": "Nights run on paper, in real time: no valve opens and nothing is spent.",
    "panel.mode.live": "Nights water: Sprink-O-Matic opens and closes the valves by itself.",
    "panel.care_note.limit": (
        "No level is the best one: with more money kept there is less water now; with less, it may run short "
        "before the month ends. A level only sets a limit for each night: when the zones need less than it, they "
        "water the same at any level."),
    "panel.care_note.pacing": (
        "No level is the best one: with more money kept there is less water now; with less, it may run short "
        "before the month ends. A level only makes waterings wait longer when money is short: when there is "
        "enough, zones water the same at any level."),
    "panel.care.strict.expected": (
        "Usually keeps the most money for later, so it may give less water now. It counts on dry weather: to the "
        "month's end, {more}% more evaporation than usual and no rain, whatever the forecast says."),
    "panel.care.strict.pacing": (
        "With money short, usually makes waterings wait the longest: it keeps more money for later and waters "
        "less now. It counts on dry weather: to the month's end, {more}% more evaporation than usual and no rain, "
        "whatever the forecast says."),
    "panel.care.normal.expected": (
        "Keeps the money the forecast calls for. It takes the rain and the evaporation of up to {days} days from "
        "the forecast; after them, to the month's end, the usual evaporation and no rain."),
    "panel.care.normal.pacing": (
        "With money short, makes waterings wait by the forecast. It counts on the rain forecast for the next "
        "{days} days and none after them, and on the usual evaporation to the month's end."),
    "panel.care.relaxed.expected": (
        "Can keep less money than Balanced, and water more now. It takes the same from the forecast, up to {days} "
        "days, and for the days after them it counts on the month's usual rain too: if that rain doesn't come, "
        "money may run short before the month ends."),
    "panel.care.relaxed.pacing": (
        "With money short, can make waterings wait less than Balanced, and water more now. It counts on the rain "
        "forecast for the next {days} days, on the usual evaporation, and on the month's usual rain after those "
        "days: if that rain doesn't come, money may run short before the month ends."),
    "panel.care.relaxed.no_rain": (
        "The same as Balanced here: it would count on the month's usual rain, and Normal rain isn't set in "
        "Budget."),
    "panel.care.calendar": (
        "Conservative, Balanced and Flexible do the same here: the money is spread evenly over the nights left "
        "in the month, whatever the weather."),
    "panel.care.no_brakes": (
        "Keeps no money for later, whatever weather comes: zones get what they need until the month's money, or "
        "the last 12 months', is gone."),
    "panel.care.yolo": (
        "Sets no money limit, whatever weather comes: it can go over the budget. What still holds the watering: "
        "the weather, the tank, the watering window, rest nights, a pause or a skip, and the absolute maximum per "
        "night."),
    # the options of a setting that need a line of their own, by its key
    "settings.option.supply_type.unlimited": (
        "Mains, or any supply that never runs out: nothing is counted, and no night waits for water."),
    "settings.option.supply_type.tank": (
        "A tank of the size below. A sensor or the fixed fill rate says how much is in it, and the night waits "
        "when it is low."),
    "settings.option.supply_meter.mains": "It sees the tank's refills, not each zone's runs.",
    "settings.option.supply_meter.pump": "It measures each run.",
    # what each page of the settings is for (core/fields.py, PAGES), and what few people need of it
    "settings.about.site": (
        "Where the garden is: how much water it loses each day is worked out from this. Empty, it is Home "
        "Assistant's own location."),
    "settings.about.tariff": (
        "How your water bill is worked out, so that each watering has its price. Copy it from the bill."),
    "settings.about.zones": (
        "The parts of the garden, each with its own valve: how big it is, when it is dry enough to water, and "
        "how much it gets."),
    "settings.about.budget": (
        "The most to spend on watering in a month and in a year, and how that money is made to last."),
    "settings.about.tank": (
        "Where the water comes from. If it is a tank: its size, how it fills, and what the house takes from it."),
    "settings.about.waits": (
        "What makes the night wait, such as wind and rain, and how long it waters before it rests, for the soil "
        "to take the water in."),
    "settings.about.window": (
        "The hours when it may water, from a start to an end. Each is a clock time, or minutes before or after "
        "sunrise or sunset."),
    "settings.about.probes": (
        "How far to trust your soil probes, next to the water deficit worked out from the weather."),
    "settings.about.inputs": (
        "The sensors it reads, how it knows the controller is well, and where a safety message goes. None of "
        "these is ever switched."),
    "settings.more.budget": (
        "Two limits work together: the month's, summer or winter, and the 12 months' one. The first one "
        "reached holds the watering. How much of the money is kept for later is chosen in Costs, under Budget care."),
    "settings.more.tank": (
        "What is in the tank is counted by the first of these that works: a level sensor, a fill flow sensor, "
        "the fixed fill rate. The sensors are chosen in Weather and controller. When the one in use fails you "
        "are told, and the next one counts."),
    "settings.more.window": (
        "A night is named by the date its start falls on, and ends at the first end after that start. The limits "
        "by the clock keep a start or an end that follows the sun from moving too far over the year."),
    "settings.more.waits": (
        "A zone may set its own wind and gust limits and its own rest nights, on its page. A pause never loses "
        "water: what is still owed is given after it, while the watering window is open."),
    "settings.more.inputs": (
        "If a rain gauge stands in a sprinkler's spray, move it or add a raining flag: measured rain alone makes "
        "the night wait. While something about the controller is unknown, the night waits up to 15 minutes. "
        "Everything besides the safety message is sent as events, which the messages blueprint turns into "
        "notifications."),
    # the pages' lines and actions (docs/UX.md, 3 and 5)
    "panel.page.change": "Change",
    "panel.page.dry_run_night": "A dry run: no valve opened.",
    "panel.page.force_extra": "{extra} past the budget",
    "panel.page.mode_hint": "What Sprink-O-Matic may do by itself.",
    "panel.page.care_hint": "How much of the month's money is kept for the nights left.",
    "panel.page.zones_hint": (
        "Each bar is the zone's water deficit, what its soil lacks: full, it needs water. Skip tonight is for one "
        "night; Pause lasts until you resume it."),
    "panel.page.cut_hint": "Cut ends tonight's watering; what is still owed waits for the next night.",
    "panel.page.force_hint": (
        "Waters even on a rest night, with rain or wind, or past the month's budget. You see what it gives and "
        "what it costs before anything starts."),
    "panel.page.force_pick": (
        "Force gives what is short to every zone past its smallest dose. Force full does it for every zone that "
        "is short at all, or gives an amount you choose. No zone gets more than its largest dose in a night."),
    "panel.page.force_with": "With this",
    "panel.page.tank_full_hint": "If you see the tank full and the figure above says otherwise, set it right here.",
    "panel.page.dismissed_hint": (
        "Warnings you chose not to see. Restore shows one again on Home while it still holds."),
    "panel.page.settings_watering": "It is watering now. What you save here applies at once.",
    "panel.page.settings_forced": "{label} is set for tonight. Saving here cancels it.",
    "panel.page.settings_empty": "Empty: {value}",
    "panel.page.settings_row_open": "no limit",
    "panel.page.settings_more": "More about this page",
    "panel.page.settings_manual": "Read the manual",
    "panel.page.settings_zone_this": "This zone in the list",
    "panel.page.settings_zone_hint": (
        "The zone with the largest deficit times importance waters first; the order of the list only breaks a tie. "
        "Removing a zone takes its settings and its entities away."),
    "panel.page.settings_ask": "Save anyway?",
    "panel.page.settings_pending": "Changes not saved",
}


@dataclass(frozen=True)
class Message:
    key: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Join:
    """Items rendered and joined by the separator under `sep` ('list', 'joiner', 'comma', 'and')."""

    items: tuple[Any, ...]
    sep: str = "list"


@dataclass(frozen=True)
class Name:
    """A name the integration's own translations have (translations/<lang>.json), by its path there: an
    entity's name or state, an error. The Home Assistant layer puts them in the table (words.py), so such a
    word is written in one place."""

    path: str


@dataclass(frozen=True)
class Past:
    """What a finished night did, told once it is over: everything in it in the past. A reason is one sentence in both
    tenses, its verb written "[now|then]", for the same one is told of tonight and, the day after, of last night."""

    says: Any


TENSES = re.compile(r"\[([^][|]*)\|([^][|]*)\]")


# Where a figure's mark goes (`about`): one figure's own, or each one's where a sentence has several (D-74). None for a
# message kept from before they were there.
NO_MARKS = dict.fromkeys(("estimated", "left_estimated", "ours_estimated", "theirs_estimated"), "")


def _said(params: dict[str, Any]) -> dict[str, Any]:
    """A reason's parts with its deficit in words. Reasons are stored with the figures, and the words are chosen here:
    2026.12.9 has no words for one under 0, and reads what a later release stored (D-94)."""
    due = next((params[k] for k in ("due", "threshold", "minimum") if k in params), None)
    if due is None or "deficit" not in params:
        return params
    return params | {"deficit": deficit(params["deficit"], due=due)}


def render(msg: Any, table: dict[str, str] | None = None, *, past: bool = False,
           write: Callable[[Any], str] = str) -> str:
    """Text of a message in a template table (English by default); `past`: of a night that is over (`Past`); `write`:
    how what it says is written, plain or `marked`."""
    table = table or EN
    if isinstance(msg, Past):
        return render(msg.says, table, past=True, write=write)
    if isinstance(msg, Name):
        return table.get(msg.path, msg.path)
    if isinstance(msg, Message):
        params = NO_MARKS | {k: render(v, table, past=past, write=write) for k, v in _said(msg.params).items()}
        return TENSES.sub(r"\2" if past else r"\1", table.get(msg.key, EN[msg.key])).format(**params)
    if isinstance(msg, Join):
        return table.get(msg.sep, EN[msg.sep]).join(render(x, table, past=past, write=write) for x in msg.items)
    return write(msg)


def choose(tables: dict[str, dict[str, str]], language: str) -> dict[str, str]:
    """The table for a language among `tables` (by file name): es-419 -> es-419, else es; English otherwise."""
    return next((tables[n] for n in (language, language.split("-")[0]) if n in tables), EN)


def about(estimated: bool, figure: float | None = 1.0) -> Message | str:
    """The mark of an estimate, before its `figure`. None on a zero or an unknown one: neither is an estimate."""
    return Message("estimated") if estimated and round(figure or 0.0) else ""


class Figure(str):
    """A figure in a message: its plain text, as every text without a user has it (the logbook's, a notification's), and
    what it says, for the panel to write it as its user's profile does (D-90). `kind`: n number, p share of 100, m
    money, t clock, d date, w date and clock."""

    kind: str
    value: str

    def __new__(cls, plain: str, kind: str, value: str | None = None) -> Figure:
        self = super().__new__(cls, plain)
        self.kind, self.value = kind, plain if value is None else value
        return self

    def __getnewargs__(self) -> tuple[str, str, str]:           # what a copy is made with
        return str(self), self.kind, self.value


def marked(x: Any) -> str:
    """A figure as the panel gets it: "⟦n:1240⟧", which `frontend/src/format.ts` writes. Anything else is its text."""
    if isinstance(x, Figure):
        return f"⟦{x.kind}:{x.value}⟧"
    return f"⟦n:{x}⟧" if isinstance(x, (int, float)) and not isinstance(x, bool) else str(x)


def figure(v: float, spec: str = ".0f") -> Figure:
    """A number, with the decimals that `spec` gives it."""
    return Figure(f"{v:{spec}}", "n")


def percent(v: int) -> Figure:
    return Figure(f"{v}%", "p", str(v))


def clock(at: dt.datetime | dt.time) -> Figure:
    return Figure(f"{at:%H:%M}", "t")


def date(day: dt.date) -> Figure:
    return Figure(day.isoformat(), "d")


def moment(at: dt.datetime) -> Figure:
    return Figure(f"{at:%Y-%m-%d %H:%M}", "w", f"{at:%Y-%m-%dT%H:%M}")


def mm(v: float) -> Figure:
    """mm with at most one decimal."""
    return figure(v, ".0f" if abs(v - round(v)) < 0.05 else ".1f")


def deficit(v: float | str, key: str = "deficit.of", **beside: Any) -> Message:
    """A zone's deficit in words, in the one place that chooses them (D-94): what it is short of, as `key` says it with
    what goes `beside` it, or, under 0, what it has to spare. Never a bare negative."""
    said = str(v if isinstance(v, str) else mm(v))
    size = Figure(said.lstrip("-"), "n")
    if said == size or not size.strip("0."):                                     # "-0" is neither
        return Message(key, {"mm": size, **beside})
    return Message("deficit.over_one" if size == "1" else "deficit.over", {"mm": size})


def cents(v: float | None) -> float | None:
    """An amount as data; None: not known (a lost price, F-061)."""
    return None if v is None else round(v, 2)


def money(v: float | None, sensor: str = "") -> Figure:
    """'$ 1 240': no decimals, a space between thousands; '$ ?' when it isn't known, as the form shows a lost price.
    The panel gets the cents, and the `sensor` that shows the same sum, whose decimals it follows (D-90).

    The "$" and the whole units are for the texts that are finished here (the plan and the budget against the need, in
    the sensors and the logbook). Nobody's number format is known here, and `home.decimals` is the panel's. If these
    texts can one day be written as Home Assistant writes money, change it here (D-96)."""
    plain, value = ("?", "") if v is None else (f"{round(v):,}".replace(",", " "), f"{v:.2f}")
    return Figure(f"$ {plain}", "m", f"{value}@{sensor}" if sensor else value)


def exact(v: float | None) -> Figure:
    """An amount to the cent, without its sign: a repair's text has its own."""
    return Figure("?", "m", "") if v is None else Figure(f"{v:.2f}", "m")


def placeholders(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}
