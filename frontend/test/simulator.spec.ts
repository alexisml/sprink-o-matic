// The simulator (F-217, D-80, D-81): past days replayed with other settings, for administrators. What the integration
// answers is recorded by tests/ha/test_panel_simulator.py: March 2027 as it is, and with changes.
import {expect, test, type Locator, type Page} from "@playwright/test";

import {number, say as fill, written} from "../src/format";
import {LANGUAGES, LOST, PANEL, PHONE, alerts, asks, connection, dialog, fixture, hasElements, link, open, profile, scene, tab, words} from "./harness";

const W = words("en");
const EN = profile("en"), S = written(fixture("simulator.en"), EN);
const t = (key: string, vars: Record<string, string | number> = {}, lang = "en") => fill(words(lang), `page.${key}`, vars, profile(lang));
const FIELDS: any[] = S.info.fields;
const LAWN = "zones.lawn.due_mm";
const MARCH = "March 1 – 31";

const view = (page: Page) => page.locator("sprink-o-matic-simulator");
const at = (page: Page) => page.evaluate(() => location.pathname);
const runs = (page: Page) => view(page).locator(".runs");                         // the table; each chart has its own
const press = (page: Page, word: string) => page.getByRole("button", {name: t(word), exact: true});
const radio = (page: Page, name: string | RegExp) => view(page).getByRole("radio", {name});
const setting = (page: Page, path: string) => view(page).locator(`.setting[data-key="${path}"]`);
const settings = (page: Page) => view(page).locator(".setting").evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset.key));
const type = (page: Page, path: string, value: string) => setting(page, path).getByRole("textbox").fill(value);
const says = (page: Page, text: string) => view(page).getByText(text, {exact: true});
const day = (page: Page, word: string) => view(page).getByLabel(t(word), {exact: true});
type Got = Awaited<ReturnType<typeof open>>;
const sent = async (got: Got, command = "simulate") => (await got.asked()).filter((m: any) => m.type === `sprink_o_matic/${command}`);

async function simulator(page: Page, opts: Parameters<typeof open>[3] = {}, lang = "en") {
  const got = await open(page, lang, scene(lang, "planned"), {path: "/simulator", ...opts});
  await expect(view(page).locator("h2").first()).toBeVisible();
  return got;
}

async function run(page: Page) {
  await press(page, "sim_run").click();
  await expect(runs(page)).toBeVisible();
}

/** The table's rows, each a list of its cells, its name first. */
const table = (page: Page) => runs(page).locator("tr").evaluateAll((all) =>
  all.map((tr) => [...tr.children].map((c) => (c.textContent ?? "").replace(/\s+/g, " ").trim())));

/** What the page asks first, with some of it otherwise. */
const info = (changes: Record<string, unknown>) => ({answers: {simulator: [{...S.info, ...changes}]}});
const dates = async (page: Page, first: string, last: string) => {
  await radio(page, new RegExp(`^${t("sim_dates")}`)).check();
  await day(page, "sim_first").fill(first);
  await day(page, "sim_last").fill(last);
};

// ---- who, and where --------------------------------------------------------------------------------------

test("only an administrator has it: for anyone else its address shows Home, and nothing is asked", async ({page}) => {
  const got = await open(page, "en", scene("en", "user"), {path: "/simulator"});
  await expect(page.locator(".zone").first()).toBeVisible();
  await expect(view(page)).toHaveCount(0);
  expect(await sent(got, "simulator")).toEqual([]);
});

test("Settings has two tabs, each with its address: Back goes from one to the other", async ({page}) => {
  await open(page, "en", scene("en", "planned"), {path: "/settings"});
  const inner = (word: string) => page.locator("main").getByRole("tab", {name: t(word), exact: true});
  await expect(inner("settings")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("main").getByRole("tablist", {name: t("settings"), exact: true})).toBeVisible();
  await inner("simulator").click();
  await expect.poll(() => at(page)).toBe(`${PANEL}/simulator`);
  await expect(inner("simulator")).toHaveAttribute("aria-selected", "true");
  await expect(view(page).locator("h2.page")).toHaveText(t("simulator"));
  await expect(tab(page, "settings")).toHaveAttribute("aria-current", "page");
  await expect(press(page, "back")).toHaveCount(0);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings`);
  await expect(inner("settings")).toHaveAttribute("aria-selected", "true");
  await inner("simulator").click();
  const long = await page.evaluate(() => history.length);
  await inner("settings").click();
  expect(await page.evaluate(() => history.length)).toBe(long);                                // up, not one more page
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings`);
  await expect(view(page)).toHaveCount(0);
  await link(page, fixture("settings.en").tank.page.title).click();                     // a page of them has the arrow, and no tabs
  await expect(press(page, "back")).toBeVisible();
  await expect(page.locator("main").getByRole("tab")).toHaveCount(0);
});

// ---- the days --------------------------------------------------------------------------------------------

test("the last two billing months are offered by name, the last one chosen", async ({page}) => {
  await simulator(page);
  const all = view(page).getByRole("radio");
  await expect(all).toHaveCount(3);
  await expect(radio(page, new RegExp(`^${MARCH}`))).toBeChecked();
  await expect(radio(page, /^February 1 – 28/)).toBeEnabled();
  await expect(radio(page, new RegExp(`^${t("sim_dates")}`))).toBeVisible();
  await expect(day(page, "sim_first")).toHaveCount(0);
});

for (const [lang, last_day, start, days, named] of [
  ["en", "2026-12-31", "2026-12-01", 31, "December 1 – 31"],
  ["en", "2027-01-03", "2026-12-01", 31, "December 1 – 31, 2026"],                  // no longer this year's
  ["en", "2027-01-14", "2026-12-10", 31, "December 10, 2026 – January 9, 2027"],     // only its start is last year's
  ["es", "2027-01-14", "2026-12-10", 31, "10 de diciembre de 2026 – 9 de enero de 2027"],
  ["en", "2026-12-20", "2026-12-10", 31, "December 10, 2026 – January 9, 2027"],     // and only its end next year's
] as const) {
  test(`${lang}: around New Year, a period is named with its years when one isn't the last day's: ${last_day}, ${named}`, async ({page}) => {
    await simulator(page, info({last_day, months: [{...S.info.months[1], start, days}]}), lang);
    await expect(radio(page, new RegExp(`^${named.replaceAll(" ", "\\s")}`))).toBeChecked();
  });
}

test("a month the history doesn't reach stays, disabled, with the reason; the first one it reaches is chosen", async ({page}) => {
  const months = S.info.months.map((m: any, i: number) => ({...m, enough: i !== 1}));
  await simulator(page, info({months}));
  await expect(radio(page, new RegExp(`^${MARCH}`))).toBeDisabled();
  await expect(says(page, t("sim_month_short"))).toBeVisible();
  await expect(radio(page, /^February/)).toBeChecked();
});

test("with no month it reaches, the dates are open from the start", async ({page}) => {
  await simulator(page, info({months: S.info.months.map((m: any) => ({...m, enough: false})), first_day: "2027-03-20"}));
  await expect(day(page, "sim_first")).toHaveValue("2027-03-20");
  await expect(day(page, "sim_last")).toHaveValue("2027-04-09");
});

test("dates start as the month that was chosen; 31 days run and 32 are refused under the field", async ({page}) => {
  const got = await simulator(page);
  await radio(page, new RegExp(`^${t("sim_dates")}`)).check();
  await expect(day(page, "sim_first")).toHaveValue("2027-03-01");
  await expect(day(page, "sim_last")).toHaveValue("2027-03-31");
  await dates(page, "2027-02-10", "2027-03-13");                                        // 32 days, both ends counted
  await expect(view(page).locator(".problem")).toHaveText([t("sim_dates_hint", {days: 31})]);
  await expect(press(page, "sim_run")).toBeDisabled();
  await day(page, "sim_last").fill("2027-03-12");
  await expect(view(page).locator(".problem")).toHaveCount(0);
  await run(page);
  expect(await sent(got)).toEqual([{type: "sprink_o_matic/simulate", language: "en", entry_id: "entry", start: "2027-02-10", days: 31}]);
});

test("the last day offered is the 31st from the first, and never past yesterday", async ({page}) => {
  await simulator(page);
  await dates(page, "2027-02-10", "2027-02-20");
  await expect(day(page, "sim_first")).toHaveAttribute("min", "2026-03-06");
  await expect(day(page, "sim_first")).toHaveAttribute("max", "2027-04-09");
  await expect(day(page, "sim_last")).toHaveAttribute("min", "2027-02-10");
  await expect(day(page, "sim_last")).toHaveAttribute("max", "2027-03-12");
  await day(page, "sim_first").fill("2027-04-01");
  await expect(day(page, "sim_last")).toHaveAttribute("max", "2027-04-09");
  await day(page, "sim_first").fill("2020-01-02");                                       // before the history: not to be counted from
  await expect(day(page, "sim_last")).toHaveAttribute("max", "2027-04-09");
  await expect(says(page, S.info.mid_month)).toHaveCount(0);
});

test("dates the wrong way round, outside the history or not whole can't run", async ({page}) => {
  await simulator(page);
  const limits = t("sim_limits", {first: "March 6, 2026", last: "April 9, 2027"});
  for (const [first, last, problem] of [["2027-03-10", "2027-03-09", t("sim_order")], ["2026-03-05", "2026-03-20", limits],
                                        ["2027-04-01", "2027-04-10", limits], ["", "2027-04-01", limits]]) {
    await dates(page, first, last);
    await expect(view(page).locator(".problem"), `${first} ${last}`).toHaveText([problem]);
    await expect(press(page, "sim_run")).toBeDisabled();
  }
  await dates(page, "2026-03-06", "2026-03-06");                                        // one day is a period
  await expect(press(page, "sim_run")).toBeEnabled();
});

test("a first day that isn't a billing month's says whose money it has", async ({page}) => {
  await simulator(page);
  await expect(says(page, S.info.mid_month)).toHaveCount(0);
  await dates(page, "2027-02-10", "2027-02-20");
  await expect(says(page, S.info.mid_month)).toBeVisible();
  await day(page, "sim_first").fill("2027-02-01");
  await expect(says(page, S.info.mid_month)).toHaveCount(0);
});

test("days of another year say it, and of the same one don't", async ({page}) => {
  await simulator(page);
  for (const [first, last, said] of [["2026-12-20", "2027-01-05", /^Replayed: December 20, 2026 – January 5, 2027$/],
                                     ["2026-11-01", "2026-11-05", /^Replayed: November 1 – 5, 2026$/],
                                     ["2027-02-01", "2027-02-05", /^Replayed: February 1 – 5$/]] as const) {
    if (await press(page, "change").count()) await press(page, "change").click();
    await dates(page, first, last);
    await press(page, "sim_run").click();
    await expect(view(page).locator(".replayed > :first-child")).toHaveText(said);
  }
});

test("yesterday can be the last day, and with a short history the first one there is is chosen", async ({page}) => {
  const got = await simulator(page, info({first_day: "2027-04-05", months: []}));
  await expect(day(page, "sim_first")).toHaveValue("2027-04-05");
  await expect(day(page, "sim_last")).toHaveValue(S.info.last_day);
  await expect(press(page, "sim_run")).toBeEnabled();
  await day(page, "sim_first").fill("");
  await expect(press(page, "sim_run")).toBeDisabled();
  await expect(says(page, S.info.mid_month)).toHaveCount(0);
  expect(got.errors).toEqual([]);
});

test("with a long history and no billing month, the first day chosen is the 31st back from the last", async ({page}) => {
  await simulator(page, info({first_day: "2026-06-01", months: []}));
  await expect(day(page, "sim_first")).toHaveValue("2027-03-10");
  await expect(day(page, "sim_last")).toHaveValue("2027-04-09");
});

test("a history of one day so far can be used", async ({page}) => {
  await simulator(page, info({first_day: S.info.last_day, months: []}));
  await expect(press(page, "sim_run")).toBeEnabled();
});

// ---- the settings ----------------------------------------------------------------------------------------

test("it has the care, the budget those days use, the rest and each zone's deficit, with what each is today", async ({page}) => {
  await simulator(page, info({own_rest: ["Verge"]}));
  expect(await settings(page)).toEqual(["care", "budget.summer", "waits.rest_nights", LAWN, "zones.verge.due_mm"]);
  await expect(setting(page, LAWN)).toContainText("Lawn: deficit at which it is watered");
  await expect(setting(page, LAWN)).toContainText(t("settings_now", {value: "9 mm"}));
  await expect(setting(page, "budget.summer")).toContainText(t("settings_now", {value: S.info.money["budget.summer"]}));
  await expect(setting(page, "care")).toContainText("Balanced");
  await expect(setting(page, "waits.rest_nights")).toContainText(t("sim_own_rest", {zones: "Verge"}));
  await expect(setting(page, LAWN)).not.toContainText(t("settings_empty", {value: ""}).trim());
});

test("days of both seasons have both budgets, and winter's days its own", async ({page}) => {
  await simulator(page);
  await dates(page, "2027-03-20", "2027-04-05");
  expect((await settings(page)).slice(0, 3)).toEqual(["care", "budget.summer", "budget.winter"]);
  await day(page, "sim_first").fill("2027-04-01");
  expect((await settings(page)).slice(0, 2)).toEqual(["care", "budget.winter"]);
  await dates(page, "2027-03-20", "2027-03-31");
  expect((await settings(page)).slice(0, 2)).toEqual(["care", "budget.summer"]);
});

test("the edges of a season count: its first day and its last one", async ({page}) => {
  await simulator(page);
  const budgets = async () => (await settings(page)).filter((key) => key!.startsWith("budget."));
  await dates(page, "2027-03-20", "2027-04-01");
  expect(await budgets()).toEqual(["budget.summer", "budget.winter"]);
  await day(page, "sim_first").fill("2027-03-31");
  await day(page, "sim_last").fill("2027-04-05");
  expect(await budgets()).toEqual(["budget.summer", "budget.winter"]);
});

