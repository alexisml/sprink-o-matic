// The panel in a real Home Assistant, before a release (docs/UX.md, 1): its elements are what test/elements.ts says of
// them, and the panel works with them. Not in the automatic checks: `HA_URL=… HA_TOKEN=… npm run test:real`, with a
// long-lived token of an administrator of a test Home Assistant that has the integration. What it saves
// or presses it undoes, but use a test one all the same.
import {expect, test, type Page} from "@playwright/test";

import {decimal, localeOf, money, percent, time, written} from "../src/format";
import {RELIED} from "./elements";
import {DESKTOP, PANEL, PHONE, alerts, asks, dialog, link, opener, scene, tab, tabs, text, words} from "./harness";

const {HA_URL = "", HA_TOKEN = ""} = process.env;
const W = words("en");
test.describe.configure({timeout: 60_000});
test.use({actionTimeout: 10_000});

/** The panel at an address of its own, as a person opens it; what the browser's log said comes with it. */
async function real(page: Page, path = ""): Promise<string[]> {
  const said: string[] = [];
  page.on("pageerror", (e) => said.push(String(e)));
  page.on("console", (m) => { if (m.text().startsWith("Sprink-O-Matic")) said.push(m.text()); });
  await page.addInitScript(([url, token]) => {
    localStorage.setItem("hassTokens", JSON.stringify({access_token: token, token_type: "Bearer", refresh_token: "", hassUrl: url,
                                                       clientId: null, expires_in: 1e8, expires: Date.now() + 1e11}));
    localStorage.setItem("selectedLanguage", '"en"');
  }, [HA_URL, HA_TOKEN]);
  await page.goto(`${HA_URL}${PANEL}${path}`);
  await expect(page.locator("sprink-o-matic-panel h2").first()).toBeVisible({timeout: 30_000});
  return said;
}

test("each element is there before the panel draws, with every property set on it", async ({page}) => {
  const said = await real(page);
  const missing = await page.evaluate((relied) => Object.entries(relied).flatMap(([tag, props]) => {
    const has = customElements.get(tag) as any;
    if (!has) return [tag];
    const e = document.createElement(tag);
    return props.filter((p) => !(p in e) && !has.elementProperties?.has(p)).map((p) => `${tag}.${p}`);
  }), RELIED);
  expect(missing).toEqual([]);
  expect(said).toEqual([]);
});

for (const [where, size] of [["phone", PHONE], ["desktop", {width: 1280, height: 900}]] as const) {
  test(`every page draws on a ${where}, with none of the stand-ins`, async ({page}) => {
    await page.setViewportSize(size);
    const said = await real(page);
    for (const name of ["last_night", "costs", "tank", "settings", "home"]) {
      if (!await tab(page, name).count()) continue;                          // no tank
      await tab(page, name).click();
      await expect(tab(page, name)).toHaveAttribute("aria-current", "page");
      await expect(tab(page, name)).toBeInViewport({ratio: 0.99});
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), name).toBeLessThanOrEqual(0);
      expect(await text(page), name).not.toMatch(/[⟦⟧]/);
    }
    for (const path of ["force", "settings/zones", "settings/window", "settings/budget", "settings/tariff", "settings/inputs", "simulator", "debug"]) {
      await page.evaluate((to) => {
        history.pushState({}, "", to);
        window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}}));
      }, `${PANEL}/${path}`);
      await expect(page.locator("sprink-o-matic-panel h2.page")).toBeVisible();
      await expect(page.locator("sprink-o-matic-panel .loading")).toHaveCount(0);
      expect(await text(page), path).not.toMatch(/[⟦⟧]/);
    }
    expect(said).toEqual([]);
  });
}

/** Where the bar begins, the middle of its title, and the end of the tabs' bar, in Home Assistant's frame. */
const framed = (page: Page) => page.locator("hass-tabs-subpage").evaluate((e) => {
  const box = (part: string) => e.shadowRoot!.querySelector(part)!.getBoundingClientRect();
  const bar = box(".toolbar"), title = box(".main-title");
  return {top: bar.top, title: Math.round(title.top + title.height / 2), end: Math.round(box("#tabbar").bottom)};
});

