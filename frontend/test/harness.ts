import {readFileSync} from "node:fs";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";
import {expect, test, type Page} from "@playwright/test";

import {written, type Locale} from "../src/format";
import {RELIED, define} from "./elements";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const BUILT = join(ROOT, "custom_components", "sprink_o_matic", "panel", "panel.js");
export const FIXTURES = join(ROOT, "tests", "fixtures", "panel");
export const ORIGIN = "http://panel.test";
export const PANEL = "/sprink-o-matic";

export const SCENES = ["alert", "closing", "dry_run", "ended_early", "forced", "fresh", "held", "no_window", "off",
                       "outside", "over_budget", "paused", "planned", "probes", "rained", "read_only", "short_night", "user", "waiting",
                       "watering", "week", "wont_water"];
export const LANGUAGES = ["en", "es"] as const;
export const PHONE = {width: 375, height: 812};
export const DESKTOP = {width: 1280, height: 900};

/** The language of the words that the integration answers with: es-419 has those of es, and one it lacks, English. */
const spoken = (lang: string): string => LANGUAGES.find((l) => l === lang.split("-")[0]) ?? "en";

/** The profile of a user who chose the language and a clock of 24 hours, in a garden that pays in euros; `chosen` says otherwise. */
export const profile = (lang: string, chosen: Partial<Locale> = {}): Locale =>
  ({language: lang, number_format: "language", time_format: "24", first_weekday: "language", currency: "EUR", ...chosen});

/** A recorded view, its sentences as the page shows them to that user. */
export function scene(lang: string, name: string, chosen: Partial<Locale> = {}): any {
  return written(JSON.parse(readFileSync(join(FIXTURES, spoken(lang), `${name}.json`), "utf-8")), profile(lang, chosen));
}

export function fixture(name: string): any {
  return JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8"));
}

export function words(lang: string): Record<string, string> {
  return JSON.parse(readFileSync(join(FIXTURES, `words.${spoken(lang)}.json`), "utf-8"));
}

const PAGE = `<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{margin:0}</style></head><body></body></html>`;

/** The page with the panel in it, fed `view` in `lang`; Home Assistant's side is a stand-in that records
 * every service call and websocket command the page makes. Its router is as in Home Assistant 2026.11
 * (`common/navigate.ts`, `ha-panel-custom`): the panel's parent has `navigate`, which writes the entry behind
 * into the history state as `from` and fires `location-changed`; the panel gets `route`, and is taken off when
 * the address is another panel's. `path` is what follows the panel's address; with `after`, the person was on
 * that page of Home Assistant before; `reload` loads the page the browser is on again. The settings' commands
 * (and the simulator's) give the recorded answers, or those in `answers` by command, one a call, the last one again (after `wait` ms).
 * Home Assistant's own elements are there (as copies, ./elements.ts) in the project `elements`, and not in `plain`,
 * where the panel's stand-ins take their place: every test runs on both. */
