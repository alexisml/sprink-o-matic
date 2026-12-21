// Formatting only: the words and the figures come from the integration. Times arrive as local wall-clock
// ISO strings with their offset ("2026-01-13T00:24-03:00"): the page shows them as written, never converted.

export type Words = Record<string, string>;

/** A word of the page, its {name} parts filled. A missing word shows its key, so a test can find it. */
export function say(words: Words, key: string, vars: Record<string, string | number> = {}): string {
  const text = words[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (all, name: string) => (name in vars ? String(vars[name]) : all));
}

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

/** A number with as many decimals as it has, up to `most`: a weight of 1, 1.5 or 0.25. */
export function decimal(value: number, language: string, most = 2): string {
  return new Intl.NumberFormat(language, {maximumFractionDigits: most}).format(value);
}

/** A bar's share, 0 to 1, whatever comes in. */
export function share(value: number | null | undefined): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;
}
