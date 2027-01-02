# Troubleshooting

Start with three places:

1. The **Alert** sensor's `text`.
2. The **Tonight** sensor's text, and its `trace` ([The debug trace](trace.md)): it says why each zone would or wouldn't water.
3. **Settings → System → Logs**, filtered on `sprink_o_matic`.

## Setup and settings

### The settings step says "The settings are not valid"

The reason is shown above the editor, in Home Assistant's language, after the path of the setting it is about (`zones.lawn.area_m2` is the area of the zone with the key `lawn`):

| It says | Meaning |
|---|---|
| `zones.lawn.aera_m2: no such setting` | A misspelt or unknown name, where it is written. |
| `budget.summer: required` | A required setting is missing, or empty. |
| `waits.zone_gap_s: empty: give a value, or leave it out for its default` | A name with nothing after it. Take the line out to use the default. |
| `waits.soak_min: out of range (from 0 to 120 min)` | The number is outside its range. |
| `window.start.at: write times in quotes, as "21:30"` | Unquoted, YAML reads a time as a number. |
| `supply_meter: one of mains, pump` | It is the [meter's place](setup.md#supply_meter), needed only with a tank: leave it empty otherwise. |

### It was set up, but fails to start

Every value is checked when you save. Settings stored by another release, or put in from a backup, can still fail: a setting name this release doesn't know, an empty value or one out of its range stops the integration from loading (up to 2026.12.6 some of them load, and can stop a night). A repair and the integration's own line in **Devices & services** name every one. Configure opens, names what it can't use and lets you correct it (up to 2026.12.6 it doesn't open for a name this release doesn't know, nor for some wrong values; see [setup](setup.md)). In the YAML editor, write times in quotes (`"00:05"`): an unquoted time such as `21:30` can be read as a number.

## The balance

### The deficit never moves, or the station alert is on

The balance reads the recorder's **hourly statistics**. Open **Developer tools → Statistics** and check that your temperature, humidity, wind, solar and rain sensors are listed. A sensor without a *state class* has no statistics (see [Install](install.md#what-you-need)). A repair issue names such a sensor, and the station alert names the inputs that are missing. When temperature, humidity, wind or (by day) solar are missing for an hour, that hour uses `budget.et0_normal` and counts towards the alert ([F-003](../features/watering.md#f-003-missing-station-hours)).

### No rain data

"No rain data", in the alert or as a verdict, means more than 2 of the last 24 hours had no rain figure, so nothing waters automatically ([F-008](../features/watering.md#f-008-rain-totals-unknown)). A zone whose soil probes alone say it is due still waters ([Soil probes](setup.md#soil-probes)). Check that:

- a **Rain today** or **Rain rate** sensor is set in the Inputs step (or, without one, a **Weather forecast** whose service answers; see [Rain from the forecast](setup.md#rain-from-the-forecast));
- it has statistics (a daily total needs state class `total_increasing` or `total`, a rate needs `measurement`);
- it reports in mm, or a unit Home Assistant can convert to mm.
- your clocks are whole hours off UTC's, or you have a release after 2026.12.11: up to that one no figure is read where they are a half or a quarter of an hour off ([Update](install.md#update)).

It clears by itself once 22 of the last 24 hours have a rain figure.

### The deficit rises too fast or too slowly

- `kc` scales the evaporation: lower it for a planting that drinks less.
- A missing solar radiation statistic is 0 at night; in daylight that hour uses the month's normal, and the station alert counts it.
- The wind statistic is read as if measured at 2 m. A station mounted much higher reads windier, which raises the evaporation.

## The night

### No night starts, and an alert says watering has not run

The alert, a repair and the panel's main page say since which night, and why ([F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent)):

- **"stored settings can't be used (`budget.summer: required`)"** (until 2026.12.6; later releases say it when they load, [above](#it-was-set-up-but-fails-to-start)): set the setting it names. If a night is due, it starts within a minute of the save. The alert goes with that night's first step, so it can stay for some days if nothing is due.
- **"the cause isn't known, Home Assistant's log has the error":** open the log, filtered on `sprink_o_matic`. Each error is there once, with its details, not at every try. Please report it.

While its figures can't be worked out either, the panel's Home shows only the alert and the warnings, and Last night, Costs (up to 2026.12.6, **Money**) and Tank aren't there. An administrator still has **Settings**, with the mode.

### The plan shows watering, but no night ran

- **The mode was Off at the window's start.** Switching to Dry run later only takes effect at the next window.
- **Home Assistant wasn't running during the window.** A start missed is begun late, but only while the window is still open.
- **The window is empty that night:** its end comes before its start. See [`window`](setup.md#window-when-the-night-may-water).

### The night waits for the wind all night

- The wind or gust entity is **unavailable**: unknown counts as windy.
- The entity reports in **Beaufort**, which can't be converted: it counts as unknown. Any other speed unit is converted.
- The sensor **reports only when its value changes**: after 15 minutes of silence it counts as unavailable ([Inputs](setup.md#step-2-inputs)).
- Or it was really windy: raise the limits if your sprinklers cope, or only those of the zones that do.

### Alert: "The controller stops a run after … min"

Your controller's own run limit isn't at least a minute above the longest pass, `waits.block_max_min`, so the controller may close a valve before a pass ends. Raise the controller's limit, or lower `waits.block_max_min` in the settings. See [Your controller's limits](controller.md).

A night kept from an earlier version may still show a wait "controller limit unknown"; that wait no longer exists.

### The night waits "not enough water in the tank" all night

Up to 2026.12.4 the wait was called "tank refilling", whether or not anything refills it.

- The tank was **never marked full**: press **Tank full**, or set `tank.fill_lpm` so the refill is assumed (up to 2026.12.4, `tank.float_band_l` too).
- With a supply meter before the tank, a zone's estimate or a `house_lph` that is too high can leave the count stuck at the reserve ([When the tank's count is stuck](setup.md#when-the-tanks-count-is-stuck)). Look whether the tank fills. If it is full, correct it and press **Tank full**, both.
- A tank **sensor is silent**: the count holds until the sensor reads again, or, with a fill rate set, until it failed; with no fill rate, or after a low last reading, it holds on. A repair says so when the sensor is unavailable or the count is at the reserve. Check the sensor, or press **Tank full** if the tank is full.
- The **level sensor reads wrong**: with the tank full, press **Tank full**. A sensor that still reads far less is then ignored, with a warning that stays until you save **Tank and meters**, in the panel's Settings or in Configure, or remove it.
- The tank's **reserve** is close to its capacity, so little is left for watering.
- `tank.house_lph` is high: the house's assumed use grows every hour since the tank was last full.

### "No flow known"

The zone has no `estimate_lpm`; a [meter](setup.md#water-meters) doesn't replace it. Set the estimate.

### "Another watering running"

A zone valve is on that the night didn't open: one of the controller's own programs, or a manual run. If the valve switch is stuck on in Home Assistant, check the controller's integration.

### In Dry run, a zone waters every night

Dry-run waterings don't change the deficit or the "watered last night" memory, so the next night sees the zone as dry as before ([Modes](modes.md#what-a-dry-run-does-and-doesnt-count)). A real night would have watered it once and then rested it.

<a id="the-night-stopped-no-time-left-before-sunrise-in-the-middle-of-the-night"></a>

### The night stopped "no time left in the window"

Not even a minimum pass fit in what was left of the window, usually after long waits. The trace's `window` step says what set each edge.

## Other

### The Tonight text is cut off

Home Assistant limits a state to 255 characters. The whole plan is in the sensor's attributes; see [Dashboards](dashboards.md#tonight-and-last-night).

<a id="everything-says-estimated"></a>

### Everything says "about"

Every flow is an estimate (`estimate_lpm`), so every litre and cost derived from it says "about". A [water meter](setup.md#water-meters) makes them measured. They keep the mark while the meter says less than the estimate allows.

### The logbook is in Spanish and the log in English

The logbook follows Home Assistant's language. The system log is always English.

### Reporting a problem

Open an issue on the repository with the mode, the versions, and the trace or diagnostics. **Issues are public:** remove your location, tariff, entity ids and anything else that identifies your home first.