test("the form says what each part is, and a setting's help only what is its own", async ({page}) => {
  await simulator(page, info({own_rest: ["Lawn", "Verge"]}));
  await type(page, LAWN, "99");                                                       // more than the 12 months' money below
  for (const word of ["sim_about", "sim_when", "sim_when_hint", "sim_which", "sim_what", "sim_what_hint"]) {
    await expect(says(page, t(word)), word).toBeVisible();
  }
  await expect(view(page).getByText(t("sim_month"), {exact: true})).toHaveCount(2);
  await expect(says(page, t("sim_dates_hint", {days: 31}))).toBeVisible();
  const help = async (path: string) => {
    const f = FIELDS.find((x) => x.path === path), all = (await setting(page, path).evaluate((e) => {
      const text = (n: any): string => [...(n.shadowRoot ?? n).childNodes].map((c: any) => c.nodeType === 3 ? c.data : text(c)).join("")
        + (n.helper ?? n.hint ?? "");
      return text(e);
    })).replace(/\s+/g, " ");
    return all.slice(all.indexOf(f.help)).trim();
  };
  const own = t("sim_own_rest", {zones: "Lawn, Verge"});
  expect(await help("waits.rest_nights")).toContain(`${FIELDS.find((f) => f.path === "waits.rest_nights").help} ${t("settings_now", {value: "1"})}. ${own}`);
  for (const path of [LAWN, "budget.summer"]) expect(await help(path), path).not.toContain(own);
  const lawn = FIELDS.find((f) => f.path === LAWN);
  expect(await help(LAWN)).toContain(`${lawn.help} ${t("settings_now", {value: "9 mm"})}. ≥`);
});

test("a month's budget over the 12 months' says that one still counts", async ({page}) => {
  await simulator(page);
  const still = t("sim_year", {value: S.info.money["budget.year"]});
  await type(page, "budget.summer", String(S.info.year));
  await expect(setting(page, "budget.summer")).not.toContainText(still);
  await type(page, "budget.summer", String(S.info.year + 1));
  await expect(setting(page, "budget.summer")).toContainText(still);
  await view(page).evaluate((e: any) => { e.info = {...e.info, year: 1}; });
  await expect(setting(page, "budget.summer")).toContainText(still);
  await expect(setting(page, LAWN)).not.toContainText(still);                            // millimetres, no money
});

test("the changes are counted and marked, and Back to today's takes them all out", async ({page}) => {
  await simulator(page);
  await expect(says(page, t("sim_none"))).toBeVisible();
  await expect(press(page, "sim_reset")).toHaveCount(0);
  await type(page, LAWN, "11");
  await expect(says(page, t("sim_one"))).toBeVisible();
  await expect(setting(page, LAWN)).toHaveClass(/typed/);
  await type(page, "waits.rest_nights", "2");
  await expect(says(page, t("sim_many", {count: 2}))).toBeVisible();
  await type(page, "waits.rest_nights", String(S.info.fields.find((f: any) => f.path === "waits.rest_nights").value));
  await expect(says(page, t("sim_one"))).toBeVisible();                                  // as today's: no change
  await press(page, "sim_reset").click();
  await expect(says(page, t("sim_none"))).toBeVisible();
  await expect(setting(page, LAWN).getByRole("textbox")).toHaveValue("9");
});

test("what isn't a number can't run, and says so under its field", async ({page}) => {
  await simulator(page);
  for (const typed of ["", "1,500", "many"]) {
    await type(page, LAWN, typed);
    await expect(setting(page, LAWN).locator(".problem"), typed).toHaveText(t("sim_number"));
    await expect(press(page, "sim_run")).toBeDisabled();
  }
  await type(page, LAWN, "10.5");
  await expect(press(page, "sim_run")).toBeEnabled();
});

test("a value out of its limits can't run, and says which they are under its field, in the user's words", async ({page}) => {
  for (const lang of ["en", "es"]) {
    const got = await simulator(page, {}, lang), say = (key: string, vars = {}) => t(key, vars, lang);
    const deficit = say("sim_between", {least: "1 mm", most: "100 mm"});
    for (const [path, good, wrong] of [
      [LAWN, ["1", "100", "10.5"], {"0": deficit, "0.9": deficit, "101": deficit, "500": deficit}],
      ["waits.rest_nights", ["0", "14"], {"15": say("sim_between", {least: "0", most: "14"}), "-1": say("sim_between", {least: "0", most: "14"}), "1.5": say("sim_whole")}],
      ["budget.summer", ["0", "90000"], {"-5": say("sim_least", {least: "0"})}],
    ] as [string, string[], Record<string, string>][]) {
      const simulate = view(page).getByRole("button", {name: say("sim_run"), exact: true});
      for (const [typed, why] of Object.entries(wrong)) {
        await type(page, path, typed);
        await expect(setting(page, path).locator(".problem"), `${path} ${typed}`).toHaveText(why);
        await expect(simulate).toBeDisabled();
      }
      for (const typed of good) {
        await type(page, path, typed);
        await expect(simulate, `${path} ${typed}`).toBeEnabled();
        await expect(setting(page, path).locator(".problem")).toHaveCount(0);
      }
    }
    expect(await sent(got)).toEqual([]);
  }
});

test("after Stop, and after a run that fails, the focus is on Simulate again", async ({page}) => {
  await simulator(page, {answers: {simulate: [{code: "sim_stopped", message: "Stopped.", wait: 900}, {code: "x", message: "No"}]}});
  await press(page, "sim_run").focus();
  await page.keyboard.press("Enter");
  await press(page, "sim_stop").focus();
  await page.keyboard.press("Enter");
  await expect(says(page, "Stopped.")).toBeVisible();
  await expect(press(page, "sim_run")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toBeVisible();
  await expect(press(page, "sim_run")).toBeFocused();
});

test("the care changed somewhere else is read again; any other news isn't", async ({page}) => {
  const care = FIELDS.map((f) => f.path === "care" ? {...f, value: "strict"} : f);
  const got = await simulator(page, {answers: {simulator: [S.info, {...S.info, fields: care}]}});
  const push = (value: string) => page.evaluate((v) => (window as any).push(v),
    (({money, ...v}) => ({...v, money: {...money, care: {...money.care, value}}}))(scene("en", "planned")));
  const now = scene("en", "planned").money.care.value;
  await push(now);
  await push("strict");
  await expect(setting(page, "care")).toContainText(t("settings_now", {value: "Conservative"}));
  expect(await sent(got, "simulator")).toHaveLength(2);
});

test("only what was changed is sent, all of it in one run, after one as it is today", async ({page}) => {
  const got = await simulator(page);
  await setting(page, "care").getByText(t("change")).click();
  await setting(page, "care").getByRole("radio", {name: /^Conservative/}).check();
  await type(page, "budget.summer", "1500");
  await type(page, LAWN, "11");
  await run(page);
  const ask = {type: "sprink_o_matic/simulate", language: "en", entry_id: "entry", start: "2027-03-01", days: 31};
  expect(await sent(got)).toEqual([ask, {...ask, care: "strict", settings: {"budget.summer": 1500, [LAWN]: 11}}]);
});

test("a budget typed for a season the days no longer have isn't sent", async ({page}) => {
  const got = await simulator(page);
  await dates(page, "2027-04-01", "2027-04-05");
  await type(page, "budget.winter", "900");
  await radio(page, new RegExp(`^${MARCH}`)).check();
  await expect(says(page, t("sim_none"))).toBeVisible();
  await run(page);
  expect((await sent(got)).map((m: any) => m.settings)).toEqual([undefined]);
});

// ---- the result ------------------------------------------------------------------------------------------

const TODAY = ["40,700", "€2,549.00", "9", "31"], TRIED = ["24,750", "€1,235.00", "5", "31"];
const sum = (r: any) => number(Object.values<number>(r.totals.litres).reduce((a, b) => a + b, 0), EN);

test("as it is today, one column, and nothing tried", async ({page}) => {
  await simulator(page);
  await expect(says(page, t("sim_nothing"))).toBeVisible();
  await run(page);
  await expect(says(page, t("sim_nothing"))).toHaveCount(0);
  expect(sum(S.today)).toBe(TODAY[0]);
  expect(await table(page)).toEqual([["", t("sim_today")], [t("sim_would")],
    [t("sim_water"), `${TODAY[0]} L`], [t("sim_cost"), TODAY[1]], [t("sim_nights"), TODAY[2]], [t("sim_needed"), TODAY[3]]]);
  await expect(says(page, t("sim_needed_hint"))).toBeVisible();
});

test("a trial is beside today's, with what was tried in the form's order and marked", async ({page}) => {
  await simulator(page);
  await type(page, LAWN, "11");
  await setting(page, "care").getByText(t("change")).click();
  await setting(page, "care").getByRole("radio", {name: /^Conservative/}).check();
  await type(page, "budget.summer", "1500");
  await run(page);
  expect(sum(S.tried)).toBe(TRIED[0]);
  const c = ` ${t("sim_changed")}`;
  expect(await table(page)).toEqual([["", t("sim_today"), t("sim_try", {n: 1})], [t("sim_tried")],
    ["Budget care", "Balanced", `Conservative${c}`], ["Most for a summer month", "€3,000.00", `€1,500.00${c}`],
    ["Lawn: deficit at which it is watered", "9 mm", `11 mm${c}`], [t("sim_would")],
    [t("sim_water"), `${TODAY[0]} L`, `${TRIED[0]} L`], [t("sim_cost"), TODAY[1], TRIED[1]],
    [t("sim_nights"), TODAY[2], TRIED[2]], [t("sim_needed"), TODAY[3], TRIED[3]]]);
  await expect(runs(page).locator("td.other")).toHaveText([/Conservative/, /1.500/, /11 mm/]);
  await expect(runs(page).locator("th[scope=col]")).toHaveCount(2);
  await expect(runs(page).locator("th[scope=row]")).toHaveCount(7);
  const weight = (q: string) => view(page).locator(q).first().evaluate((e) => getComputedStyle(e).fontWeight);
  expect(Number(await weight("td.other"))).toBeGreaterThan(Number(await weight("td:not(.other)")));
});

test("today's column is dimmed, the trial's isn't, and the parts go across them all", async ({page}) => {
  await simulator(page);
  await type(page, LAWN, "11");
  await run(page);
  await expect(view(page).locator(".result h2")).toHaveText(t("sim_result"));
  expect(await runs(page).locator("tbody:last-of-type td").evaluateAll((all) => all.map((e) => e.className))).toEqual(
    ["quiet", "", "quiet", "", "quiet", "", "quiet", ""]);
  expect(await runs(page).locator("th.part").evaluateAll((all) => all.map((e: any) => e.colSpan))).toEqual([3, 3]);
});

test("the days when some zone needed water are those, not all of them", async ({page}) => {
  const some = {...S.today, days: S.today.days.map((d: any, i: number) => i < 4 ? d : {...d, past_due: []})};
  await simulator(page, {answers: {simulate: [some]}});
  await run(page);
  expect((await table(page)).at(-1)).toEqual([t("sim_needed"), "4"]);
});

test("a second trial keeps what was typed and today's run, and has the next number", async ({page}) => {
  const got = await simulator(page);
  await type(page, LAWN, "11");
  await run(page);
  await press(page, "change").click();
  await expect(setting(page, LAWN).getByRole("textbox")).toHaveValue("11");
  await type(page, "waits.rest_nights", "2");
  await run(page);
  await expect(runs(page).locator("th[scope=col]").last()).toHaveText(t("sim_try", {n: 2}));
  expect((await sent(got)).map((m: any) => m.settings)).toEqual([undefined, {[LAWN]: 11}, {[LAWN]: 11, "waits.rest_nights": 2}]);
});

test("today's is run again for other days, and after the settings changed", async ({page}) => {
  const got = await simulator(page, {answers: {simulator: [S.info, S.info, S.info, {...S.info, made_with: "other"}]}});
  const runs = async () => (await sent(got)).map((m: any) => [m.start, !!m.settings]);
  await type(page, LAWN, "11");
  await run(page);
  await press(page, "change").click();
  await radio(page, /^February/).check();
  await run(page);
  expect(await runs()).toEqual([["2027-03-01", false], ["2027-03-01", true], ["2027-02-01", false], ["2027-02-01", true]]);
  await press(page, "change").click();
  await run(page);
  expect((await runs()).slice(4)).toEqual([["2027-02-01", false], ["2027-02-01", true]]);
});

test("today's is run again when only the last day is another", async ({page}) => {
  const got = await simulator(page);
  await type(page, LAWN, "11");
  await dates(page, "2027-03-01", "2027-03-20");
  await run(page);
  await press(page, "change").click();
  await day(page, "sim_last").fill("2027-03-10");
  await run(page);
  await expect.poll(async () => (await sent(got)).map((m: any) => [m.days, !!m.settings])).toEqual([[20, false], [20, true], [10, false], [10, true]]);
});

test("changes that moved nothing are said to have, one or several", async ({page}) => {
  await simulator(page, {answers: {simulate: [S.today]}});
  await type(page, LAWN, "11");
  await run(page);
  await expect(says(page, t("sim_same_one"))).toBeVisible();
  await press(page, "change").click();
  await type(page, "waits.rest_nights", "2");
  await run(page);
  await expect(says(page, t("sim_same_many", {count: 2}))).toBeVisible();
});

test("a change that moved a night, with the same totals, isn't said to have moved nothing", async ({page}) => {
  const [first, ...rest] = S.today.days;
  const moved = {...S.today, days: [{...first, litres: rest[0].litres}, {...rest[0], litres: first.litres}, ...rest.slice(1)]};
  await simulator(page, {answers: {simulate: [S.today, moved]}});
  await type(page, LAWN, "11");
  await run(page);
  await expect(says(page, t("sim_same_one"))).toHaveCount(0);
});

test("what really happened is said by what there is of it", async ({page}) => {
  const real = {kind: "none", litres: {}, cost: 0, days_watered: 0, dry_run_l: {}, outside_l: {}};
  const watered = {...real, kind: "watered", litres: {lawn: 9000, verge: 3000}, days_watered: 8};
  const wet = `${t("sim_real")} ${t("sim_real_watered", {litres: "about 12,000", cost: "about €900.00", nights: 8})}`;
  const dry = (l: string) => `${t("sim_real_dry")} ${t("sim_real_dry_says", {litres: `about ${l}`})}`;
  for (const [r, said] of [
    [real, [`${t("sim_real")} ${t("sim_real_none")}`]],
    [watered, [wet]],
    [{...watered, outside_l: {lawn: 500}}, [`${wet} ${t("sim_real_outside", {litres: "about 500"})}`]],
    [{...real, kind: "dry_run", dry_run_l: {lawn: 1000, verge: 700}}, [dry("1,700")]],
    [{...watered, kind: "mixed", dry_run_l: {lawn: 700}}, [wet, dry("700")]]] as [any, string[]][]) {
    const alone = await page.context().newPage();
    await simulator(alone, {answers: {simulate: [{...S.today, real: r, money: {...S.today.money, real: "⟦m:900⟧"}}]}});
    await run(alone);
    await expect(view(alone).locator(".real"), r.kind).toHaveText(said);
    await alone.close();
  }
});

test("days with some of the station's data missing are counted, and louder when they are many", async ({page}) => {
  const some = {...S.today, gaps: {...S.today.gaps, days: ["2027-03-03", "2027-03-04"]},
                note_keys: [...S.today.note_keys, "station_gaps"], notes: [...S.today.notes, "Listed below."]};
  await simulator(page, {answers: {simulate: [some, {...some, note_keys: [...S.today.note_keys, "station_gaps_many"],
                                                     notes: [...S.today.notes, "Take them with care."]}]}});
  await run(page);
  await expect(says(page, t("sim_gaps", {days: 2}))).toBeVisible();
  await expect(alerts(page, "warning", "sprink-o-matic-simulator")).toHaveCount(0);
  await press(page, "change").click();
  await run(page);
  await expect(alerts(page, "warning", "sprink-o-matic-simulator")).toContainText(`${t("sim_gaps", {days: 2})} Take them with care.`);
  await expect(view(page).locator(".notes")).not.toContainText("with care");              // said once
  await expect(view(page).locator(".notes li")).toHaveCount(S.today.notes.length);
});

test("after a run both steps are a line, and Change opens them again", async ({page}) => {
  await simulator(page);
  await press(page, "sim_run").focus();
  await page.keyboard.press("Enter");
  await expect(says(page, t("sim_period", {period: MARCH}))).toBeVisible();
  await expect(view(page).locator(".setting")).toHaveCount(0);
  await expect(press(page, "change")).toBeFocused();                                     // in the place of what was pressed
  await page.keyboard.press("Enter");
  await expect(view(page).locator(".setting").first()).toBeVisible();
  await expect(runs(page)).toBeVisible();
  await expect(says(page, t("sim_period", {period: MARCH}))).toHaveCount(0);
});

test("the notes are at the end, closed, with what it isn't and the manual", async ({page}) => {
  await simulator(page);
  const title = view(page).getByText(t("settings_more"), {exact: true});
  const alone = view(page).getByText(t("sim_alone"), {exact: true});
  await expect(alone).toBeHidden();
  await title.click();
  await expect(alone).toBeVisible();
  await expect(says(page, t("sim_not_dry"))).toBeVisible();
  await expect(view(page).getByRole("link", {name: t("settings_manual")})).toHaveAttribute("href", S.info.manual);
  await expect(view(page).locator(".notes")).toHaveCount(0);
  await run(page);
  await expect(view(page).locator(".notes li")).toHaveText(S.today.notes);
});

test("missing data is said once: under the table when little, over it when much, not at all when none", async ({page}) => {
  const none = {...S.today, gaps: {...S.today.gaps, days: []}, note_keys: [], notes: []};
  const few = {...none, gaps: {...none.gaps, days: ["2027-03-02"]}, note_keys: ["station_gaps"], notes: ["Few."]};
  const many = {...few, note_keys: ["station_gaps_many"], notes: ["Many."]};
  await simulator(page, {answers: {simulate: [none, few, many]}});
  const said = view(page).getByText(t("sim_gaps", {days: 0}).split(":")[0]);
  await run(page);
  await expect(said).toHaveCount(0);
  for (const loud of [0, 1]) {
    await press(page, "change").click();
    await run(page);
    await expect(press(page, "change")).toBeVisible();
    await expect(said).toHaveCount(1);
    await expect(alerts(page, "warning", "sprink-o-matic-simulator")).toHaveCount(loud);
  }
});

// ---- trials kept ------------------------------------------------------------------------------------------

const trial = (n: number) => t("sim_try", {n});
const kept = (page: Page) => view(page).locator(".kept");
const remove = (page: Page, n: number) => kept(page).getByRole("button", {name: `${t("sim_remove")} ${trial(n)}`, exact: true});
const columns = (page: Page) => runs(page).locator("th[scope=col]").allTextContents();
const again = async (page: Page, change: () => Promise<void>) => {
  await press(page, "change").click();
  await change();
  await run(page);
  await expect(press(page, "change")).toBeVisible();
};
/** A trial with Lawn's deficit at `mm`, kept. */
const keep = async (page: Page, mm: string) => {
  if (await press(page, "change").count()) await press(page, "change").click();
  await type(page, LAWN, mm);
  await run(page);
  await press(page, "sim_keep").click();
};

test("a trial not kept gives its place to the next one; one kept stays beside it", async ({page}) => {
  await simulator(page);
  await run(page);
  await expect(press(page, "sim_keep")).toHaveCount(0);                                        // today's: nothing was tried
  await again(page, () => type(page, LAWN, "11"));
  await expect(says(page, t("sim_unkept", {name: trial(1)}))).toBeVisible();
  await expect(kept(page)).toHaveCount(0);
  await again(page, () => type(page, LAWN, "12"));
  expect(await columns(page)).toEqual([t("sim_today"), trial(2)]);
  await press(page, "sim_keep").click();
  await expect(press(page, "sim_keep")).toHaveCount(0);
  await expect(kept(page).locator("h3")).toHaveText([trial(2)]);
  await expect(kept(page)).toContainText(t("sim_kept_where"));
  await expect(kept(page).locator("h2")).toBeFocused();
  expect(await columns(page)).toEqual([t("sim_today"), trial(2)]);
  await again(page, () => type(page, "waits.rest_nights", "2"));
  expect(await columns(page)).toEqual([t("sim_today"), trial(2), trial(3)]);
});

test("the rows are what any of them tried, each beside its own value, and only what isn't today's is marked", async ({page}) => {
  await simulator(page);
  await keep(page, "11");
  await again(page, async () => { await type(page, LAWN, "9"); await type(page, "budget.summer", "1500"); });
  const c = ` ${t("sim_changed")}`, rows = await table(page);
  expect(rows.slice(1, 4)).toEqual([[t("sim_tried")], ["Most for a summer month", "€3,000.00", "€3,000.00", `€1,500.00${c}`],
    ["Lawn: deficit at which it is watered", "9 mm", `11 mm${c}`, "9 mm"]]);
  expect(rows[5]).toEqual([t("sim_water"), `${TODAY[0]} L`, `${TRIED[0]} L`, `${TRIED[0]} L`]);
});

test("with two kept nothing else can be run, and it says why, until one is removed; its number isn't given again", async ({page}) => {
  await simulator(page);
  await keep(page, "11");
  await keep(page, "12");
  await expect(kept(page).locator("h3")).toHaveText([trial(1), trial(2)]);
  await press(page, "change").click();
  await expect(press(page, "sim_run")).toBeDisabled();
  await expect(says(page, t("sim_full"))).toBeVisible();
  await remove(page, 2).click();
  await expect(kept(page).locator("h3")).toHaveText([trial(1)]);
  await expect(kept(page).locator("h2")).toHaveText(t("sim_kept"));
  await expect(kept(page).locator("h2")).toBeFocused();
  await expect(kept(page).locator("h2")).toHaveAttribute("tabindex", "-1");                    // no stop of the Tab key
  expect(await columns(page)).toEqual([t("sim_today"), trial(1)]);
  await expect(says(page, t("sim_full"))).toHaveCount(0);
  await run(page);
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(1), trial(3)]);
  await remove(page, 1).click();
  await expect(kept(page)).toHaveCount(0);
  await expect(view(page).locator(".result h2")).toBeFocused();
  expect(await columns(page)).toEqual([t("sim_today"), trial(3)]);
});

