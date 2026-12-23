// The Sprink-O-Matic sidebar panel (F-232, D-45, D-57): the simple view. A short first page (the alert,
// tonight, the zones, "Force…"), and one tap away last night, the money and the tank, and force irrigate's
// choices with the chosen one's own page. Every word, figure and press comes ready from the integration
// (core/view.py); the page only draws them and does what a press says: at once, after a question, or on
// its own page (D-57). Home Assistant's look: its theme's colours, its cards, light and dark.

import {LitElement, css, html, nothing, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {day, decimal, number, say, share, time, when, type Words} from "./format";
import {PANEL_VERSION, type Action, type Choice, type ForceChoice, type Hass, type Host,
  type NightLimit, type Picker, type Route, type ShortNight, type View, type Zone} from "./types";
import "./debug";

const PAGES = ["force", "last_night", "money", "tank", "dismissed", "debug"] as const;
type Page = {name: "home"} | {name: typeof PAGES[number]} | {name: "choice"; key: string};

/** A page's address under the panel's own, and the page at an address (one it doesn't have: the first page). */
const address = (page: Page): string =>
  page.name === "home" ? "" : page.name === "choice" ? `/force/${page.key}` : `/${page.name}`;

function pageAt(path: string): Page {
  const [name, key] = path.split("/").filter(Boolean);
  if (name === "force" && key) return {name: "choice", key};
  return {name: PAGES.find((p) => p === name) ?? "home"};
}

const DIALOG = "sprink_o_matic_dialog";                   // marks the history entry of an open dialog

const AMOUNT_WAIT_MS = 600;       // the figures for an amount are asked once typing stops: each reads the forecast
const RETRY_MS = 15_000;          // a subscription refused (nothing loaded yet) is tried again

export class SprinkOMaticPanel extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({type: Boolean}) narrow = false;
  @property({attribute: false}) route?: Route;            // Home Assistant's: the address says which page shows

  @state() private view?: View;
  @state() private words: Words = {};
  @state() private page: Page = {name: "home"};
  @state() private error: string | null = null;
  @state() private asking: {text: string; action: Action} | null = null;
  @state() private picking: {title: string; picker: Picker} | null = null;
  @state() private busy = false;
  @state() private amount = "";
  @state() private amountBad = false;                      // the field holds text the browser can't read
  @state() private asked: ForceChoice | null = null;       // the chosen choice's figures for the amount typed
  @state() private lost = false;                           // the websocket to Home Assistant is down

  private language = "";
  private unsubscribe?: () => Promise<void> | void;
  private retry?: number;
  private amountTimer?: number;
  private amountAsk = 0;
  private run = 0;
  private connection?: Hass["connection"];
  private opener: HTMLElement | null = null;               // what had the focus before a dialog opened
  private popping = false;                                // a step back of our own is under way: popstate ends it
  private readonly onReady = () => { this.lost = false; this.stop(); void this.start(); };
  private readonly onDisconnected = () => { this.lost = true; };
  /** Back over an open dialog closes it, and only it. */
  private readonly onPop = () => {
    if (!this.popping && !history.state?.[DIALOG]) this.dismiss();
    this.popping = false;
    this.dialogEntry();
  };
  /** A notice's button (F-230: the money is gone) opens the panel at ?page=force: the force page's older address. */
  private readonly onLocation = () => {
    if (this.route && new URLSearchParams(location.search).get("page") === "force") this.go({name: "force"}, true);
  };
  private readonly onKey = (e: KeyboardEvent) => {
    if (!this.asking && !this.picking) return;
    if (e.key === "Escape") {
      this.dismiss();
    } else if (e.key === "Tab") {                         // the focus stays in the dialog while it is open
      const buttons = [...this.renderRoot.querySelectorAll<HTMLButtonElement>(".dialog button:not([disabled])")];
      if (!buttons.length) return;
      const at = buttons.indexOf((this.renderRoot as ShadowRoot).activeElement as HTMLButtonElement);
      const next = e.shiftKey ? (at <= 0 ? buttons.length - 1 : at - 1) : (at + 1) % buttons.length;
      e.preventDefault();
      buttons[next].focus();
    }
  };

  // ---- life cycle --------------------------------------------------------------------------------------

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.removeEventListener("keydown", this.onKey);
    window.removeEventListener("popstate", this.onPop);
    window.removeEventListener("location-changed", this.onLocation);
    this.popping = false;
    this.watch(undefined);
    this.stop();
    this.forget();
  }

  connectedCallback(): void {
    super.connectedCallback();
    this.addEventListener("keydown", this.onKey);
    window.addEventListener("popstate", this.onPop);
    window.addEventListener("location-changed", this.onLocation);
    this.onLocation();
    if (this.hass) this.watch(this.hass.connection);
    if (this.hass && this.language && !this.unsubscribe) void this.start();    // back after being taken off
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("route") && this.route) this.show(pageAt(this.route.path));
    if (changed.has("hass") && this.hass) {
      if (this.isConnected) this.watch(this.hass.connection);
      const language = this.hass.locale?.language ?? this.hass.language ?? "en";
      if (language !== this.language) {
        this.language = language;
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
    if ((changed.has("asking") && this.asking) || (changed.has("picking") && this.picking)) {
      this.renderRoot.querySelector<HTMLElement>(".dialog button")?.focus();
    }
    if (changed.has("asking") || changed.has("picking")) this.dialogEntry();   // the first time too: after a reload
  }

  private async start(): Promise<void> {
    const hass = this.hass;
    if (!hass || !this.isConnected) return;
    const run = ++this.run;                               // a later start or a stop makes this one stale
    const language = this.language;
    try {
      const words = await hass.callWS<Words>({type: "sprink_o_matic/words", language});
      if (run === this.run) this.words = words;
    } catch {
      if (run === this.run) this.words = {};              // the view still says itself; the headings show keys
    }
    if (run !== this.run) return;
    try {
      const unsubscribe = await hass.connection.subscribeMessage<View>(
        (view) => { if (run === this.run) this.view = view; }, {type: "sprink_o_matic/subscribe", language});
      if (run !== this.run) {
        void Promise.resolve(unsubscribe()).catch(() => undefined);
        return;
      }
      this.unsubscribe = unsubscribe;
      this.error = null;
    } catch (err) {
      if (run !== this.run) return;
      this.view = {version: PANEL_VERSION, loaded: false};
      if ((err as {code?: string})?.code !== "not_loaded") this.error = this.reason(err);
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

  private t(key: string, vars: Record<string, string | number> = {}): string {
    return say(this.words, `page.${key}`, vars);
  }

  private reason(err: unknown): string {
    const message = (err as {message?: string})?.message ?? String(err);
    return this.t("failed", {error: message});
  }

  /** A press, as its data says: at once, after its question, or (asks "page") from its own page. */
  private press(action: Action, fromItsPage = false): void {
    if (action.refused || this.busy) return;
    if (action.asks === "page" && !fromItsPage) {
      const choice = this.view?.force?.choices.find((c) => c.press === action);
      if (choice) this.go({name: "choice", key: choice.key});
      return;
    }
    if (action.asks === "question") {                  // every press but skip and pause asks first (D-57)
      this.open();
      this.asking = {text: action.confirm ?? this.t("ask", {label: action.label}), action};
      return;
    }
    void this.call(action);
  }

  private async call(action: Action): Promise<void> {
    if (!this.hass) return;
    this.busy = true;
    try {
      await this.hass.callService(action.call.domain, action.call.service, action.call.data);
      this.error = null;
      return;
    } catch (err) {
      this.error = this.reason(err);
    } finally {
      this.busy = false;
    }
  }

  private answer(yes: boolean): void {
    const asking = this.asking;
    this.asking = null;
    this.close();
    if (yes && asking) void this.call(asking.action);
  }

  private pick(choice: Choice): void {
    this.picking = null;
    if (!choice.current) this.press(choice.action);       // its question keeps the opener: the chip
    this.close();
  }

  /** A dialog takes the focus, and gives it back to what had it before the first one opened. */
  private open(): void {
    if (!this.opener) this.opener = (this.renderRoot as ShadowRoot).activeElement as HTMLElement | null;
  }

  private close(): void {
    if (this.asking || this.picking) return;
    const opener = this.opener;
    this.opener = null;
    if (opener) void this.updateComplete.then(() => { if (!this.asking && !this.picking) opener.focus?.(); });
  }

  private choose(title: string, picker: Picker): void {
    this.open();
    this.picking = {title, picker};
  }

  /** Whatever dialog is open is closed, unanswered. */
  private dismiss(): void {
    this.asking = null;
    this.picking = null;
    this.close();
  }

  /** An open dialog has a history entry of its own, as Home Assistant's have, so that Back closes it first:
   * added when it opens, stepped back over when it closes any other way or is found with no dialog open. */
  private dialogEntry(): void {
    if (this.popping) return;                             // onPop comes here again
    const open = !!(this.asking || this.picking);
    const here = !!history.state?.[DIALOG];
    if (open && !here) history.pushState({[DIALOG]: true}, "");
    else if (!open && here) {
      this.popping = true;
      history.back();
    }
  }

  /** To another page, through Home Assistant's own navigation (`ha-panel-custom`): `route` then follows. */
  private go(page: Page, replace = false): void {
    void (this.parentElement as Host | null)?.navigate(`${this.route?.prefix}${address(page)}`, {replace});
  }

  /** The arrow: to the page above. A step back when that is where the person came from (Home Assistant writes
   * the entry behind as `from`), else in this one's place, so that Back never returns to the page just left. */
  private up(): void {
    if (this.popping) return;                             // pressed twice at once: one step, not two
    const above: Page = {name: this.page.name === "choice" ? "force" : "home"};
    if (history.state?.from === `${this.route?.prefix}${address(above)}`) {
      this.popping = true;
      history.back();
    } else this.go(above, true);
  }

  private show(page: Page): void {
    if (address(page) === address(this.page)) return;
    this.page = page;
    this.dismiss();
    this.forget();
    this.error = null;
    this.renderRoot.querySelector("main")?.scrollTo?.(0, 0);
  }

  private menu(): void {
    this.dispatchEvent(new Event("hass-toggle-menu", {bubbles: true, composed: true}));
  }

  /** No amount typed, and no answer for one still to come. */
  private forget(): void {
    window.clearTimeout(this.amountTimer);
    this.amountAsk++;
    this.amount = "";
    this.amountBad = false;
    this.asked = null;
  }

  /** The amount typed, in mm: null when none is; NaN when it is not one the choice takes. */
  private typedMm(choice: ForceChoice): number | null {
    if (this.amountBad) return NaN;
    if (!this.amount.trim()) return null;
    const mm = Number(this.amount.replace(",", "."));
    const limits = choice.amount;
    const onStep = limits && Math.abs(mm / limits.step - Math.round(mm / limits.step)) < 1e-9;
    return limits && Number.isFinite(mm) && mm >= limits.min && mm <= limits.max && onStep ? mm : NaN;
  }

  /** Force full with an amount: its figures, asked once typing has stopped (F-233). */
  private typed(choice: ForceChoice, input: HTMLInputElement): void {
    this.amount = input.value;
    this.amountBad = input.validity.badInput;
    window.clearTimeout(this.amountTimer);
    const ask = ++this.amountAsk;
    this.asked = null;                                    // the figures shown are for no amount, or for this one
    const mm = this.typedMm(choice);
    if (mm === null || Number.isNaN(mm)) return;
    this.amountTimer = window.setTimeout(async () => {
      try {
        const got = await this.hass!.callWS<ForceChoice>(
          {type: "sprink_o_matic/force_figures", when: choice.when, amount_mm: mm, language: this.language});
        if (ask === this.amountAsk && got.key === choice.key) this.asked = got;
      } catch (err) {
        if (ask === this.amountAsk) this.error = this.reason(err);
      }
    }, AMOUNT_WAIT_MS);
  }

  // ---- drawing -----------------------------------------------------------------------------------------

  protected render(): TemplateResult {
    const v = this.view;
    const title = this.words["page.title"] ?? "Sprink-O-Matic";
    const sub = this.page.name !== "home";
    return html`
      <header class="toolbar">
        ${sub
          ? html`<button class="icon" @click=${this.up}
              aria-label=${this.t("back")}>${arrow}</button>`
          : this.narrow ? html`<button class="icon" @click=${this.menu} aria-label=${this.t("menu")}>${burger}</button>` : nothing}
        <h1>${title}</h1>
        ${v?.loaded && v.mode ? this.modeChip(v.mode) : nothing}
      </header>
      <main>
        ${this.lost ? html`<div class="banner" role="status">${this.t("lost")}</div>` : nothing}
        ${this.error ? html`<div class="banner error" role="alert">
            <span>${this.error}</span>
            <button class="text" @click=${() => { this.error = null; }}>${this.t("close")}</button></div>` : nothing}
        ${this.body()}
      </main>
      ${this.asking ? this.question() : nothing}
      ${this.picking ? this.picker() : nothing}`;
  }

  private body(): TemplateResult {
    const v = this.view;
    if (!v) return html`<p class="quiet">${this.words["page.loading"] ?? "…"}</p>`;
    if (v.version !== PANEL_VERSION) return html`<div class="banner">${this.t("too_old")}</div>`;
    if (!v.loaded) return html`<div class="banner">${this.t("unloaded")}</div>`;
    switch (this.page.name) {
      case "force": return this.forcePage();
      case "choice": return this.choicePage(this.page.key);
      case "last_night": return this.lastNightPage();
      case "money": return this.moneyPage();
      case "tank": return this.tankPage();
      case "dismissed": return this.dismissedPage();
      case "debug": return this.debugPage();
      default: return this.home();
    }
  }

  private modeChip(mode: Picker): TemplateResult {
    const can = !!mode.choices?.length;
    return html`<button class="chip" ?disabled=${!can} aria-label="${this.t("mode")}: ${mode.label}"
      @click=${() => { if (can) this.choose(this.t("mode"), mode); }}>
      ${mode.label}${can ? html` ${caret}` : nothing}</button>`;
  }

  private home(): TemplateResult {
    const v = this.view!;
    return html`
      ${v.alert ? html`<section class="card alert" role="alert">
          <h2>${this.t("alert")}</h2><p>${v.alert.text}</p></section>` : nothing}
      ${v.warnings?.length ? html`<section class="card warnings">
          <h2>${this.t("warnings")}</h2>
          ${v.warnings.map((w) => html`<div class="row warning${w.error ? " error" : ""}"><p>${w.says}</p>
            ${v.admin && !w.stays ? html`<button class="text" ?disabled=${this.busy}
              @click=${() => void this.keyed("dismiss", w.key)}>${this.t("dismiss")}</button>` : nothing}</div>`)}
        </section>` : nothing}
      ${this.tonightCard()}
      <section class="card">
        <h2>${this.t("zones")}</h2>
        ${(v.zones ?? []).map((z) => this.zone(z))}
        ${v.short_night ? this.shortNight(v.short_night) : nothing}
      </section>
      ${v.force ? html`<section class="card row">
          ${v.force.set ? html`<p>${this.t("force_set", {label: v.force.set.label})}</p>` : nothing}
          <button class="primary" @click=${() => this.go({name: "force"})}>${this.t("force_open")}</button>
        </section>` : nothing}
      <nav class="card links" aria-label=${this.t("more")}>
        <button class="link" @click=${() => this.go({name: "last_night"})}>${this.t("last_night")} ${chevron}</button>
        ${v.money ? html`<button class="link" @click=${() => this.go({name: "money"})}>
            ${this.t("money")}<span class="quiet">${v.money.cap === null ? v.money.spent
              : `${v.money.spent} / ${v.money.cap}`}</span>${chevron}</button>` : nothing}
        ${v.tank ? html`<button class="link" @click=${() => this.go({name: "tank"})}>
            ${this.t("tank")}<span class="quiet">${number(v.tank.level_l, this.language)} L</span>${chevron}</button>`
          : nothing}
        ${v.dismissed?.length ? html`<button class="link" @click=${() => this.go({name: "dismissed"})}>
            ${this.t("dismissed")}<span class="quiet">${v.dismissed.length}</span>${chevron}</button>` : nothing}
        ${v.admin ? html`<button class="link" @click=${() => this.go({name: "debug"})}>
            ${this.t("debug")}<span class="quiet">${this.t("debug_hint")}</span>${chevron}</button>` : nothing}
      </nav>`;
  }

  private tonightCard(): TemplateResult {
    const n = this.view!.tonight;
    if (!n) return html``;
    const w = n.window;
    return html`<section class="card">
      <h2>${this.t("tonight")}${n.dry_run ? html` <span class="tag">${this.view!.mode?.label ?? ""}</span>` : nothing}</h2>
      ${w ? html`<p class="quiet">${w.problem ?? this.t("window", {start: time(w.start), end: time(w.end)})}</p>`
        : nothing}
      ${n.doing ? html`<p class="lead">${n.doing}</p>` : nothing}
      <ul class="plain">
        ${(this.view!.zones ?? []).filter((z) => z.tonight).map((z) => html`<li><b>${z.name}</b>: ${z.tonight!.says}${
          z.tonight!.outside ? html` <span class="quiet">· ${z.tonight!.outside}</span>` : nothing}</li>`)}
      </ul>
      ${n.cost ? html`<p class="quiet">${this.t("cost", {cost: n.cost})}</p>` : nothing}
      ${n.limit ? this.limit(n.limit) : nothing}
      ${n.cut ? html`<div class="actions">${this.button(n.cut, "danger")}</div>` : nothing}
    </section>`;
  }

  /** Tonight's limit with its minutes, what set the night's room, and the absolute maximum (F-200, D-58). */
  private limit(l: NightLimit): TemplateResult {
    const litres = (x: number) => number(x, this.language);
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
      ${l.reached ? html`<p class="error reached">${l.reached}</p>` : nothing}`;
  }

  /** The last short night: what there was, and each zone's part of it by weight (F-201). */
  private shortNight(s: ShortNight): TemplateResult {
    const at = day(s.night, this.language);
    const litres = number(s.litres, this.language);
    return html`<details class="short-night"><summary class="quiet small">${s.minutes === null
        ? this.t("short_night", {night: at, litres}) : this.t("short_night_min", {night: at, litres, minutes: s.minutes})}
      </summary>
      <ul class="plain small">${s.zones.map((z) => html`<li>${z.dropped
          ? this.t("short_night_dropped", {name: z.name, weight: decimal(z.weight, this.language)})
          : this.t("short_night_zone", {name: z.name, weight: decimal(z.weight, this.language),
                                        litres: number(z.litres, this.language),
                                        left: number(z.left_mm, this.language, 1)})}</li>`)}</ul>
    </details>`;
  }

  private zone(z: Zone): TemplateResult {
    const due = z.deficit_mm >= z.due_mm;
    const marks = [z.paused && this.t("paused"), z.skipped && this.t("skipped"),
                   z.watering && this.t("watering_until", {until: time(z.watering.until)}), z.valve]
      .filter(Boolean) as string[];
    const dryness = this.t("dryness", {deficit: number(z.deficit_mm, this.language, 1),
                                       due: number(z.due_mm, this.language, 1)});
    return html`<div class="zone">
      <div class="zone-head"><b>${z.name}</b>
        <span class="quiet">${dryness}${due ? html` · <span class="due">${this.t("due")}</span>` : nothing}
          · <span class="weight">${this.t("weight", {weight: decimal(z.weight, this.language)})}</span></span></div>
      ${bar(z.fraction, `${z.name}: ${dryness}`)}
      ${marks.length ? html`<p class="marks">${marks.join(" · ")}</p>` : nothing}
      ${z.last_watering ? html`<p class="quiet small">${z.last_watering.litres === null
          ? this.t("last_watering_time", {when: when(z.last_watering.at, this.language),
                                          minutes: z.last_watering.minutes})
          : this.t("last_watering", {when: when(z.last_watering.at, this.language), minutes: z.last_watering.minutes,
                                     litres: number(z.last_watering.litres, this.language)})}${z.last_watering.estimated
          ? ` ${this.t("estimated")}` : ""}</p>` : nothing}
      ${z.flow ? html`<p class="quiet small">${z.flow.says}</p>` : nothing}
      ${z.probes ? html`<details><summary class="quiet small">${this.t("probes", {
            probe: z.probes.probe_mm === null ? "—" : number(z.probes.probe_mm, this.language, 1),
            model: number(z.probes.model_mm, this.language, 1)})}</summary>
          <ul class="plain small">${z.probes.probes.map((p) => html`<li>${this.t("probe", {name: p.name, says: p.says})}</li>`)}</ul>
        </details>` : nothing}
      <div class="actions">${this.button(z.skip)} ${this.button(z.pause)}</div>
    </div>`;
  }

  private forcePage(): TemplateResult {
    const f = this.view!.force;
    if (!f) return this.home();
    return html`
      <h2 class="page">${this.t("force_title")}</h2>
      ${f.set ? html`<section class="card row"><p>${this.t("force_set", {label: f.set.label})}</p>
          ${this.button(f.set.cancel)}</section>` : nothing}
      <div class="grid">
        ${f.choices.map((c) => html`<button class="card choice" ?disabled=${!!c.press.refused}
            @click=${() => this.go({name: "choice", key: c.key})}>
          <h3>${c.label}</h3>
          ${c.figures ? html`<p>${this.t("force_total", {litres: number(c.figures.litres, this.language),
                                                        minutes: c.figures.minutes})}</p>
              <p class="quiet">${c.figures.cost}${c.figures.extra ? html` · <span class="extra">${c.figures.extra_cost}</span>` : nothing}</p>`
            : nothing}
          ${c.press.refused ? html`<p class="refused">${c.press.refused}</p>` : nothing}
        </button>`)}
      </div>`;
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
    return html`
      <h2 class="page">${base.label}</h2>
      ${fig ? html`<section class="card">
          ${fig.zones.map((z) => html`<div class="figure"><b>${z.name}</b>
              <span>${this.t("force_zone", {mm: number(z.mm, this.language, 1),
                  litres: number(z.litres, this.language), minutes: z.minutes})}</span>
              <span class="quiet small">${z.says}</span></div>`)}
          <p class="lead">${this.t("force_total", {litres: number(fig.litres, this.language), minutes: fig.minutes})}</p>
          <p>${this.t("force_cost", {cost: fig.cost, budget: fig.budget_cost, extra: fig.extra_cost})}</p>
          ${fig.start ? html`<p class="quiet">${this.t("force_starts", {when: when(fig.start, this.language)})}</p>` : nothing}
        </section>` : nothing}
      ${base.amount ? html`<section class="card">
          <label class="field">${this.t("amount")}
            <span class="input"><input type="number" inputmode="decimal" .value=${this.amount}
              min=${base.amount.min} max=${base.amount.max} step=${base.amount.step}
              placeholder=${base.amount.mm ?? ""}
              @input=${(e: Event) => this.typed(base, e.target as HTMLInputElement)}> mm</span></label>
          <p class="quiet small">${this.t("amount_hint")}</p>
        </section>` : nothing}
      <div class="actions end">
        <button class="text" @click=${this.up}>${this.t("cancel")}</button>
        ${this.button(c.press, "primary", true, waiting)}
      </div>`;
  }

  private lastNightPage(): TemplateResult {
    const n = this.view!.last_night;
    return html`<h2 class="page">${this.t("last_night")}</h2>
      <section class="card">
        ${!n ? html`<p>${this.t("no_night")}</p>` : html`
          <p class="quiet">${day(n.night, this.language)}</p>
          ${n.dry_run ? html`<p>${this.t("dry_run_night")}</p>` : nothing}
          ${n.forced ? html`<p>${this.t("forced_night")}</p>` : nothing}
          ${n.stopped ? html`<p class="refused">${this.t("stopped", {says: n.stopped})}</p>` : nothing}
          <ul class="plain">${n.zones.map((z) => html`<li><b>${z.name}</b>: ${z.says}${z.start
              ? html` <span class="quiet">(${time(z.start)}–${time(z.end)})</span>` : nothing}${
              z.outside ? html` <span class="quiet">· ${z.outside}</span>` : nothing}</li>`)}</ul>
          ${n.outside ? html`<p class="outside">${n.outside}</p>` : nothing}
          ${n.waits.length ? html`<ul class="plain quiet">${n.waits.map((w) =>
              html`<li>${this.t("waited", {minutes: w.minutes, says: w.says})}</li>`)}</ul>` : nothing}
          ${n.estimated ? html`<p class="quiet small">${this.t("estimated")}</p>` : nothing}`}
      </section>`;
  }

  private moneyPage(): TemplateResult {
    const m = this.view!.money;
    if (!m) return this.home();
    return html`<h2 class="page">${this.t("money")} · ${m.month}</h2>
      <section class="card">
        ${m.cap === null || m.fraction === null       // budget care yolo: the month has no cap
          ? html`<p class="lead">${this.t("money_spent_open", {spent: m.spent, days: m.days_left})}</p>`
          : html`<p class="lead">${this.t("money_spent", {spent: m.spent, cap: m.cap, days: m.days_left})}</p>
              ${bar(m.fraction, `${m.spent} / ${m.cap}`)}`}
        ${m.left !== null ? html`<p>${this.t("money_left", {left: m.left})}</p>` : nothing}
        ${m.limit ? html`<p class="quiet">${m.limit}</p>` : nothing}
        <p>${this.t("money_year", {spent: m.spent_12, year: m.year})}</p>
        ${bar(m.fraction_12, `${m.spent_12} / ${m.year}`)}
        ${m.outside ? html`<p class="quiet outside">${m.outside}</p>` : nothing}
        <p class="quiet">${this.t("money_extra", {extra: m.extra, extra_12: m.extra_12})}</p>
        ${m.need ? html`<p class="need">${m.need}</p>` : nothing}
        ${m.need_hint ? html`<p class="need-hint quiet small">${m.need_hint}</p>` : nothing}
        ${m.estimated ? html`<p class="quiet small">${this.t("money_estimated")}</p>` : nothing}
      </section>
      <section class="card">
        <h3>${this.t("spread")}</h3>
        <p class="quiet spread">${m.spread}</p>
        <p class="gone">${this.t("gone", {says: m.gone.says})}${!m.gone.at ? ""
          : m.gone.sent > 1 ? ` · ${this.t("gone_first", {when: when(m.gone.at, this.language)})}`
          : ` · ${when(m.gone.at, this.language)}`}</p>
      </section>
      <section class="card row">
        <p>${this.t("care")}</p>
        <button class="chip" ?disabled=${!m.care.choices?.length}
          @click=${() => { if (m.care.choices?.length) this.choose(this.t("care"), m.care); }}>
          ${m.care.label}${m.care.choices?.length ? html` ${caret}` : nothing}</button>
      </section>`;
  }

  private tankPage(): TemplateResult {
    const k = this.view!.tank;
    if (!k) return this.home();
    return html`<h2 class="page">${this.t("tank")}</h2>
      <section class="card">
        <p class="lead">${this.t("tank_level", {level: number(k.level_l, this.language),
                                                capacity: number(k.capacity_l, this.language)})}
          ${k.filling ? html`<span class="tag">${this.t("tank_filling")}</span>` : nothing}</p>
        ${bar(k.fraction, this.t("tank_level", {level: number(k.level_l, this.language),
                                                capacity: number(k.capacity_l, this.language)}))}
        <p>${this.t("tank_available", {available: number(k.available_l, this.language),
                                       reserve: number(k.reserve_l, this.language)})}</p>
        ${k.full_at ? html`<p class="quiet">${this.t("tank_full_at", {when: when(k.full_at, this.language)})}</p>` : nothing}
        <div class="actions">${this.button(k.full)}</div>
      </section>`;
  }

  /** For administrators only: the commands behind it refuse anyone else. */
  /** The dismissed warnings (D-62), newest first, each with Restore: administrators only. */
  private dismissedPage(): TemplateResult {
    const list = this.view!.dismissed;
    if (!list) return this.home();
    return html`<h2 class="page">${this.t("dismissed")}</h2>
      <section class="card">
        ${list.length ? list.map((d) => html`<div class="row dismissed">
            <p>${d.says}<span class="quiet"> · ${this.t("dismissed_at", {at: d.at})}${d.holds ? ""
              : ` · ${this.t("not_holding")}`}</span></p>
            <button class="text" ?disabled=${this.busy}
              @click=${() => void this.keyed("restore", d.key)}>${this.t("restore")}</button></div>`)
          : html`<p class="quiet">${this.t("dismissed_none")}</p>`}
      </section>`;
  }

  /** Dismiss or restore a warning (D-62); the view that follows shows where it went. */
  private async keyed(what: "dismiss" | "restore", key: string): Promise<void> {
    if (!this.hass) return;
    this.busy = true;
    try {
      await this.hass.callWS({type: `sprink_o_matic/${what}`, key});
      this.error = null;
    } catch (err) {
      this.error = this.reason(err);
    } finally {
      this.busy = false;
    }
  }

  private debugPage(): TemplateResult {
    const v = this.view!;
    if (!v.admin) return this.home();
    return html`<h2 class="page">${this.t("debug")}</h2>
      <sprink-o-matic-debug .hass=${this.hass} .words=${this.words} .language=${this.language}
        .names=${Object.fromEntries((v.zones ?? []).map((z) => [z.key, z.name]))}></sprink-o-matic-debug>`;
  }

  /** A press as a button; a refused one is disabled with its reason beside it, never hidden. */
  private button(action: Action, kind = "", fromItsPage = false, hold = false): TemplateResult {
    return html`<span class="press">
      <button class=${kind || "outline"} ?disabled=${!!action.refused || this.busy || hold}
        @click=${() => this.press(action, fromItsPage)}>${action.label}</button>
      ${action.refused ? html`<span class="refused small">${action.refused}</span>` : nothing}</span>`;
  }

  private question(): TemplateResult {
    return html`<div class="scrim" @click=${() => this.answer(false)}>
      <div class="dialog" role="alertdialog" aria-modal="true" aria-label=${this.asking!.action.label}
        @click=${(e: Event) => e.stopPropagation()}>
        <p>${this.asking!.text}</p>
        <div class="actions end">
          <button class="text" @click=${() => this.answer(false)}>${this.t("cancel")}</button>
          <button class="primary" @click=${() => this.answer(true)}>${this.t("confirm")}</button>
        </div>
      </div></div>`;
  }

  private picker(): TemplateResult {
    const {title, picker} = this.picking!;
    return html`<div class="scrim" @click=${() => this.dismiss()}>
      <div class="dialog" role="dialog" aria-modal="true" aria-label=${title} @click=${(e: Event) => e.stopPropagation()}>
        <h2>${title}</h2>
        ${(picker.choices ?? []).map((c) => html`<button class="option ${c.current ? "current" : ""}"
            ?disabled=${!!c.action.refused} aria-pressed=${c.current ? "true" : "false"}
            @click=${() => this.pick(c)}>${c.action.label}${c.action.refused
              ? html`<span class="refused small">${c.action.refused}</span>` : nothing}</button>`)}
        <div class="actions end"><button class="text" @click=${() => this.dismiss()}>${this.t("cancel")}</button></div>
      </div></div>`;
  }

  static styles = css`
    :host {
      display: block;
      min-height: 100vh;
      background: var(--primary-background-color, #fafafa);
      color: var(--primary-text-color, #212121);
      font-family: var(--paper-font-body1_-_font-family, Roboto, "Noto Sans", sans-serif);
      -webkit-font-smoothing: antialiased;
    }
    .toolbar {
      display: flex; align-items: center; gap: 8px; height: 56px; padding: 0 12px;
      background: var(--app-header-background-color, var(--primary-color, #03a9f4));
      color: var(--app-header-text-color, #fff);
      border-bottom: var(--app-header-border-bottom, none);
      position: sticky; top: 0; z-index: 2; box-sizing: border-box;
    }
    .toolbar h1 { flex: 1; margin: 0 0 0 4px; font-size: 20px; font-weight: 400; white-space: nowrap;
                  overflow: hidden; text-overflow: ellipsis; }
    .toolbar .chip { color: inherit; border-color: currentColor; background: transparent; }
    main { max-width: 960px; margin: 0 auto; padding: 16px 12px 48px; box-sizing: border-box; }
    .card {
      display: block; box-sizing: border-box; width: 100%; text-align: start;
      background: var(--ha-card-background, var(--card-background-color, #fff));
      color: inherit; border-radius: var(--ha-card-border-radius, 12px);
      border: 1px solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
      box-shadow: var(--ha-card-box-shadow, none);
      padding: 16px; margin: 0 0 12px; font: inherit;
    }
    .card.row { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
    .card.row p { margin: 0; flex: 1 1 200px; }
    .card.alert { border-color: var(--error-color, #db4437); border-width: 2px; }
    .row.warning, .row.dismissed { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .row.warning.error p { color: var(--error-color, #db4437); }
    .card.alert h2 { color: var(--error-color, #db4437); }
    h2 { font-size: 16px; font-weight: 500; margin: 0 0 8px; display: flex; align-items: center; gap: 8px; }
    h2.page { font-size: 20px; font-weight: 400; margin: 4px 4px 12px; }
    h3 { font-size: 16px; font-weight: 500; margin: 0 0 4px; }
    p { margin: 4px 0; line-height: 1.45; }
    .lead { font-size: 16px; }
    .quiet { color: var(--secondary-text-color, #727272); }
    .small { font-size: 13px; }
    .tag { font-size: 12px; font-weight: 500; padding: 2px 8px; border-radius: 10px;
           background: var(--secondary-background-color, #e5e5e5); color: var(--primary-text-color, #212121); }
    .due { color: var(--warning-color, #ffa600); font-weight: 500; }
    .error { color: var(--error-color, #db4437); font-weight: 500; }
    .extra { color: var(--warning-color, #ffa600); }
    .refused { color: var(--secondary-text-color, #727272); display: block; }
    ul.plain { list-style: none; padding: 0; margin: 6px 0; }
    ul.plain li { margin: 4px 0; line-height: 1.4; }
    .zone { padding: 12px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
    .zone:first-of-type { border-top: none; padding-top: 0; }
    .zone-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
    .marks { font-weight: 500; }
    .bar { height: 8px; border-radius: 4px; background: var(--secondary-background-color, #e5e5e5); overflow: hidden;
           margin: 6px 0; }
    .bar > span { display: block; height: 100%; background: var(--primary-color, #03a9f4); }
    details summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; }
    .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: flex-start; }
    .actions.end { justify-content: flex-end; }
    .press { display: inline-flex; flex-direction: column; gap: 2px; max-width: 100%; }
    button { font: inherit; cursor: pointer; }
    button:disabled { cursor: default; opacity: .5; }
    .primary, .outline, .danger, .text, .chip, .option, .link, .icon {
      min-height: 44px; border-radius: 22px; padding: 0 18px; font-weight: 500; letter-spacing: .02em;
      border: 1px solid transparent; background: none; color: var(--primary-color, #03a9f4);
    }
    .primary { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
    .outline { border-color: var(--divider-color, #c0c0c0); }
    .danger { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
    .chip { min-height: 44px; border-color: var(--divider-color, #c0c0c0); color: inherit; padding: 0 12px;
            display: inline-flex; align-items: center; gap: 4px; }
    .icon { width: 44px; padding: 0; color: inherit; display: inline-flex; align-items: center; justify-content: center; }
    .links { padding: 4px 0; }
    .link { display: flex; width: 100%; align-items: center; gap: 8px; border-radius: 0; color: inherit;
            padding: 0 16px; text-align: start; font-weight: 400; }
    .link > svg { margin-inline-start: auto; }
    .link .quiet { margin-inline-start: auto; }
    .link .quiet + svg { margin-inline-start: 0; }
    .link + .link { border-top: 1px solid var(--divider-color, #e0e0e0); }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 210px), 1fr)); gap: 12px; }
    .grid .card { margin: 0; cursor: pointer; }
    .figure { display: grid; grid-template-columns: minmax(80px, auto) 1fr; gap: 2px 12px; padding: 6px 0;
              border-bottom: 1px solid var(--divider-color, #e0e0e0); }
    .figure .small { grid-column: 2; }
    .field { display: flex; flex-direction: column; gap: 6px; }
    .input { display: inline-flex; align-items: center; gap: 8px; }
    input { font: inherit; min-height: 44px; width: 8em; padding: 0 10px; box-sizing: border-box;
            border-radius: 8px; border: 1px solid var(--divider-color, #c0c0c0);
            background: var(--card-background-color, #fff); color: inherit; }
    .banner { padding: 12px 16px; border-radius: 12px; margin-bottom: 12px; display: flex; gap: 12px;
              align-items: center; justify-content: space-between;
              background: var(--secondary-background-color, #e5e5e5); }
    .banner.error { background: var(--error-color, #db4437); color: var(--text-primary-color, #fff); }
    .banner.error .text { color: inherit; }
    .scrim { position: fixed; inset: 0; background: rgba(0, 0, 0, .45); display: flex; align-items: center;
             justify-content: center; z-index: 10; padding: 16px; }
    .dialog { background: var(--card-background-color, #fff); color: var(--primary-text-color, #212121);
              border-radius: 24px; padding: 24px; max-width: 420px; width: 100%; box-sizing: border-box; }
    .option { display: flex; flex-direction: column; align-items: flex-start; justify-content: center; width: 100%;
              border-radius: 12px; color: inherit; text-align: start; }
    .option.current { background: var(--secondary-background-color, #e5e5e5); }
    @media (min-width: 870px) { main { padding: 24px; } }
  `;
}

function bar(fraction: number, label: string): TemplateResult {
  const pct = Math.round(share(fraction) * 100);
  return html`<div class="bar" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow=${pct}
    aria-label=${label}><span style="width:${pct}%"></span></div>`;
}

const svg = (d: string) => html`<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path fill="currentColor" d=${d}></path></svg>`;
const burger = svg("M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z");
const arrow = svg("M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20z");
const chevron = svg("M8.59 16.59 13.17 12 8.59 7.41 10 6l6 6-6 6z");
const caret = svg("M7 10l5 5 5-5z");

if (!customElements.get("sprink-o-matic-panel")) {     // a second copy (a new ?v= after an update) is a no-op
  customElements.define("sprink-o-matic-panel", SprinkOMaticPanel);
}

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-panel": SprinkOMaticPanel;
  }
}
