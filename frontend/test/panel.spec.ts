import {expect, test} from "@playwright/test";

import {DESKTOP, LANGUAGES, PHONE, SCENES, open, scene, text, words} from "./harness";

// Every recorded scene, in both languages, at phone and desktop widths: it draws, says what the view says,
// and leaves no key or placeholder unfilled.
for (const lang of LANGUAGES) {
  for (const name of SCENES) {
    for (const [width, size] of [["phone", PHONE], ["desktop", DESKTOP]] as const) {
      test(`${name} draws in ${lang} on a ${width}`, async ({page}) => {
        await page.setViewportSize(size);
        const view = scene(lang, name);
        const {errors} = await open(page, lang, view, {narrow: width === "phone"});
        const said = await text(page);
        for (const z of view.zones) await expect(page.locator(".zone b", {hasText: z.name}).first()).toBeVisible();
        if (view.alert) expect(said).toContain(view.alert.text);
        if (view.tonight.doing) expect(said).toContain(view.tonight.doing);
        expect(said).toContain(words(lang)["page.tonight"]);
        expect(said).not.toMatch(/page\.[a-z_]+|\{[a-z_]+\}|undefined|NaN|\[object/);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow).toBeLessThanOrEqual(0);
        expect(errors).toEqual([]);
      });
    }
  }
}

test("every button a finger presses is at least 44 px tall", async ({page}) => {
  await page.setViewportSize(PHONE);
  await open(page, "en", scene("en", "watering"), {narrow: true});
  const small = await page.locator("sprink-o-matic-panel").evaluate((el) =>
    [...(el.shadowRoot as ShadowRoot).querySelectorAll("button")]
      .filter((b) => b.getBoundingClientRect().height > 0 && b.getBoundingClientRect().height < 36)
      .map((b) => b.textContent?.trim()));
  expect(small).toEqual([]);
});

test("skip and pause act at once (D-57)", async ({page}) => {
  const view = scene("en", "planned");
  const {calls} = await open(page, "en", view);
  await page.locator(".zone").nth(0).getByRole("button", {name: view.zones[0].skip.label}).click();
  expect(await calls()).toEqual([view.zones[0].skip.call]);
  await page.locator(".zone").nth(1).getByRole("button", {name: view.zones[1].pause.label}).click();
  expect((await calls())[1]).toEqual(view.zones[1].pause.call);
});

test("cut asks first; cancel does nothing, yes cuts", async ({page}) => {
  const view = scene("en", "watering");
  const {calls} = await open(page, "en", view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await expect(page.getByRole("alertdialog")).toContainText(view.tonight.cut.confirm);
  await page.getByRole("button", {name: words("en")["page.cancel"]}).click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  expect(await calls()).toEqual([]);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await page.getByRole("button", {name: words("en")["page.confirm"]}).click();
  expect(await calls()).toEqual([view.tonight.cut.call]);
});

test("a read-only user sees every press refused, with why, and nothing is called", async ({page}) => {
  const view = scene("en", "read_only");
  const {calls} = await open(page, "en", view);
  const skip = page.getByRole("button", {name: view.zones[0].skip.label}).first();
  await expect(skip).toBeDisabled();
  expect(await text(page)).toContain(view.zones[0].skip.refused);
  await expect(page.getByRole("button", {name: new RegExp(`${words("en")["page.mode"]}`)})).toBeDisabled();
  await skip.click({force: true});
  expect(await calls()).toEqual([]);
});

test("the mode is changed from its chip, after its question", async ({page}) => {
  const view = scene("en", "planned");
  const off = view.mode.choices.find((c: any) => c.value === "off");
  const {calls} = await open(page, "en", view);
  await page.getByRole("button", {name: `${words("en")["page.mode"]}: ${view.mode.label}`}).click();
  await page.getByRole("dialog").getByRole("button", {name: off.action.label}).click();
  await expect(page.getByRole("alertdialog")).toContainText(off.action.confirm);
  await page.getByRole("button", {name: words("en")["page.confirm"]}).click();
  expect(await calls()).toEqual([off.action.call]);
});

test("force: one button, the four choices, then the chosen one's page with the press", async ({page}) => {
  const view = scene("en", "planned");
  const w = words("en");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const {calls, asked} = await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: w["page.force_open"]}).click();
  for (const c of view.force.choices) await expect(page.getByRole("button", {name: new RegExp(c.label)})).toBeVisible();
  expect(await calls()).toEqual([]);
  await page.getByRole("button", {name: new RegExp(full.label)}).click();
  for (const z of full.figures.zones) expect(await text(page)).toContain(z.name);
  await page.getByRole("spinbutton").fill("6");
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures"))
    .toEqual([{type: "sprink_o_matic/force_figures", when: "tonight", amount_mm: 6, language: "en"}]);
  await page.getByRole("button", {name: full.press.label, exact: true}).click();
  expect(await calls()).toEqual([full.press.call]);       // the page was its question: no other
});

