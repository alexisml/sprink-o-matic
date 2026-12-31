import {readFileSync} from "node:fs";
import {join} from "node:path";
import {expect, test, type Page} from "@playwright/test";

import {money, number, time, written, type Locale} from "../src/format";
import {FIXTURES, LANGUAGES, LOST, PHONE, alerts, connection, hasElements, open, profile, scene, text, words} from "./harness";

// Home at a glance (D-73): the banner, the figures, the night's lines and timeline, and each zone's last days.

const opened = (page: Page, name: string) => page.locator(`.${name}`).locator("summary, [role=button]").first().click();

/** The contrast of a colour as the browser computed it ("rgb(…)" or "color(srgb …)") with a background of 0 to 255. */
function contrast(colour: string, on: number[]): number {
  const scale = colour.startsWith("color(") ? 1 : 255;
  const light = (c: number[]) => c.map((x) => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)
    .reduce((sum, x, i) => sum + x * [0.2126, 0.7152, 0.0722][i], 0);
  const [a, b] = [light(colour.match(/[\d.]+/g)!.slice(0, 3).map((x) => Number(x) / scale)), light(on.map((x) => x / 255))];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

for (const lang of LANGUAGES) {
  test(`one colour, one meaning: the zone's bar and the banner take it, with the words beside, in ${lang}`, async ({page}) => {
    const colours: Record<string, Set<string>> = {good: new Set(), wait: new Set(), bad: new Set(), off: new Set()};
    for (const [name, banner, bars] of [["week", "good", ["wait", "good"]], ["held", "wait", ["wait", "good"]],
                                        ["wont_water", "bad", ["bad", "good"]], ["off", "off", ["off", "off"]]] as const) {
      const view = scene(lang, name);
      await open(page, lang, view);
      await expect(page.locator(`.banner.${banner}`)).toContainText(view.banner.title);
      colours[banner].add(await page.locator(".disc").evaluate((e) => getComputedStyle(e).color));
      for (const [i, tone] of bars.entries()) {
        const zone = page.locator(".zone").nth(i);
        colours[tone].add(await zone.locator(".bar > span").evaluate((e) => getComputedStyle(e).backgroundColor));
        await expect(zone.locator(".state")).toHaveText(view.zones[i].state.says);
      }
    }
    expect(new Set(Object.values(colours).flatMap((c) => [...c])).size).toBe(4);        // one each, and none shared
    for (const [tone, [colour]] of Object.entries(colours)) {
      expect(contrast(colour, [255, 255, 255]), tone).toBeGreaterThanOrEqual(3);         // a mark on the light theme's card
    }
  });
}

test("the banner is the first thing on Home, in every scene", async ({page}) => {
  for (const name of ["week", "fresh", "watering", "short_night", "wont_water"]) {
    await open(page, "en", scene("en", name));
    await expect(page.locator("main > *").first()).toHaveClass(/banner/);
    await expect(page.locator(".banner h2")).toHaveCount(1);
    await expect(page.locator(".banner").getByRole(scene("en", name).banner.tone === "bad" ? "alert" : "status")).toBeVisible();
  }
});

test("the figures are the ones chosen, in their order", async ({page}) => {
  const view = scene("en", "week"), n = (x: number) => number(x, profile("en"));
  await open(page, "en", view);
  await expect(page.locator(".kpi")).toHaveCount(4);
  await expect(page.locator(".kpi.limit .value")).toHaveText(`${n(view.tonight.limit.room_l)} L`);
  await expect(page.locator(".kpi.limit")).toContainText(view.tonight.limit.by);
  await expect(page.locator(".kpi.water .value")).toHaveText(`about ${n(view.tonight.litres)} L`);
  view.cards = ["zones", "tank", "month_cost", "month_litres"];
  view.tank.estimated = view.money.estimated = view.water.estimated = true;
  await open(page, "en", view);
  await expect(page.locator(".kpi .value")).toHaveText(["1", `about ${n(view.tank.level_l)} L`,
    `about ${view.money.spent.replaceAll(" ", "\u00a0")}`, `about ${n(view.water.litres)} L`]);
  await expect(page.locator(".kpi.zones")).toContainText("of 2");
});

for (const lang of LANGUAGES) {
  test(`the last rain and the last watering are figures, and each zone has its own, in ${lang}`, async ({page}) => {
    const w = words(lang);
    for (const name of ["rained", "held", "fresh"]) {
      const view = scene(lang, name);
      await open(page, lang, view);
      for (const which of ["last_rain", "last_watering"] as const) {
        const lines = page.locator(`.kpi.${which} p`), {value, under} = view.last[which];
        await expect(lines).toHaveText([w[`page.figure.${which}`], value, under]);
      }
      await expect(page.locator(".zone .last-watering")).toHaveText(view.zones.map((z: any) => z.last_watering));
      await expect(page.locator(".zone .last-watering").first()).toBeVisible();                   // not folded away
    }
  });

  test(`the water is called planned only while it is a plan, in ${lang}`, async ({page}) => {
    const w = words(lang), kpi = page.locator(".kpi.water"), name = kpi.locator("p").first();
    await open(page, lang, scene(lang, "week"));
    await expect(name).toHaveText(w["page.figure.water"]);
    await open(page, lang, scene(lang, "watering"));                         // the night runs: what it has given
    await expect(name).toHaveText(w["page.figure_water_given"]);
    await expect(kpi).toContainText(w["page.figure_so_far"]);
    await open(page, lang, scene(lang, "short_night"));                      // it is over
    await expect(name).toHaveText(w["page.figure.water"]);
    await open(page, lang, scene(lang, "fresh"));
    await expect(name).toHaveText(w["page.figure.water"]);
    await expect(kpi).toContainText(w["page.figure_no_plan"]);
  });

  test(`over each zone's marks, how many days they are, and it isn't said again under them, in ${lang}`, async ({page}) => {
    const w = words(lang), view = scene(lang, "week");
    const said = (n: number) => w["page.days"].replace("{days}", String(n));
    await open(page, lang, view, {statistics: statistics(view)});
    await expect(page.getByText(said(7), {exact: true})).toHaveCount(view.zones.length);
    await expect(page.getByRole("group", {name: `Lawn: ${said(7)}`})).toBeVisible();
    await expect(page.locator(".history").first()).not.toContainText("7");
    for (const z of view.zones) z.days = z.days.slice(2);                    // the row's own length, not a number in a text
    const {asked} = await open(page, lang, view, {statistics: statistics(view)});
    await expect(page.getByText(said(5), {exact: true})).toHaveCount(view.zones.length);
    await opened(page, "history");                                           // and the chart's sentence and reach are the row's
    await expect(page.locator("sprink-o-matic-week")).toContainText(w["page.days_chart"].replace("{days}", "5"));
    const [ask] = (await asked()).filter((m: any) => m.type === "recorder/statistics_during_period");
    expect((Date.now() - Date.parse(ask.start_time)) / 86_400_000).toBeCloseTo(5, 2);
  });
}

test("a figure worked out from an estimate says so, and a sum of money stays on one line", async ({page}) => {
  const view = scene("en", "week");
  view.cards = ["water", "tank", "month_cost", "month_litres"];
  view.money.spent = money(1240, profile("es"));
  const mark = (is: boolean) => { view.tonight.estimated = view.tank.estimated = view.water.estimated = is; view.money.estimated_by = is ? ["house"] : []; };
  mark(true);
  await open(page, "en", view);
  const said = await page.locator(".kpi .value").allTextContents();
  expect(said.every((s) => s.startsWith("about "))).toBe(true);
  expect(await page.locator(".kpi.month_cost .value").textContent()).toBe("about 1240,00\u00a0€");
  mark(false);
  await open(page, "en", view);
  expect((await page.locator(".kpi .value").allTextContents()).some((s) => s.includes("about"))).toBe(false);
  mark(true);
  view.money.spent = "€0.00";                                                 // nothing is no estimate
  await open(page, "en", view);
  await expect(page.locator(".kpi.month_cost .value")).toHaveText("€0.00");
});

for (const lang of LANGUAGES) {
  test(`on the narrowest phone a marked figure is whole, in ${lang}`, async ({page}) => {
    await page.setViewportSize({width: 320, height: 640});
    const view = scene(lang, "week");
    const sum = money(12345, profile(lang, {currency: "UYU"}));
    view.cards = ["limit", "water", "month_cost", "month_litres"];
    Object.assign(view.money, {spent: sum, estimated_by: ["house"]});
    Object.assign(view.water, {litres: 123456, estimated: true});
    Object.assign(view.tonight, {litres: 12345, estimated: true});
    await open(page, lang, view, {narrow: true});
    const wide = scene(lang, "held"), also = page.locator(".kpi .value");
    const fits = async () => { for (const value of await also.all()) {
      expect(await value.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
      const [box, card] = [await value.boundingBox(), await value.locator("xpath=ancestor::*[contains(@class, 'kpi')][1]").boundingBox()];
      expect(box!.x + box!.width).toBeLessThanOrEqual(card!.x + card!.width);
    } };
    await fits();
    const lines = await page.locator(".kpi.month_cost .value").evaluate((e, of) => {
      const text = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), range = document.createRange();
      while (text.nextNode() && !text.currentNode.textContent!.includes(of));
      const from = text.currentNode.textContent!.indexOf(of);
      range.setStart(text.currentNode, from);
      range.setEnd(text.currentNode, from + of.length);
      return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size;
    }, sum);
    expect(lines, "the sum on one line, its currency too").toBe(1);
    await open(page, lang, wide, {narrow: true});
    await fits();
  });
}

test("the line under each figure says what it is out of, or why there is none", async ({page}) => {
  const view = scene("en", "week"), under = page.locator(".kpi p:last-child");
  view.cards = ["limit", "water", "zones", "tank"];
  view.zones[1].tonight = null;                                              // a zone the night knows nothing of
  await open(page, "en", view);
  await expect(under).toHaveText([`${view.tonight.limit.by} · about 199 min`, "120 min", "of 2", "of 2,000 L"]);
  await expect(page.locator(".kpi .value")).toHaveText(["4,964 L", "about 3,000 L", "1", "about 1,468 L"]);
  await expect(page.locator(".kpi p:first-child")).toHaveText(["What limits tonight", "Water planned for tonight", "Zones tonight", "Tank"]);
  await expect(page.locator(".kpi h2")).toHaveCount(0);
  view.cards = ["limit", "water", "month_cost", "zones"];
  view.zones[1].tonight = view.zones[0].tonight;
  view.tonight.limit.room_min = view.tonight.minutes = null;
  view.tonight.under_way = true;                                             // it is the water's title alone that changes
  await open(page, "en", view);
  await expect(under).toHaveText([view.tonight.limit.by, "given so far", `of ${view.money.cap}`, "of 2"]);
  await expect(page.locator(".kpi.zones .value")).toHaveText("2");
  await expect(page.locator(".kpi.limit p").first()).toHaveText("What limits tonight");
  Object.assign(view.tonight, {under_way: false});
  Object.assign(view.tonight.limit, {room_l: null, off: "no limit is set"});
  view.money.cap = null;
  await open(page, "en", view);
  await expect(under).toHaveText(["no limit is set", "0 min", "spent, with no limit", "of 2"]);
  await expect(page.locator(".kpi.limit .value")).toHaveText(view.tonight.limit.by);
  view.tonight.limit.off = null;
  await open(page, "en", view);
  await expect(under.first()).toHaveText("");
});

test("before the first plan the figures say so, and show no 0", async ({page}) => {
  const view = scene("en", "fresh");
  view.cards = ["limit", "water", "zones"];
  await open(page, "en", view);
  await expect(page.locator(".kpi .value")).toHaveText(["—", "—", "—"]);
  await expect(page.locator(".kpi.water")).toContainText("no plan yet");
  view.tonight = null;                                                       // nor when there is no night to show at all
  const {errors} = await open(page, "en", view);
  await expect(page.locator(".kpi .value")).toHaveText(["—", "—", "—"]);
  expect(errors).toEqual([]);
});

for (const lang of LANGUAGES) {
  test(`tonight is a line for the window, each zone and the cost; its timeline repeats neither litres nor cost, in ${lang}`, async ({page}) => {
    await page.setViewportSize(PHONE);
    const view = scene(lang, "planned"), w = words(lang);
    await open(page, lang, view, {narrow: true});
    const rows = page.locator(".tonight .row");
    await expect(rows).toHaveCount(2 + view.zones.length);
    await expect(rows.first()).toContainText(["00:05", "06:30"].map((at) => time(at, profile(lang))).join("–"));
    await expect(rows.last()).toContainText(view.tonight.cost);
    await expect(rows.nth(1)).toContainText(`${view.zones[0].tonight.minutes} min · `);
    await expect(rows.nth(1)).toContainText(` min · ${w["page.about"].replace("{figure}", "")}`);
    await expect(page.locator(".timeline")).toBeHidden();
    await opened(page, "plan");
    const plan = page.locator(".timeline");
    await expect(plan.locator(".block:not(.window)")).toHaveCount(view.tonight.passes.length);
    await expect(plan).toContainText(time(view.tonight.passes[0].start, profile(lang)));
    await expect(plan).not.toContainText(/\d L\b/);
    await expect(plan).not.toContainText(view.tonight.cost);
    const [window, first] = [await plan.locator(".block.window").boundingBox(), await plan.locator(".block:not(.window)").first().boundingBox()];
    expect(first!.x).toBeGreaterThanOrEqual(window!.x - 1);
    expect(first!.x + first!.width).toBeLessThanOrEqual(window!.x + window!.width + 1);
  });
}

test("while the night runs the timeline has the watering that runs and the time it is", async ({page}) => {
  await open(page, "en", scene("en", "watering"));
  await opened(page, "plan");
  await expect(page.locator(".block.running")).toHaveCount(1);
  await expect(page.locator(".now-line").first()).toBeVisible();
  await expect(page.locator(".timeline")).toContainText("(now)");
  await expect(page.locator(".timeline")).toContainText(words("en")["page.plan_so_far"]);
});

test("waterings one after the other are one time in words, and a block each", async ({page}) => {
  const view = scene("en", "week"), at = (hm: string) => `2026-01-13T${hm}-03:00`;
  view.tonight.passes = [["00:05", "00:19"], ["00:19", "00:33"], ["01:00", "01:14"]].map(([a, b]) => (
    {zone: "lawn", start: at(a), end: at(b), now: false}));
  await open(page, "en", view);
  await opened(page, "plan");
  await expect(page.locator(".timeline")).toContainText("Lawn 00:05–00:33, 01:00–01:14");
  await expect(page.locator(".block:not(.window)")).toHaveCount(3);
});

/** The timeline's marks as [left, width] in percent, a lane each: the window's, then the zones'. */
const lanes = (page: Page) => page.locator(".timeline .lane").evaluateAll((all) => all.map((lane) =>
  [...lane.querySelectorAll(".block")].map((b) => [b.className.trim(), ...b.getAttribute("style")!.match(/[\d.]+(?=%)/g)!.map(Number)])));
const lefts = (page: Page, what: string) => page.locator(what).evaluateAll((all) => all.map((e) => Number(e.getAttribute("style")!.match(/[\d.]+(?=%)/)![0])));

test("everything on the timeline is at its hour, from the first thing on it to the last", async ({page}) => {
  const view = scene("en", "week"), n = view.tonight;
  const at = (hm: string) => `2026-01-${hm >= "12" ? 12 : 13}T${hm}-03:00`;
  const pass = (zone: string, start: string, end: string, now = false) => ({zone, start: at(start), end: at(end), now});
  const drawn = async () => { await open(page, "en", view); await opened(page, "plan"); };
  n.window = {...n.window, start: at("22:00"), end: at("05:00")};
  n.passes = [pass("lawn", "23:00", "00:00"), pass("verge", "20:00", "21:00"), pass("lawn", "05:00", "06:00"), pass("gone", "02:00", "02:30")];
  await drawn();                                                             // ten hours, neither end the window's
  expect(await lanes(page)).toEqual([[["block window", 20, 70]], [["block", 30, 10], ["block", 90, 10]], [["block", 0, 10]], [["block", 60, 5]]]);
  await expect(page.locator(".timeline p")).toHaveText(["Watering window 22:00–05:00", "Lawn 23:00–00:00, 05:00–06:00",
                                                       "Verge 20:00–21:00", "gone 02:00–02:30"]);
  await expect(page.locator(".hours span")).toHaveText(["20", "22", "0", "2", "4", "6"]);
  expect(await lefts(page, ".hours span")).toEqual([0, 20, 40, 60, 80, 100]);
  expect(await lefts(page, ".timeline .lane:nth-of-type(1) i")).toEqual([0, 20, 40, 60, 80, 100]);

  n.passes = [pass("verge", "20:30", "21:30"), pass("lawn", "05:30", "06:30", true)];        // from half past
  n.under_way = true;
  for (const [now, left] of [["01:30", 50], ["19:00", 0], ["08:00", 100]] as const) {
    view.at = at(now);
    await drawn();
    await expect(page.locator(".hours span")).toHaveText(["22", "0", "2", "4", "6"]);
    expect(await lefts(page, ".hours span")).toEqual([15, 35, 55, 75, 95]);
    expect(await lanes(page)).toEqual([[["block window", 15, 70]], [["block", 0, 10]], [["block running good", 90, 10]]]);
    expect(await lefts(page, ".now-line")).toEqual([left, left, left]);
  }
});

test("a night with nothing to draw says that nothing is watered", async ({page}) => {
  const view = scene("en", "week"), n = view.tonight;
  n.passes = [];
  for (const [window, running] of [[n.window, false], [null, true]]) {
    Object.assign(n, {window, under_way: running});
    await open(page, "en", view);
    await opened(page, "plan");
    await expect(page.locator(".plan")).toContainText("No watering in this night.");
    await expect(page.locator(".timeline")).toHaveCount(0);
  }
});

test("the timeline's hours are the wall clock's, and left out on the night the clocks change", async ({page}) => {
  const view = scene("en", "planned");
  await open(page, "en", view);
  await opened(page, "plan");
  await expect(page.locator(".hours span")).toHaveText(["2", "4", "6"]);
  view.tonight.window.end = view.tonight.window.end.replace("-03:00", "-02:00");
  await open(page, "en", view);
  await opened(page, "plan");
  await expect(page.locator(".hours span")).toHaveCount(0);
});

for (const lang of LANGUAGES) {
  test(`a zone's week: seven marks, each said in full for a screen reader and by a press, in ${lang}`, async ({page}) => {
    await page.setViewportSize({width: 320, height: 640});
    const view = scene(lang, "week");
    const {errors} = await open(page, lang, view, {narrow: true});
    const days = page.locator(".zone").first().locator(".day");
    await expect(days).toHaveCount(7);
    const kinds = view.zones[0].days.map((d: any) => d.kind);
    expect(new Set(kinds)).toEqual(new Set(["none", "problem", "waited", "paused", "rained", "watered"]));
    for (const [i, d] of view.zones[0].days.entries()) {
      await expect(days.nth(i)).toHaveAccessibleName(new RegExp(d.says.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
      const box = await days.nth(i).boundingBox();
      expect(box!.height).toBeGreaterThanOrEqual(44);
    }
    await expect(page.locator(".picked")).toHaveCount(0);
    await days.nth(2).click();
    await expect(page.locator(".picked")).toContainText(view.zones[0].days[2].says);
    await expect(days.nth(2)).toHaveAttribute("aria-pressed", "true");
    await expect(page.locator('.day[aria-pressed="false"]')).toHaveCount(13);
    if (lang === "en") await expect(days).toHaveText(["T", "W", "T", "F", "S", "S", "M"]);
    await page.locator(".zone").nth(1).locator(".day").nth(6).click();                  // one said at a time
    await expect(page.locator(".picked")).toHaveCount(1);
    await page.locator(".zone").nth(1).locator(".day").nth(6).click();
    await expect(page.locator(".picked")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    expect(errors).toEqual([]);
  });
}

for (const [lang, says] of [["en", "3 mm to spare"], ["es", "Sobran 3 mm"]] as const) {
  test(`a zone with more water than it needs says how much it has to spare, with no minus, in ${lang}`, async ({page}) => {
    await open(page, lang, scene(lang, "rained"));
    const [short, spare] = await page.locator(".zone .deficit").all();
    await expect(short).toHaveText(lang === "en" ? "Deficit 5 of 9 mm" : "Déficit 5 de 9 mm");
    expect(await spare.innerText()).toBe(says);                                            // as read: it opens a line
    await expect(page.locator(".zone").nth(1).getByRole("meter")).toHaveAccessibleName(`Verge: ${says[0].toLowerCase()}${says.slice(1)}`);
    await expect(page.locator("main")).not.toContainText(/[-−]\s?\d+([.,]\d+)? mm/);
  });
}

test("a day's sentence shows beside its mark by a pointer and by the keyboard's focus, and a press goes on as before", async ({page}) => {
  const view = scene("es", "week"), {errors} = await open(page, "es", view);
  const days = page.locator(".zone").first().locator(".day"), beside = page.locator("ha-tooltip[open]");
  const says = view.zones[0].days.map((d: any) => d.says);
  if (!hasElements()) {                                                               // what is left is the browser's own
    for (const [i, s] of says.entries()) await expect(page.locator(".week .told").nth(i)).toHaveAttribute("title", new RegExp(`${s}$`));
    return;
  }
  await expect(page.locator(".week [title]")).toHaveCount(0);                                              // not said twice
  await days.nth(2).hover();
  await expect(beside).toHaveText(new RegExp(`${says[2]}$`));
  await expect(page.locator(".picked")).toHaveCount(0);
  await days.nth(2).click();
  await expect(beside).toHaveCount(0);
  await expect(page.locator(".picked")).toContainText(says[2]);
  await page.mouse.move(0, 0);
  await days.nth(2).evaluate((e: HTMLElement) => e.blur());
  await days.nth(1).focus();
  await expect(beside).toHaveCount(1);
  await page.keyboard.press("Enter");
  await expect(page.locator(".picked")).toContainText(says[1]);
  expect(errors).toEqual([]);
});

test("one number format: the litres in the integration's sentences are as the page's own", async ({page}) => {
  const view = scene("en", "watering");
  const [lawn, verge] = view.zones.map((z: any) => z.tonight), [mark] = view.zones[0].days.slice(-1);
  lawn.says = "water about ⟦n:2850⟧ L (⟦n:10⟧ mm)";                         // as the integration sends them
  verge.says = "the budget doesn't reach (⟦n:1200⟧ of ⟦n:13000⟧ L)";
  mark.says = "watered, ⟦n:1450⟧ L";
  view.zones[1].name = "Bed 2026";                                          // no figure: left alone
  await open(page, "en", view);
  await page.locator(".zone").first().locator(".day").last().click();
  await expect(page.locator(".picked")).toContainText("watered, 1,450 L");
  const said = await text(page);
  expect(said).toContain("water about 2,850 L (10 mm)");
  expect(said).toContain("(1,200 of 13,000 L)");
  expect(said).toContain("Bed 2026");
  expect(said).not.toMatch(/\d{4,} L/);
});

test("numbers, money and hours are as the user's profile has them, and change with it on an open page", async ({page}) => {
  const view = JSON.parse(readFileSync(join(FIXTURES, "es", "planned.json"), "utf-8"));       // as the integration sends it
  view.cards = ["water", "month_cost"];
  view.tonight.litres = 12345;
  const said = async (chosen: Partial<Locale>) => {
    const l = profile("es", chosen), at = (iso: string) => time(iso, l), {window} = view.tonight;
    await expect(page.locator(".kpi.water .value")).toContainText(`${number(12345, l)} L`);
    await expect(page.locator(".kpi.month_cost .value")).toContainText(written(view.money.spent, l));
    await expect(page.locator(".tonight .row").first()).toContainText(`${at(window.start)}–${at(window.end)}`);
    expect(await text(page)).not.toMatch(/[⟦⟧]/);
  };
  const euros = {number_format: "comma_decimal", time_format: "12"}, pesos = {number_format: "decimal_comma", time_format: "24", currency: "UYU"};
  const {asked} = await open(page, "es", view, {chosen: euros});
  await said(euros);
  await expect(page.locator(".kpi.water .value")).toContainText("12,345 L");
  await page.evaluate(({currency, ...chosen}) => { const p = document.querySelector("sprink-o-matic-panel") as any;
    p.hass = {...p.hass, locale: {...p.hass.locale, ...chosen}, config: {...p.hass.config, currency}}; }, pesos);
  await said(pesos);
  await expect(page.locator(".kpi.water .value")).toContainText("12.345 L");
  const subscribed = async () => (await asked()).filter((m: any) => m.type === "sprink_o_matic/subscribe").length;
  expect(await subscribed()).toBe(2);
  await page.evaluate(() => { const p = document.querySelector("sprink-o-matic-panel") as any; p.hass = {...p.hass, locale: {...p.hass.locale}}; });
  await said(pesos);
  expect(await subscribed()).toBe(2);                                                    // the same profile: nothing is asked again
});

test("what a person opened stays open while the figures change under it", async ({page}) => {
  const view = scene("en", "week");
  await open(page, "en", view);
  await opened(page, "plan");
  await opened(page, "zone-more");
  await page.evaluate((v) => (window as any).push(v), {...view, at: "2026-01-12T20:01:00-03:00"});
  await page.locator(".day").first().click();
  await expect(page.locator(".picked")).toBeVisible();
  await expect(page.locator(".timeline")).toBeVisible();
  await expect(page.locator(".zone .weight").first()).toBeVisible();
});

/** A week of hourly figures: *Lawn* rises to its limit, *Verge* stays low. */
function statistics(view: any) {
  const now = Date.now(), hours = Array.from({length: 7 * 24}, (_, i) => now - (7 * 24 - i) * 3_600_000);
  return Object.fromEntries(view.zones.map((z: any, i: number) => [z.deficit_id, hours.map((start, h) => (
    {start, end: start + 3_600_000, mean: i ? 1 : z.due_mm * h / 167}))]));
}

test("the chart is read only once opened, from Home Assistant's own statistics", async ({page}) => {
  const view = scene("en", "week");
  const {asked, errors} = await open(page, "en", view, {statistics: statistics(view)});
  const reads = async () => (await asked()).filter((m: any) => m.type === "recorder/statistics_during_period");
  expect(await reads()).toHaveLength(0);
  await opened(page, "history");
  const week = page.locator("sprink-o-matic-week");
  await expect(week.locator("tbody tr").last()).toContainText("100%");
  const [ask] = await reads();
  expect(ask.statistic_ids).toEqual(view.zones.map((z: any) => z.deficit_id));
  expect(ask).toMatchObject({period: "hour", types: ["mean"]});
  if (hasElements()) {
    const [data, options] = await week.locator("ha-chart-base").evaluate((e: any) => [e.data, e.options]);
    expect(data.map((s: any) => s.name)).toEqual(["Lawn", "Verge", "Lawn, waterings", "Verge, waterings", "Needs water"]);
    expect(new Set(data.map((s: any) => s.type))).toEqual(new Set(["line"]));          // Home Assistant's has no scatter
    expect(data.at(-1).data.map((p: any) => p[1])).toEqual([100, 100]);
    expect(new Set(data.slice(0, 2).map((s: any) => s.lineStyle.type)).size).toBe(2);              // not by colour alone
    expect(options.legend.show).toBe(false);
    await expect(week.locator(".legend li")).toHaveText(["Lawn", "Verge", "Needs water"]);
  } else {
    await expect(week.locator("table")).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test("a zone with water to spare goes under 0%: nothing cuts its line, and the page says what that is", async ({page}) => {
  const view = scene("es", "week"), figures = statistics(view), W = words("es");
  figures[view.zones[1].deficit_id].forEach((r: any) => { r.mean = -view.zones[1].due_mm / 2; });
  await open(page, "es", view, {statistics: figures});
  await opened(page, "history");
  const week = page.locator("sprink-o-matic-week");
  await expect(week).toContainText(W["page.days_spare"]);
  await expect(week.locator("tbody tr").last()).toContainText("-50%");
  if (hasElements()) {
    const {yAxis} = await week.locator("ha-chart-base").evaluate((e: any) => e.options);
    expect(yAxis).toMatchObject({min: -100, max: 200});
  }
  await open(page, "es", view, {statistics: statistics(view)});
  await opened(page, "history");
  await expect(week.locator("tbody")).toBeAttached();
  await expect(week).not.toContainText(W["page.days_spare"]);
});

test("the week's chart has the simulator's scale: a zone past it is flat at the top, with a mark, and its figure real", async ({page}) => {
  const view = scene("es", "week"), figures = statistics(view), W = words("es"), {due_mm, deficit_id} = view.zones[1];
  figures[deficit_id].forEach((r: any) => { r.mean = due_mm * 2.5; });
  await open(page, "es", view, {statistics: figures});
  await opened(page, "history");
  const week = page.locator("sprink-o-matic-week");
  await expect(week.locator("tbody tr").last()).toContainText("250%");
  if (!hasElements()) return;
  const data = await week.locator("ha-chart-base").evaluate((e: any) => e.data), line = data.find((s: any) => s.id === "verge").data;
  expect(new Set(line.map((p: any) => p.slice(1).join()))).toEqual(new Set(["200,250"]));
  const past = data.filter((s: any) => /-past$/.test(s.id));
  expect(past.map((s: any) => s.data.map((d: any) => [d.value[0], d.label.formatter]))).toEqual([[[line[84][0], W["page.days_over"].replace("{percent}", "200")]]]);
  expect(past[0].data[0].label.align).toBe("center");                                    // half way through the week
});

for (const width of [320, 375, 412, 1280]) {
  test(`the chart, its legend and its words are whole inside the card at ${width} px, with many zones too`, async ({page}) => {
    await page.setViewportSize({width, height: 800});
    const view = scene("es", "week"), [lawn] = view.zones;
    view.zones.push(...[3, 4, 5, 6].map((n, i) => (
      {...lawn, key: `z${i}`, name: `Zone ${n} with a long name`, deficit_id: `sensor.z${i}`})));
    await open(page, "es", view, {narrow: width < 870, statistics: statistics(view)});
    await opened(page, "history");
    const week = page.locator("sprink-o-matic-week");
    await expect(week.locator("tbody")).toBeAttached();
    const out = await week.evaluate((e) => {
      const card = e.closest("ha-expansion-panel, details")!.getBoundingClientRect();
      return [e, ...e.shadowRoot!.querySelectorAll("p, .legend, .legend li, ha-chart-base, .scrolls")].filter((x) => {
        const b = x.getBoundingClientRect();
        return b.left < card.left || b.right > card.right || b.top < card.top || b.bottom > card.bottom;
      }).map((x) => x.className || x.localName);
    });
    expect(out).toEqual([]);
  });
}

test("with no history yet, or one that can't be read, the chart is a sentence", async ({page}) => {
  for (const [answer, says] of [[{}, words("es")["page.days_none"]], [{message: "gone"}, "gone"]] as const) {
    await open(page, "es", scene("es", "week"), {statistics: answer});
    await opened(page, "history");
    await expect(page.locator("sprink-o-matic-week")).toContainText(says);
    await expect(page.locator("sprink-o-matic-week table")).toHaveCount(0);
  }
  await expect(page.locator("sprink-o-matic-week [data-level=warning]")).toBeVisible();       // the last: it can't be read
});

test("the week's figures lost with the connection are said, and read again once it is back", async ({page}) => {
  const view = scene("en", "week"), {asked} = await open(page, "en", view, {
    answers: {"recorder/statistics_during_period": [LOST, statistics(view)]}});
  await opened(page, "history");
  const said = alerts(page, "warning", "sprink-o-matic-week");
  await expect(said).toHaveText(words("en")["page.lost_answer"]);
  const back = async () => { await connection(page, "disconnected"); await connection(page, "ready"); };
  await back();
  await expect(said).toHaveCount(0);
  await expect(page.locator("sprink-o-matic-week table")).toHaveCount(1);
  await back();                                                                    // nothing was lost: nothing to ask
  await page.waitForTimeout(100);
  expect((await asked()).filter((m: any) => m.type === "recorder/statistics_during_period")).toHaveLength(2);
});

test("with no zones the chart is that same sentence, and nothing is asked for", async ({page}) => {
  const {asked} = await open(page, "en", {...scene("en", "week"), zones: []});
  await opened(page, "history");
  await expect(page.locator("sprink-o-matic-week")).toContainText(words("en")["page.days_none"]);
  expect((await asked()).filter((m: any) => m.type === "recorder/statistics_during_period")).toEqual([]);
});

test("a day's mark has its weekday's letter as Home Assistant's language writes it: Wednesday is X in Spain alone", async ({page}) => {
  for (const [lang, letters] of [["en", "SMTWTFS"], ["es", "DLMXJVS"], ["es-419", "DLMMJVS"]] as const) {
    const view = scene(lang, "week");
    await open(page, lang, view);
    await expect(page.locator(".zone").first().locator(".day span")).toHaveText(
      view.zones[0].days.map((d: any) => letters[new Date(d.day).getUTCDay()]));
  }
});

test("a zone whose deficit sensor is disabled is left out, and the others keep their colours", async ({page}) => {
  const view = scene("en", "week"), all = statistics(view);
  view.zones[0].deficit_id = null;
  await open(page, "en", view, {statistics: all});
  await opened(page, "history");
  await expect(page.locator("sprink-o-matic-week thead th")).toHaveText(["Day", "Verge"]);
});

test.describe("the chart's parts", () => {
  test.use({timezoneId: "Asia/Tokyo"});                                      // the browser's: the days are Home Assistant's

  const HOUR = 3_600_000, noon = Date.parse("2026-01-10T12:00:00-03:00");
  /** *Lawn* and *Verge* on days that differ, and three zones more, each a line, a dot and a colour of its own. */
  function drawn() {
    const view = scene("en", "week"), [lawn, verge] = view.zones;
    const watered = (at: number, kind = "watered") => ({...lawn.days[6], kind, at: new Date(at).toISOString()});
    Object.assign(lawn, {due_mm: 10, days: [watered(noon - HOUR), watered(noon), watered(noon + 24 * HOUR), watered(noon + 25.5 * HOUR),
                                            watered(noon + 26 * HOUR, "problem"), {...lawn.days[0], kind: "watered"}]});
    Object.assign(verge, {due_mm: 5, days: []});
    const more = [3, 4, 5].map((n) => ({...verge, key: `z${n}`, name: `Zone ${n}`, deficit_id: `sensor.z${n}`}));
    const dry = {...verge, key: "none", name: "No limit", deficit_id: "sensor.none", due_mm: 0};      // no share of nothing
    const rows = (...all: [number, number | null][]) => all.map(([h, mean]) => ({start: noon + h * HOUR, mean}));
    view.zones = [lawn, verge, ...more, dry];
    return {view, statistics: {
      [lawn.deficit_id]: rows([0, 4], [1, null], [24, 5], [25, 6], [26, 7]),
      [verge.deficit_id]: rows([-24, -1], [11, 1]),                          // 23:00 there, and the next day in Tokyo
      ...Object.fromEntries([...more, dry].map((z) => [z.deficit_id, rows([24, 1])]))}};
  }

  test("each line, its dots, the limit and the axes, as Home Assistant's chart gets them", async ({page}) => {
    test.skip(!hasElements(), "drawn by Home Assistant's chart alone");
    const {view, statistics} = drawn();
    const read = async (ink: string, first: string) => {
      await open(page, "en", view, {statistics});
      await page.evaluate(([ink, first]) => {
        for (const [k, v] of [["--secondary-text-color", ink], ["--color-1", first]]) {
          if (v) document.documentElement.style.setProperty(k, ` ${v} `);
        }
      }, [ink, first]);
      await opened(page, "history");
      const chart = page.locator("sprink-o-matic-week ha-chart-base");
      await expect(chart).toBeAttached();
      return chart.evaluate((e: any) => ({data: e.data, options: {...e.options, tip: e.options.tooltip.valueFormatter(12), tick: e.options.yAxis.axisLabel.formatter(50)}, now: Date.now(),
        span: [Number(e.options.xAxis.min), Number(e.options.xAxis.max)]}));
    };
    const {data, options, span, now} = await read("#123456", "#abcdef");
    const both = ([at, percent]: number[]) => [at, percent, percent], encode = {x: 0, y: 1, tooltip: 2};       // drawn, and told
    const line = (id: string, name: string, type: string, color: string, points: number[][]) =>
      ({type: "line", id, name, showSymbol: false, data: points.map(both), encode, color, lineStyle: {width: 2, type}});
    const dots = (id: string, name: string, symbol: string, color: string, points: number[][]) =>
      ({type: "line", id: `${id}-waterings`, name: `${name}, waterings`, showSymbol: true, symbol, symbolSize: 10, color, lineStyle: {width: 0}, data: points.map(both), encode});
    const h = (hours: number) => noon + hours * HOUR, one = [[h(24), 20]];
    expect(data).toEqual([
      line("lawn", "Lawn", "solid", "#abcdef", [[h(0), 40], [h(24), 50], [h(25), 60], [h(26), 70]]),
      line("verge", "Verge", "dashed", "#4269d0", [[h(-24), -20], [h(11), 20]]),
      line("z3", "Zone 3", "dotted", "#4269d0", one), line("z4", "Zone 4", "solid", "#4269d0", one), line("z5", "Zone 5", "dashed", "#4269d0", one),
      dots("lawn", "Lawn", "circle", "#abcdef", [[h(0), 40], [h(24), 50], [h(25.5), 60]]),    // only waterings, and since the first figure
      dots("verge", "Verge", "rect", "#4269d0", []), dots("z3", "Zone 3", "triangle", "#4269d0", []),
      dots("z4", "Zone 4", "diamond", "#4269d0", []), dots("z5", "Zone 5", "circle", "#4269d0", []),
      {type: "line", id: "limit", name: "Needs water", showSymbol: false, color: "#123456", lineStyle: {width: 1.5}, data: [[span[0], 100], [expect.any(Number), 100]]},
    ]);
    expect(options).toMatchObject({
      xAxis: {type: "time"}, yAxis: {type: "value", min: -100, max: 200, interval: 100}, tooltip: {trigger: "axis"}, tip: "12%", tick: "50%",
      grid: {top: 12, left: 4, right: 12, bottom: 4, containLabel: true}});
    expect(Math.abs(now - span[1])).toBeLessThan(60_000);
    expect((span[1] - span[0]) / (24 * HOUR)).toBeCloseTo(view.zones[0].days.length, 2);
    expect((await read("", "")).data.at(-1).color).toBe("#727272");
  });

  test("the legend has each line's colour and dashes", async ({page}) => {
    test.skip(!hasElements(), "drawn by Home Assistant's chart alone");
    const {view, statistics} = drawn();
    await open(page, "en", view, {statistics});
    await opened(page, "history");
    const legend = page.locator("sprink-o-matic-week .legend");
    await expect(legend).toHaveCSS("display", "flex");
    expect(await legend.locator("line").evaluateAll((all) => all.map((e) => [e.getAttribute("style"), e.getAttribute("stroke-dasharray")]))).toEqual([
      ...["none", "7 4", "2 3", "none", "7 4"].map((d) => ["stroke:#4269d0", d]), ["stroke:var(--secondary-text-color)", "none"]]);
  });

  test("the table has the most of each of Home Assistant's days, in order, and a dash for a day without figures", async ({page}) => {
    const {view, statistics} = drawn();
    view.zones = view.zones.slice(0, 2);
    await open(page, "en", view, {statistics});
    await opened(page, "history");
    const week = page.locator("sprink-o-matic-week");
    await expect(week.locator("tbody tr")).toHaveText([/Jan 9.*—.*-20%/s, /Jan 10.*40%.*20%/s, /Jan 11.*70%.*—/s]);
    await expect(week.locator("p").first()).toHaveText(`${words("en")["page.days_chart"].replace("{days}", "6")} ${words("en")["page.days_spare"]}`);
    statistics[view.zones[1].deficit_id] = [];
    await open(page, "en", view, {statistics});
    await opened(page, "history");
    await expect(week.locator("p").first()).toHaveText(words("en")["page.days_chart"].replace("{days}", "6"));
  });

  test("a zone without its sensor isn't asked for, and until the answer it says that it is loading", async ({page}) => {
    const {view} = drawn(), [, verge] = view.zones;
    view.zones = [{...view.zones[0], deficit_id: null}, verge];
    await open(page, "en", view);
    const ids = page.evaluate(() => new Promise((asked) => {
      const panel = document.querySelector("sprink-o-matic-panel") as any;
      panel.hass = {...panel.hass, callWS: (m: any) => { asked(m.statistic_ids); return new Promise(() => {}); }};
    }));
    await opened(page, "history");
    expect(await ids).toEqual([verge.deficit_id]);
    await expect(page.locator("sprink-o-matic-week")).toContainText(words("en")["page.loading"]);
  });
});
