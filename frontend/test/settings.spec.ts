import {expect, test, type Locator, type Page} from "@playwright/test";

import {written} from "../src/format";
import {DESKTOP, LANGUAGES, LOST, PANEL, PHONE, asks, connection, dialog, fixture, hasElements, link, links, open, scene, tab, text, words, profile, room} from "./harness";

const W = words("en");
/** The recorded answers as the page is to show them: the integration marks its figures, the page writes them. */
const recordedIn = (lang: string) => written(fixture(`settings.${lang}`), profile(lang));
const S = recordedIn("en");
const TANK = `${PANEL}/settings/tank`;
const FIELDS: any[] = S.tank.page.fields;
const field = (key: string) => FIELDS.find((f) => f.key === key);
const labelOf = (key: string) => field(key).label;

const at = (page: Page) => page.evaluate(() => location.pathname + location.search);
const setting = (page: Page, key: string) => page.locator(`sprink-o-matic-settings .setting[data-key="${key}"]`);
const button = (page: Page, word: string) => page.getByRole("button", {name: W[`page.${word}`], exact: true});
/** What is wrong with a field, under it; or, of no field, with the page. */
const PROBLEM = ".problem";
const problems = (page: Page) => page.locator("sprink-o-matic-settings .problem, sprink-o-matic-settings .refused");
const saved = (page: Page, times = 1) => expect.poll(() => page.evaluate(() => (window as any).toasts))
  .toEqual(Array(times).fill(W["page.settings_saved"]));
const banner = (page: Page) => page.locator("sprink-o-matic-settings [data-level]:not(.refused)");
const advanced = (page: Page) => page.getByRole("switch", {name: W["page.settings_advanced"], exact: true});
const dot = (page: Page) => page.locator("#tabbar .badge, header .mark");
/** A link with all it says, its title and what is after it. */
const entry = (page: Page, title: string) => page.locator("sprink-o-matic-settings nav").locator(".link, ha-list-item-button")
  .filter({has: page.locator(".title").getByText(title, {exact: true})});
const tankLink = (page: Page) => entry(page, S.tank.page.title);
const sent = async (got: {asked: () => Promise<any[]>}, command: string) =>
  (await got.asked()).filter((m) => m.type === `sprink_o_matic/settings/${command}`);

async function tank(page: Page, opts: Parameters<typeof open>[3] = {}, lang = "en") {
  const got = await open(page, lang, scene(lang, "planned"), {path: "/settings/tank", ...opts});
  await expect(page.locator("sprink-o-matic-settings .setting").first()).toBeVisible();
  return got;
}

const type = (page: Page, key: string, value: string) => setting(page, key).getByRole("textbox").fill(value);
/** The tank's page as stored, with some values changed and a `seen` of its own. */
const stored = (values: Record<string, unknown>, seen: string) =>
  ({...S.tank, page: {...S.tank.page, seen, fields: FIELDS.map((f) => f.key in values ? {...f, value: values[f.key]} : f)}});

// ---- who, and where --------------------------------------------------------------------------------------

test("only an administrator is offered the settings, or shown them by their address", async ({page}) => {
  for (const name of ["read_only", "user"]) {
    const got = await open(page, "en", scene("en", name), {path: "/settings/tank"});
    await expect(page.locator(".zone").first()).toBeVisible();
    await expect(page.locator("sprink-o-matic-settings")).toHaveCount(0);
    await expect(tab(page, "home")).toBeVisible();
    await expect(tab(page, "settings")).toHaveCount(0);
    expect(await sent(got, "get")).toEqual([]);
  }
});

test("from the first page to the tank's, and back a page at a time", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {after: "/lovelace/home"});
  await tab(page, "settings").click();
  await link(page, S.tank.page.title).click();
  await expect.poll(() => at(page)).toBe(TANK);
  await expect(page.locator("h2.page")).toHaveText(S.tank.page.title);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings`);
  await link(page, S.tank.page.title).click();
  await button(page, "back").click();
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings`);
  await expect(button(page, "back")).toHaveCount(0);      // a tab's own page: the tabs go on from here
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
});

/** The pages by their address, with what was recorded of each. */
const PAGES: [string, string][] = [...S.list.pages.map((p: any) => [p.page, p.page]).filter(([p]: string[]) => p !== "zones"),
                                   ["zones/verge", "zone"], ["zones/new-zone", "zones"]];

test("a settings page it doesn't have is the list, which has them all, and each opens its own", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/nothing"});
  const list = links(page, "sprink-o-matic-settings");
  await expect(list).toHaveText(S.list.pages.map((p: any) => p.title));
  await expect(page.locator("sprink-o-matic-settings")).toContainText(W["page.settings_rest"]);
  for (const p of S.list.pages) {
    await list.getByText(p.title, {exact: true}).click();
    await expect(page.locator("h2.page")).toHaveText(p.title);
    expect(await at(page)).toBe(`${PANEL}/settings/${p.page}`);
    await page.goBack();
    await expect(list).toHaveCount(S.list.pages.length);
  }
});

for (const lang of LANGUAGES) {
  for (const [width, size] of [["phone", PHONE], ["desktop", DESKTOP]] as const) {
    test(`every page draws in ${lang} on a ${width}, and says what it is for and what each setting does`, async ({page}) => {
      test.slow();
      await page.setViewportSize(size);
      const recorded = recordedIn(lang);
      for (const [path, name] of PAGES) {
        const {errors} = await open(page, lang, scene(lang, "planned"), {narrow: width === "phone", path: `/settings/${path}`});
        const settings = recorded[name].page;
        if (settings.fields.some((f: any) => f.advanced)) await page.locator(".advanced").getByRole("switch").check();
        await expect(page.locator(".setting")).toHaveCount(settings.fields.length);
        await expect(page.locator(".about")).toHaveText(settings.about);
        await expect(page.locator(".about-more")).toHaveCount(settings.more ? 1 : 0);
        const said = await text(page);
        for (const f of settings.fields) for (const what of [f.label, f.help]) expect(said).toContain(what);
        for (const says of settings.says) expect(said).toContain(says);
        expect(said, path).not.toMatch(/[⟦⟧]|page\.[a-z_]+|\{[a-z_]+\}|undefined|NaN|null|\[object/);
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), path).toBeLessThanOrEqual(0);
        const wrong = await page.locator("sprink-o-matic-settings").evaluate((el) =>
          [...el.shadowRoot!.querySelectorAll("button, select, label, textarea, input:not([type=checkbox], [type=radio])")].filter((b) => {
            const box = b.getBoundingClientRect(), card = b.closest("ha-card")?.getBoundingClientRect();
            return box.width && box.height < 44 || card && box.right > card.right;
          }).map((b) => b.outerHTML));
        expect(wrong, path).toEqual([]);                                // what a finger presses, inside its card
        expect(errors).toEqual([]);
      }
    });
  }
}

test("the list says what each page is for; a page with more to say has it closed at its end, with the manual", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings"});
  for (const p of S.list.pages) await expect(entry(page, p.title)).toContainText(p.about);
  await on(page, "tank");
  const link = page.locator(".about-more a"), {more} = S.tank.page;
  await expect(link).toBeHidden();
  await page.locator(".about-more summary").or(page.locator(".about-more").getByRole("button")).click();
  await expect(page.locator(".about-more")).toContainText(more.says);
  await expect(link).toHaveAttribute("href", more.manual);
  await expect(link).toBeVisible();
});

