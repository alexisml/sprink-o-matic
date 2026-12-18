# Troubleshooting

Start with three places:

1. The **Alert** sensor's `text`.
2. The **Tonight** sensor's text, and its `trace` ([The debug trace](trace.md)): it says why each zone would or wouldn't water.
3. **Settings → System → Logs**, filtered on `sprink_o_matic`.

## Setup and settings

### The settings step says "The settings are not valid"

The reason is shown above the editor:

| It says | Meaning |
|---|---|
| `Zone: unknown settings ['…']` (or `Budget:`, `Tank:` …) | A misspelt or unknown setting name in that section. |
| `missing 1 required positional argument: '…'` | A required setting is missing. |
| `waits.soak_min: … is not between 0 and 120 minutes` | Out of range. The same for `soak_factor` (0–10). |
| `supply_meter: … is not mains, pump or null` | Leave `supply_meter` empty in this release. |
| `<zone>: a flow estimate is only for a zone no meter covers` | A zone has both `estimate_lpm` and `meter: true` (or `supply_meter` is set). Remove the meter. |

### It was set up, but fails to start, or the money sensors show errors

Some values are not checked when you save:

- `budget.reading_day` must be between 1 and 28.
- The tariff's last block must be `["inf", price]`.
- Times must be in quotes (`"00:05"`). An unquoted time such as `21:30` can be read as a number.
- Zone keys must be unique, and use only lowercase letters, digits and `_`.

Fix the value in **Configure**; saving reloads the integration.

## The balance

### The deficit never moves, or the station alert is on

The balance reads the recorder's **hourly statistics**. Open **Developer tools → Statistics** and check that your temperature, humidity, wind, solar and rain sensors are listed. A sensor without a *state class* has no statistics (see [Install](install.md#what-you-need)). **Not in 2026.12.0 yet:** a repair issue names such a sensor, and the station alert names the inputs that are missing. When temperature, humidity or wind are missing for an hour, that hour uses `budget.et0_normal` and counts towards the alert ([F-003](../features/watering.md#f-003-missing-station-hours)).

### No rain data

"No rain data", in the alert or as a verdict, means more than 2 of the last 24 hours had no rain figure, so nothing waters automatically ([F-008](../features/watering.md#f-008-rain-totals-unknown)). Check that:

- a **Rain today** or **Rain rate** sensor is set in the Inputs step (**Not in 2026.12.0 yet:** or, without one, a **Weather forecast** whose service answers; see [Rain from the forecast](setup.md#rain-from-the-forecast));
- it has statistics (a daily total needs state class `total_increasing` or `total`, a rate needs `measurement`);
- it reports in mm, or a unit Home Assistant can convert to mm.

It clears by itself once 22 of the last 24 hours have a rain figure.

### The deficit rises too fast or too slowly

- `kc` scales the evaporation: lower it for a planting that drinks less.
- A missing solar radiation statistic counts as dark, which makes the day's evaporation too low. **Not in 2026.12.0 yet:** at night it stays 0 (the sun is down anyway); in daylight it uses the month's normal instead, and the station alert counts it.
- The wind statistic is read as if measured at 2 m. A station mounted much higher reads windier, which raises the evaporation.

## The night

### The plan shows watering, but no night ran

- **The mode was Off at the window's start.** Switching to Dry run later only takes effect at the next window.
- **Home Assistant wasn't running at the minute the window starts.** A missed start isn't caught up.
- **The window crosses midnight**, or ends before it starts. See [`window`](setup.md#window-when-the-night-may-water).

### The night waits for the wind all night

- The wind or gust entity is **unavailable**: unknown counts as windy.
- The entities report in **m/s or mph**: the wait compares their state with `waits.wind_mean_kmh` and `waits.gust_kmh` as plain numbers. Use entities in km/h, or set the limits in your entities' unit.
- Or it was really windy: raise the limits if your sprinklers cope.

### Alert: "The controller stops a run after … min"

**Not in 2026.12.0 yet:** 2026.12.0 has no such alert; its night waits "controller limit unknown" when the limit has no value.

Your controller's own run limit isn't at least a minute above the run maximum, `waits.block_max_min`, so the controller may close a valve before a pass ends. Raise the controller's limit, or lower `waits.block_max_min` in the settings. See [Your controller's limits](controller.md).

A night kept from an earlier version may still show a wait "controller limit unknown"; that wait no longer exists.

### The night waits "tank refilling" all night

- The tank was **never marked full**: press **Tank full**, or set `tank.float_band_l` and `tank.fill_lpm` so the refill is assumed.
- The tank's **reserve** is close to its capacity, so little is left for watering.
- `tank.house_lph` is high: the house's assumed use grows every hour since the tank was last full.

### "No flow known"

The zone has no `estimate_lpm`, or it has `meter: true`, or `supply_meter` is set. In this release only `estimate_lpm` gives a flow.

### "Another watering running"

A zone valve is on that the night didn't open: one of the controller's own programs, or a manual run. If the valve switch is stuck on in Home Assistant, check the controller's integration.

### In Dry run, a zone waters every night

Dry-run waterings don't change the deficit or the "watered last night" memory, so the next night sees the zone as dry as before ([Modes](modes.md#what-a-dry-run-does-and-doesnt-count)). A real night would have watered it once and then skipped a night.

### The night stopped "no time left before sunrise" in the middle of the night

The window's end is the earlier of `latest_end` and sunrise less `before_sunrise_min`. The message says "sunrise" whichever set it. It means not even a minimum pass fit in what was left, usually after long waits. **Not in 2026.12.0 yet:** the message reads "no time left in the window", and the trace's window step says what set each edge.

## Other

### The Tonight text is cut off

Home Assistant limits a state to 255 characters. The whole plan is in the sensor's attributes; see [Dashboards](dashboards.md#tonight-and-last-night).

### Everything says "(estimated)"

Every flow in this release is an estimate (`estimate_lpm`), so every litre, millimetre and cost derived from it is flagged.

### The logbook is in Spanish and the log in English

The logbook follows Home Assistant's language. The system log is always English.

### Reporting a problem

Open an issue on the repository with the mode, the versions, and the trace or diagnostics. **Issues are public:** remove your location, tariff, entity ids and anything else that identifies your home first.
