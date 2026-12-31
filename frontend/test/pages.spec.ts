import {expect, test, type Page} from "@playwright/test";
import {LANGUAGES, PANEL, PHONE, choose, asks, dialog, hasElements, link, links, open, scene, tab, tabs, words} from "./harness";

const W = words("en");
const DASHBOARD = "/lovelace/home";
const at = (page: Page) => page.evaluate(() => location.pathname + location.search);
const entries = (page: Page) => page.evaluate(() => history.length);
const arrow = (page: Page) => page.getByRole("button", {name: W["page.back"], exact: true});
const goTo = (page: Page, path: string) => page.evaluate((p) => (window as any).navigate(p), path);

const planned = scene("en", "planned");
const dismissing = {...planned, dismissed: scene("en", "planned").dismissed?.length ? planned.dismissed
  : [{key: "x", says: "A warning", at: "1 Dec", holds: true}]};
const TABS = ["last_night", "costs", "tank", "settings"];
/** The pages under a tab, with the button that opens each. */
const UNDER = [["force", "home", "force_open"], ["dismissed", "home", "dismissed"], ["debug", "settings", "debug"]] as const;
const addressOf = (name: string) => name === "home" ? PANEL : `${PANEL}/${name}`;
const current = (page: Page) => page.locator("#tabbar a[aria-current], header nav a[aria-current]");

/** Opened from a dashboard, as from the sidebar. */
const fromDashboard = (page: Page, view: any = dismissing) => open(page, "en", view, {after: DASHBOARD});
const openPage = (page: Page, word: string) => (word === "force_open"
  ? page.getByRole("button", {name: W["page.force_open"]}) : link(page, W[`page.${word}`])).click();
async function openTab(page: Page, name: string) {
  await tab(page, name).click();
  await expect.poll(() => at(page)).toBe(addressOf(name));
}

test("the tabs, for whom and with what", async ({page}) => {
  const names = (keys: string[]) => keys.map((k) => W[`page.${k}`]);
  for (const [view, shown] of [[planned, ["home", ...TABS]], [{...planned, tank: null}, ["home", "last_night", "costs", "settings"]],
                              [scene("en", "user"), ["home", "last_night", "costs", "tank"]]] as [any, string[]][]) {
    await open(page, "en", view);
    await expect(tabs(page)).toHaveText(names(shown));
  }
});

for (const name of TABS) {
  test(`${name} is a tab with its own address: Back goes to the first page, then to the dashboard`, async ({page}) => {
    await fromDashboard(page);
    const before = await entries(page);
    for (const back of [() => page.goBack(), () => tab(page, "home").click()]) {
      await openTab(page, name);
      expect(await entries(page)).toBe(before + 1);
      await expect(current(page)).toHaveText(await tab(page, name).innerText());
      await expect(arrow(page)).toHaveCount(0);
      await back();
      await expect.poll(() => at(page)).toBe(PANEL);
      await expect(current(page)).toHaveText(W["page.home"]);
    }
    await page.goBack();                                  // not into the tab just left
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });

  test(`${name} comes back after a reload and by its address, with its tab marked`, async ({page}) => {
    await fromDashboard(page);
    await openTab(page, name);
    const shown = await page.locator("h2.page").textContent();
    await open(page, "en", dismissing, {reload: true});
    await expect(page.locator("h2.page")).toHaveText(shown!);
    await openTab(page, "home");
    await open(page, "en", dismissing, {path: `/${name}`});
    await expect(page.locator("h2.page")).toHaveText(shown!);
    await expect(current(page)).toHaveCount(1);
    const before = await entries(page);
    await openTab(page, "home");
    expect(await entries(page)).toBe(before);             // in its place: Back doesn't return to it
  });
}

test("however many tabs were looked at, Back goes to the first page, and then out", async ({page}) => {
  await fromDashboard(page);
  for (const name of [...TABS, ...TABS]) await openTab(page, name);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(DASHBOARD);
});

test("a tab tapped on a page under another takes the place of both; Back is still the first page", async ({page}) => {
  await fromDashboard(page);
  for (const [name, above, word] of UNDER) {
    if (above !== "home") await openTab(page, above);
    await openPage(page, word);
    await expect.poll(() => at(page)).toBe(`${PANEL}/${name}`);
    await openTab(page, "costs");
    await page.goBack();
    await expect.poll(() => at(page)).toBe(PANEL);
  }
  await openTab(page, "settings");
  await openPage(page, "debug");
  await openTab(page, "home");
  await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
});

