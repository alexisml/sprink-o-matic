import {expect, test, type Locator} from "@playwright/test";

import {day, decimal, number, say, when} from "../src/format";
import {DESKTOP, LANGUAGES, LOST, PANEL, PHONE, SCENES, alerts, asks, choose, connection, dialog, fixture, link, links, open, opener, profile, scene, tab, tabs, text, words} from "./harness";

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
        for (const s of [view.banner.title, ...view.banner.says]) expect(said).toContain(s);
        if (view.alert) expect(view.banner.says).toContain(view.alert.text);
        expect(said).toContain(words(lang)["page.tonight"]);
        expect(said).not.toMatch(/[⟦⟧]|page\.[a-z_]+|\{[a-z_]+\}|undefined|\bnull\b|NaN|\[object/);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow).toBeLessThanOrEqual(0);
        expect(errors).toEqual([]);
      });
    }
  }
}

test("every button and summary a finger presses is at least 44 px tall", async ({page}) => {
  await page.setViewportSize(PHONE);
  await open(page, "en", scene("en", "watering"), {narrow: true});
  const small = await page.locator("sprink-o-matic-panel").evaluate((el) =>
    [...(function* all(root: ShadowRoot): Generator<Element> {
      for (const e of root.querySelectorAll("*")) {
        if (e.matches("button, summary, [role=button], [role=tab]")) yield e;
        if (e.shadowRoot) yield* all(e.shadowRoot);
      }
    })(el.shadowRoot as ShadowRoot)]
      .filter((b) => b.getBoundingClientRect().height > 0 && b.getBoundingClientRect().height < 44)
      .map((b) => b.outerHTML));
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

test("cut asks first; going back does nothing, its own name cuts", async ({page}) => {
  const view = scene("en", "watering"), {cut} = view.tonight;
  const {calls} = await open(page, "en", view);
  await page.getByRole("button", {name: cut.label}).click();
  await expect(dialog(page)).toHaveAccessibleName(cut.ask);
  await expect(asks(page)).toContainText(cut.confirm);
  await expect(asks(page).getByRole("button", {name: words("en")["page.cancel"], exact: true})).toHaveCount(0);   // of the watering?
  await asks(page).getByRole("button", {name: cut.no, exact: true}).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(await calls()).toEqual([]);
  await page.getByRole("button", {name: cut.label}).click();
  await asks(page).getByRole("button", {name: cut.label}).click();
  expect(await calls()).toEqual([cut.call]);
});

test("a read-only user sees every press refused, with why, and nothing is called", async ({page}) => {
  const view = scene("en", "read_only");
  const {calls} = await open(page, "en", view);
  const skip = page.getByRole("button", {name: view.zones[0].skip.label}).first();
  await expect(skip).toBeDisabled();
  expect(await text(page)).toContain(view.zones[0].skip.refused);
  await skip.click({force: true});
  expect(await calls()).toEqual([]);
});

test("the mode is in the settings alone; Off and Dry run are the banner's (D-71, D-73)", async ({page}) => {
  for (const [lang, name] of [["en", "user"], ["en", "read_only"], ["en", "off"], ["en", "dry_run"], ["es", "planned"]] as const) {
    const view = scene(lang, name);
    await open(page, lang, view);
    await expect(page.locator(".banner.off")).toContainText(view.banner.title);
    for (const at of ["home", "last_night", "costs", "tank"]) {
      if (at !== "home") await tab(page, at, lang).click();
      await expect(page.locator(".choice.mode")).toHaveCount(0);
      expect(await text(page)).not.toContain(view.mode.says);
    }
  }
});

test("the mode is changed first of all in the settings: what each does, then Save, then its question", async ({page}) => {
  const view = scene("en", "planned"), w = words("en");
  const {value, says, choices} = view.mode, off = choices.find((c: any) => c.value === "off");
  const {calls} = await open(page, "en", view);
  await tab(page, "settings").click();
  const mode = page.locator(".choice.mode");
  await expect(page.locator("main ha-card").first()).toContainText(w["page.mode"]);
  await expect(mode).toContainText(says);
  await expect(mode.getByRole("radio", {name: new RegExp(`^${off.action.label}`)})).toBeHidden();
  await opener(page, "mode").click();
  await expect(mode.getByRole("radio")).toHaveCount(choices.length);
  for (const c of choices) {
    await expect(mode.getByRole("radio", {name: `${c.action.label} ${c.says}`}).or(mode.getByRole("radio", {name: `${c.action.label}${c.says}`})))
      .toBeChecked({checked: c.value === value});
  }
  const save = mode.getByRole("button", {name: w["page.settings_save"], exact: true});
  await expect(save).toBeDisabled();                                        // nothing else is marked yet
  await mode.getByRole("radio", {name: new RegExp(`^${off.action.label}`)}).click();
  expect(await calls()).toEqual([]);
  await save.click();
  await expect(dialog(page)).toHaveAccessibleName(off.action.ask);
  await expect(asks(page)).toContainText(off.action.confirm);
  expect(await calls()).toEqual([]);
  await asks(page).getByRole("button", {name: w["page.change"]}).click();
  expect(await calls()).toEqual([off.action.call]);
  await expect(mode.getByRole("radio").first()).toBeHidden();
});

for (const lang of LANGUAGES) {
  test(`budget care says what each does, beside tonight's limit, and changes only on Save, in ${lang}`, async ({page}) => {
    const view = scene(lang, "short_night"), w = words(lang), {care} = view.money;
    const other = care.choices.find((c: any) => c.value === "strict");
    const {calls} = await open(page, lang, view, {path: "/costs"});
    const card = page.locator(".choice.care");
    await expect(card).toContainText(care.label);
    await expect(card).toContainText(care.says);
    await expect(card.locator(".limit li")).not.toHaveCount(0);
    await opener(page, "care", lang).click();
    for (const c of care.choices) await expect(card).toContainText(c.says);
    await expect(card.getByText(care.note)).toHaveCount(1);                 // what they all only do, said once
    await card.getByRole("radio", {name: new RegExp(`^${other.action.label}`)}).click();
    await card.getByRole("button", {name: w["page.cancel"], exact: true}).click();
    await expect(card.getByRole("radio").first()).toBeHidden();
    await opener(page, "care", lang).click();                               // opened again: what is in use is marked
    await expect(card.getByRole("radio", {name: new RegExp(`^${care.label}`)})).toBeChecked();
    expect(await calls()).toEqual([]);
    await opener(page, "care", lang).click();
    await choose(page, "care", other.action.label, lang);                   // explained, so Save is enough (D-71)
    await expect.poll(calls).toEqual([other.action.call]);
    await expect(asks(page)).toHaveCount(0);
    await expect(card.getByRole("radio").first()).toBeHidden();
    const yolo = care.choices.find((c: any) => c.value === "yolo");         // but for the one with no limit
    await choose(page, "care", yolo.action.label, lang);
    await expect(dialog(page)).toHaveAccessibleName(yolo.action.ask);
    expect(await calls()).toHaveLength(1);
    await asks(page).getByRole("button", {name: w["page.change"]}).click();
    expect(await calls()).toEqual([other.action.call, yolo.action.call]);
  });
}

test("a user who may not change the budget care reads it, with why", async ({page}) => {
  const view = scene("en", "read_only");
  await open(page, "en", view, {path: "/costs"});
  await expect(page.locator(".choice.care .refused")).toHaveText(view.money.care.choices[0].action.refused);
  await expect(opener(page, "care")).toHaveCount(0);
});

test("Home's force card says what forcing does and gives now, and tonight", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  const card = page.locator(".force");
  await expect(card).toContainText(words("en")["page.force_hint"]);
  for (const c of view.force.choices.filter((x: any) => x.kind === "force")) {
    await expect(card.locator("li", {hasText: c.label})).toContainText(c.press.refused ?? c.figures.cost);
  }
  await expect(card.getByRole("button")).toHaveCount(1);
});

test("the force pages keep in view what the choice depends on", async ({page}) => {
  const view = scene("en", "planned"), choice = view.force.choices.find((c: any) => !c.press.refused);
  for (const path of ["/force", `/force/${choice.key}`]) {
    await open(page, "en", view, {path});
    await expect(page.locator(".in-mode")).toContainText(view.force.mode);
    const now = page.locator(".now");
    for (const z of view.zones) await expect(now.locator("li", {hasText: z.name})).toContainText(z.tonight?.says ?? "Deficit");
    await expect(now).toContainText("Deficit ");
    await expect(now.locator(".limit li")).not.toHaveCount(0);
    await expect(now.locator(".tank")).toBeVisible();
  }
});

for (const lang of LANGUAGES) {
  test(`a zone's deficit is on the force pages once, in ${lang}`, async ({page}) => {
    const view = scene(lang, "rained"), [short, over] = view.zones;
    const line = (z: any) => page.locator(".now li", {hasText: z.name});
    await open(page, lang, view, {path: "/force"});
    for (const z of [short, over]) await expect(line(z)).toHaveText(`${z.name}: ${z.tonight.says}`);        // it has it
    short.tonight.says_deficit = false;
    over.tonight = null;
    await open(page, lang, view, {path: "/force"});
    await expect(line(short)).toHaveText(`${short.name}: ${short.tonight.says} · ${short.deficit}`);
    await expect(line(over)).toHaveText(`${over.name} · ${over.deficit}`);
  });
}

test("force: one button, the four choices, then the chosen one's page with the press", async ({page}) => {
  const view = scene("en", "planned");
  const w = words("en");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const {calls, asked} = await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: w["page.force_open"]}).click();
  await expect(links(page)).toHaveText(view.force.choices.map((c: any) => c.label));
  expect(await calls()).toEqual([]);
  await link(page, full.label).click();
  for (const z of full.figures.zones) expect(await text(page)).toContain(z.name);
  await expect(page.locator(".figure").first().locator("span")).toHaveCount(1);                 // all it is to get: no more to say
  const go = page.getByRole("button", {name: full.press.label, exact: true});
  await page.locator(".amount").getByRole("textbox").fill("6");
  await expect(go).toBeDisabled();                        // no figures for 6 mm yet: nothing to press
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures"))
    .toEqual([{type: "sprink_o_matic/force_figures", when: "tonight", amount_mm: 6, language: "en"}]);
  await expect(go).toBeEnabled();
  await go.click();
  expect(await calls()).toEqual([{...full.press.call, data: {...full.press.call.data, amount_mm: 6}}]);
});

