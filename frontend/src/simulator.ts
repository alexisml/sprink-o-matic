// The simulator (F-217, D-80, D-81), for administrators: past days replayed with other settings, beside the same days as
// the settings are today. What can be tried and over which days comes from the integration (panel_simulator.py), and so
// do the run and its words (simulate.py). It opens no valve, and changes the settings only when a trial is applied (D-82).

import {LitElement, css, html, nothing, type CSSResult, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {control, dated, said, type Around, type Field} from "./controls";
import {deficitStyle, drawn, legend, look, share, spare, type Line, type Point} from "./deficit";
import {about, number, readable, say, weekStart, type Words} from "./format";
import {alert, button, card, elements, failure, has, lost, more, options, spinner, type Content, type Note} from "./ha";
import {glance} from "./home";
import {MARKS, svg} from "./icons";
import {UNREADABLE, plain, same} from "./numbers";
import {shared} from "./styles";
import type {Day, Hass, Question, Tone} from "./types";

const CARE = "care";                      // a run takes it by its own name, and the settings by their paths
const DATES = "dates";                    // in a month's place: two dates to choose
const DAY_MS = 86_400_000;
const KEPT_MOST = 2;                      // the table has room for them and today's
const WEEK = 7, CROWDED = {zones: 2, days: 14};      // with more of both, the charts have one zone at a time
/** From a night of the calendar to another, by the keyboard. */
const STEPS: Record<string, number> = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -WEEK, ArrowDown: WEEK, Home: -Infinity, End: Infinity};

/** A night's mark by what it did for the whole garden (core/sim_report.py, NightReason), as Home's of a zone's day. */
const NIGHTS: Record<string, [kind: Day["kind"], tone: Tone]> = {
  watered: ["watered", "good"], problem: ["problem", "bad"], money: ["problem", "bad"], rain: ["rained", "good"],
  waited: ["waited", "wait"], rested: ["waited", "wait"], not_needed: ["nothing", "off"]};

interface Tried extends Field {
  path: string;
  zone: string | null;
}

interface Info {
  entry_id: string;
  fields: Tried[];
  money: Record<string, string>;          // the money of today's settings, as the integration writes it
  year: number;                           // the most for 12 months
  own_rest: string[];
  made_with: string;                      // stands for today's settings and care
  rain_gauge: boolean;
  days_max: number;
  first_day: string | null;               // it can be still to come; null: no history
  last_day: string;
  months: {start: string; days: number; budget: string; ready: boolean; enough: boolean}[];
  mid_month: string;
  manual: string;
}

interface Report {
  totals: {litres: Record<string, number>; nights_watered: number};
  real: {kind: string; litres: Record<string, number>; days_watered: number; dry_run_l: Record<string, number>;
         outside_l: Record<string, number>} | null;
  gaps: {days: string[]};
  due_mm: Record<string, number>;         // the deficit at which each zone waters in that run
  days: {date: string; litres: Record<string, number>; past_due: string[];
         deficits_mm: Record<string, number>;             // at the day's end
         reason: string | null;           // null: the days end before its night does
         says: string[]}[];               // what the night did, a line for each zone; none while it isn't over
  notes: string[];
  note_keys: string[];
  money: Record<string, string>;
  made_with: string;
}

interface Days {
  first: string;                          // both counted
  last: string;
}

interface Trial extends Days {
  n: number;                              // 0: as it was before the last one applied
  changes: Record<string, unknown>;       // by path
  info: Info;                             // the settings it was made beside
  report: Report;
}

/** What applying a trial answers: `was`, by path, what each setting it changes is until then. */
interface Applied {
  status: "saved" | "refused" | "ask";
  says: string[];
  confirm: string | null;
  was: Record<string, unknown>;
  money: Record<string, string>;
  as_run: boolean;                        // nothing else had changed since the trial
}

/** What the page has until the browser loads it again. Not the element's, which goes with the page: a run goes on
 * without it, and its result is here on coming back. */
export interface Kept extends Days {        // the days chosen
  dates: boolean;                         // chosen as dates, not as a month
  typed: Record<string, unknown>;         // by path
  open: boolean;                          // the two steps are; after a run they are a line
  made: number;                           // the trials so far: a number is never another's
  saved: Trial[];                         // those kept to compare
  today?: Days & {report: Report};
  result?: Days & {info: Info; today: Report; trial?: Trial};      // the trial until it is kept, or another is made
  running?: Days & {at: number; of: number; since: number; stopped: boolean};
  sections?: {nights: boolean; charts: boolean};          // which are open: by the width at the first result, and then only as pressed
  nightsOf?: number;                      // the trial whose nights are shown; none, or one gone: today's
  night?: string;                         // the one pressed
  zone?: string;                          // the one drawn, of many; none, or one gone: the first
  applying?: Trial;
  refused?: {trial: Trial; says: string[]};
  note?: Note;
  drawn: () => void;                      // draws the element there is now
}

export const nothingKept = (): Kept =>
  ({first: "", last: "", dates: false, typed: {}, open: true, made: 0, saved: [], drawn: () => undefined});

const plus = (day: string, days: number) => new Date(Date.parse(day) + days * DAY_MS).toISOString().slice(0, 10);
const count = (first: string, last: string) => (Date.parse(last) - Date.parse(first)) / DAY_MS + 1;
const total = (litres: Record<string, number>) => Object.values(litres).reduce((a, b) => a + b, 0);
const together = (a: Days, b?: Days) => a.first === b?.first && a.last === b.last;
/** What a change can move: if this is the same, it moved nothing. */
const moved = (r: Report) => [r.money.cost, r.days.map((d) => [d.litres, d.past_due])];

