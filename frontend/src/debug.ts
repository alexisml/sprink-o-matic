// The debug view (F-232, D-45): why the integration decided what it decided. For administrators: the
// commands it reads refuse anyone else. It computes nothing: tonight's and last night's traces, each input as
// read now, the hours with gaps, the booked runs and the raw state, as `sprink_o_matic/debug` and
// `sprink_o_matic/ledger` give them. The traces' own words are in English in every language (they are the
// integration's working notes); the page's headings are in the user's.

import {LitElement, css, html, nothing, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {say, when} from "./format";
import type {Hass} from "./types";

type Words = Record<string, string>;

export interface Step {
  check: string;
  outcome: string;
  rule: string;
  effect: string;
  at: string | null;
  text: string;
  inputs: Record<string, unknown>;
}

export interface Trace {
  inputs: Step[];
  zones: Record<string, Step[]>;
  run: Step[];
  dropped: number;
}

export interface InputRow {
  entity: string;
  state: string | null;
  unit: string | null;
  age_min: number | null;
  fresh: boolean;
  max_age_min: number | null;
}

export interface Debug {
  version: number;
  at: string;
  tonight: {night: string | null; plan: boolean; phase: string; reason: string; trace: Trace};
  last_night: {night: string; trace: Trace} | null;
  last_hour: string | null;
  gaps: {filled_hours: string[]; rain_gaps: string[]; missing: [string, string][]};
  inputs: Record<string, InputRow[]>;
  runs_count: number;
  state: Record<string, unknown>;
}

export interface Ledger {
  total: number;
  offset: number;
  runs: Record<string, unknown>[];
}

type Tab = "tonight" | "last_night" | "inputs" | "gaps" | "runs" | "state";
const TABS: Tab[] = ["tonight", "last_night", "inputs", "gaps", "runs", "state"];
const PAGE = 50;                              // runs a page

/** How a step's outcome is marked: a plan's ("would_…") as the night's own, dimmed. */
const MARKS: Record<string, string> = {
  pass: "✓", info: "•", adjust: "~", decided: "→", run: "▶", wait: "⏸", stop: "✗", fail: "✗", skip: "–",
  block: "▶", unknown: "?",
};

export class SprinkOMaticDebug extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property({attribute: false}) names: Record<string, string> = {};    // zone key → name, from the view
  @property() language = "en";

  @state() private data?: Debug;
  @state() private ledger?: Ledger;
  @state() private tab: Tab = "tonight";
  @state() private error: string | null = null;
  @state() private loading = false;

  private ask = 0;                                  // the latest read: an older answer is dropped

  connectedCallback(): void {
    super.connectedCallback();
    if (!this.data) void this.load();
  }

  protected updated(changed: PropertyValues): void {
    // The phase and the headings follow the user's language; and hass may come after the element is placed.
    const lateHass = changed.has("hass") && !this.data && !this.loading && !this.error;
    if ((changed.has("language") && changed.get("language") !== undefined) || lateHass) {
      void this.load();
    }
  }

  private t(key: string, vars: Record<string, string | number> = {}): string {
    return say(this.words, `page.${key}`, vars);
  }

  /** The debug view again, and the first page of runs. */
  async load(): Promise<void> {
    if (!this.hass) return;
    const ask = ++this.ask;
    this.loading = true;
    try {
      const [data, ledger] = await Promise.all([
        this.hass.callWS<Debug>({type: "sprink_o_matic/debug", language: this.language}),
        this.hass.callWS<Ledger>({type: "sprink_o_matic/ledger", offset: 0, limit: PAGE}),
      ]);
      if (ask !== this.ask) return;
      this.data = data;
      this.ledger = ledger;
      this.error = null;
    } catch (err) {
      if (ask === this.ask) this.error = this.t("debug_failed", {error: (err as {message?: string})?.message ?? String(err)});
    } finally {
      if (ask === this.ask) this.loading = false;
    }
  }

  private async more(): Promise<void> {
    const had = this.ledger;
    if (!this.hass || !had) return;
    try {
      const next = await this.hass.callWS<Ledger>(
        {type: "sprink_o_matic/ledger", offset: had.runs.length, limit: PAGE});
      if (this.ledger !== had) return;                  // a refresh came first
      if (next.total !== had.total) {                   // a run was booked since: every offset moved
        await this.load();
        return;
      }
      this.ledger = {...next, offset: 0, runs: [...had.runs, ...next.runs]};
    } catch (err) {
      this.error = this.t("debug_failed", {error: (err as {message?: string})?.message ?? String(err)});
    }
  }

  protected render(): TemplateResult {
    const d = this.data;
    return html`
      <div class="head">
        <p class="quiet">${d ? this.t("debug_as_of", {when: when(d.at, this.language)}) : this.t("debug_hint")}</p>
        <button class="outline" ?disabled=${this.loading} @click=${() => this.load()}>${this.t("debug_refresh")}</button>
      </div>
      ${this.error ? html`<div class="banner error" role="alert">${this.error}</div>` : nothing}
      <div class="tabs" role="group" aria-label=${this.t("debug")}>
        ${TABS.map((t) => html`<button aria-pressed=${this.tab === t ? "true" : "false"}
            class=${this.tab === t ? "tab on" : "tab"} @click=${() => { this.tab = t; }}>${this.t(`debug_${t}`)}</button>`)}
      </div>
      <section class="card">${d ? this.body(d) : html`<p class="quiet">…</p>`}</section>`;
  }

  private body(d: Debug): TemplateResult {
    switch (this.tab) {
      case "tonight":
        return html`${d.tonight.plan ? html`<p class="quiet">${this.t("debug_plan")}</p>` : nothing}
          ${d.tonight.night ? html`<h3>${d.tonight.night}${d.tonight.phase ? ` · ${d.tonight.phase}` : ""}</h3>` : nothing}
          ${d.tonight.reason ? html`<p>${d.tonight.reason}</p>` : nothing}
          ${this.trace(d.tonight.trace)}`;
      case "last_night":
        return d.last_night ? html`<h3>${d.last_night.night}</h3>${this.trace(d.last_night.trace)}`
          : html`<p>${this.t("no_night")}</p>`;
      case "inputs":
        return this.inputs(d.inputs);
      case "gaps":
        return this.gaps(d);
      case "runs":
        return this.runs();
      default:
        return html`<pre class="raw">${JSON.stringify(d.state, null, 2)}</pre>`;
    }
  }

  private trace(t: Trace): TemplateResult {
    const zones = Object.entries(t.zones);
    return html`
      ${t.inputs.length ? html`<h4>${this.t("debug_checks")}</h4>${this.steps(t.inputs)}` : nothing}
      ${zones.map(([key, steps]) => html`<h4>${this.names[key] ?? key}</h4>${this.steps(steps)}`)}
      ${t.run.length ? html`<h4>${this.t("debug_run")}</h4>${this.steps(t.run)}` : nothing}
      ${t.dropped ? html`<p class="quiet small">${this.t("debug_dropped", {count: t.dropped})}</p>` : nothing}
      ${!t.inputs.length && !zones.length && !t.run.length ? html`<p class="quiet">${this.t("debug_none")}</p>` : nothing}`;
  }

  private steps(steps: Step[]): TemplateResult {
    return html`<ol class="steps">${steps.map((s) => {
      const would = s.outcome.startsWith("would_");
      const outcome = would ? s.outcome.slice(6) : s.outcome;
      const inputs = Object.entries(s.inputs ?? {});
      return html`<li class=${`step ${outcome}${would ? " would" : ""}`}>
        <details>
          <summary><span class="mark" aria-hidden="true">${MARKS[outcome] ?? "•"}</span>
            <span class="sr">${s.outcome}:</span>
            <span class="check">${s.check}</span><span class="text">${s.text || s.outcome}</span>
            ${s.at ? html`<span class="quiet small at">${s.at.slice(11, 16)}</span>` : nothing}</summary>
          <dl>
            <dt>outcome</dt><dd>${s.outcome}</dd>
            ${s.rule ? html`<dt>${this.t("debug_rule")}</dt><dd>${s.rule}</dd>` : nothing}
            ${s.effect ? html`<dt>${this.t("debug_effect")}</dt><dd>${s.effect}</dd>` : nothing}
            ${s.at ? html`<dt>${this.t("debug_at")}</dt><dd>${s.at}</dd>` : nothing}
            ${inputs.map(([k, v]) => html`<dt>${k}</dt><dd>${plain(v)}</dd>`)}
          </dl>
        </details></li>`;
    })}</ol>`;
  }

  private inputs(all: Record<string, InputRow[]>): TemplateResult {
    const rows = Object.entries(all);
    if (!rows.length) return html`<p class="quiet">${this.t("debug_none")}</p>`;
    return html`<div class="table" role="table">${rows.map(([key, list]) => html`
      <div class="input" role="row">
        <b role="rowheader">${key}</b>
        ${list.length ? list.map((r) => html`<div class="reading" role="cell">
            <span class="entity">${r.entity}</span>
            <span>${r.state ?? "—"}${r.unit ? ` ${r.unit}` : ""}</span>
            <span class="quiet">${r.age_min === null ? "" : this.t("debug_age", {minutes: Math.round(r.age_min)})}</span>
            <span class=${r.fresh ? "ok" : "stale"}>${r.fresh ? this.t("debug_fresh")
              : r.state === null || r.max_age_min === null ? this.t("debug_unavailable")   // gone, or unusable
              : this.t("debug_stale", {limit: r.max_age_min})}</span></div>`)
          : html`<span class="quiet" role="cell">${this.t("debug_unset")}</span>`}
      </div>`)}</div>`;
  }

  private gaps(d: Debug): TemplateResult {
    const list = (hours: string[]) => hours.length
      ? html`<ul class="plain small">${hours.map((h) => html`<li>${when(h, this.language)}</li>`)}</ul>`
      : html`<p class="quiet">${this.t("debug_none")}</p>`;
    return html`
      ${d.last_hour ? html`<p>${this.t("debug_last_hour", {when: when(d.last_hour, this.language)})}</p>` : nothing}
      <h4>${this.t("debug_filled")}</h4>${list(d.gaps.filled_hours)}
      <h4>${this.t("debug_rain_gaps")}</h4>${list(d.gaps.rain_gaps)}
      <h4>${this.t("debug_missing")}</h4>
      ${d.gaps.missing.length ? html`<ul class="plain small">${d.gaps.missing.map(([h, key]) =>
          html`<li>${when(h, this.language)}: ${key}</li>`)}</ul>` : html`<p class="quiet">${this.t("debug_none")}</p>`}`;
  }

  private runs(): TemplateResult {
    const l = this.ledger;
    if (!l || !l.total) return html`<p class="quiet">${this.t("debug_none")}</p>`;
    return html`<p class="quiet small">${this.t("debug_runs_shown", {shown: l.runs.length, total: l.total})}</p>
      <ol class="runs">${l.runs.map((r) => html`<li><code>${Object.entries(r)
        .map(([k, v]) => `${k}=${v === null ? "—" : String(v)}`).join("  ")}</code></li>`)}</ol>
      ${l.runs.length < l.total ? html`<button class="outline" @click=${() => this.more()}>${this.t("debug_more")}</button>`
        : nothing}`;
  }

  static styles = css`
    :host { display: block; }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
            margin: 0 4px 8px; }
    .head p { margin: 0; }
    .quiet { color: var(--secondary-text-color, #727272); }
    .small { font-size: 13px; }
    h3 { font-size: 16px; font-weight: 500; margin: 0 0 8px; }
    h4 { font-size: 14px; font-weight: 500; margin: 14px 0 4px; color: var(--secondary-text-color, #727272);
         text-transform: uppercase; letter-spacing: .04em; }
    button { font: inherit; cursor: pointer; min-height: 44px; border-radius: 22px; padding: 0 18px; font-weight: 500;
             border: 1px solid var(--divider-color, #c0c0c0); background: none; color: var(--primary-color, #03a9f4); }
    button:disabled { cursor: default; opacity: .5; }
    .tabs { display: flex; gap: 6px; overflow-x: auto; padding: 2px 2px 10px; scrollbar-width: thin; }
    .tab { white-space: nowrap; color: inherit; padding: 0 14px; }
    .tab.on { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); border-color: transparent; }
    .card { display: block; box-sizing: border-box; width: 100%; padding: 16px; margin: 0 0 12px;
            background: var(--ha-card-background, var(--card-background-color, #fff));
            border-radius: var(--ha-card-border-radius, 12px);
            border: 1px solid var(--ha-card-border-color, var(--divider-color, #e0e0e0)); overflow-wrap: anywhere; }
    .banner.error { padding: 12px 16px; border-radius: 12px; margin-bottom: 12px;
                    background: var(--error-color, #db4437); color: var(--text-primary-color, #fff); }
    ol.steps, ol.runs, ul.plain { list-style: none; padding: 0; margin: 0; }
    .step summary { display: flex; align-items: baseline; gap: 8px; min-height: 44px; cursor: pointer;
                    padding: 6px 0; box-sizing: border-box; border-top: 1px solid var(--divider-color, #e0e0e0); }
    .step summary::-webkit-details-marker { display: none; }
    .step .mark { width: 1.2em; flex: none; text-align: center; font-weight: 700; }
    .step .check { flex: none; font-family: var(--code-font-family, monospace); font-size: 13px;
                   color: var(--secondary-text-color, #727272); min-width: 9em; }
    .step .text { flex: 1; }
    .step .at { flex: none; }
    .step.would { opacity: .75; }
    .step.pass .mark { color: var(--success-color, #43a047); }
    .step.stop .mark, .step.fail .mark { color: var(--error-color, #db4437); }
    .step.wait .mark, .step.adjust .mark { color: var(--warning-color, #ffa600); }
    dl { display: grid; grid-template-columns: max-content 1fr; gap: 2px 12px; margin: 4px 0 10px 2em;
         font-size: 13px; }
    dt { color: var(--secondary-text-color, #727272); font-family: var(--code-font-family, monospace); }
    dd { margin: 0; font-family: var(--code-font-family, monospace); white-space: pre-wrap; }
    .input { padding: 8px 0; border-top: 1px solid var(--divider-color, #e0e0e0); }
    .input:first-child { border-top: none; }
    .reading { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr);
               gap: 8px; font-size: 14px; padding-top: 4px; }
    .entity { font-family: var(--code-font-family, monospace); font-size: 13px; }
    .ok { color: var(--success-color, #43a047); }
    .stale { color: var(--warning-color, #ffa600); font-weight: 500; }
    @media (max-width: 600px) {
      .reading { grid-template-columns: 1fr 1fr; }
      .step .check { min-width: 0; }
      .step summary { flex-wrap: wrap; }
    }
    .runs li { padding: 4px 0; border-top: 1px solid var(--divider-color, #e0e0e0); font-size: 12px; }
    .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
    .raw { font-size: 12px; white-space: pre-wrap; margin: 0; max-height: 70vh; overflow: auto; }
  `;
}

/** A value from the trace or the state, as text: numbers and strings as they are, the rest as JSON. */
function plain(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") return String(v);
  return JSON.stringify(v, null, 1);                 // one value a line: readable on a phone too
}

if (!customElements.get("sprink-o-matic-debug")) customElements.define("sprink-o-matic-debug", SprinkOMaticDebug);

declare global {
  interface HTMLElementTagNameMap {
    "sprink-o-matic-debug": SprinkOMaticDebug;
  }
}