test("opened at ?page=force (a budget-gone notice's button), the panel shows the force choices", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view, {path: "?page=force"});
  await expect(links(page)).toHaveText(view.force.choices.map((c: any) => c.label));
});

test("a force set for tonight is shown, and cancelled after its question", async ({page}) => {
  const view = scene("en", "forced"), {cancel, label} = view.force.set;
  const {calls} = await open(page, "en", view);
  expect(await text(page)).toContain(label);
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await page.locator(".set").getByRole("button", {name: cancel.label}).click();
  await expect(dialog(page)).toHaveAccessibleName(cancel.ask);
  await expect(asks(page).getByRole("button", {name: cancel.no, exact: true})).toBeVisible();
  await expect(asks(page).getByRole("button", {name: words("en")["page.cancel"], exact: true})).toHaveCount(0);
  await asks(page).getByRole("button", {name: cancel.label}).click();
  expect(await calls()).toEqual([cancel.call]);
});

test("the mode can be changed while the settings can't be read", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings", answers: {get: [{code: "x", message: "No"}]}});
  await expect(alerts(page, "error")).toContainText("No");
  await opener(page, "mode").click();
  await expect(page.locator(".choice.mode").getByRole("radio").first()).toBeEnabled();
});

test("last night, the costs and the tank are a tab each", async ({page}) => {
  const view = scene("es", "planned");
  const w = words("es");
  expect(view.last_night).not.toBeNull();
  const {calls} = await open(page, "es", view);
  await tab(page, "last_night", "es").click();
  expect(await text(page)).toContain(view.last_night.zones[0].says);
  await tab(page, "costs", "es").click();
  expect(await text(page)).toContain(view.water.month);
  await expect(page.locator(".need")).toHaveText(view.water.need!);        // what the budget covers, by design
  await expect(page.locator(".need-hint")).toHaveText(view.water.need_hint!);        // and what cuts it (D-64)
  await tab(page, "tank", "es").click();
  await page.getByRole("button", {name: view.tank.full.label}).click();
  await expect(asks(page)).toContainText(view.tank.full.confirm);
  await asks(page).getByRole("button", {name: view.tank.full.label}).click();
  expect(await calls()).toEqual([view.tank.full.call]);
});

test("the view pushed later is drawn at once", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  await page.evaluate((v) => (window as any).push(v), scene("en", "alert"));
  await expect(page.locator(".banner.bad")).toContainText(scene("en", "alert").alert.text);
});

test("while the integration is away the page says so, and a newer integration asks for a reload",
     async ({page}) => {
  const version = scene("en", "planned").version;              // the backend's, as recorded
  await open(page, "en", {version, loaded: false});
  expect(await text(page)).toContain(words("en")["page.unloaded"]);
  await page.evaluate((newer) => (window as any).push({version: newer, loaded: true}), version + 1);
  await expect(alerts(page)).toContainText(words("en")["page.too_old"]);
});

test("a call that fails says why, and the page stays", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  await page.evaluate(() => {
    (document.querySelector("sprink-o-matic-panel") as any).hass.callService =
      async () => { throw {message: "Not allowed"}; };
  });
  await page.getByRole("button", {name: view.zones[0].skip.label}).first().click();
  await expect(alerts(page, "error")).toContainText("Not allowed");
  await expect(page.locator(".zone").first()).toBeVisible();
});

