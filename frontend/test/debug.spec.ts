import {expect, test} from "@playwright/test";

import {DESKTOP, LANGUAGES, LOST, PHONE, alerts, connection, fixture, link, open, scene, tab, text, words} from "./harness";

const TABS = ["tonight", "last_night", "inputs", "gaps", "runs", "state"];

const debugTab = (page: any, name: string, lang = "en") => page.locator("sprink-o-matic-debug")
  .getByRole("tab", {name: words(lang)[`page.debug_${name}`], exact: true});

async function debugPage(page: any, lang: string, narrow = false, more = {}) {
  const got = await open(page, lang, scene(lang, "planned"), {narrow, path: "/settings", ...more});
  await link(page, words(lang)["page.debug"]).click();
  await expect(debugTab(page, "tonight", lang)).toBeVisible();
  return got;
}

test("only an administrator is offered the debug view", async ({page}) => {
  for (const name of ["read_only", "user"]) {
    await open(page, "en", scene("en", name));
    await expect(link(page, words("en")["page.debug"])).toHaveCount(0);
  }
  await open(page, "en", scene("en", "planned"));
  await tab(page, "settings").click();
  await expect(link(page, words("en")["page.debug"])).toBeVisible();
});

for (const lang of LANGUAGES) {
  for (const [width, size] of [["phone", PHONE], ["desktop", DESKTOP]] as const) {
    test(`every debug tab draws in ${lang} on a ${width}`, async ({page}) => {
      await page.setViewportSize(size);
      const {errors} = await debugPage(page, lang, width === "phone");
      for (const tab of TABS) {
        await debugTab(page, tab, lang).click();
        await expect(debugTab(page, tab, lang)).toHaveAttribute("aria-selected", "true");
        const said = await text(page);
        expect(said, tab).not.toMatch(/page\.[a-z_]+|\{[a-z_]+\}|undefined|NaN|\[object/);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, tab).toBeLessThanOrEqual(0);
      }
      expect(errors).toEqual([]);
    });
  }
}

test("the trace shows each zone by its name, and a step opens to its numbers", async ({page}) => {
  const debug = fixture("debug");
  const view = scene("en", "planned");
  await debugPage(page, "en");
  for (const z of view.zones) await expect(page.locator("sprink-o-matic-debug h4", {hasText: z.name})).toBeVisible();
  const first = debug.tonight.trace.inputs[0];
  const step = page.locator("sprink-o-matic-debug .step").first();
  await expect(step).toContainText(first.check);
  await step.locator("summary").click();
  for (const key of Object.keys(first.inputs).slice(0, 3)) await expect(step.locator("dt", {hasText: key}).first()).toBeVisible();
});

test("an input past its age limit is marked stale with the limit; one with no reading, unavailable",
     async ({page}) => {
  const debug = fixture("debug");
  const w = words("en");
  await debugPage(page, "en");
  await debugTab(page, "inputs").click();
  const rows = Object.values(debug.inputs).flat() as any[];
  const stale = rows.find((x) => !x.fresh && x.max_age_min !== null);
  const gone = rows.find((x) => !x.fresh && x.max_age_min === null);
  const reading = (r: any) => page.locator("sprink-o-matic-debug .reading", {hasText: r.entity});
  await expect(reading(stale).locator(".stale")).toHaveText(
    w["page.debug_stale"].replace("{limit}", String(stale.max_age_min)));
  await expect(reading(gone).locator(".stale")).toHaveText(w["page.debug_unavailable"]);
});

test("the runs come a page at a time, newest first", async ({page}) => {
  const ledger = fixture("ledger");
  const {asked} = await debugPage(page, "en");
  await debugTab(page, "runs").click();
  const runs = page.locator("sprink-o-matic-debug .runs li");
  await expect(runs).toHaveCount(ledger.total);                 // fewer than a page: all of them
  await expect(runs.first()).toContainText(ledger.runs[0].when);
  // pages of the recorded size: set the page to 5 by making the stand-in's whole ledger 2 pages of 50 + 5
  await page.evaluate(() => { (window as any).ledgerTotal = 55; });
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await expect(runs).toHaveCount(50);
  await page.getByRole("button", {name: words("en")["page.debug_more"]}).click();
  await expect(runs).toHaveCount(55);
  await expect(runs.nth(50)).toContainText("n=50");             // the next page, not the first again
  await expect(page.getByRole("button", {name: words("en")["page.debug_more"]})).toHaveCount(0);
  const pages = (await asked()).filter((m: any) => m.type === "sprink_o_matic/ledger").map((m: any) => m.offset);
  expect(pages).toEqual([0, 0, 50]);
});

test("a run booked between pages starts the runs again, so none shows twice", async ({page}) => {
  const {asked} = await debugPage(page, "en");
  await page.evaluate(() => { (window as any).ledgerTotal = 60; });
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await debugTab(page, "runs").click();
  await expect(page.locator("sprink-o-matic-debug .runs li")).toHaveCount(50);
  await page.evaluate(() => { (window as any).ledgerTotal = 61; });          // a run booked
  await page.getByRole("button", {name: words("en")["page.debug_more"]}).click();
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/ledger")
    .map((m: any) => m.offset)).toEqual([0, 0, 50, 0]);
  await expect(page.locator("sprink-o-matic-debug .runs li")).toHaveCount(50);
});

