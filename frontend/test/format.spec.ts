// The one module that writes numbers, money, dates and times: what each choice of Home Assistant's profile gives.
import {expect, test} from "@playwright/test";

import {ENGLISH, about, day, decimal, hour, localeOf, money, month, number, percent, say, separator, span, time, weekStart, when, written,
        type Locale} from "../src/format";
import {profile} from "./harness";

const NB = "\u00a0";
const plain = (s: string) => s.replace(/\s/g, " ").replaceAll("’", "'");       // whichever of its spaces and quotes a browser has

/** The format chosen, in a language; 12345.5 with a decimal, 1234, money, and the decimal sign of what is typed. */
const NUMBERS: [string, string, string, string, string, string][] = [
  ["language", "en", "12,345.5", "1,234", "€1,240.00", "."],
  ["language", "es", "12.345,5", "1234", "1240,00 €", ","],
  ["language", "es-419", "12,345.5", "1,234", "EUR 1,240.00", "."],
  ["comma_decimal", "es", "12,345.5", "1,234", "€1,240.00", "."],
  ["decimal_comma", "en", "12.345,5", "1.234", "1.240,00 €", ","],
  ["space_comma", "en", "12 345,5", "1 234", "1 240,00 €", ","],
  ["quote_decimal", "en", "12'345.5", "1'234", "EUR 1'240.00", "."],
  ["none", "es", "12345.5", "1234", "€1240.00", "."]];

for (const [number_format, lang, big, thousand, sum, sign] of NUMBERS) {
  test(`numbers and money as ${number_format} has them, in ${lang}`, () => {
    const l = profile(lang, {number_format});
    expect([plain(decimal(12345.5, l)), plain(number(1234.4, l)), plain(money(1240, l)), separator(l)]).toEqual([big, thousand, sum, sign]);
  });
}

test("a number has the decimals asked for, or as many as it has up to the most", () => {
  const en = profile("en");
  expect([number(1.25, en), number(9, en, 1), number(1234.567, en, 2)]).toEqual(["1", "9.0", "1,234.57"]);
  expect([decimal(1, en), decimal(0.25, en), decimal(0.123456, en), decimal(0.123456, en, 4)]).toEqual(["1", "0.25", "0.12", "0.1235"]);
  expect(number(1234.5, profile("en", {number_format: "system"}), 1)).toBe(new Intl.NumberFormat(undefined, {minimumFractionDigits: 1}).format(1234.5));
});

test("money is in the installation's currency, on one line, and an unknown one says so", () => {
  const pesos = (lang: string, chosen: Partial<Locale> = {}) => profile(lang, {currency: "UYU", ...chosen});
  expect([money(1240, pesos("es")), money(1240, pesos("en"))]).toEqual([`1240,00${NB}UYU`, `UYU${NB}1,240.00`]);
  expect([money(12.5, profile("en")), money(-5, profile("en")), money(0, profile("en"))]).toEqual(["€12.50", "-€5.00", "€0.00"]);
  expect([money(null, profile("en")), money(null, pesos("es"))]).toEqual(["€?", `?${NB}UYU`]);
  expect(money(1240, {language: "en"})).toBe("1,240.00");                               // no currency told
});

test("the decimals of money are Home Assistant's two, the sensor's own, or those of the settings for all", () => {
  const sensors = {month_cost: 0, year_cost: 3}, l = profile("en", {sensors});
  const all = (l: Locale) => [money(12.5, l), money(12.5, l, "month_cost"), money(12.5, l, "year_cost"), money(12.5, l, "extra_cost")];
  expect(all(l)).toEqual(["€12.50", "€13", "€12.500", "€12.50"]);
  expect(all({...l, decimals: null})).toEqual(all(l));
  expect(all({...l, decimals: 0})).toEqual(["€13", "€13", "€13", "€13"]);
  expect(all({...l, decimals: 1})).toEqual(["€12.5", "€12.5", "€12.5", "€12.5"]);
  expect(written(["⟦m:12.50@month_cost⟧", "⟦m:12.50@year_cost⟧", "⟦m:@month_cost⟧"], l)).toEqual(["€13", "€12.500", "€?"]);
});

test("the display precision is read of our own sensors, and a change of it is a change of format", () => {
  const sensor = (platform: string, translation_key: string, display_precision?: number | null) => ({platform, translation_key, display_precision});
  const hass = (entities?: object) => ({language: "en", locale: {language: "en"}, entities}) as any;
  const first = localeOf(hass({a: sensor("sprink_o_matic", "month_cost", 0), b: sensor("other", "year_cost", 1), c: sensor("sprink_o_matic", "extra_cost"),
                               d: sensor("sprink_o_matic", "budget_left", null)}), {...ENGLISH, decimals: 1});
  expect([first.sensors, first.decimals]).toEqual([{month_cost: 0}, 1]);                 // the settings' are kept
  expect(localeOf(hass({a: sensor("sprink_o_matic", "month_cost", 0)}), first)).toBe(first);
  expect(localeOf(hass({a: sensor("sprink_o_matic", "month_cost", 2)}), first).sensors).toEqual({month_cost: 2});
  const [a, b] = [sensor("sprink_o_matic", "month_cost", 2), sensor("sprink_o_matic", "extra_cost", 1)], both = localeOf(hass({a, b}), first);
  expect(localeOf(hass({b, a}), both)).toBe(both);                                       // in whatever order they are told
  expect(localeOf(hass(), first).sensors).toEqual({});
});

