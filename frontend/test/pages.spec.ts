import {expect, test, type Page} from "@playwright/test";
import {open, PANEL, scene, words} from "./harness";

const W = words("en");
const DASHBOARD = "/lovelace/home";
const at = (page: Page) => page.evaluate(() => location.pathname + location.search);
const entries = (page: Page) => page.evaluate(() => history.length);
const arrow = (page: Page) => page.getByRole("button", {name: W["page.back"], exact: true});
const dialog = (page: Page) => page.locator(".dialog");
const goTo = (page: Page, path: string) => page.evaluate((p) => (window as any).navigate(p), path);

const planned = scene("en", "planned");
const dismissing = {...planned, dismissed: scene("en", "planned").dismissed?.length ? planned.dismissed
  : [{key: "x", says: "A warning", at: "1 Dec", holds: true}]};
const PAGES = [["last_night", "last_night"], ["money", "money"], ["tank", "tank"], ["dismissed", "dismissed"],
               ["settings", "settings"], ["debug", "debug"], ["force", "force_open"]] as const;

/** Opened from a dashboard, as from the sidebar. */
const fromDashboard = (page: Page, view: any = dismissing) => open(page, "en", view, {after: DASHBOARD});
const openPage = (page: Page, word: string) => page.getByRole("button", {name: new RegExp(W[`page.${word}`])}).click();

for (const [name, word] of PAGES) {
  test(`${name} has its own address; Back and the arrow both go to the first page, then to the dashboard`, async ({page}) => {
    await fromDashboard(page);
    const before = await entries(page);
    for (const back of [() => page.goBack(), () => arrow(page).click()]) {
      await openPage(page, word);
      await expect.poll(() => at(page)).toBe(`${PANEL}/${name}`);
      expect(await entries(page)).toBe(before + 1);
      await expect(arrow(page)).toBeVisible();
      await back();
      await expect(arrow(page)).toHaveCount(0);
      expect(await at(page)).toBe(PANEL);
    }
    await page.goBack();                                  // not into the page left with the arrow
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });

  test(`${name} comes back after a reload, and its arrow still goes to the first page`, async ({page}) => {
    await fromDashboard(page);
    await openPage(page, word);
    await expect.poll(() => at(page)).toBe(`${PANEL}/${name}`);
    const shown = await page.locator("h2.page").textContent();
    await open(page, "en", dismissing, {reload: true});
    await expect(page.locator("h2.page")).toHaveText(shown!);
    await arrow(page).click();
    await expect.poll(() => at(page)).toBe(PANEL);
    await page.goBack();
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });

  test(`${name} opened by its address: the arrow goes to the first page, adding no entry`, async ({page}) => {
    await open(page, "en", dismissing, {path: `/${name}`});
    const before = await entries(page);
    await expect(page.locator("h2.page")).toBeVisible();
    await arrow(page).click();
    await expect(arrow(page)).toHaveCount(0);
    expect([await at(page), await entries(page)]).toEqual([PANEL, before]);
  });
}

test("the arrow pressed twice at once goes one page up, and works again after", async ({page}) => {
  await fromDashboard(page);
  for (let i = 0; i < 2; i++) {
    await openPage(page, "money");
    await expect.poll(() => at(page)).toBe(`${PANEL}/money`);
    await arrow(page).evaluate((b: HTMLElement) => { b.click(); b.click(); });
    await page.waitForTimeout(200);
    expect(await at(page)).toBe(PANEL);
  }
});

test("a force choice is under the force page: Back, the arrow and Cancel go there", async ({page}) => {
  await fromDashboard(page);
  const choice = planned.force.choices.find((c: any) => !c.press.refused);
  await openPage(page, "force_open");
  for (const back of [() => page.goBack(), () => arrow(page).click(),
                      () => page.getByRole("button", {name: W["page.cancel"], exact: true}).click()]) {
    await page.getByRole("button", {name: new RegExp(choice.label)}).click();
    await expect.poll(() => at(page)).toBe(`${PANEL}/force/${choice.key}`);
    await back();
    await expect.poll(() => at(page)).toBe(`${PANEL}/force`);
    await expect(page.locator("h2.page")).toHaveText(W["page.force_title"]);
  }
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
});

test("a choice opened by its address goes up a page at a time, adding no entry", async ({page}) => {
  await open(page, "en", planned, {path: `/force/${planned.force.choices[0].key}`});
  const before = await entries(page);
  await expect(page.locator("h2.page")).toHaveText(planned.force.choices[0].label);
  await arrow(page).click();
  await expect.poll(() => at(page)).toBe(`${PANEL}/force`);
  await arrow(page).click();
  await expect.poll(() => at(page)).toBe(PANEL);
  expect(await entries(page)).toBe(before);
});

test("a page reached from a dashboard's link: the arrow goes to the first page, then Back to the dashboard", async ({page}) => {
  await open(page, "en", planned, {after: DASHBOARD, path: "/money"});
  await arrow(page).click();
  await expect.poll(() => at(page)).toBe(PANEL);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(DASHBOARD);
});

