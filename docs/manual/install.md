# Install

> **Warning:** Sprink-O-Matic is in development. Read the warning on the [manual's first page](index.md) before installing.

## What you need

**Home Assistant**

- Home Assistant **2026.11.0** or newer. Up to release 2026.12.4, 2026.10.0 was enough.
- The **recorder** must be running and keeping **long-term statistics** for your weather sensors (see below). It is on in a default install.
- [HACS](https://hacs.xyz/) 2.0 or newer, to install it as a custom repository. You can also install by hand.

**A weather station in Home Assistant.** Sprink-O-Matic reads these as entities:

| Reading | Needed | Notes |
|---|---|---|
| Temperature | Yes | Any temperature unit; it is converted. |
| Humidity | Yes | Percent. |
| Wind speed | Yes | Any speed unit but Beaufort; it is converted. |
| Wind gust | Yes | Any speed unit but Beaufort; it is converted. |
| Solar radiation | Yes | W/m², or BTU/(h⋅ft²); it is converted. |
| Pressure | No | Without it, pressure is worked out from your elevation. |
| Rain: a daily total, or a rain rate | Yes, or a weather entity | Without either, rain is taken from the weather entity's hourly forecast ([Rain from the forecast](setup.md#rain-from-the-forecast)). A gauge is better. |
| Raining now (on/off) | No | Makes the night wait while it rains. |
| A weather entity with an **hourly** forecast | Only without a rain sensor | For "rain is coming, wait for it" ([F-007](../features/watering.md#f-007-rain-forecast-hold)). Its rain is converted from the entity's unit, and the form refuses one without an hourly forecast. |

The hourly balance reads the recorder's **hourly statistics**, not the live states. A sensor only has statistics if it has a *state class*: temperature, humidity, wind, solar, pressure and rain rate need `measurement`, and a daily rain total needs `total_increasing` (or `total`). Most weather integrations set these already. You can check in **Developer tools → Statistics**: the sensor must be listed there.

> **Note on wind units:** a wind or gust reading in Beaufort can't be converted, and counts as unknown (windy).

**An irrigation controller in Home Assistant**, with:

- **One switch per zone** that is on while that zone's valve is open. Sprink-O-Matic reads these switches, and in Live also turns them on and off.
- **Optionally, its per-run limit as a number entity**, in minutes (the longest a single run may last). It is used only to warn you when it would cut a pass short. See [Your controller's limits](controller.md).
- **Optionally, a run-time number per zone** (the controller's own run time for that zone, in minutes). Recommended for Live: the controller's own timer then closes the valve ([In Live](controller.md#in-live)).
- Optional: a "controller online" binary sensor, a "valve stuck" binary sensor, "daily limit reached" binary sensors, and a "last run minutes" sensor per zone.

**A flow figure for each zone.** A zone waters only with an *estimated* flow (`estimate_lpm`, litres per minute) in its settings. Without one it isn't watered, even with a meter ([F-021](../features/watering.md#f-021-flow-sources)): [a meter](setup.md#water-meters) then measures the flow, and the estimate is where it starts and what keeps the meter in bounds. A bucket and a stopwatch at the end of a hose, or the controller's own flow figure, is enough to start.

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

> **Warning, if you water from a tank and update from 2026.12.3 or earlier.** Settings saved by those releases don't say what the water supply is, and every later release takes it as **unlimited**: no tank count, no reserve and no wait for the tank, and no message says so. **Your pump could run the tank dry.** In Live, select Dry run before you update. After updating, open **Configure**, set the water supply to **Tank**, check its size and how it is counted, and only then go back to Live ([Setup](setup.md#tank-the-tank-the-water-comes-from)).

> **Warning, if your clocks are a half or a quarter of an hour off UTC's** (India, Nepal, South Australia, Newfoundland and others) **and you update from 2026.12.11 or earlier.** Those releases read no station figure there, so the rain was never known and nothing was watered automatically, even in Live: only a zone whose soil probes said it was due could water, or one marked to water in a long dry spell. Later releases read the figures. **An install left in Live starts to water by itself about a day after the update.** If you don't want that yet, select Dry run or Off before you update. The balance had counted no rain, so the deficits can stand far too high, and the first waterings can then be more than the garden needs until rain or a watering has brought them back to zero. Look at each zone's deficit and at **Tonight** before you go back to Live.

**Updating from 2026.12.11 or earlier:**

- **Soil probes calibrate again from the start.** What they had learned was taken too soon and is dropped; readings you typed stay. With a rain gauge, and where the probe's past is kept, it is done within the first hour. Otherwise a probe counts again after some days without rain or watering, and **one that counted before may stop counting until then**: its zone goes by the balance alone ([Soil probes](setup.md#soil-probes)).
- **The deficit sensor's `trust_used` is the trust really applied,** so it can be lower than the one you set, and a probe's `status` can also be `flat` or `unsteady`. Check an automation that reads them.
- **Reload a panel page that was open during the update,** as after any update.

**Updating from 2026.12.9 or earlier,** also:

- **The month's summary and the notice that the month's money is gone say no sum of money.** The panel has the sums, and so has the event's data ([Events](events.md)).
- **Some displayed texts changed.** Check an automation or a card that looks for the words of a sensor or a message: a negative deficit, "(-3 of 9 mm)", is "(3 mm to spare)", and an entity goes by its name instead of its id. Each zone's deficit sensor keeps its number.
- **The sensors of money show two decimals,** as Home Assistant's own do, unless you gave them a display precision. The panel writes money in the currency of **Settings → System → General**: check that it is the right one ([The panel](panel.md)).
- **Home shows two figures more,** the last rain and the last watering, unless you had chosen others in their places. To take one off, choose none in **Settings**, **Home page**.
- **The entities of zones you removed before go from Home Assistant** at the first start. Their statistics stay until you delete them.
- **Reload a panel page that was open during the update,** as after any update.

**Updating from 2026.12.8 or earlier,** also:

- **`sensor.sprink_o_matic_simulation` is removed,** with the last simulation's report that it showed. Take it out of any dashboard, automation or script that uses it.
- **The action `sprink_o_matic.simulate` must be asked for its report.** A script or automation that calls it without `response_variable` worked before, and fails now. The field `traces` is gone: a call that has it fails too ([The simulator](simulator.md#running-it-as-an-action)).
- **Force now can water past the opening of the watering window,** and gives up 6 hours after the press. An automation that counted on it ending when the window opens must cut it **before the window opens** (`button.sprink_o_matic_cut`): the regular night then goes on as planned. After a Cut with the window open, the regular night doesn't water ([Force irrigate](force.md#now-and-tonight)).
- **Some displayed texts changed.** Check an automation or a card that looks for the words of the logbook or the panel. No other entity id, no option's value and no setting changes.
  - **In the logbook,** a forced watering that a change of mode or of settings takes away is "cancelled", not "dropped", and the line of a Force now that starts no longer says until when.
  - **In the panel,** "Water for tonight" is "Water planned for tonight", and "Water tonight" while a night runs; "See more: the last 7 days" is "See more: the deficit in a chart"; "Take it back" is "Cancel the watering"; and some questions have other titles.
- **Reload a panel page that was open during the update,** as after any update.

**Updating from 2026.12.7 or earlier,** also:

- **Some displayed texts changed.** Check an automation or a card that looks for the words of a sensor or a message. No entity id, no option's value and no setting changes.
  - **Budget care's levels** are Conservative, Balanced, Flexible, No reserve and No limit; they were Strict, Normal, Relaxed, No brakes and YOLO ([Modes](modes.md#budget-care)). The states are still `strict`, `normal`, `relaxed`, `no_brakes` and `yolo`. The sensor *YOLO on* is *No money limit*; its id stays `binary_sensor.sprink_o_matic_yolo`.
  - **A night that is over is told in the past,** in the Last night sensor, in Tonight once its night is over, in the logbook and in the month's summary: "wasn't needed", not "not needed" ([Messages](messages.md#last-night-the-last-night-sensor)). So are the nights already kept.
  - **The month's summary** says "with no money limit", without "(YOLO)".
- **Reload a panel page that was open during the update.** It says that it is older than the integration.

**Updating from 2026.12.6 or earlier,** also:

- **Stored settings that can't be used stop the integration now,** and nothing is watered until they are put right. Up to 2026.12.6 some of them loaded: an empty value, one out of its range, or two that contradict each other. The forms have refused nearly all of these, so they are most likely in settings that were typed in the YAML editor or edited by hand. A repair names every one: open **Configure**, correct them and **Save** ([Setup](setup.md)).
- **A zone's key of a shape the forms don't give** (`front-lawn`, `Lawn`; the YAML editor of 2026.12.0 took them) stops it too. **Save** in Configure gives the zone a new key: choose its entities again. Its history starts anew.
- **"(estimated)" is gone from the texts,** replaced by "about" before the figure, and many settings and some messages have plainer names. Check an automation that looks for the words of a sensor or a message. Entity ids, the settings' keys, the events' names and the attributes `estimated` stay.
- **Home is new,** and the tab Money is **Costs** ([The panel](panel.md#home)). The tank isn't on Home unless you choose it, in **Settings**, **Home page**. In the zones' last 7 days, the rain of the days before the update isn't marked.

**Updating from 2026.12.5 or earlier,** also:

- **An administrator changes the mode in the panel's Settings now** (or with its entity, as before). Home has no mode button any more, for anyone: it says when it is Off or a dry run, and in Live just the plan ([The panel](panel.md#the-tabs)).
- The two window sensors are called *Watering window start* and *Watering window end*; their entity ids stay. Some messages changed their words too, most of them in Spanish: check an automation that looks for the words of a message.

**Updating from 2026.12.4 or earlier,** also:

- Update Home Assistant to 2026.11.0 or newer first.
- **The *Probe trust* number entity is removed.** Its value is kept, and is set in the panel's **Settings** or in Configure → Soil probes. Take the entity out of any dashboard or automation that uses it.
- What someone else waters no longer costs irrigation anything, so this month's cost can go down and the budget left go up ([F-213](../features/planned-night.md#f-213-outside-waterings-during-the-night)).

Your settings, the mode and everything it has learned are kept. A setting that is new in the update gets its default; the options flow shows it so you can change it ([F-099](../features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui)).

**Going back to an earlier release** (Redownload, picking an older version) can fail to load the integration: a release refuses a setting it doesn't know, and names it in the log. Before going back, open **Configure** and clear what the older release lacks. A setting left at its default isn't stored, so only what you changed matters.

**If you have already gone back** and it doesn't load, it depends on the release you went back to:

- **2026.12.6 or earlier:** its Configure doesn't open either. Install the newer release again, clear there what the older one refuses, and go back once more. A backup from before the update works too.
- **A later one:** open its Configure. It names what it doesn't know, and **Save** takes it out.

| Going back to | It refuses, or loses |
|---|---|
| 2026.12.11 | No setting. Soil probes lose their calibration and learn again in that release's way; readings you typed stay. Reload a panel page that was open. |
| 2026.12.10 | The soil probes' calibration, as above. Nothing else: what it saves is the same. In Home Assistant's phone app, the gap above the panel's title comes back. Reload a panel page that was open. |
| 2026.12.9 | `home.decimals`, if you set how many decimals money has on the panel: empty it first (Settings → Home page) and save. `home`, if you chose the last rain or the last watering in a place other than their own (the third and the fourth): choose something else there first. If you have already gone back, open its Configure and press **Save**, as above. A repair about a stored setting that can't be used: put it right first. Nothing else is refused. Its Home shows the first two figures, and it forgets when the last rain ended. Reload a panel page that was open. |
| 2026.12.8 | `home` and `home.decimals`, as above. Nothing else: what it saves is the same, and a trial you applied in the simulator stays applied. The panel has no simulator. `sensor.sprink_o_matic_simulation` comes back, with no value until the action runs again. A forced watering that gave up reads as one whose window closed. If you go back during the window in which a forced watering was stopped, the regular night can water after all. Reload a panel page that was open. |
| 2026.12.7 | `home` and `home.decimals`, as above. Nothing else: what it saves is the same. The texts are as they were: budget care's old names, and a night that is over told as if it were still to come. Reload a panel page that was open. |
| 2026.12.6 | `home`, all of it: `home.decimals`, if you set how many decimals money has on the panel, and the figures of the panel's Home, if you changed any. Before going back, empty the decimals (Settings → Home page), choose the first figures again (what limits tonight, water planned, last rain, last watering; in 2026.12.9 and earlier, none and none for the last two) and save. If you have already gone back and it doesn't load, its Configure can't open either: install the newer release again, do that there, and go back. Nothing else is refused. It says "(estimated)" after a night's figures again, and forgets the rain that Home marks on the last days: after another update those marks fill in from that day on. Reload a panel page that was open. |
| 2026.12.5 | `home`, with its decimals and its figures, and it forgets, as above. Nothing else. Reload a panel page that was open. |
| 2026.12.4 | `home`, with its decimals and its figures, as above, and `budget.good_pct`, `notices.summary`, and a zone's `wind_mean_kmh`, `gust_kmh`, `soil` and `sprinkler`. It ignores the garden's `soil`. If the last night failed ([F-236](../features/planned-night.md#f-236-a-night-that-fails-is-never-silent)), the panel shows nothing until another night has ended, and then comes back by itself; the Last night sensor is missing, with an error in the log, until then and a restart. The watering goes on. |
| 2026.12.3 | All of the above, and `supply`, `notices`, `meter_factor` and a zone's `balance_negative_dry`; `supply_meter`, when a zone has an `estimate_lpm`; and a tank left out, as 2026.12.3 always needs `tank.capacity_l`. It doesn't read the water meters, a tank's sensors or a water balance picked as a soil probe, and forgets which warnings were dismissed. **A flow learned from a meter can't be read by 2026.12.3 at all:** it fails to load with `could not convert string to float: 'runs'`. Before going back, take every water meter out of the inputs and save: that forgets the flows learned. |
| 2026.12.2 | All of the above, and `budget.spread`, `budget.notify_gone`, `night` (whose `max_l` is filled in once by itself), and a zone's `weight` and `max_night_l`. |
| 2026.12.1 | All of the above. It has no Live either: an install in Live starts in Off ("mode live is not in this build; back to off"). The safety message's action and the zones' run-time numbers are kept but not used, and dropped when the options are saved. |
| 2026.12.0 | All of the above, and `waits.block_max_min` (which the update sets once by itself), `rest_nights` (general or a zone's), `rain_min_mmh`, `zone_gap_s`, `probes`, a zone's `soaked_pct`, `dry_pct` and `trust`, a site left empty, and any window but the simplest. |

More about 2026.12.0:

- **The window** is saved in its shape wherever that shape can hold it: a clock start with no offset or limit (`start: "23:30:00"`), and an end at sunrise less 0 or more minutes with a `latest`. Any other window is refused: set it back to such a shape first. 2026.12.0 also keeps the window inside one calendar day: a start before midnight loads, but its nights get no time.
- **Passes** go back to the controller's limit less a minute, with the rest after each one.
- **The Last night sensor** fails, with an error in the log, after a night that waited for the controller or was stopped because it couldn't be reached, until the next night replaces it.
- A zone's soil probes (in its inputs) are ignored.

## Remove

1. **Settings → Devices & services → Sprink-O-Matic → ⋮ → Delete.**
2. In HACS, open Sprink-O-Matic → **⋮ → Remove**, then restart.

Its saved state is not deleted when you remove it. A file named `sprink_o_matic.<entry id>` stays in `config/.storage/`; you may delete it by hand once the integration is removed. An optional prefill file `config/sprink_o_matic/defaults.json` (see [First setup](setup.md#optional-a-prefill-file)) also stays.