test("refresh reads the debug view again; a refusal says why", async ({page}) => {
  const {asked} = await debugPage(page, "en");
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/debug").length).toBe(2);
  await page.evaluate(() => {
    (document.querySelector("sprink-o-matic-panel") as any).hass.callWS = async () => { throw {message: "Unauthorized"}; };
  });
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await expect(alerts(page, "error", "sprink-o-matic-debug")).toContainText("Unauthorized");
});

test("an input whose entity is gone is unavailable, whatever its age limit", async ({page}) => {
  const debug = fixture("debug");
  const gone = {entity: "sensor.gone", state: null, unit: null, age_min: null, fresh: false, max_age_min: 15};
  await debugPage(page, "en");
  await page.evaluate((d) => {
    const hass = (document.querySelector("sprink-o-matic-panel") as any).hass;
    const ask = hass.callWS;
    hass.callWS = async (m: any) => m.type === "sprink_o_matic/debug" ? d : ask(m);
  }, {...debug, inputs: {...debug.inputs, humidity: [gone]}});
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await debugTab(page, "inputs").click();
  await expect(page.locator("sprink-o-matic-debug .reading", {hasText: "sensor.gone"}).locator(".stale"))
    .toHaveText(words("en")["page.debug_unavailable"]);
});

test("a step says its outcome to a screen reader, not by its mark alone", async ({page}) => {
  const debug = fixture("debug");
  await debugPage(page, "en");
  const first = page.locator("sprink-o-matic-debug .step summary").first();
  await expect(first).toContainText(`${debug.tonight.trace.inputs[0].outcome}:`);
});

test("its times are in the user's format: when it was read, a step's, and the hours with no data", async ({page}) => {
  const w = words("en"), debug = fixture("debug"), hour = (h: string) => `2026-12-05T${h}:00:00-03:00`;
  const step = {...debug.tonight.trace.inputs[0], at: hour("19")};
  const of = (gaps: object) => ({...debug, at: hour("21"), last_hour: hour("20"), gaps,
    tonight: {...debug.tonight, trace: {...debug.tonight.trace, inputs: [step]}}});
  await debugPage(page, "en", false, {chosen: {time_format: "12"}, answers: {debug: [
    {...of({filled_hours: [hour("13")], rain_gaps: [], missing: [[hour("15"), "wind"]]}), wait: 300},
    of({filled_hours: [], rain_gaps: [], missing: []})]}});
  const view = page.locator("sprink-o-matic-debug"), nothing = view.getByText(w["page.debug_none"], {exact: true});
  await expect(view.locator(".head")).toContainText(w["page.debug_hint"]);                        // until it is read
  await expect(view.locator(".head")).toContainText("As of Sat, Dec 5 9:00 PM");
  await expect(view.locator(".step .at").first()).toHaveText("7:00 PM");
  await debugTab(page, "gaps").click();
  await expect(view).toContainText("Last hour counted: Sat, Dec 5 8:00 PM");
  await expect(view.locator("li")).toHaveText(["Sat, Dec 5 1:00 PM", "Sat, Dec 5 3:00 PM: wind"]);
  await expect(nothing).toHaveCount(1);
  await page.getByRole("button", {name: w["page.debug_refresh"]}).click();
  await expect(nothing).toHaveCount(3);
});

test("the debug view is read again in the user's new language", async ({page}) => {
  const {asked} = await debugPage(page, "en");
  await page.evaluate(() => { (document.querySelector("sprink-o-matic-panel") as any).shadowRoot
    .querySelector("sprink-o-matic-debug").locale = {language: "es"}; });
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/debug")
    .map((m: any) => m.language)).toEqual(["en", "es"]);
});

for (const lang of LANGUAGES) {
  test(`${lang}: the connection lost before the debug view came is said, and its return reads it`, async ({page}) => {
    await open(page, lang, scene(lang, "planned"), {path: "/debug", answers: {debug: [LOST, fixture("debug")]}});
    const said = alerts(page, "", "sprink-o-matic-debug");
    await expect(said).toHaveText(words(lang)["page.lost_answer"]);
    await expect(said).toHaveAttribute("data-level", "warning");
    await connection(page, "disconnected");
    await connection(page, "ready");
    await expect(page.locator("sprink-o-matic-debug .step").first()).toBeVisible();
    await expect(said).toHaveCount(0);
  });
}

test("more runs lost with the connection are said; a return with nothing lost keeps the runs shown", async ({page}) => {
  const {asked} = await debugPage(page, "en"), ledger = fixture("ledger");
  const reads = async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/ledger").length;
  await connection(page, "disconnected");
  await connection(page, "ready");
  await page.waitForTimeout(100);
  expect(await reads()).toBe(1);
  const first = {...ledger, total: ledger.runs.length + 5, offset: 0};
  await open(page, "en", scene("en", "planned"), {path: "/debug", answers: {ledger: [first, LOST, first]}});
  await debugTab(page, "runs").click();
  await page.getByRole("button", {name: words("en")["page.debug_more"]}).click();
  await expect(alerts(page, "warning", "sprink-o-matic-debug")).toHaveText(words("en")["page.lost_answer"]);
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(alerts(page, "", "sprink-o-matic-debug")).toHaveCount(0);
  await open(page, "en", scene("en", "planned"), {path: "/debug", answers: {ledger: [first, {code: "x", message: "Gone"}]}});
  await debugTab(page, "runs").click();
  await page.getByRole("button", {name: words("en")["page.debug_more"]}).click();
  await expect(alerts(page, "error", "sprink-o-matic-debug")).toHaveText(words("en")["page.debug_failed"].replace("{error}", "Gone"));
});