for (const lang of LANGUAGES) {
  test(`${lang}: a press whose answer never came doesn't say it failed, and what is shown after the return is how it is`, async ({page}) => {
    const view = scene(lang, "planned"), w = words(lang), {call, label} = view.zones[0].skip;
    await open(page, lang, view, {answers: {[call.service]: [LOST]}});
    await page.getByRole("button", {name: label}).first().click();
    await expect(page.locator("main .failed")).toHaveText(new RegExp(`^${w["page.lost_answer"]} ${w["page.lost_done"]}`));
    await expect(page.locator("main .failed")).toHaveAttribute("data-level", "warning");
    await connection(page, "disconnected");
    await expect(page.locator("main .failed")).toBeVisible();
    await connection(page, "ready");
    await expect(page.locator("main .failed")).toHaveCount(0);
  });
}

for (const key of ["force_now", "force_full_tonight"]) {
  test(`${key} with no answer isn't said to have failed, and can't be pressed until the connection is back`, async ({page}) => {
    const view = scene("en", "planned"), w = words("en"), {press} = view.force.choices.find((c: any) => c.key === key);
    const {calls} = await open(page, "en", view, {path: `/force/${key}`, answers: {[press.call.service]: [LOST]}});
    const button = page.locator("main").getByRole("button", {name: press.label, exact: true});
    await button.click();
    await expect(page.locator("main .failed")).toHaveText(new RegExp(`^${w["page.lost_answer"]} ${w["page.lost_done"]}`));
    await expect(page.locator("main .failed")).toHaveAttribute("data-level", "warning");
    await connection(page, "disconnected");
    await expect(button).toBeDisabled();
    await connection(page, "ready");
    await expect(button).toBeEnabled();
    await expect(page.locator("main .failed")).toHaveCount(0);
    expect(await calls()).toEqual([press.call]);                                       // never sent again by itself
  });
}

test("a warning's own press with no answer says the same", async ({page}) => {
  const view = scene("en", "planned"), w = words("en");
  view.warnings = [{key: "tank_ignored", says: "The sensor is ignored.", error: false, stays: false}];
  await open(page, "en", view, {answers: {dismiss: [LOST]}});
  await page.getByRole("button", {name: w["page.dismiss"], exact: true}).click();
  await expect(page.locator("main .failed")).toContainText(`${w["page.lost_answer"]} ${w["page.lost_done"]}`);
});

test("the connection lost as the panel starts is said so, and its return starts it again", async ({page}) => {
  const w = words("en"), {asked} = await open(page, "en", scene("en", "planned"), {answers: {subscribe: [LOST, {}]}});
  await expect(page.locator("main .failed")).toContainText(w["page.lost_answer"]);
  await expect(page.locator("main .failed")).not.toContainText(w["page.lost_done"]);              // nothing was pressed
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(page.locator(".zone").first()).toBeVisible();
  await expect(alerts(page)).toHaveCount(0);
  expect((await asked()).filter((m: any) => m.type === "sprink_o_matic/subscribe")).toHaveLength(2);
});

test("a start that fails says why; one lost again leaves the word that the connection is", async ({page}) => {
  const w = words("en");
  await open(page, "en", scene("en", "planned"), {answers: {subscribe: [{code: "x", message: "Boom"}, LOST, {}]}});
  await expect(page.locator("main .failed")).toContainText(say(w, "page.failed", {error: "Boom"}, profile("en")));
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(page.locator("main .failed")).toContainText(w["page.lost_answer"]);
  await expect(page.locator(".lost")).toContainText(w["page.lost"]);
  await connection(page, "ready");
  await expect(page.locator(".zone").first()).toBeVisible();
  await expect(page.locator(".lost")).toHaveCount(0);
});

test("back again, it is still away until its view can be read: nothing is asked of an integration not yet there", async ({page}) => {
  const {asked} = await open(page, "en", scene("en", "planned"),
                             {path: "/settings/tank", answers: {subscribe: [{}, {code: "not_loaded", message: "No", wait: 200}, {}]}});
  await expect(page.locator("sprink-o-matic-settings .setting").first()).toBeVisible();
  const reads = async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/settings/get").length;
  const before = await reads();
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(page.locator(".lost")).toBeVisible();
  await page.waitForTimeout(400);                                                        // answered: it isn't loaded
  await expect(page.locator("main .failed")).toHaveCount(0);                             // which is no failure
  await expect(page.locator(".lost")).toHaveCount(0);
  await page.waitForTimeout(100);
  expect(await reads()).toBe(before);
});

test("the page asks in the user's language", async ({page}) => {
  const {asked} = await open(page, "es", scene("es", "planned"));
  expect((await asked()).map((m: any) => [m.type, m.language]))
    .toEqual([["sprink_o_matic/words", "es"], ["sprink_o_matic/subscribe", "es"]]);
});

test("before any night, last night says there is none yet", async ({page}) => {
  const w = words("en");
  await open(page, "en", scene("en", "fresh"));
  await tab(page, "last_night").click();
  expect(await text(page)).toContain(w["page.no_night"]);
});

test("an amount the choice doesn't take leaves nothing to press; emptying it gives the press back",
     async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const {asked} = await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await link(page, full.label).click();
  const go = page.getByRole("button", {name: full.press.label, exact: true});
  await page.locator(".amount").getByRole("textbox").fill(String(full.amount.max + 1));
  await expect(go).toBeDisabled();
  await page.locator(".amount").getByRole("textbox").fill("");
  await expect(go).toBeEnabled();
  expect((await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures")).toEqual([]);
});

test("a zone whose water something cuts says what, under its figure", async ({page}) => {
  const view = scene("en", "planned"), says = words("en")["held.tank"];
  const now = view.force.choices.find((c: any) => c.key === "force_now");
  Object.assign(now.figures.zones[0], {litres: 0, says});
  await open(page, "en", view, {path: "/force/force_now"});
  await expect(page.locator(".figure").first()).toContainText(says);
});

test("figures that come back after leaving the page are dropped", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const other = view.force.choices.find((c: any) => c.key !== full.key && !c.press.refused);
  const {calls} = await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await link(page, full.label).click();
  await page.locator(".amount").getByRole("textbox").fill("6");
  await page.getByRole("button", {name: words("en")["page.back"]}).click();   // before the 600 ms are up
  await link(page, other.label).click();
  await page.waitForTimeout(900);
  await page.getByRole("button", {name: other.press.label, exact: true}).click();
  expect(await calls()).toEqual([other.press.call]);
});

