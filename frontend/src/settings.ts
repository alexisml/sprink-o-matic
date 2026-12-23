// The settings view (F-232 stage 4, D-68), for administrators: the commands behind it refuse anyone else. A page's
// fields, words and values come from the integration (panel_settings.py), and so do what is refused and what a save
// asks. The page draws each field by its kind, keeps what was typed until it is saved or discarded, and sends only
// that. A field is shown when it isn't advanced, or the switch is on, or something is about it: a value typed, a
// problem, or the address (`?show=`).

import {LitElement, css, html, nothing, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {control, said, type Around, type Field} from "./controls";
import {number, say, when, type Words} from "./format";
import {chevron} from "./icons";
import {plain, same} from "./numbers";
import {shared} from "./styles";
import type {Figures, Hass, Question} from "./types";

/** The pages by their address, `/settings/<page>`; a zone's is `/settings/zones/<key>`. */
export const SETTINGS_PAGES = ["site", "tariff", "zones", "budget", "tank", "waits", "window", "probes", "inputs"];
const ZONES = "zones";
const NEW = "new-zone";                   // in a zone's place: one to add (a key has no dash)

/** What the commands call the page at an address: a zone's with its key, a new one's without. */
function named(at: string): {page: string; zone?: string} {
  const [page, zone] = at.split("/");
  return zone === undefined || zone === NEW ? {page} : {page, zone};
}

interface SettingsPage {
  page: string;
  zone: string | null;
  title: string;
  fields: Field[];
  says: string[];
  seen: string;                           // stands for the values, so a save can tell they changed elsewhere
}

interface Got {
  pages: {page: string; title: string}[];
  zones: {key: string; name: string}[];
  page: SettingsPage | null;
}

interface Problem {
  key: string | null;                     // null: about the page as a whole, or another page
  says: string;
  detail: string | null;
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
}

const ADVANCED = "sprink_o_matic_advanced";           // the switch, remembered by each browser
const CHECK_WAIT_MS = 600;                            // a change is checked once typing stops
export class SprinkOMaticSettings extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property() language = "en";
  @property({type: Boolean}) loaded = false;          // the integration is: a save reloads it
  @property() page: string | null = null;             // its address; null: the list of pages
  @property() show: string | null = null;             // the field the address names
  @property({attribute: false}) drafts = new Map<string, Draft>();       // by page: the panel keeps them
  @property({attribute: false}) ask!: (question: Question) => Promise<boolean>;

  @state() private got?: Got;
  @state() private problems: Problem[] = [];
  @state() private says: string[] | null = null;      // of the values typed; null: of those stored
  @state() private plans: Plans | null = null;
  @state() private noPlan: string | null = null;      // why there is none
  @state() private note: {says: string; error?: boolean} | null = null;
  @state() private busy = false;
  @state() private advanced = localStorage.getItem(ADVANCED) === "1";
  @state() private open: ReadonlySet<string> = new Set();                // the fields whose help is open

  private said: string | null = null;                 // to say on the page gone to
  private asked = 0;                                  // the latest read of the page: an older answer is dropped
  private checked = 0;                                // and the latest check or preview
  private timer?: number;

  disconnectedCallback(): void {
    super.disconnectedCallback();
    this.forget();
  }

  protected willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("page")) {
      this.got = undefined;
      this.note = this.said ? {says: this.said} : null;
      this.said = null;
      this.forget();
    }
  }

  protected updated(changed: PropertyValues): void {
    // Loaded again, the page is read again too: it may have been changed elsewhere. A save reads its own page
    // itself; another one opened meanwhile is read after it.
    const read = ["page", "language", "loaded"].some((k) => changed.has(k)) || changed.has("busy") && !this.got;
    if (read && this.loaded && !this.busy) void this.load();
    else if (changed.has("show")) this.reveal(this.show);
  }

  // ---- the page, and what is typed on it ---------------------------------------------------------------

  private get typed(): Record<string, unknown> {
    return this.drafts.get(this.page ?? "")?.values ?? {};
  }

  private t(key: string, vars: Record<string, string | number> = {}): string {
    return say(this.words, `page.${key}`, vars);
  }

  private call<T>(command: string, msg: Record<string, unknown>): Promise<T> {
    return this.hass!.callWS<T>({type: `sprink_o_matic/settings/${command}`, language: this.language, ...msg});
  }

  private failed(err: unknown): void {
    this.note = {says: this.t("failed", {error: (err as {message?: string})?.message ?? String(err)}), error: true};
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
      const draft = this.drafts.get(this.page ?? "");
      if (draft && got.page && draft.seen !== got.page.seen) {
        draft.seen = got.page.seen;                   // the next save goes onto the values now shown
        this.note = {says: this.t("settings_stale"), error: true};
      }
      if (draft && got.page) void this.check("check");
      if (first && this.show) void this.reveal(this.show);
      return true;
    } catch (err) {
      if (ask === this.asked) this.failed(err);
      return false;
    }
  }

  private async reveal(key: string | null | undefined): Promise<void> {
    await this.updateComplete;
    [...this.renderRoot.querySelectorAll<HTMLElement>(".setting")].find((e) => e.dataset.key === key)
      ?.scrollIntoView({block: "center"});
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
    this.note = {says: this.t(why), error: true};
    void this.reveal(this.problems.find((p) => p.key)?.key);
  }

  /** Save, asking first whatever the integration says to ask. With nothing typed too: a tank's sensor ignored since
   * Tank full is used again once the tank's page is saved (F-071). A zone's page also moves it up or removes it. */
  private async save(action?: "up" | "remove"): Promise<void> {
    if (this.busy) return;
    const page = this.page!, name = this.got!.zones.find((z) => z.key === named(page).zone)?.name ?? "";
    const what = {...named(page), seen: this.got!.page!.seen, ...(action ? {action} : {values: this.typed})};
    const remove = this.t("settings_zone_remove");
    const question = action === "remove" ? {label: `${remove}: ${name}`, yes: remove}
      : {label: this.t(action ? "settings_zone_up" : "settings_save"), yes: this.t("settings_anyway")};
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
      const to = action === "remove" ? ZONES : page === `${ZONES}/${NEW}` ? `${ZONES}/${got.zone}` : page;
      if (got.status === "saved" && to !== page) {
        this.said = this.t("settings_saved");
        this.go(to, true);
        return;
      }
      if (!await this.load()) return;
      this.note = got.status === "saved" ? {says: this.t("settings_saved")}
        : {says: this.t("settings_stale"), error: true};
    } catch (err) {
      this.failed(err);
    } finally {
      this.busy = false;
    }
  }

  private go(page: string, replace = false): void {
    this.dispatchEvent(new CustomEvent("settings-page", {detail: {page, replace}}));
  }

  // ---- drawing -----------------------------------------------------------------------------------------

  protected render(): TemplateResult {
    const note = this.note ? html`<div class=${this.note.error ? "banner error" : "banner"}
      role=${this.note.error ? "alert" : "status"}>${this.note.says}</div>`
      : !this.loaded && !this.busy ? html`<div class="banner">${this.t("unloaded")}</div>` : nothing;
    if (!this.got) return html`${note}${this.note?.error ? nothing : html`<p class="quiet">${this.t("loading")}</p>`}`;
    if (this.got.page) return this.settings(this.got.page, note);
    return html`${this.page === ZONES ? this.zones(this.got) : this.list(this.got.pages)}${note}`;
  }

  private list(pages: Got["pages"]): TemplateResult {
    return html`<h2 class="page">${this.t("settings")}</h2>
      <nav class="card links" aria-label=${this.t("settings")}>${pages.map((p) => this.link(p.page, p.title))}</nav>
      <p class="quiet small rest">${this.t("settings_rest")}</p>`;
  }

  private zones(got: Got): TemplateResult {
    const title = got.pages.find((p) => p.page === ZONES)?.title ?? "";
    return html`<h2 class="page">${title}</h2>
      <nav class="card links" aria-label=${title}>
        ${got.zones.map((z) => this.link(`${ZONES}/${z.key}`, z.name))}
        ${this.link(`${ZONES}/${NEW}`, this.t("settings_zone_add"))}</nav>`;
  }

  /** To a page of the settings, marked while something typed on it, or under it, isn't saved. */
  private link(to: string, title: string): TemplateResult {
    const unsaved = [...this.drafts.keys()].some((k) => k === to || k.startsWith(`${to}/`));
    return html`<button class="link" @click=${() => this.go(to)}>${title}${
      unsaved ? html`<span class="quiet">${this.t("settings_unsaved")}</span>` : nothing}${chevron}</button>`;
  }

  private settings(page: SettingsPage, note: TemplateResult | typeof nothing): TemplateResult {
    const about = new Set([this.show, ...Object.keys(this.typed), ...this.problems.map((p) => p.key)]);
    const shown = page.fields.filter((f) => !f.advanced || this.advanced || about.has(f.key));
    const hidden = page.fields.filter((f) => f.changed && !shown.includes(f)).length;
    const zone = page.page === ZONES ? this.got!.zones.findIndex((z) => z.key === page.zone) : -1;
    const title = page.page !== ZONES ? page.title : this.got!.zones[zone]?.name ?? this.t("settings_zone_add");
    const cards = [false, true].map((e) => ({entities: e, fields: shown.filter((f) => (f.kind === "entity") === e)}));
    if (page.fields[0]?.kind === "entity") cards.reverse();              // the page of the inputs: they come first
    return html`
      <div class="head"><h2 class="page">${title}</h2>
        ${Object.keys(this.typed).length ? html`<span class="unsaved small">${this.t("settings_unsaved")}</span>` : nothing}
        <label class="switch"><input type="checkbox" role="switch" .checked=${this.advanced}
          @change=${this.toggle}>${this.t("settings_advanced")}</label></div>
      ${hidden ? html`<p class="quiet small hidden">${hidden === 1 ? this.t("settings_hidden_one")
        : this.t("settings_hidden", {count: hidden})}</p>` : nothing}
      ${(this.says ?? page.says).map((s) => html`<p class="quiet says">${s}</p>`)}
      <fieldset ?disabled=${this.busy}>
      ${shown.length ? nothing : html`<p class="quiet none">${this.t("settings_all_advanced")}</p>`}
      ${cards.filter((c) => c.fields.length).map((c) => html`<section class="card">
          ${c.entities ? html`<h2>${this.t("settings_entities")}</h2>` : nothing}
          ${c.fields.map((f) => this.field(f))}</section>`)}
      </fieldset>
      ${this.plans ? this.preview(this.plans) : nothing}
      ${this.noPlan ? html`<p class="banner no-plan" role="status">${this.noPlan}</p>` : nothing}
      ${note}
      ${this.problems.filter((p) => !p.key).map((p) => html`<p class="error problem" role="alert">${reason(p)}</p>`)}
      <div class="actions end">
        ${zone >= 0 ? html`<span class="zone">
          <button class="text error" ?disabled=${this.busy}
            @click=${() => void this.save("remove")}>${this.t("settings_zone_remove")}</button>
          ${zone ? html`<button class="text" ?disabled=${this.busy}
            @click=${() => void this.save("up")}>${this.t("settings_zone_up")}</button>` : nothing}</span>` : nothing}
        ${Object.keys(this.typed).length ? html`
          <button class="text" ?disabled=${this.busy} @click=${this.discard}>${this.t("settings_discard")}</button>
          <button class="outline" ?disabled=${this.busy}
            @click=${() => void this.check("preview")}>${this.t("settings_preview")}</button>` : nothing}
        <button class="primary" aria-busy=${this.busy ? "true" : "false"} ?disabled=${!this.loaded && !this.busy}
          @click=${() => void this.save()}>${this.t("settings_save")}</button>
      </div>`;
  }

  private toggle(e: Event): void {
    this.advanced = (e.target as HTMLInputElement).checked;
    localStorage.setItem(ADVANCED, this.advanced ? "1" : "0");
  }

  private field(f: Field): TemplateResult {
    const problems = this.problems.filter((p) => p.key === f.key);
    const typed = f.key in this.typed;
    const open = this.open.has(f.key);
    return html`<div class="setting${problems.length ? " bad" : ""}${typed ? " typed" : ""}${
        f.key === this.show ? " shown" : ""}" data-key=${f.key} role="group" aria-label=${f.label}>
      <div class="name"><span>${f.label}</span>
        <button class="icon help" aria-expanded=${open ? "true" : "false"} aria-label=${this.t("settings_help", {label: f.label})}
          @click=${() => this.help(f.key, !open)}>?</button></div>
      ${control(f, typed ? this.typed[f.key] : f.value, this.around(f))}
      ${problems.map((p) => html`<p class="error small problem" role="alert">${reason(p)}</p>`)}
      ${open ? html`<p class="quiet small">${f.help}</p>${this.limits(f)}` : nothing}
    </div>`;
  }

  private around(f: Field): Around {
    return {hass: this.hass, language: this.language, busy: this.busy,
            t: (key, vars) => this.t(key, vars), set: (value) => this.type(f, value)};
  }

  private help(key: string, open: boolean): void {
    const now = new Set(this.open);
    if (open) now.add(key); else now.delete(key);
    this.open = now;
  }

  /** What a number may be, and the default of any setting that has one. */
  private limits(f: Field): TemplateResult | typeof nothing {
    const text = (v: unknown) => said(v, f, this.around(f));
    const parts = [
      typeof f.low === "number" && `${f.above_low ? ">" : "≥"} ${text(f.low)}`,
      typeof f.high === "number" && `≤ ${text(f.high)}`,
      plain(f.default) !== null && this.t("settings_default", {value: text(f.default)})];
    return parts.some(Boolean) ? html`<p class="quiet small limits">${parts.filter(Boolean).join(" · ")}</p>` : nothing;
  }

  private preview(plans: Plans): TemplateResult {
    const litres = (x: number) => number(x, this.language);
    return html`<section class="card preview" role="status">
      ${([[this.t("settings_plan_now"), plans.now], [this.t("settings_plan_changed"), plans.changed]] as const).map(([title, p]) => html`
        <div><h2>${title}</h2>
          <p>${this.t("force_total", {litres: litres(p.litres), minutes: p.minutes})}</p>
          <p class="quiet">${this.t("cost", {cost: p.cost})}</p>
          ${p.start ? html`<p class="quiet">${this.t("force_starts", {when: when(p.start, this.language)})}</p>` : nothing}
          ${p.zones.map((z) => html`<p class="small"><b>${z.name}</b> ${this.t("force_zone",
            {mm: number(z.mm, this.language, 1), litres: litres(z.litres), minutes: z.minutes})}
            <span class="quiet">${z.says}</span></p>`)}</div>`)}
    </section>`;
  }

  static styles = [shared, css`
    :host { display: block; }
    fieldset { border: none; margin: 0; padding: 0; min-width: 0; }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
    .unsaved { margin-inline-end: auto; padding: 2px 10px; border-radius: 12px; color: var(--primary-color, #03a9f4);
               border: 1px solid currentColor; }
    .switch { display: inline-flex; align-items: center; gap: 8px; min-height: 44px; cursor: pointer; padding: 0 4px; }
    .hidden, .says, .rest, .none { margin: 0 4px 12px; }
    .setting { padding: 8px 0 14px; border-top: 1px solid var(--divider-color, #e0e0e0); }
    .setting:first-of-type { border-top: none; padding-top: 0; }
    .setting.shown { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 4px; border-radius: 4px; }
    .setting.bad input, .setting.bad select { border-color: var(--error-color, #db4437); }
    .problem::first-letter { text-transform: uppercase; }
    .name { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
    .typed .name span { font-weight: 500; }
    .typed .name span::after { content: " •"; color: var(--primary-color, #03a9f4); }
    .help { color: var(--secondary-text-color, #727272); }
    input[type="checkbox"] { width: 24px; min-height: 24px; height: 24px; margin: 0; padding: 0;
                             accent-color: var(--primary-color, #03a9f4); }
    select { font: inherit; min-height: 44px; max-width: 100%; padding: 0 10px; box-sizing: border-box;
             border-radius: 8px; border: 1px solid var(--divider-color, #c0c0c0);
             background: var(--card-background-color, #fff); color: inherit; }
    .setting.bad textarea { border-color: var(--error-color, #db4437); }
    ha-selector { display: block; max-width: 480px; }
    input.wide, textarea { width: 100%; max-width: 480px; }
    textarea { font: inherit; font-family: monospace; padding: 10px; box-sizing: border-box; border-radius: 8px;
               border: 1px solid var(--divider-color, #c0c0c0); background: var(--card-background-color, #fff); color: inherit; }
    .months { display: grid; grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: 4px 12px; max-width: 600px; }
    .months input.number { width: 100%; }
    .rows { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 44px; gap: 8px; max-width: 400px; align-items: center; }
    .rows input { width: 100%; }
    .zone { margin-inline-end: auto; }
    .zone .error { color: var(--error-color, #db4437); }
    .preview { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr)); gap: 12px; }
  `];
}

const reason = (p: Problem): string => p.detail ? `${p.says} (${p.detail})` : p.says;

if (!customElements.get("sprink-o-matic-settings")) {
  customElements.define("sprink-o-matic-settings", SprinkOMaticSettings);
}

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-settings": SprinkOMaticSettings;
  }
}
