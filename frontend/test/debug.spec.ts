import {expect, test} from "@playwright/test";

import {DESKTOP, LANGUAGES, PHONE, fixture, open, scene, text, words} from "./harness";

const TABS = ["tonight", "last_night", "inputs", "gaps", "runs", "state"];

async function debugPage(page: any, lang: string, narrow = false) {
  const got = await open(page, lang, scene(lang, "planned"), {narrow});
  await page.getByRole("button", {name: new RegExp(words(lang)["page.debug"])}).click();
  await expect(page.getByRole("tab").first()).toBeVisible();
  return got;
}

test("only an administrator is offered the debug view", async ({page}) => {
  for (const name of ["read_only", "user"]) {
    await open(page, "en", scene("en", name));
    await expect(page.getByRole("button", {name: new RegExp(words("en")["page.debug"])})).toHaveCount(0);
  }
  await open(page, "en", scene("en", "planned"));
  await expect(page.getByRole("button", {name: new RegExp(words("en")["page.debug"])})).toBeVisible();
});

for (const lang of LANGUAGES) {
  for (const [width, size] of [["phone", PHONE], ["desktop", DESKTOP]] as const) {
    test(`every debug tab draws in ${lang} on a ${width}`, async ({page}) => {
      await page.setViewportSize(size);
      const {errors} = await debugPage(page, lang, width === "phone");
      const w = words(lang);
      for (const tab of TABS) {
        await page.getByRole("tab", {name: w[`page.debug_${tab}`]}).click();
        await expect(page.getByRole("tab", {name: w[`page.debug_${tab}`]})).toHaveAttribute("aria-selected", "true");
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
  await page.getByRole("tab", {name: w["page.debug_inputs"]}).click();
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
  await page.getByRole("tab", {name: words("en")["page.debug_runs"]}).click();
  const runs = page.locator("sprink-o-matic-debug .runs li");
  await expect(runs).toHaveCount(ledger.runs.length);
  await expect(runs.first()).toContainText(ledger.runs[0].when);
  await page.getByRole("button", {name: words("en")["page.debug_more"]}).click();
  await expect(runs).toHaveCount(ledger.runs.length * 2);
  const pages = (await asked()).filter((m: any) => m.type === "sprink_o_matic/ledger").map((m: any) => m.offset);
  expect(pages).toEqual([0, ledger.runs.length]);
});

test("refresh reads the debug view again; a refusal says why", async ({page}) => {
  const {asked} = await debugPage(page, "en");
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/debug").length).toBe(2);
  await page.evaluate(() => {
    (document.querySelector("sprink-o-matic-panel") as any).hass.callWS = async () => { throw {message: "Unauthorized"}; };
  });
  await page.getByRole("button", {name: words("en")["page.debug_refresh"]}).click();
  await expect(page.locator("sprink-o-matic-debug .banner.error")).toContainText("Unauthorized");
});