export async function open(page: Page, lang: string, view: any,
                           opts: {narrow?: boolean; figures?: any; path?: string; after?: string; reload?: boolean;
                                  answers?: Record<string, any[]>; statistics?: any; chosen?: Partial<Locale>} = {}) {
  const errors: string[] = [], mutant = process.env.__STRYKER_ACTIVE_MUTANT__;            // CONTRIBUTING.md, Mutation testing
  if (mutant) await page.addInitScript((activeMutant) => { (window as any).__stryker__ = {activeMutant}; }, mutant);
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.route(`${ORIGIN}/**`, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/panel.js") return route.fulfill({body: readFileSync(BUILT), contentType: "text/javascript"});
    return route.fulfill({body: PAGE, contentType: "text/html"});
  });
  const path = `${PANEL}${opts.path ?? ""}`;
  if (opts.reload) await page.reload();
  else await page.goto(`${ORIGIN}${opts.after ?? path}`);
  if (hasElements()) await page.evaluate(define, RELIED);
  await page.addScriptTag({url: `${ORIGIN}/panel.js`, type: "module"});
  const has = spoken(lang);                                                          // as the integration answers
  await page.evaluate(({lang, view, words, narrow, figures, debug, ledger, prefix, path, settings, answers, statistics, simulator, profile: {currency, ...locale}}) => {
    const w = window as any;
    w.calls = [];
    w.ledgerTotal = ledger.total;
    w.asked = [];
    w.toasts = [];
    document.addEventListener("hass-notification", (e: any) => { w.toasts.push(e.detail.message); });
    w.push = (v: any) => w.listener?.(v);
    const listeners: Record<string, Array<() => void>> = {};
    w.fire = (event: string) => (listeners[event] ?? []).forEach((f) => f());
    const fine = {problems: [], asks: [], confirm: null, changed: true, zone: null, says: []};
    const given: Record<string, any[]> = {get: [], check: [fine], preview: [settings.preview],
                                          save: [{status: "saved", ...fine}], simulator: [simulator.info], simulate: [],
                                          simulate_stop: [{stopping: true}], ...answers};
    const ran = ({settings, care}: any) => settings || care ? simulator.tried : simulator.today;
    const recorded = ({page, zone}: any) => !zone ? settings[page] ?? settings.list       // one zone's page stands for all
      : {...settings.zone, page: {...settings.zone.page, zone}};
    /** The next of the answers given for a command, the last one again and again; one that is an error is thrown. */
    const answered = async (command: string, or = (): any => undefined) => {
      const list = given[command], got = list.length > 1 ? list.shift() : list[0] ?? or();
      if (got.wait) await new Promise((then) => setTimeout(then, got.wait));
      if (got.code || got.success === false) throw got;                        // the second: the connection was lost
      return got;
    };
    const entity = (id: string, state: string, unit = "") =>
      [id, {entity_id: id, state, attributes: {unit_of_measurement: unit}}] as const;
    const hass = {
      language: lang,
      states: Object.fromEntries([entity("sensor.tank", "812", "L"), entity("sensor.flow", "3", "L/min"),
                                  entity("switch.pump", "off")]),
      formatEntityState: (s: any) => `${s.state} ${s.attributes.unit_of_measurement}`.trim(),
      services: {notify: {notify: {}}, script: {tell: {}}, light: {turn_on: {}}},
      locale,
      config: {time_zone: "America/Sao_Paulo", currency},
      connection: {
        addEventListener: (event: string, f: () => void) => { (listeners[event] ??= []).push(f); },
        removeEventListener: (event: string, f: () => void) => {
          listeners[event] = (listeners[event] ?? []).filter((g) => g !== f);
        },
        subscribeMessage: async (cb: (v: any) => void, msg: any) => {
          w.asked.push(msg);
          if (given.subscribe) await answered("subscribe");
          w.listener = cb;
          setTimeout(() => cb(view), 0);
          return () => { w.listener = undefined; w.unsubscribed = (w.unsubscribed ?? 0) + 1; };
        },
      },
      callWS: async (msg: any) => {
        w.asked.push(msg);
        if (msg.type === "sprink_o_matic/words") return words;
        const command = msg.type.replace(/^sprink_o_matic\/(settings\/)?/, "");
        if (command in given) return answered(command, () => command === "simulate" ? ran(msg) : recorded(msg));
        if (msg.type === "sprink_o_matic/debug") return debug;
        if (msg.type === "recorder/statistics_during_period") {
          if (statistics.message) throw statistics;
          return statistics;
        }
        if (msg.type === "sprink_o_matic/ledger") {            // the recorded page, offset as asked
          // the recorded runs stand for the whole ledger: run i is recorded run i % n, numbered so pages differ
          const count = Math.max(0, Math.min(msg.limit, w.ledgerTotal - msg.offset));
          return {total: w.ledgerTotal, offset: msg.offset, runs: Array.from({length: count}, (_, k) =>
            ({...ledger.runs[(msg.offset + k) % ledger.runs.length], n: msg.offset + k}))};
        }
        if (msg.type === "sprink_o_matic/dismiss" || msg.type === "sprink_o_matic/restore") return null;
        if (msg.type === "sprink_o_matic/force_figures") {        // as the backend: the press carries the amount
          const press = {...figures.press, call: {...figures.press.call,
                                                  data: {...figures.press.call.data, amount_mm: msg.amount_mm}}};
          return {...figures, press, amount: {...figures.amount, mm: msg.amount_mm}};
        }
        throw {code: "unknown_command", message: msg.type};
      },
      callService: async (domain: string, service: string, data: any) => {
        w.calls.push({domain, service, data});
        if (given[service]) await answered(service);
      },
    };
    const host = document.createElement("ha-panel-custom") as any;
    const here = () => location.pathname + location.search;
    host.navigate = async (to: string, options: {replace?: boolean} = {}) => {
      if (options.replace) history.replaceState(history.state?.from ? {from: history.state.from} : null, "", to);
      else history.pushState({from: here()}, "", to);
      window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: !!options.replace}}));
      return true;
    };
    w.navigate = host.navigate;
    let shown: string | null = null;
    const show = () => {
      const at = location.pathname;
      if (at === shown) return;                                // as Home Assistant: the path alone is routed
      shown = at;
      if (at !== prefix && !at.startsWith(`${prefix}/`)) return host.replaceChildren();
      const route = {prefix, path: at.slice(prefix.length)};
      if (host.firstChild) { host.firstChild.route = route; return; }
      const el = document.createElement("sprink-o-matic-panel") as any;
      Object.assign(el, {narrow, hass, route});
      host.appendChild(el);
    };
    window.addEventListener("location-changed", show);
    window.addEventListener("popstate", show);
    document.body.appendChild(host);
    show();
    if (path) void host.navigate(path);
  }, {lang, view, words: words(has), narrow: !!opts.narrow, figures: opts.figures ?? null,
      debug: fixture("debug"), ledger: fixture("ledger"), prefix: PANEL, path: opts.after ? path : null,
      settings: fixture(`settings.${has}`), answers: opts.answers ?? {}, statistics: opts.statistics ?? {},
      simulator: fixture(`simulator.${has}`), profile: profile(lang, opts.chosen)});
  await expect(page.locator("sprink-o-matic-panel main")).not.toContainText(/^…$/);
  return {errors, calls: () => page.evaluate(() => (window as any).calls),
          asked: () => page.evaluate(() => (window as any).asked),
          toasts: () => page.evaluate(() => (window as any).toasts)};
}