test("a setting whose options need it says what each does, once opened", async ({page}) => {
  const {save} = await on(page, "tank");
  const type = setting(page, "supply_type"), {choices} = field("supply_type");
  const [unlimited, tank] = ["unlimited", "tank"].map((v) => choices.find((c: any) => c.value === v));
  await expect(type).toContainText(tank.label);
  await type.locator("summary").or(type.getByRole("button")).click();
  await expect(type.getByRole("radio")).toHaveCount(2);                    // no "Default (…)": each is itself
  await expect(type.getByRole("radio", {name: new RegExp(`^${tank.label}`)})).toBeChecked();
  for (const c of [unlimited, tank]) await expect(type.getByRole("radio", {name: c.says})).toBeVisible();
  await type.getByRole("radio", {name: new RegExp(`^${unlimited.label}`)}).click();
  expect(await save()).toEqual({supply_type: "unlimited"});
});

test("while it waters, or a force is set, every page of the settings says what a save does to tonight", async ({page}) => {
  const forced = scene("en", "forced"), live = scene("en", "watering");
  await open(page, "en", forced, {path: "/settings/tank"});
  await expect(page.locator(".tonight")).toHaveText(W["page.settings_forced"].replace("{label}", forced.force.set.label));
  await open(page, "en", live, {path: "/settings/tank"});
  await expect(page.locator(".tonight")).toHaveText(W["page.settings_watering"]);
  await open(page, "en", scene("en", "dry_run"), {path: "/settings/tank"});              // on paper: nothing to warn of
  await expect(setting(page, "supply_type")).toBeVisible();
  await expect(page.locator(".tonight")).toHaveCount(0);
});

// ---- what shows ------------------------------------------------------------------------------------------

test("advanced settings are behind one switch, which this browser remembers; how many changed is said", async ({page}) => {
  await tank(page);
  const shown = () => page.locator(".setting").evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset.key));
  expect(await shown()).toEqual(FIELDS.filter((f) => !f.advanced).map((f) => f.key));
  const changed = FIELDS.filter((f) => f.advanced && f.changed).length;
  expect(changed).toBeGreaterThan(1);
  await expect(page.locator(".advanced")).toContainText(W["page.settings_hidden"].replace("{count}", String(changed)));
  await advanced(page).check();
  expect(await shown()).toEqual(FIELDS.map((f) => f.key));
  await expect(page.locator(".advanced .help")).toHaveText(W["page.settings_advanced_help"]);     // none is hidden now
  await tank(page, {reload: true});
  await expect(advanced(page)).toBeChecked();
  await advanced(page).uncheck();
  expect(await shown()).toHaveLength(FIELDS.filter((f) => !f.advanced).length);
});

test("an advanced setting shows with the switch off when the address, a value typed or a problem is about it",
     async ({page}) => {
  await page.setViewportSize(PHONE);
  const problem = {key: "meter_factor", says: "Too much"};
  await tank(page, {path: "/settings/tank?show=tank_float_band_l", answers: {save: [{...S.refused, problems: [problem]}]}});
  await expect(setting(page, "tank_float_band_l")).toHaveClass(/shown/);
  await expect(setting(page, "tank_float_band_l")).toBeInViewport();
  await expect(advanced(page)).not.toBeChecked();
  await expect(setting(page, "meter_factor")).toHaveCount(0);
  await button(page, "settings_save").click();
  await expect(setting(page, "meter_factor")).toContainText("Too much");
  await advanced(page).check();
  await type(page, "tank_house_lph", "7");
  await advanced(page).uncheck();
  await expect(setting(page, "tank_house_lph")).toBeVisible();
  await expect(setting(page, "tank_pump_max_lpm")).toHaveCount(0);
});

test("another setting named by the address is shown too, and Back shows the one before", async ({page}) => {
  await page.setViewportSize(PHONE);
  await tank(page, {path: "/settings/tank?show=entities.supply_flow"});
  await expect(setting(page, "entities.supply_flow")).toBeInViewport();
  await page.evaluate((to) => (window as any).navigate(to), `${TANK}?show=supply_type`);
  await expect(setting(page, "supply_type")).toHaveClass(/shown/);
  await expect(setting(page, "supply_type")).toBeInViewport();
  await page.goBack();
  await expect(setting(page, "entities.supply_flow")).toHaveClass(/shown/);
  await expect(page.locator(".setting.shown")).toHaveCount(1);
});

test("the field the address names stays in view while the fields over it grow, until the person moves", async ({page}) => {
  await page.setViewportSize({width: 375, height: 600});
  await tank(page, {path: "/settings/tank?show=tank_float_band_l"});
  const field = page.locator(".setting[data-key=tank_float_band_l]"), first = page.locator(".setting").first();
  await expect(field).toBeInViewport();
  await first.evaluate((e) => {                                              // Chromium's own help, which Safari hasn't
    for (let at: any = e; at; at = at.parentNode ?? at.host) at.style?.setProperty("overflow-anchor", "none");
  });
  const grow = (px: number) => first.evaluate((e, px) => { (e as HTMLElement).style.minHeight = `${px}px`; }, px);
  for (const px of [900, 1800]) {                                            // as Home Assistant's, that draw in their time
    await grow(px);
    await expect(field).toBeInViewport({ratio: 0.99});
  }
  await page.mouse.move(100, 300);
  await page.mouse.wheel(0, -5000);
  await expect(field).not.toBeInViewport();
  await grow(2700);
  await page.waitForTimeout(300);
  await expect(field).not.toBeInViewport();
});

test("the help is in view, and says what a number may be and what an empty one means", async ({page}) => {
  await tank(page);
  await advanced(page).check();
  const usual = (word: string, value: string) => `${W[`page.${word}`].replace("{value}", value)}.`;
  for (const [key, says] of [["meter_factor", `≥ 1.1 · ≤ 3. ${usual("settings_empty", "1.5")}`], ["tank_capacity_l", "> 0 L · ≤ 1,000,000 L."],
                             ["tank_house_on_tank", usual("settings_default", W["page.settings_on"])]]) {
    await expect(setting(page, key).locator(".help")).toHaveText(`${field(key).help} ${says}`);
  }
});

// ---- typing and saving -----------------------------------------------------------------------------------

test("only what was changed is sent, each by its kind; a value put back isn't a change", async ({page}) => {
  const got = await tank(page);
  await type(page, "tank_reserve_l", "300.5");
  await type(page, "tank_fill_lpm", "");
  await type(page, "tank_capacity_l", "9");
  await type(page, "tank_capacity_l", String(field("tank_capacity_l").value));
  await setting(page, "tank_house_on_tank").getByRole("switch").uncheck();
  const meter = setting(page, "supply_meter");
  await meter.locator("summary").or(meter.getByRole("button")).click();
  await meter.getByRole("radio", {name: /^After/}).click();
  await setting(page, "entities.tank_level").getByRole("combobox").selectOption("sensor.tank");
  await expect(setting(page, "entities.tank_level").locator(".now")).toHaveText("Now: 812 L");
  await button(page, "settings_save").click();
  await saved(page);
  const [save, ...more] = await sent(got, "save");
  expect(more).toEqual([]);
  expect(save).toEqual({type: "sprink_o_matic/settings/save", language: "en", page: "tank", seen: S.tank.page.seen,
    values: {tank_reserve_l: 300.5, tank_fill_lpm: null, tank_house_on_tank: false, supply_meter: "pump",
             "entities.tank_level": "sensor.tank"}});
  await expect(button(page, "settings_discard")).toHaveCount(0);       // saved: nothing typed is left
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue(String(field("tank_reserve_l").value));
});

