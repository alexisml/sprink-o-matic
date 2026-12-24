// A number typed in the panel. Not `type="number"`: with the text it can't read (a comma, in a browser that writes a
// point) the browser drops characters, and 1,5 is 15. Here a number is what is typed or it is refused, never another.

import {html, nothing, type TemplateResult} from "lit";
import {ref} from "lit/directives/ref.js";

import {has, under, type Labelled} from "./ha";

export const UNREADABLE = "?";                               // what isn't a number: refused as any bad value
export type Typed = number | string | null;                  // a number, UNREADABLE, or none

export const plain = (v: unknown) => v === "" || v === undefined || (Array.isArray(v) && !v.length) ? null : v;
export const same = (a: unknown, b: unknown) => JSON.stringify(plain(a)) === JSON.stringify(plain(b));

/** Writes `value` in a field only when what is there reads as something else: what is being typed is never put in
 * order under the cursor. */
export const written = (value: unknown, read: (text: string) => unknown, show: (value: unknown) => string) =>
  ref((e?: Element) => {
    const el = e as HTMLInputElement | HTMLTextAreaElement | undefined;
    if (el && !same(read(el.value ?? ""), value)) el.value = show(value);
  });

/** The decimal sign shown: the language's, or a point where that is neither of the two `read` takes. */
const separator = (language: string): string =>
  new Intl.NumberFormat(language).formatToParts(1.5).some((p) => p.type === "decimal" && p.value === ",") ? "," : ".";

/** A point and a comma are both the decimal sign, but the one the language doesn't write, before three digits, may be
 * the thousands': 1,500 in English isn't read. */
function read(text: string, language: string): Typed {
  const t = text.trim(), other = separator(language) === "," ? "\\." : ",";
  if (!t) return null;
  if (!/^[+-]?(\d+[.,]?\d*|[.,]\d+)(e[+-]?\d+)?$/i.test(t)) return UNREADABLE;
  const n = Number(t.replace(",", "."));                    // 1e999 is infinity, which JSON would send as none
  return !Number.isFinite(n) || new RegExp(`^[+-]?[1-9]\\d{0,2}${other}\\d{3}$`).test(t) ? UNREADABLE : n;
}

export interface NumberOptions extends Labelled {
  whole?: boolean;
  low?: number | null;
  unit?: string;
  placeholder?: string | number | null;
}

/** The field for a number, in Home Assistant's own input; `change` gets what was typed. Not its number selector, which
 * is a `type="number"`. A phone shows its keypad, without the minus where none fits. */
export function numeric(f: NumberOptions, value: unknown, language: string, change: (v: Typed) => void): TemplateResult {
  const show = (v: unknown) => typeof v === "number" ? String(v).replace(".", separator(language)) : String(v ?? "");
  return typed(f, value, (text) => read(text, language), show, change,
               {inputmode: (f.low ?? -1) < 0 ? undefined : f.whole ? "numeric" : "decimal", placeholder: show(f.placeholder), unit: f.unit});
}

/** A line of text to type in, read and shown as told. */
export function typed<T>(f: Labelled, value: unknown, read: (text: string) => T, show: (value: unknown) => string,
                         change: (v: T) => void, {inputmode, placeholder, unit}:
                         {inputmode?: string; placeholder?: string; unit?: string} = {}): TemplateResult {
  const input = (e: Event) => change(read((e.currentTarget as HTMLInputElement).value ?? ""));
  if (has("ha-input")) {
    return html`<ha-input autocomplete="off" .label=${f.label} .hint=${f.help ?? ""} .invalid=${!!f.error}
      .validationMessage=${f.error ?? ""} .required=${!!f.required} .disabled=${!!f.disabled}
      .placeholder=${placeholder ?? ""} .inputmode=${inputmode} ${written(value, read, show)} @input=${input}>${
        unit ? html`<span slot="end">${unit}</span>` : nothing}</ha-input>`;
  }
  return html`<label class="field${f.error ? " bad" : ""}"><span>${f.label}</span><span class="unit">
    <input type="text" autocomplete="off" aria-label=${f.label} placeholder=${placeholder ?? ""} inputmode=${inputmode ?? nothing}
      ?disabled=${!!f.disabled} ${written(value, read, show)} @input=${input}>${unit}</span></label>${under(f)}`;
}
