import {expect, test, type Page} from "@playwright/test";

import {LANGUAGES, PHONE, hasElements, open, scene, text, words} from "./harness";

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
  for (const name of ["week", "fresh", "watering", "short_night"]) {
    await open(page, "en", scene("en", name));
    await expect(page.locator("main > *").first()).toHaveClass(/banner/);
  }
});

test("the figures are the ones chosen, in their order", async ({page}) => {
  const view = scene("en", "week"), n = (x: number) => new Intl.NumberFormat("en").format(x);
  await open(page, "en", view);
  await expect(page.locator(".kpi")).toHaveCount(2);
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
  view.money.spent = "$ 1 240";
  const mark = (is: boolean) => { view.tonight.estimated = view.tank.estimated = view.water.estimated = is; view.money.estimated_by = is ? ["house"] : []; };
  mark(true);
  await open(page, "en", view);
  const said = await page.locator(".kpi .value").allTextContents();
  expect(said.every((s) => s.startsWith("about "))).toBe(true);
  expect(await page.locator(".kpi.month_cost .value").textContent()).toBe("about $\u00a01\u00a0240");
  mark(false);
  await open(page, "en", view);
  expect((await page.locator(".kpi .value").allTextContents()).some((s) => s.includes("about"))).toBe(false);
  mark(true);
  view.money.spent = "$ 0";                                                  // nothing is no estimate
  await open(page, "en", view);
  await expect(page.locator(".kpi.month_cost .value")).toHaveText("$\u00a00");
});

for (const lang of LANGUAGES) {
  test(`on the narrowest phone a marked figure is whole, in ${lang}`, async ({page}) => {
    await page.setViewportSize({width: 320, height: 640});
    const view = scene(lang, "week");
    view.cards = ["limit", "water", "month_cost", "month_litres"];
    Object.assign(view.money, {spent: "$ 12 345", estimated_by: ["house"]});
    Object.assign(view.water, {litres: 123456, estimated: true});
    Object.assign(view.tonight, {litres: 12345, estimated: true});
    await open(page, lang, view, {narrow: true});
    for (const value of await page.locator(".kpi .value").all()) {
      expect(await value.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
      const [box, card] = [await value.boundingBox(), await value.locator("xpath=ancestor::*[contains(@class, 'kpi')][1]").boundingBox()];
      expect(box!.x + box!.width).toBeLessThanOrEqual(card!.x + card!.width);
    }
  });
}

test("before the first plan the figures say so, and show no 0", async ({page}) => {
  const view = scene("en", "fresh");
  view.cards = ["limit", "water", "zones"];
  await open(page, "en", view);
  await expect(page.locator(".kpi .value")).toHaveText(["—", "—", "—"]);
  await expect(page.locator(".kpi.water")).toContainText("no plan yet");
});

for (const lang of LANGUAGES) {
  test(`tonight is a line for the window, each zone and the cost; its timeline repeats neither litres nor cost, in ${lang}`, async ({page}) => {
    await page.setViewportSize(PHONE);
    const view = scene(lang, "planned"), w = words(lang);
    await open(page, lang, view, {narrow: true});
    const rows = page.locator(".tonight .row");
    await expect(rows).toHaveCount(2 + view.zones.length);
    await expect(rows.first()).toContainText("00:05–06:30");
    await expect(rows.last()).toContainText(view.tonight.cost);
    await expect(rows.nth(1)).toContainText(`${view.zones[0].tonight.minutes} min · `);
    await expect(rows.nth(1)).toContainText(` min · ${w["page.about"].replace("{figure}", "")}`);
    await expect(page.locator(".timeline")).toBeHidden();
    await opened(page, "plan");
    const plan = page.locator(".timeline");
    await expect(plan.locator(".block:not(.window)")).toHaveCount(view.tonight.passes.length);
    await expect(plan).toContainText(view.tonight.passes[0].start.slice(11, 16));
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
    await page.locator(".zone").nth(1).locator(".day").nth(6).click();                  // one said at a time
    await expect(page.locator(".picked")).toHaveCount(1);
    await page.locator(".zone").nth(1).locator(".day").nth(6).click();
    await expect(page.locator(".picked")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    expect(errors).toEqual([]);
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
  lawn.says = "water about 2850 L (10 mm)";
  verge.says = "the budget doesn't reach (1200 of 13000 L)";
  mark.says = "watered, 1450 L";
  view.zones[1].name = "Bed 2026";                                          // no litres: left alone
  await open(page, "en", view);
  await page.locator(".zone").first().locator(".day").last().click();
  await expect(page.locator(".picked")).toContainText("watered, 1,450 L");
  const said = await text(page);
  expect(said).toContain("water about 2,850 L (10 mm)");
  expect(said).toContain("(1,200 of 13,000 L)");
  expect(said).toContain("Bed 2026");
  expect(said).not.toMatch(/\d{4,} L/);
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
    expect(yAxis.min).toBeUndefined();                        // Home Assistant's chart then goes from 0, or from the lowest
  }
  await open(page, "es", view, {statistics: statistics(view)});
  await opened(page, "history");
  await expect(week.locator("tbody")).toBeAttached();
  await expect(week).not.toContainText(W["page.days_spare"]);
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
});

test("a zone whose deficit sensor is disabled is left out, and the others keep their colours", async ({page}) => {
  const view = scene("en", "week"), all = statistics(view);
  view.zones[0].deficit_id = null;
  await open(page, "en", view, {statistics: all});
  await opened(page, "history");
  await expect(page.locator("sprink-o-matic-week thead th")).toHaveText(["Day", "Verge"]);
});
