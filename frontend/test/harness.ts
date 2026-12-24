import {readFileSync} from "node:fs";
import {dirname, join} from "node:path";
import {fileURLToPath} from "node:url";
import {expect, type Page} from "@playwright/test";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const BUILT = join(ROOT, "custom_components", "sprink_o_matic", "panel", "panel.js");
export const FIXTURES = join(ROOT, "tests", "fixtures", "panel");
export const ORIGIN = "http://panel.test";
export const PANEL = "/sprink-o-matic";

export const SCENES = ["alert", "closing", "dry_run", "ended_early", "forced", "fresh", "no_window", "off",
                       "outside", "over_budget", "paused", "planned", "probes", "read_only", "short_night", "user", "waiting",
                       "watering"];
export const LANGUAGES = ["en", "es"] as const;
export const PHONE = {width: 375, height: 812};
export const DESKTOP = {width: 1280, height: 900};

export function scene(lang: string, name: string): any {
  return JSON.parse(readFileSync(join(FIXTURES, lang, `${name}.json`), "utf-8"));
}

export function fixture(name: string): any {
  return JSON.parse(readFileSync(join(FIXTURES, `${name}.json`), "utf-8"));
}

export function words(lang: string): Record<string, string> {
  return JSON.parse(readFileSync(join(FIXTURES, `words.${lang}.json`), "utf-8"));
}

const PAGE = `<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{margin:0}</style></head><body></body></html>`;

/** The page with the panel in it, fed `view` in `lang`; Home Assistant's side is a stand-in that records
 * every service call and websocket command the page makes. Its router is as in Home Assistant 2026.11
 * (`common/navigate.ts`, `ha-panel-custom`): the panel's parent has `navigate`, which writes the entry behind
 * into the history state as `from` and fires `location-changed`; the panel gets `route`, and is taken off when
 * the address is another panel's. `path` is what follows the panel's address; with `after`, the person was on
 * that page of Home Assistant before; `reload` loads the page the browser is on again. The settings' commands
 * give the recorded answers, or those in `answers` by command, one a call, the last one again (after `wait` ms); `picker` puts a
 * stand-in where Home Assistant's own entity picker is. */
export async function open(page: Page, lang: string, view: any,
                           opts: {narrow?: boolean; figures?: any; path?: string; after?: string; reload?: boolean;
                                  answers?: Record<string, any[]>; picker?: boolean} = {}) {
  const errors: string[] = [];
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
  if (opts.picker) await page.evaluate(() => customElements.define("ha-selector", class extends HTMLElement {}));
  await page.addScriptTag({url: `${ORIGIN}/panel.js`, type: "module"});
  const has = (LANGUAGES as readonly string[]).includes(lang) ? lang : "en";       // as the integration answers
  await page.evaluate(({lang, view, words, narrow, figures, debug, ledger, prefix, path, settings, answers}) => {
    const w = window as any;
    w.calls = [];
    w.ledgerTotal = ledger.total;
    w.asked = [];
    w.push = (v: any) => w.listener?.(v);
    const listeners: Record<string, Array<() => void>> = {};
    w.fire = (event: string) => (listeners[event] ?? []).forEach((f) => f());
    const fine = {problems: [], asks: [], confirm: null, changed: true, zone: null, says: []};
    const given: Record<string, any[]> = {get: [], check: [fine], preview: [settings.preview],
                                          save: [{status: "saved", ...fine}], ...answers};
    const recorded = ({page, zone}: any) => !zone ? settings[page] ?? settings.list       // one zone's page stands for all
      : {...settings.zone, page: {...settings.zone.page, zone}};
    const entity = (id: string, state: string, unit = "") =>
      [id, {entity_id: id, state, attributes: {unit_of_measurement: unit}}] as const;
    const hass = {
      language: lang,
      states: Object.fromEntries([entity("sensor.tank", "812", "L"), entity("sensor.flow", "3", "L/min"),
                                  entity("switch.pump", "off")]),
      formatEntityState: (s: any) => `${s.state} ${s.attributes.unit_of_measurement}`.trim(),
      services: {notify: {notify: {}}, script: {tell: {}}, light: {turn_on: {}}},
      locale: {language: lang},
      connection: {
        addEventListener: (event: string, f: () => void) => { (listeners[event] ??= []).push(f); },
        removeEventListener: (event: string, f: () => void) => {
          listeners[event] = (listeners[event] ?? []).filter((g) => g !== f);
        },
        subscribeMessage: async (cb: (v: any) => void, msg: any) => {
          w.asked.push(msg);
          w.listener = cb;
          setTimeout(() => cb(view), 0);
          return () => { w.listener = undefined; w.unsubscribed = (w.unsubscribed ?? 0) + 1; };
        },
      },
      callWS: async (msg: any) => {
        w.asked.push(msg);
        if (msg.type === "sprink_o_matic/words") return words;
        if (msg.type === "sprink_o_matic/debug") return debug;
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
        const command = msg.type.split("/settings/")[1];
        if (command in given) {
          const list = given[command];
          const got = list.length > 1 ? list.shift() : list[0] ?? recorded(msg);
          if (got.wait) await new Promise((then) => setTimeout(then, got.wait));
          if (got.code) throw got;
          return got;
        }
        throw {code: "unknown_command", message: msg.type};
      },
      callService: async (domain: string, service: string, data: any) => { w.calls.push({domain, service, data}); },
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
      settings: fixture(`settings.${has}`), answers: opts.answers ?? {}});
  await expect(page.locator("sprink-o-matic-panel main")).not.toContainText(/^…$/);
  return {errors, calls: () => page.evaluate(() => (window as any).calls),
          asked: () => page.evaluate(() => (window as any).asked)};
}

/** The panel's text, as a person reads it. */
export async function text(page: Page): Promise<string> {
  return page.locator("sprink-o-matic-panel").evaluate((el) => {
    const all = (root: ShadowRoot): string => (root.textContent ?? "") +
      [...root.querySelectorAll("*")].map((e) => e.shadowRoot ? all(e.shadowRoot) : "").join("");
    return all(el.shadowRoot as ShadowRoot);
  });
}