test("one of other days has no column: its days and what it tried are said, and it counts as one of the two", async ({page}) => {
  await simulator(page);
  await keep(page, "11");
  await expect(kept(page).locator("li")).toHaveCount(0);                                       // in the table already
  await press(page, "change").click();
  await radio(page, /^February/).check();
  await type(page, LAWN, "12");
  await run(page);
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(2)]);
  await expect(kept(page)).toContainText(t("sim_elsewhere", {period: MARCH}));
  await expect(kept(page).locator("li")).toHaveText([t("sim_against", {name: "Lawn: deficit at which it is watered", value: "11 mm", today: "9 mm"})]);
  await press(page, "sim_keep").click();
  await expect(kept(page).locator("li")).toHaveCount(1);
  await press(page, "change").click();
  await expect(says(page, t("sim_full"))).toBeVisible();
  await remove(page, 2).click();
  await radio(page, new RegExp(`^${MARCH}`)).check();
  await run(page);
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(1), trial(3)]);         // the same days again
  await expect(kept(page).locator("li")).toHaveCount(0);
});

test("days with the same first one, or the same last one, are other days", async ({page}) => {
  await simulator(page);
  await keep(page, "11");
  await press(page, "change").click();
  await dates(page, "2027-03-01", "2027-03-10");
  await run(page);
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(2)]);
  await press(page, "change").click();
  await dates(page, "2027-03-10", "2027-03-31");
  await run(page);
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(3)]);
});

test("one made before the settings changed says so, and stands with the values it had", async ({page}) => {
  const now = {...S.info, made_with: "other", fields: FIELDS.map((f) => f.path === "waits.rest_nights" ? {...f, value: 4} : f)};
  const later = (r: any) => ({...r, made_with: "other"});
  await simulator(page, {answers: {simulator: [S.info, S.info, now], simulate: [S.today, S.tried, later(S.today), later(S.today)]}});
  await keep(page, "11");
  await expect(kept(page)).not.toContainText(t("sim_kept_old"));
  await again(page, () => type(page, LAWN, "12"));
  await expect(kept(page)).toContainText(t("sim_kept_old"));
  await expect(says(page, t("sim_old"))).toHaveCount(0);                                       // the table is of now
  const c = ` ${t("sim_changed")}`;
  expect((await table(page)).slice(2, 4)).toEqual([["Rest nights", "4", `1${c}`, "4"],
    ["Lawn: deficit at which it is watered", "9 mm", `11 mm${c}`, `12 mm${c}`]]);
  await expect(says(page, `${trial(2)}: ${t("sim_same_one")}`)).toBeVisible();
});

test("a change that moved nothing isn't said of one made with other settings", async ({page}) => {
  const later = {...S.today, made_with: "other"}, now = {...S.info, made_with: "other"};
  await simulator(page, {answers: {simulator: [S.info, S.info, now], simulate: [S.today, S.today, later, S.tried]}});
  await keep(page, "11");
  await expect(says(page, t("sim_same_one"))).toBeVisible();
  await again(page, () => type(page, LAWN, "12"));
  await expect(view(page).getByText(t("sim_same_one"))).toHaveCount(0);
});

test("what is kept stays on another page, and goes when the browser loads it again", async ({page}) => {
  await simulator(page);
  await keep(page, "11");
  await tab(page, "home").click();
  await expect(view(page)).toHaveCount(0);
  await page.evaluate((to) => (window as any).navigate(to), `${PANEL}/simulator`);
  await expect(kept(page).locator("h3")).toHaveText([trial(1)]);
  await simulator(page, {reload: true});
  await expect(says(page, t("sim_nothing"))).toBeVisible();
  await expect(kept(page)).toHaveCount(0);
});

test("one can't be kept while another is run: there would be three", async ({page}) => {
  await simulator(page, {answers: {simulate: [S.today, S.tried, S.tried, {...S.tried, wait: 900}]}});
  await keep(page, "11");
  await again(page, () => type(page, LAWN, "12"));
  await press(page, "change").click();
  await type(page, LAWN, "13");
  await press(page, "sim_run").click();
  await expect(press(page, "sim_stop")).toBeVisible();
  await expect(press(page, "sim_keep")).toBeDisabled();
  await expect.poll(() => columns(page)).toEqual([t("sim_today"), trial(1), trial(3)]);
  await expect(press(page, "sim_keep")).toBeEnabled();
});

const side = async (page: Page) => {
  const [a, b] = await Promise.all([".result", ".kept"].map((q) => view(page).locator(q).boundingBox()));
  return b!.x >= a!.x + a!.width ? "beside" : b!.y >= a!.y + a!.height ? "under" : "over";
};

test("the kept ones are beside the table when each has room, and under it when the page's own width hasn't", async ({page}) => {
  await page.setViewportSize({width: 1280, height: 900});
  await simulator(page);
  const heading = async () => (await view(page).locator("h2.page").boundingBox())!.x;
  const was = await heading();
  await keep(page, "11");
  expect(await side(page)).toBe("beside");
  expect(await heading()).toBe(was);                                                           // what was there stays put
  await page.locator("sprink-o-matic-panel").evaluate((e: HTMLElement) => { e.style.display = "block"; e.style.width = "760px"; });
  expect(await side(page)).toBe("under");
  await page.setViewportSize(PHONE);
  expect(await side(page)).toBe("under");
});

test("the two tabs inside Settings, and the page under them, are at the same place on both", async ({page}) => {
  for (const width of [375, 800, 1280]) {
    await page.setViewportSize({width, height: 900});
    await open(page, "en", scene("en", "planned"), {path: "/settings", reload: width > 375});
    const place = async () => {
      const box = (await page.locator("main").getByRole("tab", {name: t("simulator"), exact: true}).boundingBox())!;
      return [box.x, box.y].map(Math.round);
    };
    const was = await place();
    await page.locator("main").getByRole("tab", {name: t("simulator"), exact: true}).click();
    await expect(view(page).locator("h2.page")).toBeVisible();
    expect(await place(), `${width}`).toEqual(was);
  }
});

