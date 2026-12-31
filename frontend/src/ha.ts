// Home Assistant's own elements (docs/UX.md, 1), each behind a function: the panel's pages never name one themselves.
// They come with Home Assistant's frame, before any panel, but aren't a public interface: they may change in any
// release. So each one a person must read, press or type in has a plain stand-in here, used when it isn't there, and
// `frontend/test/elements.ts` says what is relied on: checked on both sides, in a real Home Assistant before a release.

import {css, html, noChange, nothing, type TemplateResult} from "lit";
import {live} from "lit/directives/live.js";
import {ref} from "lit/directives/ref.js";

import {ARROW, BURGER, CLOSE, chevron, svg} from "./icons";
import type {Hass} from "./types";

export type Content = TemplateResult | string | typeof nothing | (TemplateResult | typeof nothing)[];

const missed = new Set<string>();

/** Whether Home Assistant has the element. One that is gone is told once, in the browser's log. */
export function has(tag: string): boolean {
  if (customElements.get(tag)) return true;
  if (!missed.has(tag)) console.warn(`Sprink-O-Matic: Home Assistant has no <${tag}> here: a plain one takes its place`);
  missed.add(tag);
  return false;
}

// ---- pressing -----------------------------------------------------------------------------------------------

/** `main`: a section's one main button; `text`: beside it; `danger`: it takes something away. */
export type Kind = "main" | "plain" | "text" | "danger";
const LOOKS: Record<Kind, [appearance: string, variant: string]> = {
  main: ["accent", "brand"], plain: ["filled", "brand"], text: ["plain", "brand"], danger: ["filled", "danger"]};

export interface Pressing {
  kind?: Kind;
  disabled?: boolean;
  busy?: boolean;                         // under way: it keeps the focus, and whoever it calls lets no second press through
  slot?: string;                          // of the element it is in
}

export function button(label: Content, press: () => void, {kind = "plain", disabled = false, busy = false, slot = ""}: Pressing = {},
                       ): TemplateResult {
  const [appearance, variant] = LOOKS[kind];
  return has("ha-button")
    ? html`<ha-button slot=${slot} appearance=${appearance} variant=${variant} ?disabled=${disabled} ?loading=${busy}
        @click=${press}>${label}</ha-button>`
    : html`<button slot=${slot} class="press ${kind}" aria-busy=${busy ? "true" : "false"} ?disabled=${disabled}
        @click=${press}>${label}</button>`;
}

/** An icon alone, with its name for a screen reader. */
export function iconButton(path: string, label: string, press: () => void, disabled = false): TemplateResult {
  return has("ha-icon-button")
    ? html`<ha-icon-button .path=${path} .label=${label} ?disabled=${disabled} @click=${press}></ha-icon-button>`
    : html`<button class="icon" aria-label=${label} ?disabled=${disabled} @click=${press}>${svg(path)}</button>`;
}

export const clear = (label: string, press: () => void, disabled = false) => iconButton(CLOSE, label, press, disabled);

// ---- going -------------------------------------------------------------------------------------------------

export interface Tab {
  key: string;
  label: string;
  mark?: string | null;                   // a dot after it, by its name
}

const says = (t: Tab) => html`${t.label}${t.mark ? html` <span class="mark" role="img" aria-label=${t.mark}>•</span>` : nothing}`;

/** Tabs inside a page, or a tab of the panel's. The element also says of a change the page made: that one changes nothing. */
export function tabs(all: Tab[], current: string, label: string, open: (key: string) => void): TemplateResult {
  if (has("ha-tab-group") && has("ha-tab-group-tab")) {
    return html`<ha-tab-group activation="manual" aria-label=${label}
        @wa-tab-show=${(e: CustomEvent<{name: string}>) => { if (e.detail.name !== current) open(e.detail.name); }}>
      ${all.map((t) => html`<ha-tab-group-tab slot="nav" .panel=${t.key} .active=${t.key === current}>${says(t)}</ha-tab-group-tab>`)}</ha-tab-group>`;
  }
  return html`<div class="tabs" role="tablist" aria-label=${label}>${all.map((t) => html`<button role="tab"
    aria-selected=${t.key === current ? "true" : "false"} @click=${() => open(t.key)}>${says(t)}</button>`)}</div>`;
}

