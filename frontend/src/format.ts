// Formatting only: the words and the figures come from the integration. Times arrive as local wall-clock
// ISO strings with their offset ("2026-01-13T00:24-03:00"): the page shows them as written, never converted.

export type Words = Record<string, string>;

/** A word of the page, its {name} parts filled. A missing word shows its key, so a test can find it. */
export function say(words: Words, key: string, vars: Record<string, string | number> = {}): string {
  const text = words[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (all, name: string) => (name in vars ? String(vars[name]) : all));
}

/** The one mark of an estimate, "about", before its figure. A zero and an unknown have none: neither is an estimate. */
export const about = (t: (key: string, vars?: Record<string, string | number>) => string, figure: string, estimated = true): string =>
  estimated && /[1-9]/.test(figure) ? t("about", {figure}) : figure;

export function time(iso: string | null | undefined): string {
  return iso && iso.length >= 16 ? iso.slice(11, 16) : "";
}

export function day(iso: string | null | undefined, language: string): string {
  if (!iso) return "";
  const noon = new Date(`${iso.slice(0, 10)}T12:00:00Z`);
  if (Number.isNaN(noon.getTime())) return "";
  return new Intl.DateTimeFormat(language, {weekday: "short", day: "numeric", month: "short", timeZone: "UTC"})
    .format(noon);
}

export function when(iso: string | null | undefined, language: string): string {
  return iso ? `${day(iso, language)} ${time(iso)}`.trim() : "";
}

export function number(value: number, language: string, digits = 0): string {
  return new Intl.NumberFormat(language, {maximumFractionDigits: digits, minimumFractionDigits: digits})
    .format(value);
}

/** The integration's own sentences say litres bare ("1234 L"): the same ones with them as `number` has them, so a page
 * has one number format; and money ("$ 1 240") kept on one line. Everything else in `said` stays. */
export function readable<T>(said: T, language: string): T {
  if (typeof said === "string") {
    return said.replace(/\b\d{4,}(?=(?: \S+ \d+)? L\b)/g, (n) => number(Number(n), language))              // and "1500 of 3000 L"
      .replace(/\$ (?:\?|\d{1,3}(?: \d{3})*)/g, (sum) => sum.replaceAll(" ", "\u00a0")) as T;
  }
  if (Array.isArray(said)) return said.map((x) => readable(x, language)) as T;
  if (!said || typeof said !== "object") return said;
  return Object.fromEntries(Object.entries(said).map(([k, x]) => [k, readable(x, language)])) as T;
}

/** A number with as many decimals as it has, up to `most`: a weight of 1, 1.5 or 0.25. */
export function decimal(value: number, language: string, most = 2): string {
  return new Intl.NumberFormat(language, {maximumFractionDigits: most}).format(value);
}

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** The day a week begins on, 0 for Sunday: the one chosen in the user's profile, or else the language's. */
export function weekStart(chosen: string | undefined, language: string): number {
  const at = WEEKDAYS.indexOf(chosen ?? "");
  if (at >= 0) return at;
  const locale = new Intl.Locale(language) as Intl.Locale & {weekInfo?: {firstDay: number}; getWeekInfo?: () => {firstDay: number}};
  return ((locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 1) % 7;                // Firefox has neither: Monday
}

/** A bar's share, 0 to 1, whatever comes in. */
export function share(value: number | null | undefined): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;
}