// ---- applying one ------------------------------------------------------------------------------------------

const REST = "waits.rest_nights", SUMMER = "budget.summer";
const apply = (page: Page, name = trial(1)) => view(page).getByRole("button", {name: `${t("sim_apply")} ${name}`, exact: true});
const yes = (page: Page) => asks(page).getByRole("button", {name: t("sim_apply_yes"), exact: true});
const applied = (got: Got) => sent(got, "simulator/apply");
/** The answers around an apply: what the page asks first says `after` once `reads` were answered as it is today. */
const applying = (was: Record<string, unknown>, after: Record<string, unknown>, {reads = 2, says = [] as string[], ...more} = {}) => {
  const answer = {says, confirm: "c1", was, money: S.info.money, as_run: true, ...more};
  const then = {...S.info, made_with: "after", fields: FIELDS.map((f) => f.path in after ? {...f, value: after[f.path]} : f)};
  return {answers: {"simulator/apply": [{status: "ask", ...answer}, {status: "saved", ...answer}],
                    simulator: [...Array(reads).fill(S.info), then]}};
};
const lines = (page: Page) => asks(page).locator(".changes > div").evaluateAll((all) =>
  all.map((e) => (e.textContent ?? "").replace(/\s+/g, " ").trim()));

test("applying asks first, with each setting from what it is now to what was tried; Cancel stores nothing", async ({page}) => {
  const got = await simulator(page, applying({[SUMMER]: 2500, [LAWN]: 8}, {}, {says: ["A force is set."], money: {[SUMMER]: "⟦m:2500⟧"}} as any));
  await type(page, SUMMER, "1500");
  await type(page, REST, "2");
  await type(page, LAWN, "11");
  await run(page);
  await apply(page).click();
  await expect(dialog(page)).toHaveAccessibleName(t("sim_apply_ask", {name: trial(1)}));
  expect(await lines(page)).toEqual([`Most for a summer month€2,500.00 → €1,500.00 ${t("sim_apply_summer")}`,
                                     "Lawn: deficit at which it is watered8 mm → 11 mm"]);
  for (const said of ["sim_apply_says", "sim_apply_rest"]) await expect(asks(page).getByText(t(said))).toBeVisible();
  await expect(asks(page).locator("[data-level=warning]")).toHaveText("A force is set.");
  expect((await asks(page).locator("p").allTextContents()).map((p) => p.trim()).filter((p) => p !== "A force is set.")).toEqual(
    [t("sim_apply_says"), t("sim_apply_summer"), t("sim_apply_rest")]);
  await asks(page).getByRole("button", {name: t("cancel"), exact: true}).click();
  await expect(dialog(page)).toHaveCount(0);
  expect(await applied(got)).toEqual([{type: "sprink_o_matic/simulator/apply", settings: {[SUMMER]: 1500, [REST]: 2, [LAWN]: 11},
                                       made_with: S.today.made_with, language: "en"}]);
  await expect(apply(page)).toBeEnabled();
  await expect(apply(page)).toBeFocused();
  expect(await columns(page)).toEqual([t("sim_today"), trial(1)]);
});

test("applied, its column is today's and today's how it was before, which can be applied to go back", async ({page}) => {
  const got = await simulator(page, applying({[LAWN]: 9}, {[LAWN]: 11}));
  await type(page, LAWN, "11");
  await run(page);
  const c = ` ${t("sim_changed")}`, ran = (await sent(got)).length;
  await apply(page).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toHaveText(t("sim_applied_one", {name: trial(1)}));
  expect((await applied(got)).map((m: any) => m.confirm)).toEqual([undefined, "c1"]);
  expect(await columns(page)).toEqual([t("sim_before"), t("sim_today")]);
  const rows = await table(page);
  expect(rows[2]).toEqual(["Lawn: deficit at which it is watered", `9 mm${c}`, "11 mm"]);
  expect(rows[4]).toEqual([t("sim_water"), `${TODAY[0]} L`, `${TRIED[0]} L`]);
  expect(await runs(page).locator("tbody:last-of-type tr:nth-child(2) td").evaluateAll((all) => all.map((e) => e.className))).toEqual(["", "quiet"]);
  expect(await sent(got)).toHaveLength(ran);                                                  // nothing is run again
  await expect(kept(page).locator("h3")).toHaveText([t("sim_before")]);
  await expect(kept(page).locator("h2")).toBeFocused();
  for (const old of ["sim_old", "sim_kept_old", "sim_mine"]) await expect(says(page, t(old)), old).toHaveCount(0);
  await expect(press(page, "sim_keep")).toHaveCount(0);
  await apply(page, t("sim_before")).click();
  await expect.poll(async () => (await applied(got)).slice(2)).toEqual([expect.objectContaining({settings: {[LAWN]: 9}, made_with: "after"}),]);
  await press(page, "change").click();
  await expect(setting(page, LAWN).getByRole("textbox")).toHaveValue("11");                    // the form has today's
  await expect(says(page, t("sim_none"))).toBeVisible();
  await type(page, LAWN, "12");
  await press(page, "sim_run").click();
  await expect(press(page, "change")).toBeVisible();
  expect((await sent(got)).slice(ran).map((m: any) => m.settings)).toEqual([{[LAWN]: 12}]);    // today's is known: it was the trial's
});

test("a trial is the settings of today only when all it tried is; and a zone that is gone has no value of today's", async ({page}) => {
  await simulator(page);
  await type(page, "waits.rest_nights", "2");
  await keep(page, "11");
  const now = (changes: Record<string, unknown>, gone = "") => view(page).evaluate((e: any, [to, no]: any) => {
    e.info = {...e.info, fields: e.info.fields.filter((f: any) => f.path !== no).map((f: any) => f.path in to ? {...f, value: to[f.path]} : f)};
  }, [changes, gone]);
  await now({[LAWN]: 11});
  await expect(says(page, t("sim_mine"))).toHaveCount(0);
  await expect(apply(page)).toBeEnabled();
  await now({[LAWN]: 11, "waits.rest_nights": 2});
  await expect(says(page, t("sim_mine"))).toBeVisible();
  await expect(apply(page)).toBeDisabled();
  await now({}, LAWN);
  await view(page).evaluate((e: any) => { e.kept.result = {...e.kept.result, info: e.info}; e.requestUpdate(); });   // run since
  await expect(says(page, t("sim_mine"))).toHaveCount(0);
  await expect.poll(async () => (await table(page)).find(([name]) => name.startsWith("Lawn"))?.[1]).toMatch(/^–/);
});

test("a setting tried that is the same in every run now still has its row", async ({page}) => {
  await simulator(page);
  await type(page, LAWN, "11");
  await run(page);
  await view(page).evaluate((e: any, path) => {                                               // today's were changed, and run since
    const {info} = e.kept.result;
    e.kept.result = {...e.kept.result, info: {...info, fields: info.fields.map((f: any) => f.path === path ? {...f, value: 11} : f)}};
    e.requestUpdate();
  }, LAWN);
  await expect.poll(async () => (await table(page))[2]).toEqual(["Lawn: deficit at which it is watered", "11 mm", "11 mm"]);
});

test("while it applies, its button says it is busy; and the focus isn't taken from where the person went", async ({page}) => {
  const {answers} = applying({[LAWN]: 9}, {}), no = {status: "refused", says: ["No."], confirm: null, was: {}, money: {}, as_run: true};
  await simulator(page, {answers: {...answers, "simulator/apply": [{...no, wait: 700}]}});
  await type(page, LAWN, "11");
  await run(page);
  const busy = () => apply(page).evaluate((e) => {
    const host = (e.getRootNode() as ShadowRoot).host, of = host?.localName === "ha-button" ? host : e.closest("ha-button") ?? e;
    return of.hasAttribute("loading") || of.getAttribute("aria-busy") === "true";
  });
  expect(await busy()).toBe(false);
  await apply(page).click();
  await expect.poll(busy).toBe(true);
  const inner = page.locator("main").getByRole("tab", {name: t("simulator"), exact: true});
  await inner.focus();
  await expect(says(page, "No.")).toBeVisible();
  await expect(apply(page)).toBeEnabled();
  expect(await busy()).toBe(false);
  await expect(inner).toBeFocused();
});

test("a press that didn't take the focus, as Safari's, has none to give back", async ({page}) => {
  const {errors} = await simulator(page, applying({[LAWN]: 9}, {}));
  await type(page, LAWN, "11");
  await run(page);
  await page.evaluate(() => { for (let e = document.activeElement; e; e = e.shadowRoot?.activeElement ?? null) (e as HTMLElement).blur(); });
  await apply(page).evaluate((e) => (e as HTMLElement).click());
  await asks(page).getByRole("button", {name: t("cancel"), exact: true}).click();
  await expect(apply(page)).toBeEnabled();
  expect(errors).toEqual([]);
});

test("going back says so, and leaves the trial undone as how it was before", async ({page}) => {
  const {answers} = applying({[SUMMER]: 3000}, {[SUMMER]: 1500});
  const first = answers["simulator/apply"], back = first.map((a) => ({...a, was: {[SUMMER]: 1500}, money: {[SUMMER]: "⟦m:1500⟧"}}));
  await simulator(page, {answers: {...answers, "simulator/apply": [...first, ...back], simulator: [...answers.simulator, S.info]}});
  await type(page, SUMMER, "1500");
  await run(page);
  await apply(page).click();
  await yes(page).click();
  await apply(page, t("sim_before")).click();
  await expect(dialog(page)).toHaveAccessibleName(t("sim_back_ask"));
  await expect(asks(page).getByText(t("sim_back_says"))).toBeVisible();
  expect(await lines(page)).toEqual([`Most for a summer month€1,500.00 → €3,000.00 ${t("sim_apply_summer")}`]);
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toHaveText(t("sim_back_done"));
  expect(await columns(page)).toEqual([t("sim_before"), t("sim_today")]);
  expect((await table(page))[2]).toEqual(["Most for a summer month", `€1,500.00 ${t("sim_changed")}`, "€3,000.00"]);
  await expect(kept(page).locator("h3")).toHaveCount(1);
});

test("of two kept each applies its own; the other stays, marked, and how it was before takes the first's place", async ({page}) => {
  const got = await simulator(page, applying({[LAWN]: 9, [REST]: 1}, {[LAWN]: 12, [REST]: 2}, {reads: 3}));
  await keep(page, "11");
  await press(page, "change").click();
  await type(page, REST, "2");
  await type(page, LAWN, "12");
  await run(page);
  await press(page, "sim_keep").click();
  await apply(page, trial(2)).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toHaveText(t("sim_applied_many", {count: 2, name: trial(2)}));
  expect((await applied(got))[0].settings).toEqual({[REST]: 2, [LAWN]: 12});
  await expect(kept(page).locator("h3")).toHaveText([t("sim_before"), trial(1)]);
  await expect(kept(page).locator(".setting").nth(1)).toContainText(t("sim_kept_old"));
  await expect(kept(page).locator(".setting").nth(0)).not.toContainText(t("sim_kept_old"));
  expect(await columns(page)).toEqual([t("sim_before"), t("sim_today"), trial(1)]);
  const c = ` ${t("sim_changed")}`, rows = await table(page);
  expect(rows.slice(2, 4)).toEqual([["Rest nights", `1${c}`, "2", `1${c}`],
                                    ["Lawn: deficit at which it is watered", `9 mm${c}`, "12 mm", `11 mm${c}`]]);
});

test("the last trial, not kept, stays when a kept one is applied, and says that it is from before", async ({page}) => {
  await simulator(page, applying({[LAWN]: 9}, {[LAWN]: 11}, {reads: 3}));
  await keep(page, "11");
  await again(page, () => type(page, LAWN, "12"));
  await apply(page).click();
  await yes(page).click();
  await expect(kept(page).locator("h3")).toHaveText([t("sim_before")]);
  expect(await columns(page)).toEqual([t("sim_before"), t("sim_today"), trial(2)]);
  await expect(view(page).locator(".result").getByText(t("sim_kept_old"))).toBeVisible();
  await expect(press(page, "sim_keep")).toBeEnabled();
});

test("when something else had changed no column takes another's name: they are all from before", async ({page}) => {
  await simulator(page, applying({[LAWN]: 9}, {[LAWN]: 11, [REST]: 3}, {as_run: false} as any));
  await keep(page, "11");
  await apply(page).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toBeVisible();
  expect(await columns(page)).toEqual([t("sim_today"), trial(1)]);
  await expect(says(page, t("sim_old"))).toBeVisible();
  await expect(kept(page)).toContainText(t("sim_kept_old"));
  await expect(kept(page)).toContainText(t("sim_mine"));
  await expect(apply(page)).toBeDisabled();
});

test("one of other days is applied without touching the table of these", async ({page}) => {
  await simulator(page, applying({[LAWN]: 9}, {[LAWN]: 11}, {reads: 3}));
  await keep(page, "11");
  await press(page, "change").click();
  await dates(page, "2027-02-01", "2027-02-10");
  await press(page, "sim_reset").click();
  await run(page);
  await apply(page).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toBeVisible();
  expect(await columns(page)).toEqual([t("sim_today")]);
  await expect(kept(page).locator("h3")).toHaveText([trial(1)]);
  await expect(says(page, t("sim_old"))).toBeVisible();
});

test("a trial beside a today's run later, with other settings, takes no name from it", async ({page}) => {
  const later = {...S.today, made_with: "later"};
  await simulator(page, {answers: {...applying({[LAWN]: 9}, {[LAWN]: 11}).answers, simulate: [S.today, S.tried, later],
                                   simulator: [S.info, S.info, {...S.info, made_with: "later"}]}});
  await keep(page, "11");
  await press(page, "change").click();
  await press(page, "sim_reset").click();
  await run(page);
  await apply(page).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toBeVisible();
  expect(await columns(page)).toEqual([t("sim_today"), trial(1)]);
});

