# Sprink-O-Matic features: a panel of its own

Part of [the feature list](../FEATURES.md), which has the index of every feature, the status legend and the roadmap.

<a id="f-232-a-panel-of-its-own-simple-advanced-and-debug-views-decided-in-part-d-45"></a>

### F-232 A panel of its own: simple, advanced and debug views
- **Want:** the owner's words: "We probably want to implement a custom dashboard, like alarm does or the other irrigation integration does. I think we can move the configuration there as well, and make all usage more comprehensible. With a simple view and an advanced one (at least). Maybe and a debug view."
- **Status:** Shipped in part: the backend (the websocket commands and the view) 2026.12.1; the page, with the simple and debug views, 2026.12.3; design E on the pages, the warnings and the dismissed list (D-62) 2026.12.4. Pages with addresses, and Back, and the settings view (stage 4, D-68, D-69), with Configure asking what the panel asks: 2026.12.5. Tabs for the main pages, the mode changed in the settings (D-70), and every page by the UX protocol, on Home Assistant's own elements (D-71): 2026.12.6. The tab Costs, with the month's water (D-72), Home at a glance (D-73), and the words of D-74: 2026.12.7. Left of the stages: nothing. Not built of the design below: the debug view's export and replay, and its balance and budget tabs; a mark of their own for the 12 months (D-76): 2026.12.10; every figure as Home Assistant writes it for the user, and the last rain and the last watering on Home (D-95): 2026.12.10; on a phone, the bars where Home Assistant's own are: 2026.12.11; the bar with Save above a phone's own bar on a wide screen: not in 2026.12.11 yet
- **Decided in part** 2026-12-17 (D-45): the owner decided to build the panel, read-only first ("yes, build the panel, read-only first"), and accepted the twelve details listed in D-45. From "How the two named integrations do it" on, this page is the design as proposed; where the build differs, the points below win.
- **Changed 2026-12-19 (D-57), over what the rest of this page says:** the first page is short (alert, tonight, zones, "Force…"), with last night, the money and the tank on their own pages; one force page shows the four choices, each leading to its confirmation; every press but skip and pause asks first; the words come from the integration's message tables; the page is tested in a real browser. The data behind these pages is built (`core/view.py`, the websocket commands in [ARCHITECTURE](../ARCHITECTURE.md)), since 2026.12.1.
- **Changed 2026-12-24 (D-70, since 2026.12.6), over D-57 and the sketches below:** the main pages are tabs, and the mode is changed in the settings.
  - **Tabs:** Home, Last night, Money, Tank (with a tank) and Settings (administrators). Force and the dismissed warnings are under Home, debug under Settings: on them the arrow shows and their tab stays marked. An address whose tab a user hasn't shows Home.
  - **The tabs stay as they were** while the integration reloads, so a save doesn't move them. With settings typed and not saved, Settings has a dot.
  - **The mode** is in Settings only (D-71), the first card, there even when the settings themselves can't be read, so a night can always be stopped from the panel.
  - **When a tab is pressed,** then it takes the place of the page shown: from Home it adds one history entry; from another tab it replaces it; from a page under a tab it first steps back over the entries of the pages above. So Back from any tab is Home.
  - **Tests:** `frontend/test/pages.spec.ts` (each tab's address, reload, Back, several tabs, pages under a tab, the narrowest phone in both languages, the keyboard) and `frontend/test/panel.spec.ts` (the mode).
- **Changed 2026-12-24 (D-72, since 2026.12.7), over D-70 and what follows:** the tab Money is **Costs**, at `/costs`; `/money` still opens it.
  - **Its water:** the billing month's litres, in all and by zone, and the last night's. The month's are the ledger's, read with the cost (`budget.month_use`): what a run is billed for (`Run.billed_l`), a forced night's extra included. The last night's are its summary's, as on Last night.
  - **Said beside them:** which are estimated, and from what; what someone else watered (D-66); that a dry run's nights aren't counted; what the month covers of the need (F-228), which moved from the money.
  - **Free water** (no step of the tariff has a price: `Tariff.free`), with nothing paid in the 12 months: the view's `money` is empty, and the page has the water alone.
  - `PANEL_VERSION` is 12.
  - **Tests:** `core/test_budget.py::test_month_use_says_each_zones_own_water_its_extra_included_and_which_is_estimated`; `core/test_view.py::test_the_months_water_is_ours_by_zone_and_adds_up`, `::test_the_months_water_leaves_out_someone_elses_and_a_dry_runs_and_says_so`, `::test_the_months_water_is_the_billing_months`, `::test_a_zone_removed_since_keeps_its_water_in_the_month`, `::test_last_nights_water_is_what_the_page_last_night_says`, `::test_water_that_costs_nothing_shows_its_litres_and_no_money`, `::test_free_water_still_shows_what_the_last_12_months_cost`, `::test_with_free_water_no_budget_care_changes_the_plan`; `ha/test_panel.py::test_the_costs_have_a_real_nights_water_and_what_it_cost`; in the browser, `frontend/test/panel.spec.ts` and `pages.spec.ts` (the old address).
- **Changed 2026-12-26 (D-75, D-76, since 2026.12.8), over D-73:**
  - **A day's sentence** also shows beside its mark, under the pointer and on the keyboard's focus, in Home Assistant's tooltip (`told` in `frontend/src/ha.ts`). A tap does as before.
  - **The chart** has no floor at 0%: a deficit goes under it while the soil has water to spare. A sentence says so, only when a line does.
  - **Costs** says why the month's money is an estimate, right under its amount (D-76): the reasons come with the figure (`Money.estimated_by`), from where the mark is decided. The budget is a link to its field, for an administrator.
  - **Budget care** has the line the levels share by their list, once, and each level's days from the code's own constants.
  - `PANEL_VERSION` is 14.
  - **A setting named by the address** (`?show=`) is kept in view while the page's fields get their size, until the person moves.
  - **Last night** says of each zone what the night gave, from the same function as the sensor (`report.did`), not what the evening's plan was going to.
- **Changed 2026-12-27 (D-77, since 2026.12.9), over D-73:**
  - **The water's title** says whether it is the plan or what a night has given so far.
  - **The number of last days** is `home.DAYS` alone: the marks' caption, the chart and its sentence count the marks.
  - `PANEL_VERSION` is 15: the view's shape is the same, but a page left open would show the new texts' `{days}` unfilled.
  - **Tests:** `core/test_home.py::test_the_planned_water_has_one_name_on_home_and_where_it_is_chosen`; in the browser, `frontend/test/home.spec.ts`.
- **Changed 2026-12-30 (D-95, since 2026.12.10), over D-73:**
  - **The last rain** is `State.rains`: the last two rains the balance counted, when each ended and its mm (`rain.add`). The second is there while the newest may be a few drops. What falls now is the gauge's rise since the last hour counted (`rain.now`), and an open page follows it by the minute. The gauge is read on the hour too, so what fell up to it is counted once. An hour's rain ended when the gauge last rose in it (`Hour.rained`), or with the hour if it wasn't read then: a forecast, or a restart since.
  - **The last watering,** the garden's and each zone's, is read from the ledger and the nights kept (`home.last_watering`, `home.zone_watering`): nothing more is stored.
  - **The figures** `last_rain` and `last_watering` are the defaults of `home.card_3` and `card_4`.
  - **Tests:** `core/test_lately.py`; `ha/test_rain_source.py::test_home_follows_a_rain_as_it_falls_and_says_when_it_ended`, `::test_the_last_rain_never_goes_back_as_its_hours_are_counted`, `::test_a_rain_by_the_forecast_says_so`; `ha/test_panel.py::test_home_says_the_last_watering_and_whose_it_was`; in the browser, `frontend/test/home.spec.ts`.
- **Changed 2026-12-24 (D-73, since 2026.12.7), over D-71 and what follows:** Home is redrawn, and "dryness" is "deficit" in every word a user reads.
  - **Where it is worked out:** `core/fine.py` and `core/home.py`, pure: the page gets a tone and a sentence for each thing, and only draws them.
  - **One list of what isn't fine** (`fine.reasons`), the worst first. The banner is green only when it is empty, and a zone's colour is the worst reason about that zone. It has:
    - the alert and a valve of ours still on (red in every mode); each warning (red for an error, else amber);
    - no window tonight, the plan held at the absolute maximum, or a plan that couldn't be made (red). A plan older than 90 minutes, or whose next one failed, isn't shown as tonight's: until another is made there is no plan;
    - what can't be read: the wind (no zone waters without it, but a forced night) and the controller or a valve (red); any other required input, and an optional one that is gone or unavailable (amber). In the first five minutes after a start, amber;
    - each zone's verdict: no rain data, no flow or no money (red); any other reason that holds it (amber); paused or skipped (grey); no plan yet while it is due (amber);
    - how the last night ended, until the next one begins: stopped (red), out of time (amber), by hand or in a dry run (grey);
    - a night that waits (amber) or broke (red).
  - **What the list doesn't know isn't fine:** a new verdict is amber, a new stop or alert red. A test walks every alert, warning, verdict, stop, wait, lack and mode there is.
  - **In Off and Dry run the banner is grey,** whatever is missing; only an alert or a valve still on is red there. In a dry run the reasons are still said, and the zones keep their colours.
  - **A day's mark** is what was done, else what went wrong, else what the zone waited for, else the rain. A watering that left water owed takes the tone of what ended the night, never green. Litres that aren't known are minutes. A night that broke ends as `failed`, not as a window that closed.
  - **The last seven days** come from what the state keeps already: the runs, and the nights' summaries (verdicts, waits, how it stopped). The day's rain is what the balance was given, added up by local day where the balance applies it (`State.rain_days`, nine days). On a new install the balance runs over the last month's weather, so the rain is there at once and the nights aren't.
  - **The chart** reads Home Assistant's long-term statistics of the deficit sensors (`recorder/statistics_during_period`, by the hour) only when it is opened.
  - **The figures** are settings (`home.card_1` to `card_4`), a page of their own in Configure and in the panel.
  - **An expander stays as a person left it** when the figures under it change. Until 2026.12.6 a push of the view closed it.
  - `PANEL_VERSION` is 13.
  - **Tests:** `core/test_home.py`; `core/test_view.py` (the recorded scenes `week`, `held` and `wont_water`); `ha/test_panel.py::test_home_says_how_it_is_with_the_figures_chosen`, `::test_homes_banner_is_green_only_while_every_input_can_be_read`, `::test_home_says_when_the_plan_couldnt_be_made`, `::test_a_night_cut_short_and_a_skip_pressed_during_it_say_so`; in the browser, `frontend/test/home.spec.ts` and, in a real Home Assistant, `real.spec.ts`.
- **Changed 2026-12-24 (D-71, since 2026.12.6), over what follows:** every page follows the [UX protocol](../UX.md), whose rules aren't repeated here.
  - **Drawn with Home Assistant's own elements,** through `frontend/src/ha.ts`. When one is missing, then a plain stand-in takes its place, and the browser's log says so once.
  - **The tabs** are in Home Assistant's settings frame: a bar at the bottom with icons on a phone, in the top bar on a wide screen.
  - **Tonight's sentence** says when a night is a dry run, or that the mode is Off: Home has no other sign of the mode, so the sentence is there in every state, with a plan or without. The force pages say what forcing does in it.
  - **The mode and budget care** show what is in use and what it does. **Change** opens the options, each explained; **Save** changes it, after a question for any mode and for No limit only. The care's explanations are for the settings in use: under `budget.spread: calendar`, or without `budget.rain_normal`, they say which levels do the same (F-064).
  - **Settings:** help, limits and default under each field; a line on each page and in the list; what the Advanced switch shows; "More about this page" on some; Save, Discard and See tonight's plan in a bar while something isn't saved; "Saved." as Home Assistant's toast. While it is watering, or a force is set, the page says so before Save does.
  - **Force irrigate** has a section on Home with what forcing gives now and tonight. Its pages keep tonight's plan, each zone's dryness, what limits the night and the tank above the choice; Home has the tank too.
  - **While the connection is lost,** nothing that Home Assistant must take can be pressed, in Settings and Debug too.
  - **When the tank's level was never known,** then the panel says so, instead of 0.
  - `PANEL_VERSION` was 11.
  - **Tests:** `core/test_view.py::test_tonight_and_forcing_say_the_mode_themselves`, `::test_a_dry_run_night_between_passes_says_it_is_one`, `::test_tonight_names_off_and_a_dry_run_in_every_state`, `::test_without_a_plan_tonight_says_how_the_last_night_stopped_and_what_it_was`, `::test_a_tank_never_known_is_unknown_not_empty`, `::test_every_press_asks_first_but_skip_pause_a_care_and_the_force_page`; `core/test_view.py::test_each_budget_care_says_what_it_does_with_these_settings`; `ha/test_panel.py::test_home_names_the_mode_at_every_minute_of_a_night`; `ha/test_forms.py::test_every_field_has_a_label_and_a_short_help`; `ha/test_panel_settings.py::test_the_list_says_what_each_page_is_for`, `::test_every_page_of_the_settings_has_its_line_and_its_place_in_the_manual`, `::test_only_what_needs_it_explains_its_options`; in the browser, every spec of `frontend/test/` with copies of the elements and without them, `elements.spec.ts` (what is relied on, one missing), and `real.spec.ts` in a real Home Assistant.
- **The simple view, since 2026.12.3** (`frontend/`, Lit and TypeScript, built by Rollup into `custom_components/sprink_o_matic/panel/panel.js` by CI and the release workflows, never committed). Its pages are D-57's; its words are `panel.page.*` in the message tables; it is tested in Chromium on every recorded scene in both languages at phone and desktop widths, plus each press flow, against a stand-in for Home Assistant (`frontend/test/`). The settings view came later: below.
- **The debug view, since 2026.12.3** (`frontend/src/debug.ts`), for administrators, from the `debug` and `ledger` commands as they were: tonight's and last night's traces as step lists (each step's rule and numbers on a tap), the inputs with age and fresh, stale or unavailable, the gaps, the runs fifty at a time, the raw state. Read on open and on Refresh, not pushed. Not built from the mockup above: the 48-hour balance and the budget's arithmetic as their own tabs (the budget's arithmetic is in the trace's first steps; the balance needs a command of its own).
- **Design E on D-57's pages, since 2026.12.4** (the panel catch-up). The view's shape grew, so `PANEL_VERSION` is 3: a page left open from before asks for a reload. Writer's defaults:
  - **Where:** no new pages. Each zone's weight, and the last short night, go in the first page's zones card; tonight's limit in the tonight card; the spread and the money-gone notice on This month; the dry-spell line under the alert.
  - **Weight:** shown on every zone, a weight of 1 too.
  - **The last short night:** the newest night kept whose room was less than the zones needed (its limit's `split`) and that ran at least one pass (a night with no window, or stopped before its first pass, is passed over). Its parts (each zone's weight, litres, how dry it was left, dropped or not) are kept in the night's summary (`limit.parts`), since only the newest night keeps its trace: what the split gave, not what was delivered. Each zone shows its weight, its litres and how dry it was left, or that its part was under its minimum dose. Folded under one line. A night kept from before the parts were kept is read from its trace's `allot` step while it is the newest; nothing is shown when neither is there.
  - **Tonight's limit:** the plan's, else the night under way's; nothing before the first plan. The lines are the limit in litres with its minutes beside it, or "no nightly limit" with why (pacing, budget care No reserve or No limit, a forced night); what the night may use, and what set that (`night_room_by`: tonight's limit, the money left, the absolute maximum, nothing); and the absolute maximum. When a night under way reached the maximum, the alert's own sentence is shown under them, in the error colour; for a plan held there, a sentence of its own saying so ahead of time; neither in Off, as the alert and the repair. Not announced to screen readers again: the alert card already is.
  - **The money-gone notice:** this billing month's count (not sent, once, twice, the most there is), and when it went (the first, when twice); "off" when `budget.notify_gone` is off, without a time.
  - **The early-close alert (Q-96):** the panel shows one alert, the first by priority (F-094), and Q-96's is one of them, so it shows the same way as the others. No list of every alert.
  - **The dry spell (F-066):** the suggestion stays a Home Assistant repair. While one is open for this entry and not ignored, an administrator's first page has a line saying so, with a button that opens Home Assistant's repairs (which only administrators may open). An open page follows the suggestion as it is raised, ignored or cleared.
  - **Spanish:** the panel's words are in `messages/es.json`, which already speaks with voseo; an es-419 user gets it (there is no separate es-419 messages file).
  - **Tests:** two new recorded scenes, `short_night` and `ended_early`, drawn by every scene test in both languages; a Playwright test for each new item; the view's tests in `tests/core/test_view.py`; and the repairs count against Home Assistant's issue registry in `tests/ha/test_panel.py`.
- **The warnings and the dismissed list (D-62), since 2026.12.4.** The main page lists the dismissable warnings not dismissed (every user; Dismiss for administrators); a page "Dismissed warnings" (administrators) lists the dismissed ones, newest first, each with when it was dismissed, whether it holds now and **Restore**; the coverage's leaves the list at 100%, or when coverage falls 10 points (D-62). `PANEL_VERSION` is 4. Weekly, at `notices.weekly_day` and `notices.weekly_at` (Wednesday 09:00), when any warning is not dismissed, one notification to the notify action links to the panel. Tests: `core/test_view.py::test_the_warnings_are_for_everyone_and_the_dismissed_list_for_administrators`, `ha/test_warnings.py::test_the_panel_shows_dismisses_and_restores`, `::test_the_weekly_reminder_goes_once_a_week_while_a_warning_is_up`, `::test_a_warning_raised_after_a_quiet_slot_waits_for_the_next_week`, `::test_an_open_page_follows_a_restore`, `core/test_warn.py`, and the panel's browser tests.
- **What it means, read from those words and checked against the two integrations he names:**
  - **"Like alarm does or the other irrigation integration does":** Alarmo and Smart Irrigation each ship a **panel**: an entry in Home Assistant's sidebar that opens a page the integration draws itself, not a dashboard the user builds from cards (see [How the two named integrations do it](#how-the-two-named-integrations-do-it)).
  - **"Move the configuration there":** the settings are edited in the panel. That overlaps F-226 (a form per settings group in Configure, decided by D-42), so the two must be planned together (D-45).
  - **"Simple view and an advanced one (at least). Maybe and a debug view":** three views of one panel, not three panels.
  - **What it costs:** a second kind of code, a small web app in TypeScript with its own build, tests and release step, kept in step with Home Assistant's frontend.
  - **Order matters:** a simple view that only reads and offers the few everyday actions can come early; settings in the panel only once the settings stop moving (design E, blocks, the window, the supply).

#### How the two named integrations do it

Both have the same shape: a web component in TypeScript with Lit, built with Rollup, kept in the integration's own folder (HACS wants every file the integration needs under `custom_components/<name>/`), and registered as a sidebar panel when the integration starts. Read from their repositories on 2026-12-17:

| | Alarmo | Smart Irrigation |
|---|---|---|
| Source | `custom_components/alarmo/frontend/src/`, Lit 3, TypeScript, Rollup ([package.json](https://github.com/nielsfaber/alarmo/blob/main/custom_components/alarmo/frontend/package.json)) | `custom_components/smart_irrigation/frontend/src/`, Lit 3, TypeScript, Rollup ([package.json](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/frontend/package.json)) |
| Built file | committed (`frontend/dist/`); CI only lints and builds ([workflow](https://github.com/nielsfaber/alarmo/blob/main/.github/workflows/frontend-build.yaml)) | committed (`dist/`); CI rebuilds and fails if it differs from the committed file ([workflow](https://github.com/altmenorg/HAsmartirrigation/blob/master/.github/workflows/pytest.yml)) |
| Registration | `panel_custom.async_register_panel(…, require_admin=True, config_panel_domain=DOMAIN)` and a static path with a version and file-time query to beat the browser cache ([panel.py](https://github.com/nielsfaber/alarmo/blob/main/custom_components/alarmo/panel.py)) | the same, `require_admin=True`, but without `config_panel_domain`; plus a static path for its language files ([panel.py](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/panel.py)) |
| Panel ↔ integration | websocket commands to read, REST views to write, a subscription for live updates ([websockets.py](https://github.com/nielsfaber/alarmo/blob/main/custom_components/alarmo/websockets.py)) | about 20 websocket commands, REST views for writes, export and restore, `require_admin` on several ([websockets.py](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/websockets.py)) |
| Where settings live | its own store (`alarmo.storage`), not the config entry ([store.py](https://github.com/nielsfaber/alarmo/blob/main/custom_components/alarmo/store.py)) | its own store, and a small options flow besides ([store.py](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/store.py)) |
| Translations | its own files, 22 languages, bundled into the script ([localize.ts](https://github.com/nielsfaber/alarmo/blob/main/custom_components/alarmo/frontend/localize/localize.ts)) | English bundled, 20 more fetched at run time from a static path ([localize.ts](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/frontend/localize/localize.ts)) |
| Frontend tests | none found | Vitest unit tests, run in CI |

What this design keeps from them: the shape (Lit, TypeScript, Rollup, a panel registered by the integration, websocket commands, a live-update subscription, `config_panel_domain` so the integration's page links to the panel). What it does differently, each decided by D-45: the settings stay in the config entry (D-45); the panel is open to every user, settings and debug to administrators only (D-45); the built file is made by the two workflows that build the release zip (`publish.yml`, `prerelease.yml`) rather than committed (D-45); the panel's words come from Home Assistant's `config_panel` translations (D-45).

Home Assistant's side: `panel_custom.async_register_panel` ([source](https://github.com/home-assistant/core/blob/dev/homeassistant/components/panel_custom/__init__.py)); static files through `hass.http.async_register_static_paths` (since 2024.7; the older call was due for removal in 2025.7 by the [notice](https://developers.home-assistant.io/blog/2024/06/18/async_register_static_paths) and went in 2025.8); websocket commands ([docs](https://developers.home-assistant.io/docs/frontend/extending/websocket-api)) with the `require_admin` decorator ([source](https://github.com/home-assistant/core/blob/dev/homeassistant/components/websocket_api/decorators.py)). All are available from this integration's minimum Home Assistant version (2026.10).

#### What Home Assistant offers instead

| Option | What the user gets | Settings | New code | Rough cost | Upkeep |
|---|---|---|---|---|---|
| **A. No panel:** F-226's forms, and dashboards built from the manual's card examples | Today's entities and cards, pasted by hand; Configure as a menu of forms (sections, menus and selectors exist since 2024.7, [docs](https://developers.home-assistant.io/docs/data_entry_flow_index)) | Forms, one group at a time; no live values, no preview | Python only | ~350 lines Python (F-226) | Low |
| **B. A shipped dashboard strategy:** a dashboard drawn from the entities, offered under "Community dashboards" since 2026.5 ([docs](https://developers.home-assistant.io/blog/2026/04/21/registering-custom-dashboard-strategies)) | A ready dashboard without pasting YAML; still cards | Forms (A) | A small script | ~350 Python + ~400 TypeScript | Medium |
| **C. Shipped cards:** like Smart Irrigation's card, registered as a dashboard resource ([card.py](https://github.com/altmenorg/HAsmartirrigation/blob/master/custom_components/smart_irrigation/card.py)) | Rich cards the user places; nothing on a YAML-mode dashboard until added by hand | Forms (A) | A web app | ~350 Python + ~900 TypeScript | Medium |
| **D. A panel, read-only, with the everyday actions;** settings stay in forms | One page in the sidebar: simple and debug views | Forms (A) | A web app | ~640 Python + ~1,400 TypeScript | Medium |
| **E. A panel with the settings in it** (the owner's words) | One page for everything: simple, advanced and debug | In the panel, with live values and a preview; Configure keeps setup and YAML | A web app | ~540 Python + ~2,600 TypeScript | Highest |

- A is enough to configure, but it can't show "tonight with these settings", an input's age, or the trace as a tree; those need a web app, so B and C buy little over A for their cost.
- **Decided (D-45):** E, reached through D. The read-only panel (D) comes early and is useful at once; the settings move in (E) once they stop changing. F-226 then shrinks: its forms are generated from the same field list as the panel's (D-45), so the work is done once.

#### The views

All three are one panel, `Irrigation` in the sidebar, drawn with Home Assistant's own components and theme, so it looks like the rest of Home Assistant in light and dark. A tab bar switches views; the simple view is the default and the only one a user who is not an administrator sees (D-45).

**Simple: what is happening, and the few things a person does.** One column, made for a phone first; on a wide screen the cards sit side by side.

```text
┌──────────────────────────────────────┐
│ Irrigation        Dry run ▾   ⚠ 1    │
├──────────────────────────────────────┤
│ TONIGHT  22:30 – 05:40               │
│ Lawn waters 15 min (6 mm).           │
│ Verge rests: it watered last night.  │
│                                      │
│ Lawn   ██████████  8.5 / 8 mm  due   │
│        [Skip tonight]   [Pause]      │
│ Verge  ███▌░░░░░░  3.0 / 8 mm        │
│        [Skip tonight]   [Pause]      │
├──────────────────────────────────────┤
│ LAST NIGHT                           │
│ Verge 12 min, 6 mm. Lawn rested.     │
│ Waited 25 min for wind.              │
├──────────────────────────────────────┤
│ THIS MONTH                           │
│ $410 of $600 · 12 days left          │
│ Covers about 70% of what the zones   │
│ need.             [Force …]          │
├──────────────────────────────────────┤
│ TANK  ██████░░░░  1,150 L            │
├──────────────────────────────────────┤
│ ⚠ Humidity sensor silent for 3 h:    │
│   those hours use the month's        │
│   normal evaporation.                │
│                       [Cut tonight]  │
└──────────────────────────────────────┘
```

- **Shows:** tonight in plain words (the plan, or the night as it runs: watering, waiting and why, done); each zone's dryness against its due mark, as a bar with the numbers beside it, never colour alone; last night; the month's money, coverage (F-228) and the days left; the tank (F-227: hidden with an unlimited supply); the alert, in words, with what it stops.
- **Does:** the mode; skip a zone tonight; pause a zone; cut tonight; the tank is full; force irrigate (F-233). These are the existing entities' actions, so the logbook and automations see them as usual. Nothing in the simple view changes a setting.
- **Force …** opens the force pages (D-56, F-233), below. The budget-gone notification (F-230) opens Force full's page.

**Force: one page per button, with all its data, then the press** (D-56, F-233). For anyone who sees the simple view. The figures here are examples.

```text
┌──────────────────────────────────────┐
│ Force full now                    ✕  │
├──────────────────────────────────────┤
│ Lawn   6 mm · 1,800 L · 72 min       │
│ Verge  4 mm ·   800 L · 32 min       │
├──────────────────────────────────────┤
│ Cost ~$40: $25 budget, $15 extra     │
│ (extra doesn't count against the     │
│ 12-month ceiling)                    │
├──────────────────────────────────────┤
│ Water this much instead  [    ] mm   │
│                [Cancel]  [Water now] │
└──────────────────────────────────────┘
```

- The figures are the button's sensor (F-233). The amount field is Force full's only; with it, the figures are worked out again for that amount. A "tonight" page also offers to cancel a force already set for tonight.

- **Addresses and Back** (since 2026.12.5):
  - Each page has its own address under the panel's (`/sprink-o-matic/money`, `/sprink-o-matic/force/force_now`), so it can be linked and survives a reload. An address the panel doesn't have shows the first page.
  - When a page is opened, then it adds one history entry, and the browser's or the app's Back returns from it. Between tabs the entry is replaced (D-70, since 2026.12.6).
  - When the arrow is pressed (or a force choice's Cancel), then it goes to the page above: a step back when the person came from there, else in this page's place. So Back after the arrow never returns to the page just left. Pressed twice at once, it goes up one page.
  - When a question or a picker is open, then Back closes it, unanswered, and stays on the page.
  - When a notice's button opens `?page=force` (F-230), then the force page shows, at its own address.
  - The debug view's tabs have no address (writer's default): they are parts of one page.
- **Words, not codes:** every sentence comes from the message catalogue the sensors already use (`messages/`), so the panel, the sensors and the logbook say the same thing in the same language.

**Advanced: every setting, by group, with what it does.** For administrators.

```text
┌ Settings ────────────────────────────────────────────┐
│ Site · Zones · Inputs · Budget · Window · Blocks     │
│ Supply · Probes                                      │
├──────────────────────────────────────────────────────┤
│ ZONES                                     [+ Zone]   │
│ ┌ Lawn ───────────────────────────────────────────┐  │
│ │ Area          100 m²                            │  │
│ │ Flow          40 L/min   estimate ⓘ             │  │
│ │ Due at        8 mm       waters from here       │  │
│ │ Dose          5 – 10 mm                         │  │
│ │ Weight        2          ends about half as dry │  │
│ └─────────────────────────────────────────────────┘  │
│ Tonight with these settings:                         │
│   Lawn 15 → 18 min (6 → 7.2 mm), Verge 0 → 0 min     │
│                        [Discard]   [Save]            │
└──────────────────────────────────────────────────────┘
```

- **Groups:** the same as F-226's menu: site, zones, inputs, budget (tariff, ceilings, `budget.spread`, care), window (F-220), blocks and waits (block maximum, gap, soak, wind, rain minimum, rest nights), supply and tank (F-227), probes (trust and the probes' readings when soaked and when dry, F-221), soil and sprinkler type (F-235).
- **Per-zone overrides (D-50):** each zone's card has an "Overrides" part, empty by default, for the settings that may differ by zone: rest nights, probe trust, the wind limits. Empty means the general value, which is shown greyed beside it.
- **Each field:** its unit and range, its default, its help text, and whether it is required. Inputs also show their entity's current value, its age, and the fallback in use when it is missing or stale (F-223, F-224).
- **Before saving:** what tonight's plan would be with the new values beside the current one, from the same planner the sensors use, run on the candidate settings without saving them.
- **Saving:** one group at a time; errors appear under the field, in the core's own words; the integration reloads as Configure does today.
- **YAML:** "Edit as YAML" for the whole settings object stays, with the same checks.

**Debug: why it decided what it decided.** For administrators.

```text
┌ Debug ───────────────────────────────────────────────┐
│ Tonight · Last night · Inputs · Balance · Budget     │
├──────────────────────────────────────────────────────┤
│ TONIGHT, LAWN                                        │
│ ✓ rain known       2 of 24 h missing (limit 2)       │
│ ✓ due              8.5 ≥ 8                           │
│ ✓ not rested       last watered 2 nights ago         │
│ ✓ no rain ahead    0.4 mm in 48 h (limit 2)          │
│ → water 6 mm = 15 min, held by: the nightly limit    │
├──────────────────────────────────────────────────────┤
│ INPUTS                     value      age   status   │
│ Wind (mean)                6 km/h     2 min ok       │
│ Humidity                   —          3 h   stale →  │
│                                       fallback:      │
│                                       month's normal │
│ Rain rate                  0 mm/h     2 min ok       │
└──────────────────────────────────────────────────────┘
```

- **Tonight and last night:** the trace as the yes/no trees of DECISIONS.md, with the path taken marked and each check's numbers. It reads the `trace` the sensors already carry; nothing new is computed.
- **Inputs:** every configured entity, its raw value and unit, its last report and age, whether it is stale by its age limit (F-224), and the fallback in use.
- **Balance:** the last 48 hours per zone: evaporation, rain, watering, the dryness after each hour, and which hours were filled from normals.
- **Budget:** the even night and its parts (money left, nights left and how they were counted, the catch-up room), the ceilings, the coverage figures.
- **Export:** the diagnostics download, as today. **Replay:** run a past night again with other settings, on the simulator (F-217). Neither is built in the panel.

#### How the panel reads and writes

- **One source of truth:** the settings stay in the config entry's options, as today. The panel never keeps a copy of its own; saving writes the options and reloads, exactly as Configure does.
- **One set of rules:** every field's unit, range, default, group and help-text key moves into the settings model itself (`core/model.py`, as `dataclasses.field(metadata=…)`). From that one list:
  - the model checks values, replacing the hand-written range checks in `__post_init__`;
  - the panel draws its fields, sent to it by the integration;
  - Configure's forms (F-226) are kept and generated, not written by hand (D-45).
  Rules that tie fields together (unique zone keys, a meter or an estimate, a tariff ending in `inf`, the window resolving) stay in the model and come back as errors on named fields.
- **A small websocket API** in the integration, the panel's only door. As proposed; the commands built are `subscribe`, `words`, `force_figures`, `dismiss`, `restore`, `debug` and `ledger` ([ARCHITECTURE](../ARCHITECTURE.md)), and since 2026.12.5 the four `settings/…` below as built (`schema` went into `get`):

| Command | Who | Does |
|---|---|---|
| `sprink_o_matic/state` | any user | tonight, last night, zones, money, tank, alert; then pushes changes as they happen |
| `sprink_o_matic/settings/get` | admin | the pages and zones; a page's fields: value, default, range, unit, choices, label and help in the user's language, whether it is advanced |
| `sprink_o_matic/settings/check` | admin | what changes to a page would be refused for, by field, and what saving them would ask |
| `sprink_o_matic/settings/preview` | admin | the next night's plan as it is and with the changes, not saved |
| `sprink_o_matic/settings/save` | admin | checks again, writes the options, reloads; or answers `refused`, `ask` or `stale`. Also moves a zone up and removes one |
| `sprink_o_matic/debug` | admin | inputs with ages, the last 48 hours of balance, the budget's arithmetic |

- **Actions stay entity actions:** mode, skip, pause, cut, tank full and force are called as the existing select, switch and button entities, and Force full's amount as the `sprink_o_matic.force` action, not through new commands.

#### How the settings are saved (D-68)

- **A page at a time.** The page sends only the fields changed; they go onto the settings as stored then, never onto a copy opened earlier. If the same page was changed elsewhere since it was read, nothing is stored and it is `stale`. Another page's change doesn't matter.
- **Refused for what the change adds.** A value already wrong on another page (a check added later, a notify action gone) doesn't block this one: two such pages would lock each other. Configure still names them all at its Save.
- **Asked first, all in one question:** it is watering now, or tonight isn't over (Live; a dry-run night isn't asked about), with what counts only from the next night (a deciding sensor, a new zone) and whether tonight ends because the new window isn't open now, a force is waiting and will be cancelled, the coverage falls short (F-227), the site is far from Home Assistant's. The question's code stands for what was asked, so if another force is pressed meanwhile, it asks again.
- **Configure asks the same** at its Save, by the same code (`Draft.asks`), as a step with two answers: save anyway, or back to the parts with what was changed. The coverage and the site's distance are said by the form that changes them, as before. After the answer everything is looked at again; if the question is another by then, it is asked. Rejected: a form with a tick box (its only other way out closes Configure and loses the changes).
- **Configure is `stale` as a whole,** since it holds a copy of every part from when it was opened: any setting or input stored elsewhere meanwhile ends it without saving, and it says to open it again. The integration's own one-time write of a default isn't such a change. Rejected: storing only the parts changed (the parts are checked against each other, on the copy); showing the new values and going on, as the panel does (Configure's forms can't mark what was typed on the old ones).
- **The preview** drops the waiting force, as the save would. With an input changed that a plan reads there is none, and a note says so: a sensor just chosen has no hours counted yet.
- **Rejected:** sending the whole page back (a page older than the integration would empty a field it doesn't know); one save for the whole view (one mistake anywhere would hold everything); checking the whole at each save (the lock above).

#### The settings view, as built

- **A page is drawn from what `settings/get` gives,** each field by its kind, so a new setting needs no page code; only a new kind does (`frontend/src/controls.ts`). Editing everything as YAML stays in Configure, and the list says so.
- **A zone has a page of its own,** `/settings/zones/<key>`; a new one's is `/settings/zones/new-zone` (a key has no dash), and once saved the zone's own page takes its place. Move up and Remove act at once, apart from what is typed. Rejected: every zone on one page (up to 25 fields each); dragging to put them in order (hard with a finger or a keyboard, for something done once).
- **Removing a zone always asks,** also with no night or force about: its settings and what is known of its dryness can't be brought back. The question comes from the backend with the others, in one dialog.
- **Rows, months and times:** a tariff's rows are two numbers each, and only the last may be empty, which is stored as `inf`; twelve numbers are a box a month, and one left empty is refused as such, not as zero; a clock time has a button that empties it, since a phone's picker has none. Rejected: Configure's text boxes, one row a line, which are easy to get wrong on a phone.
- **The safety message's data** is typed in Home Assistant's own YAML editor (the same `ha-selector`); were that gone, as JSON.
- **What was typed** is kept by the panel, by page (each zone its own), with the `seen` it was typed onto, until it is saved or discarded, or the browser loads its page again. It isn't kept in the panel's element, which Home Assistant takes off when another of its pages opens: going back to a dashboard and forward again finds it as it was. The page, its line in the list and Settings on the first page say "not saved". Rejected: a question on leaving a page (the browser's Back can't be held without tricks), losing it silently, and keeping it in the browser's storage (a change forgotten for weeks would come back).
- **A number is typed in a text field with the phone's number keypad,** read by the page (`numbers.ts`), Force full's amount too. Either it is the number typed or it is refused; the field is written only when it reads as another value, so editing 1.5 never moves what is under the cursor. The sign shown is the number format's in the profile (D-90). A language with a decimal sign of its own (Persian, Egyptian Arabic) is shown a point, which can be typed on. A point and a comma are both the decimal sign, but the one that format doesn't write, before exactly three digits, may be the thousands' and isn't read. Rejected: the browser's own number field (`type="number"`), which drops the characters it can't read: 1,5 became 15 without a word, and which sign it takes depends on the browser, not on Home Assistant's language. Its arrows to step a value go with it.
- **A warning opens the page that settles it** (`core/warn.py`, `SETTLED_ON`), for administrators: the tank's, the window, the waits, the budget, the tariff or the zone's own. The coverage's opens the window, or the tank when only the tank falls short. A flow that changed and a silent meter have no button: there is nothing to set.
- **Save is always there,** with nothing typed too: saving the tank's page is how a level sensor ignored since Tank full is used again (F-071).
- **A number the browser can't read** is sent as such and refused with the integration's own words, never taken as empty.
- **The entity picker is Home Assistant's** (`ha-selector`). It isn't a public interface, so it was tried first in a real Home Assistant, 2026.10.0, 2026.11.0 and 2026.12.3 (the newest): it comes with Home Assistant's frame, which loads before any panel, also when the panel is opened by its address. So no loading trick is used (the known one, `loadCardHelpers`, exists only once a dashboard was opened). Were it gone one day, a plain list of the same entities takes its place. One that is there and fails inside isn't noticed: the manual sends to Configure then. Rejected: guessing it from a picker that draws nothing for some seconds (it loads its parts as needed, so a slow connection looks the same, and one that draws but doesn't choose would still pass); only a list of our own, without names, icons and search.
- **The page outlives a save.** A save reloads the integration, and an unload used to take the panel out of the sidebar, so Home Assistant threw the open page away. Now a reload changes nothing in the sidebar; the page goes when the entry is removed or disabled, or can't start. Rejected: storing what is on the page in the browser and drawing it again.
- **Writer's defaults:** a page's entities are in a card of their own under its settings (first on the page that is mostly entities); the site's page, all advanced, says what is in use and that the switch shows the rest; the zones' order is changed one step at a time; the help also gives the range and the default; the plan is worked out when asked for, since it reads the forecast.

#### Permissions, phones, languages

- **Permissions:** the panel is open to every user, showing only the simple view; settings and debug, and their commands, need an administrator (D-45). Home Assistant does not limit the simple view's actions beyond that: it has no per-entity permissions to set. **Decided (D-47, D-56, D-47's revision of 2026-12-19):** the mode change is for administrators only; skip, pause, cut, tank full, budget care (No limit included) and force irrigate (its buttons and actions, the amount included) are for every user. The integration enforces the mode's check, because Home Assistant won't:
  - **The mode select** reads the calling user from the context Home Assistant sets on the entity for the call and refuses a user who is not an administrator.
  - **No user in the context** (an automation, or a script it starts): allowed; automations are written by administrators. A script a user runs from the UI carries that user and is checked.
  - **The panel** gets the user's admin flag with `sprink_o_matic/state` and hides the mode control from other users; the check in the integration is what counts.
- **Phones:** one column below 600 px; touch targets at least 44 px; no hover-only information; it works in the companion app, which shows the sidebar's panels.
- **Accessibility:** Home Assistant's components and theme colours; every bar has its numbers in text; labels on every control; keyboard order follows the page.
- **Languages:** English and Spanish (`es` and `es-419`), like the integration. The panel's own strings live with the integration's translations and are checked by the same test that checks the sentences exist in every language (D-45).

#### The owner's trial dashboard, mapped

The owner tried a dashboard tab of built-in cards with seven sections: tonight with the controls, last night, soil and money, a comparison with another integration, wind and gusts, the controller's limits and counters, and the trace. In the panel:

| Trial tab section | Panel |
|---|---|
| Tonight, the controls | Simple: tonight, zones, actions |
| Last night | Simple: last night; Debug: its trace |
| Soil and money | Simple: zones, this month, tank; Debug: balance, budget |
| Comparison with another integration | Not in the panel: a personal check, kept as a dashboard card |
| Wind and gusts | Debug: inputs (value, age, limit) |
| Controller limits and counters | Debug: inputs (the daily limits are not read: F-219 dropped, D-60) |
| Trace | Debug: tonight and last night as trees |

#### The manual

- A new page, "The panel", with a screenshot of each view; the pages on entities, the trace and dashboards say the panel shows the same, and keep their card examples for those who prefer cards.
- Settings stay documented once, in `manual/setup.md`; the panel's help texts are the short form of the same sentences, from the same translation keys.

#### Size and tests (estimates)

| Part | Code | Tests |
|---|---|---|
| Field metadata in the model, checks from it | ~150 lines Python | 15 |
| Websocket API and push of changes | ~250 lines Python | 20 |
| Panel registration, static files | ~40 lines Python | 3 |
| Simple view | ~700 lines TypeScript | 15 |
| Debug view | ~700 lines TypeScript | 10 |
| Advanced view (fields drawn from the list, preview, save) | ~1,200 lines TypeScript | 25 |
| Build, lint and test tooling, CI, release zip | config | CI |

#### Build order (decided, D-45)

1. **Field metadata in the model**, with the checks moved there. Useful on its own: it is what F-226's forms would need anyway.
2. **The websocket API, read side, and a read-only simple view with the everyday actions.** Can come early: it reads what the sensors already carry. It gives the owner's phone a clear page before Live.
3. **The debug view.** Before design E and blocks are built, so their nights can be checked by eye.
4. **The advanced view (settings)**, once the settings stop moving: after blocks, the window, design E and the supply are built (roadmap rows 5, 6, 8 and 10). Until then settings are edited as YAML or by F-226's forms.

- **Shows in:** the sidebar panel `Irrigation`; websocket commands `sprink_o_matic/*`; the manual's [panel page](../manual/panel.md).
- **Tests:** `ha/test_panel.py`, `ha/test_panel_settings.py`, `ha/test_warnings.py`, `core/test_view.py`; `frontend/test/panel.spec.ts`, `frontend/test/pages.spec.ts` (addresses, Back, the arrow, a reload, dialogs), `frontend/test/debug.spec.ts` and `frontend/test/settings.spec.ts` (what `ha/test_panel_settings.py` records of the commands' real answers) in a browser, in English and Spanish, at phone and desktop widths. Tried by hand in a real Home Assistant, the oldest and the newest supported; not part of CI.

#### Risks

- **Home Assistant's frontend moves.** The panel uses Home Assistant's own components (`ha-card`, `ha-form` and others), which are not a stable public interface; an update can break them. Both named integrations live with this. Mitigation: use as few as possible, pin the minimum version, and test the built panel against the lowest and the newest supported Home Assistant in CI.
- **Caching.** Browsers and the companion app keep old scripts; a new release must load the new one. Mitigation: the version and file time in the script's address, as both named integrations do.
- **A second toolchain.** Contributors need Node.js for the panel. Mitigation: the Python side never needs it; the two workflows that build the release zip build the script.
- **Where the script is built.** Two workflows make the release zip, `publish.yml` and `prerelease.yml`; both build it before "Create release zip", and `panel.yml` builds and tests it on every change.
- **An install without the built script.** A copy taken from a branch or with git has no built script. The integration then skips registering the panel, logs why and raises a repair; the sensors, entities and Configure work as before.
- **Two ways to change a setting** (panel and Configure) could drift. Mitigation: one field list and one set of checks (`core/fields.py`, `settings_edit.py`); Configure's forms generated from it (D-45).
- **An undocumented translation category.** `config_panel` exists in Home Assistant's code ([hassfest](https://github.com/home-assistant/core/blob/dev/script/hassfest/translations.py), [frontend](https://github.com/home-assistant/frontend/blob/dev/src/data/translation.ts)) but not in its developer docs, and no custom integration was found using it. Fallback: the panel bundles its own English and Spanish files, as Alarmo does (D-45).
- **Settings while a night runs.** Saving reloads the integration, as Configure does. Mitigation: the save button says so while a night is running, and asks to confirm.
- **Scope creep.** A panel invites features. Mitigation: each view has the list above and nothing more until the owner adds to it.
