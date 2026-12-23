// What a setting is typed in, by its kind (core/fields.py, core/input_table.py), for the settings view: a new setting
// needs nothing here, a new kind does. Each gives back the value as the integration stores it.

import {html, noChange, nothing, type TemplateResult} from "lit";
import {live} from "lit/directives/live.js";

import {decimal} from "./format";
import {UNREADABLE, numeric, same, written, type Typed} from "./numbers";
import type {Hass} from "./types";

export interface Field {
  key: string;
  kind: string;
  value: unknown;
  changed: boolean;                       // from its default; for an input: it is set
  required: boolean;
  advanced: boolean;
  label: string;
  help: string;
  default?: unknown;
  low?: number | null;
  high?: number | null;
  above_low?: boolean;                    // the range's low end is excluded
  unit?: string;
  choices?: {value: string | null; label: string}[] | null;
  domains?: string[];                     // an entity's
  multiple?: boolean;
}

/** What a control needs of the view it is in. */
export interface Around {
  hass?: Hass;
  language: string;
  busy: boolean;
  t: (key: string, vars?: Record<string, string | number>) => string;
  set: (value: unknown) => void;
}

type Row = [Typed, Typed];           // up to how much, and its price

const NO_LIMIT = "inf";                               // the last row's, as it is stored and typed in Configure
const MONTHS = [...Array(12).keys()];

const input = (e: Event) => e.target as HTMLInputElement;

const month = (i: number, language: string, style: "short" | "long" = "short") =>
  new Intl.DateTimeFormat(language, {month: style, timeZone: "UTC"}).format(new Date(Date.UTC(2026, i, 1)));

export function control(f: Field, value: unknown, a: Around): TemplateResult {
  switch (f.kind) {
    case "number":
    case "integer":
      return html`<span class="input">${numeric(f.label, value, a.language, a.set, {whole: f.kind === "integer", low: f.low,
        placeholder: f.default as number | null})} ${f.unit}</span>`;
    case "text":
    case "action":
      return html`<input type="text" class="wide" aria-label=${f.label} .value=${String(value ?? "")}
          list=${f.kind === "action" ? "actions" : nothing} autocapitalize=${f.kind === "action" ? "none" : nothing}
          @input=${(e: Event) => a.set(input(e).value)}>
        ${f.kind === "action" ? html`<datalist id="actions">${actions(a.hass).map((x) => html`<option value=${x}></option>`)}
          </datalist>` : nothing}`;
    case "boolean":
      return html`<label class="switch"><input type="checkbox" role="switch" aria-label=${f.label}
        .checked=${value === true} @change=${(e: Event) => a.set(input(e).checked)}>
        ${a.t(value === true ? "settings_on" : "settings_off")}</label>`;
    case "choice":
      return html`<select aria-label=${f.label} @change=${(e: Event) => a.set(input(e).value)}>
        ${f.choices!.map((c) => html`<option value=${c.value ?? ""} .selected=${same(c.value, value)}>${c.label}</option>`)}
      </select>`;
    case "time": return time(f, value, a);
    case "months": return months(f, value, a);
    case "monthly": return monthly(f, value, a);
    case "rows": return rows(f, value, a);
    case "entity": return entity(f, value, a);
    case "data": return data(f, value, a);
    default: return html`<p class="quiet">${a.t("settings_rest")}</p>`;      // a kind this page is too old to know
  }
}

/** A value as the help says it: a default, a limit. */
export function said(v: unknown, f: Field, a: Pick<Around, "language" | "t">): string {
  if (Array.isArray(v)) {
    return v.map((x) => f.kind === "months" ? month(Number(x) - 1, a.language) : said(x, {...f, unit: ""}, a)).join(", ");
  }
  return typeof v === "number" ? `${decimal(v, a.language, 4)} ${f.unit ?? ""}`.trim()
    : typeof v === "boolean" ? a.t(v ? "settings_on" : "settings_off")
    : f.kind === "time" ? String(v).slice(0, 5)
    : f.choices?.find((c) => c.value === v)?.label ?? String(v);
}

/** The notify actions and the scripts there are, for the safety message. */
const actions = (hass?: Hass): string[] => ["notify", "script"].flatMap((domain) =>
  Object.keys(hass?.services?.[domain] ?? {}).map((name) => `${domain}.${name}`)).sort();

/** A clock time, as stored (HH:MM:SS). Emptied by a button of its own: a phone's picker has none. */
function time(f: Field, value: unknown, a: Around): TemplateResult {
  const change = (e: Event) => {
    const el = input(e);
    a.set(el.validity.badInput ? UNREADABLE : el.value.length === 5 ? `${el.value}:00` : el.value);
  };
  return html`<span class="input"><input type="time" aria-label=${f.label}
      .value=${value === UNREADABLE ? noChange : live(String(value ?? "").replace(/^(\d\d:\d\d):00$/, "$1"))} @input=${change}>
    ${value ? html`<button class="icon" aria-label=${a.t("settings_clear", {label: f.label})}
      @click=${() => a.set(null)}>×</button>` : nothing}</span>`;
}

function months(f: Field, value: unknown, a: Around): TemplateResult {
  const chosen = new Set((value ?? []) as number[]);
  const change = (m: number, on: boolean) =>
    a.set(MONTHS.map((i) => i + 1).filter((n) => n === m ? on : chosen.has(n)));
  return html`<div class="months" role="group" aria-label=${f.label}>${MONTHS.map((i) => html`<label class="switch">
    <input type="checkbox" aria-label=${month(i, a.language, "long")} .checked=${chosen.has(i + 1)}
    @change=${(e: Event) => change(i + 1, input(e).checked)}>${month(i, a.language)}</label>`)}</div>`;
}

