# The panel's UX protocol

The rules every page of [the panel](manual/panel.md) follows (D-71). A change to the panel is reviewed against them, and says which it touches. A page that must break one says so here, with the reason. The decisions behind it, with what was rejected, are in [D-71](DESIGN.md#d-71-a-ux-protocol-for-the-panel-on-home-assistants-own-elements-choices-that-explain-themselves).

## In ten lines

1. **Looks like Home Assistant:** its own elements and theme; ours only where it has none.
2. **Tabs for the main pages,** at the bottom on a phone. Every page has an address. Back goes up, and from Home out.
3. **Help is in view:** a line under every title and field; anything longer opens at the bottom of the page. No "?" and no hover hints.
4. **A choice says what each option does,** and nothing changes until Save. Save is enough, but for the mode and No limit.
5. **Every action has a place:** a title, a line on what it does, then its button. Skip and Pause act at once; the others ask.
6. **A page that asks for a decision shows what it depends on:** tonight's plan, the tank, what is limiting, and what the mode makes of it.
7. **State is never hidden,** and a colour has one meaning: green fine, amber waiting, red wrong, grey off, always with its words. Every sentence about a night says if it is a dry run or Off; problems, unknown values, estimates, loading and empty lists each have one look. An estimate's is "about" ("unos") before the figure, everywhere; before a percent, Spanish says "cerca del".
8. **Plain words, in every language:** a label is a statement or a question; one word for each thing; units always.
9. **Phone first, and for everyone:** one column, big targets, no hover, keyboard, screen reader, contrast.
10. **Everyone sees the state; administrators also see what changes it for good.** What you may not do is absent or says why.

## 1. Looks like Home Assistant

- When Home Assistant has an element for the job, then use it. Colours, type and spacing come from its theme variables, never from a fixed value, so the user's theme applies, light or dark.
- Never style the inside of one of its elements, only its documented variables.
- Every one of them is drawn by `frontend/src/ha.ts` (a line of text to type in: `numbers.ts`), never by a page.

| Job | Element |
|---|---|
| The page's frame: title, menu, arrow and the main tabs | `hass-tabs-subpage`, the frame of Home Assistant's own settings. It leaves room for a phone's own bars, so the panel is registered with `handle_safe_area`: else Home Assistant leaves it too |
| Tabs inside a page (Debug), or of a tab with two pages (Settings and Simulator) | `ha-tab-group`, `ha-tab-group-tab` |
| Card | `ha-card` |
| List of pages | `ha-list-base`, `ha-list-item-button` |
| On or off | `ha-settings-row` with `ha-switch` |
| A number, a line of text | `ha-input` |
| Any other field: a time, an entity, a list, an object | `ha-selector` |
| Explained choice | `ha-selector`, `select` in `box` mode: each option with its description |
| More, details | `ha-expansion-panel` |
| Buttons, icons | `ha-button`, `ha-icon-button` |
| Alerts, warnings, notes | `ha-alert` |
| Questions | `ha-adaptive-dialog` with `ha-dialog-footer` (a sheet from the bottom on a phone) |
| A chart | `ha-chart-base`, lines only: it has no scatter or area of its own. With names on its axis it leaves out the dots with no name under them, unless `showAllSymbol` is set |
| Loading | `ha-spinner` |
| "Saved." | Home Assistant's toast (the `hass-notification` event) |

**Ours, and why:**

- **The bars** (deficit, cost, tank): Home Assistant has none that a panel can use. `ha-bar` and `ha-gauge` aren't loaded.
- **How a number is read.** Home Assistant's number selector leaves "1,5" to the browser, which may make it 15. The field is its `ha-input`, as text, and the panel reads the number: a point or a comma, and what could be two numbers is refused.
- **The tariff's rows and the twelve monthly numbers:** no selector takes them. Their inputs and buttons are Home Assistant's.
- **The night's timeline and a zone's week** (D-73): a few boxes and icons in its colours. A chart would be heavier and say less.
- **The debug tables and the simulator's:** plain tables in its colours. In the simulator's, a row's name goes above its values when the card is narrower than 340 px (430 px with the budget care in three columns), and a value that isn't today's has a colour, heavier type and a word for a screen reader (D-81). Today's column is dimmed.
- **A date** (the simulator's): the browser's own field. Home Assistant's takes no first and last day, and here a day outside them must not be offered.

### What this relies on, and when it goes missing

Home Assistant's contributor docs advise against this: it has no public library of components for custom pages, and its elements "can change in any release" [1]. The owner chose its look and its elements over that (D-71). The price is that an update can break a page, so:

- **What is relied on is a list:** each element and the properties set on it, `RELIED` in `frontend/test/elements.ts`. A test fails when the panel uses an element that isn't in it.
- **All of them are there before the panel draws,** also when the panel is the first page opened: checked in 2026.11.0 and 2026.12.3.
- **When one is missing,** then a plain HTML stand-in in Home Assistant's colours takes its place, and the browser's log says so once. The panel stays usable. The entity picker's is a plain list.
- **Every browser test runs twice:** with copies of the elements, and with none of them.
- **The copies can be wrong, so a real Home Assistant is asked too,** before each release and when a version of Home Assistant comes out: `npm run test:real` ([how](../CONTRIBUTING.md#the-panel)). It checks each element and property, and the panel's pages on a phone and a computer.
- **Not covered:** an element that is there and changes how it behaves shows only in that run, or to a user.

## 2. Finding the way

- Main pages are tabs: Home, Last night, Costs, Tank, Settings. A tab that has nothing for this user or this garden isn't drawn.
- **On a phone the tabs are a bar at the bottom, each an icon with its name,** as in Home Assistant's settings. On a wide screen they are in the bar at the top, in the title's place. The same element does both.
  - *Rejected by the owner:* a row at the top that slides sideways, as in Home Assistant's developer tools. It hid the last tabs, and is far from the thumb.
  - A name too long for its place is cut with "…", as Home Assistant's own; the icon and the full name for a screen reader stay. So a tab's name is one short word where the language has one.
- Any other page is under one tab, which stays marked. It has the arrow, its title, and one way in.
- **Settings has two tabs inside,** the settings and the simulator (D-81): with them on the page, the simulator has no arrow. A page of the settings has the arrow and no tabs.
- Every page has an address that opens it directly. An address never changes meaning, and an old one still works.
- Back and the arrow go one page up. From any tab, Back is Home, and from Home it leaves the panel.
- An open question closes first on Back.
- What was typed and not saved survives going anywhere in the panel, and its tab says so. Home Assistant asks "save or discard?" on leaving [8]; keeping it needs no question.

## 3. Help

- **Every page of the settings** starts with a line, three at most, on what it is for. The list of pages shows the same line under each name.
- **Every field** has its help under it, in view: one short sentence on what it does, then its limits and what empty means, with the value ("Empty: 20 mm").
- **What needs more** goes in "More about this page", closed, at the bottom, with a link to the manual. There is none where the line is enough.
- **An error takes the help's place** under its field until it is solved [5].
- **Never** a "?", a tooltip, or anything that needs hover or a tap to know what a field does [11]. An icon alone still has its name for a screen reader. (A tooltip that repeats what a press shows is another thing: 9.)
- **Rarely used settings** show with one switch, **Advanced**, at the top of the page: Home Assistant's own switch, the same on every page, remembered by the browser. Under it is a line saying what it shows and, while it is off, how many of them were changed.
  - *Rejected by the owner:* a closed "Advanced" part at the end of each page ("I like the advanced switch").
- Pages are data, beside the list of fields (`PAGES` in `core/fields.py`), and their texts are in the message tables. A test fails for a page without its line, or a field without its help, in any language.

## 4. Choices and Save

- **A choice of a few** shows the current value and **Change**. It opens in place: each option with a line saying what it does. Nothing changes until Save; Cancel closes it.
- **Save is the confirmation.** A choice explained this way needs no second question, except where a wrong one costs most: any change of mode, and No limit, which takes the money's limits away.
- **The explanations are true for this garden:** when an option changes nothing with the present settings, then its line says so.
- **On or off** is a switch whose label is true when on ("The house also draws from the tank"). Home Assistant's switches act at once [6]; on the settings pages they wait for Save, and the bar below says so.
- **Options that explain themselves** (a weekday, sunrise or sunset) stay a plain list; so do many options [7].
- **Settings wait for Save.** While something isn't saved, a bar with Save, Discard and See tonight's plan stays at the bottom.
- **Refused:** the message is at the field, and the bar says that something is marked.
- **Saved:** a toast. A toast never carries an error or anything needed later [10].

## 5. Actions

- An action is in a section with a title, one line on what pressing it does, and what it would do now if that is known. Never a lone button.
- A button is named by its verb: "Cut", "Save", "Change". Never "OK" or "Yes".
- **At once, without a question:** Skip tonight, Pause, and what undoes them (D-57). **With Save alone:** budget care, but for No limit (4). **Every other press asks,** a change of mode always, but not dismissing a warning or restoring one, which change nothing that waters.
- The question's title is the question ("Change to Live?"), its text says what will happen, and its buttons are the action's name and Cancel [8]. Where what is asked is itself ending or cancelling a watering, the second is **Go back**: "Cancel" there could mean either (D-88). Its title fits one line, which Home Assistant cuts with no sign of it: say there what is asked, and the rest in the text.
- **Kept apart from Home Assistant's way:** it doesn't ask before what can be undone, and offers Undo instead [8]. Here a press can open a valve or spend money, and the owner wants the question.
- After Save on a settings page it asks only when saving has a consequence beyond the setting: it is watering, a force is set (D-68). Applying a trial of the simulator always asks, with each value now and the new one (D-82).
- One main button to a section. What takes something away is in the danger colour.
- A refused action stays in view, disabled, with the reason beside it.

## 6. Decisions keep their context

- When a page asks for a decision, then what the decision depends on is on that page, up to date, above the choice.
- **The Tonight card** on a page that asks for a decision is one component: what the night is doing, the plan for each zone with its deficit (once: "not needed (3 mm to spare)" has it), what limits it and the tank's litres.
- **Home has its parts apart** (D-73), in this order, and none repeats another:
  1. **The banner,** always there: how it is, and what happens tonight.
  2. **The figures,** up to four, chosen in the settings: what limits tonight, the water planned, the last rain and the last watering, unless changed (D-95).
  3. **The warnings,** each with its button.
  4. **Tonight,** a line for the window, each zone and the cost. Its timeline is a press away, and has only the times.
  5. **The zones,** each with its state, its deficit, its last watering and its last days, with how many they are. The chart of them all is a press away.
  - *Corrected 2026-12-24 (the owner's):* until 2026.12.6 the Tonight card was the same here, with the limits and the tank in it. The tank is now a figure to choose.
- **Home has no mode to change:** that is in Settings. In Off and Dry run the banner is the mode, by its name and in grey, always, before, during and after a night, with what the night would be. In Live it says nothing of the mode, because the plan is then what will happen.
- **Force** says first what forcing does in the mode there is ("Dry run: forcing waters on paper only."). Then it has the card above the four ways to force, each with what it gives, what it costs and what goes past the budget. Each way's own page keeps it above "With this".
- **Budget care** has tonight's limit beside it.

## 7. State

**A colour has one meaning in the whole panel** (D-73), from the theme:

| Tone | Means | Variable |
|---|---|---|
| Green | Fine: nothing to do | `--success-color` |
| Amber | Due or waiting: it will be seen to, or look when you can | `--warning-color` |
| Red | Wrong, or it won't happen and should | `--error-color` |
| Grey | Paused, off, or on paper only; for a past day, also that nothing was needed or nothing is known | `--state-inactive-color` |

- **What takes it:** the thing's own mark (a zone's bar, a banner's edge and icon, a day's icon). Never the text, which keeps the text's colour.
- **The words are always beside it,** and say the same without the colour.
- **Green is never above something that isn't fine,** and one list decides it: `core/fine.py` has every reason why tonight, or a zone, isn't fine (an alert, a warning, a plan that failed or is old, an input that can't be read, a limit exceeded, a pause, a night that was stopped, a value not known). The banner is green only when the list is empty, and a zone's colour comes from the same list. A new thing that can go wrong goes in it; an alert, a stop or a verdict it doesn't know counts as not fine.
- **Three to one:** a mark has at least that contrast with the card in the default light theme [4]. The theme's green, amber and grey are paler than that (amber 1.96 to 1, grey 2.68), so each is mixed with the text's colour until it is enough (`frontend/src/home.ts`). A theme's own colours still show through.
- **A bar that says no state** (the cost, the tank) keeps the theme's main colour, and so do buttons.
- **A series in a chart isn't a state:** it takes the theme's chart colours (`--color-1`, …), and its own dashes and dots.
- **A past day is one mark,** an icon and a colour, one shape for each thing that can happen: watered, on paper, rained, waited, problem, nothing needed, paused, no record. Pressed, it is said in a sentence under the row; a screen reader has it all along. When several things happened, the mark is what was done, else what went wrong, else what the zone waited for, else the rain, and the sentence has them all. A watering cut short keeps its drop, in the colour of what cut it.
- **A simulated night** has the same marks, by its one reason for the whole garden (D-79), in a calendar with their key under it (D-83). The calendar is one stop of the Tab key, and the arrows go inside it.
- **No record isn't "nothing happened":** it has a mark of its own.

| State | Looks like |
|---|---|
| How it all is | The banner, first on Home |
| Mode | In Settings only, to read and to change. Elsewhere, sentences say what it makes of a night: the banner's on Home, what forcing does on its pages, "A dry run: no valve opened." on Last night |
| Something is wrong now | On Home, the banner, in red. On another page, an error alert at the top |
| Something to look at | Warning alert, with its button |
| Good to know | Info alert |
| Estimated | "about" before the figure ("unos" in Spanish, "cerca del" before a percent), and what it is worked out from once on each card, right under the first figure of the money (D-76): the reason, never a definition of the word. It goes on what is worked out and not read: litres, money, and the minutes and L/min got from them. Each figure has its own, and a total has it when any part of it is. A limit, a setting or an amount to give has none, nor the deficit's millimetres, which its name says are counted; nor has a 0 or an unknown. In a table it goes once, in the row's name ("Water, about"). No other mark: no "~", no "(estimated)" (D-74) |
| Unknown | "—" or why, in words. Never 0, never an empty space: a tank whose level was never known has no bar |
| Nothing yet | A sentence: "No night yet." |
| Loading | A spinner, with its text |
| Failed | An error alert with the reason |
| Connection lost | A warning alert; what is shown stays, and every press that Home Assistant must take is disabled, in Settings and Debug too. A press already sent, with no answer: it says that it isn't known whether it was done, never that it failed. What was being read is asked again once it is back (D-85) |

Colour never says it alone: an icon or a word does too.

## 8. Words

- Plain words, short sentences, the active voice [13]. "You" in English; in the panel's Spanish, `vos`. Sentence case.
- A label is a statement or a question a person can answer. It is written in each language, not translated word for word.
- **A pass is the watering between two rests** ("pasada", "descanso"), by one zone or several one after another: never "block", "round" or "soak", "bloque", "tanda" or "remojo". What a zone counts for on a short night is its **importance** ("importancia"): never "weight", "peso" (D-74).
- One word for each thing, everywhere (in Spanish, money is "dinero", never "plata", and the page on it and the water is "Costos"; Home Assistant's own words where it has one, but for our settings: they are "Ajustes", and "Configuración" is only its menu): the same in the panel, Configure, the messages and the manual.
- **What a zone's soil lacks is its deficit** ("Déficit" on screen in Spanish, "déficit hídrico" where it is explained): never "dryness", "sequedad". A zone "waters tonight" or "doesn't water tonight" ("Riega esta noche"), and what holds it is said ("Waits for the wind"): never "due", "le toca".
- **A deficit is never a bare negative** (D-94): with water to spare it says so, "3 mm to spare", "sobran 3 mm". The words come ready from the integration (`messages.deficit`). Only the chart's scale goes under 0%, and it says what that is.
- **What is over is told in the past** (D-75): "not needed" tonight, "wasn't needed" last night. It is one sentence in the tables with both, `[no hace falta|no hizo falta]`, and `Past` picks the second, so a reason can't have one tense without the other.
- A setting's code (`budget.spread`) is never shown.
- "Optional" isn't written; what is required has an asterisk, as in Home Assistant.
- Every number, sum of money, percentage, date and time as Home Assistant writes it for this user, with the unit, in the integration's sentences too. Only `frontend/src/format.ts` writes them (D-90). Litres first, minutes after them.

## 9. Phone first, and for everyone

- Drawn for 320 px in one column first. Settings are one column, 720 px wide at most [2]. The simulator's form too; its table and the trials kept are side by side when each has 380 px.
- Nothing needs hover, a long press or a drag. **Hover may only repeat** what a press shows and a screen reader is told, word for word, as a day's mark does (D-75). Then the keyboard's focus shows it too, a press or Escape closes it, and a tap doesn't open it beside what the tap shows. It is Home Assistant's tooltip (`told` in `frontend/src/ha.ts`), never on a control's only explanation.
- Targets are the size Home Assistant gives its own [3], or larger.
- Every control has a name, and every page one main heading. Focus is visible, and returns to where it was when a question closes.
- Everything works with the keyboard. What changes by itself is announced.
- Text contrast is at least 4.5 to 1 [4]. Text uses the theme's text colours, never its primary or warning colour: in the default light theme those are too pale for text [3].

## 10. Who sees what

- Everyone sees the state and may do the everyday actions. Settings, the mode, debug and dismissing warnings are for administrators.
- What a user may never do isn't drawn, or says why. What they can't do now is drawn, disabled, with the reason.
- The integration refuses what a user may not do, whatever the panel draws.

## References

Home Assistant's contributor docs, and the web's accessibility standard, read on 2026-12-24. They say nothing on how many tabs, Back between tabs, or Save against at once for a whole page: there this protocol decides.

1. Custom UI, which tools to use: <https://contributors.home-assistant.io/frontend/custom-ui/#which-tools-to-use>
2. Layout: <https://contributors.home-assistant.io/design/foundations/layout/>
3. Accessibility: <https://contributors.home-assistant.io/design/foundations/accessibility/>
4. WCAG 2.2: <https://www.w3.org/TR/WCAG22/>
5. Forms: <https://contributors.home-assistant.io/design/patterns/forms/>
6. Switch: <https://contributors.home-assistant.io/design/components/switch/>
7. Select box: <https://contributors.home-assistant.io/design/components/select-box/>
8. Confirmations and undo: <https://contributors.home-assistant.io/design/patterns/confirmations/>
9. Loading: <https://contributors.home-assistant.io/design/patterns/loading/>
10. Errors: <https://contributors.home-assistant.io/design/patterns/errors/>
11. Tooltip: <https://contributors.home-assistant.io/design/components/tooltip/>
12. Expansion panel: <https://contributors.home-assistant.io/design/components/expansion-panel/>
13. UI text: <https://contributors.home-assistant.io/design/ui-text/>
