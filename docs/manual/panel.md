# The panel

Sprink-O-Matic adds its own page to Home Assistant's sidebar: **Irrigation** ("Riego" in Spanish), with a sprinkler icon. It shows what is happening tonight and lets you do the few everyday things, in Home Assistant's own look, light or dark, on a phone or a computer. It is the simple view of [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views), and for administrators the settings and the debug view.

Everything it says comes from the integration, in your user's language (English or Spanish): the same sentences as the sensors and the logbook. Numbers, money, dates and times are written as your profile in Home Assistant says (number format, time format, first day of the week), money in your Home Assistant's currency. Money has as many decimals as Home Assistant shows, or as you set in **Settings → Home page** ([`home.decimals`](setup.md#home-the-figures-on-the-panels-home), since 2026.12.10; before, it has none).

## The tabs

Up to 2026.12.5 the first page had a button to each of the other pages, and the mode was changed with the button at the top right.

- **Home:** tonight and the zones, below. Force irrigate and the dismissed warnings open from it.
- **Last night.**
- **Costs:** this month's money and water (up to 2026.12.6 the tab is **Money**, without the water).
- **Tank:** only with a tank as the water supply ([F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited)).
- **Settings,** for administrators: the mode, every setting, and the debug view.

On a phone the tabs are at the bottom, as in Home Assistant's settings; on a wider screen, at the top. **The mode** (Off, Dry run or Live) is in **Settings**, in the first card, for an administrator to see and change. The other pages say what it means for the night: Home, "Dry run" or "Off" in its first card, always (in Live, just the plan); the force pages, what forcing would do.

## Home

The banner, the figures, the colours, the timeline and the last days came with 2026.12.7 ([D-73](../DESIGN.md#d-73-home-at-a-glance-one-meaning-for-each-colour-a-banner-each-zones-last-days)). Up to 2026.12.6 Home starts with the alert, tonight's card has its limits and the tank's litres in it, and each zone's importance, flow and last watering are in view.

- **How it is,** always the first card, in one colour with its words:
  - **green, "All in order":** and what happens tonight: which zones water and from when, or that none needs it;
  - **amber:** something waits (the wind, the rain, another watering, rain on its way), a warning is up, an entity you chose can't be read, or the last night ran out of time with water still owed;
  - **red:** a problem, or it won't water tonight though it should, and why: the wind or the controller can't be read, tonight's plan couldn't be made, the plan is held at the absolute maximum, or something stopped the last night, until the next one starts. The alert is here, the same one as the alert sensor, the first by priority: a valve left open, a night stopped, a run the controller closed early, the absolute maximum reached, and the rest;
  - **grey:** something you did yourself: a zone paused or skipped, the last night cut. Also "Dry run" and "Off", where no valve opens: it still says what tonight would be, and in a dry run what is missing. An alert is red in these modes too.

  It is green only when none of these holds. For the first five minutes after Home Assistant starts, what can't be read yet is amber, not red. An input that only improves the figures stops being told if you **Ignore** its repair.
- **The figures:** what limits tonight (the most it may use, and what set that) and the water planned for tonight, or, while a night runs, what it has given so far (its title says which; up to 2026.12.8 it is "Water for tonight" in both). Choose others, up to four, in **Settings**, **Home page** ([`home`](setup.md#home-the-figures-on-the-panels-home)): the zones that water, the tank, the month's cost, the month's water. Since 2026.12.10, two more, there unless you choose others:
  - **Last rain:** how much fell and when it ended, or, while it rains, how much so far. It comes from the rain the integration already uses: your gauge, or the forecast, and then it says so. Rain with less than 6 hours between is one rain, and less than 1 mm isn't told. Right after the update it has only the day, until it rains again.
  - **Last watering:** the litres, when it began, and whether it was a regular night, a forced watering or someone else's. A dry run's night doesn't count, as no valve opened. One of ours more than 30 nights ago can show without saying which of the two it was.
- **Warnings:** the warnings not dismissed (a night that failed, the absolute maximum's, a long dry spell, the money gone, the settings' coverage, a zone left drier on short nights, a meter's warnings), the same as Home Assistant's repairs. An administrator can **Dismiss** each: for good, but the settings' coverage can come back, and so does the tank's sensor at its next failure ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)); see [Repairs](messages.md#repairs). One that a setting settles has a button to its page too, such as **Tank settings** or **Zone settings**.
- **Tonight:** a line for the window, one for each zone (its minutes and litres, or why it doesn't water), and the cost. **See the night** opens a timeline: the window as a bar and, under it, when each zone waters. While a night runs it shows the waterings done, the one that runs and the time it is. It can't show the ones still to come: they are decided pass by pass, with the wind, the rain and the tank. **Cut** ends a night under way. If the night reached the absolute maximum, or the plan is held there, that is said in red: check the settings (not in Off). The night's limits in full are on the force pages and, by Budget care, on **Costs**.
- **The zones:** each zone's water deficit, what its soil lacks, as a bar that is full when the zone needs water. With more water than it needs, after rain, it says how much it has to spare (up to 2026.12.9 it is a negative deficit). Under it, when the zone was last watered, with how many litres and mm, and whose watering it was (up to 2026.12.9 it is under **More about**, with its minutes). Its colour says how the zone is, with the words beside it:

  | Colour | The zone |
  |---|---|
  | Green | Is fine and doesn't water tonight, is watering, or has had all of tonight's water |
  | Amber | Waters tonight, or waits, and for what |
  | Red | Won't water though it may need it (no rain data, no wind data, no flow known, no money, the controller can't be reached), or its valve is still on |
  | Grey | Paused, skipped, or the mode is Off. Pressed while a night runs, a pause or a skip counts from the next one, and the zone says so |

  Under the bar, **the last 7 days**, a mark for each: watered (a drop; an empty drop in a dry run), rained (1 mm or more), waited, a problem, paused, nothing needed (a line), or no record (an empty circle: before the install, or a day no night ran). A watering that was cut short has its drop in amber, red or grey, by what cut it. Tap a day to read it, rest the pointer on it, or reach it with the keyboard (since 2026.12.8; up to 2026.12.7 only the browser's own hint, under the pointer and after a while): how many litres (or minutes, when the litres aren't known), who gave them, what it waited for, what stopped it. A day is the one its night began on. **More about** the zone has its importance, its flow, measured or estimated, and its soil probes, if it has any: what each says, its soaked and dry readings, whether it counts in full or in part, what it waits for until then, and how that is worked out (not in 2026.12.11 yet; also in a few words while **More about** is closed). **Skip tonight** and **Pause** are in view under the days.
- **See more: the deficit in a chart** (up to 2026.12.8 "See more: the last 7 days") opens one chart of every zone's deficit over the same days, as a share of the deficit at which it waters: at 100% it needs water. The dots are the waterings. A line goes under 0% while the soil has water to spare, after rain or a watering (up to 2026.12.7 the chart starts at 0% and cuts it there). The chart always goes from -100% to 200% (since 2026.12.9): a line past that stays at the edge with a mark, "more than 200%", and a press there gives the real figure. It comes from Home Assistant's own history of the deficit sensors, so on a new install it fills in hour by hour, and a sensor you disabled isn't in it. Below it, the last short night: tap it to see how it was shared by zone importance, each zone's litres and how dry it was left (see [Short nights](short-nights.md)).
- **Force irrigate:** what forcing would give and cost now, and tonight; **Force…** opens the four ways. (Up to 2026.12.5, only the button.)
- **Dismissed warnings,** for an administrator, when any are: a page with each, when it was dismissed, its latest figures, whether it holds now, and **Restore**. The settings' coverage leaves the list by itself at 100%, or when it falls 10 points or more below what it was when dismissed (then it warns again).

## Last night, Costs, Tank

**Last night** says of each zone what the night gave it, and of one that didn't water, why, in the past (up to 2026.12.7 what it was going to give, as on the evening before).

**Costs** has the billing month's money against the budget, with a line under the amount on what makes it an estimate, when it is one: the house's use you set in the budget (there is no supply meter), the zones' flow times their minutes, or both (up to 2026.12.7 one line at the card's end, without the reason); and, under it, its water (the water since 2026.12.7, [D-72](../DESIGN.md#d-72-the-tab-costs-the-months-water-beside-its-money)). How many decimals its sums have is set in Settings → Home page ([`home.decimals`](setup.md#home-the-figures-on-the-panels-home), since 2026.12.10):

- **This month's litres,** in all and for each zone: what Sprink-O-Matic gave, forced waterings included. These are the litres that the cost is for: what the [water meter](setup.md#water-meters) counted or, when none counted the run, the zone's flow times its minutes. **About** marks the ones worked out from a flow that no meter has taught: a flow learned from a meter, or from the tank's refills, has no mark. A zone removed since is there as "*Zone* (removed)" (up to 2026.12.9, or when it was removed with one of those, by its key).
- **The last night's litres,** the same figure as on **Last night**. With a meter it can differ a little from what the night adds to the month: that page goes by the flow and the minutes.
- **What isn't in those litres** is said when there is any: what someone else watered, which isn't in the cost either, and a dry run's nights, when no valve opened. The last night's own figure says when it was a dry run.
- **Free water:** when no step of your tariff has a price, the page has the water alone and says why. The money, Budget care and how the money lasts aren't there: nothing on them would change anything. They stay while the last 12 months have a cost.

Costs also has **Budget care**: what it is now and what that does, tonight's limit, and **Change**, which opens the five levels, each explained for your settings. Nothing changes until **Save**, and only No limit asks again ([Modes](modes.md#budget-care)). It also shows how the money is made to last (`budget.spread`) and whether this month's "money is gone" notice went, once or twice, and when the first did. With the water it says how much of the zones' need this month's budget covers, and what cuts it most ([Budget and need](budget-need.md)). When someone else watered too, Last night gives the total, ours and theirs, and Costs their litres.

## Each page has its own address

You can bookmark a page, link to it from a dashboard, or reload it:

| Page | Address |
|---|---|
| Home | `/sprink-o-matic` |
| Force irrigate, and one choice | `/sprink-o-matic/force`, `/sprink-o-matic/force/force_now` (or `force_tonight`, `force_full_now`, `force_full_tonight`) |
| Last night, Costs, Tank | `/sprink-o-matic/last_night`, `/sprink-o-matic/costs` (up to 2026.12.6 `/sprink-o-matic/money`, which still opens it), `/sprink-o-matic/tank` |
| Dismissed warnings, Debug (administrators) | `/sprink-o-matic/dismissed`, `/sprink-o-matic/debug` |
| Settings, and one page of them (administrators) | `/sprink-o-matic/settings`, `/sprink-o-matic/settings/tank`; `?show=` and a setting's key scrolls to it and marks it: `/sprink-o-matic/settings/tank?show=entities.tank_level` |
| Simulator (administrators; since 2026.12.9) | `/sprink-o-matic/simulator` |
| A zone's settings, and a new zone's (administrators) | `/sprink-o-matic/settings/zones/lawn`, by its key; `/sprink-o-matic/settings/zones/new-zone` |

**Back** (the browser's, or your phone's back gesture) goes from any tab to Home, however many you looked at, and from Home out of the panel. On a page under a tab it does what the arrow at the top does, one page up: from a force choice to the force page, from a page of settings to their list, from a zone's to the zones. With a question or a list of choices open, Back closes that first, without answering. Up to 2026.12.4, Back left the panel from any of its pages.

## What asks first

**Skip tonight** and **Pause** (and what undoes them), and a warning's **Dismiss** and **Restore**, act at once. Every other press asks first, with what it will do: Cut, Tank full, a change of mode, budget care to No limit, cancelling a forced watering. The other button is **Cancel**, or **Go back** where Cancel could be read as cancelling the watering (since 2026.12.9). Any other budget care changes on **Save**, with no question (up to 2026.12.5 every one asked) ([D-57](../DESIGN.md#d-57-the-panels-pages-a-short-home-what-asks-first-one-force-page)).

## Force irrigate

**Force…** shows tonight as it stands (the plan, how dry each zone is, what limits the night, the tank) and, under it, the four ways to force, each with what it would water and cost. Up to 2026.12.5 the page had only the four ways. Tap one for its own page: what each zone would get, the total, the cost and how much of it is past the month's budget, and when it starts. That page is its question: its button waters (or sets tonight's watering). Force full's page also takes an amount of your own, in mm: the figures are worked out again for it once you stop typing. See [Force irrigate](force.md).

A forced watering set for tonight shows on Home, and on the force page with **Cancel the watering** (up to 2026.12.8 "Take it back").

## Who may do what

Every user of your Home Assistant may open the panel. A read-only user sees everything, with each button greyed and the reason beside it; budget care has only the reason, and no **Change**. Changing the mode needs an administrator; everything else is for every user who isn't read-only ([D-47](../DESIGN.md#d-47-who-may-act-the-top-up-and-the-mode-for-administrators-the-rest-for-everyone), [D-56](../DESIGN.md#d-56-force-irrigate-the-figures-the-cap-who-presses-the-top-up-folded-in-the-dry-run-built)).

## The settings

For administrators, the **Settings** tab (up to 2026.12.5, a line on the first page). Its first card is the **mode**: **Change** opens the three, each with what it does, and **Save** asks first ([Modes](modes.md)). Below it is a page for each part, with a line on what it is for: site, tariff, zones, budget, tank and meters, waits, watering window, soil probes, home page (since 2026.12.7), and weather and controller (the entities that belong to no other part, and the safety message). Configure keeps them all too. Both change the same settings, by the same rules ([Setup](setup.md)); editing them all at once as YAML is only in Configure.

- **Each setting** has its help under it: what it does, what a number may be, and what empty means. **More about this page,** at the bottom of some, says more and opens this manual. (Up to 2026.12.5, a **?** opened the help.) A number takes a point or a comma for its decimals. What isn't a number, or could be read as two (1,500 in English: 1.5 or 1500), is refused, never guessed. An entity is chosen in Home Assistant's own picker, among the kinds that fit, with what it says now under it; if a version of Home Assistant has no such picker, in a plain list. If the picker shows but doesn't work, use Configure. An emptied setting goes back to its default.
- **Zones** lists them, in the order that breaks ties, and **Add a zone**. A zone's page has its settings and its entities, **Move up** and **Remove**, which asks first: its settings and entities go, and what is known of its deficit; its past runs stay in the books. If a zone is removed elsewhere while its page is open, the page says so and goes back to the list (since 2026.12.10). A zone that tonight still waters, or owes water to, can't be removed until the night ends; nor can one whose valve we opened hasn't closed yet, and until then its valve can't be changed either. Two zones can't have the same valve, so to trade valves between two, use Configure, which looks at the whole when you save.
- **The tariff's rows:** a new row goes before the last one, whose limit is *inf*, no limit: leave it empty.
- **Advanced:** most pages have settings few people need. They show with the **Advanced** switch on; each browser remembers it. With it off, the page says how many of them were changed from their defaults, and one still shows when something is wrong with it.
- **What you type** is checked once you stop, with the reason under the setting. It is kept, not saved, until you save it, press **Discard** or reload the browser's page: another tab, Back, or another page of Home Assistant doesn't lose it. The line in the list is marked "not saved", the **Settings** tab with a dot, and a bar with **Save**, **Discard** and **See tonight's plan** stays at the bottom of the page.
- **See tonight's plan** shows the next night as it is and with your changes, before saving. With an entity changed that a plan reads, it says that the plan shows after saving: a sensor just chosen has nothing counted yet.
- **Save** applies the page at once: the integration reloads, and the page stays. It asks first, in one question, when it is watering now or tonight isn't over (the rest of the night takes the new values, or stops after this pass when the new window isn't open now; a new zone waits for the next night: [Setup](setup.md#changing-anything-later)), when a force is set for later (saving cancels it, [Force irrigate](force.md)), and when the window or the tank would fall short of what the zones need.
- **Changed elsewhere meanwhile,** in Configure or another browser: the page shows the new values, keeps what you typed, and saves only when you press Save again.

## The simulator

*Since 2026.12.9.* For administrators, the second tab inside **Settings**: it replays past days with other settings, to see what a change would have done before making it. It opens no valve, and changes your settings only if you apply a trial. [The simulator](simulator.md#in-the-panel) says how to use it.

## The debug view

For administrators, the last line in **Settings** (up to 2026.12.5, on the first page): **Debug**, why it decided what it decided. Its parts:

- **Tonight** and **Last night:** the night's trace, step by step: each check, its outcome (✓ passes, ✗ stops, ⏸ waits, ~ adjusts, → decides, ▶ runs, • notes, ? unknown; a plan's steps are paler), its sentence; tap a step for its rule and numbers. Before a night begins, Tonight is the plan's trace.
- **Inputs:** every entity you set, as read now: its value and unit, how long ago it reported, and whether it is fresh, stale past its age limit, or unavailable.
- **Gaps:** the last hour counted, the hours filled from the month's normals, the hours with no rain reading, the hours an input was missing.
- **Runs:** every booked run, newest first, fifty at a time.
- **State:** the stored state, raw.

The traces are the integration's working notes, in English in every language. It is read when you open it and when you press **Refresh**, not kept live. It is the same as the diagnostics download, shown, and it is what to send with a question about a night (see [The debug trace](trace.md)).

## When it can't show anything

- **It looks plain, without Home Assistant's own cards, tabs or switches:** the panel is drawn with Home Assistant's own parts, and a version that lacks one gets a plain stand-in, which works the same. The browser's log names the part. Please [report it](https://github.com/alexisml/sprink-o-matic/issues), with your Home Assistant version. (Up to 2026.12.5 the panel drew its own.)
- **"Sprink-O-Matic isn't loaded":** the integration is reloading. The page comes back by itself. (Up to 2026.12.4, a reload took the page away for a moment, and with it what was open on it.)
- **"The connection to Home Assistant was lost before the answer":** Home Assistant closed the connection, or the phone changed networks. The page reads again by itself what it was missing. After a press or a save it doesn't know whether it was done: once connected, it shows how things are. (Up to 2026.12.8 it said "[object Object]".)
- **"This page is older than the integration":** after an update, reload the page (in the companion app, pull down or restart it).
- **No Irrigation entry in the sidebar:** the integration couldn't start (Settings, Devices & services says why), or it was copied from the repository with git, which has no built page: install a release through HACS. Without the page the sensors and entities work the same.