test("Home Assistant's own picker gets the kinds the input takes, and its choice is a change", async ({page}) => {
  test.skip(!hasElements(), "Home Assistant's only");
  const got = await tank(page, {answers: {get: [stored({"entities.tank_fill": "sensor.gone"}, "x")]}});
  const picker = setting(page, "entities.tank_level").locator("ha-selector");
  expect(await picker.evaluate((e: any) => [e.selector, e.value, !!e.hass, e.required])).toEqual(
    [{entity: {filter: [{domain: ["sensor"]}], multiple: false}}, undefined, true, false]);
  await expect(setting(page, "entities.tank_fill").locator(".now")).toHaveText("Now: unavailable");
  const choose = (key: string, value?: string) => setting(page, key).locator("ha-selector").evaluate(
    (e, v) => e.dispatchEvent(new CustomEvent("value-changed", {detail: {value: v}, bubbles: true, composed: true})), value);
  await choose("entities.tank_level", "sensor.flow");
  expect(await picker.evaluate((e: any) => e.value)).toBe("sensor.flow");
  await choose("entities.tank_fill");                                                  // its × takes it off
  await button(page, "settings_save").click();
  await expect.poll(async () => (await sent(got, "save"))[0]?.values).toEqual(
    {"entities.tank_level": "sensor.flow", "entities.tank_fill": null});
});

test("a page can be saved with nothing changed: it ends a tank sensor's ignoring", async ({page}) => {
  const got = await tank(page);
  await button(page, "settings_save").click();
  await saved(page);
  expect((await sent(got, "save")).map((m) => m.values)).toEqual([{}]);
});

test("a change is checked once typing stops, its problem under its field, and gone once put right", async ({page}) => {
  const got = await tank(page, {answers: {check: [S.refused, {...S.refused, problems: []}]}});
  await setting(page, "tank_capacity_l").getByRole("textbox").click();
  for (let i = 0; i < 6; i++) await page.keyboard.press("End").then(() => page.keyboard.press("Backspace"));
  await expect(setting(page, "tank_capacity_l").locator(PROBLEM)).toHaveText(S.refused.problems[0].says);
  expect((await sent(got, "check")).map((m) => m.values)).toEqual([{tank_capacity_l: null}]);
  await type(page, "tank_capacity_l", "500");
  await expect(problems(page)).toHaveCount(0);
});

test("what is wrong stays marked after a question answered no, and is marked again on a page come back to",
     async ({page}) => {
  const {got} = await on(page, "zones/verge", {answers: {check: [{...S.refused,
    problems: [{key: "name", says: "Taken."}, {key: "name", says: "Too long."}]}], save: [S.remove]}});
  const wrong = setting(page, "name").locator(PROBLEM);
  await setting(page, "name").getByRole("textbox").fill("Lawn");
  await expect(wrong).toHaveText("Taken. Too long.");
  await button(page, "settings_zone_remove").click();
  await button(page, "cancel").click();
  await expect(wrong).toHaveText("Taken. Too long.");
  await button(page, "back").click();
  await link(page, "Verge").click();
  await expect(wrong).toHaveText("Taken. Too long.");
  expect((await sent(got, "check")).map((m) => m.values)).toEqual(Array(3).fill({name: "Lawn"}));
});