for (const width of [320, 375]) {
  test(`at ${width} px the bars are where Home Assistant's settings have theirs, also under a phone's own bars`, async ({page}) => {
    await page.setViewportSize({width, height: 812});
    await real(page);
    for (const inset of [0, 40]) {
      const inApp = () => page.evaluate((px) => {                              // as Home Assistant's app says it
        for (const side of ["top", "bottom"]) document.documentElement.style.setProperty(`--app-safe-area-inset-${side}`, `${px}px`);
      }, inset);
      await page.goto(`${HA_URL}/config/integrations/dashboard`);
      await expect(page.locator("hass-tabs-subpage .main-title")).toBeVisible();
      await inApp();
      const theirs = await framed(page);
      expect(theirs).toMatchObject({top: 0, end: 812});
      await page.goto(`${HA_URL}${PANEL}`);
      await expect(page.locator("sprink-o-matic-panel h2").first()).toBeVisible();
      await inApp();
      expect(await framed(page), `${inset} px`).toEqual(theirs);
    }
  });
}

test("Home says how it is, and its parts open: the last days' chart, or that there is no history yet", async ({page}) => {
  await real(page);
  await expect(page.locator(".banner h2")).not.toBeEmpty();
  await expect(page.locator(".zone").first().locator(".day")).toHaveCount(7);
  await expect(page.locator(".zone").first()).toContainText(W["page.days"].replace("{days}", "7"));
  await page.locator("ha-expansion-panel.history").evaluate((e: any) => {
    e.expanded = true;
    e.dispatchEvent(new CustomEvent("expanded-changed", {detail: {expanded: true}}));
  });
  const week = page.locator("sprink-o-matic-week");
  await expect(week.locator("canvas").or(week.getByText(W["page.days_none"])).first()).toBeVisible();
});

test("a zone's soil probes say where each is, and how it is worked out", async ({page}) => {
  const said = await real(page);
  const zone = page.locator(".zone").filter({has: page.locator(".probes")}).first();
  test.skip(!await zone.count(), "no zone here has a soil probe");
  const box = zone.locator(".probes"), how = box.locator(".how");
  await zone.locator(".zone-more").locator("[role=button]").first().click();
  await box.locator("[role=button]").first().click();
  const point = (by: string) => W[`probe.point.${by}`].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    .replace("\\{value\\}", "[\\d.,]+");
  const one = `(${["typed", "learned", "none"].map(point).join("|")})`;
  await expect(box.locator("li .points").first()).toBeVisible();
  await expect(box.locator("li .points").first()).toHaveText(new RegExp(`^Soaked: ${one} · Dry: ${one}$`));
  if (await how.count()) {                                                       // none where every reading is typed
    await how.locator("[role=button]").first().click();
    await expect(how).toContainText("a wrong balance gives wrong probes");
    await expect(how.locator("p")).toBeVisible();
  }
  await expect(box).not.toContainText(/⟦|undefined|null|panel\./);
  expect(said).toEqual([]);
});

