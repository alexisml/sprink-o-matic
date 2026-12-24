# The panel

Sprink-O-Matic adds its own page to Home Assistant's sidebar: **Irrigation** ("Riego" in Spanish), with a sprinkler icon. It shows what is happening tonight and lets you do the few everyday things, in Home Assistant's own look, light or dark, on a phone or a computer. It is the simple view of [F-232](../features/planned-panel.md#f-232-a-panel-of-its-own-simple-advanced-and-debug-views), and for administrators the settings and the debug view.

Everything it says comes from the integration, in your user's language (English or Spanish): the same sentences as the sensors and the logbook.

## The tabs

Up to 2026.12.5 the first page had a button to each of the other pages, and the mode was changed with the button at the top right.

- **Home:** tonight and the zones, below. Force irrigate and the dismissed warnings open from it.
- **Last night.**
- **Costs:** this month's money and water (**not in 2026.12.6 yet**: up to then the tab is **Money**, without the water).
- **Tank:** only with a tank as the water supply ([F-227](../features/planned-inputs.md#f-227-water-supply-a-tank-or-unlimited)).
- **Settings,** for administrators: the mode, every setting, and the debug view.

On a phone the tabs are at the bottom, as in Home Assistant's settings; on a wider screen, at the top. **The mode** (Off, Dry run or Live) is in **Settings**, in the first card, for an administrator to see and change. The other pages say what it means for the night: Home, "Dry run: no valve opens" or "Off: no night runs" at the start of tonight's sentence, always (in Live, just the plan); the force pages, what forcing would do.

## Home

- **The alert,** when there is one, in words, at the top. It is the same one alert as the alert sensor, the first by priority: a valve left open, a night stopped, a run the controller closed early, the absolute maximum reached, and the rest.
- **Warnings:** the warnings not dismissed (a night that failed, the absolute maximum's, a long dry spell, the money gone, the settings' coverage, a zone left drier on short nights, a meter's warnings), the same as Home Assistant's repairs. An administrator can **Dismiss** each: for good, but the settings' coverage can come back, and so does the tank's sensor at its next failure ([D-62](../DESIGN.md#d-62-dismissed-warnings-dismissed-for-good-one-list-with-restore-a-weekly-reminder)); see [Repairs](messages.md#repairs). One that a setting settles has a button to its page too, such as **Tank settings** or **Zone settings**.
- **Tonight:** the window, what the night is doing now (watering, waiting and why, done), and what each zone will do, with the cost. **Cut** ends a night under way. Under it, tonight's limit in litres with its minutes beside it (or why there is none), what the night may use and what set that (tonight's limit, the money left, or the absolute maximum), the absolute maximum per night, and the tank's litres. If the night reached the absolute maximum, or the plan is held there, that is said in red: check the settings (not in Off).
- **The zones:** each zone's dryness against its due mark, as a bar with the figures beside it; its weight; whether it is paused, skipped or watering; when it last watered; its flow, measured or estimated; its soil probes, if it has any. **Skip tonight** and **Pause** are here. Below the zones, the last short night: tap it to see how it was shared by weight, each zone's litres and how dry it was left (see [Short nights](short-nights.md)).
- **Force irrigate:** what forcing would give and cost now, and tonight; **Force…** opens the four ways. (Up to 2026.12.5, only the button.)
- **Dismissed warnings,** for an administrator, when any are: a page with each, when it was dismissed, its latest figures, whether it holds now, and **Restore**. The settings' coverage leaves the list by itself at 100%, or when it falls 10 points or more below what it was when dismissed (then it warns again).

## Last night, Costs, Tank

**Costs** has the billing month's money against the budget and, under it, its water (**the water isn't in 2026.12.6 yet**, [D-72](../DESIGN.md#d-72-the-tab-costs-the-months-water-beside-its-money)):

- **This month's litres,** in all and for each zone: what Sprink-O-Matic gave, forced waterings included. These are the litres that the cost is for: what the [water meter](setup.md#water-meters) counted or, when none counted the run, the zone's flow times its minutes. **(estimated)** marks the ones worked out from a flow that no meter has taught: a flow learned from a meter, or from the tank's refills, has no mark. A zone removed since is there by its key.
- **The last night's litres,** the same figure as on **Last night**. With a meter it can differ a little from what the night adds to the month: that page goes by the flow and the minutes.
- **What isn't in those litres** is said when there is any: what someone else watered, which isn't in the cost either, and a dry run's nights, when no valve opened. The last night's own figure says when it was a dry run.
- **Free water:** when no step of your tariff has a price, the page has the water alone and says why. The money, Budget care and how the money lasts aren't there: nothing on them would change anything. They stay while the last 12 months have a cost.

Costs also has **Budget care**: what it is now and what that does, tonight's limit, and **Change**, which opens the five levels, each explained for your settings. Nothing changes until **Save**, and only YOLO asks again ([Modes](modes.md#budget-care)). It also shows how the money is made to last (`budget.spread`) and whether this month's "money is gone" notice went, once or twice, and when the first did. With the water it says how much of the zones' need this month's budget covers, and what cuts it most ([Budget and need](budget-need.md)). When someone else watered too, Last night gives the total, ours and theirs, and Costs their litres.

## Each page has its own address

You can bookmark a page, link to it from a dashboard, or reload it:

| Page | Address |
|---|---|
| Home | `/sprink-o-matic` |
| Force irrigate, and one choice | `/sprink-o-matic/force`, `/sprink-o-matic/force/force_now` (or `force_tonight`, `force_full_now`, `force_full_tonight`) |
| Last night, Costs, Tank | `/sprink-o-matic/last_night`, `/sprink-o-matic/costs` (**not in 2026.12.6 yet**: `/sprink-o-matic/money`, which still opens it after), `/sprink-o-matic/tank` |
| Dismissed warnings, Debug (administrators) | `/sprink-o-matic/dismissed`, `/sprink-o-matic/debug` |
| Settings, and one page of them (administrators) | `/sprink-o-matic/settings`, `/sprink-o-matic/settings/tank`; `?show=` and a setting's key scrolls to it and marks it: `/sprink-o-matic/settings/tank?show=entities.tank_level` |
| A zone's settings, and a new zone's (administrators) | `/sprink-o-matic/settings/zones/lawn`, by its key; `/sprink-o-matic/settings/zones/new-zone` |

**Back** (the browser's, or your phone's back gesture) goes from any tab to Home, however many you looked at, and from Home out of the panel. On a page under a tab it does what the arrow at the top does, one page up: from a force choice to the force page, from a page of settings to their list, from a zone's to the zones. With a question or a list of choices open, Back closes that first, without answering. Up to 2026.12.4, Back left the panel from any of its pages.

## What asks first

**Skip tonight** and **Pause** (and what undoes them), and a warning's **Dismiss** and **Restore**, act at once. Every other press asks first, with what it will do: Cut, Tank full, a change of mode, budget care to YOLO, taking back a forced watering. Any other budget care changes on **Save**, with no question (up to 2026.12.5 every one asked) ([D-57](../DESIGN.md#d-57-the-panels-pages-a-short-home-what-asks-first-one-force-page)).

## Force irrigate

**Force…** shows tonight as it stands (the plan, how dry each zone is, what limits the night, the tank) and, under it, the four ways to force, each with what it would water and cost. Up to 2026.12.5 the page had only the four ways. Tap one for its own page: what each zone would get, the total, the cost and how much of it is past the month's budget, and when it starts. That page is its question: its button waters (or sets tonight's watering). Force full's page also takes an amount of your own, in mm: the figures are worked out again for it once you stop typing. See [Force irrigate](force.md).

A forced watering set for tonight shows on Home, and on the force page with **Take it back**.

## Who may do what

Every user of your Home Assistant may open the panel. A read-only user sees everything, with each button greyed and the reason beside it; budget care has only the reason, and no **Change**. Changing the mode needs an administrator; everything else is for every user who isn't read-only ([D-47](../DESIGN.md#d-47-who-may-act-the-top-up-and-the-mode-for-administrators-the-rest-for-everyone), [D-56](../DESIGN.md#d-56-force-irrigate-the-figures-the-cap-who-presses-the-top-up-folded-in-the-dry-run-built)).

## The settings

For administrators, the **Settings** tab (up to 2026.12.5, a line on the first page). Its first card is the **mode**: **Change** opens the three, each with what it does, and **Save** asks first ([Modes](modes.md)). Below it is a page for each part, with a line on what it is for: site, tariff, zones, budget, tank and meters, waits, watering window, soil probes, and weather and controller (the entities that belong to no other part, and the safety message). Configure keeps them all too. Both change the same settings, by the same rules ([Setup](setup.md)); editing them all at once as YAML is only in Configure.

- **Each setting** has its help under it: what it does, what a number may be, and what empty means. **More about this page,** at the bottom of some, says more and opens this manual. (Up to 2026.12.5, a **?** opened the help.) A number takes a point or a comma for its decimals. What isn't a number, or could be read as two (1,500 in English: 1.5 or 1500), is refused, never guessed. An entity is chosen in Home Assistant's own picker, among the kinds that fit, with what it says now under it; if a version of Home Assistant has no such picker, in a plain list. If the picker shows but doesn't work, use Configure. An emptied setting goes back to its default.
- **Zones** lists them, in the order that breaks ties, and **Add a zone**. A zone's page has its settings and its entities, **Move up** and **Remove**, which asks first: its settings and entities go, and what is known of its dryness; its past runs stay in the books. A zone that tonight still waters, or owes water to, can't be removed until the night ends; nor can one whose valve we opened hasn't closed yet, and until then its valve can't be changed either. Two zones can't have the same valve, so to trade valves between two, use Configure, which looks at the whole when you save.
- **The tariff's rows:** a new row goes before the last one, whose limit is *inf*, no limit: leave it empty.
- **Advanced:** most pages have settings few people need. They show with the **Advanced** switch on; each browser remembers it. With it off, the page says how many of them were changed from their defaults, and one still shows when something is wrong with it.
- **What you type** is checked once you stop, with the reason under the setting. It is kept, not saved, until you save it, press **Discard** or reload the browser's page: another tab, Back, or another page of Home Assistant doesn't lose it. The line in the list is marked "not saved", the **Settings** tab with a dot, and a bar with **Save**, **Discard** and **See tonight's plan** stays at the bottom of the page.
- **See tonight's plan** shows the next night as it is and with your changes, before saving. With an entity changed that a plan reads, it says that the plan shows after saving: a sensor just chosen has nothing counted yet.
- **Save** applies the page at once: the integration reloads, and the page stays. It asks first, in one question, when it is watering now or tonight isn't over (the rest of the night takes the new values, or stops after this pass when the new window isn't open now; a new zone waits for the next night: [Setup](setup.md#changing-anything-later)), when a force is set for later (saving cancels it, [Force irrigate](force.md)), and when the window or the tank would fall short of what the zones need.
- **Changed elsewhere meanwhile,** in Configure or another browser: the page shows the new values, keeps what you typed, and saves only when you press Save again.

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
- **"This page is older than the integration":** after an update, reload the page (in the companion app, pull down or restart it).
- **No Irrigation entry in the sidebar:** the integration couldn't start (Settings, Devices & services says why), or it was copied from the repository with git, which has no built page: install a release through HACS. Without the page the sensors and entities work the same.
