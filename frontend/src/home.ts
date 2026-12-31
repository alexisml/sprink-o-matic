// What Home draws at a glance (docs/UX.md, 4 and 7; D-73): the banner, the figures under it, the night's lines and its
// timeline, and a zone's last days. All of it comes ready from core/home.py: here it only gets its place, icon and colour.

import {css, html, nothing, type TemplateResult} from "lit";

import {about, day, hour, number, time, type Locale, type Vars} from "./format";
import {card, told} from "./ha";
import {MARKS, ROWS, TONES, svg} from "./icons";
import type {Banner, Card, Day, Pass, Tone, View, Zone} from "./types";

export type T = (key: string, vars?: Vars) => string;

export const banner = (b: Banner): TemplateResult => card("", html`
  <span class="disc">${svg(TONES[b.tone])}</span>
  <div role=${b.tone === "bad" ? "alert" : "status"}><h2>${b.title}</h2>${b.says.map((s) => html`<p>${s}</p>`)}</div>`, `banner ${b.tone}`);

/** A tone's word: its dot is beside it, never instead. */
export const toned = (tone: Tone, says: string) => html`<span class="state ${tone}">${says}</span>`;

// ---- the figures -------------------------------------------------------------------------------------------

/** What a figure shows: the figure itself, and the line under it. */
function figure(which: Card, v: View, t: T, locale: Locale): [string, string] {
  const n = v.tonight, litres = (x: number) => t("figure_litres", {litres: number(x, locale)});
  const none: [string, string] = ["—", t("figure_no_plan")];
  switch (which) {
    case "limit": {
      const l = n?.limit;
      if (!l) return none;
      return l.room_l === null ? [l.by, l.off ?? ""]
        : [litres(l.room_l), [l.by, l.room_min === null ? "" : about(t, t("figure_minutes", {minutes: l.room_min}))].filter(Boolean).join(" · ")];
    }
    case "water":
      return !n || n.litres === null ? none
        : [about(t, litres(n.litres), n.estimated), n.under_way ? t("figure_so_far") : t("figure_minutes", {minutes: n.minutes ?? 0})];
    case "zones":
      return !n || n.litres === null ? none
        : [number(v.zones!.filter((z) => z.tonight?.why === "water").length, locale), t("figure_of", {total: v.zones!.length})];
    case "tank":
      return v.tank!.level_l === null ? ["—", t("figure_no_level")]
        : [about(t, litres(v.tank!.level_l), v.tank!.estimated), t("figure_of", {total: litres(v.tank!.capacity_l)})];
    case "month_cost":
      return [about(t, v.money!.spent, v.money!.estimated_by.length > 0), v.money!.cap === null ? t("figure_spent") : t("figure_of", {total: v.money!.cap})];
    case "month_litres":
      return [about(t, litres(v.water!.litres), v.water!.estimated), v.water!.month];
    case "last_rain":
    case "last_watering":
      return [v.last![which].value, v.last![which].under];
  }
}

export const figures = (v: View, t: T, locale: Locale): TemplateResult => html`<div class="figures">${
  (v.cards ?? []).map((which) => {
    const [value, under] = figure(which, v, t, locale);
    const name = which === "water" && v.tonight?.under_way ? t("figure_water_given") : t(`figure.${which}`);
    return card("", html`<p class="quiet small">${name}</p><p class="value starts">${value}</p>
      <p class="quiet small">${under}</p>`, `kpi ${which}`);
  })}</div>`;

// ---- the night ---------------------------------------------------------------------------------------------

/** A line of the night: an icon, what it is, and its figures or its reason. */
export const row = (icon: keyof typeof ROWS, name: string, says: TemplateResult | string) => html`<li class="row">
  <span class="quiet">${svg(ROWS[icon])}</span><span class="name">${name}</span><span class="quiet">${says}</span></li>`;

const HOUR = 3_600_000;
const STEPS = [1, 2, 3, 4, 6, 12];                        // hours between two marks: at most five of them, for a phone