test("the chart is whole: its lines, axes, marks and legend inside the card, past both ends of its scale too", async ({page}) => {
  for (const width of [320, 412, 1280]) {
    await page.setViewportSize({width, height: 800});
    await real(page);
    await page.evaluate(() => {                             // answered here: this Home Assistant has no days behind it
      const {connection} = (document.querySelector("home-assistant") as any).hass, was = connection.sendMessagePromise.bind(connection);
      const now = Date.now(), hourly = (from: number) => Array.from({length: 7 * 24}, (_, i) => (
        {start: now - (7 * 24 - i) * 3_600_000, mean: from + i / 48}));
      connection.sendMessagePromise = async (m: any) => m.type !== "recorder/statistics_during_period" ? was(m)
        : Object.fromEntries(m.statistic_ids.map((s: string, i: number) => [s, hourly(i ? -20 : 40)]));
    });
    await page.locator("ha-expansion-panel.history [role=button]").first().click();
    const chart = page.locator("sprink-o-matic-week ha-chart-base");
    await expect(chart.locator("canvas").first()).toBeVisible();
    await expect(async () => {
      const at = await chart.evaluate((e: any) => {
        const card = e.getRootNode().host.closest("ha-expansion-panel").getBoundingClientRect(), box = e.getBoundingClientRect();
        const all = e.chart.getZr().storage.getDisplayList(true).filter((x: any) => !x.ignore && !x.invisible).map((x: any) => {
          const r = x.getBoundingRect().clone();
          if (x.transform) r.applyTransform(x.transform);
          return {type: x.type, text: x.style?.text, top: r.y, bottom: r.y + r.height, left: r.x, right: r.x + r.width};
        });
        const axis = e.chart.getModel().getComponent("yAxis").axis.scale.getExtent();
        e.chart.dispatchAction({type: "showTip", seriesIndex: 0, dataIndex: 100});
        const told = [...e.shadowRoot.querySelectorAll("*")].map((x: any) => x.textContent).find((x: string) => /\d%/.test(x)) ?? "";
        const real = e.data.slice(0, 2).map((s: any) => s.data[100][2]);
        return {all, axis, told, real, inside: box.bottom <= card.bottom && box.right <= card.right, width: box.width, height: box.height,
                texts: all.filter((x: any) => x.text).map((x: any) => x.text)};
      });
      expect(at.axis).toEqual([-100, 200]);
      expect(at.real[0]).toBeGreaterThan(200);
      expect(at.real[1]).toBeLessThan(-100);
      for (const percent of at.real) expect(at.told).toContain(`${percent}%`);                       // the real ones, not the edge's
      expect(at.told).not.toContain("200%");
      expect(at.inside).toBe(true);
      expect(at.texts).toEqual(expect.arrayContaining(["-100%", "0%", "100%", "200%", expect.stringMatching(/^\D+$/),
        ...([["over", 200], ["under", -100]] as const).map(([end, percent]) => W[`page.days_${end}`].replace("{percent}", String(percent)))]));
      expect(at.all.filter((x: any) => x.text && (x.top < 0 || x.left < 0 || x.bottom > at.height || x.right > at.width))).toEqual([]);
    }).toPass({timeout: 10_000});
  }
});

for (const [where, size] of [["phone", {width: 375, height: 700}], ["desktop", DESKTOP]] as const) {
  for (const how of ["click", "Enter"]) {
    test(`the way from the costs to the house's use shows its field, by ${how} on a ${where}`, async ({page}) => {
      await page.setViewportSize(size);
      await real(page, "/costs");
      const link = page.locator(".money .by a"), field = page.locator(".setting[data-key=budget_expected_house_m3]");
      if (how === "click") await link.click();
      else {
        await link.focus();
        await page.keyboard.press("Enter");
      }
      await expect(field.getByRole("textbox").or(field.getByRole("spinbutton"))).toBeAttached();
      await page.waitForTimeout(1500);                                         // where it stays, not where it passes
      await expect(field).toBeInViewport({ratio: 0.99});
    });
  }
}

test("a day's sentence shows beside its mark by a pointer and by focus, and goes at a press or Escape", async ({page}) => {
  await real(page);
  const day = page.locator(".zone").first().locator(".day").first(), beside = page.locator("ha-tooltip[open]");
  const name = await day.getAttribute("aria-label");
  await expect(day).toHaveAccessibleName(name!);
  await day.hover();
  await expect(beside).toHaveText(name!);
  await day.click();
  await expect(beside).toHaveCount(0);
  await expect(page.locator(".picked")).toHaveText(name!);
  await page.mouse.move(0, 0);
  await page.locator(".zone").first().locator(".day").nth(1).focus();
  await expect(beside).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(beside).toHaveCount(0);
});

