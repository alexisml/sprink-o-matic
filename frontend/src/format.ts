// The one place that writes a number, money, a date or a time, as Home Assistant writes them for this user: the rules
// of its frontend (common/number/format_number.ts, common/datetime/) on the user's profile and the installation's
// currency. It gives its own formatter to no panel (D-90). Words come from the integration, with their figures marked
// (`marked` in core/messages.py). Times arrive as local wall-clock ISO strings with their offset
// ("2026-01-13T00:24-03:00"): the page shows the garden's clock as written, never converted.

import type {Hass} from "./types";

export type Words = Record<string, string>;
export type Vars = Record<string, string | number>;

/** What the user's profile says, and the installation's currency. */
export interface Locale {
  language: string;
  number_format?: string;
  time_format?: string;
  first_weekday?: string;
  currency?: string;
  /** Decimals of money: as chosen in the settings, for all of it; or as given to a sensor of ours, for the sum it shows. */
  decimals?: number | null;
  sensors?: Record<string, number>;
}

export const ENGLISH: Locale = {language: "en"};

let entities: Hass["entities"], given: Record<string, number> = {};

/** The display precision of our sensors, by their key. Home Assistant keeps `of` until an entity changes. */
function precisions(of: Hass["entities"]): Record<string, number> {
  if (of !== entities) {
    entities = of;
    given = Object.fromEntries(Object.values(of ?? {}).filter((e) => e.platform === "sprink_o_matic" && e.display_precision != null)
      .map((e) => [e.translation_key, e.display_precision]).sort());
  }
  return given;
}

/** `was` again when nothing in it changed: Home Assistant hands over a new `hass` at every state. */
export function localeOf(hass: Hass, was: Locale): Locale {
  const {language = hass.language ?? "en", number_format, time_format, first_weekday} = hass.locale ?? {};
  const now = {language, number_format, time_format, first_weekday, currency: hass.config?.currency,
               decimals: was.decimals, sensors: precisions(hass.entities)};
  return JSON.stringify(now) === JSON.stringify(was) ? was : now;
}

const kept = new Map<string, unknown>();                      // a formatter costs far more to make than to use

function once<T>(make: new (language: any, options: any) => T, language: string | string[] | undefined, options: object): T {
  const key = JSON.stringify([make.name, language, options]);
  if (!kept.has(key)) kept.set(key, new make(language, options));
  return kept.get(key) as T;
}

// ---- numbers -----------------------------------------------------------------------------------------------

const NUMBERS: Record<string, string[] | undefined> = {
  comma_decimal: ["en-US", "en"], decimal_comma: ["de", "es", "it"], space_comma: ["fr", "sv", "cs"], quote_decimal: ["de-CH"],
  none: ["en-US"], system: undefined};                         // undefined: the browser's

const numbers = (l: Locale, options: Intl.NumberFormatOptions): Intl.NumberFormat =>
  once(Intl.NumberFormat, l.number_format! in NUMBERS ? NUMBERS[l.number_format!] : l.language,
       l.number_format === "none" ? {...options, useGrouping: false} : options);

const exactly = (digits: number) => ({minimumFractionDigits: digits, maximumFractionDigits: digits});

export const number = (value: number, l: Locale, digits = 0): string => numbers(l, exactly(digits)).format(value);

/** A number with as many decimals as it has, up to `most`: a weight of 1, 1.5 or 0.25. */
export const decimal = (value: number, l: Locale, most = 2): string => numbers(l, {maximumFractionDigits: most}).format(value);

export const percent = (value: number, l: Locale): string =>
  `${number(value, l)}${["cs", "de", "fi", "fr", "sk", "sv"].includes(l.language) ? "\u00a0" : ""}%`;

/** As Home Assistant writes the state of a sensor of money (common/entity/compute_state_display.ts): two decimals, or
 * the display precision of the `sensor` that shows it. "?" when it isn't known (a lost price). */
export function money(value: number | null, l: Locale, sensor = ""): string {
  const digits = value === null ? 0 : l.decimals ?? l.sensors?.[sensor] ?? 2;
  const written = numbers(l, {...exactly(digits), ...(l.currency ? {style: "currency", currency: l.currency} : {})});
  return written.formatToParts(value ?? 0).map((p) => value === null && p.type === "integer" ? "?" : p.value).join("");
}

/** The decimal sign of a number typed: the format's, or a point where that is neither of the two that are read. */
export const separator = (l: Locale): string => numbers(l, {}).formatToParts(1.5).some((p) => p.type === "decimal" && p.value === ",") ? "," : ".";