test("an address the panel doesn't have shows the first page", async ({page}) => {
  await open(page, "en", planned, {path: "/nothing"});
  await expect(arrow(page)).toHaveCount(0);
  await expect(page.locator(".zone").first()).toBeVisible();
});

test("a notice's ?page=force opens the force page also when the panel is already open", async ({page}) => {
  await fromDashboard(page);
  const before = await entries(page);
  await goTo(page, `${PANEL}?page=force`);
  await expect.poll(() => at(page)).toBe(`${PANEL}/force`);
  expect(await entries(page)).toBe(before + 1);           // the link's own entry, which the page's address replaces
  await expect(page.locator("h2.page")).toHaveText(W["page.force_title"]);
  await arrow(page).click();
  await expect.poll(() => at(page)).toBe(PANEL);
});

// ---- dialogs: Back closes the open one first ----

const DIALOGS = [
  ["a question", "watering", (page: Page, view: any) => page.getByRole("button", {name: view.tonight.cut.label}).click()],
  ["a picker", "planned", (page: Page, view: any) =>
    page.getByRole("button", {name: `${W["page.mode"]}: ${view.mode.label}`}).click()],
] as const;

for (const [what, name, ask] of DIALOGS) {
  test(`Back closes ${what} and stays on the page; the next Back leaves`, async ({page}) => {
    const view = scene("en", name);
    const {calls} = await fromDashboard(page, view);
    await ask(page, view);
    await expect(dialog(page)).toBeVisible();
    await page.goBack();
    await expect(dialog(page)).toHaveCount(0);
    expect([await at(page), await calls()]).toEqual([PANEL, []]);
    await page.goBack();
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });

  test(`${what} closed by its button or Escape leaves no entry behind`, async ({page}) => {
    const view = scene("en", name);
    await fromDashboard(page, view);
    for (const close of [() => page.keyboard.press("Escape"), () => dialog(page).getByRole("button").first().click(),
                         () => page.locator(".scrim").click({position: {x: 3, y: 3}})]) {
      if (what === "a picker" && close.toString().includes("first")) continue;      // its buttons choose
      await ask(page, view);
      await close();
      await expect(dialog(page)).toHaveCount(0);
    }
    await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
    await page.goBack();
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });
}

test("a picker's choice and its question are one step: Back closes the question, not the page", async ({page}) => {
  const {calls} = await fromDashboard(page, planned);
  const off = planned.mode.choices.find((c: any) => c.value === "off");
  await page.getByRole("button", {name: `${W["page.mode"]}: ${planned.mode.label}`}).click();
  await dialog(page).getByRole("button", {name: off.action.label}).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await page.goBack();
  await expect(dialog(page)).toHaveCount(0);
  expect([await at(page), await calls()]).toEqual([PANEL, []]);
});

test("asked again at once after a cancel, the question stays, and Back still closes it", async ({page}) => {
  const view = scene("en", "watering");
  await fromDashboard(page, view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await page.locator("sprink-o-matic-panel").evaluate(async (el: any, label: string) => {
    const button = (text: string) => [...el.shadowRoot.querySelectorAll("button")]
      .find((b: any) => b.textContent.trim() === text) as HTMLButtonElement;
    (el.shadowRoot.querySelector(".dialog button") as HTMLButtonElement).click();
    await el.updateComplete;
    button(label).click();
  }, view.tonight.cut.label);
  await page.waitForTimeout(200);
  await expect(dialog(page)).toBeVisible();
  await page.goBack();
  await expect(dialog(page)).toHaveCount(0);
  expect(await at(page)).toBe(PANEL);
});

test("cancelled, asked again and cancelled at once: one step back, not two", async ({page}) => {
  const view = scene("en", "watering");
  await fromDashboard(page, view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await expect(dialog(page)).toBeVisible();
  await page.locator("sprink-o-matic-panel").evaluate(async (el: any, label: string) => {
    const cancel = () => (el.shadowRoot.querySelector(".dialog button") as HTMLButtonElement).click();
    cancel();
    await el.updateComplete;
    ([...el.shadowRoot.querySelectorAll("button")].find((b: any) => b.textContent.trim() === label) as any).click();
    await el.updateComplete;
    cancel();
    await el.updateComplete;
  }, view.tonight.cut.label);
  await page.waitForTimeout(200);
  await expect(dialog(page)).toHaveCount(0);
  expect([await at(page), await page.evaluate(() => history.state?.from)]).toEqual([PANEL, DASHBOARD]);
});

test("a reload with a question open shows the page without it, and one Back leaves", async ({page}) => {
  const view = scene("en", "watering");
  await fromDashboard(page, view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await expect(dialog(page)).toBeVisible();
  await open(page, "en", view, {reload: true});
  await expect(dialog(page)).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(DASHBOARD);
});

test("taken elsewhere with a question open, the question is gone on coming back", async ({page}) => {
  const view = scene("en", "watering");
  await fromDashboard(page, view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await expect(dialog(page)).toBeVisible();
  await goTo(page, `${PANEL}/money`);                     // a notice, or a link
  await expect(dialog(page)).toHaveCount(0);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
  await expect(dialog(page)).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
});