test.describe("on a touch screen", () => {
  test.use({hasTouch: true, viewport: {width: 375, height: 812}});
  test("a tap says a day under the marks, and opens nothing beside it", async ({page}) => {
    await real(page);
    const day = page.locator(".zone").first().locator(".day").first();
    await day.tap();
    await expect(page.locator(".picked")).toHaveText((await day.getAttribute("aria-label"))!);
    await page.waitForTimeout(700);                                                // longer than a tooltip waits to show
    await expect(page.locator("ha-tooltip[open]")).toHaveCount(0);
  });
});

test("the tabs, Back and the arrow", async ({page}) => {
  await real(page);
  const at = () => page.evaluate(() => location.pathname);
  await tab(page, "costs").click();
  await expect.poll(at).toBe(`${PANEL}/costs`);
  await page.goBack();
  await expect(tab(page, "home")).toHaveAttribute("aria-current", "page");
  await page.getByRole("button", {name: W["page.force_open"]}).click();
  await expect.poll(at).toBe(`${PANEL}/force`);
  await tab(page, "home").click();                                           // the tab it is under
  await expect.poll(at).toBe(PANEL);
  await expect(tabs(page).and(page.locator("[aria-current]"))).toHaveCount(1);
});

test("a choice opens, says what each option does, asks on Save, and Escape and Back leave it as it was", async ({page}) => {
  await real(page, "/settings");
  const mode = page.locator(".choice.mode"), save = mode.getByRole("button", {name: W["page.settings_save"], exact: true});
  const was = await mode.innerText();
  await opener(page, "mode").click();
  await expect(mode.getByRole("radio")).toHaveCount(3);
  for (const m of ["off", "dry_run", "live"]) await expect(mode.getByText(W[`mode.${m}`]).last()).toBeVisible();
  await expect(save).toBeDisabled();
  const checked = await mode.getByRole("radio").evaluateAll((all) => all.findIndex((r: any) =>
    r.checked || r.getAttribute("aria-checked") === "true"));
  await mode.getByText(W[`mode.${["off", "dry_run", "live"][(checked + 1) % 3]}`]).last().click();
  for (const close of [() => page.keyboard.press("Escape"), () => page.goBack()]) {
    await save.click();
    await expect(dialog(page)).toBeVisible();
    await expect(asks(page).locator("p")).toBeVisible();
    await close();
    await expect(asks(page)).toHaveCount(0);
  }
  await mode.getByRole("button", {name: W["page.cancel"], exact: true}).click();
  expect(await mode.innerText()).toBe(was);
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).overflow)).not.toBe("hidden");
});

test("a setting is typed, marked and discarded; a comma is the decimal sign", async ({page}) => {
  await real(page, "/settings/tank");
  const field = page.locator('.setting[data-key="tank_reserve_l"]').getByRole("textbox"), was = await field.inputValue();
  await expect(page.locator('.setting[data-key="tank_reserve_l"]').getByText("L", {exact: true})).toBeVisible();    // its unit
  await field.fill("");
  await field.pressSequentially("12,5");
  await expect(field).toHaveValue("12,5");
  await expect(page.locator(".save.pending")).toBeVisible();
  await expect(page.locator("#tabbar .badge, header .mark")).toBeVisible();
  await page.getByRole("button", {name: W["page.settings_discard"], exact: true}).click();
  await expect(field).toHaveValue(was);
  const advanced = page.locator(".advanced").getByRole("switch", {name: W["page.settings_advanced"]});
  const count = () => page.locator(".setting").count(), before = await count();
  await expect(advanced).toBeAttached();                                     // it has its name
  await page.locator(".advanced ha-switch").click();
  await expect.poll(count).not.toBe(before);
  await page.locator(".about-more").getByRole("button").click();
  await expect(page.locator(".about-more a")).toBeVisible();
});

test("a wrong value is said by its field, in its own words", async ({page}) => {
  await real(page, "/settings/waits");
  const setting = page.locator('.setting[data-key="waits_gust_kmh"]');
  await setting.getByRole("textbox").fill("999");
  await expect(setting.getByText(/from 0 to 200/)).toBeVisible();
  await expect(alerts(page, "error")).toHaveCount(0);
});