// ---- dates and times ---------------------------------------------------------------------------------------

const dates = (l: Locale, options: Intl.DateTimeFormatOptions) => once(Intl.DateTimeFormat, l.language, {...options, timeZone: "UTC"});
const DAY: Intl.DateTimeFormatOptions = {weekday: "short", day: "numeric", month: "short"};

function amPm({time_format, language}: Locale): boolean {
  if (time_format === "12" || time_format === "24") return time_format === "12";
  return new Date(2023, 0, 1, 22).toLocaleString(time_format === "system" ? undefined : language).includes("10");
}

/** A clock written in `iso`: a moment's or its own ("00:24"). */
export function time(iso: string | null | undefined, l: Locale): string {
  const at = iso?.match(/(?:^|T)(\d\d):(\d\d)/);
  return at ? dates(l, {hour: "numeric", minute: "2-digit", hourCycle: amPm(l) ? "h12" : "h23"}).format(Date.UTC(2026, 0, 1, +at[1], +at[2])) : "";
}

/** An hour of the clock, for a mark: "1", or "1 AM". */
export const hour = (h: number, l: Locale): string =>
  amPm(l) ? dates(l, {hour: "numeric", hourCycle: "h12"}).format(Date.UTC(2026, 0, 1, h)) : String(h);

/** The date in `iso`, with its weekday unless `options` ask for another way. */
export function day(iso: string | null | undefined, l: Locale, options = DAY): string {
  const at = Date.parse(iso?.slice(0, 10) ?? "");
  return Number.isNaN(at) ? "" : dates(l, options).format(at);
}

export const when = (iso: string | null | undefined, l: Locale): string => `${day(iso, l)} ${time(iso, l)}`.trim();

/** From one date to another, what they share said once: "March 1 – 31". */
export const span = (first: string, last: string, l: Locale, options: Intl.DateTimeFormatOptions): string =>
  dates(l, options).formatRange(Date.parse(first), Date.parse(last));

export const month = (index: number, l: Locale, style: "short" | "long" = "long"): string => dates(l, {month: style}).format(Date.UTC(2026, index, 1));

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** The day a week begins on, 0 for Sunday: the one chosen in the user's profile, or else the language's. */
export function weekStart(l: Locale): number {
  const at = WEEKDAYS.indexOf(l.first_weekday ?? "");
  if (at >= 0) return at;
  const locale = new Intl.Locale(l.language) as Intl.Locale & {weekInfo?: {firstDay: number}; getWeekInfo?: () => {firstDay: number}};
  return ((locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 1) % 7;                // Firefox has neither: Monday
}

// ---- in sentences ------------------------------------------------------------------------------------------

/** A word of the page, its {name} parts filled: a number as `decimal` has it, what the integration says (an error) as
 * `written` does. A missing word shows its key, so a test can find it. */
export function say(words: Words, key: string, vars: Vars, l: Locale): string {
  const filled = (v: string | number) => typeof v === "number" ? decimal(v, l) : written(v, l);
  return (words[key] ?? key).replace(/\{(\w+)\}/g, (all, name: string) => (name in vars ? filled(vars[name]) : all));
}

/** The one mark of an estimate, "about", before its figure. A zero and an unknown have none: neither is an estimate. */
export const about = (t: (key: string, vars?: Vars) => string, figure: string, estimated = true): string =>
  estimated && /[1-9]/.test(figure) ? t("about", {figure}) : figure;

const decimals = (value: string): number => value.split(".")[1]?.length ?? 0;
const FIGURES: Record<string, (value: string, l: Locale) => string> = {
  n: (v, l) => number(Number(v), l, decimals(v)),
  p: (v, l) => percent(Number(v), l),
  m: (v, l) => { const [sum, sensor] = v.split("@"); return money(sum ? Number(sum) : null, l, sensor); },
  t: time, d: (v, l) => day(v, l), w: when};

/** What the integration says, each figure marked in it written: "⟦n:1240⟧ L". All else in `said` stays. */
export function written<T>(said: T, l: Locale): T {
  if (typeof said === "string") return said.replace(/⟦([a-z]):([^⟧]*)⟧/g, (all, kind: string, value: string) => FIGURES[kind]?.(value, l) ?? all) as T;
  if (Array.isArray(said)) return said.map((x) => written(x, l)) as T;
  if (!said || typeof said !== "object") return said;
  return Object.fromEntries(Object.entries(said).map(([k, x]) => [k, written(x, l)])) as T;
}

/** A bar's share, 0 to 1, whatever comes in. */
export function share(value: number | null | undefined): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;
}
