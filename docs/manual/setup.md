# First setup

Add the integration from **Settings → Devices & services → Add integration → Sprink-O-Matic**. Setup has three steps ([F-099](../features/modes-and-reporting.md#f-099-setup-and-options-in-the-ui)):

1. **Settings**: one block of text (YAML) that describes your site, tariff, zones, budget, tank, waits and window.
2. **Inputs**: the entities it reads, chosen from lists.
3. **Zones**: one page per zone, for that zone's valve and optional sensors.

**Not in 2026.12.0 yet:** setup and Configure use forms instead, one per part (site, tariff, zones, budget, tank, waits, window, inputs). Each field says whether it is required or optional and what an empty field means; each form is checked when saved, and the reason shows under the field. Configure opens a menu of the parts: each form comes back to it, and **Save** keeps them all. The YAML editor below stays, as **Advanced: edit as YAML** (or **paste as YAML** when adding). An emptied field goes back to its default; a cleared optional input is removed; a zone's key can't be changed in the forms (add a zone and remove the old one instead, which starts it from zero). A zone tonight's night still waters or owes water can't be removed until the night ends, in the forms or in YAML. A save is refused only for problems it adds: a setting refused since it was stored (by a newer check) doesn't lock the other forms, and **Save** names whatever is still refused. Only settings that differ from their defaults are stored, so a later release's better default reaches your install. That includes a value you typed that equals today's default: it isn't kept, and follows the default if it changes; **Downgrade:** a release that doesn't know a default fills it in itself. The forms are made from the same list of settings the YAML uses, so the two never disagree ([F-226](../features/planned-inputs.md#f-226-every-setting-has-a-form-field-decided-d-42)).

It is always created in **Off**: it keeps its books but never runs a night until you choose Dry run ([Modes](modes.md)).

To change anything later: **Settings → Devices & services → Sprink-O-Matic → Configure**. The same three steps open, filled in with every setting, including the ones you left at their defaults. Saving reloads the integration in a second; no restart is needed. Two things can't be done there today: an optional input, once set, can't be removed (clearing the field puts it back), and changing a zone's `key` makes a new zone that starts from zero ([F-225](../features/planned-inputs.md#f-225-every-setting-can-be-changed-after-adding-the-integration-decided-d-60)).

**Not in 2026.12.0 yet: what a save stores.** Only the settings that differ from their defaults (the required ones and the site are kept as given), so a default improved in a later release reaches you. The stored settings can look much shorter after a save; the settings in use are the same. The window's old names (`latest_end`, `before_sunrise_min`) are still read; they go too when the window is the default one. A setting name this release doesn't know is never dropped silently: the integration doesn't load, and the log names it. **Configure doesn't open either** until that name is gone, so it can't be fixed from the form: install the release that knows it, or restore a backup from before. An *input* name it doesn't know is never read; a warning in the log names it each time the integration loads, and it goes when the form that holds it is saved.

## Step 1: Settings

The settings step shows one editor. Write the settings in YAML, as in the example below. If something is wrong, the form stays open and shows the reason above the editor, for example `Zone: unknown settings ['aera_m2']` (a misspelt name) or `missing 1 required positional argument: 'area_m2'` (a required value left out).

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
  type: tank        # not in 2026.12.0 yet; leave supply and tank out for an unlimited supply
tank:
  capacity_l: 2000
  reserve_l: 1000
  house_lph: 20
  float_band_l: 500
  fill_lpm: 10
window:
  start: "00:05"
  latest_end: "07:00"
```

Two rules for writing it:

- **Always put times in quotes** (`"00:05"`). Some YAML readers turn an unquoted `21:30` into a number, and the integration then fails to start.
- **Write infinity as the text `"inf"`**, in quotes.

The sections below explain every setting. *Required* means it has no default and must be given.

### `site`: where the garden is

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `latitude` | Your garden's latitude. South is negative. | degrees | required; **Not in 2026.12.0 yet:** Home Assistant's |
| `longitude` | Your garden's longitude. West is negative. | degrees | required; **Not in 2026.12.0 yet:** Home Assistant's |
| `elevation_m` | Height above sea level. Used for the air pressure when you have no pressure sensor. | m | 0; **Not in 2026.12.0 yet:** Home Assistant's |

The site is used to compute how much sunlight reaches the ground each hour ([F-002](../features/watering.md#f-002-soil-water-balance-the-deficit)). **Sunrise for the night window is taken from Home Assistant's own home location** (Settings → System → General), not from these values, so keep the two consistent.

**Not in 2026.12.0 yet:** leave `site` out (or any of its values) and Home Assistant's home location is used. The site form says which values are in use and where each comes from, and warns, once, when a site you enter is more than 10 km from Home Assistant's location. A site left empty follows Home Assistant's location, read again at every reload: if that location changes later, the site follows it without a warning. **Downgrade:** settings saved without a site don't load on 2026.12.0 or earlier; add the site back before going back.

### `tariff`: how your water is billed

Sprink-O-Matic counts money as **what irrigation adds to your water bill**: the bill with irrigation minus the bill the house alone would have had ([F-061](../features/money-and-tank.md#f-061-tariff)). It needs your tariff in this shape:

| Setting | Meaning | Default |
|---|---|---|
| `fixed` | A fixed charge every month, in your bill's currency. | required |
| `flat` | Steps where the whole month costs one amount: a list of `[up to m³, charge]`. Up to the first number of m³, the month costs `fixed` plus the first charge, and so on. Use `[]` if your tariff has none. | required |
| `blocks` | Prices per m³ above the last flat step: a list of `[up to m³, price per m³]`. The last one must be `["inf", price]`. | required |
| `whole_block_from` | Leave empty (`null`) unless your utility bills this way: once the month's total passes this many m³, *every* m³ above it is billed at the price of the block the total reached. Below it, each m³ is billed at its own block's price. | null |

Reading the example: up to 5 m³ the month costs 100 + 50; up to 10 m³, 100 + 100. Above 10 m³: 100 + 100, plus 10 per m³ from 10 to 15, 30 per m³ from 15 to 20, and so on. Because `whole_block_from` is 15, a month of 22 m³ bills the 7 m³ above 15 all at 40, the price of the 20–25 block.

> The last block must end in `"inf"`. This is not checked when you save: a tariff that ends earlier works until a month's total passes its last block, and then the money sensors fail.

The amounts on screen use your Home Assistant currency. The plan's cost in the "Tonight" text is always written with a `$` sign.

### `zones`: the parts of the garden

**Not in 2026.12.0 yet:** the form needs at least one zone. In 2026.12.0, settings with none stop a new install from starting, and an existing one fails each midnight.

A list, one entry per zone. Zones water **one at a time, in the order you list them** ([F-031](../features/passes-and-safety.md#f-031-one-zone-at-a-time-in-order)), so put the one that matters most first.

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `key` | A short, permanent id, used in entity ids. Use lowercase letters, digits and `_` only, and make each one unique. **Not in 2026.12.0 yet:** given by number (`zone_1`, `zone_2`, …) and never shown in the forms; in the YAML step leave it out for a new zone, and a changed key is refused. The entity ids come from the name instead. | | required |
| `name` | The name shown on screen and in messages. Change it freely. **Not in 2026.12.0 yet:** no two zones may share one, or two that give the same entity ids ("Back yard" and "back-yard"), and a new zone's entity ids are made from it. | | required |
| `valve` | The controller's number for this zone. Shown in messages ("zone 2"). | | required |
| `area_m2` | The area the zone waters. Litres ÷ area = mm. **Not in 2026.12.0 yet:** must be above 0: the form refuses 0 or less, and a zone saved with one before waters nothing (in 2026.12.0 the night can't begin, and a run on that zone fails, with an error in the log). | m² | required |
| `kc` | How thirsty the planting is compared with a reference grass: the hour's evaporation is multiplied by it. Higher = thirstier. | | 0.7 |
| `due_mm` | The **due mark**: the zone is watered once its deficit reaches this ([F-004](../features/watering.md#f-004-due-mark)). | mm | 8 |
| `dose_min_mm` | The smallest watering worth giving. Also the amount a day's runs must reach to count as "watered" ([F-005](../features/watering.md#f-005-not-two-nights-running)). | mm | 5 |
| `dose_max_mm` | The largest watering in one night ([F-020](../features/watering.md#f-020-dose)). | mm | 10 |
| `rest_nights` | **Not in 2026.12.0 yet:** this zone's own rest nights after a watering; empty follows `waits.rest_nights` ([F-005](../features/watering.md#f-005-not-two-nights-running)). 2026.12.0 refuses it. | nights | empty |
| `cap_mm` | The deficit never counts drier than this. | mm | 25 |
| `surplus_mm` | The deficit never counts wetter than this much above full; the rest drains away. | mm | 3 |
| `estimate_lpm` | The zone's flow, measured or estimated. **In this release a zone needs this to water.** Above 0: **Not in 2026.12.0 yet:** the form refuses 0 or less, and a zone saved with one before has no flow and never waters (in 2026.12.0, 0 counts as unset, and a negative value makes the plan loop forever: Home Assistant hangs). | L/min | null |
| `meter` | `true` if a water meter measures this zone alone. **Leave `false`**: meters are not used yet, and a zone set to `true` never waters. | | false |
| `soaked_pct`, `dry_pct` | **Not in 2026.12.0 yet:** with soil probes: their reading when the soil is full (a day after a soaking) and when the zone has dried to its due mark. Empty: learned ([Soil probes](#soil-probes)). `soaked_pct` must be above `dry_pct`. 2026.12.0 refuses them. | % | empty |
| `trust` | **Not in 2026.12.0 yet:** this zone's own probe trust; empty follows `probes.trust`. 2026.12.0 refuses it. | % | empty |
| `wet_mark` | With a soil moisture sensor: at or above this reading, the zone is "still wet" and skipped ([F-006](../features/watering.md#f-006-soil-still-wet)). | % | null (off) |
| `share` | The zone's part of the month's money, as a ceiling. Shares are relative: 0.75 and 0.25 give 75 % and 25 %, and so do 3 and 1 ([F-062](../features/money-and-tank.md#f-062-money-shares-between-zones)). **Not in 2026.12.0 yet:** removed, all zones spend from one pool ([F-202](../features/planned-budget.md#f-202-remove-money-shares-one-pool-decided-d-27)); settings that still have it don't load: remove it. | | 0.5 |
| `share_extreme` | The zone's share during a long dry spell. Empty = the same as `share`. **Not in 2026.12.0 yet:** removed with `share`. | | null |
| `weight` | **Not in 2026.12.0 yet:** how much this zone counts when a night is too short for every zone: a zone with weight 2 ends half as dry as one with weight 1 ([How a short night is split](short-nights.md)). Above 0. | | 1 |
| `max_night_l` | **Not in 2026.12.0 yet:** the most this zone may get in one night. Empty: no limit of its own; the night's absolute maximum still applies. | L | empty |
| `watch_extreme` | `true` on the one zone whose deficit decides whether it is a long dry spell ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)). If no zone has it, the first zone decides. | | false |
| `overspray_to` | The `key` of another zone that this zone's sprinklers also wet. **Not in 2026.12.0 yet:** removed (D-60); settings that still have it don't load: remove it. | | null |
| `overspray_pct` | How much of this zone's watering, in percent, lands on that other zone ([F-023](../features/watering.md#f-023-overspray-credit)). **Not in 2026.12.0 yet:** removed with `overspray_to`. | % | 0 |

**Choosing the values**

- `estimate_lpm`: run the zone for a few minutes and read a water meter, or time how long a bucket takes to fill and scale it up. Every litre, millimetre and cost based on it is marked *(estimated)* ([F-022](../features/watering.md#f-022-estimated-flag)).
- `due_mm`, `dose_min_mm`, `dose_max_mm`: the dose follows the deficit, kept between the minimum and the maximum. With the defaults, a zone is watered once it is 8 mm short, with 8 mm. Larger, rarer waterings (a higher due mark and a higher maximum) push water deeper. Smaller, more frequent ones suit shallow roots and sandy soil.
- `key`: **don't change a zone's key once it is in use.** A new key is a new zone to the integration: it starts again at "full", without its history. **Not in 2026.12.0 yet:** a changed key is refused; to start a zone afresh, remove it and add it again.

### `budget`: the money and the climate

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `summer` | The most irrigation may add to one month's bill in summer. | currency | required |
| `winter` | The same for the other months. | currency | required |
| `year` | The most irrigation may add over 12 months, counted from the day you installed. | currency | required |
| `et0_normal` | Your climate's normal daily evaporation for each month, January to December: 12 numbers. Used for an hour with no station data, and to estimate how many waterings the rest of the month needs. | mm/day | required |
| `rain_normal` | Normal rain for each month, January to December: 12 numbers. Only the "Relaxed" budget care uses it. | mm/month | null |
| `margin` | Plan to stay this far under every ceiling (0.15 = plan to 85 %). | fraction | 0.15 |
| `summer_months` | The months that use the `summer` ceiling, as numbers (January = 1). **The default suits the southern hemisphere**; in the north, use for example `[5, 6, 7, 8, 9]`. | | `[11, 12, 1, 2, 3]` |
| `reading_day` | The day of the month your water meter is read: the billing month starts that day. Must be 1–28. A value outside that range is not refused when you save, but setup then fails or the money sensors error. | day | 1 |
| `floor_mm` | When money is tight, waterings are spaced out by raising the due mark, but never above this (or the zone's own due mark, if higher) ([F-064](../features/money-and-tank.md#f-064-spacing-out-when-money-is-tight-care)). | mm | 18 |
| `expected_house_m3` | The water the house uses in a month without irrigation. Irrigation's cost is counted on top of it. | m³ | 10 |
| `notices.weekly_day` | **Not in 2026.12.0 yet:** the weekly reminder's day: when a warning is not dismissed, one notification to the notify action links to the panel ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)). In the Budget form. | mon–sun | mon |
| `notices.weekly_at` | **Not in 2026.12.0 yet:** the weekly reminder's local time. | time | 09:00 |
| `notify_gone` | **Not in 2026.12.0 yet:** say when the month's money is gone: the event `budget_gone` ([Events](events.md), [F-230](../features/planned-budget.md#f-230-notification-when-the-months-budget-is-gone-decided-d-38-d-46-d-60-built-not-released)). | on/off | on |
| `spread` | **Not in 2026.12.0 yet:** how the month's money is made to last ([F-200](../features/planned-budget.md#f-200-nightly-limit-calculated-from-the-budget-decided-in-part-d-28)). `expected`: each night is held to the money left over the watering nights the weather is expected to ask for; `calendar`: over every night left in the month; `pacing`: no nightly limit, waterings are spaced out instead (`floor_mm`). | | `expected` |

**Not in 2026.12.0 yet: `night`, the most one night may use** (in the Budget form)

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `max_l` | The absolute maximum per night, a guard against a wrong setting or a bug. Always set: empty is filled in once with every zone's maximum dose × its area, summed, × 1.2. A repair warns when it is under the zones' minimum doses or more than the window can deliver; a night that reaches it raises an error. | L | filled in once |
| `catch_up_factor` | A night may pass the even night by this factor to catch up… | × | 1.2 |
| `catch_up_max_min` | …or by these minutes, whichever is smaller (in litres at the zones' mean flow). | min | 20 |
| `join_pct` | A zone at least this percent of its due mark dry joins a night another zone waters ([F-203](../features/planned-budget.md#f-203-join-rule-decided-d-33-d-50)). 100 turns joining off. | % | 80 |

**Choosing the values**

- `summer`, `winter`, `year`: start with what you are happy to pay. Watering doesn't stop when money is short: it is spaced out first, then stops for the zone that can't pay a minimum dose ([F-063](../features/money-and-tank.md#f-063-money-pays-a-minimum-dose)).
- `et0_normal`: your national weather service or a climate database may publish monthly reference evapotranspiration (ET0). If you have run the integration for a while, the zone deficits give a feel for it too.
- `expected_house_m3`: one ordinary month's bill, without watering.

### `extreme`: a long dry spell

A long dry spell ("extreme") switches each zone to its `share_extreme` (**not in 2026.12.0 yet:** the shares are removed), and lets the zone marked `watch_extreme: true` water even when rain totals are unknown ([F-066](../features/money-and-tank.md#f-066-extreme-dry-spell)).

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `mm` | The watched zone's deficit that counts as very dry. | mm | 15 |
| `days_in` | Days in a row at or over `mm` before it is a dry spell. | days | 5 |
| `days_out` | Days in a row under `mm` before the dry spell ends. | days | 3 |

The count is updated once a day, just after midnight.

### `tank`: the tank the water comes from

**Not in 2026.12.0 yet: the water supply** ([F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited-decided-d-60)). `supply.type` (the tank form's **Water supply**) is `unlimited` or `tank`; **empty means `unlimited`**:
- **Unlimited** (the default): watering from the mains, or any supply that never runs out. There is no tank count, no wait for the tank and no reserve; the rest of `tank` is not used, and there is no Tank sensor, no **Tank full** button and no tank on the panel. A pass is still bounded by what is owed, the window and the block maximum, and the long wait after each block stays.
- **Tank:** the zones draw from a tank. `capacity_l` is then required (above 0), and the tank needs **at least one way to be counted**, or the forms refuse it (at the inputs step, where both are known, and at **Save**):
  - a **tank level** sensor (an input, [Step 2](#step-2-inputs)), in litres or in % of `capacity_l`;
  - a **tank fill flow** sensor (an input), on what fills it, in L/min;
  - a fixed fill rate, `fill_lpm` below.

  **Not in 2026.12.0 yet, the coverage check:** saving the tank or the window works out an average day of the hottest month (the one with the highest `budget.et0_normal`): what the zones need (crop factor × that normal × area) against what the window, and a tank with a fixed fill rate, can deliver. When it falls short, the form says so once, and why: the window is too short, or the tank fills too slowly. Send it again to keep the settings ([D-61](../DESIGN.md#d-61-the-coverage-warning-a-settings-check-now-the-nightly-warning-with-f-228)).

  The level sensor counts first, then the fill flow sensor, then the fixed rate; when the better one is stale or not trusted, the next one carries on from the last good figure, and the Tank sensor says so (attribute `calculated`). The Tank sensor's attribute `source` says which one counts now (`level`, `flow`, `rate`, or `none` with only the button), and `fill_lpm` and `fill_from` the fill rate in use and where it comes from.

In 2026.12.0 there is always a tank, and Sprink-O-Matic has no tank level sensor. It **reckons** the tank: full when you say so, minus every booked run, plus an assumed refill ([F-070](../features/money-and-tank.md#f-070-reckoned-tank), [F-071](../features/money-and-tank.md#f-071-assumed-float-refill)). A pass never takes the tank below its reserve ([F-034](../features/passes-and-safety.md#f-034-tank-reserve)).

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `capacity_l` | How much the tank holds. **Not in 2026.12.0 yet:** required with a tank only. | L | required |
| `reserve_l` | Kept for the house: watering never uses it. Only applies when `house_on_tank` is true. | L | 0 |
| `house_on_tank` | `true` if the house also draws from this tank. | | true |
| `house_lph` | The house's assumed use per hour, counted since the tank was last full (**not in 2026.12.0 yet:** or since the level sensor's last report). | L/h | 0 |
| `float_band_l` | How far the level must drop before the tank's float opens and refilling starts. | L | null |
| `fill_lpm` | How fast the tank refills once the float opens. **Not in 2026.12.0 yet:** the fixed fill rate, used when no level or fill flow sensor counts. | L/min | null |
| `refill_lpm`, `refill_min_minutes` | For water meters; **not in 2026.12.0 yet:** also for the tank fill flow sensor: a refill starts once it reads `refill_lpm` or more for `refill_min_minutes` minutes in a row, and ends at the first minute under it. **In 2026.12.0 they have no effect.** | L/min, min | 12, 5 |
| `pump_max_lpm`, `flow_samples` | For water meters. **They have no effect in this release.** | | 80, 7 |

**Choosing the values**

- **With a float valve:** set both `float_band_l` and `fill_lpm`. A new install then starts with the tank full, and the refill is assumed from then on.
- **Without them,** the tank only becomes full when you press the **Tank full** button, and it never refills by itself. Until you press it, the tank counts as empty, and a night only waits ("tank refilling"). Press it after every refill.
- **Not in 2026.12.0 yet, a tank level sensor:** each new report sets the count; the runs booked between reports still come off. Silent for 6 hours (or unavailable), it is stale. If zones ran 10 minutes and the level didn't move, it is not trusted for the rest of that night. A new install with one starts at its first report; the **Tank full** button is then only a fallback.
- **Not in 2026.12.0 yet, a tank fill flow sensor:** at or over `refill_lpm` the tank is filling, the night waits for a whole block, and the litres it reads are added. When a refill that was flowing stops, with the sensor still available, the tank is full. Unavailable (a mains cut can do that) or silent for 6 hours, it says nothing: the fixed rate carries on, if set. A new install with one starts with the tank full, as the flow says nothing until the next refill.
- **A dry run's own tank** (F-072) is calculated only, from the fixed rate: a reading of the real tank would undo what it drew on paper. So is tonight's plan.
- **No tank at all** (watering straight from the mains): in 2026.12.0 the integration has no "no tank" setting. A very large `capacity_l` with `house_on_tank: false`, a small `float_band_l` and a large `fill_lpm` makes the tank never hold watering back. This is a reading of the code, not a tested setup. Don't leave `capacity_l` empty (`null`): the integration then fails once the tank is counted full. **Not in 2026.12.0 yet:** leave `supply` out (unlimited).
- **Not in 2026.12.0 yet, changing a tank to unlimited:** the Tank sensor and the **Tank full** button are no longer provided; Home Assistant lists them as such, and you can remove them from its entity settings.

### `waits`: when the night waits

| Setting | Meaning | Unit | Default |
|---|---|---|---|
| `wind_mean_kmh` | Wait while the 10-minute mean wind is above this ([F-035](../features/passes-and-safety.md#f-035-wind)). | km/h | 12 |
| `gust_kmh` | Wait while the gust is above this. | km/h | 25 |
| `pause_hold_min` | After the last "pause while on" entity turns off, wait this long more ([F-037](../features/passes-and-safety.md#f-037-pause-while-in-use)). | min | 10 |
| `forecast_skip_mm` | A zone waits for forecast rain of at least this much in the next 48 hours (and at least half its deficit) ([F-007](../features/watering.md#f-007-rain-forecast-hold)). | mm | 2 |
| `forecast_max_holds` | …but waits at most this many nights in a row. | nights | 2 |
| `rest_nights` | **Not in 2026.12.0 yet:** after a night that gave a zone at least its smallest dose, the zone rests this many nights. 0 = off: a zone due every night waters every night. Each zone may set its own `rest_nights`; empty follows this one ([F-005](../features/watering.md#f-005-not-two-nights-running)). 2026.12.0 refuses it. | nights | 1 |
| `rain_min_mmh` | **Not in 2026.12.0 yet:** the "raining now" flag makes the night wait only when rain is also measured at this rate or more: the rain rate's reading, or, without one that can be read, the daily total's rise as a rate: the largest over the last 15, 30 and 60 minutes, each over the minutes its readings cover, so rain that has just started isn't diluted by the dry minutes before it. A rise is counted from the highest reading so far, so a reading that dips and comes back adds nothing. Once measured, rain stays measured for 15 minutes, so a gauge that reports seldom near the minimum doesn't make the night start and stop every few minutes. One gauge step in the last hour counts as rain: with the default 0.2 mm/h, a single 0.2 mm tip while the flag is on makes the night wait about 75 minutes (the hour, plus the 15-minute hold). Taking the largest of the three windows errs toward waiting, for a coarse gauge or one that reports seldom. A gauge measures nothing between its steps: a 0.2 mm tipping bucket in rain of 0.4 mm/h tips first after 30 minutes, and until then the flag is ignored and the night may water. The daily total is read every minute, all day, so the hour is known when the window opens; after a restart of Home Assistant it needs 15 minutes of readings, and until then the flag counts alone (a settings save keeps them). A flag on with less measured is taken as the sprinklers' spray and ignored. With no rain gauge that can be read, the flag counts alone, as before. With no flag set there is no rain wait, as before ([F-036](../features/passes-and-safety.md#f-036-raining-now)). 2026.12.0 refuses it. | mm/h | 0.2 |
| `block_max_min` | **Not in 2026.12.0 yet:** the most watering minutes in one block, the zones that run one after another before the long wait; the gaps between zones don't count ([Blocks of watering](blocks.md)). In 2026.12.0 there is no such setting, and 2026.12.0 refuses it. Between `run_min` (at least 1) and 120. Empty it to go back to the default. Keep your controller's own limit at least a minute above it ([F-030](../features/passes-and-safety.md#f-030-passes), [Your controller's limits](controller.md)). An install updated from an earlier version gets its controller's limit less a minute. | min | 15 |
| `zone_gap_s` | **Not in 2026.12.0 yet:** inside a block, the wait between one valve closing and the next opening, in seconds. Many pumps keep running a few seconds after a valve closes: a shorter gap keeps the pump running through the change, a longer one lets it stop. At least your controller's own delay between zones, if it has one. Between 0 and 600. 2026.12.0 refuses it. | s | 30 |
| `run_min` | The shortest pass worth running. A remainder shorter than this is dropped, rather than starting the pump for it ([F-032](../features/passes-and-safety.md#f-032-no-tiny-leftovers)). Passes are whole minutes, so below 1 it works as 1 (**Not in 2026.12.0 yet:** in 2026.12.0, keep it at 1 or more: below 1, working out the passes can loop forever and hang Home Assistant). | min | 3 |
| `soak_min` | The pause after every pass, so the water soaks in. **Not in 2026.12.0 yet:** after every block. Between 0 and 120. | min | 30 |
| `soak_factor` | Or a pause this many times the pass's length, if longer (**Not in 2026.12.0 yet:** the block's watering minutes). Between 0 and 10; 0 = off ([F-033](../features/passes-and-safety.md#f-033-soak-after-every-pass)). | × | 0 |

If the wind or gust reading is unknown (the entity is unavailable), the night counts it as windy and waits.

The pause after a pass is the larger of `soak_min` and `soak_factor` × the pass's minutes. A factor close to "zone flow ÷ tank refill rate" (for example 40 ÷ 10 = 4) makes the pause about as long as the tank needs to refill what the pass drew.

### `window`: when the night may water

| Setting | Meaning | Default |
|---|---|---|
| `start` | When the night begins: the zones are decided and the first pass may start ([F-001](../features/watering.md#f-001-night-window)). **Not in 2026.12.0 yet:** on the day clocks go forward, a start the clock skips moves forward by the change (00:05 on a 00:00 → 01:00 day opens at 01:05); on the day they go back, a start in the repeated hour opens the night once. In 2026.12.0, the first skips that night, and the second can water the zones twice. | `"00:05"` |
| `latest_end` | The night stops by this time at the latest. | `"07:00"` |
| `before_sunrise_min` | …or this many minutes before sunrise, whichever is earlier. | 15 |

A pass must end 2 minutes before the window does; a pass that would run later is shortened.

> **The window must start and end on the same calendar day,** with `start` before `latest_end`. A window that crosses midnight (say 22:00 to 06:00) is not supported: it is accepted when you save, but it never waters, and each night ends at once with "the window closed with water still owed". Keep `start` after midnight.

**Not in 2026.12.0 yet:** the window of your choice ([F-220](../features/planned-night.md#f-220-the-irrigation-window-of-my-choice-decided-d-25-d-40)). Each edge is a clock time **or** a sunrise or sunset, plus an offset in minutes, with a clock limit:

```yaml
window:
  start: {sun: sunset, offset_min: 120, earliest: "21:00"}   # or start: "22:00"
  end: {sun: sunrise, offset_min: -30, latest: "07:00"}
```

| Setting | Meaning | Default |
|---|---|---|
| `start.at` / `start.sun` | A clock time, or `sunrise` / `sunset`: exactly one. `start: "22:00"` is short for `start: {at: "22:00"}`. | `at: "00:05"` |
| `start.offset_min` | Minutes after the time or the event; negative is before. −720 to 720. | 0 |
| `start.earliest` | A start earlier than this waits for it. | none |
| `end.at` / `end.sun` | As for the start. | `sun: sunrise` |
| `end.offset_min` | As for the start. | −15 |
| `end.latest` | An end later than this ends here instead. | `"07:00"` |

- A night is named by the date its start event falls on, and it ends at the first end event *after* the start event: `sunset + 120 → sunrise − 30` waters across midnight into the next morning. The defaults are the window of 2026.12.0.
- The end never runs into the next night's start. A night whose end comes before its start is empty: it stops at once with "the window is empty tonight". With no sunrise or sunset that day (far north or south), an edge uses its limit alone; without one, the night stops with "no sunrise or sunset today" and the alert says so.
- The night begins at its window's start, as 2026.12.0's 00:05 does. A start missed while Home Assistant was down is begun late, at the next minute, while the window is still open.
- A run belongs to the date it **started** on: the money, its billing month and the simulator's rows count it there, so a pass from 23:55 to 00:09 on the month's last day is billed to that month. "Watered last night" and the day's dose count by **watering night** (the night whose start is the latest at or before the run).
- The form also says on how many nights the window is longer than 16 hours (for example a start equal to the end, which gives a whole day).
- The form checks the window over the coming year at your location: it refuses a window empty every night or one that runs into the next night, and otherwise says on how many nights it is empty or shorter than a pass. Settings of 2026.12.0 (`latest_end`, `before_sunrise_min`) are read as the same window.

### `probes`: soil probes

**Not in 2026.12.0 yet.** In Configure, *Soil probes*; also the *Probe trust* number, shown once a zone has probes.

| Setting | Meaning | Default |
|---|---|---|
| `trust` | How much the soil probes count: dryness used = trust × the probes + the rest × the built-in balance. 0 % only shows them; 100 % uses them alone while they are usable. A zone may set its own. | 80 % |

See [Soil probes](#soil-probes) below.

### `supply_meter`

`null` (leave it empty). A meter for all zones (`"mains"` or `"pump"`) is not used yet in this release, and setting one leaves every zone with no flow ([F-021](../features/watering.md#f-021-flow-sources)).

## Step 2: Inputs

The entities it reads. **Nothing here is ever switched or written.** **Not in 2026.12.0 yet:** each field's help text in the form says whether it is required and what happens without it.

**Not in 2026.12.0 yet:** some measurements are read as they are now, every minute: wind, gust and soil moisture. Those have an **age limit** (in 2026.12.0, none has): one that has not reported for longer counts as unavailable, the same as when Home Assistant shows it unavailable, and the same fallback applies. On/off entities and settings have none: they report only when they change, so silence means unchanged. Hourly figures come from the recorder's statistics, where a missing hour is already a gap, so they have none either.

**Not in 2026.12.0 yet:** **a wind or gust sensor that reports only when its value changes** (some template sensors, or a device with a change-only or throttle filter) can look silent on a calm night, when the value stays the same; after 15 minutes it counts as unavailable and the night waits for wind. Look at the sensor's history on a calm night: if it is flat with no new reports, make it report periodically (for example a heartbeat or a time-based update on the device), or feed the input from a sensor that does.

| Field | Entity type | Needed | What it does |
|---|---|---|---|
| Temperature | sensor | Yes | Hourly balance. |
| Humidity | sensor | Yes | Hourly balance. |
| Wind speed | sensor | Yes | Hourly balance, and the wind wait (10-minute mean). **Not in 2026.12.0 yet:** age limit 15 minutes: silent longer, it counts as windy and the night waits. |
| Wind gust | sensor | Yes | The wind wait. **Not in 2026.12.0 yet:** age limit 15 minutes, as wind speed. |
| Solar radiation | sensor | Yes | Hourly balance. An hour without a solar figure counts as dark. **Not in 2026.12.0 yet:** it uses the month's normal, like a missing temperature, and counts as a filled hour. |
| Pressure | sensor | No | Hourly balance. Without it, worked out from `site.elevation_m`. |
| Rain today (daily total) | sensor | One of the two rain fields, in practice. **Not in 2026.12.0 yet:** a rain field or the weather forecast is required, and the form refuses neither. | The hour's rain is the hour's increase. **Not in 2026.12.0 yet:** for the raining-now check it is also read live, with an age limit of 15 minutes: silent longer, the rain measured is not known and the flag counts alone. So the total must report at least every 15 minutes, also when it doesn't change: one that reports only when it changes (an MQTT sensor sending on change, a `utility_meter`) is silent all through a dry day, and a raining-now flag set off by spray is then never ignored. The trace says when this happens. |
| Rain rate | sensor | | Used when there is no daily total: the hour's mean mm/h is the hour's rain. |
| Raining now | binary_sensor | No | The night waits while it is on ([F-036](../features/passes-and-safety.md#f-036-raining-now)). Unknown is not a wait. **Not in 2026.12.0 yet:** with a rain rate or daily total set, it counts only while rain is measured at `rain_min_mmh` or more ([`waits`](#waits-when-the-night-waits)); without it, rain measured at that rate is enough by itself. If your gauge is in a sprinkler's spray, set a raining flag or move it. |
| Weather forecast | weather | No. **Not in 2026.12.0 yet:** yes, when there is no rain field. | Rain in the next 48 hours, from the hourly forecast, each hour weighted by its chance of rain. **Not in 2026.12.0 yet:** with no rain field, also the rain that fell: see [Rain from the forecast](#rain-from-the-forecast). |
| Controller online | binary_sensor | No | **Not in 2026.12.0 yet:** off, unknown or unavailable: the night waits up to 15 minutes, once a night, then stops with an alert ([F-050](../features/passes-and-safety.md#f-050-controller-trouble-stops-the-night)). In 2026.12.0, off for 5 minutes stops the night, and unknown or unavailable counts as online. |
| A valve didn't close | binary_sensor | No | On stops the night. **Not in 2026.12.0 yet:** unknown or unavailable waits as for a controller that can't be reached (in 2026.12.0 it counts as off). |
| Daily limits reached | binary_sensor, several | No | Any one on stops the night. **Not in 2026.12.0 yet:** any one unknown or unavailable waits as for a controller that can't be reached (in 2026.12.0 it counts as off). |
| Controller's run limit (minutes) | number | No | **Not in 2026.12.0 yet:** information only. In 2026.12.0 it is needed: without it the night waits all night, and each pass is at most the limit less a minute. Here: the longest single run the controller allows. When it isn't at least a minute above `waits.block_max_min`, an alert warns that the controller may cut a pass short. See [Your controller's limits](controller.md). |
| Tank level | sensor | No | **Not in 2026.12.0 yet:** only with a tank. The water in it, in litres (or another volume) or in % of `tank.capacity_l`; each report sets the tank's count. Age limit 6 hours; not trusted for the rest of the night once zones ran 10 minutes and it didn't move. Without it, the fill flow sensor counts, else the fixed fill rate ([`tank`](#tank-the-tank-the-water-comes-from)). |
| Tank fill flow | sensor | No | **Not in 2026.12.0 yet:** only with a tank. The flow filling it, in L/min (or another flow): a refill and its litres, and full when a refill stops. Age limit 6 hours. Without it, the fixed fill rate counts. |
| Pause while any is on | light, switch, binary_sensor, input_boolean; several | No | The night waits while any is on, and a running pass is cut. After the last one turns off it waits `pause_hold_min` more ([F-037](../features/passes-and-safety.md#f-037-pause-while-in-use)). |
| Wait while any is on | the same types; several | No | The night waits while any is on, without cutting a pass ([F-038](../features/passes-and-safety.md#f-038-wait-while-in-use)). |
| Safety message: notify action | text | No | **Not in 2026.12.0 yet:** a notify action, for example `notify.notify`, that gets the plain-text safety message in Live; the form refuses an action Home Assistant doesn't have. Empty: nothing is sent ([Events](events.md#the-safety-message)). Not an entity: nothing is read from it. |
| Safety message: data | object | No | **Not in 2026.12.0 yet:** data added to the safety message's call, for example `title: Sprinklers`. Must be a mapping. |

### Rain from the forecast

**Not in 2026.12.0 yet:** without a rain sensor, the integration takes each hour's rain from the weather entity's hourly forecast:

- Once an hour it asks the entity for its forecast and keeps the figure for this hour and the next, as given (not weighted by the chance of rain). When the hour is over, that figure is the hour's rain in the balance.
- Home Assistant keeps no history of forecasts, so the integration keeps its own. **Hours before it began aren't counted** as rain, and the first day's trace says the record is short. A new install starts as if those 30 days had been dry.
- An hour whose forecast couldn't be read, and that the hour before didn't cover, is a rain gap, as for a gauge ([No rain data](troubleshooting.md#no-rain-data)). The record begins at the first try, read or not, so a forecast that never answers shows as gaps, not as a dry garden.
- **The weather entity must offer an hourly forecast:** the form refuses one that only gives a daily forecast. One that hasn't loaded yet is let through.
- The forecast's rain is in the weather entity's unit (`precipitation_unit`: mm, cm or in) and is converted to mm.
- A forecast is a model's estimate for the area, not a measurement in your garden: it misses local showers and counts some that never fell. **A rain gauge is better.** A gauge, when one is set, is always used instead.
- The deficit sensors' `rain_source` attribute and the trace's `weather` step say which source is in use.


"Pause while any is on" suits things that need the water pressure or the tank, such as a house pump or a washing machine. "Wait while any is on" suits things that only make watering a bad idea for now, such as a garden light that means people are outside.

### Soil probes

**Not in 2026.12.0 yet** ([F-221](../features/planned-inputs.md#f-221-dryness-from-soil-probes-decided-in-part-d-26-d-41-d-50-d-60)). Any sensor that reports soil moisture in % can be a probe; a zone may have several.

- **Two reference points turn a reading into mm.** Soaked (`soaked_pct`) is 0 mm of dryness; dry (`dry_pct`) is the zone's `due_mm`. Readings in between are on a straight line; wetter than soaked counts as 0, drier than dry goes on up to `cap_mm`.
- **The points are learned, or typed.** Soaked: the reading 12 hours after a soaking (more than 20 mm of rain in a day, or a real watering that leaves the balance full), with no rain or watering since; the median of the last 5 soakings. Dry: the reading once the balance has dried by `due_mm` since that soaking, with nothing wet in between. A dry-run watering never teaches a point. Typed points (the zone's `soaked_pct` and `dry_pct`) win, for all of the zone's probes. Each learned point is logged.
- **Until a probe has both points it is "learning"**: shown, not counted. A fresh install therefore counts nothing from a probe until a soaking and the dry days after it.
- **Which readings count:** in % (or from a moisture sensor), between 0 and 100, available now, reported in the last 3 hours, not on a low battery (a battery binary sensor on the probe's own device, when it has one), not stuck (exactly 0 or 100, or unchanged for a day while the balance moved more than 3 mm) and not a jump of more than 10 points with no rain or watering. The value is the median of the probe's last hour of readings. Several probes: the median of those that count (two: their mean).
- **A probe can make a zone water when the balance says it isn't due:** a probe that reads dry raises the dryness used. Each night is still at most the zone's dose, and in Live its money share limits how often; a dry run bills nothing, so on paper nothing limits it. A probe stuck dry is flagged only when it is more than 8 mm from the balance for 3 days, and that stops nothing. Start at a low trust and watch.
- **The dry-spell count reads the dryness used too:** a dry probe on the watched zone can switch the extreme mode on, which changes the zones' money shares.
- **Taking a zone's probes off** brings back the balance alone at once; the probe's learned points are forgotten.
- **The balance runs on its own** and is never corrected: the blend is made each time the dryness is read, for the plan, at the window's start and for the deficit sensor. Everything that reads the dryness reads the blend: the due mark, the dose, the long-dry-spell count.
- **At 0 % (observe only)** nothing changes: the probes show beside the balance, on the deficit sensor and in the trace's `dryness` step.
- **Alerts:** no usable probe for a day in a zone that has them, and probes and balance more than 8 mm apart for 3 days. Neither stops anything.
- **The simulator** replays the balance alone: it has no probe readings.
- `wet_mark` (the soil sensor's "still wet" check) is separate and unchanged.

## Step 3: Zones

One page per zone, in the order of your settings.

| Field | Entity type | Needed | What it does |
|---|---|---|---|
| Valve | switch | Yes | On while the zone's valve is open. Every run is booked when it turns off, whoever opened it ([F-024](../features/watering.md#f-024-every-real-run-counts)). A valve that is on makes the night wait ([F-039](../features/passes-and-safety.md#f-039-someone-else-is-watering)). |
| Last run (minutes) | sensor | No | The controller's own count of the last run's minutes. Used for the booking when it is within 2 minutes of Sprink-O-Matic's own count. |
| Soil moisture | sensor | No | Compared with the zone's `wet_mark`. **Not in 2026.12.0 yet:** age limit 3 hours: silent longer, the soil check passes. |
| Run time | number | No | **Not in 2026.12.0 yet:** for Live: the controller's own run time for this zone, in minutes. Before each pass it is set to the pass's minutes rounded up, then the valve is switched on, so the controller's timer closes it. Without it, the night switches the valve off at the pass's end ([In Live](controller.md#in-live)). Never written outside Live. |
| Soil probes | sensor, several | No | **Not in 2026.12.0 yet:** soil moisture probes (%) whose dryness is blended with the built-in balance by the probe trust ([Soil probes](#soil-probes)). Without them, or when none is usable, the balance alone. |

Removing a zone from the settings removes its entities from this list too. **Not in 2026.12.0 yet:** if a zone disappears from the settings anyway (renamed, or settings restored from a backup) while a night needs it, the night goes on without it: the zone's part of tonight, its dryness, memory, pause and skip and its learned flow are dropped, and a pass of it under way isn't booked; what was booked (runs, money, past nights) stays. The trace says so (`zone_removed`). A zone given the key of one removed by an earlier save starts from zero.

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
2. Press **Tank full** if you don't assume a float refill.
3. Read the **Tonight** sensor: it shows the plan for the next night, or why nothing would water ([Plans, summaries and messages](messages.md)).
4. When the plan looks sensible, switch **Mode** to **Dry run** before the window starts, and read the logbook and the **Last night** sensor in the morning.
