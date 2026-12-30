// What the panel relies on of Home Assistant's elements, and that it does without them (docs/UX.md, 1).
import {readFileSync, readdirSync} from "node:fs";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";
import {expect, test} from "@playwright/test";

import {RELIED} from "./elements";
import {alerts, hasElements, open, scene, words} from "./harness";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "src");
const source = Object.fromEntries(readdirSync(SRC).map((f) => [f, readFileSync(join(SRC, f), "utf-8")]));
/** Mutation testing rewrites the source, so what is read in it says nothing then (scripts/mutate.py). */
const REWRITTEN = Object.values(source).some((text) => text.includes("stryMutAct_"));
/** Told apart from Home Assistant's: a card is drawn the same without it. */
const FREE = ["ha-card"];

test("an element used is one relied on, each asked for before it is used, and named only in the shared layer", () => {
  test.skip(REWRITTEN);
  const used = (text: string) => new Set([...text.matchAll(/<(ha(?:ss)?-[a-z-]+)/g)].map((m) => m[1]).filter((t) => t !== "ha-panel-custom"));
  const all = Object.values(source).join("\n");
  expect([...used(all)].sort()).toEqual(Object.keys(RELIED).sort());
  for (const [file, text] of Object.entries(source)) {
    if (!["ha.ts", "numbers.ts"].includes(file)) expect([...used(text)], file).toEqual([]);
  }
  const asked = new Set([...all.matchAll(/has\("(ha(?:ss)?-[a-z-]+)"\)/g)].map((m) => m[1]));
  const inside = ["ha-dialog-footer", "ha-settings-row", ...FREE];              // come with one asked for
  expect([...asked].sort()).toEqual(Object.keys(RELIED).filter((t) => !inside.includes(t)).sort());
});

test("every property set on them is one relied on", () => {
  test.skip(REWRITTEN);
  for (const [tag, props] of Object.entries(RELIED)) {
    for (const [, attrs] of Object.values(source).join("\n").matchAll(new RegExp(`<${tag}((?:\\s+[^>$]*(?:\\$\\{[^}]*(?:\\{[^}]*\\}[^}]*)*\\})?)*)`, "g"))) {
      for (const [, name] of attrs.matchAll(/[\s](?:\.|\?)([a-zA-Z]+)=/g)) expect(props, `${tag}: ${name}`).toContain(name);
    }
  }
});

test("without them the browser's log says so once each, and the panel works", async ({page}) => {
  const told: string[] = [];
  page.on("console", (m) => { if (m.type() === "warning") told.push(m.text()); });
  const {errors} = await open(page, "en", scene("en", "short_night"));
  await expect(alerts(page, "warning").first()).toBeVisible();
  await expect(page.getByRole("button", {name: words("en")["page.force_open"]})).toBeEnabled();
  expect(errors).toEqual([]);
  expect(told.length > 0).toBe(!hasElements());
  expect(new Set(told).size).toBe(told.length);
});

test("the debug view's tabs work with either of their elements gone", async ({page}) => {
  test.skip(!hasElements(), "with Home Assistant's");
  for (const gone of ["ha-tab-group", "ha-tab-group-tab"]) {
    const alone = await page.context().newPage();
    await alone.addInitScript((gone) => {
      const define = customElements.define.bind(customElements);
      customElements.define = (tag, ...rest) => { if (tag !== gone) define(tag, ...rest); };
    }, gone);
    await open(alone, "en", scene("en", "planned"), {path: "/debug"});
    await expect(alone.locator("ha-tab-group, ha-tab-group-tab")).toHaveCount(0);
    const tab = alone.getByRole("tab", {name: words("en")["page.debug_last_night"], exact: true});
    await tab.click();
    await expect(tab).toHaveAttribute("aria-selected", "true");
    await alone.close();
  }
});

test("one element gone leaves the others as they are", async ({page}) => {
  test.skip(!hasElements(), "with Home Assistant's");
  await page.addInitScript(() => {
    const define = customElements.define.bind(customElements);
    customElements.define = (tag, ...rest) => { if (tag !== "ha-button") define(tag, ...rest); };
  });
  await open(page, "en", scene("en", "planned"));
  await expect(page.locator("hass-tabs-subpage")).toBeVisible();
  await expect(page.locator("ha-button")).toHaveCount(0);
  await page.getByRole("button", {name: words("en")["page.force_open"]}).click();
  await expect(page.locator("h2.page")).toHaveText(words("en")["page.force_title"]);
});