for (const lang of LANGUAGES) {
  test(`the costs say the water beside the money: the month's, each zone's and last night's, in ${lang}`, async ({page}) => {
    const view = scene(lang, "outside"), w = words(lang), {water} = view, n = (x: number) => number(x, profile(lang));
    const about = (x: number) => w["page.about"].replace("{figure}", n(x));
    water.outside_estimated = true;
    water.outside_l = 1234;                                                  // one number format on the card
    Object.assign(water.last_night, {litres: 2345, dry_run: false, estimated: true});
    water.zones[0].estimated = false;                                        // one by the meter, one by its flow
    water.zones[1].estimated = water.estimated = true;                       // so the total is one in part
    await open(page, lang, view, {path: "/costs"});
    await expect(page.locator("h2.page")).toHaveText(`${w["page.costs"]} · ${water.month}`);
    await expect(page.locator(".money")).toContainText(view.money.spent);
    const card = page.locator(".water");
    await expect(card.locator(".lead")).toHaveText(w["page.water_month"].replace("{litres}", about(water.litres)));
    await expect(card.locator("li")).toHaveText(water.zones.map((z: any) =>
      `${z.name}: ${z.estimated && z.litres ? about(z.litres) : n(z.litres)} L`));
    await expect(card.locator(".last")).toContainText(`${about(water.last_night.litres)} L`);
    await expect(card.locator(".outside")).toHaveText(w["page.water_outside"].replace("{litres}", about(1234)));
    await expect(card).toContainText(w["page.water_from"]);
  });

  test(`free water: its litres, why there is no cost, and no money on the page, in ${lang}`, async ({page}) => {
    const view = scene(lang, "free"), w = words(lang);
    expect(view.money).toBeNull();
    await open(page, lang, view);
    await tab(page, "costs", lang).click();
    await expect(page.locator(".water .lead")).not.toHaveText(/^0 /);
    await expect(page.locator(".water")).toContainText(w["page.water_free"]);
    await expect(page.locator(".money, .choice.care, .spread")).toHaveCount(0);
    expect(await text(page)).not.toContain("$");
  });
}

test("a dry run's litres are never taken for the month's", async ({page}) => {
  const view = scene("en", "planned"), w = words("en");
  view.water = {...view.water, litres: 0, estimated: false, on_paper: true, outside_l: 0,
                zones: view.water.zones.map((z: any) => ({...z, litres: 0, estimated: false})),
                last_night: {night: "2026-01-11", litres: 1234, dry_run: true, estimated: false}};
  await open(page, "en", view, {path: "/costs"});
  const card = page.locator(".water");
  await expect(card.locator(".lead")).toHaveText(w["page.water_none"]);
  await expect(card.locator("li")).toHaveCount(0);
  await expect(card.locator(".last")).toHaveText(/^Last night \(.+\), a dry run: 1,234 L on paper$/);
  await expect(card).toContainText(w["page.water_paper"]);
  await expect(card).not.toContainText(w["page.water_from"]);                 // nothing on it is estimated
});

test("before the first night the costs have a sentence, not an empty space", async ({page}) => {
  await open(page, "en", scene("en", "fresh"), {path: "/costs"});
  await expect(page.locator(".water .lead")).toHaveText(words("en")["page.water_none"]);
  await expect(page.locator(".water .last")).toHaveCount(0);
});

for (const lang of LANGUAGES) {
  test(`each zone's litres have their own mark, on Home and on a Force page, in ${lang}`, async ({page}) => {
    const view = scene(lang, "planned"), w = words(lang), n = (x: number) => number(x, profile(lang));
    const about = (x: number) => w["page.about"].replace("{figure}", n(x));
    const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
    view.zones.forEach((z: any, i: number) => {
      Object.assign(z.flow, {estimated: i === 0});                           // the flow's own mark is not the litres'
      Object.assign(z.tonight, {why: "water", minutes: 60, litres: 1500 + i, estimated: i === 1});
    });
    full.figures.zones.forEach((z: any, i: number) => Object.assign(z, {litres: 1700 + i, estimated: i === 1}));
    Object.assign(full.figures, {litres: 3401, estimated: true});
    await open(page, lang, view, {figures: full});
    const rows = page.locator(".tonight .row", {hasText: / min · /});
    await expect(rows).toContainText([`${n(1500)} L`, `${about(1501)} L`]);
    await expect(rows.first()).not.toContainText(about(1500));
    await page.getByRole("button", {name: w["page.force_open"]}).click();
    await link(page, full.label).click();
    await expect(page.locator(".figure")).toContainText([`${n(1700)} L`, `${about(1701)} L`]);
    await expect(page.locator(".figure").first()).not.toContainText(about(1700));
    await expect(page.locator(".lead", {hasText: / min/})).toContainText(about(3401));
  });
}

for (const lang of LANGUAGES) {
  for (const by of [["house"], ["flow"], ["house", "flow"]]) {
    test(`the costs say once why they are an estimate, right under the amount: ${by.join(" and ")}, in ${lang}`, async ({page}) => {
      await page.setViewportSize({width: 320, height: 800});
      const view = scene(lang, "planned"), w = words(lang), budget = w["page.money_by_budget"];
      view.money.estimated_by = by;
      await open(page, lang, view, {path: "/costs", narrow: true});
      const why = page.locator(".money .by");
      await expect(why).toHaveText(w[`page.money_by_${by.join("_")}`].replace("{budget}", budget));
      await expect(page.locator(".money .lead + .by")).toHaveCount(1);
      expect(await why.evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true);
      const link = why.getByRole("link", {name: budget, exact: true});
      await expect(link).toHaveCount(by.includes("house") ? 1 : 0);
      if (!by.includes("house")) return;
      await link.click();
      await expect(page).toHaveURL(/\/settings\/budget\?show=budget_expected_house_m3$/);
    });
  }
}

test("who isn't an administrator reads the budget's name with no link to it", async ({page}) => {
  const view = scene("es", "user"), w = words("es");
  expect(view.admin).toBeFalsy();
  view.money.estimated_by = ["house"];
  await open(page, "es", view, {path: "/costs"});
  await expect(page.locator(".money .by")).toHaveText(w["page.money_by_house"].replace("{budget}", w["page.money_by_budget"]));
  await expect(page.locator(".money .by a")).toHaveCount(0);
});

for (const lang of LANGUAGES) {
  test(`${lang}: the 12 months have their own mark, and say why when this month has none`, async ({page}) => {
    const view = scene(lang, "planned"), w = words(lang);
    const {spent, extra} = Object.assign(view.money, {estimated_by: [], estimated_12: true, extra: "$ 20", spent_12: "$ 900", extra_12: "$ 30"});
    await open(page, lang, view, {path: "/costs"});
    const about = (figure: string) => say(w, "page.about", {figure}, profile(lang)), money = page.locator(".money");
    await expect(money.locator(".lead")).toContainText(spent);
    await expect(money).not.toContainText(about(spent));
    await expect(money).toContainText(say(w, "page.money_year", {spent: about("$ 900"), year: view.money.year}, profile(lang)));
    await expect(money).toContainText(say(w, "page.money_extra", {extra, extra_12: about("$ 30")}, profile(lang)));
    await expect(money.locator(".by")).toHaveText(w["page.money_by_before"]);
    const both = scene(lang, "planned");                                                  // one reason is enough
    Object.assign(both.money, {estimated_by: ["flow"], estimated_12: true, spent_12: "$ 900"});
    await open(page, lang, both, {path: "/costs"});
    await expect(money.locator(".by")).toHaveText(w["page.money_by_flow"]);
  });
}