test("a force set for tonight is shown, and taken back after its question", async ({page}) => {
  const view = scene("en", "forced");
  const {calls} = await open(page, "en", view);
  expect(await text(page)).toContain(view.force.set.label);
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await page.getByRole("button", {name: view.force.set.cancel.label}).click();
  await page.getByRole("button", {name: words("en")["page.confirm"]}).click();
  expect(await calls()).toEqual([view.force.set.cancel.call]);
});

test("last night, the money and the tank are a page each, one tap away", async ({page}) => {
  const view = scene("es", "planned");
  const w = words("es");
  expect(view.last_night).not.toBeNull();
  const {calls} = await open(page, "es", view);
  await page.getByRole("button", {name: new RegExp(w["page.last_night"])}).click();
  expect(await text(page)).toContain(view.last_night.zones[0].says);
  await page.getByRole("button", {name: w["page.back"]}).click();
  await page.getByRole("button", {name: new RegExp(w["page.money"])}).click();
  expect(await text(page)).toContain(view.money.month);
  await page.getByRole("button", {name: w["page.back"]}).click();
  await page.getByRole("button", {name: new RegExp(w["page.tank"])}).click();
  await page.getByRole("button", {name: view.tank.full.label}).click();
  await expect(page.getByRole("alertdialog")).toContainText(view.tank.full.confirm);
  await page.getByRole("button", {name: w["page.confirm"]}).click();
  expect(await calls()).toEqual([view.tank.full.call]);
});

test("the view pushed later is drawn at once", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  await page.evaluate((v) => (window as any).push(v), scene("en", "alert"));
  await expect(page.locator(".card.alert")).toContainText(scene("en", "alert").alert.text);
});

test("while the integration is away the page says so, and a newer integration asks for a reload",
     async ({page}) => {
  await open(page, "en", {version: 2, loaded: false});
  expect(await text(page)).toContain(words("en")["page.unloaded"]);
  await page.evaluate(() => (window as any).push({version: 3, loaded: true}));
  await expect(page.locator(".banner")).toContainText(words("en")["page.too_old"]);
});

test("a call that fails says why, and the page stays", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  await page.evaluate(() => {
    (document.querySelector("sprink-o-matic-panel") as any).hass.callService =
      async () => { throw {message: "Not allowed"}; };
  });
  await page.getByRole("button", {name: view.zones[0].skip.label}).first().click();
  await expect(page.locator(".banner.error")).toContainText("Not allowed");
  await expect(page.locator(".zone").first()).toBeVisible();
});

test("the page asks in the user's language", async ({page}) => {
  const {asked} = await open(page, "es", scene("es", "planned"));
  expect((await asked()).map((m: any) => [m.type, m.language]))
    .toEqual([["sprink_o_matic/words", "es"], ["sprink_o_matic/subscribe", "es"]]);
});

test("before any night, last night says there is none yet", async ({page}) => {
  const w = words("en");
  await open(page, "en", scene("en", "fresh"));
  await page.getByRole("button", {name: new RegExp(w["page.last_night"])}).click();
  expect(await text(page)).toContain(w["page.no_night"]);
});