export interface Place extends Tab {
  icon: string;
  to: string;                             // its address
}

export interface Framed {
  title: string;
  narrow: boolean;
  tabs: Place[];
  current: string;
  up: {label: string; to: string; go: () => void} | null;       // the arrow, on a page under a tab
  menu: {label: string; open: () => void};
  open: (key: string) => void;
}

/** The panel's frame, as Home Assistant's settings have it: the tabs are in the bar at the top, and on a phone in one at
 * the bottom, with icons. Its own press of a tab always replaces the page; the panel's (`open`) keeps Back at Home. */
export function frame(f: Framed, content: Content): TemplateResult {
  if (!has("hass-tabs-subpage")) return plainFrame(f, content);
  const pressed = {capture: true, handleEvent: (e: MouseEvent) => {
    const path = e.composedPath().filter((n): n is HTMLElement => n instanceof HTMLElement);
    const link = path.find((n): n is HTMLAnchorElement => n instanceof HTMLAnchorElement);
    if (link && !path.some((n) => n.localName === "ha-icon-button-arrow-prev")) goes(e, link, f);
  }};
  return html`<hass-tabs-subpage .mainPage=${!f.up} .backPath=${f.up?.to} .backCallback=${f.up?.go}
      .route=${{prefix: "", path: f.tabs.find((t) => t.key === f.current)?.to ?? ""}} .tabs=${f.tabs.map((t) => (
        {path: t.to, name: t.label, iconPath: t.icon, badge: t.mark ?? undefined}))} @click=${pressed}>
    <span slot="header">${f.title}</span>${content}</hass-tabs-subpage>`;
}