/** Each row's name above its values, in a table too narrow for them beside it. */
const above = (table: CSSResult): CSSResult => css`
  ${table}, ${table} thead, ${table} tbody { display: block; }
  ${table} tr { display: grid; grid-template-columns: repeat(var(--runs), minmax(0, 1fr)); gap: 0 8px; padding: 6px 0; }
  ${table} th, ${table} td { padding: 2px 0; }
  ${table} td { font-size: 13px; }                           /* three of the longest cares at 320 px */
  ${table} th[scope="row"], ${table} .part { grid-column: 1 / -1; }
  ${table} thead td { display: none; }`;

export class SprinkOMaticSimulator extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property() language = "en";
  @property({type: Boolean}) loaded = false;
  @property({type: Boolean}) lost = false;
  @property({type: Boolean}) narrow = false;
  @property() care?: string;                                 // the one of now: it changes with no reload
  @property({attribute: false}) kept: Kept = nothingKept();
  @property({attribute: false}) ask!: (question: Question) => Promise<boolean>;

  @state() private info?: Info;
  @state() private at?: string;                              // the night the keyboard was last on

  protected willUpdate(changed: PropertyValues<this>): void {
    if (changed.has("kept")) this.kept.drawn = () => this.requestUpdate();
  }

  protected updated(changed: PropertyValues): void {
    if (this.loaded && !this.lost && ["loaded", "lost", "language", "care"].some((key) => changed.has(key))) {
      this.read().catch((err: unknown) => { if (!lost(err)) this.failed(err); });       // if it was, again when it's back
    }
  }

  private readonly t = (key: string, vars: Record<string, string | number> = {}): string =>
    say(this.words, `page.${key}`, vars);

  private async call<T>(command: string, msg: Record<string, unknown> = {}): Promise<T> {
    return readable(await this.hass!.callWS<T>({type: `sprink_o_matic/${command}`, ...msg}), this.language);
  }

  /** The integration's own reasons are whole sentences; anything else is a failure. With no answer nobody knows whether
   * the trial it was applying is stored. */
  private failed(err: unknown, trial?: Trial): void {
    const {code, message = ""} = err as {code?: string; message?: string};
    this.kept.note = String(code).startsWith("sim_")
      ? {level: code === "sim_stopped" ? "info" : "error",
         says: code === "sim_too_long" ? `${message} ${this.t("sim_shorter")}` : message}
      : failure(this.t, err, "failed", trial && this.t("sim_lost_apply", {name: this.called(trial)}));
    this.kept.drawn();
  }

  /** What can be tried now. The days are the last month's until others are chosen, and then they stay: those of a month
   * that is no longer offered, as dates. */
  private async read(): Promise<Info> {
    const info = this.info = await this.call<Info>("simulator", {language: this.language}), {kept} = this;
    const months = info.months.filter((m) => m.ready && m.enough);
    const since = plus(info.last_day, 1 - info.days_max);
    if (!kept.first) this.choose(months[0]?.start ?? (info.first_day && info.first_day > since ? info.first_day : since));
    if (!months.some((m) => m.start === kept.first)) kept.dates = true;
    return info;
  }

  /** A month by its first day, or else the days from there to the last one there is. */
  private choose(first: string): void {
    const month = this.info!.months.find((m) => m.start === first && m.ready);
    this.set({first, last: month ? plus(first, month.days - 1) : this.info!.last_day});
  }

  private set(what: Partial<Kept>): void {
    Object.assign(this.kept, {note: undefined, refused: undefined}, what);
    this.requestUpdate();
  }

  // ---- what is chosen ----------------------------------------------------------------------------------

  /** The settings the days chosen use: of the budgets, only their season's. */
  private get fields(): Tried[] {
    const {first, last} = this.kept;
    const seasons = this.info!.months.filter((m) => m.start <= last && plus(m.start, m.days - 1) >= first).map((m) => m.budget);
    return this.info!.fields.filter(({path}) => !path.startsWith("budget.") || seasons.includes(path.split(".")[1]));
  }

  private value(f: Tried): unknown {
    return f.path in this.kept.typed ? this.kept.typed[f.path] : f.value;
  }

  private get changes(): Record<string, unknown> {
    return Object.fromEntries(this.fields.filter((f) => !same(this.value(f), f.value)).map((f) => [f.path, this.value(f)]));
  }

  /** What is wrong with the dates, and with which. */
  private get wrong(): {first?: string; last?: string} {
    const {first, last} = this.kept, {first_day, last_day, days_max} = this.info!;
    const outside = (day: string) => !day || day < first_day! || day > last_day;
    const limits = this.t("sim_limits", {first: this.day(first_day!), last: this.day(last_day)});
    return outside(first) ? {first: limits} : outside(last) ? {last: limits}
      : last < first ? {last: this.t("sim_order")}
      : count(first, last) > days_max ? {last: this.t("sim_dates_hint", {days: days_max})} : {};
  }

  /** Why a value can't be tried, by the limits its help says; the integration checks them again. */
  private refused(f: Tried): string | null {
    const v = plain(this.value(f)), {low, high} = f, words = (n: number) => said(n, f, this.around());
    if (v === null || v === UNREADABLE) return this.t("sim_number");
    if (typeof v !== "number") return null;
    if (f.kind === "integer" && !Number.isInteger(v)) return this.t("sim_whole");
    if (v >= low! && v <= high!) return null;
    return high! < 1e9 ? this.t("sim_between", {least: words(low!), most: words(high!)}) : this.t("sim_least", {least: words(low!)});
  }

  // ---- a run -------------------------------------------------------------------------------------------

  /** The days as they are today, unless that is known already, and then with the changes. */
  private async run(): Promise<void> {
    const {kept} = this, {first, last} = kept;
    if (kept.running) return;
    const pressed = (this.renderRoot as ShadowRoot).activeElement as HTMLElement | null;
    const running = kept.running = {first, last, at: 1, of: 1, since: Date.now(), stopped: false};
    this.set({});
    const clock = window.setInterval(() => kept.drawn(), 1000);
    try {
      const info = await this.read(), {changes} = this, tries = Object.keys(changes).length > 0;
      const ask = {entry_id: info.entry_id, start: first, days: count(first, last), language: this.language};
      const known = tries && together(running, kept.today) && kept.today!.report.made_with === info.made_with
        ? kept.today!.report : null;
      running.of = Number(!known) + Number(tries);
      kept.drawn();
      const today = known ?? await this.call<Report>("simulate", ask);
      kept.today = {first, last, report: today};
      if (running.stopped) return;
      let trial: Trial | undefined;
      if (tries) {
        running.at = running.of;
        kept.drawn();
        const {[CARE]: care, ...settings} = changes;
        const report = await this.call<Report>("simulate", {...ask, ...(care ? {care} : {}),
                                                            ...(Object.keys(settings).length ? {settings} : {})});
        trial = {first, last, n: ++kept.made, changes, info, report};
      }
      kept.result = {first, last, info, today, trial};
      kept.open = false;
      kept.sections ??= {nights: !this.narrow, charts: !this.narrow};
    } catch (err) {
      this.failed(err);
    } finally {
      window.clearInterval(clock);
      kept.running = undefined;
      kept.drawn();
      await this.updateComplete;
      if (pressed && document.activeElement === document.body) (this.renderRoot.querySelector<HTMLElement>(".replayed > :last-child") ?? pressed).focus();
    }
  }

  private get busy(): boolean {
    return !!this.kept.running || !!this.kept.applying;
  }

  private stop(): void {
    this.kept.running!.stopped = true;
    this.call("simulate_stop", {entry_id: this.info!.entry_id}).catch((err: unknown) => this.failed(err));
  }

  // ---- the trials kept -----------------------------------------------------------------------------------

  /** Those of the table, by their number: the ones kept of the same days, and the last one. */
  private get trials(): Trial[] {
    const {saved, result} = this.kept;
    return [...saved.filter((s) => together(s, result)), ...(result?.trial ? [result.trial] : [])];
  }

  private keep(trial: Trial): void {
    this.kept.result!.trial = undefined;
    this.save([...this.kept.saved, trial]);
  }

  private async save(saved: Trial[]): Promise<void> {
    this.set({saved});
    await this.toTitle();
  }

  /** The button pressed is gone, so the focus goes to the title of the ones kept, or else the result's. */
  private async toTitle(): Promise<void> {
    await this.updateComplete;
    const title = this.renderRoot.querySelector<HTMLElement>(this.kept.saved.length ? ".kept h2" : ".result h2")!;
    title.tabIndex = -1;
    title.focus();
  }

  private called({n}: Trial): string {
    return n ? this.t("sim_try", {n}) : this.t("sim_before");
  }

  // ---- applying one --------------------------------------------------------------------------------------

  /** What the trial changed becomes the settings, once the question is answered yes: each time what it asks changed. */
  private async apply(trial: Trial): Promise<void> {
    const {kept} = this, {[CARE]: care, ...settings} = trial.changes, count = Object.keys(trial.changes).length;
    const what = {settings, ...(care ? {care} : {}), made_with: trial.report.made_with, language: this.language};
    const pressed = (this.renderRoot as ShadowRoot).activeElement as HTMLElement | null;
    this.set({applying: trial});
    try {
      let got = await this.call<Applied>("simulator/apply", what);
      while (got.status === "ask") {
        if (!await this.ask(this.question(trial, got))) return;
        got = await this.call<Applied>("simulator/apply", {...what, confirm: got.confirm});
      }
      if (got.status === "refused") {
        kept.refused = {trial, says: got.says};
        return;
      }
      const info = await this.read().catch(() => undefined);           // stored all the same; it is read again when it can be
      if (info) this.applied(trial, got, info);
      this.set({typed: {}, note: {level: "success", says: !trial.n ? this.t("sim_back_done")
        : this.t(count > 1 ? "sim_applied_many" : "sim_applied_one", {count, name: this.called(trial)})}});
      await this.toTitle();
    } catch (err) {
      this.failed(err, trial);
    } finally {
      kept.applying = undefined;
      kept.drawn();
      await this.updateComplete;
      if (document.activeElement === document.body) pressed?.focus();              // it couldn't take it while disabled
    }
  }

  /** Each setting, from what it is now to what was tried, and what the integration warns of. */
  private question(trial: Trial, got: Applied): Question {
    const {was, money, says} = got;
    const now = {...this.info!, money, fields: trial.info.fields.map((f) => f.path in was ? {...f, value: was[f.path]} : f)};
    return {title: trial.n ? this.t("sim_apply_ask", {name: this.called(trial)}) : this.t("sim_back_ask"),
      yes: this.t("sim_apply_yes"),
      says: [this.t(trial.n ? "sim_apply_says" : "sim_back_says"), html`<dl class="changes">${now.fields.filter((f) => f.path in was).map((f) => {
        const [group, season] = f.path.split(".");
        return html`<div><dt>${this.name(f)}</dt><dd><b>${this.shown(f.path, now)} → ${this.had(f.path, trial)}</b>
          ${group === "budget" ? html`<p class="quiet small">${this.t(`sim_apply_${season}`)}</p>` : nothing}</dd></div>`;
      })}</dl>`, html`<p class="quiet">${this.t("sim_apply_rest")}</p>`,
      this.leavesBefore(trial, got) ? "" : html`<p class="quiet">${this.t("sim_apply_no_back")}</p>`, ...says.map((s) => alert("warning", s))]};
  }

  /** Whether the table's today is the settings that the trial replaces: only then can it be how it was before. */
  private leavesBefore(trial: Trial, {as_run}: Applied): boolean {
    const {result} = this.kept;
    return as_run && !!result && together(trial, result) && result.today.made_with === trial.report.made_with;
  }

  /** Nothing is run again: if nothing else had changed, the trial's result is today's, and today's how it was before.
   * That takes the trial's place among those kept, and an older one's. */
  private applied(trial: Trial, got: Applied, info: Info): void {
    if (!this.leavesBefore(trial, got)) return;
    const {kept} = this, {saved} = kept, result = kept.result!, {was, money} = got;
    const {first, last} = result, {made_with} = info, today = {...trial.report, made_with};
    const before = {first, last, n: 0, changes: was, info,
                    report: {...result.today, made_with, money: {...result.today.money, ...money}}};
    kept.saved = [before, ...saved.filter((s) => s.n && s !== trial)];
    kept.today = {first, last, report: today};
    kept.result = {first, last, info, today, trial: result.trial === trial ? undefined : result.trial};
  }

  /** What can be done with a trial, after what is said of it. */
  private doing(trial: Trial, info: Info, first: Content): TemplateResult {
    const {applying, refused} = this.kept;
    const mine = Object.entries(trial.changes).every(([path, value]) => same(value, info.fields.find((f) => f.path === path)?.value));
    return html`${trial.report.made_with === info.made_with ? nothing : html`<p class="quiet">${this.t("sim_kept_old")}</p>`}
      ${mine ? html`<p class="quiet">${this.t("sim_mine")}</p>` : nothing}
      ${refused?.trial === trial ? alert("error", refused.says.join(" ")) : nothing}
      <div class="run">${first}
        ${button(html`${this.t("sim_apply")} <span class="named">${this.called(trial)}</span>`, () => void this.apply(trial),
          {disabled: mine || this.busy || this.lost || !this.loaded, busy: applying === trial})}</div>`;
  }

  // ---- drawing -----------------------------------------------------------------------------------------

  private dates(options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
    return new Intl.DateTimeFormat(this.language, {day: "numeric", month: "long", timeZone: "UTC", ...options});
  }

  private day(day: string): string {
    return this.dates({year: "numeric"}).format(Date.parse(day));
  }

  /** "March 1 – 31", with its year when it isn't the last day's. */
  private span(first: string, last: string): string {
    const year = [first, last].some((d) => d.slice(0, 4) !== this.info!.last_day.slice(0, 4));
    return this.dates(year ? {year: "numeric"} : {}).formatRange(Date.parse(first), Date.parse(last));
  }

  protected render(): TemplateResult {
    const {info} = this, {note, running, result} = this.kept;
    const said = note ? alert(note.level, note.says) : nothing;
    return html`<div class="middle"><h2 class="page">${this.t("simulator")}</h2><p class="about">${this.t("sim_about")}</p>
      ${this.loaded ? nothing : alert("info", this.t("unloaded"))}
      ${!info ? note ? said : spinner(this.t("loading")) : html`${this.unusable(info) ?? this.steps(info)}
        ${running ? this.progress(running) : nothing}${said}
        <p class="named done" role="status">${result && !running && !note ? this.t("sim_done") : ""}</p>`}</div>
      ${info ? html`${this.result(info)}<div class="middle">${this.more(info)}</div>` : nothing}`;
  }

  /** What stands in the form's place while there is nothing to replay. */
  private unusable({rain_gauge, first_day, last_day}: Info): TemplateResult | null {
    return !rain_gauge ? alert("info", this.t("sim_no_gauge"), button(this.t("sim_inputs"),
                                () => this.dispatchEvent(new Event("simulator-inputs")), {kind: "text"}))
      : !first_day ? alert("info", this.t("sim_no_history"))
      : first_day > last_day ? alert("info", this.t("sim_from_day", {day: this.day(plus(first_day, 1))})) : null;
  }

  private steps(info: Info): TemplateResult {
    const {kept} = this, {result} = kept;
    if (!kept.open && result && !kept.running) {
      return html`<div class="replayed"><span class="quiet">${this.t("sim_period", {period: this.span(result.first, result.last)})}</span>
        ${button(this.t("change"), () => this.set({open: true}), {kind: "text"})}</div>`;
    }
    const {fields, wrong} = this, changed = Object.keys(this.changes).length, full = kept.saved.length >= KEPT_MOST;
    return html`${this.when(info, wrong)}
      <h2 class="step">${this.t("sim_what")}</h2><p class="about">${this.t("sim_what_hint")}</p>
      ${card("", fields.map((f) => this.field(f, info)))}
      <div class="run"><span class="quiet">${full ? this.t("sim_full") : changed > 1 ? this.t("sim_many", {count: changed}) : this.t(changed ? "sim_one" : "sim_none")}</span>
        ${changed ? button(this.t("sim_reset"), () => this.set({typed: {}}), {kind: "text", disabled: !!kept.running}) : nothing}
        ${button(this.t("sim_run"), () => void this.run(), {kind: "main", busy: !!kept.running,
          disabled: full || !!kept.applying || this.lost || !this.loaded || !!wrong.first || !!wrong.last || fields.some((f) => this.refused(f))})}</div>`;
  }

  private when(info: Info, wrong: {first?: string; last?: string}): TemplateResult {
    const {first, last, dates, running} = this.kept, {first_day, last_day, days_max} = info, busy = !!running;
    const months = info.months.filter((m) => m.ready).map((m) => ({value: m.start, disabled: !m.enough,
      label: this.span(m.start, plus(m.start, m.days - 1)), says: this.t(m.enough ? "sim_month" : "sim_month_short")}));
    const end = first && !wrong.first ? plus(first, days_max - 1) : last_day;
    return html`<h2 class="step">${this.t("sim_when")}</h2><p class="about">${this.t("sim_when_hint")}</p>
      <div class="when">${options({label: this.t("sim_which"), disabled: busy}, this.hass,
        [...months, {value: DATES, label: this.t("sim_dates"), says: this.t("sim_dates_hint", {days: days_max})}],
        dates ? DATES : first, (v) => { this.kept.dates = v === DATES; if (v === DATES) this.set({}); else this.choose(v); })}
      ${dates ? html`<div class="dates">
        <div>${dated({label: this.t("sim_first"), error: wrong.first, disabled: busy}, first,
                     {min: first_day!, max: last_day}, (v) => this.set({first: v}))}</div>
        <div>${dated({label: this.t("sim_last"), error: wrong.last, disabled: busy}, last,
                     {min: first, max: end < last_day ? end : last_day}, (v) => this.set({last: v}))}</div></div>` : nothing}
      ${!first || wrong.first || info.months.some((m) => m.start === first) ? nothing : html`<p class="quiet">${info.mid_month}</p>`}</div>`;
  }

  private name(f: Tried): string {
    return f.zone ? `${f.zone}: ${f.label[0].toLowerCase()}${f.label.slice(1)}` : f.label;
  }

  private around(f?: Tried): Around {
    return {hass: this.hass, language: this.language, busy: !!this.kept.running, t: this.t,
            error: f ? this.refused(f) : null,
            set: (value) => this.set({typed: {...this.kept.typed, [f!.path]: value}})};
  }

  /** A setting as its own page has it, but for its help: what it is today, and what else counts. */
  private field(f: Tried, info: Info): TemplateResult {
    const value = this.value(f), help = [f.help, this.t("settings_now", {value: this.shown(f.path, info)}) + ".",
      f.path === "waits.rest_nights" && info.own_rest.length && this.t("sim_own_rest", {zones: info.own_rest.join(", ")}),
      f.path.startsWith("budget.") && Number(value) > info.year && this.t("sim_year", {value: info.money["budget.year"]})];
    return html`<div class="setting${same(value, f.value) ? "" : " typed"}" data-key=${f.path} role="group" aria-label=${this.name(f)}>
      ${control({...f, label: this.name(f), help: help.filter(Boolean).join(" "), default: null}, value, this.around(f))}</div>`;
  }

  /** A setting as `info` has it, in words; a zone added or removed since isn't there. */
  private shown(path: string, {fields, money}: Info): string {
    const f = fields.find((x) => x.path === path);
    return f ? money[path] ?? said(f.value, f, this.around()) : "–";
  }

  /** As a trial had it: what it tried, or its own settings. */
  private had(path: string, {changes, info, report}: Trial): string {
    return this.shown(path, path in changes ? {...info, money: report.money,
      fields: info.fields.map((f) => f.path === path ? {...f, value: changes[path]} : f)} : info);
  }

  private progress({first, last, at, of, since}: NonNullable<Kept["running"]>): TemplateResult {
    return html`<div class="run">${spinner(html`<span>${this.t("sim_running", {period: this.span(first, last)})}
        ${of > 1 ? this.t("sim_part", {at, of}) : nothing} <span aria-hidden="true">${Math.floor((Date.now() - since) / 1000)} s</span></span>`)}
      ${button(this.t("sim_stop"), () => this.stop(), {kind: "text"})}</div>`;
  }

  private result(info: Info): TemplateResult {
    const {result} = this.kept;
    if (!result) return this.unusable(info) ? html`` : html`<div class="middle"><p class="quiet about">${this.t("sim_nothing")}</p></div>`;
    const {today, trial} = result, {trials} = this, {saved} = this.kept;
    const loud = today.note_keys.indexOf("station_gaps_many");
    const gaps = this.t("sim_gaps", {days: today.gaps.days.length});
    const still = trials.filter(({report}) => report.made_with === today.made_with && same(moved(today), moved(report)));
    return html`<div class=${saved.length ? "two" : "middle"}><div>
      ${today.made_with === info.made_with ? nothing : alert("info", this.t("sim_old"))}
      ${loud >= 0 ? alert("warning", `${gaps} ${today.notes[loud]}`) : nothing}
      ${card(this.t("sim_result"), html`${this.table(result, trials)}
        ${still.map((s) => {
          const count = Object.keys(s.changes).length;
          return html`<p>${trials.length > 1 ? `${this.called(s)}: ` : ""}${count > 1 ? this.t("sim_same_many", {count}) : this.t("sim_same_one")}</p>`;
        })}
        <p class="quiet small">${this.t("sim_needed_hint")}</p>
        ${today.gaps.days.length && loud < 0 ? html`<p class="quiet small">${gaps}</p>` : nothing}
        ${this.real(today)}
        ${trial ? html`<p class="quiet">${this.t("sim_unkept", {name: this.called(trial)})}</p>
          ${this.doing(trial, info, button(this.t("sim_keep"), () => this.keep(trial), {kind: "text", disabled: this.busy}))}` : nothing}`, "result")}</div>
      ${saved.length ? this.saved(info, saved, result) : nothing}
      ${this.nights(info, today, trials)}${this.charts(result, trials)}</div>`;
  }

  /** The trials kept. What each tried is in the table, but for one of other days. */
  private saved(info: Info, saved: Trial[], shown: Days): TemplateResult {
    return card(this.t("sim_kept"), html`${saved.map((s) => {
      const name = this.called(s);
      return html`<div class="setting"><h3>${name}</h3>
        ${together(s, shown) ? nothing : html`<p class="quiet">${this.t("sim_elsewhere", {period: this.span(s.first, s.last)})}</p>
          <ul>${this.tried(s, info)}</ul>`}
        ${this.doing(s, info, button(html`${this.t("sim_remove")} <span class="named">${name}</span>`,
          () => void this.save(saved.filter((x) => x !== s)), {kind: "text", disabled: this.busy}))}</div>`;
    })}<p class="quiet small">${this.t("sim_kept_where")}</p>`, "kept");
  }

  /** A column for each run and a row for each thing: how it was before, today's and the trials. The roles are written: laid out narrow, it is still a table. */
  private table({info, today}: NonNullable<Kept["result"]>, trials: Trial[]): TemplateResult {
    const now = Number(trials[0]?.n === 0);                 // today's column
    const columns = <T>(first: T, of: (s: Trial) => T): T[] => [...trials.slice(0, now).map(of), first, ...trials.slice(now).map(of)];
    const runs = columns(today, (s) => s.report);
    const names = new Map([...trials.map((s) => s.info), info].flatMap(({fields}) => fields.map((f) => [f.path, this.name(f)])));
    const tried = [...names].map(([path, name]) => ({path, name, values: columns(this.shown(path, info), (s) => this.had(path, s))}))
      .filter(({path, values}) => trials.some((s) => path in s.changes) || values.some((v) => v !== values[now]));
    const row = (name: string, values: string[], other = false) => html`<tr role="row"><th role="rowheader" scope="row">${name}</th>
      ${values.map((v, i) => other && v !== values[now] ? html`<td role="cell" class="other">${v} <span class="named">${this.t("sim_changed")}</span></td>`
        : html`<td role="cell" class=${i !== now && !other ? "" : "quiet"}>${v}</td>`)}</tr>`;
    const part = (name: string) => html`<tr role="row"><th role="rowheader" scope="rowgroup" class="part" colspan=${runs.length + 1}>${name}</th></tr>`;
    const long = trials.length > 1 && tried.some(({path}) => path === CARE);       // names in three columns, not figures
    return html`<table role="table" class="runs ${long ? "long" : ""}" style="--runs: ${runs.length}">
      <thead role="rowgroup"><tr role="row"><td role="cell"></td>
        ${columns(0, (s) => s.n).map((n, i) => html`<th role="columnheader" scope="col" class=${n ? "trial" : ""}>${n ? this.t("sim_try", {n})
          : this.t(i === now ? "sim_today" : "sim_before")}</th>`)}</tr></thead>
      ${trials.length ? html`<tbody role="rowgroup">${part(this.t("sim_tried"))}${tried.map(({name, values}) => row(name, values, true))}</tbody>` : nothing}
      <tbody role="rowgroup">${part(this.t("sim_would"))}
        ${row(this.t("sim_water"), runs.map((r) => `${number(total(r.totals.litres), this.language)} L`))}
        ${row(this.t("sim_cost"), runs.map((r) => r.money.cost))}
        ${row(this.t("sim_nights"), runs.map((r) => String(r.totals.nights_watered)))}
        ${row(this.t("sim_needed"), runs.map((r) => String(r.days.filter((d) => d.past_due.length).length)))}</tbody></table>`;
  }

  /** One of several to look at: each a button, the one shown pressed. */
  private chips<K>(title: string, all: (readonly [key: K, name: string])[], shown: K, pick: (key: K) => void): TemplateResult {
    return html`<div class="chips" role="group" aria-label=${this.t(title)}>${all.map(([key, name]) => html`<button class="chip"
      aria-pressed=${key === shown ? "true" : "false"} @click=${() => { pick(key); this.kept.drawn(); }}>${name}</button>`)}</div>`;
  }

  /** What each night did, by the result chosen: a calendar of its days, in one piece though they are of two months. */
  private nights(info: Info, today: Report, trials: Trial[]): TemplateResult {
    const {kept} = this, sections = kept.sections!, trial = trials.find((s) => s.n === kept.nightsOf);
    const {days} = trial?.report ?? today, picked = days.find((d) => d.date === kept.night);
    const start = weekStart(this.hass?.locale?.first_weekday, this.language);
    const weekday = this.dates({weekday: "narrow", day: undefined, month: undefined}), long = this.dates({weekday: "long"});
    const first = this.dates({month: "short"}), stop = (days.find((d) => d.date === this.at) ?? picked ?? days[0]).date;
    const mark = (d: Report["days"][number], i: number) => {
      const {date, reason} = d, [kind, tone] = NIGHTS[reason ?? ""] ?? ["none", "off"], at = Date.parse(date);
      return html`<button class="day night ${tone}" data-day=${date} data-kind=${kind} aria-pressed=${date === kept.night ? "true" : "false"}
        tabindex=${date === stop ? 0 : -1} style=${i ? nothing : `grid-column-start: ${(new Date(at).getUTCDay() - start + WEEK) % WEEK + 1}`}
        aria-label=${this.t("day", {day: long.format(at), says: this.did(d)})}
        @click=${() => { kept.night = date === kept.night ? undefined : date; kept.drawn(); }}>${svg(MARKS[kind], "", 20)}
        <span aria-hidden="true">${!i || date.endsWith("-01") ? first.format(at) : Number(date.slice(8))}</span></button>`;
    };
    return more(this.t("sim_each"), !sections.nights ? nothing : html`<p class="quiet">${this.t("sim_each_hint")}</p>
      ${trials.length ? this.chips("sim_whose", [[undefined, this.t("sim_today")], ...trials.map((s) => [s.n, this.called(s)] as const)],
        trial?.n, (n) => { kept.nightsOf = n; }) : nothing}
      ${trial ? html`<ul class="plain quiet small">${this.tried(trial, info)}</ul>` : nothing}
      <div class="calendar" role="group" aria-label=${this.t("sim_each")} @keydown=${this.walk}
        @focusin=${(e: Event) => { this.at = (e.target as HTMLElement).dataset.day; }}>${[...Array(WEEK).keys()].map((i) => html`<span class="weekday quiet small" aria-hidden="true">${
        weekday.format(Date.UTC(2023, 0, 1 + start + i))}</span>`)}${days.map(mark)}</div>
      <div role="status">${picked ? html`<p><b>${long.format(Date.parse(picked.date))}</b></p>
        ${picked.says.length ? html`<ul class="plain">${picked.says.map((s) => html`<li>${s}</li>`)}</ul>` : this.did(picked)}` : nothing}</div>
      <ul class="key small">${Object.entries(NIGHTS).filter(([reason]) => days.some((d) => d.reason === reason)).map(([reason, [kind, tone]]) =>
        html`<li class=${tone}>${svg(MARKS[kind], "", 20)}${this.why(reason)}</li>`)}</ul>`,
      {open: sections.nights, name: "nights", opened: (now) => { sections.nights = now; kept.drawn(); }});
  }

  private why(reason: string): string {
    return say(this.words, `sim.night.${reason}`);
  }

  /** The last night can have given water and still go on when the days end. */
  private did({reason, says}: Report["days"][number]): string {
    return [...(reason ? [this.why(reason)] : []), ...(says.length ? [] : [this.t("sim_open_night")])].join(". ");
  }

  /** The calendar is one stop of the Tab key: inside it the arrows go by days and by weeks. */
  private walk(e: KeyboardEvent): void {
    const step = STEPS[e.key], all = [...this.renderRoot.querySelectorAll<HTMLElement>(".night")];
    if (!step || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;                  // with one of them it is the browser's
    e.preventDefault();
    const to = all.indexOf(e.target as HTMLElement) + step;
    all[Number.isFinite(step) ? to : step < 0 ? 0 : all.length - 1]?.focus();
  }

  /** Each zone's deficit at the end of each day and the days with water, drawn by its place in `keys`. */
  private lines({days, due_mm}: Report, {fields}: Info, keys: string[]): Line[] {
    return Object.entries(due_mm).map(([key, due]) => {
      const points = days.map((d, i): Point => [i, share(d.deficits_mm[key], due)]);
      return {key, name: fields.find((f) => f.path === `zones.${key}.due_mm`)?.zone ?? key, ...look(this, keys.indexOf(key)),
              points, waterings: points.filter(([i]) => days[i].litres[key] > 0)};
    });
  }

  /** One chart for each result, one under the other and all to one scale; with many zones over many days, of one zone at a
   * time. */
  private charts({info, today}: NonNullable<Kept["result"]>, trials: Trial[]): TemplateResult {
    const sections = this.kept.sections!;
    const results = [{name: this.t("sim_today"), report: today, info}, ...trials.map((s) => ({name: this.called(s), report: s.report, info: s.info}))];
    const keys = [...new Set(results.flatMap((r) => Object.keys(r.report.due_mm)))];      // one look for a zone in all of them, though
    const runs = () => results.map((r) => ({name: r.name, lines: this.lines(r.report, r.info, keys)}));      // a kept trial's are others
    return more(this.t("days_more"), sections.charts ? this.drawn(runs(), today.days.map((d) => d.date)) : nothing,
      {open: sections.charts, name: "charts", opened: (now) => { sections.charts = now; this.kept.drawn(); }});
  }

  private drawn(runs: {name: string; lines: Line[]}[], dates: string[]): TemplateResult {
    const short = this.dates({month: "short"}), alone = dates.length === 1;
    const names = [...dates.map((d) => short.format(Date.parse(d))), ...(alone ? [""] : [])];        // or the limit would be a point too
    const label = (name: string, i: number) => !i || !name || Number(dates[i].slice(8)) <= WEEK ? name : String(Number(dates[i].slice(8)));
    const xAxis = {type: "category", boundaryGap: false, data: names,
                   axisLabel: {interval: (i: number) => i % WEEK === 0, formatter: label}};
    const dots = {showAllSymbol: true};                      // with days as names, else only those with a label when it is narrow
    const apart = runs.some((r) => r.lines.length > CROWDED.zones) && dates.length > CROWDED.days;
    const once = (lines: Line[]) => lines.filter((l, i) => i === lines.findIndex((other) => other.key === l.key));
    const zones = once(runs.flatMap((r) => r.lines)), zone = zones.find((z) => z.key === this.kept.zone) ?? zones[0];
    const each = !apart ? runs : runs.flatMap(({name, lines}) => lines.filter((l) => l.key === zone.key).map((l) => ({name: `${name}: ${l.name}`, lines: [l]})));
    const shown = each.flatMap((r) => r.lines);
    return html`<p class="quiet small">${this.t("sim_chart")}${spare(this.t, shown)}</p>
      ${apart ? this.chips("zones", zones.map((z) => [z.key, z.name] as const), zone.key, (key) => { this.kept.zone = key; }) : nothing}
      ${has("ha-chart-base") ? legend(this.t, once(shown)) : nothing}
      ${each.map(({name, lines}) => html`<h3>${name}</h3>${drawn(this, this.t, lines, {limits: [0, names.length - 1], alone, xAxis, dots,
        key: nothing, days: dates.map((d, i) => [d, lines.map((l) => l.points[i][1])]), language: this.language})}`)}`;
  }

  /** What a trial tried, each beside today's. */
  private tried(trial: Trial, info: Info): TemplateResult[] {
    return trial.info.fields.filter((f) => f.path in trial.changes).map((f) => html`<li>${this.t("sim_against",
      {name: this.name(f), value: this.had(f.path, trial), today: this.shown(f.path, info)})}</li>`);
  }

  /** What the integration noted of those days: water given, and apart from it what a dry run had on paper. */
  private real({real, money}: Report): TemplateResult {
    const litres = (of: Record<string, number>) => about(this.t, number(total(of), this.language));
    const line = (title: string, ...says: string[]) => html`<p class="real"><b>${this.t(title)}</b> ${says.join(" ")}</p>`;
    if (!real || real.kind === "none") return line("sim_real", this.t("sim_real_none"));
    return html`${real.kind === "dry_run" ? nothing : line("sim_real",
        this.t("sim_real_watered", {litres: litres(real.litres), cost: about(this.t, money.real), nights: real.days_watered}),
        ...(total(real.outside_l) ? [this.t("sim_real_outside", {litres: litres(real.outside_l)})] : []))}
      ${total(real.dry_run_l) ? line("sim_real_dry", this.t("sim_real_dry_says", {litres: litres(real.dry_run_l)})) : nothing}`;
  }

  private more({manual}: Info): TemplateResult {
    const today = this.kept.result?.today;
    const notes = today?.notes.filter((_, i) => !today.note_keys[i].startsWith("station_gaps"));       // said by the result
    return more(this.t("settings_more"), html`${notes ? html`<ul class="notes">${notes.map((n) => html`<li>${n}</li>`)}</ul>` : nothing}
      <p>${this.t("sim_alone")}</p><p>${this.t("sim_not_dry")}</p>
      <p><a href=${manual} target="_blank" rel="noreferrer">${this.t("settings_manual")}</a></p>`);
  }

  static styles = [shared, elements, glance, deficitStyle, css`
    :host { display: block; container: page / inline-size; }
    .two { display: grid; gap: 0 16px; align-items: start; }
    .two > * { min-width: 0; }
    @container page (min-width: 776px) {        /* 380 px each; each column closes up: the second row is what the table has over the kept */
      .two { grid-template: auto auto 1fr / 1fr 1fr; }
      .two > :first-child { grid-area: 1 / 1 / span 2; }
      .two > .kept { grid-area: 1 / 2; }
      .two > .nights { grid-area: 3 / 1; }
      .two > .charts { grid-area: 2 / 2 / span 2; }
    }
    @container page (max-width: 775.98px) { .two { max-width: var(--middle); margin: 0 auto; } }
    h3 { margin: 0; font-size: inherit; font-weight: 500; }
    ha-card .run { margin: 8px 0 0; }
    h2:focus { outline: none; }                              /* only a place for the focus: nothing to press */
    h2.step { margin: 24px 4px 4px; }
    .when { margin: 0 4px; }
    .dates { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr)); gap: 12px; margin-top: 12px; }
    .run, .replayed { display: flex; align-items: center; justify-content: flex-end; flex-wrap: wrap; gap: 8px; margin: 0 4px 16px; }
    .run > :first-child, .replayed > :first-child { margin-inline-end: auto; }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
    .chip { min-height: 40px; padding: 0 16px; border: 1px solid var(--divider-color); border-radius: 20px; }
    .chip[aria-pressed="true"] { border-color: transparent; background: var(--primary-color); color: var(--text-primary-color, #fff); }
    .chip:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    .calendar { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 4px 0; margin: 12px 0 8px; }
    .weekday { text-align: center; }
    .night { white-space: nowrap; }
    .key { list-style: none; display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 12px 0 0; padding: 0; }
    .key li { display: flex; align-items: center; gap: 6px; }
    .key svg { color: var(--tone); }
    .nights li::first-letter, .nights p::first-letter { text-transform: uppercase; }
    .charts h3 { margin: 16px 0 0; }
    .notes { padding-inline-start: 20px; line-height: 1.45; }
    .result { container-type: inline-size; }
    .runs { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
    .runs th, .runs td { padding: 8px 0 8px 12px; text-align: end; vertical-align: bottom; font-weight: 400; }
    .runs td, .runs .trial { white-space: nowrap; }         /* a figure stays whole: the row's name gives way */
    .runs th[scope="row"], .runs .part { padding-inline-start: 0; text-align: start; }
    .runs th[scope="row"] { color: var(--secondary-text-color); }
    .runs tr { border-bottom: 1px solid var(--divider-color); }
    .runs .part { padding-top: 16px; font-weight: 500; }
    .runs .other { font-weight: 700; color: color-mix(in srgb, var(--primary-color) 55%, var(--primary-text-color)); }
    @container (max-width: 340px) { ${above(css`.runs`)} }
    @container (max-width: 430px) { ${above(css`.runs.long`)} }
  `];
}

if (!customElements.get("sprink-o-matic-simulator")) {
  customElements.define("sprink-o-matic-simulator", SprinkOMaticSimulator);
}

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-simulator": SprinkOMaticSimulator;
  }
}