test("its own tab, tapped on a page under it, goes to the tab's first page", async ({page}) => {
  await fromDashboard(page);
  await openPage(page, "force_open");
  await link(page, planned.force.choices[0].label).click();
  await openTab(page, "home");
  await openTab(page, "settings");
  await links(page, "sprink-o-matic-settings").nth(2).click();
  await links(page, "sprink-o-matic-settings").first().click();
  await expect.poll(() => at(page)).toBe(`${PANEL}/settings/zones/lawn`);
  await openTab(page, "settings");
  await tab(page, "settings").click();                    // the page shown: nothing to do
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(DASHBOARD);
});

test("the address the costs had up to 2026.12.6 still opens them, their tab marked, and Back goes as from any tab", async ({page}) => {
  await fromDashboard(page);
  await goTo(page, `${PANEL}/money`);
  await expect(page.locator("h2.page")).toContainText(W["page.costs"]);
  await expect(current(page)).toHaveText(W["page.costs"]);
  await tab(page, "costs").click();                       // the page shown: nothing to do
  expect(await at(page)).toBe(`${PANEL}/money`);
  await openTab(page, "tank");
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
  await open(page, "en", planned, {path: "/money"});      // by itself, as from a bookmark
  await expect(page.locator(".water")).toBeVisible();
  await tab(page, "home").click();
  await expect.poll(() => at(page)).toBe(PANEL);
});

test("two tabs tapped at once: the last one shows, one Back from the first page", async ({page}) => {
  await fromDashboard(page);
  await openTab(page, "settings");
  await openPage(page, "debug");
  await tabs(page).evaluateAll((all) => {
    (all[1] as HTMLElement).click();
    (all[2] as HTMLElement).click();
  });
  await expect.poll(() => at(page)).toBe(`${PANEL}/costs`);
  await page.waitForTimeout(200);
  expect(await at(page)).toBe(`${PANEL}/costs`);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
});

for (const [name, above, word] of UNDER) {
  test(`${name} is under ${above}: its tab stays marked, and Back and the arrow go there`, async ({page}) => {
    await fromDashboard(page);
    if (above !== "home") await openTab(page, above);
    const before = await entries(page);
    for (const back of [() => page.goBack(), () => arrow(page).click()]) {
      await openPage(page, word);
      await expect.poll(() => at(page)).toBe(`${PANEL}/${name}`);
      expect(await entries(page)).toBe(before + 1);
      await expect(arrow(page)).toBeVisible();
      await expect(current(page)).toHaveText(W[`page.${above}`]);
      await back();
      await expect(arrow(page)).toHaveCount(0);
      expect(await at(page)).toBe(addressOf(above));
    }
  });

  test(`${name} opened by its address, or reloaded: the arrow goes to ${above}, adding no entry`, async ({page}) => {
    await open(page, "en", dismissing, {path: `/${name}`});
    await open(page, "en", dismissing, {reload: true});
    const before = await entries(page);
    await expect(page.locator("h2.page")).toBeVisible();
    await arrow(page).click();
    await expect(arrow(page)).toHaveCount(0);
    expect([await at(page), await entries(page)]).toEqual([addressOf(above), before]);
  });
}

test("a tab this view hasn't is the first page, marked as it: no tank, or not an administrator", async ({page}) => {
  for (const [view, path] of [[{...planned, tank: null}, "/tank"], [scene("en", "user"), "/settings/tank"],
                              [scene("en", "user"), "/debug"]] as [any, string][]) {
    await open(page, "en", view, {path});
    await expect(page.locator(".zone").first()).toBeVisible();
    await expect(current(page)).toHaveText(W["page.home"]);
    await expect(arrow(page)).toHaveCount(0);
  }
});

test("the tabs stay while the integration reloads", async ({page}) => {
  await open(page, "en", planned, {path: "/costs"});
  const were = await tabs(page).allInnerTexts();
  await page.evaluate((version) => (window as any).push({version, loaded: false}), planned.version);
  await expect(page.locator("main [data-level]")).toContainText(W["page.unloaded"]);
  expect(await tabs(page).allInnerTexts()).toEqual(were);
});