test("a time is emptied, and the twelve months are named", async ({page}) => {
  await real(page, "/settings/window");
  await expect(page.locator('.setting[data-key="window_start_at"] ha-selector')).toBeVisible();
  await real(page, "/settings/budget?show=budget_summer_months");
  await expect(page.locator('.setting[data-key="budget_summer_months"]').getByRole("checkbox")).toHaveCount(12);
  await page.goto(`${HA_URL}${PANEL}/settings`);
  await expect(link(page, "Tank and meters")).toBeVisible();
});

test("the simulator replays days with another deficit, or says that it has no history for it", async ({page}) => {
  await real(page, "/simulator");
  const view = page.locator("sprink-o-matic-simulator"), press = (word: string) => view.getByRole("button", {name: W[word], exact: true});
  const deficit = view.locator('.setting[data-key^="zones."]').first().getByRole("textbox");
  const short = view.getByText(W["page.sim_no_history"]).or(view.getByText(W["page.sim_no_gauge"]))
    .or(view.getByText(W["page.sim_from_day"].split("{")[0]));
  await expect(deficit.or(short)).toBeVisible();
  if (await short.count()) return;
  await deficit.fill("20");
  await press("page.sim_run").click();
  await expect(view.locator(".runs .other")).toContainText("20 mm", {timeout: 60_000});
  await expect(press("page.change")).toBeFocused();
  const drawn = view.locator(".charts ha-chart-base");                 // open: the screen is wide
  await expect(drawn).toHaveCount(2);
  await expect(drawn.locator("canvas").first()).toBeVisible();
  const usual = page.viewportSize()!;
  for (const width of [375, 1280]) {
    await page.setViewportSize({width, height: 800});
    await expect.poll(() => drawn.first().evaluate((e: any) => e.chart.getWidth() < 375)).toBe(width === 375);
    await expect(async () => {                                           // every watering has its dot, not only under a date
      for (const {asked, shown} of await drawn.evaluateAll((all) => all.map((e: any) => {
        const of = e.data.filter((s: any) => s.id.endsWith("-waterings")).map((s: any) => e.chart.getModel().getSeries().find((x: any) => x.id === s.id).getData());
        return {asked: e.data.filter((s: any) => s.id.endsWith("-waterings")).flatMap((s: any) => s.data).length,
                shown: of.reduce((n: number, d: any) => n + [...Array(d.count()).keys()].filter((i) => d.getItemGraphicEl(i)).length, 0)};
      }))) {
        expect(asked).toBeGreaterThan(0);
        expect(shown).toBe(asked);
      }
    }).toPass({timeout: 10_000});
  }
  await page.setViewportSize(usual);
  await view.getByRole("button", {name: W["page.sim_apply"]}).click();                 // asked, and answered no
  const asked = page.locator("sprink-o-matic-panel .dialog");
  await expect(asked.locator(".changes")).toContainText("→ 20 mm");
  // A question's title has one line, cut with no sign of it: this one's, and every other's
  for (const wide of [1280, 375]) {
    await page.setViewportSize({width: wide, height: 800});
    for (const lang of ["en", "es"] as const) {
      const w = words(lang), {mode, money} = scene(lang, "planned");
      const named = {mode: mode.choices, care: money.care.choices};
      const titles = Object.keys(w).filter((k) => k.startsWith("ask.")).flatMap((k) =>
        k === "ask.mode" ? named.mode.map((c: any) => w[k].replace("{mode}", c.action.label))
          : k === "ask.budget_care" ? named.care.map((c: any) => w[k].replace("{care}", c.action.label)) : [w[k]]);
      expect(titles.length, titles.join()).toBe(13);                                   // 3 modes, 5 levels, 5 of their own
      for (const title of [...titles, w["page.sim_apply_ask"].replace("{name}", w["page.sim_try"].replace("{n}", "10")), w["page.sim_back_ask"]]) {
        await asked.first().evaluate((e: any, to) => { e.headerTitle = to; }, title);
        await expect(asked.first().getByText(title, {exact: true})).toBeVisible();
        expect(await asked.first().locator(".header-title").evaluate((e) => e.scrollWidth - e.clientWidth), `${wide} ${title}`).toBe(0);
      }
    }
  }
  await page.setViewportSize(usual);
  await asked.getByRole("button", {name: W["page.cancel"], exact: true}).click();
  await expect(asked).toHaveCount(0);
  await expect(view.getByRole("button", {name: W["page.sim_apply"]})).toBeEnabled();
  await expect(alerts(page, "error")).toHaveCount(0);
});

