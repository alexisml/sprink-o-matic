// A zone's soil probes on Home: what each has, what those that don't count in full wait for, and how it is worked out (F-221). Each stage is drawn
// from what the integration gives for it (tests/core/test_view.py, `_stages`).

import {expect, test, type Page} from "@playwright/test";

import {written} from "../src/format";
import {DESKTOP, LANGUAGES, PANEL, PHONE, fixture, hasElements, open, profile, scene, words} from "./harness";

const STAGES = ["soaking", "draining", "drying", "cap", "unclear", "first", "flat", "still", "unsteady", "order", "mixed", "settled", "typed",
  "user"] as const;

const staged = (lang: string, stage: string) => written(fixture(`probes.${lang}`)[stage], profile(lang));

/** Home with Lawn's probes at `stage`, and its two folds opened. */
async function at(page: Page, lang: string, stage: string, size = PHONE) {
  await page.setViewportSize(size);
  const view = scene(lang, "planned");
  view.zones[0].probes = staged(lang, stage);
  const got = await open(page, lang, view, {narrow: size.width === PHONE.width});
  return {...got, probes: view.zones[0].probes};
}

async function unfold(page: Page) {
  const press = (name: string) => page.locator(`.zone .${name}`).first().locator(hasElements() ? "[role=button]" : "summary").first().click();
  await press("zone-more");
  await press("probes");
}

for (const lang of LANGUAGES) {
  for (const stage of STAGES) {
    test(`soil probes at the stage "${stage}" say what they have and wait for, in ${lang}`, async ({page}) => {
      const {errors, probes} = await at(page, lang, stage);
      const more = page.locator(".zone .zone-more").first(), box = page.locator(".zone .probes").first();
      if (probes.short) await expect(more.getByText(probes.short, {exact: true})).toBeVisible();       // closed: on the front
      await unfold(page);
      const rows = box.locator("li");
      await expect(rows).toHaveCount(probes.probes.length);
      for (const [i, p] of probes.probes.entries()) {
        await expect(rows.nth(i)).toContainText(`${p.name}: ${p.says}`);
        await expect(rows.nth(i).locator(".points")).toHaveText(p.points);
        await expect(rows.nth(i).locator(".points")).toBeVisible();
      }
      await expect(box.locator(".wait")).toHaveText(probes.waits.map((w: any) => w.names.length ? `${w.names.join(", ")}: ${w.says}` : w.says));
      await expect(box.locator(".until")).toHaveText((t => t ? [t] : [])([probes.until, probes.skip_wait].filter(Boolean).join(" ")));
      const how = box.locator(".how").first();
      await expect(how).toHaveCount(probes.how ? 1 : 0);
      if (probes.how) {
        await expect(how.getByText(probes.how)).toBeHidden();
        await how.locator(hasElements() ? "[role=button]" : "summary").first().click();
        await expect(how.getByText(probes.how)).toBeVisible();
        await expect(how).toContainText(words(lang)["page.probes_how"]);
      }
      const type = box.getByRole("button", {name: words(lang)["page.probe_readings"]});
      await expect(type).toHaveCount(probes.settings ? 1 : 0);
      await expect(box).not.toContainText(/⟦|undefined|null|panel\./);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect(errors).toEqual([]);
    });
  }
}

test("the readings are typed where the button leads: the zone's settings, at the field", async ({page}) => {
  await at(page, "en", "soaking", DESKTOP);
  await unfold(page);
  await page.getByRole("button", {name: words("en")["page.probe_readings"]}).click();
  await expect(page).toHaveURL(new RegExp(`${PANEL}/settings/zones/lawn\\?show=soaked_pct$`));
  await expect(page.locator(".setting.shown")).toContainText("Probe reading when soaked");
});

test("a zone whose probes all count has nothing more on the front", async ({page}) => {
  await at(page, "en", "settled");
  await expect(page.locator(".zone .zone-more").first()).not.toContainText("Soil probes: waiting");
  await unfold(page);
  await expect(page.locator(".zone .probes .wait, .zone .probes .until")).toHaveCount(0);
});

test("the fold has the zone's name, and no more in a zone without probes", async ({page}) => {
  const view = scene("en", "planned"), [lawn] = view.zones;
  lawn.probes = null;
  await open(page, "en", view);
  const title = page.locator(".zone .zone-more").first().locator(hasElements() ? "[role=button]" : "summary").first();
  await expect(title).toHaveText(words("en")["page.zone_more"].replace("{name}", lawn.name));
});

test("a first calibration counts already: only how to skip the rest of the wait", async ({page}) => {
  await at(page, "en", "first");
  await unfold(page);
  await expect(page.locator(".zone .probes .until")).toHaveText("To skip the wait, type both readings in the zone's settings.");
});

test("probes that share a wait the others don't are named together", async ({page}) => {
  const view = scene("en", "planned"), probes = staged("en", "mixed");
  view.zones[0].probes = {...probes, waits: [{...probes.waits[0], names: ["Probe A", "Probe B"]}]};
  await open(page, "en", view);
  await unfold(page);
  await expect(page.locator(".zone .probes .wait")).toHaveText(/^Probe A, Probe B: First calibration/);
});

test("each probe that waits for something else is named", async ({page}) => {
  await at(page, "en", "mixed");
  await unfold(page);
  await expect(page.locator(".zone .probes .wait")).toHaveText([/^Probe B: First calibration/, /^Probe C: One step/]);
});

const SHOTS = process.env.PROBE_SHOTS;
for (const lang of SHOTS ? LANGUAGES : []) {
  test(`pictures in ${lang}`, async ({page}) => {
    test.skip(!hasElements());
    test.setTimeout(180_000);
    for (const [name, size] of Object.entries({phone: {...PHONE, height: 1300}, desktop: {...DESKTOP, height: 1300}})) {
      for (const stage of STAGES) {
        await at(page, lang, stage, size);
        await unfold(page);
        await page.waitForTimeout(300);
        await page.locator(".zone").first().screenshot({path: `${SHOTS}/${lang}-${name}-${stage}.png`});
      }
      await at(page, lang, "drying", size);
      await page.locator(".zone").first().screenshot({path: `${SHOTS}/${lang}-${name}-closed.png`});
    }
  });
}