/** Twelve numbers, January to December; all of them emptied is no value. */
function monthly(f: Field, value: unknown, a: Around): TemplateResult {
  const all = MONTHS.map((i) => ((value ?? []) as unknown[])[i] ?? null);
  const change = (at: number, v: unknown) => {
    const now = all.map((x, i) => i === at ? v : x);
    a.set(now.every((x) => x === null) ? null : now);
  };
  return html`<div class="months">${MONTHS.map((i) => html`<label>${month(i, a.language)}
    ${numeric(`${f.label}: ${month(i, a.language, "long")}`, all[i], a.language, (v) => change(i, v), {low: f.low})}</label>`)}</div>
    <p class="quiet small">${f.unit}</p>`;
}

/** Rows of two numbers, rising. Only the last may have no limit: there an empty one means so. */
function rows(f: Field, value: unknown, a: Around): TemplateResult {
  const all = (value ?? []) as Row[];
  const change = (now: Row[]) => a.set(now.map(([upto, price], i): Row =>
    [upto === null || upto === NO_LIMIT ? i === now.length - 1 ? NO_LIMIT : null : upto, price]));
  const put = (at: number, side: 0 | 1, v: Typed) =>
    change(all.map((r, i): Row => i !== at ? r : side ? [r[0], v] : [v, r[1]]));
  const add = () => {
    const at = all[all.length - 1]?.[0] === NO_LIMIT ? all.length - 1 : all.length;           // before the one with no limit
    change([...all.slice(0, at), [null, null], ...all.slice(at)]);
  };
  const names = [a.t("settings_row_upto", {unit: f.unit ?? ""}), a.t("settings_row_price")];
  return html`<div class="rows">
      ${all.length ? [...names, ""].map((n) => html`<span class="quiet small">${n}</span>`) : nothing}
      ${all.map((r, i) => html`
        ${numeric(`${f.label}, ${i + 1}: ${names[0]}`, r[0] === NO_LIMIT ? null : r[0], a.language, (v) => put(i, 0, v),
          {low: 0, placeholder: i === all.length - 1 ? NO_LIMIT : ""})}
        ${numeric(`${f.label}, ${i + 1}: ${names[1]}`, r[1], a.language, (v) => put(i, 1, v), {low: 0})}
        <button class="icon" aria-label="${f.label}: ${a.t("settings_row_remove", {row: i + 1})}"
          @click=${() => change(all.filter((_, k) => k !== i))}>×</button>`)}
    </div>
    <button class="text add" aria-label="${f.label}: ${a.t("settings_row_add")}"
      @click=${add}>${a.t("settings_row_add")}</button>`;
}

/** Home Assistant's own picker, of the kinds the input takes, and what its entity says now. The picker comes with
 * Home Assistant's frame, before any panel (2026.10.0, 2026.11.0, 2026.12.3), but it isn't a public interface: were it
 * gone, a plain list takes its place. */
function entity(f: Field, value: unknown, a: Around): TemplateResult {
  const ids = [value ?? []].flat() as string[];
  const states = a.hass?.states ?? {};
  const picker = customElements.get("ha-selector")
    ? selector(f, value ?? undefined, a, {entity: {filter: [{domain: f.domains}], multiple: f.multiple}})
    : html`<select aria-label=${f.label} ?multiple=${f.multiple} @change=${(e: Event) => {
          const chosen = [...(e.target as HTMLSelectElement).selectedOptions].map((o) => o.value);
          a.set(f.multiple ? chosen : chosen[0]);
        }}>
        ${f.multiple ? nothing : html`<option value="" .selected=${!ids.length}>—</option>`}
        ${[...new Set([...ids, ...Object.keys(states).filter((id) => f.domains!.includes(id.split(".")[0]))])].sort()
          .map((id) => html`<option value=${id} .selected=${ids.includes(id)}>${id}</option>`)}
      </select>`;
  return html`${picker}${ids.map((id) => html`<p class="quiet small now">${ids.length > 1 ? `${id}: ` : ""}${
    a.t("settings_now", {value: states[id] ? a.hass!.formatEntityState(states[id]) : a.t("debug_unavailable")})}</p>`)}`;
}

/** Names and values, as YAML in Home Assistant's own editor; without it, as JSON. */
function data(f: Field, value: unknown, a: Around): TemplateResult {
  if (customElements.get("ha-selector")) return selector(f, value ?? undefined, a, {object: {}});
  const show = (v: unknown) => v === UNREADABLE ? UNREADABLE : v ? JSON.stringify(v, null, 1) : "";
  return html`<textarea rows="4" spellcheck="false" aria-label=${f.label} ${written(value, parsed, show)}
    @input=${(e: Event) => a.set(parsed((e.target as HTMLTextAreaElement).value))}></textarea>`;
}

function parsed(text: string): unknown {
  try {
    return text.trim() ? JSON.parse(text) : null;
  } catch {
    return UNREADABLE;
  }
}

function selector(f: Field, value: unknown, a: Around, of: Record<string, unknown>): TemplateResult {
  return html`<ha-selector .hass=${a.hass} .value=${value} .required=${f.required} .disabled=${a.busy} .selector=${of}
    @value-changed=${(e: CustomEvent<{value: unknown; isValid?: boolean}>) =>
      a.set(e.detail.isValid === false ? UNREADABLE : e.detail.value)}></ha-selector>`;
}