test("no reason for an estimate where nothing is one", async ({page}) => {
  const view = scene("en", "planned");
  Object.assign(view.money, {estimated_by: [], estimated_12: false});
  await open(page, "en", view, {path: "/costs"});
  await expect(page.locator(".money .lead")).toBeVisible();
  await expect(page.locator(".money .by")).toHaveCount(0);
  const none = scene("en", "planned");                                       // an estimate of nothing has no mark either
  Object.assign(none.money, {estimated_by: ["house"], estimated_12: true, spent: "$ 0", left: null, spent_12: "$ 0", extra: "$ 0", extra_12: "$ 0"});
  await open(page, "en", none, {path: "/costs"});
  await expect(page.locator(".money .lead")).toBeVisible();
  await expect(page.locator(".money .by")).toHaveCount(0);
});

test("with no money cap (care No limit) the money says what was spent, and no cap", async ({page}) => {
  const view = scene("en", "paused");
  expect(view.money.cap).toBeNull();
  await open(page, "en", view);
  await tab(page, "costs").click();
  const said = await text(page);
  expect(said).toContain(view.money.spent);
  expect(said).not.toMatch(/\bnull\b|undefined/);
});

test("a press that asks with no question of its own still asks", async ({page}) => {
  const view = scene("en", "watering");
  view.tonight.cut = {...view.tonight.cut, ask: null, confirm: null};
  const {calls} = await open(page, "en", view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await expect(dialog(page)).toHaveAccessibleName(view.tonight.cut.label);
  expect(await calls()).toEqual([]);
});

test("a question takes the focus, Escape closes it, and the focus goes back", async ({page}) => {
  const view = scene("en", "watering");
  const {calls} = await open(page, "en", view);
  const cut = page.locator(".tonight").getByRole("button", {name: view.tonight.cut.label});
  await cut.focus();
  await page.keyboard.press("Enter");
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page).locator(":focus")).toHaveCount(1);
  for (let i = 0; i < 5; i++) await page.keyboard.press("Tab");              // round the dialog, never to the page behind
  await expect(cut).not.toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  await expect(cut).toBeFocused();
  expect(await calls()).toEqual([]);
});

test("after Home Assistant comes back the page subscribes again, and says when it is away", async ({page}) => {
  const {asked} = await open(page, "en", scene("en", "planned"));
  await page.evaluate(() => (window as any).fire("disconnected"));
  await expect(page.locator(".lost")).toContainText(words("en")["page.lost"]);
  for (const b of await page.locator("main").getByRole("button", {name: /^(Skip tonight|Pause)$/}).all()) await expect(b).toBeDisabled();
  await page.evaluate(() => (window as any).fire("ready"));
  await expect(page.locator(".lost")).toHaveCount(0);
  await expect.poll(async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/subscribe").length)
    .toBe(2);
  expect(await page.evaluate(() => (window as any).unsubscribed)).toBe(1);
});

test("while the connection is lost, nothing that Home Assistant must take can be pressed", async ({page}) => {
  const view = scene("en", "short_night"), w = words("en"), lang = "en";
  view.warnings = [{key: "tank_ignored", says: "The sensor is ignored.", error: false, stays: false}];
  const lost = (is: boolean) => page.evaluate((e) => (window as any).fire(e), is ? "disconnected" : "ready");
  const button = (name: string) => page.locator("main").getByRole("button", {name, exact: true});
  const only = async (buttons: Locator[]) => {
    for (const is of [false, true, false]) {
      await lost(is);
      for (const b of buttons) await expect(b).toBeEnabled({enabled: !is});
    }
  };
  await open(page, lang, view);
  await only([button(w["page.dismiss"])]);
  await open(page, lang, view, {path: "/dismissed"});
  await only([button(w["page.restore"]).first()]);
  await open(page, lang, view, {path: "/debug"});
  await page.evaluate(() => { (window as any).ledgerTotal = 55; });
  await button(w["page.debug_refresh"]).click();
  await page.getByRole("tab", {name: w["page.debug_runs"], exact: true}).click();
  await only([button(w["page.debug_refresh"]), button(w["page.debug_more"])]);
  await open(page, lang, view, {path: "/costs"});
  await opener(page, "care").click();
  await page.locator(".choice.care").getByRole("radio", {name: /^Conservative/}).click();
  await only([button(w["page.settings_save"])]);
  await open(page, lang, view, {path: "/settings/zones/verge"});
  await only(["settings_save", "settings_zone_up", "settings_zone_remove"].map((k) => button(w[`page.${k}`])));
  await open(page, lang, view, {path: "/settings/tank"});
  await page.locator('.setting[data-key="tank_reserve_l"]').getByRole("textbox").fill("12");
  await only([button(w["page.settings_save"]), button(w["page.settings_preview"])]);
  await lost(true);
  await button(w["page.settings_discard"]).click();                          // the panel's own: it asks nobody
  await expect(page.locator(".save.pending")).toHaveCount(0);
});

for (const lang of LANGUAGES) {
  test(`a tank whose level was never known says so, and shows no 0 and no bar, in ${lang}`, async ({page}) => {
    const view = scene(lang, "planned"), w = words(lang);
    Object.assign(view.tank, {level_l: null, available_l: 0, fraction: 0});
    const unknown = w["page.tank_unknown"].split("{")[0];
    view.cards = ["tank"];
    await open(page, lang, view);
    await expect(page.locator(".kpi.tank")).toContainText(w["page.figure_no_level"]);
    await expect(page.locator(".kpi.tank .value")).toHaveText("—");
    for (const path of ["/tank", "/force"]) {
      await open(page, lang, view, {path});
      await expect(page.locator("main")).toContainText(unknown);
      await expect(page.locator("main")).not.toContainText(/(^|[^\d.,])0 (of|de) [\d.,]+ L/);
    }
    await open(page, lang, view, {path: "/tank"});
    await expect(page.locator("main")).toContainText(w["page.tank_unknown_means"]);
    await expect(page.locator("main .bar")).toHaveCount(0);
  });
}

test("a zone's own line says when its watering is a dry run", async ({page}) => {
  for (const [name, says] of [["dry_run", "Watering until 00:24 (dry run)"], ["watering", "Watering until 00:24"]]) {
    await open(page, "en", scene("en", name));
    await expect(page.locator(".zone").first().locator(".state")).toHaveText(says);
  }
});

test("loading the page's script twice defines it once", async ({page}) => {
  const {errors} = await open(page, "en", scene("en", "planned"));
  await page.addScriptTag({url: "http://panel.test/panel.js?v=2", type: "module"});
  await page.waitForTimeout(200);
  expect(errors).toEqual([]);
});


test("text the amount field can't read leaves nothing to press", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await link(page, full.label).click();
  await page.locator(".amount").getByRole("textbox").pressSequentially("6e");
  await expect(page.getByRole("button", {name: full.press.label, exact: true})).toBeDisabled();
});