/** A plain press of a tab is the panel's; with a key held, the browser opens it elsewhere. */
function goes(e: MouseEvent, link: HTMLAnchorElement, {tabs, open}: Framed): void {
  const tab = tabs.find((t) => t.to === link.getAttribute("href"));
  if (!tab || e.button || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  open(tab.key);
}

const plainFrame = (f: Framed, content: Content) => html`<div class="frame"><header>
    <div class="toolbar">${f.up ? iconButton(ARROW, f.up.label, f.up.go)
      : f.narrow ? iconButton(BURGER, f.menu.label, f.menu.open) : nothing}<h1>${f.title}</h1></div>
    ${f.tabs.length > 1 ? html`<nav class="tabs" aria-label=${f.title}>${f.tabs.map((t) => html`<a href=${t.to}
      aria-current=${t.key === f.current ? "page" : nothing} @click=${(e: MouseEvent) => goes(e, e.currentTarget as HTMLAnchorElement, f)}>${
      says(t)}</a>`)}</nav>` : nothing}</header>${content}</div>`;

export interface Link {
  title: string;
  says?: Content;                         // the line under it
  mark?: string | null;                   // a word at its end
  disabled?: boolean;
  go: () => void;
}

/** Pages to go to, each with a line on what is there. */
export function links(label: string, all: Link[]): TemplateResult {
  const list = has("ha-list-base") && has("ha-list-item-button");
  return html`<nav aria-label=${label}><ha-card>${list
    ? html`<ha-list-base aria-label=${label}>${all.map((l) => html`<ha-list-item-button ?disabled=${!!l.disabled}
        @click=${() => { if (!l.disabled) l.go(); }}>
        <span slot="headline" class="title">${l.title}</span>${l.says ? html`<span slot="supporting-text">${l.says}</span>` : nothing}
        ${l.mark ? html`<span slot="end" class="quiet">${l.mark}</span>` : nothing}${chevron}</ha-list-item-button>`)}</ha-list-base>`
    : all.map((l) => html`<button class="link" ?disabled=${!!l.disabled} @click=${l.go}><span><span class="title">${l.title}</span>${
        l.says ? html`<span class="quiet small">${l.says}</span>` : nothing}</span>${
        l.mark ? html`<span class="quiet">${l.mark}</span>` : nothing}${chevron}</button>`)}</ha-card></nav>`;
}

// ---- framing -----------------------------------------------------------------------------------------------

/** A card; without Home Assistant's, `framed` draws the same frame. */
export const card = (title: Content, content: Content, name = ""): TemplateResult =>
  html`<ha-card class=${name}><div class="card-content">${title === "" ? nothing : html`<h2>${title}</h2>`}${content}</div></ha-card>`;

export type Level = "error" | "warning" | "info" | "success";

export function alert(level: Level, says: Content, action: TemplateResult | typeof nothing = nothing, name = ""): TemplateResult {
  return has("ha-alert")
    ? html`<ha-alert class="note ${name}" .alertType=${level} data-level=${level}>${says}<span slot="action">${action}</span></ha-alert>`
    : html`<div class="note alert ${name}" data-level=${level} role="alert"><span>${says}</span>${action}</div>`;
}

export interface Note { level: Level; says: string }

/** Whatever Home Assistant answers has a message: without one the connection closed before the answer. */
export const lost = (err: unknown): boolean => (err as {message?: string} | undefined)?.message === undefined;

/** What to say of a call that threw: why, in the words of `key`. With the connection lost nobody knows whether it was
 * done, so it is never said to have failed; `unknown` says so of a call that changes something. */
export const failure = (t: (key: string, vars?: Record<string, string>) => string, err: unknown, key = "failed", unknown = ""): Note =>
  lost(err) ? {level: "warning", says: `${t("lost_answer")} ${unknown}`.trim()}
    : {level: "error", says: t(key, {error: (err as {message: string}).message})};

export interface Opening {
  secondary?: string;                     // under its title
  end?: Content;                          // what it says at the end of its line
  open?: boolean;                         // left out: it opens and closes by itself, and a redraw leaves it as it is
  opened?: (open: boolean) => void;
  name?: string;
}

/** What few people need, closed under its title. */
export function more(title: string, content: Content, {secondary = "", end = nothing, open, opened, name = ""}: Opening = {},
                     ): TemplateResult {
  if (has("ha-expansion-panel")) {
    return html`<ha-expansion-panel class=${name} outlined .header=${title} .secondary=${secondary} .expanded=${open === undefined ? noChange : live(open)}
        @expanded-changed=${(e: CustomEvent<{expanded: boolean}>) => { e.stopPropagation(); opened?.(e.detail.expanded); }}>
      <span slot="icons" class="end">${end}</span>
      <div class="inside">${content}</div></ha-expansion-panel>`;
  }
  return html`<details class="more ${name}" .open=${open === undefined ? noChange : live(open)}
      @toggle=${(e: Event) => { const now = (e.target as HTMLDetailsElement).open; if (now !== !!open) opened?.(now); }}>
    <summary><span><span class="title">${title}</span><span class="quiet small">${secondary}</span></span><span class="end">${end}</span></summary>
    <div class="inside">${content}</div></details>`;
}

/** Home Assistant's chart (ECharts series and options), with `legend` over it; without it, or for a screen reader, `table`. */
export function chart(data: () => unknown[], options: () => unknown, legend: () => TemplateResult | typeof nothing,
                      table: TemplateResult): TemplateResult {
  return has("ha-chart-base")
    ? html`${legend()}<ha-chart-base aria-hidden="true" .data=${data()} .options=${options()} .height=${"260px"}></ha-chart-base>
      <div class="named">${table}</div>`
    : html`<div class="scrolls">${table}</div>`;
}

/** `what`, with a sentence beside it on hover and on the keyboard's focus, gone at a press or Escape and never by a tap:
 * Home Assistant's tooltip, or the browser's own. It is tied to a frame round `what`, by an `id` of its own: the tooltip
 * takes over the name of what it is tied to and, closed, leaves it none for a screen reader. */
export const told = (id: string, says: string, what: TemplateResult): TemplateResult => has("ha-tooltip")
  ? html`<span class="told" id=${id}>${what}</span><ha-tooltip .for=${id}>${says}</ha-tooltip>`
  : html`<span class="told" title=${says}>${what}</span>`;

export const spinner = (label: Content) => has("ha-spinner")
  ? html`<p class="loading" role="status"><ha-spinner size="small" aria-hidden="true"></ha-spinner> ${label}</p>`
  : html`<p class="loading quiet" role="status">${label}</p>`;

/** Home Assistant's message at the bottom, which goes by itself: never an error, nor anything needed later. */
export const toast = (from: HTMLElement, message: string) =>
  from.dispatchEvent(new CustomEvent("hass-notification", {bubbles: true, composed: true, detail: {message}}));

/** A question. `close`: it was closed unanswered (Escape, outside, its ×). */
export function dialog(title: string, content: Content, no: TemplateResult, yes: TemplateResult, close: () => void): TemplateResult {
  if (has("ha-adaptive-dialog")) {
    return html`<ha-adaptive-dialog class="dialog" .open=${true} .headerTitle=${title} width="small" @closed=${close}>
      ${content}<ha-dialog-footer slot="footer"><span slot="secondaryAction">${no}</span><span slot="primaryAction">${yes}</span></ha-dialog-footer>
    </ha-adaptive-dialog>`;
  }
  return html`<dialog class="dialog" aria-label=${title} @cancel=${(e: Event) => { e.preventDefault(); close(); }}
      @click=${(e: Event) => { if (e.target === e.currentTarget) close(); }}
      ${ref((e) => { const d = e as HTMLDialogElement | undefined; if (d && !d.open) queueMicrotask(() => d.isConnected && !d.open && d.showModal()); })}>
    <div><h2>${title}</h2>${content}<div class="actions end">${no}${yes}</div></div></dialog>`;
}

// ---- choosing and typing ------------------------------------------------------------------------------------

/** What every field says of itself: its label, and under it its help, or what is wrong with it. */
export interface Labelled {
  label: string;
  help?: string;
  error?: string | null;
  required?: boolean;
  disabled?: boolean;
}

/** Under a field: the error takes the help's place until it is solved. `inside`: the element shows its own help. */
export const under = ({help, error}: Labelled, inside = false): TemplateResult | typeof nothing =>
  error ? html`<p class="problem" role="alert">${error}</p>` : help && !inside ? html`<p class="help">${help}</p>` : nothing;

/** On or off, by a label that is true when it is on. Home Assistant's switch takes its name from what is in it. */
export function toggle(f: Labelled, on: boolean, change: (on: boolean) => void): TemplateResult {
  const changed = (e: Event) => change((e.target as HTMLInputElement).checked);
  if (has("ha-switch")) {
    return html`<ha-settings-row><span slot="heading">${f.label}</span><span slot="description">${under(f)}</span>
      <ha-switch .checked=${live(on)} ?disabled=${!!f.disabled} @change=${changed}><span class="named">${f.label}</span></ha-switch></ha-settings-row>`;
  }
  return html`<label class="switch"><span>${f.label}</span><input type="checkbox" role="switch" aria-label=${f.label}
    .checked=${live(on)} ?disabled=${!!f.disabled} @change=${changed}></label>${under(f)}`;
}

/** One of Home Assistant's fields, by what it takes. The value is as the field gives it; undefined: none. */
export function selector(f: Labelled, hass: Hass | undefined, takes: Record<string, unknown>, value: unknown,
                         change: (value: unknown, valid: boolean) => void): TemplateResult {
  return html`<ha-selector .hass=${hass} .label=${f.label} .helper=${f.error ? undefined : f.help} .required=${!!f.required}
      .disabled=${!!f.disabled} .selector=${takes} .value=${value}
      @value-changed=${(e: CustomEvent<{value: unknown; isValid?: boolean}>) => {
        e.stopPropagation();
        change(e.detail.value, e.detail.isValid !== false);
      }}></ha-selector>${under(f, true)}`;
}

export interface Option {
  value: string;
  label: string;
  says?: string | null;                   // what it does
  disabled?: boolean;
}

/** One of a few, each with a line on what it does. */
export function options(f: Labelled, hass: Hass | undefined, all: Option[], value: string, change: (value: string) => void): TemplateResult {
  if (has("ha-selector")) {
    return selector(f, hass, {select: {mode: "box", box_max_columns: 1, options: all.map((o) => (
      {value: o.value, label: o.label, description: o.says ?? undefined, disabled: !!o.disabled}))}}, value,
      (v) => { if (typeof v === "string" && v !== value) change(v); });
  }
  return html`<fieldset class="options" ?disabled=${!!f.disabled}><legend>${f.label}</legend>${under(f)}
    ${all.map((o) => html`<label class="option"><input type="radio" name=${f.label} .checked=${live(o.value === value)}
      ?disabled=${!!o.disabled} @change=${() => change(o.value)}><span><span class="title">${o.label}</span>${
      o.says ? html`<span class="quiet small">${o.says}</span>` : nothing}</span></label>`)}</fieldset>`;
}

/** The stand-ins, and a card's frame while Home Assistant's isn't there: in its theme's colours. */
export const elements = css`
  ha-card { display: block; margin-bottom: 12px; }
  .card-content { padding: 16px; }
  ha-card:not(:defined) { background: var(--ha-card-background, var(--card-background-color)); border: 1px solid var(--divider-color);
                          border-radius: var(--ha-card-border-radius, 12px); }
  ha-expansion-panel, details.more { display: block; margin-bottom: 12px; --expansion-panel-content-padding: 0; }
  ha-expansion-panel, details.more { background: var(--ha-card-background, var(--card-background-color));
                                     border-radius: var(--ha-card-border-radius, 12px); }
  ha-card ha-expansion-panel, ha-card details.more { margin: 0; }
  details.more { border: 1px solid var(--divider-color); }
  .inside { padding: 8px 16px 16px; }
  .end { color: var(--secondary-text-color); font-size: 14px; }
  ha-alert, .alert { display: block; margin-bottom: 12px; }
  ha-settings-row { padding: 0; --settings-row-content-display: contents; }      /* the text has the width left */
  hass-tabs-subpage { height: 100vh; height: 100dvh; }     /* what scrolls is in it, between its bars */
  hass-tabs-subpage:not([narrow]) > main {                 /* with its tabs at the top, its pages leave this room themselves */
    padding-bottom: calc(var(--side) + var(--safe-area-inset-bottom, 0px));
    padding-left: calc(var(--side) + var(--safe-area-content-inset-left, var(--safe-area-inset-left, 0px)));
  }
  hass-tabs-subpage:not([narrow]) > main, .frame > main { --under: var(--safe-area-inset-bottom, 0px); }   /* for a bar that stays at the bottom */
  @media (max-width: 359px) {                              /* five names in its bottom bar, whole: its own size is for four */
    hass-tabs-subpage { --ha-font-size-s: 11px; letter-spacing: -.2px; }
    hass-tabs-subpage > main { --ha-font-size-s: var(--as-it-was); letter-spacing: normal; }
  }
  ha-tab-group { overflow-x: clip; }                       /* its arrows stand out of it on a phone */
  ha-selector, ha-input { display: block; }
  ha-list-base { padding: 4px 0; }
  ha-list-item-button [slot="supporting-text"] { display: block; white-space: normal; }          /* it says what is there */
  .named { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }   /* for a screen reader */
  .scrolls { overflow-x: auto; }
  .loading { display: flex; align-items: center; gap: 12px; color: var(--secondary-text-color); }
  .title { display: block; }
  .problem { color: var(--primary-text-color); border-inline-start: 3px solid var(--error-color); padding-inline-start: 8px;
             margin: 4px 0 0; font-size: 14px; }
  .problem::first-letter { text-transform: uppercase; }
  .help { color: var(--secondary-text-color); font-size: 12px; margin: 4px 0 0; }
  button { font: inherit; cursor: pointer; color: inherit; background: none; border: 1px solid transparent; }
  button:disabled { cursor: default; opacity: .5; }
  button.press { min-height: 44px; border-radius: 22px; padding: 0 18px; font-weight: 500; border-color: var(--divider-color); }
  button.press.main { background: var(--primary-color); color: var(--text-primary-color); }
  button.press.text { border-color: transparent; }
  button.press.danger { border-color: var(--error-color); }
  button.icon { width: 48px; height: 48px; padding: 0; display: inline-flex; align-items: center; justify-content: center; }
  .tabs { display: flex; overflow-x: auto; scrollbar-width: none; }
  .frame { padding: 0 var(--safe-area-content-inset-right, var(--safe-area-inset-right)) var(--safe-area-inset-bottom)
                    var(--safe-area-content-inset-left, var(--safe-area-inset-left)); }       /* the phone's own bars */
  header { background: var(--app-header-background-color, var(--primary-color)); position: sticky; top: 0; z-index: 2;
           padding-top: var(--safe-area-inset-top);
           color: var(--app-header-text-color, var(--text-primary-color)); border-bottom: var(--app-header-border-bottom, none); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px); padding: 0 12px; box-sizing: border-box; }
  .toolbar h1 { flex: 1; margin: 0 0 0 4px; font-size: var(--ha-font-size-xl, 20px); font-weight: 400; white-space: nowrap;
                overflow: hidden; text-overflow: ellipsis; }
  .tabs a { display: flex; align-items: center; gap: 4px; text-decoration: none; }
  .tabs button, .tabs a { box-sizing: border-box; flex: none; min-height: 48px; padding: 0 14px; border-bottom: 2px solid transparent; white-space: nowrap; }
  .tabs [aria-selected="true"], .tabs [aria-current] { border-bottom-color: currentColor; font-weight: 500; }
  .link { display: flex; width: 100%; align-items: center; gap: 12px; min-height: 48px; padding: 8px 16px; text-align: start; }
  .link > :first-child { flex: 1; }
  .link + .link { border-top: 1px solid var(--divider-color); }
  .alert { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 12px; border-radius: 4px;
           border: 1px solid var(--info-color); border-inline-start-width: 4px; }
  .alert[data-level="warning"] { border-color: var(--warning-color); }
  .alert[data-level="error"] { border-color: var(--error-color); }
  .alert[data-level="success"] { border-color: var(--success-color); }
  details summary { cursor: pointer; min-height: 44px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  details.more > summary { padding: 8px 16px; }
  .switch { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 44px; cursor: pointer; }
  .switch input, .check input { width: 24px; height: 24px; margin: 0; accent-color: var(--primary-color); }
  .options { border: none; margin: 0; padding: 0; }
  .options legend { padding: 0; }
  .option { display: flex; gap: 12px; align-items: center; min-height: 44px; padding: 8px 12px; margin-top: 8px; cursor: pointer;
            border: 1px solid var(--divider-color); border-radius: 12px; }
  .option input { width: 20px; height: 20px; flex: none; accent-color: var(--primary-color); }
  .field { display: block; }
  .field > span:first-child { display: block; font-size: 14px; margin-bottom: 4px; }
  .unit { display: flex; align-items: center; gap: 8px; }
  .field input, .field select, .field textarea { font: inherit; color: inherit; width: 100%; min-height: 44px; padding: 0 10px;
    box-sizing: border-box; border: 1px solid var(--divider-color); border-radius: 8px; background: var(--card-background-color); }
  .field textarea { padding: 10px; font-family: var(--code-font-family, monospace); }
  .bad input, .bad select, .bad textarea { border-color: var(--error-color); }
  dialog { max-width: 420px; width: calc(100% - 32px); box-sizing: border-box; padding: 24px; border: none; border-radius: 24px;
           background: var(--card-background-color); color: var(--primary-text-color); }
  dialog::backdrop { background: rgba(0, 0, 0, .45); }
`;