test("a share of 100 has a space where the language writes one", () => {
  for (const spaced of ["cs", "de", "fi", "fr", "sk", "sv"]) expect(percent(45, profile(spaced))).toBe(`45${NB}%`);
  expect([percent(45, profile("es")), percent(45, profile("en")), percent(1450, profile("de"))]).toEqual(["45%", "45%", `1.450${NB}%`]);
});

/** The clock chosen, in a language: midnight's hour, an afternoon's, and an hour's mark. */
const CLOCKS: [string | undefined, string, string, string, string][] = [
  ["language", "en", "12:24 AM", "9:05 PM", "9 PM"], ["language", "es", "0:24", "21:05", "21"], ["24", "en", "00:24", "21:05", "21"],
  ["12", "es", "12:24 a. m.", "9:05 p. m.", "9 p. m."], [undefined, "en-GB", "0:24", "21:05", "21"]];

for (const [time_format, lang, midnight, evening, mark] of CLOCKS) {
  test(`the clock as ${time_format} has it, in ${lang}`, () => {
    const l = profile(lang, {time_format});
    expect([time("2026-01-13T00:24-03:00", l), time("21:05:00", l), hour(21, l)].map(plain)).toEqual([midnight, evening, mark]);
  });
}

test("the system's clock is the browser's", () => {
  const own = new Date(2023, 0, 1, 22).toLocaleString().includes("10");
  expect(time("22:00", profile("es", {time_format: "system"})).includes("10")).toBe(own);
});

test("a time is the garden's as written, whatever its offset, and nothing where there is none", () => {
  const l = profile("en");
  for (const offset of ["-03:00", "+13:00", "Z", ""]) expect(when(`2026-01-13T23:59${offset}`, l)).toBe("Tue, Jan 13 23:59");
  for (const none of [null, undefined, ""]) expect([time(none, l), day(none, l), when(none, l)]).toEqual(["", "", ""]);
  expect([time("2026-01-13", l), day("soon", l)]).toEqual(["", ""]);
});

test("dates are in the user's language, whatever the number format", () => {
  const es = profile("es", {number_format: "comma_decimal"}), en = profile("en");
  expect([day("2026-01-13", es), day("2026-01-13", en)]).toEqual(["mar, 13 ene", "Tue, Jan 13"]);
  expect(day("2026-01-13", en, {weekday: "narrow"})).toBe("T");
  expect([month(0, es), month(11, es, "short"), month(1, en)]).toEqual(["enero", "dic", "February"]);
  expect(plain(span("2026-03-01", "2026-03-31", en, {day: "numeric", month: "long"}))).toBe("March 1 – 31");
});

test("the week begins on the day the user chose, or else on their language's", () => {
  const all = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  for (const lang of ["en", "es"]) expect(all.map((first_weekday) => weekStart(profile(lang, {first_weekday})))).toEqual([0, 1, 2, 3, 4, 5, 6]);
  expect([weekStart(profile("en")), weekStart({language: "es-ES"})]).toEqual([0, 1]);
});

test("what the integration says has each figure written for the user, and all else as it is", () => {
  const says = {title: "Lawn ⟦n:12345⟧ L (⟦n:9.0⟧ mm)", says: ["⟦m:1240⟧ of ⟦m:⟧, ⟦p:45⟧", "⟦d:2026-01-13⟧, ⟦t:21:05⟧; ⟦w:2026-01-13T00:24⟧"],
                money: "⟦m:12.50⟧", litres: 12345, at: "2026-01-13T00:24-03:00", none: null, on: true, odd: "⟦x:1⟧ ⟦n"};
  const got = written(says, profile("es"));
  expect(got.title).toBe("Lawn 12.345 L (9,0 mm)");
  expect(got.says.map(plain)).toEqual(["1240,00 € of ? €, 45%", "mar, 13 ene, 21:05; mar, 13 ene 0:24"]);
  expect(plain(got.money)).toBe("12,50 €");
  expect([got.litres, got.at, got.none, got.on, got.odd]).toEqual([12345, says.at, null, true, says.odd]);
  expect(written("⟦n:1500⟧", profile("en"))).toBe("1,500");
});

test("a word of the page has its numbers written too, and a missing word shows its key", () => {
  const l = profile("en"), words = {"page.x": "{n} of {name}, {other}", "page.about": "about {figure}"};
  expect(say(words, "page.x", {n: 1500.5, name: "1500 ⟦n:1500⟧"}, l)).toBe("1,500.5 of 1500 1,500, {other}");
  expect(say(words, "page.y", {}, l)).toBe("page.y");
  const t = (key: string, vars = {}) => say(words, `page.${key}`, vars, l);
  expect([about(t, "1,500 L"), about(t, "0 L"), about(t, "€?"), about(t, "5", false)]).toEqual(["about 1,500 L", "0 L", "€?", "5"]);
});

test("the profile comes from Home Assistant, and is the same one until something in it changes", () => {
  const hass = {language: "es", locale: {language: "en", number_format: "none", time_format: "24", first_weekday: "monday"},
                config: {time_zone: "UTC", currency: "EUR"}} as any;
  const first = localeOf(hass, {language: "en"});
  expect(first).toEqual({language: "en", number_format: "none", time_format: "24", first_weekday: "monday", currency: "EUR", sensors: {}});
  expect(localeOf({...hass, locale: {...hass.locale}}, first)).toBe(first);
  expect(localeOf({...hass, locale: {...hass.locale, time_format: "12"}}, first).time_format).toBe("12");
  expect(localeOf({language: "es"} as any, first).language).toBe("es");
  expect(localeOf({} as any, first).language).toBe("en");
});
