// The Sprink-O-Matic sidebar panel (F-232, D-45, D-57, D-70, D-73): a tab for each of its main pages. Home is short (how
// it is, its figures, tonight, the zones, "Force…"); last night, the costs, the tank and, for administrators, the settings have a
// tab each; the other pages are under one of them. Every word, figure and press comes ready from the integration
// (core/view.py); the page only draws them and does what a press says: at once, after a question, or on
// its own page (D-57). Its look and its rules are docs/UX.md's; every element of Home Assistant's comes through ./ha.

import {LitElement, css, html, nothing, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {ENGLISH, about, day, decimal, localeOf, number, say, share, time, when, written, type Locale, type Vars, type Words} from "./format";
import {alert, button, card, dialog, elements, failure, frame, links, lost, more, options, spinner, tabs, type Kind, type Note} from "./ha";
import {banner, figures, glance, row, timeline, toned, week} from "./home";
import {PAGES} from "./icons";
import {numeric, type Typed} from "./numbers";
import {SETTINGS_PAGES, type Draft} from "./settings";
import {nothingKept} from "./simulator";
import {shared} from "./styles";
import {PANEL_VERSION, type Action, type ForceChoice, type Hass, type Host, type Money,
  type NightLimit, type Picker, type Probes, type Question, type Route, type ShortNight, type Tank, type Tone, type View, type Water,
  type Zone} from "./types";
import "./debug";
import "./week";

const TABS = ["home", "last_night", "costs", "tank", "settings"] as const;
type Tab = typeof TABS[number];
/** The other pages, each with the tab it is under. */
const UNDER = {force: "home", dismissed: "home", debug: "settings", simulator: "settings"} as const;
/** The older address of a page: it still opens it (D-72). */
const RENAMED: Record<string, Tab> = {money: "costs"};
/** The pages with pages of their own under them, `/<name>/<key>`. */
type Under = "force" | "settings";
type Page = {name: Tab | keyof typeof UNDER} | {name: "under"; above: Under; key: string};

/** A page's address under the panel's own, and the page at an address (one it doesn't have: the first page). */
const address = (page: Page): string =>
  page.name === "home" ? "" : page.name === "under" ? `/${page.above}/${page.key}` : `/${page.name}`;

function pageAt(path: string): Page {
  const [name, key, zone] = path.split("/").filter(Boolean);
  if (key && (name === "force" || name === "settings" && SETTINGS_PAGES.includes(key))) {
    return {name: "under", above: name, key: name === "settings" && key === "zones" && zone ? `${key}/${zone}` : key};
  }
  return {name: [...TABS, ...Object.keys(UNDER) as (keyof typeof UNDER)[]].find((p) => p === name) ?? RENAMED[name] ?? "home"};
}

const isTab = (page: Page): page is {name: Tab} => (TABS as readonly string[]).includes(page.name);

/** The page above one under a tab; above a tab's own, the first page. */
function above(page: Page): Page {
  if (page.name === "under") return page.key.includes("/") ? {...page, key: page.key.split("/")[0]} : {name: page.above};
  return {name: isTab(page) ? "home" : UNDER[page.name as keyof typeof UNDER]};
}

const tabOf = (page: Page): Tab => isTab(page) ? page.name : tabOf(above(page));

const DIALOG = "sprink_o_matic_dialog";                   // marks the history entry of an open dialog

const AMOUNT_WAIT_MS = 600;       // the figures for an amount are asked once typing stops: each reads the forecast
const RETRY_MS = 15_000;          // a subscription refused (nothing loaded yet) is tried again

/** The settings typed and not saved, by page. Not the element's: Home Assistant takes it off when another of its pages
 * is opened, and what was typed must not go with it. They last until the browser loads the page again. */
const drafts = new Map<string, Draft>();
/** And what the simulator has: the days and settings typed, and its results. */
const simulated = nothingKept();

export class SprinkOMaticPanel extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({type: Boolean}) narrow = false;
  @property({attribute: false}) route?: Route;            // Home Assistant's: the address says which page shows

  @state() private view?: View;
  @state() private words: Words = {};
  @state() private page: Page = {name: "home"};
  @state() private error: Note | null = null;
  @state() private named: string | null = null;           // the setting the address names (?show=)
  @state() private tabs: Tab[] = [];                       // as last seen: the view has none while it reloads
  @state() private unsaved = drafts.size > 0;              // something typed in the settings isn't
  @state() private asking: (Question & {then: (yes: boolean) => void}) | null = null;
  @state() private choosing: {name: string; value: string} | null = null;     // the choice open, and what is marked in it
  @state() private picked: {zone: string; day: string} | null = null;         // the day of a zone's week that is said
  @state() private history = false;                        // the chart of the last days is open: only then it is read
  @state() private busy = false;
  @state() private amount: Typed = null;
  @state() private asked: ForceChoice | null = null;       // the chosen choice's figures for the amount typed
  @state() private lost = false;                           // the websocket to Home Assistant is down

  private locale: Locale = ENGLISH;
  private started = false;                                 // with a language: Home Assistant is there
  private unsubscribe?: () => Promise<void> | void;
  private retry?: number;
  private amountTimer?: number;
  private amountAsk = 0;
  private run = 0;
  private connection?: Hass["connection"];
  private opener: HTMLElement | null = null;               // what had the focus before a dialog opened
  private popping = false;                                // a step back of our own is under way: popstate ends it
  private next?: () => void;                              // and where to go once it has ended
  private readonly onReady = () => { this.stop(); void this.start(); };         // `lost` until it has its view again
  private readonly onDisconnected = () => { this.lost = true; };
  /** Back over an open dialog closes it, and only it. */
  private readonly onPop = () => {
    this.named = new URLSearchParams(location.search).get("show");
    if (!this.popping && !history.state?.[DIALOG]) this.dismiss();
    this.popping = false;
    this.dialogEntry();
    const {next} = this;
    this.next = undefined;
    next?.();
  };
  /** A notice's button (F-230: the money is gone) opens the panel at ?page=force: the force page's older address. */
  private readonly onLocation = () => {
    const search = new URLSearchParams(location.search);
    this.named = search.get("show");
    if (this.route && search.get("page") === "force") this.go({name: "force"}, true);
  };
  // ---- life cycle --------------------------------------------------------------------------------------

  disconnectedCallback(): void {
    super.disconnectedCallback();
    window.removeEventListener("popstate", this.onPop);
    window.removeEventListener("location-changed", this.onLocation);
    this.popping = false;
    this.next = undefined;
    this.watch(undefined);
    this.stop();
    this.forget();
  }

  connectedCallback(): void {
    super.connectedCallback();
    window.addEventListener("popstate", this.onPop);
    window.addEventListener("location-changed", this.onLocation);
    this.onLocation();
    if (this.hass) this.watch(this.hass.connection);
    if (this.hass && this.started && !this.unsubscribe) void this.start();    // back after being taken off
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("route") && this.route) this.show(pageAt(this.route.path));
    if (changed.has("hass") && this.hass) {
      if (this.isConnected) this.watch(this.hass.connection);
      const locale = localeOf(this.hass, this.locale);
      if (!this.started || locale !== this.locale) {
        this.started = true;
        this.locale = locale;
        this.stop();
        void this.start();
      }
    }
  }

  /** Home Assistant's socket resubscribes by itself after a reconnect, but drops a subscription the server
   * refuses (Sprink-O-Matic not set up yet after a restart): so the page starts again on "ready" itself. */
  private watch(connection: Hass["connection"] | undefined): void {
    if (connection === this.connection) return;
    this.connection?.removeEventListener?.("ready", this.onReady);
    this.connection?.removeEventListener?.("disconnected", this.onDisconnected);
    this.connection = connection;
    connection?.addEventListener?.("ready", this.onReady);
    connection?.addEventListener?.("disconnected", this.onDisconnected);
  }

  protected updated(changed: PropertyValues): void {
    if (changed.has("asking")) this.dialogEntry();         // the first time too: after a reload
    if (changed.get("lost")) this.again();
    if (changed.has("page") || changed.has("tabs")) {
      this.renderRoot.querySelector(".tabs [aria-current]")?.scrollIntoView({block: "nearest", inline: "center"});
    }
  }

  private async start(): Promise<void> {
    const hass = this.hass;
    if (!hass || !this.isConnected) return;
    const run = ++this.run;                               // a later start or a stop makes this one stale
    const {language} = this.locale;
    try {
      const words = await hass.callWS<Words>({type: "sprink_o_matic/words", language});
      if (run === this.run) this.words = words;
    } catch {
      if (run === this.run) this.words = {};              // the view still says itself; the headings show keys
    }
    if (run !== this.run) return;
    try {
      const unsubscribe = await hass.connection.subscribeMessage<View>(
        (view) => {
          if (run !== this.run) return;
          if (view.decimals !== this.locale.decimals) this.locale = {...this.locale, decimals: view.decimals};
          this.view = written(view, this.locale);
          if (view.loaded) {
            const has = {home: true, last_night: view.last_night !== undefined, costs: !!view.water, tank: !!view.tank,
                         settings: !!view.admin};
            this.tabs = TABS.filter((tab) => has[tab]);
          }
        }, {type: "sprink_o_matic/subscribe", language});
      if (run !== this.run) {
        void Promise.resolve(unsubscribe()).catch(() => undefined);
        return;
      }
      this.unsubscribe = unsubscribe;
      this.lost = false;
      this.error = null;
    } catch (err) {
      if (run !== this.run) return;
      this.view = {version: PANEL_VERSION, loaded: false};
      if (!lost(err)) this.lost = false;
      if ((err as {code?: string})?.code !== "not_loaded") this.error = failure(this.t, err);
      this.retry = window.setTimeout(() => { this.retry = undefined; void this.start(); }, RETRY_MS);
    }
  }

  private stop(): void {
    this.run++;
    if (this.retry) window.clearTimeout(this.retry);
    this.retry = undefined;
    const unsubscribe = this.unsubscribe;
    this.unsubscribe = undefined;
    if (unsubscribe) void Promise.resolve(unsubscribe()).catch(() => undefined);
  }

  // ---- words and presses -------------------------------------------------------------------------------

  private readonly t = (key: string, vars: Vars = {}): string =>
    say(this.words, `page.${key}`, vars, this.locale);

  /** Of a press: without an answer nobody knows whether it was done. */
  private failed(err: unknown): void {
    this.error = failure(this.t, err, "failed", this.t("lost_done"));
  }

  /** A press, as its data says: at once, or after its question; one that asks "page" is only on its own page (D-57).
   * True once it is done. `yes`: its button's name in the question, when the press's own wouldn't say it. */
  private async press(action: Action, yes = action.label): Promise<boolean> {
    if (action.refused || this.busy) return false;
    if (action.asks === "question"
        && !await this.ask({title: action.ask ?? action.label, says: [action.confirm ?? ""], yes, no: action.no})) return false;
    return this.call(action);
  }

  private async call(action: Action): Promise<boolean> {
    if (!this.hass) return false;
    this.busy = true;
    try {
      await this.hass.callService(action.call.domain, action.call.service, action.call.data);
      this.error = null;
      return true;
    } catch (err) {
      this.failed(err);
      return false;
    } finally {
      this.busy = false;
    }
  }

  /** A question in a dialog of its own: true once answered yes, false however else it closes, or when the panel was
   * left before it came (nobody would see it, and its history entry would be one Back that does nothing). */
  private readonly ask = async (question: Question): Promise<boolean> => {
    if (!this.isConnected) return false;
    this.keepFocus();
    return new Promise((then) => { this.asking = {...question, then}; });
  };

  private answer(yes: boolean): void {
    const asking = this.asking;
    this.asking = null;
    this.close();
    asking?.then(yes);
  }

  /** A dialog takes the focus, and gives it back to what had it before the first one opened. */
  private keepFocus(): void {
    if (this.opener) return;
    let at = (this.renderRoot as ShadowRoot).activeElement;
    while (at?.shadowRoot?.activeElement) at = at.shadowRoot.activeElement;       // in a view of its own
    this.opener = at as HTMLElement | null;
  }

  private close(): void {
    if (this.asking) return;
    const opener = this.opener;
    this.opener = null;
    if (opener) void this.updateComplete.then(() => { if (!this.asking) opener.focus?.(); });
  }

  /** Whatever dialog is open is closed, unanswered. */
  private dismiss(): void {
    this.answer(false);
  }

  /** An open dialog has a history entry of its own, as Home Assistant's have, so that Back closes it first:
   * added when it opens, stepped back over when it closes any other way or is found with no dialog open. */
  private dialogEntry(): void {
    if (this.popping) return;                             // onPop comes here again
    const open = !!this.asking;
    const here = !!history.state?.[DIALOG];
    if (open && !here) history.pushState({[DIALOG]: true}, "");
    else if (!open && here) {
      this.popping = true;
      history.back();
    }
  }

  /** To another page, through Home Assistant's own navigation (`ha-panel-custom`): `route` then follows. After a
   * step back under way (a dialog just answered), which would else step back from the page gone to. */
  private go(page: Page, replace = false): void {
    if (this.popping) {
      this.next = () => this.go(page, replace);
      return;
    }
    void (this.parentElement as Host | null)?.navigate(`${this.route?.prefix}${address(page)}`, {replace});
  }

  /** The page the browser is on: `page` follows it only once Home Assistant has passed the new `route` on. */
  private get here(): Page {
    return pageAt(location.pathname.slice(this.route?.prefix.length));
  }

  /** The arrow: to the page above. A step back when that is where the person came from (Home Assistant writes
   * the entry behind as `from`), else in this one's place, so that Back never returns to the page just left.
   * With `tab`, on to that tab from there. */
  private up(tab?: Tab): void {
    if (this.popping) return;                             // pressed twice at once: one step, not two
    const to = above(this.here);
    if (history.state?.from === `${this.route?.prefix}${address(to)}`) {
      this.popping = true;
      if (tab) this.next = () => this.open(tab);
      history.back();
    } else this.go(tab ? {name: tab} : to, true);
  }

  /** A tab: it takes the place of the page shown, so that Back from any tab is the first page, and from there out
   * of the panel, however many were looked at. */
  private open(tab: Tab): void {
    const {here} = this;
    if (this.popping) this.next = () => this.open(tab);
    else if (here.name === tab) return;
    else if (here.name === "home") this.go({name: tab});
    else if (isTab(here) && tab !== "home") this.go({name: tab}, true);
    else this.up(tab);
  }

  private show(page: Page): void {
    if (address(page) === address(this.page)) return;
    this.page = page;
    this.dismiss();
    this.forget();
    this.choosing = null;
    this.error = null;
    this.renderRoot.querySelector("main")?.scrollIntoView();                // from its top, whatever it is that scrolls
  }

  private menu(): void {
    this.dispatchEvent(new Event("hass-toggle-menu", {bubbles: true, composed: true}));
  }

  /** No amount typed, and no answer for one still to come. */
  private forget(): void {
    window.clearTimeout(this.amountTimer);
    this.amountAsk++;
    this.amount = null;
    this.asked = null;
  }

  /** The amount typed, in mm: null when none is; NaN when it is not one the choice takes. */
  /** A figure with the mark of an estimate, when it is one. */
  private about(figure: string, estimated = true): string {
    return about(this.t, figure, estimated);
  }

  private typedMm(choice: ForceChoice): number | null {
    if (this.amount === null) return null;
    const mm = Number(this.amount);
    const limits = choice.amount;
    const onStep = limits && Math.abs(mm / limits.step - Math.round(mm / limits.step)) < 1e-9;
    return limits && Number.isFinite(mm) && mm >= limits.min && mm <= limits.max && onStep ? mm : NaN;
  }

  /** Force full with an amount: its figures, asked once typing has stopped (F-233). */
  private typed(choice: ForceChoice, amount: Typed): void {
    this.amount = amount;
    window.clearTimeout(this.amountTimer);
    const ask = ++this.amountAsk;
    this.asked = null;                                    // the figures shown are for no amount, or for this one
    const mm = this.typedMm(choice);
    if (mm === null || Number.isNaN(mm)) return;
    this.amountTimer = window.setTimeout(async () => {
      try {
        const got = await this.hass!.callWS<ForceChoice>(
          {type: "sprink_o_matic/force_figures", when: choice.when, amount_mm: mm, language: this.locale.language});
        if (ask === this.amountAsk && got.key === choice.key) this.asked = written(got, this.locale);
      } catch (err) {
        if (ask === this.amountAsk) this.error = failure(this.t, err);
      }
    }, AMOUNT_WAIT_MS);
  }

  /** Back: the figures of the amount typed, which may have been lost with the connection. */
  private again(): void {
    const {page} = this, choice = page.name === "under" && this.view?.force?.choices.find((c) => c.key === page.key);
    if (choice && this.amount !== null) this.typed(choice, this.amount);
  }

  // ---- drawing -----------------------------------------------------------------------------------------

  protected render(): TemplateResult {
    const title = this.words["page.title"] ?? "Sprink-O-Matic";
    const page = this.shown;
    const at = (to: Page) => `${this.route?.prefix}${address(to)}`;
    const places = this.tabs.map((tab) => ({key: tab, label: this.t(tab), icon: PAGES[tab],
      to: tab === "home" ? `${at({name: tab})}/${tab}` : at({name: tab}),            // none begins with another's
      mark: tab === "settings" && this.unsaved ? this.t("settings_unsaved") : null}));
    return html`${frame({title, narrow: this.narrow, tabs: places, current: tabOf(page), open: (tab) => this.open(tab as Tab),
        up: isTab(page) || page.name === "simulator" ? null : {label: this.t("back"), to: at(above(page)) || "/", go: () => this.up()},
        menu: {label: this.t("menu"), open: () => this.menu()}}, html`
      <main class=${tabOf(page) === "settings" && page.name !== "simulator" ? "narrow" : ""}>
        ${this.lost ? alert("warning", this.t("lost"), nothing, "lost") : nothing}
        ${this.error ? alert(this.error.level, this.error.says,
                             button(this.t("close"), () => { this.error = null; }, {kind: "text"}), "failed") : nothing}
        ${this.body()}
      </main>`)}
      ${this.asking ? this.question(this.asking) : nothing}`;
  }

  /** The page to draw: Home for one whose tab this view hasn't (no tank; the settings, not an administrator). */
  private get shown(): Page {
    return !this.tabs.length || this.tabs.includes(tabOf(this.page)) ? this.page : {name: "home"};
  }

  private body(): TemplateResult {
    const v = this.view, page = this.shown;
    if (!v) return spinner(this.words["page.loading"] ?? "…");
    if (v.version !== PANEL_VERSION) return alert("warning", this.t("too_old"));
    const under = page.name === "under" ? page : null;
    // Saving reloads the integration: the settings stay meanwhile, and say how it went.
    if (this.tabs.length && (under?.above ?? page.name) === "settings") return this.settingsPage(under?.key ?? null);
    if (this.tabs.length && page.name === "simulator") return this.settingsPage(null, true);
    if (!v.loaded) return alert("info", this.t("unloaded"));
    if (under?.above === "force") return this.choicePage(under.key);
    switch (page.name) {
      case "force": return this.forcePage();
      case "last_night": return this.lastNightPage();
      case "costs": return this.costsPage();
      case "tank": return this.tankPage();
      case "dismissed": return this.dismissedPage();
      case "debug": return this.debugPage();
      default: return this.home();
    }
  }

  // ---- the parts pages share (docs/UX.md, 4 to 6) --------------------------------------------------------

  private head(title: string, says?: string): TemplateResult {
    return html`<h2 class="page">${title}</h2>${says ? html`<p class="about">${says}</p>` : nothing}`;
  }

  /** A press as a button; a refused one is disabled with its reason beside it, never hidden. */
  private button(action: Action, kind: Kind = "plain", hold = false): TemplateResult {
    return html`<span class="pressing">${button(action.label, () => void this.press(action),
        {kind, disabled: !!action.refused || this.busy || this.lost || hold})}
      ${action.refused ? html`<span class="refused quiet small">${action.refused}</span>` : nothing}</span>`;
  }

  /** A choice that says what each option does: what is in use, and once opened the options. Nothing changes until Save,
   * and what the change asks is asked then. `note`: what all the options share. `beside`: what the choice depends on, or what it does right now. */
  private choice(name: string, title: string, hint: string, picker: Picker, note = "", beside: TemplateResult | typeof nothing = nothing,
                 ): TemplateResult {
    const {choices} = picker, open = this.choosing?.name === name, value = open ? this.choosing!.value : picker.value;
    const mark = (to: string) => { this.choosing = {name, value: to}; };
    const refused = choices?.find((c) => c.action.refused)?.action.refused;
    const save = async () => {
      if (await this.press(choices!.find((c) => c.value === value)!.action, this.t("change"))) this.choosing = null;
    };
    const says = html`<p class="lead">${picker.label}</p><p class="quiet">${picker.says}</p>`;
    return card(title, html`<p class="quiet">${hint}</p>${says}${beside}
      ${refused ? html`<p class="refused quiet small">${refused}</p>` : !choices ? nothing
        : more(this.t("change"), html`${note ? html`<p class="quiet note">${note}</p>` : nothing}${options({label: title, disabled: this.busy}, this.hass,
              choices.map((c) => ({value: c.value, label: c.action.label, says: c.says})), value, mark)}
            <div class="actions end">${button(this.t("cancel"), () => { this.choosing = null; }, {kind: "text"})}
              ${button(this.t("settings_save"), () => void save(),
                       {kind: "main", busy: this.busy, disabled: value === picker.value || this.lost})}</div>`,
            {open, opened: (now) => { if (now) mark(picker.value); else if (open) this.choosing = null; }})}`, `choice ${name}`);
  }

  /** What a decision depends on (docs/UX.md, 6), on a page that isn't Home: what tonight's plan is, what limits it, what
   * the tank has, and each zone's deficit. */
  private now(): TemplateResult {
    const v = this.view!, n = v.tonight;
    if (!n) return html``;
    const w = n.window;
    return html`${card(this.t("tonight"), html`
        ${w ? html`<p class="quiet">${w.problem ?? this.t("window", {start: time(w.start, this.locale), end: time(w.end, this.locale)})}</p>` : nothing}
        ${n.doing ? html`<p class="lead">${n.doing}</p>` : nothing}
        <ul class="plain">${(v.zones ?? []).map((z) => html`<li><b>${z.name}</b>${
          z.tonight ? `: ${z.tonight.says}` : ""}${z.tonight?.outside ? html` <span class="quiet">· ${z.tonight.outside}</span>` : nothing
          }${z.tonight?.says_deficit ? nothing : html` <span class="quiet">· ${z.deficit}</span>`}</li>`)}</ul>
        ${n.cost ? html`<p class="quiet">${this.t("cost", {cost: this.about(n.cost)})}</p>` : nothing}
        ${n.limit ? this.limit(n.limit) : nothing}
        ${v.tank ? html`<p class="quiet small tank">${this.t("tank")}: ${this.tankLevel(v.tank)}</p>` : nothing}
        ${this.cut()}`, "now")}`;
  }

  private cut(): TemplateResult | typeof nothing {
    const cut = this.view!.tonight?.cut;
    return cut ? html`<p class="quiet small">${this.t("cut_hint")}</p>
      <div class="actions">${this.button(cut, "danger")}</div>` : nothing;
  }

  /** The night on Home (D-73): a line for the window, each zone and the cost; when each waters, a press away. */
  private night(): TemplateResult {
    const v = this.view!, n = v.tonight;
    if (!n) return html``;
    const w = n.window, gives = (z: Zone) => {
      const at = z.tonight!;
      return html`${at.why === "water" && at.litres
          ? html`${this.t("row_zone", {minutes: at.minutes, litres: this.about(number(at.litres, this.locale), at.estimated)})}` : at.says}${at.outside ? ` · ${at.outside}` : nothing}`;
    };
    const window = w && !w.problem ? w : null;
    return card(this.t("tonight"), html`<ul class="rows">
        ${w ? row("window", this.t("row_window"), w.problem ?? `${time(w.start, this.locale)}–${time(w.end, this.locale)}`) : nothing}
        ${(v.zones ?? []).filter((z) => z.tonight).map((z) => row("zone", z.name, gives(z)))}
        ${n.cost ? row("cost", this.t("row_cost"), this.about(n.cost)) : nothing}</ul>
      ${n.limit?.reached ? alert("error", n.limit.reached, nothing, "reached") : nothing}
      ${n.litres === null ? nothing : more(this.t("plan_open"),
        timeline(window, n.passes, v.zones ?? [], n.under_way ? v.at! : null, this.t, this.locale), {name: "plan"})}
      ${this.cut()}`, "tonight");
  }

  private tankLevel(k: Tank): string {
    const capacity = number(k.capacity_l, this.locale);
    return k.level_l === null ? this.t("tank_unknown", {capacity})
      : this.t("tank_level", {level: this.about(number(k.level_l, this.locale), k.estimated), capacity});
  }

  /** Tonight's limit with its minutes, what set the night's room, and the absolute maximum (F-200, D-58). */
  private limit(l: NightLimit): TemplateResult {
    const litres = (x: number) => number(x, this.locale);
    const limit = l.off !== null ? this.t("night_no_limit", {why: l.off})
      : l.litres === null ? null
      : l.minutes === null ? this.t("night_limit", {litres: litres(l.litres)})
      : this.t("night_limit_min", {litres: litres(l.litres), minutes: l.minutes});
    const room = l.room_l === null ? this.t("night_room_open")
      : l.room_min === null ? this.t("night_room", {litres: litres(l.room_l), by: l.by})
      : this.t("night_room_min", {litres: litres(l.room_l), minutes: l.room_min, by: l.by});
    return html`<ul class="plain quiet small limit">
        ${limit ? html`<li>${limit}</li>` : nothing}
        <li>${room}</li>
        <li>${this.t("night_max", {litres: litres(l.max_l)})}</li>
      </ul>
      ${l.reached ? alert("error", l.reached, nothing, "reached") : nothing}`;
  }

  /** What a way to force waters and costs, in a line; why it can't be pressed, when it can't. */
  private gives(c: ForceChoice): TemplateResult {
    const f = c.figures;
    return html`${f && !(c.press.refused && !f.litres) ? html`${this.t("force_total", {litres: this.about(number(f.litres, this.locale), f.estimated), minutes: f.minutes})} · ${this.about(f.cost)}${
        f.extra ? html` · <span class="extra">${this.t("force_extra", {extra: this.about(f.extra_cost)})}</span>` : nothing}` : nothing}${
      c.press.refused ? html` <span class="refused-by">${c.press.refused}</span>` : nothing}`;
  }

  // ---- the pages ---------------------------------------------------------------------------------------

  private home(): TemplateResult {
    const v = this.view!;
    return html`
      ${v.banner ? banner(v.banner) : nothing}
      ${v.cards?.length ? figures(v, this.t, this.locale) : nothing}
      ${(v.warnings ?? []).map((w) => alert(w.error ? "error" : "warning", w.says, html`
        ${v.admin && w.settings ? button(this.t(`${w.settings.split(/[/?]/)[0]}_settings`),
          () => this.go({name: "under", above: "settings", key: w.settings!}), {kind: "text"}) : nothing}
        ${w.act ? this.button(w.act, "text") : nothing}
        ${v.admin && !w.stays ? button(this.t("dismiss"), () => void this.keyed("dismiss", w.key),
          {kind: "text", disabled: this.busy || this.lost}) : nothing}`, "warning"))}
      ${this.night()}
      ${v.zones ? card(this.t("zones"), html`<p class="quiet small">${this.t("zones_hint")}</p>
          ${v.zones.map((z) => this.zone(z))}
          ${more(this.t("days_more"), this.history ? html`<sprink-o-matic-week .hass=${this.hass} .words=${this.words}
              .locale=${this.locale} .zones=${v.zones} .lost=${this.lost}></sprink-o-matic-week>` : nothing,
            {open: this.history, opened: (open) => { this.history = open; }, name: "history"})}
          ${v.short_night ? this.shortNight(v.short_night) : nothing}`, "zones") : nothing}
      ${v.force ? card(this.t("force_title"), html`<p class="quiet">${this.t("force_hint")}</p>
          ${v.force.set ? html`<p class="set">${this.t("force_set", {label: v.force.set.label})}</p>` : nothing}
          <ul class="plain">${v.force.choices.filter((c) => c.kind === "force").map((c) =>
            html`<li><b>${c.label}</b>: ${this.gives(c)}</li>`)}</ul>
          <div class="actions">${button(this.t("force_open"), () => this.go({name: "force"}), {kind: "main"})}</div>`, "force") : nothing}
      ${v.dismissed?.length ? links(this.t("dismissed"), [{title: this.t("dismissed"), mark: number(v.dismissed.length, this.locale),
                                                           go: () => this.go({name: "dismissed"})}]) : nothing}`;
  }

  /** The last short night: what there was, and each zone's part of it by its importance (F-201). */
  private shortNight(s: ShortNight): TemplateResult {
    const at = day(s.night, this.locale);
    const litres = number(s.litres, this.locale);
    return more(s.minutes === null ? this.t("short_night", {night: at, litres})
                  : this.t("short_night_min", {night: at, litres, minutes: s.minutes}),
      html`<ul class="plain small">${s.zones.map((z) => html`<li>${z.dropped
          ? this.t("short_night_dropped", {name: z.name, weight: decimal(z.weight, this.locale)})
          : this.t("short_night_zone", {name: z.name, weight: decimal(z.weight, this.locale),
                                        litres: number(z.litres, this.locale), left: z.left})}</li>`)}</ul>`, {name: "short-night"});
  }

  private zone(z: Zone): TemplateResult {
    const picked = this.picked?.zone === z.key ? this.picked.day : null;
    return html`<div class="zone">
      <div class="zone-head"><b>${z.name}</b> ${toned(z.state.tone, z.state.says)}</div>
      ${bar(z.fraction, `${z.name}: ${z.deficit}`, z.state.tone)}
      <p class="quiet small deficit">${z.deficit}</p>
      <p class="quiet small last-watering">${z.last_watering}</p>
      ${week(z, picked, (day) => { this.picked = day === picked ? null : {zone: z.key, day}; }, this.t, this.locale)}
      <div class="actions">${this.button(z.skip)} ${this.button(z.pause)}</div>
      ${more(this.t("zone_more", {name: z.name}), this.zoneMore(z), {name: "zone-more", secondary: z.probes?.short ?? ""})}
    </div>`;
  }

  /** What few need of a zone every day: its importance, its flow and its probes. */
  private zoneMore(z: Zone): TemplateResult {
    return html`<p class="quiet small weight">${this.t("weight", {weight: decimal(z.weight, this.locale)})}</p>
      ${z.flow ? html`<p class="quiet small">${z.flow.says}</p>` : nothing}
      ${z.probes ? more(z.probes.says, this.probes(z.probes), {name: "probes"}) : nothing}`;
  }

  /** A zone's soil probes: what each has, what those that don't count in full wait for, and how it is worked out. */
  private probes(s: Probes): TemplateResult {
    return html`<ul class="plain small">${s.probes.map((p) => html`<li>${this.t("probe", {name: p.name, says: p.says})}${
          p.points ? html`<br><span class="quiet points">${p.points}</span>` : nothing}</li>`)}</ul>
      ${s.waits.map((w) => html`<p class="small wait">${w.names.length
          ? this.t("probe", {name: w.names.join(", "), says: w.says}) : w.says}</p>`)}
      ${s.until ? html`<p class="small until">${s.until} ${s.skip_wait}</p>` : s.skip_wait ? html`<p class="small until">${s.skip_wait}</p>` : nothing}
      ${s.how ? more(this.t("probes_how"), html`<p class="small">${s.how}</p>`, {name: "how"}) : nothing}
      ${s.settings ? html`<div class="actions">${button(this.t("probe_readings"),
          () => this.go({name: "under", above: "settings", key: s.settings!}), {kind: "text"})}</div>` : nothing}`;
  }

  private forcePage(): TemplateResult {
    const f = this.view!.force;
    if (!f) return this.home();
    return html`${this.head(this.t("force_title"), this.t("force_hint"))}
      ${alert("info", f.mode, nothing, "in-mode")}
      ${this.now()}
      ${f.set ? card("", html`<p>${this.t("force_set", {label: f.set.label})}</p>
          <div class="actions">${this.button(f.set.cancel)}</div>`, "set") : nothing}
      <p class="about">${this.t("force_pick")}</p>
      ${links(this.t("force_title"), f.choices.map((c) => ({title: c.label, says: this.gives(c), disabled: !!c.press.refused,
        go: () => this.go({name: "under", above: "force", key: c.key})})))}`;
  }

  private choicePage(key: string): TemplateResult {
    const base = this.view!.force?.choices.find((c) => c.key === key);
    if (!base) return this.forcePage();
    const c = this.asked ?? base;
    const fig = c.figures;
    const mm = this.typedMm(base);
    // The press waters what the page shows: while an amount typed has no figures yet, or is not one it takes,
    // there is nothing to press.
    const waiting = mm !== null && (Number.isNaN(mm) || this.asked?.amount?.mm !== mm);
    return html`${this.head(base.label, this.t("force_pick"))}
      ${alert("info", this.view!.force!.mode, nothing, "in-mode")}
      ${this.now()}
      ${base.amount ? card("", html`<div class="amount">${numeric({label: this.t("amount"), help: this.t("amount_hint"), unit: "mm",
          low: base.amount.min, placeholder: base.amount.mm}, this.amount, this.locale, (v) => this.typed(base, v))}</div>`) : nothing}
      ${fig ? card(this.t("force_with"), html`
          ${fig.zones.map((z) => html`<div class="figure"><b>${z.name}</b>
              <span>${this.t("force_zone", {mm: number(z.mm, this.locale, 1),
                  litres: this.about(number(z.litres, this.locale), z.estimated), minutes: z.minutes})}</span>
              ${z.says ? html`<span class="quiet small">${z.says}</span>` : nothing}</div>`)}
          <p class="lead">${this.t("force_total", {litres: this.about(number(fig.litres, this.locale), fig.estimated), minutes: fig.minutes})}</p>
          <p>${this.t("force_cost", {cost: this.about(fig.cost), budget: this.about(fig.budget_cost), extra: this.about(fig.extra_cost)})}</p>
          ${fig.start ? html`<p class="quiet">${this.t("force_starts", {when: when(fig.start, this.locale)})}</p>` : nothing}`,
        "with") : nothing}
      <div class="actions end">${button(this.t("cancel"), () => this.up(), {kind: "text"})}
        ${this.button(c.press, "main", waiting)}</div>`;
  }

  private lastNightPage(): TemplateResult {
    const n = this.view!.last_night;
    return html`${this.head(this.t("last_night"))}
      ${n?.dry_run ? alert("info", this.t("dry_run_night"), nothing, "dry-run") : nothing}
      ${card("", !n ? html`<p>${this.t("no_night")}</p>` : html`
          <p class="quiet">${day(n.night, this.locale)}</p>
          ${n.forced ? html`<p>${this.t("forced_night")}</p>` : nothing}
          ${n.stopped ? alert("warning", this.t("stopped", {says: n.stopped}), nothing, "stopped") : nothing}
          <ul class="plain">${n.zones.map((z) => html`<li><b>${z.name}</b>: ${z.says}${z.start
              ? html` <span class="quiet">(${time(z.start, this.locale)}–${time(z.end, this.locale)})</span>` : nothing}${
              z.outside ? html` <span class="quiet">· ${z.outside}</span>` : nothing}</li>`)}</ul>
          ${n.outside ? html`<p class="outside">${n.outside}</p>` : nothing}
          ${n.waits.length ? html`<ul class="plain quiet">${n.waits.map((w) =>
              html`<li>${this.t("waited", {minutes: w.minutes, says: w.says})}</li>`)}</ul>` : nothing}`)}`;
  }

  /** What the month's water costs, against the budget, and how much of it there was (D-72). */
  private costsPage(): TemplateResult {
    const {water, money} = this.view!;
    return html`${this.head(`${this.t("costs")} · ${water!.month}`)}
      ${money ? this.moneyCard(money) : nothing}
      ${this.waterCard(water!, !money)}
      ${money ? this.careCards(money) : nothing}`;
  }

  private moneyCard(m: Money): TemplateResult {
    const about = (figure: string) => this.about(figure, m.estimated_by.length > 0);
    const about_12 = (figure: string) => this.about(figure, m.estimated_12);
    const by = [m.spent, m.left, m.extra].some((x) => x && about(x) !== x) ? this.whyAbout(m) : nothing;
    const before = by === nothing && [m.spent_12, m.extra_12].some((x) => about_12(x) !== x)
      ? html`<p class="quiet small by">${this.t("money_by_before")}</p>` : nothing;
    return card(this.t("money"), html`${m.cap === null || m.fraction === null       // care No limit: the month has no cap
          ? html`<p class="lead">${this.t("money_spent_open", {spent: about(m.spent), days: m.days_left})}</p>${by}`
          : html`<p class="lead">${this.t("money_spent", {spent: about(m.spent), cap: m.cap, days: m.days_left})}</p>${by}
              ${bar(m.fraction, `${about(m.spent)} / ${m.cap}`)}`}
        ${m.left !== null ? html`<p class="starts">${this.t("money_left", {left: about(m.left)})}</p>` : nothing}
        ${m.limit ? html`<p class="quiet">${m.limit}</p>` : nothing}
        <p>${this.t("money_year", {spent: about_12(m.spent_12), year: m.year})}</p>${before}
        ${bar(m.fraction_12, `${about_12(m.spent_12)} / ${m.year}`)}
        <p class="quiet">${this.t("money_extra", {extra: about(m.extra), extra_12: about_12(m.extra_12)})}</p>`, "money");
  }

  /** Why the sums are "about", with a way to the setting for whoever may change it. */
  private whyAbout(m: Money): TemplateResult {
    const [before, after] = this.t(`money_by_${m.estimated_by.join("_")}`).split("{budget}");
    const to: Page = {name: "under", above: "settings", key: "budget?show=budget_expected_house_m3"}, says = this.t("money_by_budget");
    return html`<p class="quiet small by">${before}${after === undefined ? nothing : html`${!this.view!.admin ? says
      : html`<a href=${`${this.route?.prefix}${address(to)}`} @click=${(e: MouseEvent) => {
          if (e.button || e.metaKey || e.ctrlKey || e.shiftKey) return;
          e.preventDefault();
          this.go(to);
        }}>${says}</a>`}${after}`}</p>`;
  }

  private waterCard(w: Water, free: boolean): TemplateResult {
    const litres = (x: number, estimated: boolean) => this.about(number(x, this.locale), estimated), night = w.last_night;
    return card(this.t("water"), html`${w.zones.some((z) => z.litres) ? html`
          <p class="lead">${this.t("water_month", {litres: litres(w.litres, w.estimated)})}</p>
          <ul class="plain">${w.zones.map((z) => html`<li><b>${z.name}</b>: ${
            this.t("water_zone", {litres: litres(z.litres, z.estimated)})}</li>`)}</ul>`
          : html`<p class="lead">${this.t("water_none")}</p>`}
        ${night ? html`<p class="last">${this.t(night.dry_run ? "water_last_dry" : "water_last",
            {when: day(night.night, this.locale), litres: litres(night.litres, night.estimated)})}</p>` : nothing}
        ${w.on_paper ? html`<p class="quiet">${this.t("water_paper")}</p>` : nothing}
        ${w.outside_l ? html`<p class="quiet outside starts">${this.t("water_outside", {litres: litres(w.outside_l, w.outside_estimated)})}</p>` : nothing}
        ${w.need ? html`<p class="need">${w.need}</p>` : nothing}
        ${w.need_hint ? html`<p class="need-hint quiet small">${w.need_hint}</p>` : nothing}
        ${free ? html`<p class="quiet">${this.t("water_free")}</p>` : nothing}
        ${w.estimated || w.outside_estimated || night?.estimated ? html`<p class="quiet small">${this.t("water_from")}</p>` : nothing}`, "water");
  }

  private careCards(m: Money): TemplateResult {
    const limit = this.view!.tonight?.limit;
    return html`${this.choice("care", this.t("care"), this.t("care_hint"), m.care, m.care.note,
                    limit ? html`<h3>${this.t("tonight")}</h3>${this.limit(limit)}` : nothing)}
      ${card(this.t("spread"), html`<p class="spread"><b>${m.spread.label}.</b> ${m.spread.says}</p>
        <p class="gone quiet">${this.t("gone", {says: m.gone.says})}${!m.gone.at ? ""
          : m.gone.sent > 1 ? ` · ${this.t("gone_first", {when: when(m.gone.at, this.locale)})}`
          : ` · ${when(m.gone.at, this.locale)}`}</p>`)}`;
  }

  private tankPage(): TemplateResult {
    const k = this.view!.tank!, level = this.tankLevel(k);
    return html`${this.head(this.t("tank"))}
      ${card("", html`<p class="lead">${level}${k.filling ? html` <span class="quiet">· ${this.t("tank_filling")}</span>` : nothing}</p>
        ${k.level_l === null ? html`<p>${this.t("tank_unknown_means")}</p>` : html`${bar(k.fraction, level)}
        <p class="starts">${this.t("tank_available", {available: this.about(number(k.available_l, this.locale), k.estimated),
                                       reserve: number(k.reserve_l, this.locale)})}</p>`}
        ${k.full_at ? html`<p class="quiet">${this.t("tank_full_at", {when: when(k.full_at, this.locale)})}</p>` : nothing}`)}
      ${card(k.full.label, html`<p class="quiet">${this.t("tank_full_hint")}</p>
        <div class="actions">${this.button(k.full)}</div>`)}`;
  }

  /** The dismissed warnings (D-62), newest first, each with Restore: administrators only. */
  private dismissedPage(): TemplateResult {
    const list = this.view!.dismissed;
    if (!list) return this.home();
    return html`${this.head(this.t("dismissed"), this.t("dismissed_hint"))}
      ${card("", list.length ? list.map((d) => html`<div class="dismissed">
            <p>${d.says}<span class="quiet"> · ${this.t("dismissed_at", {at: d.at})}${d.holds ? ""
              : ` · ${this.t("not_holding")}`}</span></p>
            ${button(this.t("restore"), () => void this.keyed("restore", d.key), {kind: "text", disabled: this.busy || this.lost})}</div>`)
          : html`<p class="quiet">${this.t("dismissed_none")}</p>`)}`;
  }

  /** Dismiss or restore a warning (D-62); the view that follows shows where it went. */
  private async keyed(what: "dismiss" | "restore", key: string): Promise<void> {
    if (!this.hass) return;
    this.busy = true;
    try {
      await this.hass.callWS({type: `sprink_o_matic/${what}`, key});
      this.error = null;
    } catch (err) {
      this.failed(err);
    } finally {
      this.busy = false;
    }
  }

  /** For administrators only, as all under Settings: the commands behind it refuse anyone else. */
  private debugPage(): TemplateResult {
    const v = this.view!;
    return html`${this.head(this.t("debug"))}
      <sprink-o-matic-debug .hass=${this.hass} .lost=${this.lost} .words=${this.words} .locale=${this.locale}
        .names=${Object.fromEntries((v.zones ?? []).map((z) => [z.key, z.name]))}></sprink-o-matic-debug>`;
  }

  /** The settings' tab: their list and the simulator, a tab inside it each, or a page of theirs. */
  private settingsPage(page: string | null, simulator = false): TemplateResult {
    const inner = ["settings", "simulator"].map((key) => ({key, label: this.t(key)}));
    return html`${page === null ? html`<div class="middle">${tabs(inner, inner[Number(simulator)].key, this.t("settings"),
        (to) => { if (to === "simulator") this.go({name: to}); else this.up(); })}</div>` : nothing}
      ${simulator ? html`<sprink-o-matic-simulator .hass=${this.hass} .words=${this.words} .locale=${this.locale}
        .loaded=${!!this.view?.loaded} .lost=${this.lost} .narrow=${this.narrow} .care=${this.view?.money?.care.value} .kept=${simulated} .ask=${this.ask}
        @simulator-inputs=${() => this.go({name: "under", above: "settings", key: "inputs"})}></sprink-o-matic-simulator>`
        : this.settings(page)}`;
  }

  /** A page of the settings; without one, the mode and the list of them. */
  private settings(page: string | null): TemplateResult {
    const v = this.view!, {mode} = v, list = page === null;
    const tonight = [v.tonight?.under_way && !v.tonight.dry_run && this.t("settings_watering"),
                     v.force?.set && this.t("settings_forced", {label: v.force.set.label})].filter(Boolean) as string[];
    return html`${list ? html`${this.head(this.t("settings"))}
        ${mode ? this.choice("mode", this.t("mode"), this.t("mode_hint"), mode) : nothing}` : nothing}
      <sprink-o-matic-settings .hass=${this.hass} .words=${this.words} .locale=${this.locale} .tonight=${tonight}
      .loaded=${!!this.view?.loaded} .lost=${this.lost} .page=${page} .show=${this.named} .drafts=${drafts} .ask=${this.ask}
      @settings-page=${({detail}: CustomEvent<{page: string; replace: boolean}>) =>
        this.go({name: "under", above: "settings", key: detail.page}, detail.replace)}
      @settings-drawn=${() => { this.unsaved = drafts.size > 0; }}></sprink-o-matic-settings>
      ${list ? links(this.t("debug"), [{title: this.t("debug"), says: this.t("debug_hint"), go: () => this.go({name: "debug"})}])
        : nothing}`;
  }

  private question({title, says, yes, no, danger}: Question): TemplateResult {
    return dialog(title, html`${says.filter(Boolean).map((s) => typeof s === "string" ? html`<p>${s}</p>` : s)}`,
                  button(no ?? this.t("cancel"), () => this.answer(false), {kind: "text"}),
                  button(yes, () => this.answer(true), {kind: danger ? "danger" : "main"}), () => this.answer(false));
  }

  static styles = [shared, elements, glance, css`
    :host {
      --as-it-was: var(--ha-font-size-s, 12px);
      display: block;
      min-height: 100vh;
      background: var(--primary-background-color);
      color: var(--primary-text-color);
      font-family: var(--ha-font-family-body, Roboto, Noto, sans-serif);
      font-size: var(--ha-font-size-m, 14px);
      -webkit-font-smoothing: antialiased;
    }
    main { scroll-margin-top: 200px; max-width: 960px; margin: 0 auto; padding: 16px var(--side) 48px; box-sizing: border-box;
           --side: 12px; --middle: calc(720px - 2 * var(--side)); }
    main.narrow { max-width: 720px; }
    .dialog { --ha-dialog-width-sm: 360px; }      /* its title has one line: at 320px some are cut */
    .extra { font-weight: 500; }
    .refused { display: block; }
    .zone { padding: 12px 0; border-top: 1px solid var(--divider-color); }
    .zone:first-of-type { border-top: none; }
    .zone-head { display: flex; justify-content: space-between; gap: 2px 12px; flex-wrap: wrap; margin-bottom: 6px; }
    .zone .deficit::first-letter { text-transform: uppercase; }
    .zone .actions { margin-bottom: 12px; }
    .bar { height: 8px; border-radius: 4px; background: var(--secondary-background-color); overflow: hidden; margin: 6px 0; }
    .bar > span { display: block; height: 100%; background: var(--tone, var(--primary-color)); }
    .pressing { display: inline-flex; flex-direction: column; gap: 2px; max-width: 100%; }
    .dismissed { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 8px; }
    .dismissed p { flex: 1 1 12em; }                          /* the button goes below when the text would be narrower */
    .amount { max-width: 480px; }
    @media (min-width: 870px) { main { --side: 24px; padding: 24px; } }
  `];
}

/** `tone`: what its colour says, with its words beside it; without one it is only a share. */
function bar(fraction: number, label: string, tone: Tone | "" = ""): TemplateResult {
  const pct = Math.round(share(fraction) * 100);
  return html`<div class="bar ${tone}" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow=${pct}
    aria-label=${label}><span style="width:${pct}%"></span></div>`;
}

if (!customElements.get("sprink-o-matic-panel")) {     // a second copy (a new ?v= after an update) is a no-op
  customElements.define("sprink-o-matic-panel", SprinkOMaticPanel);
}

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-panel": SprinkOMaticPanel;
  }
}