/** The waterings that follow each other without a pause, as one: only for the times in words. */
const joined = (passes: Pass[]): Pass[] => passes.reduce<Pass[]>((all, p) => {
  const last = all[all.length - 1];
  return last && last.end === p.start && !last.now && !p.now ? [...all.slice(0, -1), {...last, end: p.end}] : [...all, p];
}, []);

/** When each zone waters: the window as a bar, a lane a zone, a block a watering. No litres and no cost: the lines above
 * have them. `now`: the night runs, and this is its time. */
export function timeline(window: {start: string; end: string} | null, passes: Pass[], zones: Zone[], now: string | null, t: T, locale: Locale): TemplateResult {
  if (!passes.length && !now) return html`<p class="quiet">${t("plan_none")}</p>`;
  const spans = [...passes, ...(window ? [window] : [])];
  if (!spans.length) return html`<p class="quiet">${t("plan_none")}</p>`;
  const first = spans.reduce((a, b) => Date.parse(b.start) < Date.parse(a.start) ? b : a).start;
  const last = spans.reduce((a, b) => Date.parse(b.end) > Date.parse(a.end) ? b : a).end;
  const from = Date.parse(first), to = Date.parse(last), span = Math.max(to - from, 1);
  const at = (ms: number) => `${Math.min(100, Math.max(0, (ms - from) / span * 100)).toFixed(2)}%`;
  const block = (start: string, end: string, name = "") => html`<span class="block ${name}"
    style="inset-inline-start:${at(Date.parse(start))};width:${((Date.parse(end) - Date.parse(start)) / span * 100).toFixed(2)}%"></span>`;
  // The hours are the wall clock's, as the times come; on the night the clocks change the marks between are left out.
  const same = first.slice(16) === last.slice(16);
  const minutes = Number(first.slice(11, 13)) * 60 + Number(first.slice(14, 16));
  const step = STEPS.find((s) => span / HOUR / s <= 5) ?? 24;
  const hours: number[] = [];
  for (let h = Math.ceil(minutes / 60 / step) * step; same && from + (h * 60 - minutes) * 60_000 <= to; h += step) hours.push(h);
  const lines = hours.map((h) => html`<i style="inset-inline-start:${at(from + (h * 60 - minutes) * 60_000)}"></i>`);
  const mark = now ? html`<i class="now-line" style="inset-inline-start:${at(Date.parse(now))}"></i>` : nothing;
  const known = [...new Set(passes.map((p) => p.zone))].map((key) => ({key, name: zones.find((z) => z.key === key)?.name ?? key}));
  return html`<div class="timeline">
    ${window ? html`<p class="small">${t("row_window")} <span class="quiet">${time(window.start, locale)}–${time(window.end, locale)}</span></p>
      <div class="lane" aria-hidden="true">${lines}${block(window.start, window.end, "window")}${mark}</div>` : nothing}
    ${known.map((z) => {
      const its = passes.filter((p) => p.zone === z.key);
      return html`<p class="small"><b>${z.name}</b> <span class="quiet">${joined(its).map((p) =>
          `${time(p.start, locale)}–${time(p.end, locale)}${p.now ? ` (${t("plan_now")})` : ""}`).join(", ")}</span></p>
        <div class="lane" aria-hidden="true">${lines}${its.map((p) => block(p.start, p.end, p.now ? "running good" : ""))}${mark}</div>`;
    })}
    <div class="hours quiet" aria-hidden="true">${hours.map((h) => html`<span
      style="inset-inline-start:${at(from + (h * 60 - minutes) * 60_000)}">${hour(h % 24, locale)}</span>`)}</div>
    ${now ? html`<p class="quiet small">${t("plan_so_far")}</p>` : nothing}</div>`;
}

// ---- a zone's last days --------------------------------------------------------------------------------------

/** How many days they are, then one mark a day; the one pressed is said under them (there is no hover on a phone), and
 * a pointer or the keyboard's focus on one says the same beside it. */
