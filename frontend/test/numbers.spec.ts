// Numbers typed as a person types them, key by key: the page draws itself again at each key, and must never put
// another number in the field than the one being typed.
import {expect, test, type Locator, type Page} from "@playwright/test";

import {fixture, open, scene, words} from "./harness";

const S = fixture("settings.en");
const input = (page: Page, key: string, nth = 0): Locator =>
  page.locator(`sprink-o-matic-settings .setting[data-key="${key}"]`).getByRole("textbox").nth(nth);

/** A page as recorded, with a field's value put in. */
const stored = (at: string, key: string, value: unknown) => ({...S[at], page: {...S[at].page,
  fields: S[at].page.fields.map((f: any) => f.key === key ? {...f, value} : f)}});

async function keys(page: Page, field: Locator, presses: string): Promise<void> {
  await field.click();
  await page.keyboard.press("End");
  for (const k of presses) await page.keyboard.press(k === "<" ? "Backspace" : k);
}

const all = "<".repeat(8);
const clear = (text: string) => all + text;

async function saved(page: Page, got: {asked: () => Promise<any[]>}, lang = "en"): Promise<unknown> {
  await page.getByRole("button", {name: words(lang)["page.settings_save"], exact: true}).click();
  const asked = async () => (await got.asked()).filter((m) => m.type === "sprink_o_matic/settings/save");
  await expect.poll(async () => (await asked()).length).toBe(1);
  return (await asked())[0].values;
}

const MONTHLY = [4.5, 3.8, 2.8, 1.8, 1.1, 0.8, 0.9, 1.2, 1.9, 2.6, 3.4, 4.2];
const ROWS = [[5.25, 23.05], ["inf", 60]];
/** Where it is, its stored value and which of its inputs; the keys ("<" is Backspace); what is shown, and saved. */
const EDITS: [string, string, unknown, number, string, string, unknown][] = [
  ["tank", "tank_reserve_l", 1.5, 0, "<7", "1.7", 1.7],
  ["tank", "tank_reserve_l", 1.05, 0, "<7", "1.07", 1.07],
  ["tank", "tank_reserve_l", 0.05, 0, "<3", "0.03", 0.03],
  ["tank", "tank_reserve_l", 100.25, 0, "<<75", "100.75", 100.75],
  ["tank", "tank_reserve_l", 12, 0, ".50", "12.50", 12.5],
  ["tank", "tank_reserve_l", 12, 0, clear(".5"), ".5", 0.5],
  ["tank", "tank_reserve_l", 12.5, 0, all, "", null],
  ["tank", "tank_refill_min_minutes", 5, 0, "<12", "12", 12],
  ["site", "site_latitude", -30.5, 0, "<25", "-30.25", -30.25],
  ["site", "site_latitude", 30, 0, clear("-0.5"), "-0.5", -0.5],
  ["budget", "budget_et0_normal", MONTHLY, 1, "<05", "3.05", MONTHLY.with(1, 3.05)],
  ["tariff", "tariff_blocks", ROWS, 1, "<9", "23.09", [[5.25, 23.09], ["inf", 60]]],
  ["tariff", "tariff_blocks", ROWS, 0, "<<05", "5.05", [[5.05, 23.05], ["inf", 60]]],
  ["tariff", "tariff_blocks", ROWS, 0, "<<<", "5", [[5, 23.05], ["inf", 60]]],
];

for (const [at, key, value, nth, presses, shown, want] of EDITS) {
  test(`${key} ${JSON.stringify(value)}, typed ${presses}: ${shown || "empty"}`, async ({page}) => {
    const got = await open(page, "en", scene("en", "planned"),
                           {path: `/settings/${at}?show=${key}`, answers: {get: [stored(at, key, value)]}});
    await keys(page, input(page, key, nth), presses);
    await expect(input(page, key, nth)).toHaveValue(shown);
    expect(await saved(page, got)).toEqual({[key]: want});
  });
}

test("a phone gets the keypad that fits: no minus on it, so not where one may be typed", async ({page}) => {
  for (const [at, key, mode] of [["tank", "tank_reserve_l", "decimal"], ["tank", "tank_refill_min_minutes", "numeric"],
                                 ["site", "site_latitude", null]] as const) {
    await open(page, "en", scene("en", "planned"), {path: `/settings/${at}?show=${key}`});
    await expect(input(page, key)).toBeVisible();
    expect(await input(page, key).getAttribute("inputmode")).toBe(mode);
  }
});

test("a number typed back to the stored one is no change, however it is written", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [stored("tank", "tank_reserve_l", 1.5)]}});
  await keys(page, input(page, "tank_reserve_l"), "<50");
  await expect(input(page, "tank_reserve_l")).toHaveValue("1.50");
  await expect(page.locator(".setting.typed")).toHaveCount(0);
});

test("a comma is the decimal sign too, and shown where the language writes one", async ({page}) => {
  const get = [stored("tank", "tank_reserve_l", 1.5)];
  let got = await open(page, "es", scene("es", "planned"), {path: "/settings/tank", answers: {get}});
  await expect(input(page, "tank_reserve_l")).toHaveValue("1,5");
  await keys(page, input(page, "tank_reserve_l"), "<7");
  await expect(input(page, "tank_reserve_l")).toHaveValue("1,7");
  expect(await saved(page, got, "es")).toEqual({tank_reserve_l: 1.7});
  for (const [lang, typed, want] of [["en", "1,5", null], ["en", "2,75", 2.75], ["es", "2.75", 2.75], ["es", "0.125", 0.125],
                                     ["es", "0,125", 0.125], ["es", "1,125", 1.125], ["en", "1.125", 1.125]] as const) {
    got = await open(page, lang, scene(lang, "planned"), {path: "/settings/tank", answers: {get}});
    await keys(page, input(page, "tank_reserve_l"), clear(typed));
    await expect(input(page, "tank_reserve_l")).toHaveValue(typed);
    expect(await saved(page, got, lang), `${lang} ${typed}`).toEqual(want === null ? {} : {tank_reserve_l: want});
  }
});

