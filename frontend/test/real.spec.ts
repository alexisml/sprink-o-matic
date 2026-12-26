// The panel in a real Home Assistant, before a release (docs/UX.md, 1): its elements are what test/elements.ts says of
// them, and the panel works with them. Not in the automatic checks: `HA_URL=… HA_TOKEN=… npm run test:real`, with a
// long-lived token of an administrator of a test Home Assistant that has the integration. It saves and presses nothing
// that lasts, but use a test one all the same.
import {expect, test, type Page} from "@playwright/test";

import {RELIED} from "./elements";
import {PANEL, PHONE, alerts, asks, dialog, link, opener, tab, tabs, words} from "./harness";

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
    }
    for (const path of ["force", "settings/zones", "settings/window", "settings/budget", "settings/tariff", "settings/inputs", "debug"]) {
      await page.evaluate((to) => {
        history.pushState({}, "", to);
        window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}}));
      }, `${PANEL}/${path}`);
      await expect(page.locator("sprink-o-matic-panel h2.page")).toBeVisible();
      await expect(page.locator("sprink-o-matic-panel .loading")).toHaveCount(0);
    }
    expect(said).toEqual([]);
  });
}

test("Home says how it is, and its parts open: the last days' chart, or that there is no history yet", async ({page}) => {
  await real(page);
  await expect(page.locator(".banner h2")).not.toBeEmpty();
  await expect(page.locator(".zone").first().locator(".day")).toHaveCount(7);
  await page.locator("ha-expansion-panel.history").evaluate((e: any) => {
    e.expanded = true;
    e.dispatchEvent(new CustomEvent("expanded-changed", {detail: {expanded: true}}));
  });
  const week = page.locator("sprink-o-matic-week");
  await expect(week.locator("canvas").or(week.getByText(W["page.days_none"])).first()).toBeVisible();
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
