// What a setting is typed in, by its kind (core/fields.py, core/input_table.py), for the settings view: a new setting
// needs nothing here, a new kind does. Each gives back the value as the integration stores it.

import {html, noChange, nothing, type TemplateResult} from "lit";
import {live} from "lit/directives/live.js";

import {decimal} from "./format";
import {button, clear, has, more, options, selector, toggle, under, type Labelled} from "./ha";
import {UNREADABLE, numeric, same, typed, written, type Typed} from "./numbers";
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
  nullable?: boolean;                     // empty is a value of its own, not its default
  low?: number | null;
  high?: number | null;
  above_low?: boolean;                    // the range's low end is excluded
  unit?: string;
  choices?: {value: string | null; label: string; says?: string | null}[] | null;     // says: what it does
  domains?: string[];                     // an entity's
  multiple?: boolean;
}

/** What a control needs of the view it is in. */
export interface Around {
  hass?: Hass;
  language: string;
  busy: boolean;
  error: string | null;                   // what is wrong with what was typed
  t: (key: string, vars?: Record<string, string | number>) => string;
  set: (value: unknown) => void;
}

type Row = [Typed, Typed];           // up to how much, and its price

const NO_LIMIT = "inf";                               // the last row's, as it is stored and typed in Configure
const MONTHS = [...Array(12).keys()];

const month = (i: number, language: string, style: "short" | "long" = "long") =>
  new Intl.DateTimeFormat(language, {month: style, timeZone: "UTC"}).format(new Date(Date.UTC(2026, i, 1)));

export function control(f: Field, value: unknown, a: Around): TemplateResult {
  const l: Labelled = {label: f.label, help: helped(f, a), error: a.error, required: f.required, disabled: a.busy};
  switch (f.kind) {
    case "number":
    case "integer":
      return numeric({...l, whole: f.kind === "integer", low: f.low, unit: f.unit}, value, a.language, a.set);
    case "text": return typed(l, value, String, (v) => String(v ?? ""), a.set);
    case "action": return action(l, value, a);
    case "boolean": return toggle(l, value === true, a.set);
    case "choice": return f.choices!.some((c) => c.says) ? explained(f, l, value, a) : list(f, l, value, a);
    case "time": return time(l, value, a);
    case "months": return months(l, value, a);
    case "monthly": return monthly(f, l, value, a);
    case "rows": return rows(f, l, value, a);
    case "entity": return entity(f, l, value, a);
    case "data": return data(l, value, a);
    default: return html`<p class="quiet">${a.t("settings_rest")}</p>`;      // a kind this page is too old to know
  }
}

/** A field's help: what it does, what a number may be, and what counts while it is empty. */
function helped(f: Field, a: Around): string {
  const text = (v: unknown) => said(v, f, a);
  const limits = [typeof f.low === "number" && `${f.above_low ? ">" : "≥"} ${text(f.low)}`,
                  typeof f.high === "number" && f.high < 1e9 && `≤ ${text(f.high)}`].filter(Boolean).join(" · ");
  const usual = !same(f.default, null)
    && a.t(f.nullable || ["boolean", "months", "choice"].includes(f.kind) ? "settings_default" : "settings_empty", {value: text(f.default)});
  return [f.help, limits && `${limits}.`, usual && `${usual}.`].filter(Boolean).join(" ");
}

/** A value in words, as the help says a default or a limit. */
export function said(v: unknown, f: Field, a: Around): string {
  if (Array.isArray(v)) {
    return v.map((x) => f.kind === "months" ? month(Number(x) - 1, a.language, "short") : said(x, {...f, unit: ""}, a)).join(", ");
  }
  return typeof v === "number" ? `${decimal(v, a.language, 4)} ${f.unit ?? ""}`.trim()
    : typeof v === "boolean" ? a.t(v ? "settings_on" : "settings_off")
    : f.kind === "time" ? String(v).slice(0, 5)
    : f.choices?.find((c) => c.value === v)?.label ?? String(v);
}

/** A field without Home Assistant's: its label, what is typed in, and its line. */
const plainField = (l: Labelled, content: TemplateResult): TemplateResult =>
  html`<label class="field${l.error ? " bad" : ""}"><span>${l.label}</span>${content}</label>${under(l)}`;

