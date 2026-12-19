# Install

> **Warning:** Sprink-O-Matic is in development. Read the warning on the [manual's first page](index.md) before installing.

## What you need

**Home Assistant**

- Home Assistant **2026.10.0** or newer.
- The **recorder** must be running and keeping **long-term statistics** for your weather sensors (see below). It is on in a default install.
- [HACS](https://hacs.xyz/) 2.0 or newer, to install it as a custom repository. You can also install by hand.

**A weather station in Home Assistant.** Sprink-O-Matic reads these as entities:

| Reading | Needed | Notes |
|---|---|---|
| Temperature | Yes | Any temperature unit; it is converted. |
| Humidity | Yes | Percent. |
| Wind speed | Yes | **km/h** for the wind wait (see note below). **Not in 2026.12.0 yet:** any speed unit but Beaufort; it is converted. |
| Wind gust | Yes | **km/h**, read as it is. **Not in 2026.12.0 yet:** any speed unit but Beaufort; it is converted. |
| Solar radiation | Yes | W/m². **Not in 2026.12.0 yet:** or BTU/(h⋅ft²); it is converted. |
| Pressure | No | Without it, pressure is worked out from your elevation. |
| Rain: a daily total, or a rain rate | **In practice, yes** | Without either, every hour counts as "rain unknown" and nothing ever waters ([F-008](../features/watering.md#f-008-rain-totals-unknown)). |
| Raining now (on/off) | No | Makes the night wait while it rains. |
| A weather entity with an **hourly** forecast | No | For "rain is coming, wait for it" ([F-007](../features/watering.md#f-007-rain-forecast-hold)). **Not in 2026.12.0 yet:** its rain is converted from the entity's unit, and the form refuses one without an hourly forecast. |

The hourly balance reads the recorder's **hourly statistics**, not the live states. A sensor only has statistics if it has a *state class*: temperature, humidity, wind, solar, pressure and rain rate need `measurement`, and a daily rain total needs `total_increasing` (or `total`). Most weather integrations set these already. You can check in **Developer tools → Statistics**: the sensor must be listed there.

> **Note on wind units:** the hourly balance converts wind to km/h itself. The *wind wait* during the night compares the wind and gust entities' current states with your limits as plain numbers, so those two entities should report km/h. **Not in 2026.12.0 yet:** the wind wait converts them from the unit they report too; a reading in Beaufort can't be converted and counts as unknown (windy).

**An irrigation controller in Home Assistant**, with:

- **One switch per zone** that is on while that zone's valve is open. Sprink-O-Matic only *reads* these switches in this release.
- **Optionally, its per-run limit as a number entity**, in minutes (the longest a single run may last). **Not in 2026.12.0 yet:** Sprink-O-Matic doesn't need it (2026.12.0 does: without it the night waits all night); it is used only to warn you when it would cut a pass short. See [Your controller's limits](controller.md).
- Optional: a "controller online" binary sensor, a "valve stuck" binary sensor, "daily limit reached" binary sensors, and a "last run minutes" sensor per zone.

**A flow figure for each zone.** In this release a zone waters only with an *estimated* flow (`estimate_lpm`, litres per minute) in its settings. Water meters are read but not yet used, so a zone that relies on a meter never waters ([F-021](../features/watering.md#f-021-flow-sources)). A bucket and a stopwatch at the end of a hose, or the controller's own flow figure, is enough to start.

## Install through HACS

The integration is not in the HACS default store, so add it as a custom repository:

1. In Home Assistant, open **HACS**.
2. Open the **⋮** menu (top right) → **Custom repositories**.
3. Paste `https://github.com/alexisml/sprink-o-matic`, choose type **Integration**, and select **Add**.
4. Find **Sprink-O-Matic** in HACS, open it and select **Download**.
5. **Restart Home Assistant.**

Then add it: **Settings → Devices & services → Add integration → Sprink-O-Matic**, and follow [First setup](setup.md). Only one Sprink-O-Matic can be set up.

## Install by hand

1. Download the release zip (`sprink_o_matic.zip`) from the repository's Releases page, or copy the folder `custom_components/sprink_o_matic/` from the repository.
2. Put it in your Home Assistant configuration folder, so that you have `config/custom_components/sprink_o_matic/manifest.json`.
3. Restart Home Assistant, then add the integration as above.

## Update

HACS shows an update when a new release is out. Before updating, read the release notes: while the project is in development, an update may change settings or entities.

1. In HACS, open Sprink-O-Matic and select **Update** (or **Redownload**, to pick a version).
2. Restart Home Assistant.

Your settings, the mode and everything it has learned are kept. A setting that is new in the update gets its default; the options flow shows it so you can change it ([F-099](../features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui)).

**Going back to an earlier release** (Redownload, picking an older version) can fail to load the integration when the newer one stored a setting the older one doesn't know: the older release refuses unknown settings and names them in the log. **Not in 2026.12.0 yet:** after the update that brings Live, an install in Live that goes back to a release without it starts in Off ("mode live is not in this build; back to off"); the safety message's action and the zones' run-time numbers are kept but not used, and dropped when the older release's options are saved. **Not in 2026.12.0 yet:** after the update that brings the run maximum, going back to 2026.12.0 fails this way (`Waits: unknown settings ['block_max_min']`) until `block_max_min` is removed from `waits` in the Configure form. The same goes for `rest_nights` (general or a zone's), `rain_min_mmh` and `zone_gap_s` once set to anything but their defaults. A night stored mid-block (in a gap) loads in 2026.12.0 without its block: it goes on with the soak after each pass. Your passes then go back to the controller's limit less a minute. **Not in 2026.12.0 yet:** the window of your choice is saved in 2026.12.0's shape wherever that shape can hold it: a clock start with no offset or limit (`start: "23:30:00"`), and an end at sunrise less 0 or more minutes with a `latest` (`latest_end`, `before_sunrise_min`). Going back to 2026.12.0 after saving any other window fails: a start set by the sun, with an offset or with `earliest` is refused at setup with an error in the log that doesn't name the setting, and any other end is refused as `Window: unknown settings ['end']`. Set the window back to such a shape in the Configure form before going back. 2026.12.0 also keeps the window inside one calendar day: a start before midnight loads, but its nights get no time. The nights stored by the newer release keep a `night` on each run, which 2026.12.0 ignores. **Not in 2026.12.0 yet:** after a night that waited for the controller, or was stopped because it couldn't be reached, 2026.12.0 can't put that night into words: the Last night sensor fails, with an error in the log, until the next night replaces it. **Not in 2026.12.0 yet:** a `probes` setting, or a zone's `soaked_pct`, `dry_pct` or `trust`, once set, makes 2026.12.0 refuse the settings; clear them in Configure before going back. A zone's soil probes (in its inputs) are ignored by 2026.12.0.

## Remove

1. **Settings → Devices & services → Sprink-O-Matic → ⋮ → Delete.**
2. In HACS, open Sprink-O-Matic → **⋮ → Remove**, then restart.

This release doesn't delete its saved state when you remove it. A file named `sprink_o_matic.<entry id>` stays in `config/.storage/`; you may delete it by hand once the integration is removed. An optional prefill file `config/sprink_o_matic/defaults.json` (see [First setup](setup.md#optional-a-prefill-file)) also stays.