for (const lang of LANGUAGES) {
  test(`on the narrowest phone, in ${lang}, every tab is reached, and the one shown is in view`, async ({page}) => {
    await page.setViewportSize({width: 320, height: 640});
    for (const name of ["home", ...TABS]) {
      await open(page, lang, scene(lang, "dry_run"), {narrow: true, path: name === "home" ? "" : `/${name}`});
      await expect(tab(page, name, lang)).toBeInViewport({ratio: 0.99});          // its width is no whole number of pixels
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    }
    for (const name of ["home", ...TABS]) await tab(page, name, lang).click();
  });
}

/** The room a phone's own bars and its camera take, by the names Home Assistant gives them. */
const room = (page: Page, sides: Record<"top" | "bottom" | "left" | "right", number>) => page.evaluate((all) => {
  for (const [side, px] of Object.entries(all)) document.documentElement.style.setProperty(`--safe-area-inset-${side}`, `${px}px`);
}, sides);

for (const width of [320, 375]) {
  test(`at ${width} px the bar begins at the top of the screen, with its title below a phone's own bar`, async ({page}) => {
    await page.setViewportSize({width, height: 812});
    await open(page, "en", planned, {narrow: true});
    for (const inset of [0, 40]) {
      await room(page, {top: inset, bottom: inset, left: 0, right: 0});
      expect((await page.locator("#bar, header").boundingBox())!.y).toBe(0);
      const title = (await page.locator("[slot=header], header h1").boundingBox())!;
      expect(Math.abs(title.y + title.height / 2 - inset - 28), `${inset} px`).toBeLessThanOrEqual(1);
      await page.mouse.move(width / 2, 400);
      await page.mouse.wheel(0, 10_000);
      await expect.poll(async () => { const b = (await page.locator("main").boundingBox())!; return b.y + b.height; },
                        {message: "the page's end, over the phone's own bar"}).toBeLessThan(813 - inset);
    }
  });
}

for (const [width, height, side] of [[812, 375, 12], [932, 430, 24]]) {                    // the tabs at the bottom, and at the top
  test(`on its side, at ${width} px, the page keeps clear of a phone's camera and its own bar`, async ({page}) => {
    await page.setViewportSize({width, height});
    await open(page, "en", planned, {narrow: true});
    await room(page, {top: 0, bottom: 48, left: 59, right: 30});
    if (!hasElements()) expect(await page.locator("header .toolbar").boundingBox()).toMatchObject({x: 59, width: width - 89});
    const last = page.locator("main > :last-child");
    expect(await last.boundingBox()).toMatchObject({x: 59 + side, width: width - 89 - 2 * side});
    await page.mouse.move(width / 2, height / 2);
    await page.mouse.wheel(0, 10_000);
    await expect.poll(async () => { const b = (await last.boundingBox())!; return b.y + b.height; }).toBeLessThanOrEqual(height - 48);
  });
}

test("the tabs stay in view, and a page opened from far down starts at its top", async ({page}) => {
  await page.setViewportSize(PHONE);
  await open(page, "en", planned, {narrow: true});
  const top = async () => (await page.locator("main").boundingBox())!.y, first = await top();
  await page.locator("main > :last-child").evaluate((e) => e.scrollIntoView({block: "end"}));
  expect(await top()).toBeLessThan(first - 100);
  await expect(tab(page, "costs")).toBeInViewport({ratio: 1});
  await openTab(page, "costs");
  await expect.poll(top).toBe(first);
});

test("a tab pressed with a key held is the browser's, which opens its address elsewhere", async ({page}) => {
  await open(page, "en", planned);
  for (const name of ["costs", "home"]) {
    const left = await tab(page, name).evaluate((a: HTMLAnchorElement) => {
      let untouched = false;
      window.addEventListener("click", (e) => { untouched = !e.defaultPrevented; e.preventDefault(); }, {once: true});
      a.dispatchEvent(new MouseEvent("click", {metaKey: true, bubbles: true, composed: true, cancelable: true}));
      return untouched && a.getAttribute("href");
    });
    expect(left).toBe(`${PANEL}/${name}`);
    expect(await at(page)).toBe(PANEL);
  }
  await open(page, "en", planned, {path: "/home"});                          // and that address is the first page
  await expect(page.locator(".zone").first()).toBeVisible();
  await expect(current(page)).toHaveText(W["page.home"]);
});