test("where the language writes a decimal sign of its own, a point is shown: what is shown can be typed on", async ({page}) => {
  for (const lang of ["fa", "ar-EG"]) {                   // Persian and Egyptian Arabic write U+066B
    const view = {...scene("en", "planned"), language: lang};
    const got = await open(page, lang, view, {path: "/settings/tank", answers: {get: [stored("tank", "tank_reserve_l", 1.5)]}});
    await expect(input(page, "tank_reserve_l")).toHaveValue("1.5");
    await keys(page, input(page, "tank_reserve_l"), "<7");
    await page.getByRole("button", {name: words("en")["page.settings_save"], exact: true}).click();
    const saves = async () => (await got.asked()).filter((m: any) => m.type === "sprink_o_matic/settings/save");
    await expect.poll(async () => (await saves()).map((m: any) => m.values)).toEqual([{tank_reserve_l: 1.7}]);
  }
});

test("what may be thousands, or is no number, is refused as typed: never another number", async ({page}) => {
  for (const [lang, typed] of [["en", "1,500"], ["es", "1.500"], ["en", "1,500.5"], ["en", "1e"], ["en", "-"], ["en", "12 L"],
                               ["en", "1.2.3"], ["en", "Infinity"], ["en", "0x10"], ["en", "1e999"], ["en", "-1e999"]] as const) {
    const got = await open(page, lang, scene(lang, "planned"), {path: "/settings/tank"});
    await keys(page, input(page, "tank_reserve_l"), clear(typed));
    await expect(input(page, "tank_reserve_l")).toHaveValue(typed);
    expect(await saved(page, got, lang), typed).toEqual({tank_reserve_l: "?"});
  }
});

test("a number pasted is read as one typed", async ({page, context}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  for (const [pasted, want] of [["23.09", 23.09], [" 23,09 ", 23.09], ["1,500", "?"], ["-4", -4], ["a lot", "?"]] as const) {
    const got = await open(page, "en", scene("en", "planned"), {path: "/settings/tank"});
    const field = input(page, "tank_reserve_l");
    await field.click();
    await field.evaluate((e: HTMLInputElement, text) => {
      e.select();
      document.execCommand("insertText", false, text);
    }, pasted);
    expect(await saved(page, got), pasted).toEqual({tank_reserve_l: want});
  }
});

test("Discard empties what couldn't be read too", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank"});
  const field = input(page, "tank_reserve_l"), was = await field.inputValue();
  await keys(page, field, "e");
  await page.getByRole("button", {name: words("en")["page.settings_discard"], exact: true}).click();
  await expect(field).toHaveValue(was);
  await expect(page.locator(".setting.typed")).toHaveCount(0);
});

test("a row removed leaves each number in its own row", async ({page}) => {
  const got = await open(page, "en", scene("en", "planned"), {path: "/settings/tariff",
    answers: {get: [stored("tariff", "tariff_blocks", [[1.5, 10], [2.5, 20], ["inf", 30]])]}});
  await keys(page, input(page, "tariff_blocks", 0), "<7");
  await page.getByRole("button", {name: new RegExp(words("en")["page.settings_row_remove"].replace("{row}", "1") + "$")}).last().click();
  await expect(input(page, "tariff_blocks", 0)).toHaveValue("2.5");
  expect(await saved(page, got)).toEqual({tariff_blocks: [[2.5, 20], ["inf", 30]]});
});

test("Force full's amount is typed key by key too, with a point or a comma", async ({page}) => {
  for (const [lang, presses, shown, want] of [["en", "1.5<7", "1.7", 1.7], ["es", "1,5<7", "1,7", 1.7], ["en", "2,5", "2,5", 2.5]] as const) {
    const view = scene(lang, "planned");
    const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
    full.amount.step = 0.1;
    const {asked} = await open(page, lang, view, {figures: full, path: `/force/${full.key}`});
    const field = page.locator(".amount").getByRole("textbox");
    await keys(page, field, presses);
    await expect(field).toHaveValue(shown);
    await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures")
      .map((m: any) => m.amount_mm)).toEqual([want]);
  }
});

test("the decimal sign shown and typed is the profile's number format's, not the language's", async ({page}) => {
  for (const [lang, number_format, shown, typed, thousands] of [["es", "comma_decimal", "1.5", "2.25", "1,500"], ["en", "decimal_comma", "1,5", "2,25", "1.500"]] as const) {
    const got = await open(page, lang, scene(lang, "planned"), {path: "/settings/tank", chosen: {number_format},
      answers: {get: [stored("tank", "tank_reserve_l", 1.5)]}});
    const field = input(page, "tank_reserve_l");
    await expect(field).toHaveValue(shown);
    await field.fill(thousands);                                                         // the other sign before three digits: maybe thousands
    await expect(page.getByRole("button", {name: words(lang)["page.settings_save"], exact: true})).toBeVisible();
    await field.fill(typed);
    expect(await saved(page, got, lang)).toEqual({tank_reserve_l: 2.25});
  }
});

test("a number with nothing stored is an empty field, and one refused as typed stays as typed", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [stored("tank", "tank_reserve_l", null)]}});
  const field = input(page, "tank_reserve_l");
  await expect(field).toHaveValue("");
  await expect(page.locator('.setting[data-key="tank_reserve_l"] input')).toHaveAttribute("placeholder", "");
  await keys(page, field, "7x");
  await expect(field).toHaveValue("7x");
});