/** The connection drops as each message that says one of `texts` goes out: Home Assistant does it, and nobody hears. */
async function deafTo(page: Page, ...texts: string[]): Promise<void> {
  await page.evaluate((said) => {
    const {connection} = (document.querySelector("home-assistant") as any).hass, was = connection.sendMessage.bind(connection);
    const left = new Set(said), make = connection.options.createSocket;
    connection.options.createSocket = async (o: any) => {            // down long enough to be seen
      await new Promise((again) => setTimeout(again, 2000));
      return make(o);
    };
    connection.sendMessage = (m: any, id: number) => {
      was(m, id);
      const now = [...left].find((x) => JSON.stringify(m).includes(x));
      if (now && left.delete(now)) connection.socket.close();
    };
  }, texts);
}

const service = (page: Page, domain: string, name: string, data: object) => page.evaluate(([d, n, x]) =>
  (document.querySelector("home-assistant") as any).hass.callService(d, n, x), [domain, name, data] as const);

test("a force pressed as the connection drops isn't said to have failed: once back, it shows it is set", async ({page}) => {
  test.setTimeout(240_000);
  await real(page);
  const mode = await page.evaluate(() => (document.querySelector("home-assistant") as any).hass.states["select.sprink_o_matic_mode"].state);
  await service(page, "select", "select_option", {entity_id: "select.sprink_o_matic_mode", option: "dry_run"});
  try {
    await real(page, "/force/force_full_tonight");
    const main = page.locator("sprink-o-matic-panel main"), button = main.getByRole("button", {name: W["force_full_tonight"] ?? /tonight/i});
    // Inside its window, a night that hasn't begun does so at the next minute's step, and that spends its mark. So the
    // press waits until the next night to begin isn't about to: this one has begun, or it is more than a minute away.
    await expect.poll(() => page.locator("sprink-o-matic-panel").evaluate(({view: {tonight}}: any) =>
      tonight.under_way || !tonight.window?.start || Date.parse(tonight.window.start) > Date.now() + 60_000), {timeout: 150_000}).toBe(true);
    await deafTo(page, '"service":"force"');
    await button.last().click();
    await expect(main.locator(".failed")).toHaveText(new RegExp(W["page.lost_answer"]));
    await expect(main.locator(".failed")).toHaveAttribute("data-level", "warning");
    await expect(main.locator(".failed")).toHaveCount(0, {timeout: 20_000});
    await real(page, "/force");
    await expect(page.locator("sprink-o-matic-panel").getByRole("button", {name: "Cancel the watering"})).toBeVisible();
  } finally {
    await service(page, "sprink_o_matic", "cancel_force", {}).catch(() => undefined);
    await service(page, "select", "select_option", {entity_id: "select.sprink_o_matic_mode", option: mode});
  }
});

test("the debug view asked for as the connection drops says so, and is read once it is back", async ({page}) => {
  await real(page);
  await deafTo(page, "sprink_o_matic/debug");
  await page.evaluate((to) => {
    history.pushState({}, "", to);
    window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}}));
  }, `${PANEL}/debug`);
  const debug = page.locator("sprink-o-matic-debug");
  await expect(debug.getByText(W["page.lost_answer"])).toBeVisible();
  await expect(debug.locator("h3").first()).toBeVisible({timeout: 20_000});
  await expect(debug.getByText(W["page.lost_answer"])).toHaveCount(0);
});