/** A choice whose options need explaining: what is chosen; opened, each option with what it does. */
function explained(f: Field, l: Labelled, value: unknown, a: Around): TemplateResult {
  const all = f.choices!.map((c) => ({value: c.value ?? "", label: c.label, says: c.says}));
  return more(f.label, options(l, a.hass, all.filter((c) => c.says || c.value === (value ?? "") || !c.value && same(f.default, null)), String(value ?? ""), (v) => a.set(v || null)),
              {secondary: all.find((c) => c.value === (value ?? ""))?.label, end: a.t("change")});
}

function list(f: Field, l: Labelled, value: unknown, a: Around): TemplateResult {
  const all = f.choices!.map((c) => ({value: c.value ?? "", label: c.label}));
  if (has("ha-selector")) {                                  // emptied by its own button: no option for it
    return selector(l, a.hass, {select: {mode: "dropdown", options: all.filter((c) => c.value)}}, value || undefined,
                    (v) => a.set(v ?? null));
  }
  return plainField(l, html`<select aria-label=${f.label} ?disabled=${a.busy}
      @change=${(e: Event) => a.set((e.target as HTMLSelectElement).value)}>
    ${all.map((c) => html`<option value=${c.value} .selected=${same(c.value, value)}>${c.label}</option>`)}</select>`);
}

/** A notify action or a script, for the safety message: one there is, or another typed. */
function action(l: Labelled, value: unknown, a: Around): TemplateResult {
  const all = ["notify", "script"].flatMap((domain) =>
    Object.keys(a.hass?.services?.[domain] ?? {}).map((name) => `${domain}.${name}`)).sort();
  return has("ha-selector")
    ? selector(l, a.hass, {select: {mode: "dropdown", custom_value: true, options: all}}, value || undefined, (v) => a.set(v ?? null))
    : typed(l, value, String, (v) => String(v ?? ""), a.set);
}

const clock = (v: unknown) => typeof v === "string" && v.length === 5 ? `${v}:00` : v || null;

/** A clock time, as stored (HH:MM:SS). Emptied by a button of its own: a phone's picker has none. */
function time(l: Labelled, value: unknown, a: Around): TemplateResult {
  if (has("ha-selector")) {
    return selector(l, a.hass, {time: {no_second: true}}, value || undefined, (v, valid) => a.set(valid ? clock(v) : UNREADABLE));
  }
  const change = (e: Event) => {
    const el = e.target as HTMLInputElement;
    a.set(el.validity.badInput ? UNREADABLE : clock(el.value));
  };
  return plainField(l, html`<span class="unit"><input type="time" aria-label=${l.label} ?disabled=${a.busy} @input=${change}
      .value=${value === UNREADABLE ? noChange : live(String(value ?? "").replace(/^(\d\d:\d\d):00$/, "$1"))}>
    ${value ? clear(a.t("settings_clear", {label: l.label}), () => a.set(null)) : nothing}</span>`);
}

/** A day, within limits: the browser's own field, as Home Assistant's takes none. */
export const dated = (l: Labelled, value: string, {min, max}: {min: string; max: string}, change: (day: string) => void): TemplateResult =>
  plainField(l, html`<input type="date" aria-label=${l.label} min=${min} max=${max} ?disabled=${!!l.disabled} .value=${live(value)}
    @input=${(e: Event) => change((e.target as HTMLInputElement).value)}>`);

function months(l: Labelled, value: unknown, a: Around): TemplateResult {
  const chosen = new Set((value ?? []) as number[]);
  const set = (now: number[]) => a.set(now.sort((x, y) => x - y));
  if (has("ha-selector")) {
    return selector(l, a.hass, {select: {mode: "list", multiple: true, options: MONTHS.map((i) => (
      {value: String(i + 1), label: month(i, a.language)}))}}, [...chosen].map(String), (v) => set(((v ?? []) as string[]).map(Number)));
  }
  return html`<fieldset class="options"><legend>${l.label}</legend>${under(l)}<div class="months">${MONTHS.map((i) => html`<label
      class="check"><input type="checkbox" .checked=${chosen.has(i + 1)} ?disabled=${a.busy}
        @change=${(e: Event) => set((e.target as HTMLInputElement).checked ? [...chosen, i + 1] : [...chosen].filter((n) => n !== i + 1))}>
      ${month(i, a.language)}</label>`)}</div></fieldset>`;
}

/** Several inputs under one label: no field of Home Assistant's takes them, so what is ours is only how they are laid. */
const several = (l: Labelled, content: TemplateResult): TemplateResult => html`<p class="label">${l.label}</p>${under(l)}${content}`;

