# First setup

Add the integration from **Settings → Devices & services → Add integration → Sprink-O-Matic**. First choose how to give the settings ([F-099](../features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui), [F-226](../features/planned-inputs.md#f-226-every-setting-has-a-form-field)):

- **Set up with forms:** one form per part: site, tariff, budget, tank, waits and window; then each zone, its settings and then its valve and sensors; then the inputs.
- **Advanced: paste as YAML:** all the settings as one block of text, then the inputs, then a page per zone.

Both ask for the same things. This page explains them in three parts: [the settings](#step-1-settings), [the inputs](#step-2-inputs) and [the zones' entities](#step-3-zones). The forms mark the required fields. The help under a field says what it does, and what empty means where that isn't its default. Each form is checked when saved, and the reason shows under the field.

It is always created in **Off**: it keeps its books but never runs a night until you choose Dry run or Live ([Modes](modes.md)).

### Changing anything later

**Settings → Devices & services → Sprink-O-Matic → Configure** opens a menu of the parts, with the soil probes and the YAML editor. Each form comes back to the menu, and **Save** keeps them all and reloads the integration in a second; no restart is needed ([F-225](../features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration)).

- **An emptied field** goes back to its default, and a cleared optional input is removed.
- **Save asks first**, as the panel does, when it is watering now or tonight isn't over, and when a force is set for later, which a change cancels ([Force irrigate](force.md)). **Save anyway** saves; **Back, without saving** goes to the menu with what you changed.
- **Changed elsewhere meanwhile**, in the panel or another Configure: Save refuses, because it would undo that change, and Configure closes. Open it again: it shows the settings as they are now.
- **Saving while a night is under way** applies to the rest of that night too: the pass under way ends as planned, and each zone the new settings decide otherwise gets its new part, less what it already had. A sensor that says how dry a zone is, or what the weather does, counts from the next night, and so does a new zone. **If the new window isn't open at the hour you save, tonight's watering stops after the pass under way**: what is left waits for the next night, and the same night isn't begun again (with the start moved from 00:05 to 01:00 and saved at 00:30, nothing begins at 01:00).
- **A zone's name** can change freely; its entity ids stay. A zone's key can't be changed: to start a zone from zero, remove it and add it again. A zone tonight's night still waters or owes water can't be removed until the night ends.
- **A zone's valve can't be changed, nor the zone removed, while a valve we switched on for it hasn't closed**: during its pass, and after a night cut or stopped for as long as the valve still reads on. If it stays open, close it at the controller. A valve that can't be read doesn't hold its zone, so a broken one can be replaced.
- **Two zones can't have the same valve.** Zones that already shared one are left as they are.
- **A save is refused only for problems it adds.** A setting refused since it was stored (by a newer check) doesn't lock the other forms; **Save** names whatever is still refused.

**What a save stores.** Only the settings that differ from their defaults (the required ones and the site are kept as given), so a default improved in a later release reaches you. That includes a value you typed that equals today's default: it follows the default if that changes. The stored settings can look much shorter after a save; the settings in use are the same. A whole number is stored and shown as typed (8, not 8.0) since 2026.12.10, and one stored as 8.0 before means the same.

**Names from another release.** The window's old names (`latest_end`, `before_sunrise_min`) are still read. A setting name this release doesn't know is never dropped silently: the integration doesn't load, and the log and a repair name it. Configure opens and names it too; **Save** takes it out, and the integration loads (up to 2026.12.6 Configure doesn't open either: install the release that knows the name, or restore a backup from before). An *input* name it doesn't know is never read; a warning in the log names it each time the integration loads, and it goes when the form that holds it is saved.

**Stored settings that can't be used** (edited by hand, a damaged backup, a newer release's). Configure opens whatever is stored (up to 2026.12.6 it may not). At the top of its menu it lists what it can't use and leaves out: each by its name in the forms, with why and what was stored. Its form shows the default in its place, or nothing where a value is needed. What can be read stays as it was, a number out of its range included, for you to correct, and **Save** names what it still refuses. Until all of it is put right nothing is watered, and a repair and the panel name every such setting. The rest goes on with the settings that last worked, and the mode you had comes back by itself once you save, unless you press **Leave it Off** meanwhile; a setting that is only shown or told (the figures on Home, the notices) stops no watering (since 2026.12.10). With none that worked, and up to 2026.12.9 always, the integration doesn't load. Nothing stored changes until you save; then what was left out is gone. A zone whose key was lost, or isn't one a form gives (lower-case letters, digits and `_`; the YAML editor of 2026.12.0 took others, like `front-lawn`), gets a new one: choose its entities again. Its history starts anew. The panel's settings can put it right too, while the integration is loaded.

**An empty value stored by an earlier release.** The YAML editor used to take an empty value (`null`, or `[]`) for any setting. It is now refused where empty means nothing, for example in `budget.notify_gone`, `budget.rain_normal: []`, `zones.lawn.watch_extreme` or `tank.house_on_tank`. If your settings hold one, the integration doesn't load and a repair names it (up to 2026.12.6 it can load), and **Save** in Configure saves nothing until it is cleared. Open the form it is in: it shows the default. Send the form as it is, or set your own value, and save. In the YAML editor, take the line out. `budget.summer_months: []` is still a value: no summer months, so the winter budget all year.

## Step 1: Settings

The forms have a field for each setting below. The YAML editor holds them all, as in this example; if something is wrong, it stays open and shows the reason above, for example `zones.lawn.aera_m2: no such setting` (a misspelt name) or `zones.lawn.area_m2: required` (a required value left out).

### A complete example

This example uses made-up numbers and two zones, *Lawn* and *Verge*. Settings not written here take their defaults.

```yaml
site:
  latitude: -30.0
  longitude: -60.0
  elevation_m: 10
tariff:
  fixed: 100
  flat: [[5, 50], [10, 100]]
  blocks: [[15, 10], [20, 30], [25, 40], [30, 50], [50, 60], ["inf", 70]]
  whole_block_from: 15
zones:
  - key: lawn
    name: Lawn
    valve: 1
    area_m2: 300
    estimate_lpm: 25
    due_mm: 9
  - key: verge
    name: Verge
    valve: 2
    area_m2: 200
    estimate_lpm: 25
    due_mm: 7
budget:
  summer: 3000
  winter: 1500
  year: 15000
  et0_normal: [4.5, 3.8, 2.8, 1.8, 1.1, 0.8, 0.9, 1.2, 1.9, 2.6, 3.4, 4.2]
supply:
  type: tank        # without this line: unlimited
tank:
  capacity_l: 2000
  reserve_l: 1000
  house_lph: 20
  float_band_l: 500
  fill_lpm: 10
window:
  start: "00:05"
  end: {sun: sunrise, offset_min: -15, latest: "07:00"}
```

Two rules for writing it:

- **Always put times in quotes** (`"00:05"`). Some YAML readers turn an unquoted `21:30` into a number, and the form then refuses it.
- **Write infinity as the text `"inf"`**, in quotes.

The sections below explain every setting. *Required* means it has no default and must be given.

### `site`: where the garden is

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `latitude` | Your garden's latitude. South is negative. | degrees | Home Assistant's |
| `longitude` | Your garden's longitude. West is negative. | degrees | Home Assistant's |
| `elevation_m` | Height above sea level. Used for the air pressure when you have no pressure sensor. | m | Home Assistant's |
| `soil` | The garden's soil: `clay`, `clay_loam`, `loam`, `sandy_loam` or `sand`. Only for the [suggested longest passes](blocks.md#suggested-longest-passes-by-soil); it changes nothing the integration does. | | empty |

The site is used to compute how much sunlight reaches the ground each hour ([F-002](../features/watering.md#f-002-soil-water-balance-the-deficit)). **Sunrise for the night window is taken from Home Assistant's own home location** (Settings → System → General), not from these values, so keep the two consistent.

Leave `site` out (or any of its values) and Home Assistant's home location is used. The site form says which values are in use and where each comes from, and warns, once, when a site you enter is more than 10 km from Home Assistant's location. A site left empty follows Home Assistant's location, read again at every reload: if that location changes later, the site follows it without a warning. Going back to 2026.12.0: see [Update](install.md#update).

### `tariff`: how your water is billed

Sprink-O-Matic counts money as **what irrigation adds to your water bill**: the bill with irrigation minus the bill the house alone would have had ([F-061](../features/money-and-tank.md#f-061-tariff)). It needs your tariff in this shape:

| Setting | Meaning | Default |
|---|---|---|
| `fixed` | A fixed charge every month, in your bill's currency. | required |
| `flat` | Steps where the whole month costs one amount: a list of `[up to m³, charge]`. Up to the first number of m³, the month costs `fixed` plus the first charge, and so on. Use `[]` if your tariff has none. | required |
| `blocks` | Prices per m³ above the last flat step: a list of `[up to m³, price per m³]`. The last one must be `["inf", price]`. | required |
| `whole_block_from` | Leave empty (`null`) unless your utility bills this way: once the month's total passes this many m³, *every* m³ above it is billed at the price of the block the total reached. Below it, each m³ is billed at its own block's price. | null |

Reading the example: up to 5 m³ the month costs 100 + 50; up to 10 m³, 100 + 100. Above 10 m³: 100 + 100, plus 10 per m³ from 10 to 15, 30 per m³ from 15 to 20, and so on. Because `whole_block_from` is 15, a month of 22 m³ bills the 7 m³ above 15 all at 40, the price of the 20–25 block.

> The last block must end in `"inf"`; the form refuses a tariff that doesn't. Only that limit may be `inf`, never a price. A `?` in the form is a price that was saved as `inf` and lost: type it again, or nothing can be saved. Until then the money pays for no water that needs that price.

**A price of 0 is fine: that water is free.** If you pay the same whatever you use (a well, or a flat rate), put the charge in `fixed`, `[]` in `flat` and `[["inf", 0]]` in `blocks`. Up to 2026.12.4 a night didn't begin, or the **Budget left** sensor failed, when the money left pays any amount of water. What free water does:

- **Free from here on** (the last block costs 0, and the month's money pays the way to it): the money sets no limit, even with a budget of 0. The nights are still held by the absolute maximum per night, each zone's maximum dose, the tank and the window. The same goes for a budget so large that no month could use it up (over a million m³).
- **Free only up to some m³** (a first or a middle block at 0): the money pays the free water and as much of what comes after as the budget allows. With a budget of 0, you water with the free m³ and then stop.

The amounts on screen use your Home Assistant currency. The plan's cost in the "Tonight" text is always written with a `$` sign.

### `zones`: the parts of the garden

At least one zone is needed.

A list, one entry per zone. Zones water **one at a time, the driest first** (its deficit times its importance, `weight`; the order you list them only breaks a tie) ([F-031](../features/passes-and-safety.md#f-031-one-zone-at-a-time-in-order)).

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `key` | The zone's internal id, given by number (`zone_1`, `zone_2`, …) and never shown in the forms. In the YAML editor leave it out for a new zone; a changed key is refused. | | given |
| `name` | The name shown on screen and in messages. Change it freely: the entity ids, made from it when the zone is added, stay. No two zones may share one, or two that give the same entity ids ("Back yard" and "back-yard"). | | required |
| `valve` | The controller's number for this zone. Shown in messages ("zone 2"). | | required |
| `area_m2` | The area the zone waters. Litres ÷ area = mm. At least 0.01. | m² | required |
| `kc` | How thirsty the planting is compared with a reference grass: the hour's evaporation is multiplied by it. Higher = thirstier. | | 0.7 |
| `due_mm` | The **due mark**: the zone is watered once its deficit reaches this ([F-004](../features/watering.md#f-004-due-mark)). | mm | 8 |
| `dose_min_mm` | The smallest watering worth giving. Also the amount a day's runs must reach to count as "watered" ([F-005](../features/watering.md#f-005-not-two-nights-running)). | mm | 5 |
| `dose_max_mm` | The largest watering in one night ([F-020](../features/watering.md#f-020-dose)). | mm | 10 |
| `rest_nights` | This zone's own rest nights after a watering; empty follows `waits.rest_nights` ([F-005](../features/watering.md#f-005-not-two-nights-running)). | nights | empty |
| `wind_mean_kmh`, `gust_kmh` | This zone's own wind and gust limits, for one more exposed than the rest, or with fine spray; each empty one follows the general limit in [`waits`](#waits-when-the-night-waits). While the wind holds this zone, another that may run goes first. So when the tank or the night is short, this zone can lose water to a less dry one, even if it is the driest ([F-035](../features/passes-and-safety.md#f-035-wind)). | km/h | empty |
| `cap_mm` | The deficit never counts drier than this. | mm | 25 |
| `surplus_mm` | The deficit never counts wetter than this much above full; the rest drains away. | mm | 3 |
| `estimate_lpm` | The zone's flow, measured or estimated: at least 0.01 (0.6 L an hour, less than one slow dripper gives). Up to 2026.12.4 anything above 0 was taken: a smaller one still stored goes on watering, but **Save** saves no setting until it is raised or emptied. **A zone needs this to water.** With a [water meter](#water-meters) it is still required: what the zone starts from, and what keeps a wrong meter in bounds. | L/min | null |
| `soaked_pct`, `dry_pct` | With soil probes: their reading when the soil is full (a day after a soaking) and when the zone has dried to its due mark. Empty: the probe calibrates itself ([Soil probes](#soil-probes)). `soaked_pct` must be above `dry_pct`. | % | empty |
| `balance_negative_dry` | Only for a water-balance sensor picked as a probe: `true` when it goes below 0 as the soil dries; `false` when a positive value is mm dry ([Soil probes](#soil-probes)). | | false |
| `trust` | This zone's own probe trust; empty follows `probes.trust`. | % | empty |
| `wet_mark` | With a soil moisture sensor: at or above this reading, the zone is "still wet" and skipped ([F-006](../features/watering.md#f-006-soil-still-wet)). | % | null (off) |
| `weight` | The zone's importance: how much it counts when a night is too short for every zone. One with 2 ends half as dry as one with 1 ([How a short night is split](short-nights.md)). Above 0. | | 1 |
| `max_night_l` | The most this zone may get in one night. Empty: no limit of its own; the night's absolute maximum still applies. | L | empty |
| `watch_extreme` | `true` on the one zone whose deficit decides whether it is a long dry spell ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). If no zone has it, the first zone decides. | | false |
| `sprinkler`, `soil` | Only for the [suggested longest passes](blocks.md#suggested-longest-passes-by-soil): this zone's sprinklers, `spray` or `rotor`, and its own soil; an empty soil follows `site.soil`. | | empty |

**Choosing the values**

- `estimate_lpm`: run the zone for a few minutes and read a water meter, or time how long a bucket takes to fill and scale it up. Every litre and cost based on it has *about* before it ([F-022](../features/watering.md#f-022-estimated-flag)).
- `due_mm`, `dose_min_mm`, `dose_max_mm`: the dose follows the deficit, kept between the minimum and the maximum. With the defaults, a zone is watered once it is 8 mm short, with 8 mm. Larger, rarer waterings (a higher due mark and a higher maximum) push water deeper. Smaller, more frequent ones suit shallow roots and sandy soil.

### `budget`: the money and the climate

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `summer` | The most irrigation may add to one month's bill in summer. | currency | required |
| `winter` | The same for the other months. | currency | required |
| `year` | The most irrigation may add over 12 months, counted from the day you installed. | currency | required |
| `et0_normal` | Your climate's normal daily evaporation for each month, January to December: 12 numbers. Used for an hour with no station data, and to estimate how many waterings the rest of the month needs. | mm/day | required |
| `rain_normal` | Normal rain for each month, January to December: 12 numbers. The "Flexible" budget care uses it, and so does [Budget and need](budget-need.md), whose figures are too high without it. | mm/month | null |
| `margin` | Plan to stay this far under every limit (0.15 = plan to 85 %). | fraction | 0.15 |
| `summer_months` | The months that use the `summer` limit, as numbers (January = 1). **The default suits the southern hemisphere**; in the north, use for example `[5, 6, 7, 8, 9]`. | | `[11, 12, 1, 2, 3]` |
| `reading_day` | The day of the month your water meter is read: the billing month starts that day. Must be 1–28. | day | 1 |
| `floor_mm` | With `spread: pacing`: when money is tight, waterings are spaced out by raising the due mark, but never above this (or the zone's own due mark, if higher) ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care)). | mm | 18 |
| `expected_house_m3` | The water the house uses in a month without irrigation. Irrigation's cost is counted on top of it. | m³ | 10 |
| `notices.weekly_day` | The weekly reminder's day: when a warning is not dismissed, one notification to the notify action links to the panel ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)). In the Budget form. | mon–sun | wed |
| `notices.weekly_at` | The weekly reminder's local time. | time | 09:00 |
| `notices.summary` | When the summary of what happened goes, as the event `summary` ([Events](events.md), [F-234](../features/planned-budget.md#f-234-summary-notification-of-what-happened)): `off`, `month_end` or `mid_and_month_end`. In the Budget form. | | `month_end` |
| `notify_gone` | Say when the month's money is gone: the event `budget_gone` ([Events](events.md), [F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone)). | on/off | on |
| `good_pct` | The part of the zones' need, in %, that the good budget would meet ([Budget and need](budget-need.md)). It changes nothing the integration waters. | % | 80 |
| `spread` | How the month's money is made to last ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget)). `expected`: each night is held to the money left over the watering nights the weather is expected to ask for; `calendar`: over every night left in the month; `pacing`: no nightly limit, waterings are spaced out instead (`floor_mm`). | | `expected` |

**`night`: the most one night may use** (in the Budget form)

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `max_l` | The absolute maximum per night, a guard against a wrong setting or a bug. Always set: empty is filled in once with every zone's maximum dose × its area, summed, × 1.2. It limits our water only: what someone else waters doesn't count towards it, nor towards the budget. A repair warns when it is under the zones' minimum doses or more than the window can deliver; a night that reaches it raises an error. | L | filled in once |
| `catch_up_factor` | A night may pass the even night by this factor to catch up… | × | 1.2 |
| `catch_up_max_min` | …or by these minutes, whichever is smaller (in litres at the zones' mean flow). | min | 20 |
| `join_pct` | A zone at least this percent of its due mark dry joins a night another zone waters ([F-203](../features/planned-budget.md#f-203-join-rule)). 100 turns joining off. | % | 80 |

**Choosing the values**

- `summer`, `winter`, `year`: start with what you are happy to pay. When money is short, each night is held to its part of what is left, and a short night is shared by need ([How a short night is split](short-nights.md)); a zone the money can't pay a minimum dose for doesn't water ([F-063](../features/money-and-tank.md#f-063-money-pays-a-minimum-dose)).
- `et0_normal`: your national weather service or a climate database may publish monthly reference evapotranspiration (ET0). If you have run the integration for a while, the zone deficits give a feel for it too.
- `expected_house_m3`: one ordinary month's bill, without watering.

### `extreme`: a long dry spell

A long dry spell ("extreme") lets the zone marked `watch_extreme: true` water even when rain totals are unknown (unless its soil probes count: then [they decide](#soil-probes)), and raises a suggestion in Repairs: force a watering, or give the zone more importance ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). It changes no setting.

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `mm` | The watched zone's deficit that counts as very dry. | mm | 15 |
| `days_in` | Days in a row at or over `mm` before it is a dry spell. | days | 5 |
| `days_out` | Days in a row under `mm` before the dry spell ends. | days | 3 |

The count is updated once a day, just after midnight.

### `tank`: the tank the water comes from

**The water supply** ([F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited)). `supply.type` (the tank form's **Water supply**) is `unlimited` or `tank`; **empty means `unlimited`**:
- **Unlimited** (the default): watering from the mains, or any supply that never runs out. There is no tank count, no wait for the tank and no reserve; the rest of `tank` is not used, and there is no Tank sensor, no **Tank full** button and no tank on the panel. A pass is still bounded by what is owed, the window and the longest pass, and the long wait after each pass stays.
- **Tank:** the zones draw from a tank. `capacity_l` is then required (above 0), and the tank needs **at least one way to be counted**, or the forms refuse it (at the inputs step, where both are known, and at **Save**):
  - a **tank level** sensor (an input, [Step 2](#step-2-inputs)), in litres or in % of `capacity_l`;
  - a **tank fill flow** sensor (an input), on what fills it, in L/min;
  - a fixed fill rate, `fill_lpm` below.

  **The coverage check:** saving the tank or the window works out an average day of the hottest month (the one with the highest `budget.et0_normal`): what the zones need (crop factor × that normal × area) against what the window, and a tank with a fixed fill rate, can deliver. When it falls short, the form says so once, and why: the window is too short, or the tank fills too slowly. Send it again to keep the settings ([D-61](../DESIGN.md#d-61-the-coverage-warning-a-settings-check-now-the-nightly-warning-with-f-228)): that puts the warning on the panel's list of dismissed warnings. Dismissed, it comes back if coverage falls 10 points or more below what it was then (dismissed at 70%: at 60%, not at 65%). At 100% it leaves the dismissed list, and a later shortfall is a new warning.

  The level sensor counts first, then the fill flow sensor, then the fixed rate; when the level sensor is stale or not trusted, the fill flow sensor carries on from the last good figure, and the Tank sensor says so (attribute `calculated`). With a sensor set and none counting, the count holds, and the fixed rate takes over only once the sensor failed, with `float_band_l` empty too. Without a fixed rate the count stays where it was, less what is watered, and the watering holds at the reserve. The Tank sensor's attribute `source` says which one counts now (`level`, `flow`, `rate`, or `none` with only the button), and `fill_lpm` and `fill_from` the fill rate in use and where it comes from.

Without a sensor, Sprink-O-Matic **reckons** the tank: full when you say so, minus every booked run, plus an assumed refill ([F-070](../features/money-and-tank.md#f-070-reckoned-tank), [F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). A pass never takes the tank below its reserve ([F-034](../features/passes-and-safety.md#f-034-tank-reserve)).

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `capacity_l` | How much the tank holds. Required with a tank only. | L | required |
| `reserve_l` | Kept for the house: watering never uses it. Only applies when `house_on_tank` is true. | L | 0 |
| `house_on_tank` | `true` if the house also draws from this tank. | | true |
| `house_lph` | The house's assumed use per hour, counted since the tank was last full (or since the level sensor's last report). | L/h | 0 |
| `float_band_l` | How far the level must drop before the tank's float opens and refilling starts. Empty or 0: the tank refills as soon as water is drawn. With a tank sensor, set the real band: a sensor that failed is then told sooner, and a healthy one isn't told wrongly. | L | null |
| `fill_lpm` | How fast the tank refills once the float opens. The fixed fill rate, used with no level or fill flow sensor set, or once the one set failed. | L/min | null |
| `refill_lpm`, `refill_min_minutes` | For the tank fill flow sensor, or the flow of a supply meter before the tank: a refill starts once it reads `refill_lpm` or more for `refill_min_minutes` minutes in a row, and ends at the first minute under it. | L/min, min | 12, 5 |
| `pump_max_lpm` | The most a zone can draw. A meter that says more, in a run or worked out from a refill, is read as wrong (or 1.5 times the zone's estimate, when that is more). It counts without a tank too. | L/min | 80 |

**Choosing the values**

- **With a float valve:** set `fill_lpm`, and `float_band_l` if the float waits for the level to drop before it opens. A new install then starts with the tank full, and the refill is assumed from then on. Leave the band empty only when the tank really refills at once: otherwise the count runs ahead of the water in the tank.
- **Without a fill rate or a sensor,** the tank only becomes full when you press the **Tank full** button, and it never refills by itself. Until you press it, the tank counts as empty, and a night only waits ("not enough water in the tank"). Press it after every refill.
- **A tank level sensor:** each new report sets the count; the runs booked between reports still come off. Silent for 6 hours (or unavailable), it is stale. If zones ran 10 minutes and the level didn't move though a report was due, it is not trusted until it reports something else. One that reports less often than every 2 hours can make a night of much water wait for its next report. A new install with one starts at its first report; the **Tank full** button is then only a fallback.
- **A tank fill flow sensor:** at or over `refill_lpm` the tank is filling, the night waits for a whole pass, and the litres it reads are added. When a refill that was flowing stops, with the sensor still available, the tank is full. Unavailable (a mains cut can do that) or silent for 6 hours, it says nothing: the count holds, less what is watered, and the fixed rate, if set, carries on only once the sensor failed. One that reports seldom, each hour say, can miss a short refill, and the tank then never counts as full by it: use one that reports every few minutes. A new install with one starts with the tank full, as the flow says nothing until the next refill.
- **The reserve is taken from the count, not from the real tank.** If the tank stops filling and the count doesn't know it (a float stuck shut, the mains off, a refill assumed or misread), a night waters into the reserve and past it, and the pump can run dry. With the tank really empty, only selecting **Off** stops the watering, or a tank level sensor, and that only while it reports. Once it failed, the tank goes on in **fallback mode** if a fill rate is set, unless the level sensor last read low: then the count holds, as the tank may not be filling, until you press **Tank full**. In fallback mode it is counted by that rate, as if there were no sensor, so the pump can run dry. A repair, the panel and the alert say so once the sensor is unavailable, or didn't show a refill that the tank must have had, and the logbook says when it starts and ends. When the sensor reads again, its reading counts at once: if it is far under the count, no other run opens until the tank holds enough above its reserve. To have the watering held whenever the sensor is silent, leave the fill rate empty. A sensor that is silent but not unavailable is known to have failed only after a run or two; until then nothing is assumed, and the count holds.
- **A level sensor that reports seldom** (every 15 minutes or more) can say nothing during a run. It is trusted until its next report is due, by its own pace, and again as soon as it says something else. Between two reports the count only goes down, with a fill rate set too, so a night of much water can wait at the reserve for the next report. The fixed fill rate counts only once the sensor failed.
- **A level sensor that moves in big steps** can't show a refill smaller than its step. Expect the warning that the tank is in fallback mode, for most of the day, on a tank that is filling well; a `float_band_l` of at least that step makes it rarer. With a stored 0, and a float that really needs much more, it can come once too: set the float's real litres.
- **A dry run's own tank** (F-072) is calculated only, from the fixed rate: a reading of the real tank would undo what it drew on paper. In Live, tonight's plan starts from the tank's count now. Without a fill rate it assumes no refill, so it can show less than the night gives. With a rate it assumes the refill, whatever `float_band_l` says, and shows more than the night gives if the tank isn't filling.
- **No tank at all** (watering straight from the mains): leave `supply` out (unlimited, the default).
- **A level sensor that is wrong:** look at the tank, and if it is full, press **Tank full**. If the sensor still reads far less, it is ignored from then on, and the tank is counted as if it had none: by the fill flow sensor or the fill rate, else only by the runs. A warning says so and can't be dismissed. In the panel's **Settings → Tank and meters** (the warning's button, **Tank settings**), remove the sensor, or fix it and save, changed or not, to use it again; in Configure, remove it in **Inputs**, or save **Tank and meters**. Press it only when you have seen the tank full: the pump can run dry if it isn't filling.
- **Changing a tank to unlimited:** the Tank sensor and the **Tank full** button are no longer provided; Home Assistant lists them as such, and you can remove them from its entity settings.

### `waits`: when the night waits

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `wind_mean_kmh` | Wait while the 10-minute mean wind is above this ([F-035](../features/passes-and-safety.md#f-035-wind)). A zone may set its own. | km/h | 12 |
| `gust_kmh` | Wait while the gust is above this. A zone may set its own. | km/h | 25 |
| `pause_hold_min` | After the last "pause while on" entity turns off, wait this long more ([F-037](../features/passes-and-safety.md#f-037-pause-while-in-use)). | min | 10 |
| `forecast_skip_mm` | A zone waits for forecast rain of at least this much in the next 48 hours (and at least half its deficit) ([F-007](../features/watering.md#f-007-rain-forecast-hold)). | mm | 2 |
| `forecast_max_holds` | …but waits at most this many nights in a row. | nights | 2 |
| `rest_nights` | After a night that gave a zone at least its smallest dose, the zone rests this many nights; a zone whose watering was cut short of its need, by the nightly limit for example, doesn't rest ([F-207](../features/planned-budget.md#f-207-next-night-after-a-capped-night)). 0 = off: a zone due every night waters every night. Each zone may set its own `rest_nights`; empty follows this one ([F-005](../features/watering.md#f-005-not-two-nights-running)). | nights | 1 |
| `rain_min_mmh` | The "raining now" flag makes the night wait only when rain is also measured at this rate or more: the rain rate's reading, or, without one that can be read, the daily total's rise as a rate: the largest over the last 15, 30 and 60 minutes, each over the minutes its readings cover, so rain that has just started isn't diluted by the dry minutes before it. A rise is counted from the highest reading so far, so a reading that dips and comes back adds nothing. Once measured, rain stays measured for 15 minutes, so a gauge that reports seldom near the minimum doesn't make the night start and stop every few minutes. One gauge step in the last hour counts as rain: with the default 0.2 mm/h, a single 0.2 mm tip while the flag is on makes the night wait about 75 minutes (the hour, plus the 15-minute hold). Taking the largest of the three windows errs toward waiting, for a coarse gauge or one that reports seldom. A gauge measures nothing between its steps: a 0.2 mm tipping bucket in rain of 0.4 mm/h tips first after 30 minutes, and until then the flag is ignored and the night may water. The daily total is read every minute, all day, so the hour is known when the window opens; after a restart of Home Assistant it needs 15 minutes of readings, and until then the flag counts alone (a settings save keeps them). A flag on with less measured is taken as the sprinklers' spray and ignored. With no rain gauge that can be read, the flag counts alone. With no flag set, rain measured at this rate is enough by itself ([F-036](../features/passes-and-safety.md#f-036-raining-now)). | mm/h | 0.2 |
| `block_max_min` | The longest pass without a rest: the most watering minutes of the zones that run one after another before the long wait; the gaps between zones don't count ([Passes and rests](blocks.md)). Between `run_min` (at least 1) and 120. Empty it to go back to the default. Keep your controller's own limit at least a minute above it ([F-030](../features/passes-and-safety.md#f-030-passes), [Your controller's limits](controller.md)). An install updated from 2026.12.0 gets its controller's limit less a minute. | min | 15 |
| `zone_gap_s` | Inside a pass, the wait between one valve closing and the next opening, in seconds. Many pumps keep running a few seconds after a valve closes: a shorter gap keeps the pump running through the change, a longer one lets it stop. At least your controller's own delay between zones, if it has one. Between 0 and 600. | s | 30 |
| `run_min` | The shortest pass worth running. A remainder shorter than this is dropped, rather than starting the pump for it ([F-032](../features/passes-and-safety.md#f-032-no-tiny-leftovers)). Passes are whole minutes, so below 1 it works as 1. | min | 3 |
| `soak_min` | The shortest rest between passes, so the water soaks in. Between 0 and 120. | min | 30 |
| `soak_factor` | Or a rest of this many minutes for each minute the pass watered, if longer. Between 0 and 10; 0 = off ([F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass)). | × | 0 |

If the wind or gust reading is unknown (the entity is unavailable), the night counts it as windy and waits, whatever a zone's own limits.

The rest after a pass is the larger of `soak_min` and `soak_factor` × the pass's watering minutes. A factor close to "zone flow ÷ tank refill rate" (for example 40 ÷ 10 = 4) makes the rest about as long as the tank needs to refill what the pass drew.

### `window`: when the night may water

The night's zones are decided, and the first pass may start, at the window's start; a pass must end 2 minutes before the window does, and one that would run later is shortened. The window is yours to choose ([F-001](../features/watering.md#f-001-night-window), [F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice)). Each edge is a clock time **or** a sunrise or sunset, plus an offset in minutes, with a clock limit:

```yaml
window:
  start: {sun: sunset, offset_min: 120, earliest: "21:00"}   # or start: "22:00"
  end: {sun: sunrise, offset_min: -30, latest: "07:00"}
```

| Setting | Meaning | Default |
|---|---|---|
| `start.at` / `start.sun` | A clock time, or `sunrise` / `sunset`: exactly one. `start: "22:00"` is short for `start: {at: "22:00"}`. | `at: "00:05"` |
| `start.offset_min` | How many minutes from the time or the event it starts: 15 is 15 minutes after it, −15 is 15 minutes before. −720 to 720. | 0 |
| `start.earliest` | A start earlier than this waits for it. | none |
| `end.at` / `end.sun` | As for the start. | `sun: sunrise` |
| `end.offset_min` | How many minutes from the time or the event it ends, with the same signs. | −15 |
| `end.latest` | An end later than this ends here instead. | `"07:00"` |

- **In YAML an edge you write is whole:** the defaults above are those of an edge you leave out. In `end: {sun: sunrise}` there is no offset and no limit: it ends at sunrise, not 15 minutes before. In the forms each field has its own default.
- A night is named by the date its start event falls on, and it ends at the first end event *after* the start event: `sunset + 120 → sunrise − 30` waters across midnight into the next morning. By default the window opens at 00:05 and closes 15 minutes before sunrise, or at 07:00 if that is earlier.
- The end never runs into the next night's start. A night whose end comes before its start is empty: it stops at once with "the window is empty tonight". With no sunrise or sunset that day (far north or south), an edge uses its limit alone; without one, the night stops with "no sunrise or sunset today" and the alert says so.
- A start missed while Home Assistant was down is begun late, at the next minute, while the window is still open.
- On the day clocks go forward, a start the clock skips moves forward by the change (00:05 on a 00:00 → 01:00 day opens at 01:05); on the day they go back, a start in the repeated hour opens the night once.
- A run belongs to the date it **started** on: the money, its billing month and the simulator's rows count it there, so a pass from 23:55 to 00:09 on the month's last day is billed to that month. "Watered last night" and the day's dose count by **watering night** (the night whose start is the latest at or before the run).
- The form also says on how many nights the window is longer than 16 hours (for example a start equal to the end, which gives a whole day).
- The form checks the window over the coming year at your location: it refuses a window empty every night or one that runs into the next night, and otherwise says on how many nights it is empty or shorter than a pass. The old names (`latest_end`, `before_sunrise_min`) are read as the same window.

### `probes`: soil probes

In Configure, *Soil probes*, or the panel's settings. The *Probe trust* number entity of 2026.12.4 and before is removed: an automation or a card that used it must go. Its value is kept.

| Setting | Meaning | Default |
|---|---|---|
| `trust` | How much the soil probes count: deficit used = trust × the probes + the rest × the built-in balance. 0 % only shows them; 100 % uses them alone while they are usable. A zone may set its own. | 80 % |

See [Soil probes](#soil-probes) below.

### `home`: the figures on the panel's Home

Since 2026.12.7. In Configure, *Home page*, or the panel's settings. Which figures [the panel](panel.md#home) shows under its first card, in order, and how it writes money. It changes nothing in the watering.

| Setting | Meaning | Default |
|---|---|---|
| `card_1`, `card_2` | The first two, side by side. | `limit`, `water` |
| `card_3`, `card_4` | Up to two more, under them. | `last_rain`, `last_watering` (none up to 2026.12.9) |
| `decimals` | How many decimals every sum of money has on the panel, 0 to 3 (since 2026.12.10). Empty: as Home Assistant shows them. That is two, or, for a sum that one of the sensors shows (Month cost, 12-month cost, Budget left, Extra cost), the display precision you gave that sensor. | none |

Each is one of: `limit` (what limits tonight), `water` (the water planned for tonight; during a night, what it has given), `zones` (how many water tonight), `tank` (its level), `month_cost`, `month_litres`, and, since 2026.12.10, `last_rain` and `last_watering`. One chosen twice shows once, and one your garden has nothing for (no tank, free water) isn't shown.

### `supply_meter`

Where the supply's [water meter](#water-meters) is, needed only with a tank: `"mains"` before the tank (it sees the refills) or `"pump"` after its pump (it sees each run). The meter itself is picked with the inputs.

### `meter_factor`

How far a [meter](#water-meters) may be from a zone's estimate, 1.1 to 3; 1.5 unless set. It is also the most a wrong meter can stretch a watering ([When the meter is wrong](#when-the-meter-is-wrong)).

## Step 2: Inputs

The entities it reads. None of these is ever switched or written (a zone's valve and run time, in [Step 3](#step-3-zones), are, in Live). The form marks the required ones. Each field's help says what it is for, and for many what happens without it; the table below has them all.

Some measurements are read as they are now, every minute: wind, gust and soil moisture. Those have an **age limit**: one that has not reported for longer counts as unavailable, the same as when Home Assistant shows it unavailable, and the same fallback applies. On/off entities and settings have none: they report only when they change, so silence means unchanged. Hourly figures come from the recorder's statistics, where a missing hour is already a gap, so they have none either.

**A wind or gust sensor that reports only when its value changes** (some template sensors, or a device with a change-only or throttle filter) can look silent on a calm night, when the value stays the same; after 15 minutes it counts as unavailable and the night waits for wind. Look at the sensor's history on a calm night: if it is flat with no new reports, make it report periodically (for example a heartbeat or a time-based update on the device), or feed the input from a sensor that does.

| Field | Entity type | Needed | What it does |
|---|---|---|---|
| Temperature | sensor | Yes | Hourly balance. |
| Humidity | sensor | Yes | Hourly balance. |
| Wind speed | sensor | Yes | Hourly balance, and the wind wait (10-minute mean). Age limit 15 minutes: silent longer, it counts as windy and the night waits. |
| Wind gust | sensor | Yes | The wind wait. Age limit 15 minutes, as wind speed. |
| Solar radiation | sensor | Yes | Hourly balance. By day, an hour without a solar figure uses the month's normal, like a missing temperature, and counts as a filled hour; at night it counts as dark. |
| Pressure | sensor | No | Hourly balance. Without it, worked out from `site.elevation_m`. |
| Rain today (daily total) | sensor | Yes, one of: this, the rain rate, or the weather forecast. The form refuses a setup with none of them. | The hour's rain is the hour's increase. For the raining-now check it is also read live, with an age limit of 15 minutes: silent longer, the rain measured is not known and the flag counts alone. So the total must report at least every 15 minutes, also when it doesn't change: one that reports only when it changes (an MQTT sensor sending on change, a `utility_meter`) is silent all through a dry day, and a raining-now flag set off by spray is then never ignored. The trace says when this happens. |
| Rain rate | sensor | | Used when there is no daily total: the hour's mean mm/h is the hour's rain. |
| Raining now | binary_sensor | No | The night waits while it is on ([F-036](../features/passes-and-safety.md#f-036-raining-now)). Unknown is not a wait. With a rain rate or daily total set, it counts only while rain is measured at `rain_min_mmh` or more ([`waits`](#waits-when-the-night-waits)); without it, rain measured at that rate is enough by itself. If your gauge is in a sprinkler's spray, set a raining flag or move it. |
| Weather forecast | weather | Only when there is no rain field | Rain in the next 48 hours, from the hourly forecast, each hour weighted by its chance of rain. With no rain field, also the rain that fell: see [Rain from the forecast](#rain-from-the-forecast). |
| Controller online | binary_sensor | No | Off, unknown or unavailable: the night waits up to 15 minutes, once a night, then stops with an alert ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)). |
| A valve didn't close | binary_sensor | No | On stops the night. Unknown or unavailable waits as for a controller that can't be reached. |
| Daily limits reached | binary_sensor, several | No | Any one on stops the night. Any one unknown or unavailable waits as for a controller that can't be reached. |
| Controller's run limit (minutes) | number | No | Information only: the longest single run the controller allows. When it isn't at least a minute above `waits.block_max_min`, an alert warns that the controller may cut a pass short. See [Your controller's limits](controller.md). |
| ET0 forecast | sensor | No | A sensor whose state is the coming day's reference evaporation, in mm (an attribute `forecast` may list the days after it). With `budget.spread: expected` it counts the evaporation ahead. Without it, the weather forecast's daily highs and lows are used, else the month's normals. |
| Tank level | sensor | No | Only with a tank. The water in it, in litres (or another volume) or in % of `tank.capacity_l`; each report sets the tank's count. Age limit 6 hours; not trusted once zones ran 10 minutes and it didn't move though a report was due, until it says something else. Without it, the fill flow sensor counts, else the fixed fill rate ([`tank`](#tank-the-tank-the-water-comes-from)). |
| Tank fill flow | sensor | No | Only with a tank. The flow filling it, in L/min (or another flow): a refill and its litres, and full when a refill stops. Age limit 6 hours. Without it, the fixed fill rate counts; silent or unavailable, the count holds until the sensor failed. |
| Supply meter: total | sensor | No | A water meter on the supply of every zone, as a running total in L or m³ ([Water meters](#water-meters)). |
| Supply meter: flow | sensor | No | The same meter's flow now, in L/min (or another flow). Alone, or beside the total. |
| Pause while any is on | light, switch, binary_sensor, input_boolean; several | No | The night waits while any is on, and a running pass is cut. After the last one turns off it waits `pause_hold_min` more ([F-037](../features/passes-and-safety.md#f-037-pause-while-in-use)). |
| Wait while any is on | the same types; several | No | The night waits while any is on, without cutting a pass ([F-038](../features/passes-and-safety.md#f-038-wait-while-in-use)). |
| Safety message: notify action | text | No | A notify action, for example `notify.notify`, that gets the plain-text safety message in Live; the form refuses an action Home Assistant doesn't have. Empty: nothing is sent ([Events](events.md#the-safety-message)). Not an entity: nothing is read from it. |
| Safety message: data | object | No | Data added to the safety message's call, for example `title: Sprinklers`. Must be a mapping. |

### Water meters

With a meter, the litres are measured instead of estimated ([F-214](../features/planned-night.md#f-214-meters)). Any sensor of a running total (L, m³ or another volume) or of a flow (L/min or another flow) will do; set both when the meter has both.

- **Which meter:** a zone's own (step 3), else the supply's, which may be shared with the house: zones run one at a time, so what it counts during a run is the zone's.
- **The first runs:** until the meter has measured a run of 5 minutes or more, the zone waters by its `estimate_lpm`. Without an estimate it isn't watered by itself, so the forms ask for one.
- **The zone's flow** is the middle one (the median) of its last 20 measured runs, and *about* goes away.
- **An odd run** (a tap opened in the house, say): after 5 runs, one far from the usual flow counts as the usual flow × its minutes for the zone, and isn't learned from. The money counts what the meter measured. 3 odd runs in the last 5 raise [a repair](messages.md#repairs), and the flow is learned anew.
- **A meter that doesn't report,** doesn't move during a run, or says more than a pipe or a zone can take: that run counts the zone's flow × its minutes, marked estimated. 3 in a row raise a repair. The watering goes on.
- **The house's water:** with a supply meter, the month's money takes what the house really used (the meter less the watering), and never less than `expected_house_m3`. It starts with the first billing month the meter saw whole.
- **With a tank,** set [`supply_meter`](#supply_meter). Before the tank, the meter's flow tells the refills and when the tank is full, and each zone's flow is learned from the refill after it watered alone. It sees the house too, so while its refills add up to less than half of what was watered since the tank was last full, they are taken for the house's use. When it hasn't been counted full for 3 nights in a row, [a repair](messages.md#repairs) says so. **Look at the tank first:** it may not be filling. If it is full, see [When the tank's count is stuck](#when-the-tanks-count-is-stuck). A total alone, before a tank, counts only the house's month.

#### When the meter is wrong

A pulse factor or a unit set wrong looks like any other reading, so a meter is believed only within bounds of the zone's `estimate_lpm`. A zone with a meter needs its estimate: without one it isn't watered, and [a repair](messages.md#repairs) asks for it.

What a wrong meter can still do, at worst:

| It reads | Then |
|---|---|
| Too low | The zone waters up to `meter_factor` (1.5) times as long as its estimate would, so up to 1.5 times its dose and the night's limit. The money counts what the zone was credited: at least the estimate divided by 1.5. |
| Too high | The zone waters too little, down to its estimate over `pump_max_lpm` (25 against 80 L/min: a third). Its runs are billed too much, up to `pump_max_lpm` × the minutes. |
| A jump that never comes back, after hours without water | It counts as the house's use when a pipe could have delivered it (500 L/min for those hours). The month's money can be gone too soon; the next month starts clean. |
| Low, on the supply before a tank | The tank looks emptier than it is, and the watering can be held until you put it right ([When the tank's count is stuck](#when-the-tanks-count-is-stuck)). |
| Right, but the tank isn't filling, and the house draws as fast as a refill would | The house's use can be taken for a refill: at once when it adds up to half of what was watered, else from the fourth night on. The tank then counts as full while it is empty, and the pump can run dry. |

What it can't do:

- **Water for hours:** a flow under the estimate divided by 1.5 isn't believed.
- **Stop the watering** by going silent, falling to 0 or a moment's wrong figure: a rise over 500 L/min, or a run over `pump_max_lpm` (or 1.5 times the estimate, when that is more), isn't counted.

When the two are more than 1.5 times apart, a repair says so. Time a run by hand, then correct whichever is wrong. The bounds are only as good as the estimate.

#### When the tank's count is stuck

With a supply meter before a tank, **a zone's estimate or an assumed house use (`house_lph`) that is too high can hold the watering until you act.** The tank then counts emptier than it is. Once the count is at the reserve no zone runs, so a tank that is really full never refills, and nothing sets the count right.

**Why a refill can be refused.** When the meter stops rising after a watering, the tank is normally full: its float has closed. But the meter also stops when the supply is gone, and it also rises when only the house draws. So the litres are checked: a refill should bring back about what the zones drew. One that brought less than half is not taken as full: the supply may have failed halfway, or it was a shower.

**How the estimate causes it.** What the zones drew is the estimate × the minutes, until their flow is learned. Say a zone really gives 25 L/min, its estimate says 60, and it runs 10 minutes. The count drops by 600 L, the tank by 250. The float closes after 250 L and the tank is full, but 250 is less than half of 600, so the refill is refused and the count stays low.

It happens:

- **with an estimate from a little under twice the real flow:** the refill looks too small for what was watered, and is taken for the house's use;
- **with less than that, when the float opens late:** the count reaches the reserve before the float has opened. That is when the estimate over the real flow is more than what the tank holds above its reserve over the litres the float waits for. With 700 L above the reserve and a float that opens 600 L down, an estimate 1.2 times too high is enough; one that opens 400 L down stands 1.7 times;
- **with right estimates, by the house's assumed use:** `house_lph` comes off the count every hour, watering or not, until the tank is counted full. At 20 L/h, 700 L above the reserve are gone in 35 hours; at 60 L/h, in 12. When the house really uses less, or the float tops the tank up too slowly for the meter to show a refill (under `refill_lpm`), the tank is full and the count isn't.

A repair says so by the third night when a refill was refused, or on the fourth night that waits for the tank when none came at all. A night forced by hand counts as a night. **To get out, do both:** correct what is too high (the estimate; or lower `house_lph`, or set `house_on_tank` to `false` if the house isn't on the tank), then press **Tank full**. The correction alone leaves the count where it was, and Tank full alone can lead back to the same place. The watering doesn't go on by itself: from here a full tank and an empty one with no supply look the same, and with an empty one the pump would run dry. **Tank full** sets the count at once; the repair stays until a refill brings enough. From the fourth night on, any refill the meter sees counts the tank full, whatever it holds.

If the float waits for more litres than the tank holds above its reserve, right estimates get stuck too: lower `reserve_l`.

**Known limits.** In each, look for "not enough water in the tank" waits night after night; the way out is the same, except where it says otherwise.

- **The repair can come later.** While what is left above the reserve is less than one shortest pass (`waits.run_min` × the zone's flow) but not yet nothing, a night held by the house's assumed use alone doesn't count. With a very small `house_lph` the repair took 6 to 8 held nights.
- **A tank that can't hold the shortest pass above its reserve** never waters, and no repair says so. Lower `reserve_l` or `waits.run_min`.
- **A tank counted by its own fill flow sensor** can be held in the same ways, except by a refused refill, and no repair says so yet.

A meter that reports only every few minutes measures short runs badly, low or high, within the same bounds. One that reports every few seconds is best.

### Rain from the forecast

Without a rain sensor, the integration takes each hour's rain from the weather entity's hourly forecast:

- Once an hour it asks the entity for its forecast and keeps the figure for this hour and the next, as given (not weighted by the chance of rain). When the hour is over, that figure is the hour's rain in the balance.
- Home Assistant keeps no history of forecasts, so the integration keeps its own. **Hours before it began aren't counted** as rain, and the first day's trace says the record is short. A new install starts as if those 30 days had been dry.
- An hour whose forecast couldn't be read, and that the hour before didn't cover, is a rain gap, as for a gauge ([No rain data](troubleshooting.md#no-rain-data)). The record begins at the first try, read or not, so a forecast that never answers shows as gaps, not as a dry garden.
- **The weather entity must offer an hourly forecast:** the form refuses one that only gives a daily forecast. One that hasn't loaded yet is let through.
- The forecast's rain is in the weather entity's unit (`precipitation_unit`: mm, cm or in) and is converted to mm.
- A forecast is a model's estimate for the area, not a measurement in your garden: it misses local showers and counts some that never fell. **A rain gauge is better.** A gauge, when one is set, is always used instead.
- The deficit sensors' `rain_source` attribute and the trace's `weather` step say which source is in use.


"Pause while any is on" suits things that need the water pressure or the tank, such as a house pump or a washing machine. "Wait while any is on" suits things that only make watering a bad idea for now, such as a garden light that means people are outside.

### Soil probes

Any sensor that reports soil moisture in % can be a probe; a zone may have several ([F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes)).

- **Each probe calibrates itself as the soil dries** (not in 2026.12.11 yet; see below for what it does). Its reading is set against the built-in balance, hour by hour, which gives the reading with the soil full (0 mm of deficit) and what each point below it is worth in mm. Wetter than full counts as 0; drier goes on along the same line up to `cap_mm`.
  - **Which hours it learns from:** those from 24 hours after the last rain (0.2 mm or more in an hour) or real watering, when the soil has drained and only dries. Not while the balance is past full or at `cap_mm`. A dry run's waterings wet nothing and change nothing here. After rain figures went missing it waits for a soaking (20 mm of rain in a day, or a real watering, that leaves the balance full), or for a week.
  - **A first calibration** comes after drying by a quarter of `due_mm` in one dry spell (2 mm when a zone is due at 8), once the reading has clearly fallen. It counts for a part of the trust, which grows with the drying behind it. At three quarters of `due_mm`, in one dry spell or several cut short by rain, it counts in full. So with the trust at 80 %, a probe halfway there counts for 40 %. Only a full one can speak for a zone while rain figures are missing.
  - **A probe in two zones** is calibrated in each, against that zone's own balance.
  - **The newest drying counts most,** so a probe that was moved finds its calibration again in a few dry spells.
  - **From its past:** when a probe is added, the release with this is installed or the zone's crop coefficient (`kc`) changes, it is calibrated at once from up to 90 days of what Home Assistant kept of it, of the weather and of your waterings, and never from before Sprink-O-Matic was installed. That needs a rain gauge, and a probe whose sensor keeps statistics (it has a `state_class`). Otherwise it starts from now.
- **A probe is calibrated against the balance, so a wrong balance gives wrong probes.** It puts right a part of the rain that the gauge missed. It does next to nothing about water the integration doesn't know of, such as a hose: that wets the soil in the middle of a dry spell, and bends the calibration too. And it can't tell that the balance always counts too little or too much. If the plants look thirsty, or the soil stays wet, correct the zone's crop coefficient (`kc`): its probes are then calibrated again.
- **A probe that can't tell is left out.** When one step of its reading is worth more than 2 mm, or its reading doesn't fall as the soil dries, it shows as `flat`. When its readings are more than 4 mm from the balance on average, it shows as `unsteady`. Neither is a fault, and neither stops anything. Check that the probe is well in the soil, or move it.
- **Or type the two readings:** soaked (`soaked_pct`, 0 mm of deficit) and dry (`dry_pct`, when the zone is at `due_mm`), for all of the zone's probes. Typed readings win, and count in full at once. With only one typed, the calibration gives the other.
- **Until it has a first calibration a probe is "learning"**: shown, not counted. The logbook tells when it is calibrated.
- **The panel says where each probe is** (not in 2026.12.11 yet), on Home under **More about** the zone: its soaked and dry readings, typed or worked out; whether it counts, in full or in part; what it waits for, how far it is and about when it gets there; and how it is worked out. An administrator has a button to type the readings. Two typed readings that are equal or the wrong way round never count: type both again.
- **In 2026.12.11 and before** a probe learned two readings instead: soaked, 12 hours after a soaking, and dry, once the balance had dried by `due_mm` with nothing wet in between. Where it rains often the second never came. Those readings are dropped with the update, as they were taken too soon; typed ones stay.
- **A water balance as a probe.** Another integration's sensor that says how short of water the soil is, in mm, cm or in, can be picked as a probe too, alone or beside moisture probes. It needs no calibration and learns nothing. A positive value is mm dry; if yours goes negative as the soil dries, turn on the zone's *A negative balance means dry* (`balance_negative_dry`). Check it on the deficit sensor's `probe_mm` with the trust at 0 first: with the direction wrong, the zone waters when it is wet, or never. Don't pick a rain total: it would be read as deficit and water wet soil. The form refuses one it can tell (device class precipitation, or state class `total_increasing`); it can't tell every one. It counts while it reported in the last 26 hours, and isn't unchanged for two days while our balance moved more than 3 mm.
- **Missing rain figures don't stop a zone whose probes say it is due**, at any trust above 0, once they are fully calibrated. They must say so alone, without the built-in balance; if they don't, the zone waits. The hours without a figure count as no rain in the built-in balance's part, which only sets the amount: at 80 % trust, 10 mm of rain missed adds at most 2 mm if the probes are right, within the maximum dose. A forced watering follows the same rule, unless you give an amount. The trace says so, and the alert names the zones that are held. Rain measured now and the forecast hold work as always.
- **A water balance that takes its rain from the same gauge is blind with it.** When that gauge stops, it too says the soil is dry, and the zone waters through the rain, up to its maximum dose each time. Pick a balance with its own rain source, or leave it out. One moisture probe beside a blind balance doesn't prevent it. Two or more that read wet do, as the median is theirs, but only while their readings keep changing: a probe whose reading stays flat can count as stuck and be left out.
- **Which readings count** (a moisture probe): in % (or from a moisture sensor), between 0 and 100, available now, reported in the last 3 hours, not on a low battery (a battery binary sensor on the probe's own device, when it has one), not stuck (exactly 0 or 100, or unchanged for a day while the balance moved more than 3 mm) and not a jump of more than 10 points with no rain or watering. The value is the median of the probe's last hour of readings. Several probes: the median of those that count (two: their mean).
- **A probe can make a zone water when the balance says it isn't due:** a probe that reads dry raises the deficit used. Each night is still at most the zone's dose, and in Live the month's money limits how often; a dry run bills nothing, so on paper only the nightly limit holds it. A probe stuck dry is flagged only when it is more than 8 mm from the balance for 3 days, and that stops nothing. Start at a low trust and watch.
- **The dry-spell count reads the deficit used too:** a dry probe on the watched zone can switch "extreme" on, and with it the suggestion in Repairs.
- **Taking a zone's probes off** brings back the balance alone at once; the probe's calibration is forgotten.
- **The balance runs on its own** and is never corrected: the blend is made each time the deficit is read, for the plan, at the window's start and for the deficit sensor. Everything that reads the deficit reads the blend: the due mark, the dose, the long-dry-spell count.
- **At 0 % (observe only)** nothing changes: the probes show beside the balance, on the deficit sensor and in the trace's `dryness` step.
- **Alerts:** no usable probe for a day in a zone that has them, and probes and balance more than 8 mm apart for 3 days. Neither stops anything.
- **The simulator** replays the balance alone: it has no probe readings.
- `wet_mark` (the soil sensor's "still wet" check) is separate and unchanged.

## Step 3: Zones

One page per zone. In the forms it follows each zone's settings; in the YAML setup it comes last.

| Field | Entity type | Needed | What it does |
|---|---|---|---|
| Valve | switch | Yes | On while the zone's valve is open. Each zone has its own; it can't be changed while the zone is being watered. Every run is booked when it turns off, whoever opened it ([F-024](../features/watering.md#f-024-every-real-run-counts)). A valve that is on makes the night wait ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)). |
| Last run (minutes) | sensor | No | The controller's own count of the last run's minutes. Used for the booking when it is within 2 minutes of Sprink-O-Matic's own count. |
| Its water meter: total | sensor | No | A water meter on this zone alone, as a running total in L or m³ ([Water meters](#water-meters)). Without it, the supply meter; without either, the estimate. |
| Its water meter: flow | sensor | No | The same meter's flow now, in L/min (or another flow). Alone, or beside the total. |
| Soil moisture | sensor | No | Compared with the zone's `wet_mark`. Age limit 3 hours: silent longer, the soil check passes. |
| Run time | number | No | For Live: the controller's own run time for this zone, in minutes. Before each pass it is set to the pass's minutes rounded up, then the valve is switched on, so the controller's timer closes it. Without it, the night switches the valve off at the pass's end ([In Live](controller.md#in-live)). Never written outside Live. |
| Soil probes | sensor, several | No | Soil moisture probes (%), or a water balance in mm, whose deficit is blended with the built-in balance by the probe trust ([Soil probes](#soil-probes)). Without them, or when none is usable, the balance alone. |

Removing a zone from the settings removes its entities from this list too. Its entities go from Home Assistant as well (since 2026.12.10): up to 2026.12.9 they stayed, as no longer provided, until you deleted each. Those left by earlier removals go at the first start after updating. Their statistics stay until you delete them in **Developer tools → Statistics**. What it was given stays in the books, the last night and the month's litres, as "*Zone* (removed)". If a zone disappears from the settings anyway (renamed, or settings restored from a backup) while a night needs it, the night goes on without it: the zone's part of tonight, its deficit, memory, pause and skip and its learned flow are dropped, and a pass of it under way isn't booked: its valve is closed first, and no other opens until it has; what was booked (runs, money, past nights) stays. The trace says so (`zone_removed`). A zone given the key of one removed by an earlier save starts from zero.

## Optional: a prefill file

If the file `config/sprink_o_matic/defaults.json` exists, setup and the options flow start from it. It lives outside `custom_components/`, so updates never overwrite it. It is plain JSON, in the same shape as the steps:

```json
{
  "_about": "Keys that start with _ are notes and are ignored.",
  "settings": {
    "site": {"latitude": -30.0, "longitude": -60.0},
    "zones": [{"key": "lawn", "name": "Lawn", "valve": 1, "area_m2": 300, "estimate_lpm": 25}]
  },
  "entities": {
    "temperature": "sensor.outdoor_temperature",
    "zones": {"lawn": {"valve": "switch.zone_1"}}
  }
}
```

The `settings` part holds everything Step 1 holds, the `entities` part the field names of Steps 2 and 3, with zones under `zones` by their `key`. The example is shortened; a real `settings` part needs every required setting.

## After setup

1. Check the deficit sensors over a day or two: they should rise on dry, sunny days and fall with rain ([Entities](entities.md)).
2. With a tank that no sensor or fixed rate counts, press **Tank full**.
3. Read the **Tonight** sensor: it shows the plan for the next night, or why nothing would water ([Plans, summaries and messages](messages.md)).
4. When the plan looks sensible, switch **Mode** to **Dry run** before the window starts, and read the logbook and the **Last night** sensor in the morning.
5. After some dry-run nights you agree with, an administrator can choose **Live** ([In Live](controller.md#in-live)).
