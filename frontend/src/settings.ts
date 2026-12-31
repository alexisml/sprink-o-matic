// The settings view (F-232 stage 4, D-68), for administrators: the commands behind it refuse anyone else. A page's
// fields, words and values come from the integration (panel_settings.py), and so do what is refused and what a save
// asks. The page draws each field by its kind, keeps what was typed until it is saved or discarded, and sends only
// that. A field is shown when it isn't advanced, or the switch is on, or something is about it: a value typed, a
// problem, or the address (`?show=`).

import {LitElement, css, html, nothing, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {control, type Around, type Field} from "./controls";
import {ENGLISH, about, number, say, when, written, type Locale, type Vars, type Words} from "./format";
import {alert, button, card, elements, failure, links, lost, more, spinner, toast, toggle, type Link, type Note} from "./ha";
import {plain, same} from "./numbers";
import {shared} from "./styles";
import type {Figures, Hass, Question} from "./types";

/** The pages by their address, `/settings/<page>`; a zone's is `/settings/zones/<key>`. */
export const SETTINGS_PAGES = ["site", "tariff", "zones", "budget", "tank", "waits", "window", "probes", "home",
  "inputs"];
const ZONES = "zones";
const NEW = "new-zone";                   // in a zone's place: one to add (a key has no dash)
const NEW_ZONE = `${ZONES}/${NEW}`;

/** What the commands call the page at an address: a zone's with its key, a new one's without. */
function named(at: string): {page: string; zone?: string} {
  const [page, zone] = at.split("/");
  return zone === undefined || zone === NEW ? {page} : {page, zone};
}

interface SettingsPage {
  page: string;
  zone: string | null;
  title: string;
  about: string;                          // what it is for
  more: {says: string; manual: string} | null;        // what few people need of it, and where the manual has it
  fields: Field[];
  says: string[];
  seen: string;                           // stands for the values, so a save can tell they changed elsewhere
}

interface Got {
  pages: {page: string; title: string; about: string}[];
  zones: {key: string; name: string}[];
  page: SettingsPage | null;
}

interface Problem {
  key: string | null;                     // null: about the page as a whole, or another page
  says: string;
}

interface Checked {
  problems: Problem[];
  asks: string[];
  confirm: string | null;
  zone: string | null;                    // a new one's key too
  says: string[];
}

type Plans = {now: Figures; changed: Figures};          // the next night as it is, and with what was typed
type Saved = {status: "stale"; zone?: undefined} | (Checked & {status: "saved" | "refused" | "ask"});

/** What was typed on a page and not saved, onto the values `seen` stands for. */
export interface Draft {
  seen: string;
  values: Record<string, unknown>;
  unsure?: boolean;                       // its save had no answer: it may be stored
}

const ADVANCED = "sprink_o_matic_advanced";           // the switch, remembered by each browser
const CHECK_WAIT_MS = 600;                            // a change is checked once typing stops
export class SprinkOMaticSettings extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property({attribute: false}) locale: Locale = ENGLISH;
  @property({type: Boolean}) loaded = false;          // the integration is: a save reloads it
  @property({type: Boolean}) lost = false;            // the connection is: nothing can be sent
  @property() page: string | null = null;             // its address; null: the list of pages
  @property() show: string | null = null;             // the field the address names
  @property({attribute: false}) drafts = new Map<string, Draft>();       // by page: the panel keeps them
  @property({attribute: false}) tonight: string[] = [];                 // what a save would change of tonight's
  @property({attribute: false}) ask!: (question: Question) => Promise<boolean>;

  @state() private got?: Got;
  @state() private problems: Problem[] = [];
  @state() private says: string[] | null = null;      // of the values typed; null: of those stored
  @state() private plans: Plans | null = null;
  @state() private noPlan: string | null = null;      // why there is none
  @state() private note: Note & {passing?: boolean} | null = null;         // passing: a read that works ends it
  @state() private busy = false;
  @state() private advanced = localStorage.getItem(ADVANCED) === "1";

  private asked = 0;                                  // the latest read of the page: an older answer is dropped
  private checked = 0;                                // and the latest check or preview
  private timer?: number;
  private letGo: () => void = () => {};               // of the field kept in view (`reveal`)

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.forget();
    this.letGo();
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("page")) {
      this.got = undefined;
      this.note = null;
      this.forget();
      this.letGo();
    }
  }

  protected updated(changed: PropertyValues): void {
    this.dispatchEvent(new Event("settings-drawn"));             // the drafts may have changed: the panel marks them
    // Loaded again, the page is read again too: it may have been changed elsewhere. A save reads its own page
    // itself; another one opened meanwhile is read after it.
    const read = ["page", "locale", "loaded", "lost"].some((k) => changed.has(k)) || changed.has("busy") && !this.got;
    if (read && this.loaded && !this.lost && !this.busy) void this.load();
    else if (changed.has("show")) void this.reveal(this.show);
  }

  // ---- the page, and what is typed on it ---------------------------------------------------------------

  private get typed(): Record<string, unknown> {
    return this.drafts.get(this.page ?? "")?.values ?? {};
  }

  private readonly t = (key: string, vars: Vars = {}): string => say(this.words, `page.${key}`, vars, this.locale);

  private async call<T>(command: string, msg: Record<string, unknown>): Promise<T> {
    const {language} = this.locale;
    return written(await this.hass!.callWS<T>({type: `sprink_o_matic/settings/${command}`, language, ...msg}), this.locale);
  }

  /** `unknown`: what isn't known with no answer to a save. Of a read there is nothing to say once another works. */
  private failed(err: unknown, unknown = "", page = this.page ?? ""): void {
    if (named(page).zone && (err as {code?: string})?.code === "not_found") {       // removed meanwhile, elsewhere
      this.drafts.delete(page);
      toast(this, this.t("settings_zone_gone"));
      if (page === this.page) this.go(ZONES, true);
      return;
    }
    this.note = {...failure(this.t, err, "failed", unknown), passing: !unknown && lost(err)};
  }

  /** What was checked or worked out for the values typed, gone, and no answer for them still to come. */
  private forget(): void {
    window.clearTimeout(this.timer);
    this.checked++;
    this.problems = [];
    this.says = null;
    this.plans = this.noPlan = null;
  }

  /** The page as it is stored now; false if it couldn't be read. */
  private async load(): Promise<boolean> {
    const ask = ++this.asked;
    try {
      const got = await this.call<Got>("get", this.page && this.page !== ZONES ? named(this.page) : {});
      if (ask !== this.asked) return true;
      const first = !this.got;
      const zones = new Set([NEW, ...got.zones.map((z) => z.key)]);
      for (const at of this.drafts.keys()) {          // of a zone removed elsewhere: nothing left to save it on
        if (at.startsWith(`${ZONES}/`) && !zones.has(at.split("/")[1])) this.drafts.delete(at);
      }
      this.got = got;
      if (first || this.note?.passing) this.note = null;
      await this.settle(got);
      if (ask !== this.asked) return true;
      const draft = this.left(this.page ?? "", got.page);
      if (draft && got.page && draft.seen !== got.page.seen) {
        draft.seen = got.page.seen;                   // the next save goes onto the values now shown
        this.note = {level: "error", says: this.t("settings_stale")};
      }
      if (draft && got.page) void this.check("check");
      if (first && this.show) void this.reveal(this.show);
      return true;
    } catch (err) {
      if (ask === this.asked) this.failed(err);
      return false;
    }
  }

  /** The other saves with no answer: their pages are read too, so none of them stays marked if it was stored. A new
   * zone's was if there is one of its name, which a save refuses to have twice: its page is then that zone's. */
  private async settle({zones}: Got): Promise<void> {
    for (const [at, draft] of [...this.drafts].filter(([, {unsure}]) => unsure)) {
      const zone = at === NEW_ZONE && zones.find(({name}) => name === draft.values.name);
      if (zone) {
        this.drafts.delete(at);
        if (at === this.page) this.go(`${ZONES}/${zone.key}`, true);
      } else if (at !== this.page) this.left(at, (await this.call<Got>("get", named(at))).page);
      draft.unsure = false;
    }
  }

  /** What is typed on a page and not stored yet: a save with no answer may have been. With nothing left, it was. */
  private left(at: string, page: SettingsPage | null): Draft | undefined {
    const draft = this.drafts.get(at);
    if (!draft || !page) return draft;
    for (const f of page.fields) if (f.key in draft.values && same(draft.values[f.key], f.value)) delete draft.values[f.key];
    if (Object.keys(draft.values).length) return draft;
    this.drafts.delete(at);
    if (at === this.page) this.note = null;
    return undefined;
  }

  /** Brings a field into view, and keeps it there while the page grows: Home Assistant loads what draws a field
   * when it is first needed, so the fields are empty at first, and nothing says when the last one has its size. The
   * person's first move ends it: from then on the page is theirs. */
  private async reveal(key: string | null | undefined): Promise<void> {
    this.letGo();
    await this.updateComplete;
    const field = [...this.renderRoot.querySelectorAll<HTMLElement>(".setting")].find((e) => e.dataset.key === key);
    if (!field || !this.isConnected) return;
    this.letGo();                                     // another one asked for meanwhile
    const grown = new ResizeObserver(() => field.scrollIntoView({block: "center"})), moved = new AbortController();
    this.letGo = () => {
      grown.disconnect();
      moved.abort();
    };
    for (const move of ["pointerdown", "wheel", "touchstart", "keydown"]) {
      window.addEventListener(move, () => this.letGo(), {capture: true, passive: true, signal: moved.signal});
    }
    grown.observe(this);                              // it answers once at the start too: the first scroll
  }

  private type(field: Field, value: unknown): void {
    const page = this.page!, {seen} = this.got!.page!;
    const values = {...this.typed, [field.key]: field.kind === "rows" ? value : plain(value)};     // no rows: a value
    if (same(value, field.value)) delete values[field.key];
    if (Object.keys(values).length) this.drafts.set(page, {seen, values});
    else this.drafts.delete(page);
    this.note = null;
    this.plans = this.noPlan = null;
    window.clearTimeout(this.timer);
    this.checked++;                                   // an answer still to come is for other values
    this.timer = window.setTimeout(() => void this.check("check"), CHECK_WAIT_MS);
    this.requestUpdate();
  }

  private discard(): void {
    this.drafts.delete(this.page!);
    this.note = null;
    this.forget();
    this.requestUpdate();
  }

  /** What is wrong with the values typed; with `preview`, the next night's plan with them too. */
  private async check(command: "check" | "preview"): Promise<void> {
    window.clearTimeout(this.timer);
    const ask = ++this.checked;
    try {
      const got = await this.call<Checked & {plans?: Plans | null; note?: string | null}>(
        command, {...named(this.page!), values: this.typed});
      if (ask !== this.checked) return;
      this.problems = got.problems;
      this.says = got.says;
      this.plans = got.plans ?? null;
      this.noPlan = got.note ?? null;
      if (command === "preview" && got.problems.length) this.refused("settings_unplanned");
    } catch (err) {
      if (ask === this.checked) this.failed(err);
    }
  }

  private refused(why = "settings_refused"): void {
    this.note = {level: "error", says: this.t(why)};
    void this.reveal(this.problems.find((p) => p.key)?.key);
  }

  /** Save, asking first whatever the integration says to ask. With nothing typed too: a tank's sensor ignored since
   * Tank full is used again once the tank's page is saved (F-071). A zone's page also moves it up or removes it. */
  private async save(action?: "up" | "remove"): Promise<void> {
    if (this.busy) return;
    const page = this.page!, name = this.got!.zones.find((z) => z.key === named(page).zone)?.name ?? "";
    const what = {...named(page), seen: this.got!.page!.seen, ...(action ? {action} : {values: this.typed})};
    const remove = this.t("settings_zone_remove");
    const question = action === "remove" ? {title: `${remove}: ${name}`, yes: remove, danger: true}
      : {title: this.t("settings_ask"), yes: this.t("settings_anyway")};
    this.forget();
    this.note = null;
    this.busy = true;
    try {
      let got = await this.call<Saved>("save", what);
      while (got.status === "ask") {                  // again if what it asks changed meanwhile
        if (!await this.ask({...question, says: got.asks})) {
          if (page === this.page && this.drafts.has(page)) void this.check("check");       // marked again
          return;
        }
        got = await this.call<Saved>("save", {...what, confirm: got.confirm});
      }
      if (got.status === "saved" && action !== "up") this.drafts.delete(page);
      if (page !== this.page) return;                 // left meanwhile
      if (got.status === "refused") {
        this.problems = got.problems;
        this.refused();
        return;
      }
      const to = action === "remove" ? ZONES : page === NEW_ZONE ? `${ZONES}/${got.zone}` : page;
      if (got.status === "saved" && to !== page) {
        toast(this, this.t("settings_saved"));
        this.go(to, true);
        return;
      }
      if (!await this.load()) return;
      if (got.status === "saved") toast(this, this.t("settings_saved"));
      else this.note = {level: "error", says: this.t("settings_stale")};
    } catch (err) {
      const draft = this.drafts.get(page);
      if (draft && lost(err)) draft.unsure = true;
      this.failed(err, this.t("lost_done"), page);
    } finally {
      this.busy = false;
    }
  }

  private go(page: string, replace = false): void {
    this.dispatchEvent(new CustomEvent("settings-page", {detail: {page, replace}}));
  }

  // ---- drawing -----------------------------------------------------------------------------------------

  protected render(): TemplateResult {
    const note = this.note ? alert(this.note.level, this.note.says, nothing, "said")
      : !this.loaded && !this.busy ? alert("info", this.t("unloaded")) : nothing;
    if (!this.got) return html`${note}${this.note ? nothing : spinner(this.t("loading"))}`;
    if (this.got.page) return this.settings(this.got.page, note);
    return html`${this.page === ZONES ? this.zones(this.got) : this.list(this.got.pages)}${note}`;
  }

  private list(pages: Got["pages"]): TemplateResult {
    return html`${links(this.t("settings"), pages.map((p) => this.link(p.page, p.title, p.about)))}
      <p class="quiet small rest">${this.t("settings_rest")}</p>`;
  }

  private head(title: string, about = ""): TemplateResult {
    return html`<h2 class="page">${title}</h2><p class="about">${about}</p>`;
  }

  private zones(got: Got): TemplateResult {
    const {title = "", about} = got.pages.find((p) => p.page === ZONES) ?? {};
    return html`${this.head(title, about)}${links(title, [...got.zones.map((z) => this.link(`${ZONES}/${z.key}`, z.name)),
                                                          this.link(NEW_ZONE, this.t("settings_zone_add"))])}`;
  }

  /** To a page of the settings, marked while something typed on it, or under it, isn't saved. */
  private link(to: string, title: string, says?: string): Link {
    const unsaved = [...this.drafts.keys()].some((k) => k === to || k.startsWith(`${to}/`));
    return {title, says, mark: unsaved ? this.t("settings_unsaved") : null, go: () => this.go(to)};
  }

  private settings(page: SettingsPage, note: TemplateResult | typeof nothing): TemplateResult {
    const about = new Set([this.show, ...Object.keys(this.typed), ...this.problems.map((p) => p.key)]);
    const shown = page.fields.filter((f) => !f.advanced || this.advanced || about.has(f.key));
    const hidden = page.fields.filter((f) => f.changed && !shown.includes(f)).length;
    const zone = page.page === ZONES ? this.got!.zones.findIndex((z) => z.key === page.zone) : -1;
    const title = page.page !== ZONES ? page.title : this.got!.zones[zone]?.name ?? this.t("settings_zone_add");
    const cards = [false, true].map((e) => ({entities: e, fields: shown.filter((f) => (f.kind === "entity") === e)}));
    if (page.fields[0]?.kind === "entity") cards.reverse();              // the page of the inputs: they come first
    const typed = Object.keys(this.typed).length > 0;
    return html`
      ${this.head(title, page.about)}
      ${this.tonight.map((says) => alert("info", says, nothing, "tonight"))}
      ${(this.says ?? page.says).map((s) => html`<p class="quiet says">${s}</p>`)}
      ${page.fields.some((f) => f.advanced) ? html`<div class="advanced">${toggle({label: this.t("settings_advanced"),
        help: [this.t("settings_advanced_help"), hidden === 1 ? this.t("settings_hidden_one")
          : hidden ? this.t("settings_hidden", {count: hidden}) : ""].join(" ").trim()},
        this.advanced, (on) => this.toggle(on))}</div>` : nothing}
      ${shown.length ? nothing : html`<p class="quiet none">${this.t("settings_all_advanced")}</p>`}
      ${cards.filter((c) => c.fields.length).map((c) =>
        card(c.entities ? this.t("settings_entities") : "", c.fields.map((f) => this.field(f))))}
      ${zone >= 0 ? card(this.t("settings_zone_this"), html`<p class="quiet">${this.t("settings_zone_hint")}</p>
        <div class="actions">
          ${zone ? button(this.t("settings_zone_up"), () => void this.save("up"), {disabled: this.busy || this.lost}) : nothing}
          ${button(this.t("settings_zone_remove"), () => void this.save("remove"), {kind: "danger", disabled: this.busy || this.lost})}</div>`)
        : nothing}
      ${this.plans ? this.preview(this.plans) : nothing}
      ${this.noPlan ? alert("info", this.noPlan, nothing, "no-plan") : nothing}
      ${note}
      ${this.problems.filter((p) => !p.key).map((p) => alert("error", p.says, nothing, "refused"))}
      <div class=${typed ? "save pending" : "save"}>
        ${typed ? html`<span class="quiet">${this.t("settings_pending")}</span>
          ${button(this.t("settings_discard"), () => this.discard(), {kind: "text", disabled: this.busy})}
          ${button(this.t("settings_preview"), () => void this.check("preview"), {disabled: this.busy || this.lost})}` : nothing}
        ${button(this.t("settings_save"), () => void this.save(),
                 {kind: "main", busy: this.busy, disabled: this.lost || !this.loaded && !this.busy})}
      </div>
      ${page.more ? more(this.t("settings_more"), html`<p>${page.more.says}</p>
        <p><a href=${page.more.manual} target="_blank" rel="noreferrer">${this.t("settings_manual")}</a></p>`, {name: "about-more"}) : nothing}`;
  }

  private toggle(on: boolean): void {
    this.advanced = on;
    localStorage.setItem(ADVANCED, on ? "1" : "0");
  }

  private field(f: Field): TemplateResult {
    const problems = this.problems.filter((p) => p.key === f.key).map((p) => p.says);
    const typed = f.key in this.typed;
    const around: Around = {hass: this.hass, locale: this.locale, busy: this.busy, error: problems.join(" ") || null,
                            t: (key, vars) => this.t(key, vars), set: (value) => this.type(f, value)};
    return html`<div class="setting${problems.length ? " bad" : ""}${typed ? " typed" : ""}${f.key === this.show ? " shown" : ""}"
        data-key=${f.key} role="group" aria-label=${f.label}>
      ${control(f, typed ? this.typed[f.key] : f.value, around)}
    </div>`;
  }

  private preview(plans: Plans): TemplateResult {
    const marked = (figure: string, estimated = true) => about((key, vars) => this.t(key, vars), figure, estimated);
    const litres = (x: number, estimated: boolean) => marked(number(x, this.locale), estimated);
    return html`<div role="status">${card("", html`<div class="preview">${([[this.t("settings_plan_now"), plans.now], [this.t("settings_plan_changed"), plans.changed]] as const).map(([title, p]) => html`
        <div><h2>${title}</h2>
          <p>${this.t("force_total", {litres: litres(p.litres, p.estimated), minutes: p.minutes})}</p>
          <p class="quiet">${this.t("cost", {cost: marked(p.cost)})}</p>
          ${p.start ? html`<p class="quiet">${this.t("force_starts", {when: when(p.start, this.locale)})}</p>` : nothing}
          ${p.zones.map((z) => html`<p class="small"><b>${z.name}</b> ${this.t("force_zone",
            {mm: number(z.mm, this.locale, 1), litres: litres(z.litres, z.estimated), minutes: z.minutes})}
            <span class="quiet">${z.says}</span></p>`)}</div>`)}</div>`)}</div>`;
  }

  static styles = [shared, elements, css`
    :host { display: block; }
    .says, .rest, .none, .advanced { margin: 0 4px 12px; }
    .setting.shown { outline: 2px solid var(--primary-color); outline-offset: 4px; border-radius: 4px; }
    .label { margin: 0; }
    .months { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 8px 12px; margin-top: 8px; }
    .check { display: flex; align-items: center; gap: 8px; min-height: 44px; }
    .tariff { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 48px; gap: 8px; align-items: end; margin-top: 8px; }
    .preview { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 12px; }
    .save { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 8px; margin: 0 0 16px; }
    .save .quiet { margin-inline-end: auto; }
    .save.pending { position: sticky; bottom: 0; z-index: 1; padding: 8px 12px calc(8px + var(--under, 0px)); background: var(--card-background-color);
                    border-top: 1px solid var(--divider-color); }
  `];
}

if (!customElements.get("sprink-o-matic-settings")) {
  customElements.define("sprink-o-matic-settings", SprinkOMaticSettings);
}

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-settings": SprinkOMaticSettings;
  }
}