test.describe("the profile's formats", () => {
  test.use({timezoneId: "UTC"});                                                         // a test Home Assistant's own

  /** The profile's choice, as its page sends it, once it is in use. */
  async function choose(page: Page, what: "number" | "time", chosen: string): Promise<void> {
    await page.evaluate(([event, detail]) => document.querySelector("home-assistant")!.dispatchEvent(new CustomEvent(event, {detail})),
                        [`hass-${what}-format-select`, chosen]);
    await page.waitForFunction(([key, is]) => (document.querySelector("home-assistant") as any).hass.locale[key] === is, [`${what}_format`, chosen]);
  }

  test("numbers, money and hours are as Home Assistant's own formatter has them, and the open page follows", async ({page}) => {
    await real(page);
    const seen = async (numbers: string, hours: string) => {
      await choose(page, "number", numbers);
      await choose(page, "time", hours);
      const at = "2026-03-06T17:05:00+00:00";
      const {hass, its} = await page.evaluate((at) => {
        const {locale, config, formatEntityState} = (document.querySelector("home-assistant") as any).hass;
        const as = (state: string, attributes: object) =>
          formatEntityState({entity_id: "sensor.invented", state, attributes, last_changed: at, last_updated: at, context: {}});
        return {hass: {locale, config: {currency: config.currency}, language: locale.language}, its: {
          litres: as("12345.5", {unit_of_measurement: "L"}), few: as("1234", {unit_of_measurement: "L"}),
          share: as("12", {unit_of_measurement: "%"}),
          cost: as("1240", {device_class: "monetary", unit_of_measurement: config.currency}), at: as(at, {device_class: "timestamp"})}};
      }, at);
      const l = localeOf(hass as any, {language: "en"}), same = (s: string) => s.replace(/\s/g, " ").replaceAll("’", "'");
      const ours = {litres: `${decimal(12345.5, l)} L`, few: `${decimal(1234, l)} L`, cost: money(1240, l), share: percent(12, l)};
      for (const [k, s] of Object.entries(ours)) expect(same(s), `${k}, ${numbers}`).toBe(same(its[k as keyof typeof ours]));
      expect(same(its.at)).toContain(same(time(at, l)));
      const spent = await page.locator("sprink-o-matic-panel").evaluate((e: any) => e.view.money.spent);
      await expect(page.locator("sprink-o-matic-panel main")).toContainText(written(spent, l));
    };
    try {
      for (const numbers of ["comma_decimal", "decimal_comma", "space_comma", "quote_decimal", "none", "system"]) await seen(numbers, "12");
      await seen("language", "24");
    } finally {
      await choose(page, "number", "language");
      await choose(page, "time", "language");
    }
  });

  test("a sum that a sensor shows has the decimals Home Assistant gives it, as they are changed there (D-90)", async ({page}) => {
    await real(page);
    await tab(page, "costs").click();
    const its = () => page.evaluate(() => {
      const {hass} = document.querySelector("home-assistant") as any;
      const [id] = Object.entries<any>(hass.entities).find(([, e]) => e.platform === "sprink_o_matic" && e.translation_key === "month_cost")!;
      return {id, says: hass.formatEntityState(hass.states[id]) as string};
    });
    const set = async (display_precision: number | null) => page.evaluate(async ([entity_id, display_precision]) =>
      (document.querySelector("home-assistant") as any).hass.callWS({type: "config/entity_registry/update", entity_id,
        options_domain: "sensor", options: display_precision === null ? null : {display_precision}}), [(await its()).id, display_precision] as const);
    const decimals = (says: string) => says.replace(/[^\d.]/g, "").split(".")[1]?.length ?? 0;
    try {
      for (const [chosen, shown] of [[null, 2], [0, 0], [3, 3]] as const) {
        await set(chosen);
        await expect.poll(async () => decimals((await its()).says)).toBe(shown);
        await expect(page.locator("sprink-o-matic-panel main .lead").first()).toContainText((await its()).says);
      }
    } finally {
      await set(null);
    }
  });
});