test("a plan asked for with a value refused says there is none, not that a save failed", async ({page}) => {
  await tank(page, {answers: {preview: [{...S.refused, plans: null, note: null}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_preview").click();
  await expect(banner(page)).toContainText(W["page.settings_unplanned"]);
  await expect(setting(page, "tank_capacity_l").locator(PROBLEM)).toBeVisible();
});

test("a number that can't be read is refused, not taken as empty, and stays as typed", async ({page}) => {
  const got = await tank(page);
  const input = setting(page, "tank_reserve_l").getByRole("textbox");
  await input.fill("");
  await input.pressSequentially("1e");
  await expect(input).toHaveValue("1e");
  await button(page, "settings_save").click();
  await expect.poll(async () => (await sent(got, "save"))[0]?.values).toEqual({tank_reserve_l: "?"});
});

test("a refused save keeps what was typed, and says so", async ({page}) => {
  await tank(page, {answers: {save: [S.refused]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await expect(banner(page)).toContainText(W["page.settings_refused"]);
  await expect(banner(page)).toHaveAttribute("data-level", "error");
  await expect(setting(page, "tank_capacity_l").locator(PROBLEM)).toBeInViewport();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
});

test("a problem that is no field's of this page is said with the page", async ({page}) => {
  const problem = {key: null, says: "Lawn has a meter"};
  await tank(page, {answers: {save: [{...S.refused, problems: [problem]}]}});
  await button(page, "settings_save").click();
  await expect(problems(page)).toHaveText("Lawn has a meter");
});

test("what a save asks is asked in one dialog; no answer saves nothing, yes sends the code", async ({page}) => {
  const got = await tank(page, {answers: {save: [S.ask, S.ask, S.ask, S.ask, {...S.ask, asks: ["Another"], confirm: "another"},
                                                 {...S.ask, status: "saved"}]}});
  await type(page, "tank_reserve_l", "77");
  for (const no of [() => button(page, "cancel").click(), () => page.keyboard.press("Escape"), () => page.goBack()]) {
    await button(page, "settings_save").click();
    await expect(asks(page).locator("p")).toHaveText(S.ask.asks);
    await no();
    await expect(dialog(page)).toHaveCount(0);
    await expect(button(page, "settings_save")).toBeFocused();
    expect(await at(page)).toBe(TANK);
  }
  expect((await sent(got, "save")).map((m) => m.confirm)).toEqual([undefined, undefined, undefined]);
  await button(page, "settings_save").click();
  await button(page, "settings_anyway").click();
  await expect(asks(page).locator("p")).toHaveText("Another");        // another force was pressed: it asks again
  await button(page, "settings_anyway").click();
  await saved(page);
  expect((await sent(got, "save")).slice(3).map((m) => [m.confirm, m.values])).toEqual(
    [undefined, S.ask.confirm, "another"].map((code) => [code, {tank_reserve_l: 77}]));
});

test("changed elsewhere meanwhile: the new values, what was typed kept, and the next save goes onto them", async ({page}) => {
  const got = await tank(page, {answers: {get: [S.tank, stored({tank_capacity_l: 4321}, "new")],
                                          save: [{status: "stale"}, {...S.refused, status: "saved", problems: []}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await expect(banner(page)).toContainText(W["page.settings_stale"]);
  await expect(banner(page)).toHaveAttribute("data-level", "error");
  await expect(setting(page, "tank_capacity_l").getByRole("textbox")).toHaveValue("4321");
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await button(page, "settings_save").click();
  await saved(page);
  expect((await sent(got, "save")).map((m) => m.seen)).toEqual([S.tank.page.seen, "new"]);
});

test("the settings stay while a save reloads the integration, and are read again when it was reloaded elsewhere",
     async ({page}) => {
  const view = scene("en", "planned");
  const got = await tank(page, {answers: {get: [S.tank, stored({tank_capacity_l: 4321}, "new")]}});
  await type(page, "tank_reserve_l", "77");
  await page.evaluate((v) => (window as any).push({version: v, loaded: false}), view.version);
  await expect(banner(page)).toContainText(W["page.unloaded"]);
  await expect(button(page, "settings_save")).toBeDisabled();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await page.evaluate((v) => (window as any).push(v), view);
  await expect(setting(page, "tank_capacity_l").getByRole("textbox")).toHaveValue("4321");
  await expect(banner(page)).toContainText(W["page.settings_stale"]);
  await expect(banner(page)).toHaveAttribute("data-level", "error");
  expect(await sent(got, "get")).toHaveLength(2);
  await button(page, "settings_save").click();                                       // its answer: "Saved."
  await saved(page);
});

test("changed elsewhere is said once, not each time the page is opened after it", async ({page}) => {
  const view = scene("en", "planned");
  const got = await tank(page, {answers: {get: [S.tank, stored({}, "new")]}});
  await type(page, "tank_reserve_l", "77");
  for (const v of [{version: view.version, loaded: false}, view]) {
    await page.evaluate((x) => (window as any).push(x), v);
    await page.waitForTimeout(50);
  }
  await expect(banner(page)).toContainText(W["page.settings_stale"]);
  await expect(banner(page)).toHaveAttribute("data-level", "error");
  await button(page, "back").click();
  await page.evaluate((to) => (window as any).navigate(to), TANK);
  await expect.poll(async () => (await sent(got, "get")).length).toBe(4);              // the list's too
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await expect(banner(page)).toHaveCount(0);
});

test("while a save is under way nothing can be typed or saved twice, and the page is read once it is done",
     async ({page}) => {
  const view = scene("en", "planned");
  const got = await tank(page, {answers: {save: [{...S.ask, status: "saved", wait: 400}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await button(page, "settings_save").click();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toBeDisabled();
  for (const v of [{version: view.version, loaded: false}, view]) {                  // the reload it makes
    await page.evaluate((x) => (window as any).push(x), v);
    await page.waitForTimeout(50);
  }
  await saved(page);
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toBeEnabled();
  expect([(await sent(got, "save")).length, (await sent(got, "get")).length]).toEqual([1, 2]);
});

test("a page left while it was being saved says nothing on the one shown", async ({page}) => {
  await tank(page, {answers: {save: [{...S.ask, status: "saved", wait: 300}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await button(page, "back").click();
  const link = tankLink(page);
  await expect(link).toBeVisible();                                              // read once the save is done
  await expect(banner(page)).toHaveCount(0);
  await expect(link).not.toContainText(W["page.settings_unsaved"]);
});

const GONE = {code: "not_found", message: "No such zone"};

test("a zone removed, refused, or gone after its page was left doesn't take anyone off the page they moved to", async ({page}) => {
  for (const late of [{...S.ask, status: "saved"}, S.refused, GONE]) {
    const got = await open(page, "en", scene("en", "planned"), {path: "/settings/zones/verge",
      answers: {get: [S.zone, S.tank], save: [S.remove, {...late, wait: 400}]}});
    await button(page, "settings_zone_remove").click();
    await asks(page).getByRole("button", {name: W["page.settings_zone_remove"], exact: true}).click();
    await expect.poll(async () => (await sent(got, "save")).length).toBe(2);
    await page.evaluate((to) => (window as any).navigate(to), TANK);
    await expect(setting(page, "tank_reserve_l")).toBeVisible();                       // read once the answer is in
    await page.waitForTimeout(100);
    expect(await at(page)).toBe(TANK);
    await expect(banner(page)).toHaveCount(0);
    await expect(problems(page)).toHaveCount(0);
  }
});

test("an answer that comes after a later one is dropped", async ({page}) => {
  const view = scene("en", "planned");
  const got = await tank(page, {answers: {check: [{...S.refused, wait: 700}, {...S.refused, problems: []}],
    get: [S.tank, {...stored({tank_capacity_l: 1}, "old"), wait: 400}, stored({tank_capacity_l: 4321}, S.tank.page.seen)]}});
  for (let i = 0; i < 2; i++) {
    for (const v of [{version: view.version, loaded: false}, view]) {
      await page.evaluate((x) => (window as any).push(x), v);
      await page.waitForTimeout(50);
    }
  }
  await page.waitForTimeout(500);
  await expect(setting(page, "tank_capacity_l").getByRole("textbox")).toHaveValue("4321");
  await type(page, "tank_reserve_l", "77");
  await expect.poll(async () => (await sent(got, "check")).length, {intervals: [20]}).toBe(1);
  await type(page, "tank_reserve_l", "78");
  await page.waitForTimeout(900);
  expect(await sent(got, "check")).toHaveLength(2);
  await expect(problems(page)).toHaveCount(0);
});

// ---- the kinds ---------------------------------------------------------------------------------------------

/** One of the other pages, with the advanced settings shown; `save` presses Save and gives the values sent. */
async function on(page: Page, path: string, opts: Parameters<typeof open>[3] = {}) {
  const got = await open(page, "en", scene("en", "planned"), {path: `/settings/${path}`, ...opts});
  await advanced(page).check();
  const save = async () => {
    const before = (await sent(got, "save")).length;
    await button(page, "settings_save").click();
    await expect.poll(async () => (await sent(got, "save")).length).toBeGreaterThan(before);
    return (await sent(got, "save")).at(-1).values;
  };
  return {got, save};
}

const fieldOf = (name: string, key: string) => S[name].page.fields.find((f: any) => f.key === key);

test("a clock time is stored with its seconds; its button empties it, and put back it isn't a change", async ({page}) => {
  const {save} = await on(page, "window");
  const start = setting(page, "window_start_at"), input = start.locator("input");
  await expect(input).toHaveValue("00:05");
  await input.fill("23:30");
  await setting(page, "window_start_earliest").locator("input").fill("22:00");
  await setting(page, "window_end_latest").getByRole("button", {name: /^Clear/}).click();
  await expect(setting(page, "window_end_latest").locator("input")).toHaveValue("");
  await input.fill("00:05");
  await expect(start).not.toHaveClass(/typed/);
  await input.fill("23:30");
  expect(await save()).toEqual({window_start_at: "23:30:00", window_start_earliest: "22:00:00", window_end_latest: null});
});

test("the summer months are ticked, in the year's order whatever the order of the ticks", async ({page}) => {
  const {save} = await on(page, "budget");
  const months = setting(page, "budget_summer_months");
  expect(await months.getByRole("checkbox").evaluateAll((all) => all.map((e, i) => (e as HTMLInputElement).checked ? i + 1 : 0)
    .filter(Boolean))).toEqual(fieldOf("budget", "budget_summer_months").value);
  await months.getByLabel("January").uncheck();
  await months.getByLabel("October").check();
  await months.getByLabel("April").check();
  await months.getByLabel("October").uncheck();
  expect(await save()).toEqual({budget_summer_months: [2, 3, 4, 11, 12]});
});

test("the twelve numbers: each its month's; one left out stays out, all of them out is none", async ({page}) => {
  const {save} = await on(page, "budget");
  const et0 = fieldOf("budget", "budget_et0_normal").value;
  const box = (key: string, month: string) => setting(page, key).getByLabel(month);
  await expect(box("budget_et0_normal", "March")).toHaveValue(String(et0[2]));
  await box("budget_et0_normal", "March").fill("3.3");
  await box("budget_et0_normal", "July").fill("");
  await box("budget_rain_normal", "February").fill("80");
  const rain = Array(12).fill(null);
  rain[1] = 80;
  expect(await save()).toEqual({budget_rain_normal: rain,
    budget_et0_normal: et0.map((v: number, i: number) => i === 2 ? 3.3 : i === 6 ? null : v)});
  await box("budget_rain_normal", "February").fill("80");
  await box("budget_rain_normal", "February").fill("");
  await expect(setting(page, "budget_rain_normal")).not.toHaveClass(/typed/);
});

test("what is said of the values typed has its figures written: what is wrong, its notes, a question, a refusal", async ({page}) => {
  const wrong = {...S.refused, problems: [{key: "tank_reserve_l", says: "out of range (from ⟦n:0⟧ to ⟦n:1200⟧ L)"}], says: ["It can give ⟦p:44⟧ of it."]};
  await tank(page, {answers: {check: [wrong], save: [{...S.ask, asks: ["⟦n:4.5⟧ mm is set."]},
                                                     {code: "home_assistant_error", message: "Not before ⟦t:06:30⟧."}]}});
  await type(page, "tank_reserve_l", "7777");
  await expect(setting(page, "tank_reserve_l").locator(PROBLEM)).toHaveText("out of range (from 0 to 1,200 L)");
  await expect(page.locator("main")).toContainText("It can give 44% of it.");
  await button(page, "settings_save").click();
  await expect(asks(page)).toContainText("4.5 mm is set.");
  await asks(page).getByRole("button", {name: W["page.settings_anyway"], exact: true}).click();
  await expect(banner(page)).toContainText("Not before 06:30.");
});

test("a default is said as its field shows it: months, a time, a list", async ({page}) => {
  const said = {budget_summer_months: "Default: Jan, Feb, Mar, Nov, Dec", notices_weekly_at: "Empty: 9:00 AM",
                budget_et0_normal: "Empty: 1.5, 2"};
  const fields = S.budget.page.fields.map((f: any) => f.key === "budget_et0_normal" ? {...f, default: [1.5, 2]} : f);
  for (const [key, text] of Object.entries(said)) {
    await open(page, "en", scene("en", "planned"), {path: `/settings/budget?show=${key}`, chosen: {time_format: "12"},
                                                    answers: {get: [{...S.budget, page: {...S.budget.page, fields}}]}});
    await expect(setting(page, key)).toContainText(`${text}.`);
  }
});

test("the tariff's rows: only the last may have no limit; a new row goes before it", async ({page}) => {
  const {save} = await on(page, "tariff");
  const blocks = setting(page, "tariff_blocks"), was = fieldOf("tariff", "tariff_blocks").value;
  const cell = (row: number, side: 0 | 1) => blocks.locator("input").nth(2 * row + side);
  await expect(blocks.locator("input")).toHaveCount(2 * was.length);
  await expect(cell(5, 0)).toHaveAttribute("placeholder", W["page.settings_row_open"]);
  await expect(cell(5, 0)).toHaveValue("");
  await expect(blocks.getByRole("textbox", {name: W["page.settings_row_price"]})).toHaveCount(6);
  await expect(cell(0, 0)).toHaveAttribute("placeholder", "");
  await blocks.getByRole("button", {name: "Remove row 1"}).click();
  await expect(cell(0, 0)).toHaveValue("20");
  await blocks.getByRole("button", {name: "Add a row"}).click();
  await cell(4, 0).fill("60");
  await cell(4, 1).fill("65.5");
  await cell(1, 0).fill("");
  expect(await save()).toEqual({tariff_blocks: [[20, 30], [null, 40], [30, 50], [50, 60], [60, 65.5], ["inf", 70]]});
});

test("no flat steps is a value of its own, sent as no rows; the first one added has no limit yet", async ({page}) => {
  const {save} = await on(page, "tariff");
  const flat = setting(page, "tariff_flat");
  for (let left = fieldOf("tariff", "tariff_flat").value.length; left; left--) {
    await flat.getByRole("button", {name: "Remove row 1"}).click();
  }
  await expect(flat.locator("input")).toHaveCount(0);
  await expect(flat).toHaveClass(/typed/);
  expect(await save()).toEqual({tariff_flat: []});
  for (const wanted of [[["inf", 9]], [["inf", 9]]]) {
    while (await flat.locator("input").count()) await flat.getByRole("button", {name: "Remove row 1"}).click();
    await flat.getByRole("button", {name: "Add a row"}).click();
    await flat.locator("input").nth(1).fill("9");
    expect(await save()).toEqual({tariff_flat: wanted});
  }
});

test("the safety message's action is offered from those there are, its data typed as names and values", async ({page}) => {
  const {save} = await on(page, "inputs");
  await expect(page.locator("sprink-o-matic-settings ha-card").first().locator("h2")).toHaveText(W["page.settings_entities"]);        // they come first
  const action = setting(page, "entities.notify_action"), data = setting(page, "entities.notify_data").locator("textarea");
  const notify = () => hasElements() ? action.getByRole("combobox").selectOption("notify.notify")
    : action.getByRole("textbox").fill("notify.notify");
  if (hasElements()) await expect(action.locator("option")).toHaveText(["", "notify.notify", "script.tell"]);
  await notify();
  await data.fill('{"title": ');
  await expect(data).toHaveValue('{"title": ');                         // half typed: left as it is, and refused
  expect(await save()).toEqual({"entities.notify_action": "notify.notify", "entities.notify_data": "?"});
  await notify();
  await data.fill('{"title":   "Garden"}');
  await expect(data).toHaveValue('{"title":   "Garden"}');
  await button(page, "back").click();
  await link(page, S.inputs.page.title).click();
  await expect(data).toHaveValue(JSON.stringify({title: "Garden"}, null, 1));                 // kept, the page left
  expect(await save()).toEqual({"entities.notify_action": "notify.notify", "entities.notify_data": {title: "Garden"}});
  await expect(data).toHaveValue("");                                                         // as stored
});

test("Home Assistant's own editor takes the data; what it can't read is refused", async ({page}) => {
  test.skip(!hasElements(), "Home Assistant's only");
  const {save} = await on(page, "inputs");
  const editor = setting(page, "entities.notify_data").locator("ha-selector");
  expect(await editor.evaluate((e: any) => e.selector)).toEqual({object: {}});
  const say = (detail: unknown) => editor.evaluate((e, d) => e.dispatchEvent(new CustomEvent("value-changed", {detail: d})), detail);
  await say({value: undefined, isValid: false});
  expect(await save()).toEqual({"entities.notify_data": "?"});
  await say({value: {title: "Garden"}, isValid: true});
  expect(await save()).toEqual({"entities.notify_data": {title: "Garden"}});
});

test("a page with only advanced settings says so while they are hidden", async ({page}) => {
  await on(page, "site");
  await expect(page.locator(".none")).toHaveCount(0);
  await advanced(page).uncheck();
  await expect(page.locator(".none")).toHaveText(W["page.settings_all_advanced"]);
  await expect(page.locator(".says")).toHaveText(S.site.page.says);
});

// ---- the zones ---------------------------------------------------------------------------------------------

const ZONES = `${PANEL}/settings/zones`;

test("from the zones' list to one, and back a page at a time", async ({page}) => {
  const got = await open(page, "en", scene("en", "planned"), {after: `${ZONES}`});
  await page.evaluate((to) => (window as any).navigate(to), ZONES);
  const list = links(page, "sprink-o-matic-settings");
  await expect(list).toHaveText(["Lawn", "Verge", W["page.settings_zone_add"]]);
  await list.nth(1).click();
  await expect.poll(() => at(page)).toBe(`${ZONES}/verge`);
  await expect(page.locator("h2.page")).toHaveText("Verge");
  await expect(setting(page, "name").getByRole("textbox")).toHaveValue("Verge");
  expect((await sent(got, "get")).at(-1)).toMatchObject({page: "zones", zone: "verge"});
  for (const above of [ZONES, `${PANEL}/settings`]) {
    await button(page, "back").click();
    await expect.poll(() => at(page)).toBe(above);
  }
});

test("a zone's page checks, previews and saves that zone; what is typed is each zone's own", async ({page}) => {
  const {got, save} = await on(page, "zones/verge");
  await setting(page, "name").getByRole("textbox").fill("Border");
  await expect.poll(async () => (await sent(got, "check")).length).toBe(1);
  await button(page, "settings_preview").click();
  await expect(page.locator(".preview")).toBeVisible();
  await button(page, "back").click();
  const list = links(page, "sprink-o-matic-settings");
  await expect(entry(page, "Verge")).toContainText(W["page.settings_unsaved"]);
  await expect(entry(page, "Lawn")).not.toContainText(W["page.settings_unsaved"]);
  await button(page, "back").click();
  await expect(entry(page, S.zones.page.title)).toContainText(W["page.settings_unsaved"]);
  await page.evaluate((to) => (window as any).navigate(to), `${ZONES}/lawn`);
  await expect(page.locator("h2.page")).toHaveText("Lawn");
  await expect(page.locator(".setting.typed")).toHaveCount(0);
  await page.goBack();
  await page.evaluate((to) => (window as any).navigate(to), `${ZONES}/verge`);
  expect(await save()).toEqual({name: "Border"});
  for (const command of ["check", "preview", "save"]) {
    for (const m of await sent(got, command)) expect([command, m.page, m.zone]).toEqual([command, "zones", "verge"]);
  }
});

test("a zone is added from an empty page, and its own page then takes its place", async ({page}) => {
  const three = {...S.list, zones: [...S.list.zones, {key: "zone_1", name: "Pots"}]};
  const its = {...S.zone, zones: three.zones, page: {...S.zone.page, zone: "zone_1"}};
  const {got, save} = await on(page, "zones/new-zone", {
    answers: {get: [S.zones, its, three], save: [{...S.ask, status: "saved", zone: "zone_1"}]}});
  await expect(page.locator("h2.page")).toHaveText(W["page.settings_zone_add"]);
  for (const no of ["settings_zone_up", "settings_zone_remove"]) await expect(button(page, no)).toHaveCount(0);
  await setting(page, "name").getByRole("textbox").fill("Pots");
  expect(await save()).toEqual({name: "Pots"});
  expect((await sent(got, "save"))[0].zone).toBeUndefined();
  await expect.poll(() => at(page)).toBe(`${ZONES}/zone_1`);
  await expect(page.locator("h2.page")).toHaveText("Pots");
  await saved(page);
  await expect(page.locator(".setting.typed")).toHaveCount(0);
  await button(page, "back").click();
  await expect(links(page, "sprink-o-matic-settings").nth(2)).toHaveText("Pots");
  await expect(page.locator("sprink-o-matic-settings")).not.toContainText(W["page.settings_unsaved"]);
});

test("a zone is moved up, but the first, and what is typed on it stays typed", async ({page}) => {
  const {got} = await on(page, "zones/verge");
  await setting(page, "name").getByRole("textbox").fill("Border");
  await button(page, "settings_zone_up").click();
  await saved(page);
  const [up] = await sent(got, "save");
  expect(up).toEqual({type: "sprink_o_matic/settings/save", language: "en", page: "zones", zone: "verge",
                      seen: S.zone.page.seen, action: "up"});
  await expect(setting(page, "name").getByRole("textbox")).toHaveValue("Border");
  await expect(setting(page, "name")).toHaveClass(/typed/);
  await open(page, "en", scene("en", "planned"), {path: "/settings/zones/lawn"});
  await expect(button(page, "settings_zone_remove")).toBeVisible();
  await expect(button(page, "settings_zone_up")).toHaveCount(0);
});

test("a zone is removed once asked, and the list takes its page's place; no removes nothing", async ({page}) => {
  const one = {...S.list, zones: S.list.zones.slice(0, 1)};
  const {got} = await on(page, "zones/verge", {
    answers: {get: [S.zone, one], save: [S.remove, S.remove, {...S.remove, status: "saved"}]}});
  await setting(page, "name").getByRole("textbox").fill("Border");
  await button(page, "settings_zone_remove").click();
  await expect(dialog(page)).toHaveAccessibleName("Remove: Verge");
  await expect(asks(page).locator("p")).toHaveText(S.remove.asks);
  await button(page, "cancel").click();
  await expect(dialog(page)).toHaveCount(0);
  expect(await at(page)).toBe(`${ZONES}/verge`);
  await expect(setting(page, "name").getByRole("textbox")).toHaveValue("Border");
  await button(page, "settings_zone_remove").click();
  await asks(page).getByRole("button", {name: W["page.settings_zone_remove"], exact: true}).click();
  await expect.poll(() => at(page)).toBe(ZONES);
  await saved(page);
  await expect(links(page, "sprink-o-matic-settings")).toHaveText(["Lawn", W["page.settings_zone_add"]]);
  expect((await sent(got, "save")).map((m) => [m.action, m.confirm, m.values])).toEqual(
    [["remove", undefined, undefined], ["remove", undefined, undefined], ["remove", S.remove.confirm, undefined]]);
});

test("a zone tonight still needs isn't removed: it says why, on its page", async ({page}) => {
  const why = {key: null, says: "Tonight still needs it"};
  await on(page, "zones/verge", {answers: {save: [{...S.refused, problems: [why]}]}});
  await button(page, "settings_zone_remove").click();
  await expect(problems(page)).toHaveText(why.says);
  await expect(dialog(page)).toHaveCount(0);
  expect(await at(page)).toBe(`${ZONES}/verge`);
});

test("what was typed on a zone removed elsewhere is gone with it", async ({page}) => {
  const one = {...S.list, zones: S.list.zones.slice(0, 1)};
  await on(page, "zones/verge", {answers: {get: [S.zone, one]}});
  await setting(page, "name").getByRole("textbox").fill("Border");
  await button(page, "back").click();
  await expect(links(page, "sprink-o-matic-settings")).toHaveText(["Lawn", W["page.settings_zone_add"]]);
  await button(page, "back").click();
  await expect(links(page, "sprink-o-matic-settings").first()).toBeVisible();
  await expect(page.locator("sprink-o-matic-settings")).not.toContainText(W["page.settings_unsaved"]);
});

test("an input of several entities: none chosen is as it was", async ({page}) => {
  const several = {...field("entities.tank_level"), key: "entities.several", multiple: true, domains: ["sensor", "switch"]};
  const got = await tank(page, {answers: {get: [{...S.tank, page: {...S.tank.page, fields: [several]}}]}});
  const list = setting(page, "entities.several").getByRole("listbox");
  await expect(list.locator("option")).toHaveText(["sensor.flow", "sensor.tank", "switch.pump"]);
  await list.selectOption(["sensor.tank", "switch.pump"]);
  await expect(setting(page, "entities.several").locator(".now")).toHaveText(["sensor.tank: Now: 812 L", "switch.pump: Now: off"]);
  await expect(setting(page, "entities.several")).toHaveClass(/typed/);
  await list.selectOption([]);
  await expect(setting(page, "entities.several")).not.toHaveClass(/typed/);
  await list.selectOption(["switch.pump"]);
  await button(page, "settings_save").click();
  await expect.poll(async () => (await sent(got, "save"))[0]?.values).toEqual({"entities.several": ["switch.pump"]});
});

test("what was typed is kept while the panel is open, marked where it is, until discarded", async ({page}) => {
  await tank(page);
  await type(page, "tank_reserve_l", "77");
  await button(page, "back").click();
  await expect(tankLink(page)).toContainText(W["page.settings_unsaved"]);
  for (const other of ["costs", "home", "settings"]) {
    await tab(page, other).click();
    await expect(dot(page)).toBeVisible();
  }
  await link(page, S.tank.page.title).click();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await button(page, "settings_discard").click();
  await expect(dot(page)).toHaveCount(0);
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue(String(field("tank_reserve_l").value));
  await button(page, "back").click();
  await expect(tankLink(page)).not.toContainText(W["page.settings_unsaved"]);
});

for (const [width, height] of [[390, 812], [932, 430], [1280, 800]]) {
  test(`at ${width} px the bar with Save keeps clear of a phone's own bar, as Home Assistant's do`, async ({page}) => {
    await page.setViewportSize({width, height});
    await tank(page, {narrow: true});
    await type(page, "tank_reserve_l", "77");
    const bar = page.locator("sprink-o-matic-settings .save.pending");
    const ends = async (of: Locator) => { const b = (await of.boundingBox())!; return b.y + b.height; };
    await page.locator("sprink-o-matic-settings h2.page").evaluate((e) => e.scrollIntoView());          // far from the page's end
    const end = await ends(bar), under = await ends(button(page, "settings_save"));
    await room(page, {top: 0, bottom: 48, left: 0, right: 0});
    expect(await ends(button(page, "settings_save"))).toBeLessThanOrEqual(height - 48);
    // Home Assistant's own tabs, at the bottom, leave that room themselves: the bar needs no more over them.
    const tabs = hasElements() && width < 870;
    expect(await ends(bar)).toBe(tabs ? end - 48 : height);
    expect(await ends(bar) - await ends(button(page, "settings_save"))).toBe(end - under + (tabs ? 0 : 48));
  });
}

test("what was typed is still there after leaving the panel, by Back or for another page, and marked", async ({page}) => {
  const got = await tank(page, {after: "/lovelace/home"});
  const mark = page.locator("sprink-o-matic-settings .save.pending");
  await expect(mark).toHaveCount(0);
  await type(page, "tank_reserve_l", "77");
  await expect(mark).toContainText(W["page.settings_pending"]);
  await page.goBack();
  await expect(page.locator("sprink-o-matic-panel")).toHaveCount(0);
  await page.goForward();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await expect(mark).toBeVisible();
  await page.evaluate(() => (window as any).navigate("/history"));
  await expect(page.locator("sprink-o-matic-panel")).toHaveCount(0);
  await page.evaluate((to) => (window as any).navigate(to), PANEL);
  await expect(dot(page)).toBeVisible();
  await tab(page, "settings").click();
  await tankLink(page).click();
  await button(page, "settings_save").click();
  await expect.poll(async () => (await sent(got, "save")).map((m) => m.values)).toEqual([{tank_reserve_l: 77}]);
  await expect(mark).toHaveCount(0);
  await expect(dot(page)).toHaveCount(0);
});

test("a question that comes after the panel was left is answered no, and leaves nothing for Back to undo", async ({page}) => {
  const got = await tank(page, {after: "/lovelace/home", answers: {save: [{...S.ask, wait: 400}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await page.evaluate(() => (window as any).navigate("/history"));
  await expect(page.locator("sprink-o-matic-panel")).toHaveCount(0);
  await page.waitForTimeout(700);                                       // the question has come
  expect(await page.evaluate(() => location.pathname)).toBe("/history");
  await page.goBack();
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await expect(dialog(page)).toHaveCount(0);
  expect((await sent(got, "save")).length).toBe(1);
});

test("tonight's plan with the changes is shown when asked, beside the one as it is, and goes with the next change",
     async ({page}) => {
  const shown = structuredClone(S.preview);
  for (const p of [shown.plans.now, shown.plans.changed]) {
    p.zones.forEach((z: any, i: number) => Object.assign(z, {litres: 150 + i, estimated: i === 1}));
  }
  const got = await tank(page, {answers: {preview: [shown, S.no_plan]}});
  await expect(button(page, "settings_preview")).toHaveCount(0);
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_preview").click();
  const {now, changed} = shown.plans;
  await expect(page.locator(".preview h2")).toHaveText([W["page.settings_plan_now"], W["page.settings_plan_changed"]]);
  for (const [i, plan] of [now, changed].entries()) {
    for (const z of plan.zones) await expect(page.locator(".preview > div").nth(i)).toContainText(`${z.minutes} min`);
    await expect(page.locator(".preview > div").nth(i).locator("p.small")).toContainText([/[^t] 150 L/, /about 151 L/]);
    await expect(page.locator(".preview > div").nth(i)).toContainText(/Starts .*\b00:05/);
  }
  expect((await sent(got, "preview")).map((m) => [m.page, m.values])).toEqual([["tank", {tank_reserve_l: 77}]]);
  await setting(page, "entities.tank_level").getByRole("combobox").selectOption("sensor.tank");
  await expect(page.locator(".preview")).toHaveCount(0, {timeout: 300});
  await button(page, "settings_preview").click();
  await expect(page.locator(".no-plan")).toHaveText(S.no_plan.note);              // no plan that won't match
  await expect(page.locator(".preview")).toHaveCount(0);
  await type(page, "tank_reserve_l", "78");
  await expect(page.locator(".no-plan")).toHaveCount(0);
});

for (const lang of LANGUAGES) {
  test(`the probes' trust is a field like the others, saved past the same question, in ${lang}`, async ({page}) => {
    const s = recordedIn(lang);
    const got = await open(page, lang, scene(lang, "planned"), {path: "/settings/probes", answers: {save: [s.ask]}});
    await expect(page.locator("h2.page")).toHaveText(s.probes.page.title);
    const trust = s.probes.page.fields.find((f: any) => f.key === "probes_trust");
    await expect(setting(page, "probes_trust")).toContainText(trust.label);
    await expect(setting(page, "probes_trust").getByRole("textbox")).toHaveValue(String(trust.value));
    await type(page, "probes_trust", "35");
    await page.getByRole("button", {name: words(lang)["page.settings_save"], exact: true}).click();
    await expect(asks(page)).toContainText(s.ask.asks[0]);
    expect((await sent(got, "save")).map((m) => [m.page, m.values])).toEqual([["probes", {probes_trust: 35}]]);
  });
}

test("a page that can't be read or saved says why", async ({page}) => {
  const failed = W["page.failed"].replace("{error}", "Gone");
  await tank(page, {answers: {save: [{code: "not_loaded", message: "Gone"}]}});
  await button(page, "settings_save").click();
  await expect(banner(page)).toContainText(failed);
  await tank(page, {answers: {get: [S.tank, {code: "x", message: "Gone"}]}});                 // saved, then not read
  await button(page, "settings_save").click();
  await expect(banner(page)).toContainText(failed);
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [{code: "x", message: "Gone"}]}});
  await expect(banner(page)).toContainText(failed);
});

/** The connection goes and comes back. */
const away = async (page: Page) => { await connection(page, "disconnected"); await connection(page, "ready"); };
const NO_ANSWER = `${W["page.lost_answer"]} ${W["page.lost_done"]}`;

test("a page not read for a lost connection says so, and is read once it is back", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [LOST, S.tank]}});
  await expect(banner(page)).toHaveText(W["page.lost_answer"]);
  await expect(banner(page)).toHaveAttribute("data-level", "warning");
  await away(page);
  await expect(setting(page, "tank_reserve_l")).toBeVisible();
  await expect(banner(page)).toHaveCount(0);
});

test("a save with no answer isn't said to have failed; once back, if it was stored nothing is left to save", async ({page}) => {
  await tank(page, {answers: {save: [LOST], get: [S.tank, stored({tank_reserve_l: 77}, "new")]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await expect(banner(page)).toHaveAttribute("data-level", "warning");
  await expect(dot(page)).toHaveCount(1);
  await away(page);
  await expect(dot(page)).toHaveCount(0);
  await expect(banner(page)).toHaveCount(0);
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
});

test("... and if it wasn't, what was typed is still there to save, and it still says so", async ({page}) => {
  const got = await tank(page, {answers: {save: [LOST, {...S.refused, status: "saved", problems: []}]}});
  await type(page, "tank_reserve_l", "77");
  await button(page, "settings_save").click();
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await away(page);
  await expect.poll(async () => (await sent(got, "get")).length).toBe(2);
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
  await button(page, "settings_save").click();
  await saved(page);
});

test("a check lost with the connection is said, and made again once it is back", async ({page}) => {
  const got = await tank(page, {answers: {check: [LOST, {problems: [], says: []}]}});
  await type(page, "tank_reserve_l", "77");
  await expect(banner(page)).toHaveText(W["page.lost_answer"]);
  await away(page);
  await expect(banner(page)).toHaveCount(0);
  await expect.poll(async () => (await sent(got, "check")).length).toBe(2);
});

test("a zone removed with no answer: once back, the list takes its page's place, with no error", async ({page}) => {
  const one = {...S.list, zones: S.list.zones.slice(0, 1)};
  await open(page, "en", scene("en", "planned"), {path: "/settings/zones", answers: {
    get: [S.list, S.zone, {code: "not_found", message: "No such zone"}, one], save: [S.remove, LOST]}});
  await expect(links(page, "sprink-o-matic-settings")).toHaveCount(S.list.zones.length + 1);
  await page.evaluate((to) => (window as any).navigate(to), `${ZONES}/verge`);
  await button(page, "settings_zone_remove").click();
  await asks(page).getByRole("button", {name: W["page.settings_zone_remove"], exact: true}).click();
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await away(page);
  await expect.poll(() => at(page)).toBe(ZONES);
  await expect(links(page, "sprink-o-matic-settings")).toHaveText(["Lawn", W["page.settings_zone_add"]]);
  await expect(banner(page)).toHaveCount(0);
  await page.goBack();
  await page.waitForTimeout(100);
  expect(await at(page)).toBe(ZONES);                                                    // the list opened first, not the zone's page
});

test("a zone's page that can't be read for another reason says it, and stays", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/zones/verge", answers: {get: [{code: "x", message: "Gone"}]}});
  await expect(banner(page)).toContainText("Gone");
  expect(await at(page)).toBe(`${ZONES}/verge`);
});

test("what a page answers after it was left is dropped, a failure too; until then it says it is loading", async ({page}) => {
  for (const late of [{code: "x", message: "Gone", wait: 400}, {...S.tank, wait: 400}]) {
    await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [late, S.list]}});
    await expect(page.locator("sprink-o-matic-settings .loading")).toContainText(W["page.loading"]);
    await page.evaluate((to) => (window as any).navigate(to), `${PANEL}/settings`);
    await expect(entry(page, S.tank.page.title)).toBeVisible();
    await page.waitForTimeout(500);
    await expect(entry(page, S.tank.page.title)).toBeVisible();
    await expect(banner(page)).toHaveCount(0);
  }
});

test("in another language the page is read again", async ({page}) => {
  const got = await tank(page);
  await page.locator("sprink-o-matic-settings").evaluate((e: any) => { e.locale = {language: "es"}; });
  await expect.poll(async () => (await sent(got, "get")).map((m) => m.language)).toEqual(["en", "es"]);
});

for (const [what, press] of [["checked", null], ["planned", "settings_preview"], ["saved", "settings_save"]] as const) {
  test(`a zone removed elsewhere while it is typed on, then ${what}: the list, and it is said`, async ({page}) => {
    const one = {...S.list, zones: S.list.zones.slice(0, 1)};
    const got = await open(page, "en", scene("en", "planned"), {path: "/settings/zones/verge", answers: {
      get: [{...S.zone, page: {...S.zone.page, zone: "verge"}}, one], check: [press ? {problems: [], says: []} : GONE], preview: [GONE], save: [GONE]}});
    await type(page, "name", "Verge 2");
    await expect.poll(async () => (await sent(got, "check")).length).toBe(1);
    if (press) await button(page, press).click();
    await expect.poll(() => at(page)).toBe(ZONES);
    await expect.poll(() => page.evaluate(() => (window as any).toasts)).toEqual([W["page.settings_zone_gone"]]);
    await expect(links(page, "sprink-o-matic-settings")).toHaveText(["Lawn", W["page.settings_zone_add"]]);
    await expect(banner(page)).toHaveCount(0);
    await expect(dot(page)).toHaveCount(0);                                              // nothing typed is left to save
  });
}

test("a zone found gone by a save after its page was left leaves nothing to save either", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/zones/verge",
                                                  answers: {get: [S.zone, S.tank], save: [{...GONE, wait: 400}]}});
  await type(page, "name", "Verge 2");
  await expect(dot(page)).toHaveCount(1);
  await button(page, "settings_save").click();
  await page.evaluate((to) => (window as any).navigate(to), TANK);
  await expect(setting(page, "tank_reserve_l")).toBeVisible();
  await expect(dot(page)).toHaveCount(0);
  expect(await at(page)).toBe(TANK);
});

test("a page that isn't found and is no zone's still says why", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings/tank", answers: {get: [{code: "not_found", message: "Gone"}]}});
  await expect(banner(page)).toContainText("Gone");
  expect(await at(page)).toBe(TANK);
});

for (const [what, value, marks] of [["stored", 77, 0], ["not stored", 60, 1]] as const) {
  test(`a save with no answer that was ${what}: left before the return, its page's mark is right`, async ({page}) => {
    const its = stored({tank_reserve_l: value}, "new");
    const got = await tank(page, {answers: {save: [LOST], get: [S.tank, S.list, its, its, S.list]}});
    await type(page, "tank_reserve_l", "77");
    await button(page, "settings_save").click();
    await expect(banner(page)).toHaveText(NO_ANSWER);
    await connection(page, "disconnected");
    await button(page, "back").click();
    await expect(dot(page)).toHaveCount(1);
    await connection(page, "ready");
    await expect.poll(async () => (await sent(got, "get")).map((m) => m.page)).toEqual(["tank", undefined, "tank"]);
    await expect(entry(page, S.tank.page.title)).toBeVisible();
    await expect(dot(page)).toHaveCount(marks);
    await expect(entry(page, S.tank.page.title).getByText(W["page.settings_unsaved"])).toHaveCount(marks);
    await tankLink(page).click();
    await expect(setting(page, "tank_reserve_l").getByRole("textbox")).toHaveValue("77");
    await button(page, "back").click();
    await expect(tankLink(page)).toBeVisible();
    expect((await sent(got, "get")).slice(3).map((m) => m.page)).toEqual(["tank", undefined]);        // it is known now
  });
}

for (const [where, back] of [["on its page", false], ["from the list", true]] as const) {
  test(`a new zone stored with no answer is that zone once back, ${where}: nothing is left to add twice`, async ({page}) => {
    const three = {...S.list, zones: [...S.list.zones, {key: "zone_1", name: "Pots"}]};
    const its = {...S.zone, zones: three.zones, page: {...S.zone.page, zone: "zone_1"}};
    await open(page, "en", scene("en", "planned"), {path: "/settings/zones/new-zone", answers: {
      get: [S.zones, ...(back ? [three] : [{...S.zones, zones: three.zones}, its])], save: [LOST]}});
    await setting(page, "name").getByRole("textbox").fill("Pots");
    await button(page, "settings_save").click();
    await expect(banner(page)).toHaveText(NO_ANSWER);
    await connection(page, "disconnected");
    if (back) await button(page, "back").click();
    await expect(dot(page)).toHaveCount(1);
    const long = await page.evaluate(() => history.length);
    await connection(page, "ready");
    await expect(dot(page)).toHaveCount(0);
    await expect.poll(() => at(page)).toBe(back ? ZONES : `${ZONES}/zone_1`);
    expect(await page.evaluate(() => history.length)).toBe(long);
    await expect(banner(page)).toHaveCount(0);
  });
}

test("a new zone that wasn't stored is still there to add", async ({page}) => {
  const got = await open(page, "en", scene("en", "planned"), {path: "/settings/zones/new-zone", answers: {get: [S.zones], save: [LOST]}});
  await setting(page, "name").getByRole("textbox").fill("Pots");
  await button(page, "settings_save").click();
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await away(page);
  await expect.poll(async () => (await sent(got, "get")).length).toBe(2);
  await expect(setting(page, "name").getByRole("textbox")).toHaveValue("Pots");
  await expect(banner(page)).toHaveText(NO_ANSWER);
  await expect(button(page, "settings_save")).toBeEnabled();
});