/** The panel's text, as a person reads it. */
export async function text(page: Page): Promise<string> {
  return page.locator("sprink-o-matic-panel").evaluate((el) => {
    const all = (root: ShadowRoot): string => (root.textContent ?? "") +
      [...root.querySelectorAll("*")].map((e) => e.shadowRoot ? all(e.shadowRoot) : "").join("");
    return all(el.shadowRoot as ShadowRoot);
  });
}

/** Whether this run has copies of Home Assistant's elements, or the panel's stand-ins. */
export const hasElements = () => test.info().project.name === "elements";

/** A tab of the panel, by its name: `home`, `last_night`, `costs`, `tank` or `settings`. */
export const tab = (page: Page, name: string, lang = "en") => tabs(page).filter(
  {hasText: new RegExp(`^\\s*${words(lang)[`page.${name}`]}`)});
export const tabs = (page: Page) => page.locator("#tabbar a, header nav a");

/** The pages a list leads to, by their titles: a press on one goes there. */
export const links = (page: Page, inside = "main") => page.locator(`${inside} nav .title`);
export const link = (page: Page, title: string, inside = "main") => links(page, inside).getByText(title, {exact: true});

/** A message of the page's own: `error`, `warning` or `info`. */
export const alerts = (page: Page, level = "", inside = "main") =>
  page.locator(`${inside} [data-level${level ? `="${level}"` : ""}]`);

/** What Home Assistant's socket gives in place of an answer when it closes first: it has no message of its own. */
export const LOST = {type: "result", success: false, error: {code: 3, message: "Connection lost"}};
export const connection = (page: Page, event: "disconnected" | "ready") => page.evaluate((e) => (window as any).fire(e), event);

/** The question open, as a screen reader has it; and what it says, with its buttons. */
export const dialog = (page: Page) => page.getByRole("dialog");
export const asks = (page: Page) => page.locator("sprink-o-matic-panel .dialog");

/** A choice that says what its options do (./src/panel.ts): opened, one marked, and Save, whose question then comes. */
export async function choose(page: Page, name: "mode" | "care", option: string, lang = "en") {
  const card = page.locator(`.choice.${name}`);
  await opener(page, name, lang).click();
  await card.getByRole("radio", {name: new RegExp(`^${option}`)}).click();
  await card.getByRole("button", {name: words(lang)["page.settings_save"], exact: true}).click();
}
export const opener = (page: Page, name: "mode" | "care", lang = "en") => page.locator(`.choice.${name}`)
  .locator("summary").or(page.locator(`.choice.${name}`).getByRole("button", {name: words(lang)["page.change"]}));

/** The room a phone's own bars take, as its app tells the page. */
export const room = (page: Page, sides: Record<"top" | "bottom" | "left" | "right", number>) => page.evaluate((all) => {
  for (const [side, px] of Object.entries(all)) document.documentElement.style.setProperty(`--safe-area-inset-${side}`, `${px}px`);
}, sides);