/** Twelve numbers, January to December; all of them emptied is no value. */
function monthly(f: Field, l: Labelled, value: unknown, a: Around): TemplateResult {
  const all = MONTHS.map((i) => ((value ?? []) as unknown[])[i] ?? null);
  const change = (at: number, v: unknown) => {
    const now = all.map((x, i) => i === at ? v : x);
    a.set(now.every((x) => x === null) ? null : now);
  };
  return several(l, html`<div class="months">${MONTHS.map((i) => numeric({label: month(i, a.language), low: f.low, unit: f.unit,
    disabled: a.busy}, all[i], a.language, (v) => change(i, v)))}</div>`);
}

/** Rows of two numbers, rising. Only the last may have no limit: there an empty one means so. */
function rows(f: Field, l: Labelled, value: unknown, a: Around): TemplateResult {
  const all = (value ?? []) as Row[];
  const change = (now: Row[]) => a.set(now.map(([upto, price], i): Row =>
    [upto === null || upto === NO_LIMIT ? i === now.length - 1 ? NO_LIMIT : null : upto, price]));
  const put = (at: number, side: 0 | 1, v: Typed) =>
    change(all.map((r, i): Row => i !== at ? r : side ? [r[0], v] : [v, r[1]]));
  const add = () => {
    const at = all[all.length - 1]?.[0] === NO_LIMIT ? all.length - 1 : all.length;           // before the one with no limit
    change([...all.slice(0, at), [null, null], ...all.slice(at)]);
  };
  const upto = a.t("settings_row_upto", {unit: f.unit ?? ""}), price = a.t("settings_row_price");
  return several(l, html`${all.map((r, i) => html`<div class="tariff" role="group" aria-label="${f.label}, ${i + 1}">
      ${numeric({label: upto, low: 0, placeholder: i === all.length - 1 ? a.t("settings_row_open") : "", disabled: a.busy},
                r[0] === NO_LIMIT ? null : r[0], a.language, (v) => put(i, 0, v))}
      ${numeric({label: price, low: 0, disabled: a.busy}, r[1], a.language, (v) => put(i, 1, v))}
      ${clear(`${f.label}: ${a.t("settings_row_remove", {row: i + 1})}`, () => change(all.filter((_, k) => k !== i)), a.busy)}</div>`)}
    ${button(a.t("settings_row_add"), add, {kind: "text", disabled: a.busy})}`);
}

/** Entities, by Home Assistant's own picker, and what each says now. */
function entity(f: Field, l: Labelled, value: unknown, a: Around): TemplateResult {
  const ids = [value ?? []].flat() as string[];
  const states = a.hass?.states ?? {};
  const picker = has("ha-selector")
    ? selector(l, a.hass, {entity: {filter: [{domain: f.domains}], multiple: f.multiple}}, value ?? undefined, a.set)
    : plainField(l, html`<select aria-label=${f.label} ?multiple=${f.multiple} ?disabled=${a.busy} @change=${(e: Event) => {
          const chosen = [...(e.target as HTMLSelectElement).selectedOptions].map((o) => o.value);
          a.set(f.multiple ? chosen : chosen[0]);
        }}>
        ${f.multiple ? nothing : html`<option value="" .selected=${!ids.length}>—</option>`}
        ${[...new Set([...ids, ...Object.keys(states).filter((id) => f.domains!.includes(id.split(".")[0]))])].sort()
          .map((id) => html`<option value=${id} .selected=${ids.includes(id)}>${id}</option>`)}
      </select>`);
  return html`${picker}${ids.map((id) => html`<p class="quiet small now">${ids.length > 1 ? `${id}: ` : ""}${
    a.t("settings_now", {value: states[id] ? a.hass!.formatEntityState(states[id]) : a.t("debug_unavailable")})}</p>`)}`;
}

/** Names and values, as YAML in Home Assistant's own editor; without it, as JSON. */
function data(l: Labelled, value: unknown, a: Around): TemplateResult {
  if (has("ha-selector")) {
    return selector(l, a.hass, {object: {}}, value ?? undefined, (v, valid) => a.set(valid ? v : UNREADABLE));
  }
  const show = (v: unknown) => v === UNREADABLE ? UNREADABLE : v ? JSON.stringify(v, null, 1) : "";
  return plainField(l, html`<textarea rows="4" spellcheck="false" aria-label=${l.label} ?disabled=${a.busy} ${written(value, parsed, show)}
    @input=${(e: Event) => a.set(parsed((e.target as HTMLTextAreaElement).value))}></textarea>`);
}

function parsed(text: string): unknown {
  try {
    return text.trim() ? JSON.parse(text) : null;
  } catch {
    return UNREADABLE;
  }
}