test("a refusal says why under its trial, and stores nothing; a failure says so", async ({page}) => {
  const no = {status: "refused", says: ["Verge: no.", "Lawn: no."], confirm: null, was: {}, money: {}, as_run: true};
  const got = await simulator(page, {answers: {"simulator/apply": [no, {code: "x", message: "Gone"}]}});
  await keep(page, "11");
  await again(page, () => type(page, LAWN, "12"));
  await apply(page).click();
  await expect(kept(page).locator("[data-level=error]")).toHaveText("Verge: no. Lawn: no.");
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveCount(1);
  expect(await sent(got, "simulator")).toHaveLength(3);
  await expect(dialog(page)).toHaveCount(0);
  await apply(page).click();
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveText(t("failed", {error: "Gone"}));
  await expect(apply(page)).toBeEnabled();
});

/** What a command waiting for its answer gets when the connection closes (home-assistant-js-websocket). */

for (const lang of LANGUAGES) {
  test(`${lang}: the connection lost before the answer: it isn't known whether it was applied, and its return reads the settings again`, async ({page}) => {
    const {answers} = applying({[LAWN]: 9}, {[LAWN]: 11}), [ask] = answers["simulator/apply"];
    const got = await simulator(page, {answers: {...answers, "simulator/apply": [ask, LOST]}}, lang);
    const w = (key: string, vars = {}) => t(key, vars, lang), one = w("sim_try", {n: 1});
    const mine = view(page).getByRole("button", {name: `${w("sim_apply")} ${one}`, exact: true});
    await type(page, LAWN, "11");
    await view(page).getByRole("button", {name: w("sim_run"), exact: true}).click();
    await mine.click();
    await asks(page).getByRole("button", {name: w("sim_apply_yes"), exact: true}).click();
    const said = alerts(page, "warning", "sprink-o-matic-simulator");
    await expect(said).toHaveText(`${w("lost_answer")} ${w("sim_lost_apply", {name: one})}`);
    await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveCount(0);
    await connection(page, "disconnected");
    await expect(mine).toBeDisabled();
    expect(await sent(got, "simulator")).toHaveLength(2);
    await connection(page, "ready");
    await expect(view(page).getByText(w("sim_mine"), {exact: true})).toBeVisible();                 // it was
    expect(await sent(got, "simulator")).toHaveLength(3);
    await expect(said).toHaveCount(1);
  });
}

test("the connection lost during a run is said without the question of applying", async ({page}) => {
  await simulator(page, {answers: {simulate: [LOST]}});
  await press(page, "sim_run").click();
  await expect(alerts(page, "warning", "sprink-o-matic-simulator")).toHaveText(t("lost_answer"));
  await expect(press(page, "sim_run")).toBeEnabled();
});

test("the connection lost while the page reads the settings is no failure: they are read when it is back", async ({page}) => {
  const got = await open(page, "en", scene("en", "planned"), {path: "/simulator", answers: {simulator: [LOST, S.info]}});
  await expect.poll(async () => (await sent(got, "simulator")).length).toBe(1);
  await expect(view(page).locator(".loading")).toBeVisible();
  await connection(page, "disconnected");
  await connection(page, "ready");
  await expect(press(page, "sim_run")).toBeVisible();
  await expect(view(page).locator("[data-level]")).toHaveCount(0);
});

test("applied, and the settings can't be read then: it says that it was applied", async ({page}) => {
  const {answers} = applying({[LAWN]: 9}, {[LAWN]: 11});
  await simulator(page, {answers: {...answers, simulator: [S.info, S.info, {code: "not_found", message: "Not loaded"}]}});
  await type(page, LAWN, "11");
  await run(page);
  await apply(page).click();
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toHaveText(t("sim_applied_one", {name: trial(1)}));
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveCount(0);
});

test("the question says when there will be no way back from this page", async ({page}) => {
  const {answers} = applying({[LAWN]: 9}, {}), [ask] = answers["simulator/apply"];
  const asked = [ask, {...ask, as_run: false}, ask];
  await simulator(page, {answers: {...answers, simulator: [S.info], "simulator/apply": asked}});
  await keep(page, "11");
  const back = asks(page).getByText(t("sim_apply_no_back"), {exact: true});
  const question = async (without: number) => {
    await apply(page).click();
    await expect(asks(page).locator(".changes")).toBeVisible();
    await expect(back).toHaveCount(without);
    await asks(page).getByRole("button", {name: t("cancel"), exact: true}).click();
    await expect(dialog(page)).toHaveCount(0);
  };
  await question(0);
  await question(1);                                                                            // something else had changed
  await press(page, "change").click();
  await dates(page, "2027-02-01", "2027-02-10");
  await press(page, "sim_reset").click();
  await run(page);
  await question(1);                                                                            // its days aren't the table's
});

test("what it asks changed meanwhile: it asks again, with the new values", async ({page}) => {
  const {answers} = applying({[LAWN]: 9}, {[LAWN]: 11}), [ask, saved] = answers["simulator/apply"];
  const got = await simulator(page, {answers: {...answers, "simulator/apply": [ask, {...ask, was: {[LAWN]: 7}, confirm: "c2"}, saved]}});
  await type(page, LAWN, "11");
  await run(page);
  await apply(page).click();
  await expect.poll(() => lines(page)).toEqual(["Lawn: deficit at which it is watered9 mm → 11 mm"]);
  await yes(page).click();
  await expect.poll(() => lines(page)).toEqual(["Lawn: deficit at which it is watered7 mm → 11 mm"]);
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toBeVisible();
  expect((await applied(got)).map((m: any) => m.confirm)).toEqual([undefined, "c1", "c2"]);
});

test("the care goes by its own name; and while one is applied nothing else can be pressed", async ({page}) => {
  const {answers} = applying({care: "normal"}, {care: "strict"}), [ask, saved] = answers["simulator/apply"];
  const got = await simulator(page, {answers: {...answers, "simulator/apply": [{...ask, wait: 700}, saved]}});
  await setting(page, "care").getByText(t("change")).click();
  await setting(page, "care").getByRole("radio", {name: /^Conservative/}).check();
  await run(page);
  await press(page, "sim_keep").click();
  await press(page, "change").click();
  await apply(page).click();
  await expect(press(page, "sim_run")).toBeDisabled();
  await expect(remove(page, 1)).toBeDisabled();
  await expect.poll(() => lines(page)).toEqual(["Budget careBalanced → Conservative"]);
  await yes(page).click();
  await expect(alerts(page, "success", "sprink-o-matic-simulator")).toBeVisible();
  const [{care, settings: others}] = await applied(got);
  expect([care, others]).toEqual(["strict", {}]);
  await expect(remove(page, 0)).toHaveCount(0);
  await expect(press(page, "sim_run")).toBeEnabled();
});

test("today's has no button to apply, and none can be pressed during a run or with the connection lost", async ({page}) => {
  await simulator(page, {answers: {simulate: [S.today, S.tried, {...S.tried, wait: 700}]}});
  await expect(apply(page)).toHaveCount(0);
  await keep(page, "11");
  await press(page, "change").click();
  await type(page, LAWN, "12");
  await press(page, "sim_run").click();
  await expect(press(page, "sim_stop")).toBeVisible();
  await expect(apply(page)).toBeDisabled();
  await expect(remove(page, 1)).toBeDisabled();
  await expect(apply(page, trial(2))).toBeEnabled();
  await expect(apply(page)).toBeEnabled();
  await view(page).evaluate((e: any) => { e.lost = true; });
  await expect(apply(page)).toBeDisabled();
  await view(page).evaluate((e: any) => { e.lost = false; e.loaded = false; });
  await expect(apply(page)).toBeDisabled();
});

// ---- while it runs, and when it can't -------------------------------------------------------------------

test("while it runs the form is off, it says which of the two, and its end is announced", async ({page}) => {
  await simulator(page, {answers: {simulate: [{...S.today, wait: 900}, {...S.tried, wait: 900}]}});
  await type(page, LAWN, "11");
  await press(page, "sim_run").click();
  const running = view(page).locator(".loading");
  await expect(running).toContainText(`${t("sim_running", {period: MARCH})} ${t("sim_part", {at: 1, of: 2})}`);
  await expect(running.locator("[aria-hidden]").last()).toHaveText(/^\d s$/);                // seen, not announced
  await expect(setting(page, LAWN).getByRole("textbox")).toBeDisabled();
  await expect(radio(page, /^February/)).toBeDisabled();
  await expect(running).toContainText(t("sim_part", {at: 2, of: 2}));
  await expect(runs(page)).toBeVisible();
  await expect(running).toHaveCount(0);
  await expect(view(page).locator(".done[role=status]")).toHaveText(t("sim_done"));
});

test("it says that it loads, that the integration isn't, and reads again when it is or the language changes", async ({page}) => {
  const got = await simulator(page, {answers: {simulator: [{...S.info, wait: 600}, S.info]}});
  await expect(view(page).locator(".loading")).toContainText(t("loading"));
  await expect(press(page, "sim_run")).toBeVisible();
  const push = (loaded: boolean) => page.evaluate((v) => (window as any).push(v), {...scene("en", "planned"), loaded});
  await push(false);
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toHaveText(t("unloaded"));
  await expect(press(page, "sim_run")).toBeDisabled();
  await push(true);
  await expect.poll(async () => (await sent(got, "simulator")).map((m: any) => m.language)).toEqual(["en", "en"]);
  await view(page).evaluate((e: any) => { e.locale = {language: "es"}; });
  await expect.poll(async () => (await sent(got, "simulator")).map((m: any) => m.language)).toEqual(["en", "en", "es"]);
});

test("pressed twice at once it runs once; the seconds go on, and stop with it", async ({page}) => {
  const got = await simulator(page, {answers: {simulate: [{...S.today, wait: 2300}]}});
  await page.evaluate(() => {
    const w = window as any, set = w.setInterval, clear = w.clearInterval;
    w.clocks = new Set();
    w.setInterval = (...a: any[]) => { const id = set(...a); w.clocks.add(id); return id; };
    w.clearInterval = (id: any) => { w.clocks.delete(id); clear(id); };
  });
  const status = view(page).locator(".done"), clocks = () => page.evaluate(() => (window as any).clocks.size);
  await expect(status).toHaveText("");
  await press(page, "sim_run").evaluate((e: any) => {
    const b = e.closest("ha-button") ?? e;
    b.click();
    b.click();
  });
  await expect(view(page).locator(".loading [aria-hidden]").last()).toHaveText("1 s");
  await expect(status).toHaveText("");
  expect(await clocks()).toBe(1);
  await expect(status).toHaveText(t("sim_done"));
  expect(await clocks()).toBe(0);
  expect(await sent(got)).toHaveLength(1);
  await press(page, "change").click();
  await press(page, "sim_run").click();
  await expect(press(page, "sim_stop")).toBeVisible();
  await expect(status).toHaveText("");                                                 // the last one's end isn't this one's
});

test("the focus stays where a person took it during a run", async ({page}) => {
  await simulator(page, {answers: {simulate: [{...S.today, wait: 700}]}});
  await press(page, "sim_run").focus();
  await page.keyboard.press("Enter");
  const inner = page.locator("main").getByRole("tab", {name: t("simulator"), exact: true});
  await inner.focus();
  await expect(says(page, t("sim_period", {period: MARCH}))).toBeVisible();
  await expect(inner).toBeFocused();
});

test("Stop that fails says why, and an error leaves no word that it is done", async ({page}) => {
  await simulator(page, {answers: {simulate: [S.today, {...S.today, wait: 700}], simulate_stop: [{code: "x", message: "No"}]}});
  await run(page);
  await press(page, "change").click();
  await press(page, "sim_run").click();
  await press(page, "sim_stop").click();
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveText(t("failed", {error: "No"}));
  await expect(press(page, "sim_run")).toBeEnabled();
  await expect(view(page).locator(".done")).toHaveText("");
});

test("a month that ends just then doesn't change the days under way", async ({page}) => {
  const later = {...S.info, months: S.info.months.map((m: any) => ({...m, ready: m.start === "2027-02-01"}))};
  const got = await simulator(page, {answers: {simulator: [S.info, later]}});
  await type(page, "budget.summer", "1500");
  await run(page);
  expect((await sent(got)).map((m: any) => [m.start, m.days])).toEqual([["2027-03-01", 31], ["2027-03-01", 31]]);
  await expect(says(page, t("sim_period", {period: MARCH}))).toBeVisible();
  await press(page, "change").click();
  await expect(radio(page, new RegExp(`^${t("sim_dates")}`))).toBeChecked();              // no longer offered: the same days, as dates
  await expect(day(page, "sim_first")).toHaveValue("2027-03-01");
});

test("a run of one part doesn't count them", async ({page}) => {
  await simulator(page, {answers: {simulate: [{...S.today, wait: 400}]}});
  await press(page, "sim_run").click();
  await expect(view(page).locator(".loading")).toContainText(t("sim_running", {period: MARCH}));
  await expect(view(page).locator(".loading")).not.toContainText(t("sim_part", {at: 1, of: 1}));
});

test("Stop ends the run, with no second one, and only shows during one of the page's", async ({page}) => {
  const got = await simulator(page, {answers: {simulate: [{wait: 400, code: "sim_stopped", message: "It was stopped."}]}});
  await expect(press(page, "sim_stop")).toHaveCount(0);
  await type(page, LAWN, "11");
  await press(page, "sim_run").click();
  await press(page, "sim_stop").click();
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toContainText("It was stopped.");
  expect(await sent(got, "simulate_stop")).toEqual([{type: "sprink_o_matic/simulate_stop", entry_id: "entry"}]);
  expect(await sent(got)).toHaveLength(1);
  await expect(press(page, "sim_stop")).toHaveCount(0);
  await expect(press(page, "sim_run")).toBeEnabled();
});

test("Stop between the two runs starts no second one", async ({page}) => {
  const got = await simulator(page, {answers: {simulate: [{...S.today, wait: 400}]}});
  await type(page, LAWN, "11");
  await press(page, "sim_run").click();
  await press(page, "sim_stop").click();                                                 // too late for the first
  await expect(view(page).locator(".loading")).toHaveCount(0);
  expect(await sent(got)).toHaveLength(1);
  await expect(runs(page)).toHaveCount(0);
});