export function week(z: Zone, picked: string | null, pick: (day: string) => void, t: T, locale: Locale): TemplateResult {
  const said = (d: Day) => t("day", {day: day(d.day, locale), says: d.says});
  const its = z.days.find((d) => d.day === picked), last = t("days", {days: z.days.length});
  return html`<p class="quiet small">${last}</p>
    <div class="week" role="group" aria-label="${z.name}: ${last}">${z.days.map((d) => told(`day-${z.key}-${d.day}`, said(d), html`<button
      class="day ${d.tone}" data-kind=${d.kind} aria-label=${said(d)} aria-pressed=${d.day === picked ? "true" : "false"}
      @click=${() => pick(d.day)}>${svg(MARKS[d.kind], "", 20)}<span aria-hidden="true">${
        day(d.day, locale, {weekday: "narrow"})}</span></button>`))}</div>
    ${its ? html`<p class="small picked" role="status">${said(its)}</p>` : nothing}`;
}

export const glance = css`
  /* The theme's own colours, each with as much of its text's as brings a mark to 3:1 on the card (docs/UX.md, 7). */
  .good { --tone: color-mix(in srgb, var(--success-color, #43a047) 90%, var(--primary-text-color, #141414)); }
  .wait { --tone: color-mix(in srgb, var(--warning-color, #ffa600) 70%, var(--primary-text-color, #141414)); }
  .bad { --tone: var(--error-color, #db4437); }
  .off { --tone: color-mix(in srgb, var(--state-inactive-color, #9e9e9e) 82%, var(--primary-text-color, #141414)); }
  .banner { border-inline-start: 4px solid var(--tone); }
  .banner .card-content { display: flex; gap: 12px; align-items: flex-start; }
  .banner .card-content > div { min-width: 0; overflow-wrap: anywhere; }
  .banner h2 { margin: 0 0 2px; font-size: var(--ha-font-size-xl, 20px); }
  .disc { flex: none; display: inline-flex; padding: 8px; border-radius: 50%; color: var(--tone);
          background: color-mix(in srgb, var(--tone) 12%, transparent); }
  .figures { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 12px; }
  .figures ha-card { margin: 0; min-width: 0; }
  .figures .card-content { padding: 12px; container-type: inline-size; }
  .figures p { margin: 0; overflow-wrap: anywhere; }
  .figures p::first-letter { text-transform: uppercase; }
  .value { font-size: clamp(16px, 14cqi, var(--ha-font-size-2xl, 24px)); line-height: 1.3; }   /* a sum with its cents, whole */
  .state { display: inline-flex; align-items: baseline; gap: 6px; font-weight: 500; }
  .state::before { content: ""; flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--tone); }
  ul.rows { list-style: none; margin: 0 0 8px; padding: 0; }
  .row { display: flex; align-items: center; gap: 12px; min-height: 40px; }
  .row svg { display: block; }
  .row .name { flex: 0 1 auto; }
  .row > :last-child { margin-inline-start: auto; text-align: end; }
  .timeline p { margin: 6px 0 2px; }
  .lane { position: relative; height: 14px; border-radius: 4px; background: var(--secondary-background-color); overflow: hidden; }
  .lane i { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--divider-color); }
  .lane .now-line { width: 2px; background: var(--primary-text-color); }
  .block { position: absolute; top: 0; bottom: 0; min-width: 3px; border-radius: 3px; background: var(--primary-color); }
  .block.window { background: var(--state-inactive-color, #9e9e9e); opacity: .5; }
  .block.running { background: var(--tone); }
  .hours { position: relative; height: 18px; font-size: 12px; margin-top: 2px; overflow: hidden; }
  .hours span { position: absolute; transform: translateX(-50%); }
  .week { display: flex; justify-content: space-between; margin: 6px 0 0; }
  .week .told { flex: 1 1 0; min-width: 0; display: flex; }
  .day { flex: 1; min-width: 0; min-height: 48px; padding: 4px 0; display: flex; flex-direction: column; align-items: center;
         gap: 2px; border-radius: 8px; font-size: 12px; color: var(--secondary-text-color); }
  .day svg { color: var(--tone); }
  .day[aria-pressed="true"] { background: var(--secondary-background-color); color: var(--primary-text-color); }
  .day:focus-visible { outline: 2px solid var(--primary-color); }
  .picked { margin: 4px 0 0; }
`;