test("the tabs work from the keyboard, and keep the focus", async ({page}) => {
  await open(page, "en", planned);
  await openTab(page, "last_night");
  await tab(page, "last_night").focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect.poll(() => at(page)).toBe(`${PANEL}/costs`);
  await expect(page.locator("#tabbar a:focus, header nav a:focus")).toHaveText(W["page.costs"]);
});

test("the arrow pressed twice at once goes one page up, and works again after", async ({page}) => {
  await fromDashboard(page);
  for (let i = 0; i < 2; i++) {
    await openPage(page, "force_open");
    await expect.poll(() => at(page)).toBe(`${PANEL}/force`);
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
    await link(page, choice.label).click();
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

test("a page reached from a dashboard's link: its tab, then another, then Back to the dashboard", async ({page}) => {
  await open(page, "en", planned, {after: DASHBOARD, path: "/settings/tank"});
  await openTab(page, "settings");
  await openTab(page, "costs");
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
  ["a question", "watering", PANEL, (page: Page, view: any) => page.getByRole("button", {name: view.tonight.cut.label}).click()],
  ["a choice's question", "planned", `${PANEL}/settings`, async (page: Page, view: any) => {
    const save = page.locator(".choice.mode").getByRole("button", {name: W["page.settings_save"], exact: true});
    await (await save.isVisible() ? save.click() : choose(page, "mode", view.mode.choices[0].action.label));
  }],
] as const;

for (const [what, name, where, ask] of DIALOGS) {
  const opened = (page: Page, view: any) => open(page, "en", view, {after: DASHBOARD, path: where.slice(PANEL.length)});

  test(`Back closes ${what} and stays on the page; the next Back leaves`, async ({page}) => {
    const view = scene("en", name);
    const {calls} = await opened(page, view);
    await ask(page, view);
    await expect(dialog(page)).toBeVisible();
    await page.goBack();
    await expect(dialog(page)).toHaveCount(0);
    expect([await at(page), await calls()]).toEqual([where, []]);
    await page.goBack();
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });

  test(`${what} closed by its button, Escape or outside leaves no entry behind`, async ({page}) => {
    const view = scene("en", name), no = name === "watering" ? view.tonight.cut.no : W["page.cancel"];
    await opened(page, view);
    for (const close of [() => page.keyboard.press("Escape"), () => page.mouse.click(3, 3),
                         () => asks(page).getByRole("button", {name: no, exact: true}).click()]) {
      await ask(page, view);
      await expect(dialog(page)).toBeVisible();
      await close();
      await expect(dialog(page)).toHaveCount(0);
    }
    await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
    await page.goBack();
    await expect.poll(() => at(page)).toBe(DASHBOARD);
  });
}

test("asked again at once after a cancel, the question stays, and Back still closes it", async ({page}) => {
  const view = scene("en", "watering");
  await fromDashboard(page, view);
  await page.getByRole("button", {name: view.tonight.cut.label}).click();
  await page.locator("sprink-o-matic-panel").evaluate(async (el: any) => {
    const button = (inside: string) => el.shadowRoot.querySelector(`${inside} button, ${inside} ha-button`) as HTMLElement;
    button(".dialog").click();
    await el.updateComplete;
    button(".tonight .actions").click();
  });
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
  await page.locator("sprink-o-matic-panel").evaluate(async (el: any) => {
    const button = (inside: string) => el.shadowRoot.querySelector(`${inside} button, ${inside} ha-button`) as HTMLElement;
    const cancel = () => button(".dialog").click();
    cancel();
    await el.updateComplete;
    button(".tonight .actions").click();
    await el.updateComplete;
    cancel();
    await el.updateComplete;
  });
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
  await goTo(page, `${PANEL}/costs`);                     // a notice, or a link
  await expect(dialog(page)).toHaveCount(0);
  await page.goBack();
  await expect.poll(() => at(page)).toBe(PANEL);
  await expect(dialog(page)).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => history.state?.from)).toBe(DASHBOARD);
});