test("figures of an amount typed over, or of a choice left, are dropped when they come", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const other = view.force.choices.find((c: any) => c.key !== full.key && !c.press.refused);
  const of = (mm: number, wait: number) => ({...full, amount: {...full.amount, mm}, wait});
  const {asked} = await open(page, "en", view, {path: `/force/${full.key}`, answers: {force_figures: [of(6, 1500), of(7, 0), of(8, 500)]}});
  const amount = page.locator(".amount").getByRole("textbox"), press = page.getByRole("button", {name: full.press.label, exact: true});
  const sent = async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures").map((m: any) => m.amount_mm);
  for (const [mm, all] of [["6", [6]], ["7", [6, 7]]] as const) {
    await amount.fill(mm);
    await expect.poll(sent).toEqual(all);
  }
  await expect(press).toBeEnabled();
  await page.waitForTimeout(1600);                                                    // that of the 6 has come
  await expect(press).toBeEnabled();
  await amount.fill("8");
  await expect.poll(sent).toEqual([6, 7, 8]);
  await page.evaluate((to) => (window as any).navigate(to), `/sprink-o-matic/force/${other.key}`);
  await page.waitForTimeout(700);
  await expect(page.getByRole("button", {name: other.press.label, exact: true})).toBeEnabled();
  await expect(press).toHaveCount(0);
});

test("taken off the page and put back, the panel follows the integration again", async ({page}) => {
  await open(page, "en", scene("en", "planned"));
  await expect(page.locator(".tonight")).toBeVisible();
  await page.evaluate(() => {
    const el = document.querySelector("sprink-o-matic-panel")!, host = el.parentElement!;
    el.remove();
    host.append(el);
  });
  await expect.poll(() => page.evaluate(() => !!(window as any).listener)).toBe(true);
});

test("each page writes its figures in the user's format, in the sentence they belong to", async ({page}) => {
  const w = words("en");
  const chosen = {number_format: "decimal_comma", time_format: "12"} as const, view = scene("en", "probes", chosen);
  const [lawn, verge] = view.zones, [now, later] = view.force.choices, {tank, money} = view, night = view.tonight;
  view.dismissed = [{at: "x", says: "Seen", holds: true, restore: now.press}];
  night.window = {...night.window, start: "2026-01-13T00:05-03:00", end: "2026-01-13T06:30-03:00", problem: null};
  Object.assign(lawn, {deficit: "Deficit ⟦n:25.5⟧ of ⟦n:9.5⟧ mm", last_watering: "Last watering: ⟦w:2026-01-12T01:00⟧ · ⟦n:1500⟧ L (⟦n:7.5⟧ mm)"});
  const probes = (says: string) => ({probes: {...lawn.probes, says}});
  Object.assign(lawn, probes("— by the probes, ⟦n:25.5⟧ mm by the balance"));
  Object.assign(verge, {last_watering: "Last watering: ⟦w:2026-01-12T02:00⟧ · ⟦n:7⟧ min of unknown litres",
                        ...probes("⟦n:9.4⟧ mm by the probes, ⟦n:25⟧ mm by the balance")});
  Object.assign(tank, {level_l: 1468, available_l: 1240, reserve_l: 1000, capacity_l: 12345, estimated: false, full_at: "2026-01-11T17:22-03:00"});
  Object.assign(now.figures, {litres: 2450, minutes: 98, estimated: false, start: "2026-01-12T20:00-03:00"});
  Object.assign(later.figures, {litres: 3000, minutes: 120, estimated: false});
  later.press = {...later.press, refused: "Not while it waters"};
  Object.assign(money, {cap: "€2.550", fraction: 0.1, spent: "€5", left: "€2.545", spent_12: "€7", extra: "€0", extra_12: "€0", year: "€15.000",
                        estimated_by: [], estimated_12: true});
  view.last_night = {...view.last_night, zones: view.last_night?.zones?.length ? view.last_night.zones : [{key: "lawn", name: "Lawn", says: "watered"}]};
  Object.assign(view.last_night.zones[0], {start: "2026-01-12T00:05-03:00", end: "2026-01-12T00:19-03:00"});
  const window = "Watering window: 12:05 AM – 6:30 AM", level = "1.468 of 12.345 L";
  const pages: [string, string[]][] = [
    ["", ["Watering window12:05 AM–6:30 AM", "Deficit 25,5 of 9,5 mm", w["page.dismissed"],
          "Last watering: Mon, Jan 12 1:00 AM · 1.500 L (7,5 mm)", "Last watering: Mon, Jan 12 2:00 AM · 7 min of unknown litres",
          "— by the probes, 25,5 mm by", "9,4 mm by the probes, 25 mm by", "In all 2.450 L, 98 min", "In all 3.000 L, 120 min"]],
    ["/tank", [level, "1.240 L to water with, above the 1.000 L reserve", "Last set full Sun, Jan 11 5:22 PM"]],
    [`/force/${now.key}`, [window, level, "In all 2.450 L, 98 min", "Starts Mon, Jan 12 8:00 PM"]],
    ["/last_night", ["(12:05 AM–12:19 AM)"]],
    ["/costs", [w["page.money"], "€5 of €2.550", "about €7 of €15.000", w["page.money_by_before"]]],
  ];
  for (const [path, says] of pages) {
    await open(page, "en", view, {path, chosen});
    for (const one of says) await expect.soft(page.locator("main"), path).toContainText(one);
  }
  await expect(page.getByRole("meter", {name: "about €7 / €15.000"})).toBeVisible();
  await expect(page.getByRole("heading", {name: w["page.money"], exact: true})).toBeVisible();
  Object.assign(later.figures, {litres: 0, minutes: 0});                               // refused, with nothing to water
  await open(page, "en", view, {chosen});
  await expect(page.locator(".force")).toContainText("Not while it waters");
  await expect(page.locator(".force")).not.toContainText("In all 0 L");
});

test("the decimals of money chosen in the settings are followed by a page already open, in all it says (D-90)", async ({page}) => {
  const view = JSON.parse(JSON.stringify(scene("en", "planned")));
  Object.assign(view.money, {spent: "⟦m:12.50@month_cost⟧", cap: "⟦m:2550.00⟧", estimated_by: []});
  const got = await open(page, "en", view, {path: "/costs"});
  await expect(page.locator("main")).toContainText("€12.50 of €2,550.00");
  await page.evaluate((v) => (window as any).push(v), {...view, decimals: 0});
  await expect(page.locator("main")).toContainText("€13 of €2,550");
  await page.evaluate((v) => (window as any).push(v), {...view, decimals: null});
  await expect(page.locator("main")).toContainText("€12.50 of €2,550.00");
  expect((await got.asked()).filter((m) => m.type === "sprink_o_matic/subscribe")).toHaveLength(1);
});

test("a reconnect keeps the amount being typed", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await link(page, full.label).click();
  await page.locator(".amount").getByRole("textbox").fill("6");
  await page.evaluate(() => (window as any).fire("ready"));
  await expect(page.locator(".amount").getByRole("textbox")).toHaveValue("6");
});