for (const [code, level, more] of [["sim_busy", "error", ""], ["sim_settings", "error", ""],
                                   ["sim_too_long", "error", ` ${t("sim_shorter")}`]]) {
  test(`${code} is said as the integration says it, and it can be run again`, async ({page}) => {
    await simulator(page, {answers: {simulate: [{code, message: "The reason."}, S.today]}});
    await press(page, "sim_run").click();
    await expect(alerts(page, level, "sprink-o-matic-simulator")).toHaveText(`The reason.${more}`);
    await expect(press(page, "sim_stop")).toHaveCount(0);
    await run(page);
    await expect(alerts(page, "", "sprink-o-matic-simulator")).toHaveCount(0);
  });
}

test("any other failure says it couldn't", async ({page}) => {
  await simulator(page, {answers: {simulate: [{code: "unknown_error", message: "Boom"}]}});
  await press(page, "sim_run").click();
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveText(t("failed", {error: "Boom"}));
});

test("left during a run, its result is there on coming back, with what was typed", async ({page}) => {
  const got = await simulator(page, {answers: {simulate: [{...S.today, wait: 300}, {...S.tried, wait: 300}]}});
  await type(page, LAWN, "11");
  await press(page, "sim_run").click();
  await page.evaluate(() => (window as any).navigate("/lovelace/home"));
  await expect(page.locator("sprink-o-matic-panel")).toHaveCount(0);
  await page.evaluate((to) => (window as any).navigate(to), `${PANEL}/simulator`);
  await expect(runs(page).locator("th[scope=col]").last()).toHaveText(t("sim_try", {n: 1}));
  expect(await sent(got)).toHaveLength(2);
  expect(got.errors).toEqual([]);
  await press(page, "change").click();
  await expect(setting(page, LAWN).getByRole("textbox")).toHaveValue("11");
});

test("results made before the settings changed say so", async ({page}) => {
  await simulator(page, {answers: {simulator: [S.info, S.info, {...S.info, made_with: "other"}]}});
  await run(page);
  await expect(says(page, t("sim_old"))).toHaveCount(0);
  await tab(page, "home").click();
  await expect(view(page)).toHaveCount(0);
  await page.evaluate((to) => (window as any).navigate(to), `${PANEL}/simulator`);
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toHaveText(t("sim_old"));
});

test("without the connection nothing can be run", async ({page}) => {
  await simulator(page);
  await page.evaluate(() => (window as any).fire("disconnected"));
  await expect(press(page, "sim_run")).toBeDisabled();
  await expect(alerts(page, "warning").first()).toContainText(t("lost"));
});

test("without a rain gauge there is no form, and a way to set one", async ({page}) => {
  await simulator(page, info({rain_gauge: false, first_day: null}));
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toContainText(t("sim_no_gauge"));
  await expect(press(page, "sim_run")).toHaveCount(0);
  await press(page, "sim_inputs").click();
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings/inputs`);
});

test("without a form nothing follows what it says", async ({page}) => {
  await simulator(page, info({rain_gauge: false, first_day: null}));
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toBeVisible();
  expect(await view(page).evaluate((e) => [...e.shadowRoot!.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE)
    .map((n) => n.textContent!.trim()).join(""))).toBe("");
});

test("without enough history there is no form, and it says from when", async ({page}) => {
  await simulator(page, info({first_day: null}));
  await expect(alerts(page, "info", "sprink-o-matic-simulator")).toContainText(t("sim_no_history"));
  await expect(press(page, "sim_run")).toHaveCount(0);
  const alone = await page.context().newPage();
  await simulator(alone, info({first_day: "2027-04-10"}));                                // it has to be over: the day after
  await expect(alerts(alone, "info", "sprink-o-matic-simulator")).toContainText(t("sim_from_day", {day: "April 11, 2027"}));
  await expect(press(alone, "sim_run")).toHaveCount(0);
});

test("what it can try couldn't be read: it says why", async ({page}) => {
  await simulator(page, {answers: {simulator: [{code: "x", message: "No"}]}});
  await expect(alerts(page, "error", "sprink-o-matic-simulator")).toHaveText(t("failed", {error: "No"}));
});

// ---- the nights --------------------------------------------------------------------------------------------

const REASONS: Record<string, [kind: string, tone: string]> = {
  watered: ["watered", "good"], problem: ["problem", "bad"], money: ["problem", "bad"], rain: ["rained", "good"],
  waited: ["waited", "wait"], rested: ["waited", "wait"], not_needed: ["nothing", "off"]};
const nights = (page: Page) => view(page).locator(".night");
const night = (page: Page, date: string) => view(page).locator(`.night[data-day="${date}"]`);
const each = (page: Page) => view(page).locator(".nights");
const told = (page: Page) => each(page).getByRole("status");
const whose = (page: Page, name: string) => each(page).getByRole("group", {name: t("sim_whose")}).getByRole("button", {name, exact: true});
const why = (reason: string, lang = "en") => fill(words(lang), `sim.night.${reason}`, {}, profile(lang));
const press_each = (page: Page) => each(page).getByText(t("sim_each"), {exact: true}).click();

/** `count` nights from `first`, each with its reason from `reasons`, round and round. */
const replay = (report: any, first: string, count: number, reasons: (string | null)[]) => ({...report, days: Array.from({length: count}, (_, i) => {
  const reason = reasons[i % reasons.length];
  return {...report.days[0], date: new Date(Date.parse(first) + i * 86_400_000).toISOString().slice(0, 10), reason,
          says: reason ? [`Lawn: ${reason} ${i + 1}`, "Verge: didn't need water"] : []};
})});

test("each night has one mark, by its reason, and only the marks there are have a key", async ({page}) => {
  const all = [...Object.keys(REASONS), null];
  await simulator(page, {answers: {simulate: [replay(S.today, "2027-03-01", 31, all)]}});
  await run(page);
  await expect(nights(page)).toHaveCount(31);
  for (const [i, reason] of all.entries()) {
    const [kind, tone] = reason ? REASONS[reason] : ["none", "off"], one = nights(page).nth(i);
    await expect(one).toHaveAttribute("data-kind", kind);
    await expect(one).toHaveClass(new RegExp(`\\b${tone}\\b`));
    await expect(one).toHaveAccessibleName(t("day", {day: `${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][i % 7]}, March ${i + 1}`,
      says: reason ? why(reason) : t("sim_open_night")}));
  }
  await expect(each(page).locator(".key li")).toHaveText(Object.keys(REASONS).map((r) => why(r)));
  const few = await page.context().newPage();
  await simulator(few, {answers: {simulate: [replay(S.today, "2027-03-01", 31, ["not_needed", "watered"])]}});
  await run(few);
  await expect(each(few).locator(".key li")).toHaveText([why("watered"), why("not_needed")]);
});

test("a day pressed says what each zone did that night, and pressed again nothing", async ({page}) => {
  await simulator(page, {answers: {simulate: [replay(S.today, "2027-03-01", 31, ["watered", "money", null])]}});
  await run(page);
  await expect(told(page)).toBeEmpty();
  await night(page, "2027-03-02").click();
  await expect(told(page).locator("p")).toHaveText("Tuesday, March 2");
  await expect(told(page).locator("li")).toHaveText(["Lawn: money 2", "Verge: didn't need water"]);
  await expect(night(page, "2027-03-02")).toHaveAttribute("aria-pressed", "true");
  await expect(each(page).locator('.night[aria-pressed="true"]')).toHaveCount(1);
  await expect(each(page).locator('.night[aria-pressed="false"]')).toHaveCount(30);
  await expect(each(page).getByRole("group", {name: t("sim_each"), exact: true}).locator(".night")).toHaveCount(31);
  await expect(says(page, t("sim_each_hint"))).toBeVisible();
  await night(page, "2027-03-03").click();
  await expect(told(page)).toContainText(t("sim_open_night"));
  await night(page, "2027-03-03").click();
  await expect(told(page)).toBeEmpty();
});

test("a last night that watered already, and isn't over when the days end, says both", async ({page}) => {
  const today = replay(S.today, "2027-03-01", 31, ["watered"]);
  today.days[30].says = [];
  await simulator(page, {answers: {simulate: [today]}});
  await run(page);
  const both = `${why("watered")}. ${t("sim_open_night")}`;
  await expect(nights(page).last()).toHaveAttribute("data-kind", "watered");
  await expect(nights(page).last()).toHaveAccessibleName(t("day", {day: "Wednesday, March 31", says: both}));
  await nights(page).last().click();
  await expect(told(page)).toContainText(both);
  await expect(nights(page).first()).toHaveAccessibleName(t("day", {day: "Monday, March 1", says: why("watered")}));
  await expect(each(page).locator(".key li")).toHaveText([why("watered")]);
});

test("the calendar is one stop of the keyboard: inside it the arrows go by days and weeks", async ({page}) => {
  await simulator(page, {answers: {simulate: [replay(S.today, "2027-03-01", 31, ["watered"])]}});
  await run(page);
  const stops = each(page).locator('.night[tabindex="0"]'), on = (d: number) => night(page, `2027-03-${String(d).padStart(2, "0")}`);
  await expect(stops).toHaveCount(1);
  await expect(on(1)).toHaveAttribute("tabindex", "0");
  await expect(each(page).locator('.night[tabindex="-1"]')).toHaveCount(30);
  await on(1).focus();
  for (const [key, to] of [["ArrowLeft", 1], ["ArrowUp", 1], ["ArrowRight", 2], ["ArrowDown", 9], ["ArrowLeft", 8], ["ArrowUp", 1],
                           ["End", 31], ["ArrowRight", 31], ["ArrowDown", 31], ["Home", 1], ["ArrowDown", 8]] as const) {
    await page.keyboard.press(key);
    await expect(on(to), key).toBeFocused();
    await expect(stops).toHaveCount(1);
    await expect(on(to)).toHaveAttribute("tabindex", "0");
  }
  for (const held of ["Alt", "Meta", "Control", "Shift"]) {                                     // the browser's: Back, for one
    const [prevented, focused] = await on(8).evaluate((e, key) => {
      const press = new KeyboardEvent("keydown", {key: "ArrowRight", bubbles: true, composed: true, cancelable: true,
                                                  altKey: key === "Alt", metaKey: key === "Meta", ctrlKey: key === "Control", shiftKey: key === "Shift"});
      e.dispatchEvent(press);
      return [press.defaultPrevented, (e.getRootNode() as ShadowRoot).activeElement === e];
    }, held);
    expect([prevented, focused], held).toEqual([false, true]);
  }
  await page.evaluate(() => addEventListener("keydown", (e) => { (window as any).kept = e.defaultPrevented; }));
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowUp");
  expect(await page.evaluate(() => (window as any).kept)).toBe(true);                    // the page doesn't scroll as well
  await page.keyboard.press("Enter");
  await expect(told(page)).toContainText("Lawn: watered 8");
  await expect(on(8)).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(each(page).locator(".night:focus")).toHaveCount(0);
  await page.keyboard.press("Shift+Tab");
  await expect(on(8)).toBeFocused();                                                             // back to where it was
});

const LAWN_NAME = (({label}) => `Lawn: ${label[0].toLowerCase()}${label.slice(1)}`)(FIELDS.find((f) => f.path === LAWN));

test("the nights are those of the result chosen, and the day stays when it changes", async ({page}) => {
  const answers = {simulate: [replay(S.today, "2027-03-01", 31, ["watered"]), replay(S.tried, "2027-03-01", 31, ["rested"]),
                              replay(S.tried, "2027-03-01", 31, ["money"])]};
  await simulator(page, {answers});
  await run(page);
  await expect(each(page).getByRole("group", {name: t("sim_whose")})).toHaveCount(0);                      // one result: none to choose
  await press(page, "change").click();
  await type(page, LAWN, "11");
  await run(page);
  await expect(whose(page, t("sim_today"))).toHaveAttribute("aria-pressed", "true");
  await night(page, "2027-03-04").click();
  await expect(told(page)).toContainText("Lawn: watered 4");
  await whose(page, trial(1)).click();
  await expect(whose(page, trial(1))).toHaveAttribute("aria-pressed", "true");
  await expect(whose(page, t("sim_today"))).toHaveAttribute("aria-pressed", "false");
  await expect(told(page)).toContainText("Lawn: rested 4");
  await expect(nights(page).first()).toHaveAttribute("data-kind", "waited");
  await expect(each(page)).toContainText(t("sim_against", {name: LAWN_NAME, value: "11 mm", today: "9 mm"}));
  await press(page, "change").click();                                                   // it isn't kept: the next takes its place
  await run(page);
  await expect(whose(page, t("sim_today"))).toHaveAttribute("aria-pressed", "true");
  await expect(told(page)).toContainText("Lawn: watered 4");
  await whose(page, trial(2)).click();
  await expect(told(page)).toContainText("Lawn: money 4");
});

test("every night is under its weekday, over two months, a year's end and six weeks, whatever day the week begins", async ({page}) => {
  for (const [lang, chosen, first] of [["en", "language", 0], ["es", "language", 1], ["es-419", "monday", 1], ["en", "saturday", 6], ["es", "sunday", 0]] as const) {
    await simulator(page, {answers: {simulate: [replay(S.today, "2026-12-19", 31, ["watered"])]}}, lang);
    await page.evaluate((d) => { const p = document.querySelector("sprink-o-matic-panel") as any;
                                 p.hass = {...p.hass, locale: {...p.hass.locale, first_weekday: d}}; }, chosen);
    await view(page).getByRole("button", {name: t("sim_run", {}, lang), exact: true}).click();
    await expect(nights(page)).toHaveCount(31);
    const lefts = await each(page).locator(".weekday").evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().left)));
    expect(new Set(lefts).size).toBe(7);
    const letters = {en: "SMTWTFS", es: "DLMXJVS", "es-419": "DLMMJVS"}[lang];                 // Wednesday is X in Spain alone
    await expect(each(page).locator(".weekday")).toHaveText([...letters.slice(first), ...letters.slice(0, first)]);
    const at = await nights(page).evaluateAll((all) => all.map((e) => ({day: (e as HTMLElement).dataset.day!, text: e.textContent!.trim(),
      left: Math.round(e.getBoundingClientRect().left), top: Math.round(e.getBoundingClientRect().top)})));
    for (const {day: date, left} of at) {
      expect((lefts.findIndex((x) => Math.abs(x - left) < 3) + first) % 7, `${lang} ${chosen} ${date}`).toBe(new Date(date).getUTCDay());
    }
    expect(new Set(at.map((d) => d.top)).size).toBe(first === 6 ? 5 : 6);                                    // it begins on a Saturday
    expect(at.filter((d) => /[a-z]/i.test(d.text)).map((d) => d.day)).toEqual(["2026-12-19", "2027-01-01"]);
  }
});

test("the nights start open on a wide screen and closed on a narrow one, and then only a press moves them", async ({page}) => {
  for (const narrow of [false, true]) {
    const turn = (to: boolean) => page.evaluate((n) => { (document.querySelector("sprink-o-matic-panel") as any).narrow = n; }, to);
    const shown = async (yes: boolean) => { await expect(each(page)).toBeVisible(); await expect(nights(page)).toHaveCount(yes ? 31 : 0); };
    await page.setViewportSize(narrow ? PHONE : {width: 1280, height: 900});
    await simulator(page, {narrow, reload: narrow});
    await run(page);
    await shown(!narrow);
    await turn(!narrow);
    await page.setViewportSize(narrow ? {width: 1280, height: 900} : PHONE);
    await shown(!narrow);
    await press_each(page);
    await shown(narrow);
    await turn(narrow);
    await shown(narrow);
    await press(page, "change").click();
    await run(page);                                                                      // a new run
    await expect(press(page, "change")).toBeVisible();
    await shown(narrow);
    await page.locator("main").getByRole("tab", {name: t("settings"), exact: true}).click();                   // and another page
    await page.locator("main").getByRole("tab", {name: t("simulator"), exact: true}).click();
    await shown(narrow);
  }
});

test("with trials kept and room, the nights are under the table and the trials beside both", async ({page}) => {
  await page.setViewportSize({width: 1280, height: 900});
  await simulator(page);
  await type(page, LAWN, "11");
  await run(page);
  await press(page, "sim_keep").click();
  const box = async (q: string) => (await view(page).locator(q).boundingBox())!;
  const table = await box(".result"), its = await box(".nights"), kept = await box(".kept"), drawn = await box(".charts");
  expect(drawn.x).toBeCloseTo(kept.x, 0);
  expect(drawn.y).toBeGreaterThanOrEqual(kept.y + kept.height);
  expect(drawn.y - kept.y - kept.height).toBeLessThan(20);                                 // nor under the kept ones
  expect(its.x).toBeCloseTo(table.x, 0);
  expect(its.y - table.y - table.height).toBeLessThan(20);                                 // no gap under the table
  expect(its.y).toBeGreaterThanOrEqual(table.y + table.height);
  expect(kept.x).toBeGreaterThan(table.x + table.width);
  expect(kept.y).toBeCloseTo(table.y, 0);
  await page.setViewportSize({width: 700, height: 900});
  const [a, b, c, d] = [await box(".result"), await box(".kept"), await box(".nights"), await box(".charts")];
  expect(a.y < b.y && b.y < c.y && c.y < d.y).toBe(true);
});

// ---- the charts --------------------------------------------------------------------------------------------

const charts = (page: Page) => view(page).locator(".charts");
const press_charts = (page: Page) => charts(page).getByText(t("days_more"), {exact: true}).click();
/** What each chart was given, Home Assistant's; what a screen reader has, always. */
const given = (page: Page): Promise<any[]> => charts(page).locator("ha-chart-base").evaluateAll((all) => all.map((e: any) =>
  ({data: e.data, x: e.options.xAxis, y: e.options.yAxis, label: e.options.xAxis.data.map((n: string, i: number) => {
    const label = e.options.xAxis.axisLabel.formatter(n, i);                          // the real chart asks for those it leaves out too
    return e.options.xAxis.axisLabel.interval(i) ? label : ""; }).filter(Boolean)})));
const figures = (page: Page, i: number) => charts(page).locator(".shares").nth(i).locator("tbody tr").evaluateAll((all) =>
  all.map((tr) => [...tr.children].map((c) => c.textContent!.trim())));

/** `count` days from `first`: each zone's deficit goes up by a mm a day from 1, and it waters on the 3rd day. */
const drying = (report: any, count: number, due_mm: Record<string, number>, {first = "2027-03-01", from = 1} = {}) =>
  ({...replay(report, first, count, ["watered"]), due_mm, ...{days: replay(report, first, count, ["watered"]).days.map((d: any, i: number) => ({...d,
    deficits_mm: Object.fromEntries(Object.keys(due_mm).map((z) => [z, from + i])), litres: i === 2 ? {lawn: 500, verge: 0} : {}}))}});

test("one chart for each result, each zone as a share of its deficit in that result, all to one scale", async ({page}) => {
  await simulator(page, {answers: {simulate: [drying(S.today, 31, {lawn: 10, verge: 5}), drying(S.tried, 31, {lawn: 20, verge: 5})]}});
  await type(page, LAWN, "20");
  await run(page);
  await expect(charts(page).locator("h3")).toHaveText([t("sim_today"), trial(1)]);
  await expect(charts(page).locator("p").first()).toHaveText(t("sim_chart"));
  expect((await figures(page, 0))[3].slice(1)).toEqual(["40%", "80%"]);
  expect((await figures(page, 1))[3].slice(1)).toEqual(["20%", "80%"]);
  expect(await figures(page, 1)).toHaveLength(31);
  if (!hasElements()) return;
  await expect(charts(page).locator(".legend")).toHaveCount(1);
  await expect(charts(page).locator(".legend li")).toHaveText(["Lawn", "Verge", t("days_limit")]);
  const [today, tried] = await given(page);
  expect(today.data.slice(0, 5).map((s: any) => s.id)).toEqual(["lawn", "verge", "lawn-waterings", "verge-waterings", "limit"]);
  expect(today.data[0].data.slice(0, 3)).toEqual([[0, 10, 10], [1, 20, 20], [2, 30, 30]]);
  expect(tried.data[0].data.slice(0, 3)).toEqual([[0, 5, 5], [1, 10, 10], [2, 15, 15]]);
  expect([today, tried].map((c) => [c.data[2].data, c.data[3].data])).toEqual([[[[2, 30, 30]], []], [[[2, 15, 15]], []]]);   // only where water went
  expect(today.data[4].data).toEqual([[0, 100], [30, 100]]);
  expect(today.x.data).toHaveLength(31);
  expect([today.x.type, today.x.boundaryGap]).toEqual(["category", false]);              // from edge to edge
  expect(today.data.filter((s: any) => s.id.endsWith("-waterings")).map((s: any) => s.showAllSymbol)).toEqual([true, true]);
  expect(today.label).toEqual(["Mar 1", "8", "15", "22", "29"]);
});

for (const lang of LANGUAGES) {
  test(`${lang}: the scale is -100% to 200% always; past it a line is flat at the edge with a mark that says so, and the figures stay real`, async ({page}) => {
    const w = (key: string, vars = {}) => t(key, vars, lang);
    await simulator(page, {answers: {simulate: [drying(S.today, 31, {lawn: 10, verge: 5}), drying(S.today, 3, {lawn: 100, verge: 2}, {from: -3})]}}, lang);
    const go = () => view(page).getByRole("button", {name: w("sim_run"), exact: true}).click();
    await go();
    await expect(charts(page).locator("h3")).toHaveCount(1);
    expect((await figures(page, 0)).at(-1)!.slice(1)).toEqual(["310%", "620%"]);
    if (hasElements()) {
      const [{y, data}] = await given(page), of = (id: string) => data.find((s: any) => s.id === id);
      expect(y).toMatchObject({min: -100, max: 200, interval: 100});
      expect(of("verge").data.slice(8, 12)).toEqual([[8, 180, 180], [9, 200, 200], [10, 200, 220], [11, 200, 240]]);
      expect(of("lawn").data.at(-1)).toEqual([30, 200, 310]);
      expect([of("lawn"), of("verge")].map((s: any) => s.encode)).toEqual(Array(2).fill({x: 0, y: 1, tooltip: 2}));      // it tells the real one
      expect([of("lawn-past"), of("verge-past")].map((s: any) => s.data.map((d: any) => [d.value, d.label.formatter, d.label.position, d.label.align])))
        .toEqual([[[[25, 200, 260], w("days_over", {percent: 200}), "bottom", "right"]], [[[20, 200, 420], w("days_over", {percent: 200}), "bottom", "center"]]]);
      expect(of("verge-past")).toMatchObject({type: "line", name: "Verge", color: of("verge").color, showSymbol: true, showAllSymbol: true, symbol: "triangle",
        symbolSize: 8, lineStyle: {width: 0}, label: {show: true, color: expect.stringMatching(/./)}, labelLayout: {hideOverlap: true}, tooltip: {show: false}});
    }
    await view(page).getByRole("button", {name: w("change"), exact: true}).click();
    await go();
    await expect(charts(page).locator(".shares tbody tr")).toHaveCount(3);
    expect((await figures(page, 0)).map((r) => r.slice(1))).toEqual([["-3%", "-150%"], ["-2%", "-100%"], ["-1%", "-50%"]]);
    if (!hasElements()) return;
    const [{y, data}] = await given(page), past = data.filter((s: any) => /-past$/.test(s.id));
    expect(y).toMatchObject({min: -100, max: 200});
    expect(data.find((s: any) => s.id === "verge").data).toEqual([[0, -100, -150], [1, -100, -100], [2, -50, -50]]);
    expect(past.map((s: any) => [s.id, s.data.map((d: any) => [d.value, d.symbolRotate, d.label.formatter, d.label.position, d.label.align])]))
      .toEqual([["verge-past", [[[0, -100, -150], 180, w("days_under", {percent: -100}), "top", "left"]]]]);
  });
}

test("each time a line leaves the scale has its own mark, and a watering out there is at the edge with it", async ({page}) => {
  test.skip(!hasElements());
  const report = drying(S.today, 5, {lawn: 10, verge: 100});
  [30, 5, 21, 25, 22].forEach((mm, i) => { report.days[i].deficits_mm.lawn = mm; });
  await simulator(page, {answers: {simulate: [report]}});
  await run(page);
  const [{data}] = await given(page), of = (id: string) => data.find((s: any) => s.id === id);
  expect(of("lawn-past").data.map((d: any) => [d.value, d.symbolRotate, d.label.align])).toEqual([[[0, 200, 300], 0, "left"], [[3, 200, 250], 0, "center"]]);
  expect(of("lawn-waterings").data).toEqual([[2, 200, 210]]);
  expect(of("verge-past")).toBeUndefined();
});

test("the chart goes under 0% with water to spare, which is said", async ({page}) => {
  await simulator(page, {answers: {simulate: [drying(S.today, 3, {lawn: 100, verge: 100}, {first: "2027-02-27", from: -60})]}});
  await run(page);
  await expect(charts(page).locator("p").first()).toHaveText(`${t("sim_chart")} ${t("days_spare")}`);
  expect((await figures(page, 0)).map((r) => r[1])).toEqual(["-60%", "-59%", "-58%"]);
  if (!hasElements()) return;
  const [{label}] = await given(page);
  expect(label).toEqual(["Feb 27"]);
});

test("a new month says its name on the chart", async ({page}) => {
  test.skip(!hasElements());
  for (const [first, label] of [["2027-02-20", ["Feb 20", "27", "Mar 6"]], ["2027-02-28", ["Feb 28", "Mar 7", "14"]]] as const) {
    await simulator(page, {answers: {simulate: [drying(S.today, 20, {lawn: 10, verge: 10}, {first})]}});
    await run(page);
    expect((await given(page))[0].label).toEqual(label);
    await page.reload();
  }
});

const BED = {...FIELDS.find((f) => f.path === LAWN), path: "zones.bed.due_mm", zone: "Bed"};
const zoneChips = (page: Page, lang = "en") => charts(page).getByRole("group", {name: t("zones", {}, lang), exact: true}).getByRole("button");
const pressed = (all: Locator) => all.evaluateAll((of) => of.filter((e) => e.getAttribute("aria-pressed") === "true").map((e) => e.textContent!.trim()));

for (const [zones, days, apart] of [[2, 31, false], [3, 14, false], [3, 15, true]] as const) {
  test(`${zones} zones over ${days} days: ${apart ? "one zone at a time, by its chip" : "one chart for the result, and no chips"}`, async ({page}) => {
    const due = Object.fromEntries(["lawn", "verge", "bed"].slice(0, zones).map((z) => [z, 10]));
    await simulator(page, {answers: {simulator: [{...S.info, fields: [...FIELDS, BED]}], simulate: [drying(S.today, days, due)]}});
    await run(page);
    const names = ["Lawn", "Verge", "Bed"].slice(0, zones), lines = (c: any) => c.data.slice(0, (apart ? 1 : zones)).map((s: any) => s.name);
    if (!apart) {
      await expect(charts(page).locator("h3")).toHaveText([t("sim_today")]);
      await expect(charts(page).getByRole("group")).toHaveCount(0);
      if (hasElements()) expect((await given(page)).map(lines)).toEqual([names]);
      return;
    }
    await expect(zoneChips(page)).toHaveText(names);
    const looks = new Set();
    for (const name of names) {
      if (name !== "Lawn") await zoneChips(page).filter({hasText: name}).click();                    // the first one at the start
      await expect(charts(page).locator("h3")).toHaveText([`${t("sim_today")}: ${name}`]);
      expect(await pressed(zoneChips(page))).toEqual([name]);
      await expect(charts(page).locator(".shares thead th")).toHaveText([t("days_day"), name]);
      if (!hasElements()) continue;
      const all = await given(page);
      expect(all.map(lines)).toEqual([[name]]);
      await expect(charts(page).locator(".legend li")).toHaveText([name, t("days_limit")]);
      looks.add(all[0].data[0].lineStyle.type);
    }
    if (hasElements()) expect(looks.size).toBe(3);                                                // its own, alone in a chart too
  });
}

for (const lang of LANGUAGES) {
  test(`${lang}: the zone picked is drawn for each result, at most three charts; by the keyboard too, and it stays for the next run`, async ({page}) => {
    const three = (report: any, bed = 10) => drying(report, 31, {lawn: 10, verge: 5, bed}), w = (key: string, vars = {}) => t(key, vars, lang);
    await simulator(page, {answers: {simulator: [{...S.info, fields: [...FIELDS, BED]}],
                                     simulate: [three(S.today), three(S.tried, 20), three(S.tried, 40)]}}, lang);
    const go = (name: string) => view(page).getByRole("button", {name: w(name), exact: true}).first();
    await type(page, LAWN, "20");
    await go("sim_run").click();
    await expect(charts(page).locator("h3")).toHaveText([w("sim_today"), w("sim_try", {n: 1})].map((n) => `${n}: Lawn`));
    await zoneChips(page, lang).nth(2).focus();
    await page.keyboard.press("Enter");
    await expect(zoneChips(page, lang).nth(2)).toBeFocused();
    await expect(charts(page).locator("h3")).toHaveText([w("sim_today"), w("sim_try", {n: 1})].map((n) => `${n}: Bed`));
    expect((await figures(page, 1))[3].slice(1)).toEqual(["20%"]);
    await go("sim_keep").click();
    await go("change").click();
    await type(page, LAWN, "30");
    await go("sim_run").click();
    await expect(charts(page).locator("h3")).toHaveText([w("sim_today"), w("sim_try", {n: 1}), w("sim_try", {n: 2})].map((n) => `${n}: Bed`));
  });
}

test("a zone is drawn alike in every chart and in the legend, though a kept trial has the zones in another order, or one more", async ({page}) => {
  const zone = (f: any) => f.path.startsWith("zones.");
  const was = {...S.info, fields: [...FIELDS, BED]}, now = {...S.info, fields: [...FIELDS.filter((f) => !zone(f)), ...FIELDS.filter(zone).reverse()]};
  await simulator(page, {answers: {simulator: [was, was, now], simulate: [drying(S.today, 14, {lawn: 10, verge: 5, bed: 10}),
    drying(S.tried, 14, {lawn: 20, verge: 5, bed: 10}), {...drying(S.today, 14, {verge: 5, lawn: 10}), made_with: "after"}]}});
  await keep(page, "20");
  await press(page, "change").click();
  await press(page, "sim_reset").click();
  await run(page);
  await expect(charts(page).locator("h3")).toHaveText([t("sim_today"), trial(1)]);
  const heads = (i: number) => charts(page).locator(".shares").nth(i).locator("thead th");
  await expect(heads(0)).toHaveText([t("days_day"), "Verge", "Lawn"]);
  await expect(heads(1)).toHaveText([t("days_day"), "Lawn", "Verge", "Bed"]);
  if (!hasElements()) return;
  const looks = (await given(page)).map((c) => Object.fromEntries(c.data.filter((s: any) => ["lawn", "verge", "bed"].includes(s.id)).map((s: any) =>
    [s.name, [s.lineStyle.type, s.color, c.data.find((d: any) => d.id === `${s.id}-waterings`).symbol]])));
  expect(looks[1]).toMatchObject(looks[0]);
  expect(new Set(Object.values(looks[1]).map((l: any) => l[0])).size).toBe(3);
  await expect(charts(page).locator(".legend li")).toHaveText(["Verge", "Lawn", "Bed", t("days_limit")]);
  const dashes = await charts(page).locator(".legend line").evaluateAll((all) => all.map((e) => e.getAttribute("stroke-dasharray")));
  const drawn = {solid: "none", dashed: "7 4", dotted: "2 3"} as Record<string, string>;
  expect(dashes.slice(0, 3)).toEqual(["Verge", "Lawn", "Bed"].map((z) => drawn[(looks[1][z] as any)[0]]));
});

test("a kept trial with many zones over many days sets the zones apart, though today has few; one that a result lacks has no chart of it", async ({page}) => {
  const now = drying(S.today, 15, {lawn: 10, verge: 5}), info = {...S.info, fields: [...FIELDS, BED]};
  await simulator(page, {answers: {simulator: [info], simulate: [now, drying(S.tried, 15, {lawn: 20, verge: 5, bed: 10}), now]}});
  await keep(page, "20");
  await expect(zoneChips(page)).toHaveText(["Lawn", "Verge", "Bed"]);
  await expect(charts(page).locator("h3")).toHaveText([`${t("sim_today")}: Lawn`, `${trial(1)}: Lawn`]);
  await zoneChips(page).nth(2).click();
  await expect(charts(page).locator("h3")).toHaveText([`${trial(1)}: Bed`]);
  await remove(page, 1).click();                                                                   // and its zone with it
  await expect(charts(page).locator("h3")).toHaveText([t("sim_today")]);
  await expect(zoneChips(page)).toHaveCount(0);
});

test("one day is a point for each zone, with the line at 100% across the chart", async ({page}) => {
  test.skip(!hasElements());
  await simulator(page, {answers: {simulate: [drying(S.today, 1, {lawn: 10, verge: 5}), drying(S.today, 2, {lawn: 10, verge: 5})]}});
  await run(page);
  const read = async () => { const [{data, x, label}] = await given(page);
                             return {points: data.slice(0, 2).map((s: any) => [s.showSymbol, s.data.length]), limit: data.at(-1).data, names: x.data.length, label}; };
  expect(await read()).toEqual({points: [[true, 1], [true, 1]], limit: [[0, 100], [1, 100]], names: 2, label: ["Mar 1"]});
  await press(page, "change").click();
  await run(page);
  await expect.poll(async () => (await read()).points).toEqual([[false, 2], [false, 2]]);
});

test("the charts start as the nights do, by the width, and each is opened and closed by itself", async ({page}) => {
  for (const narrow of [false, true]) {
    await page.setViewportSize(narrow ? PHONE : {width: 1280, height: 900});
    await simulator(page, {narrow, reload: narrow});
    await run(page);
    const shown = (yes: boolean) => expect(charts(page).locator("h3")).toHaveCount(yes ? 1 : 0);
    await expect(charts(page)).toBeVisible();
    await shown(!narrow);
    await press_charts(page);
    await shown(narrow);
    await expect(nights(page)).toHaveCount(narrow ? 0 : 31);
    await press_each(page);
    await expect(nights(page)).toHaveCount(narrow ? 31 : 0);
    await shown(narrow);
    await press(page, "change").click();
    await run(page);
    await expect(press(page, "change")).toBeVisible();
    await shown(narrow);
  }
});

test("a trial of other days has no chart: the charts are those of the table", async ({page}) => {
  await simulator(page);
  await type(page, LAWN, "11");
  await run(page);
  await press(page, "sim_keep").click();
  await expect(charts(page).locator("h3")).toHaveText([t("sim_today"), trial(1)]);
  await press(page, "change").click();
  await radio(page, /^February/).check();
  await press(page, "sim_reset").click();
  await run(page);
  await expect(charts(page).locator("h3")).toHaveText([t("sim_today")]);
});

// ---- for everyone ----------------------------------------------------------------------------------------

for (const lang of LANGUAGES) {
  test(`320 px wide, everything changed and the longest names, nothing goes past the side (${lang})`, async ({page}) => {
    await page.setViewportSize({width: 320, height: 800});
    const w = words(lang), L = fixture(`simulator.${lang}`);
    await simulator(page, {narrow: true}, lang);
    const fits = async (what: string) => expect(await page.evaluate(() => {
      const main = document.querySelector("sprink-o-matic-panel")!.shadowRoot!.querySelector("main")!;
      return Math.max(document.documentElement.scrollWidth, main.scrollWidth) - window.innerWidth;
    }), what).toBeLessThanOrEqual(0);
    await setting(page, "care").getByText(w["page.change"]).click();
    await setting(page, "care").getByRole("radio", {name: new RegExp(`^${L.info.fields[0].choices[0].label}`)}).check();
    for (const [path, value] of [["budget.summer", "1500000"], ["waits.rest_nights", "2"], [LAWN, "11"], ["zones.verge.due_mm", "9"]]) {
      await type(page, path, value);
    }
    await fits("the form");
    await press(page, "sim_run").or(page.getByRole("button", {name: w["page.sim_run"], exact: true})).click();
    await expect(runs(page).locator("th[scope=row]")).toHaveCount(9);
    await fits("the result");
    await each(page).getByText(w["page.sim_each"], {exact: true}).click();
    await expect(nights(page)).toHaveCount(31);
    await night(page, "2027-03-01").click();
    await fits("the nights");
    await charts(page).getByText(w["page.days_more"], {exact: true}).click();
    await expect(charts(page).locator("h3")).toHaveCount(2);
    await fits("the charts");
    expect(await nights(page).evaluateAll((all) => all.filter((e) => e.scrollWidth > e.clientWidth).length)).toBe(0);
    const box = async (q: string) => (await view(page).locator(q).first().boundingBox())!;
    const name = await box(".runs th[scope=row]"), value = await box(".runs tbody td");
    expect(value.y).toBeGreaterThanOrEqual(name.y + name.height - 1);                       // the name above its values
  });
}

test("no figure and no trial's name breaks between two lines, on any phone", async ({page}) => {
  await simulator(page, {chosen: {currency: "UYU"}}, "es");
  await type(page, LAWN, "11");
  await setting(page, "care").getByText(words("es")["page.change"]).click();
  await setting(page, "care").getByRole("radio", {name: /^Conservador/}).check();
  await view(page).getByRole("button", {name: words("es")["page.sim_run"], exact: true}).click();
  await expect(runs(page)).toBeVisible();
  await view(page).getByRole("button", {name: words("es")["page.sim_keep"], exact: true}).click();
  await view(page).getByRole("button", {name: words("es")["page.change"], exact: true}).click();
  await type(page, "budget.summer", "150000");
  await view(page).getByRole("button", {name: words("es")["page.sim_run"], exact: true}).click();
  await expect(runs(page).locator("th[scope=col]")).toHaveCount(3);
  for (let width = 320; width <= 460; width += 10) {
    await page.setViewportSize({width, height: 800});
    const [name, value] = await runs(page).evaluate((e) => ["th[scope=row]", "tbody td"].map((s) => e.querySelector(s)!.getBoundingClientRect().top));
    expect(value - name > 5, `${width}`).toBe(await runs(page).evaluate((e) => e.parentElement!.clientWidth <= 430));      // the name above
    expect(await runs(page).locator("td:not(:empty), th.trial").evaluateAll((all) => all.filter((cell) => {
      const text = document.createRange();
      text.selectNodeContents(cell.firstChild!.nodeType === Node.TEXT_NODE ? cell.firstChild! : cell);
      return new Set([...text.getClientRects()].map((r) => Math.round(r.top))).size > 1;
    }).map((cell) => cell.textContent)), `${width}`).toEqual([]);
    expect(await runs(page).locator("td, th").evaluateAll((all) => all.filter((e) => e.scrollWidth > e.clientWidth && getComputedStyle(e).display !== "none")
      .map((e) => `${e.textContent} ${e.scrollWidth} > ${e.clientWidth}`)), `${width}`).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `${width}`).toBeLessThanOrEqual(0);
  }
});

test("on a phone a row's name goes above its values only with the care's names in three columns", async ({page}) => {
  await page.setViewportSize({width: 420, height: 800});
  await simulator(page);
  const above = () => runs(page).evaluate((e) => {
    const [name, value] = ["th[scope=row]", "tbody td"].map((s) => e.querySelector(s)!.getBoundingClientRect().top);
    return value - name > 5;
  });
  const care = async () => {
    if (await press(page, "change").count()) await press(page, "change").click();
    await setting(page, "care").getByText(t("change")).click();
    await setting(page, "care").getByRole("radio", {name: /^Conservative/}).check();
    await run(page);
  };
  await care();
  expect(await runs(page).evaluate((e) => e.parentElement!.clientWidth)).toBeGreaterThan(340);
  expect(await above()).toBe(false);                                                    // one trial, with the care
  await press(page, "sim_keep").click();
  await again(page, () => type(page, LAWN, "11"));
  await expect.poll(() => columns(page)).toHaveLength(3);
  expect(await above()).toBe(true);
  await simulator(page);
  await keep(page, "11");
  await again(page, () => type(page, LAWN, "12"));
  await expect.poll(() => columns(page)).toHaveLength(3);
  expect(await above()).toBe(false);                                                    // three, of figures alone
});

test("with room, a row's name is beside its values", async ({page}) => {
  await page.setViewportSize({width: 900, height: 800});
  await simulator(page);
  await run(page);
  const name = (await runs(page).locator("th[scope=row]").first().boundingBox())!;
  const value = (await runs(page).locator("tbody td").first().boundingBox())!;
  expect(value.x).toBeGreaterThanOrEqual(name.x + name.width - 1);
  expect(Math.abs(value.y - name.y)).toBeLessThan(name.height);
  await page.setViewportSize({width: 320, height: 800});
  await expect.poll(async () => (await runs(page).locator("tbody td").first().boundingBox())!.y
    - (await runs(page).locator("th[scope=row]").first().boundingBox())!.y).toBeGreaterThan(5);
});

test("the keyboard alone tries a change and reads it", async ({page}) => {
  await page.setViewportSize(PHONE);
  await simulator(page);
  const box = setting(page, LAWN).getByRole("textbox");
  await box.focus();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("11");
  for (let i = 0; i < 10 && !await press(page, "sim_run").evaluate((e) => e.matches(":focus")); i++) await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(runs(page).locator("td.other")).toContainText("11 mm");
});

test("nothing is kept in the browser's storage", async ({page}) => {
  await simulator(page);
  const kept = () => page.evaluate(() => JSON.stringify([{...localStorage}, {...sessionStorage}]));
  const before = await kept();
  await type(page, LAWN, "11");
  await run(page);
  expect(await kept()).toBe(before);
});