test("an amount whose figures were lost with the connection is asked again once it is back", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const {asked} = await open(page, "en", view, {path: `/force/${full.key}`, figures: full, answers: {
    force_figures: [LOST, {...full, amount: {...full.amount, mm: 6}}]}});
  const press = page.getByRole("button", {name: full.press.label, exact: true});
  await page.locator(".amount").getByRole("textbox").fill("6");
  await expect(page.locator("main .failed")).toContainText(words("en")["page.lost_answer"]);
  await expect(press).toBeDisabled();
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(press).toBeEnabled();
  expect((await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures").map((m: any) => m.amount_mm)).toEqual([6, 6]);
});

test("an amount off the page's step leaves nothing to press and asks for nothing", async ({page}) => {
  const view = scene("en", "planned");
  const full = view.force.choices.find((c: any) => c.kind === "full" && c.when === "tonight");
  const {asked} = await open(page, "en", view, {figures: full});
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await link(page, full.label).click();
  await page.locator(".amount").getByRole("textbox").fill(String(full.amount.step * 3 + full.amount.step / 3));
  await expect(page.getByRole("button", {name: full.press.label, exact: true})).toBeDisabled();
  await page.waitForTimeout(800);
  expect((await asked()).filter((m: any) => m.type === "sprink_o_matic/force_figures")).toEqual([]);
});

// ---- design E's figures (F-200, F-201, F-230, Q-96, F-066): each drawn as the backend says it ----

/** A page word with its fields filled as the page writes them: a figure with as many decimals, or (negative) at most. */
function filled(lang: string, key: string, vars: Record<string, string | number>, figures: Record<string, [number, number?]> = {}): string {
  const l = profile(lang), said = Object.entries(figures).map(([k, [n, d = 0]]) => [k, d < 0 ? decimal(n, l, -d) : number(n, l, d)]);
  return say(words(lang), key, {...vars, ...Object.fromEntries(said)}, l);
}

for (const lang of LANGUAGES) {
  test(`each zone shows its weight, and the last short night its split by weight, in ${lang}`, async ({page}) => {
    const view = scene(lang, "short_night");
    await open(page, lang, view);
    for (const z of view.zones) {
      await page.locator(".zone", {hasText: z.name}).locator(".zone-more").locator("summary, [role=button]").first().click();
      await expect(page.locator(".zone", {hasText: z.name}).locator(".weight"))
        .toHaveText(filled(lang, "page.weight", {}, {weight: [z.weight, -2]}));
    }
    const s = view.short_night;
    const night = day(s.night, profile(lang));
    const summary = page.locator(".short-night").locator("summary .title, .header");
    await expect(summary).toHaveText(filled(lang, "page.short_night_min",
                                                  {night, minutes: s.minutes}, {litres: [s.litres]}));
    await summary.click();
    const rows = page.locator(".short-night li");
    await expect(rows).toHaveCount(s.zones.length);
    expect(s.zones.some((z: any) => z.dropped) && s.zones.some((z: any) => !z.dropped)).toBe(true);
    for (const [i, z] of s.zones.entries()) {
      await expect(rows.nth(i)).toHaveText(z.dropped
        ? filled(lang, "page.short_night_dropped", {name: z.name}, {weight: [z.weight, -2]})
        : filled(lang, "page.short_night_zone", {name: z.name, left: z.left},
                       {weight: [z.weight, -2], litres: [z.litres]}));
    }
  });

  test(`tonight shows its limit with minutes, what set it, the absolute maximum and the plan held there, in ${lang}`,
       async ({page}) => {
    const view = scene(lang, "short_night");
    const l = view.tonight.limit;
    await open(page, lang, view);
    await expect(page.locator(".tonight .reached")).toContainText(l.reached);          // the error, on Home too
    await open(page, lang, view, {path: "/force"});
    const lines = page.locator(".limit li");
    await expect(lines).toHaveText([
      filled(lang, "page.night_limit_min", {minutes: l.minutes}, {litres: [l.litres]}),
      filled(lang, "page.night_room_min", {minutes: l.room_min, by: l.by}, {litres: [l.room_l]}),
      filled(lang, "page.night_max", {}, {litres: [l.max_l]}),
    ]);
    await expect(page.locator(".reached")).toContainText(l.reached);
  });
}

test("tonight without a nightly limit says why, and nothing about the maximum unless reached", async ({page}) => {
  const view = scene("en", "ended_early");
  const l = view.tonight.limit;
  expect(l.litres).toBeNull();
  expect(l.reached).toBeNull();
  await open(page, "en", view, {path: "/force"});
  await expect(page.locator(".limit li")).toHaveText([
    filled("en", "page.night_no_limit", {why: l.off}),
    filled("en", "page.night_room_min", {minutes: l.room_min, by: l.by}, {litres: [l.room_l]}),
    filled("en", "page.night_max", {}, {litres: [l.max_l]}),
  ]);
  await expect(page.locator(".reached")).toHaveCount(0);
});

test("a page without a plan or a night under way shows no limit", async ({page}) => {
  const view = scene("en", "fresh");
  expect(view.tonight.limit).toBeNull();
  await open(page, "en", view, {path: "/force"});
  await expect(page.locator(".limit")).toHaveCount(0);
});

for (const [name, sent] of [["short_night", 1], ["ended_early", 2], ["planned", 0]] as const) {
  test(`the costs page shows the spread in use and the money-gone notice sent ${sent} times`, async ({page}) => {
    const view = scene("es", name);
    await open(page, "es", view);
    await tab(page, "costs", "es").click();
    await expect(page.locator(".spread")).toHaveText(`${view.money.spread.label}. ${view.money.spread.says}`);
    expect(view.money.gone.sent).toBe(sent);
    const said = filled("es", "page.gone", {says: view.money.gone.says});
    const at = view.money.gone.at;
    const time = when(at, profile("es"));
    await expect(page.locator(".gone")).toHaveText(!at ? said : sent > 1
      ? `${said} · ${filled("es", "page.gone_first", {when: time})}` : `${said} · ${time}`);
  });
}

test("a run closed early is what the banner says, in red (Q-96)", async ({page}) => {
  const view = scene("es", "ended_early");
  expect(view.alert.kind).toBe("run_ended_early");
  await open(page, "es", view);
  await expect(page.locator(".banner.bad").getByRole("alert")).toContainText(view.alert.text);
});

test("the warnings not dismissed are on the main page, with Dismiss for an administrator (D-62)", async ({page}) => {
  const view = scene("en", "short_night");
  const got = await open(page, "en", view);
  const rows = page.locator("main .warning");
  await expect(rows).toHaveCount(view.warnings.length);
  await expect(rows.first()).toContainText(view.warnings[0].says);
  await rows.first().getByRole("button", {name: words("en")["page.dismiss"]}).click();
  expect((await got.asked()).at(-1)).toEqual({type: "sprink_o_matic/dismiss", key: view.warnings[0].key});
});

test("a warning that stays has no Dismiss (F-071)", async ({page}) => {
  const view = scene("en", "short_night");
  view.warnings = [{key: "tank_ignored", says: "The sensor is ignored.", error: false, stays: true}];
  await open(page, "en", view);
  await expect(page.locator("main .warning")).toContainText("The sensor is ignored.");
  await expect(page.locator("main .warning").getByRole("button")).toHaveCount(0);
});

test("a warning says what else can be done about it, and asks first (D-93)", async ({page}) => {
  const w = words("en"), view = scene("en", "short_night");
  const act = {...view.mode.choices[0].action, label: w["keep_off"] ?? "Leave it Off", ask: "Leave the mode Off?", confirm: "It stays Off."};
  view.warnings = [{key: "settings_held", says: "They can't be used.", error: true, stays: true, settings: "tank", act}];
  const got = await open(page, "en", view);
  await page.locator("main .warning").getByRole("button", {name: "Leave it Off", exact: true}).click();
  await expect(asks(page)).toContainText("Leave the mode Off?");
  await expect(asks(page)).toContainText("It stays Off.");
  await asks(page).getByRole("button", {name: "Leave it Off", exact: true}).click();
  expect((await got.calls()).at(-1)).toEqual(act.call);
});

test("a view with no figures shows what stops the nights, and the way to the setting (F-236)", async ({page}) => {
  const w = words("en"), {version, loaded, at, entry_id, admin, dismissed, mode} = scene("en", "short_night");
  const says = "Watering has not run since the night of 2027-01-21: stored settings can't be used.";
  const view = {version, loaded, at, entry_id, admin, dismissed, mode, alert: {kind: "night_failed", text: says},
                banner: {tone: "bad", title: "There is a problem", says: [says]},
                warnings: [{key: "night_failed", says, error: true, stays: true, settings: "budget?show=budget_margin"}]};
  const {errors} = await open(page, "en", view);
  await expect(page.locator(".banner.bad")).toContainText(says);
  await expect(page.getByRole("heading", {name: w["page.zones"], exact: true})).toHaveCount(0);
  await expect(tabs(page)).toHaveText([w["page.home"], w["page.settings"]]);
  await page.getByRole("button", {name: w["page.budget_settings"], exact: true}).click();
  await expect(page.locator("[data-key=budget_margin]")).toBeInViewport();
  expect(errors).toEqual([]);
});

test("every settings page has a name for a warning's button", () => {
  for (const lang of LANGUAGES) {
    for (const p of ["site", "tariff", "zones", "budget", "tank", "waits", "window", "probes"]) {
      expect(words(lang)[`page.${p}_settings`], `${lang} ${p}`).toBeTruthy();
    }
  }
});

test("a warning about the tank opens its settings, for an administrator", async ({page}) => {
  const view = scene("en", "short_night"), w = words("en");
  view.warnings = [{key: "tank_ignored", says: "The sensor is ignored.", error: false, stays: true, settings: "tank"},
                   {key: "refill", says: "Another.", error: false, stays: false, settings: null}];
  await open(page, "en", {...view, admin: false});
  await expect(page.locator("main .warning").getByRole("button")).toHaveCount(0);
  await open(page, "en", view);
  await expect(page.locator("main .warning").locator("button.press, ha-button")).toHaveText([w["page.tank_settings"], w["page.dismiss"]]);
  await open(page, "en", view);
  await page.getByRole("button", {name: w["page.tank_settings"], exact: true}).click();
  await expect.poll(() => page.evaluate(() => location.pathname)).toBe(`${PANEL}/settings/tank`);
  await expect(page.locator("h2.page")).toHaveText(fixture("settings.en").tank.page.title);
});

test("a warning settled by an advanced setting opens its page with that setting shown", async ({page}) => {
  const view = scene("en", "short_night"), w = words("en");
  view.warnings = [{key: "refill_small", says: "The tank may not be filling.", error: false, stays: true,
                    settings: "tank?show=tank_house_lph"}];
  await open(page, "en", view);
  await page.getByRole("button", {name: w["page.tank_settings"], exact: true}).click();
  await expect(page.locator("h2.page")).toHaveText(fixture("settings.en").tank.page.title);
  await expect(page.locator("[data-key=tank_house_lph]")).toBeInViewport();
  await expect(page.locator("[data-key=meter_factor]")).toHaveCount(0);              // the others stay hidden
});

test("another warning opens the page that settles it, a zone's its own", async ({page}) => {
  const view = scene("en", "short_night"), w = words("en");
  view.warnings = [{key: "price_lost", says: "A price is lost.", error: false, stays: false, settings: "tariff"},
                   {key: "meter_off_verge", says: "The meter is off.", error: false, stays: false, settings: "zones/verge"}];
  for (const [word, path] of [["page.tariff_settings", "tariff"], ["page.zones_settings", "zones/verge"]] as const) {
    await open(page, "en", view);
    await page.getByRole("button", {name: w[word], exact: true}).click();
    await expect.poll(() => page.evaluate(() => location.pathname)).toBe(`${PANEL}/settings/${path}`);
  }
});

test("a user sees the warnings without Dismiss, and no dismissed list", async ({page}) => {
  const view = {...scene("en", "short_night"), admin: false, dismissed: null};
  await open(page, "en", view);
  await expect(page.locator("main .warning")).toHaveCount(view.warnings.length);
  await expect(page.locator("main .warning").getByRole("button")).toHaveCount(0);
  await expect(link(page, words("en")["page.dismissed"])).toHaveCount(0);
});

test("the dismissed list says each entry, whether it holds now, and restores it (D-62)", async ({page}) => {
  const view = scene("en", "short_night");
  const got = await open(page, "en", view);
  await link(page, words("en")["page.dismissed"]).click();
  const rows = page.locator(".dismissed");
  await expect(rows).toHaveCount(view.dismissed.length);
  await expect(rows.first()).toContainText(view.dismissed[0].says);
  await expect(rows.first()).toContainText(words("en")["page.not_holding"]);
  await rows.first().getByRole("button", {name: words("en")["page.restore"]}).click();
  expect((await got.asked()).at(-1)).toEqual({type: "sprink_o_matic/restore", key: view.dismissed[0].key});
});

test("no warnings card without a warning", async ({page}) => {
  await open(page, "en", scene("en", "planned"));
  await expect(page.locator("main .warning")).toHaveCount(0);
});

test("what someone else watered shows beside the zone, tonight and last night (F-213)", async ({page}) => {
  const view = scene("en", "outside");
  await open(page, "en", view);
  await expect(page.locator("li", {hasText: "300 L by someone else"})).toHaveCount(1);
  await tab(page, "last_night").click();
  await expect(page.locator("li", {hasText: "200 L by someone else"})).toHaveCount(1);
  await expect(page.locator(".outside")).toHaveText(view.last_night.outside);
  expect(view.last_night.outside).toMatch(/^In all \d+ L: \d+ L ours and 200 L by someone else, which doesn't count/);
  await tab(page, "costs").click();
  await expect(page.locator(".outside")).toHaveText("500 L watered by someone else this month: not in these litres, nor in the cost");
});
