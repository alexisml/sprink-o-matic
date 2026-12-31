// The chart of the zones' water deficit, each as a share of the deficit at which it waters: so one line, at 100%, is the
// limit of them all (D-73). It draws what it is given: Home's last days (week.ts) and a simulator's results (simulator.ts).
// Drawn by Home Assistant's chart; where that isn't there, the same figures as a table, which a screen reader has either way.

import {css, html, type nothing, type TemplateResult} from "lit";

import {day, percent, type Locale, type Vars} from "./format";
import {chart} from "./ha";

const LINES = ["solid", "dashed", "dotted"], DOTS = ["circle", "rect", "triangle", "diamond"];     // never by colour alone
const DASHES: Record<string, string> = {solid: "none", dashed: "7 4", dotted: "2 3"};

/** The same always, so that no chart has to be read again; a line past it is drawn at its edge (D-86). */
const SCALE = {min: -100, max: 200, interval: 100};

export type Point = [at: number, percent: number];

/** A zone's line and the dots of its waterings. */
export interface Line {
  key: string;
  name: string;
  color: string;
  line: string;
  dot: string;
  points: Point[];
  waterings: Point[];
}

type T = (key: string, vars?: Vars) => string;

const themed = (host: Element, name: string, or: string) => getComputedStyle(host).getPropertyValue(name).trim() || or;

/** How the zone in that place of the settings is drawn, whatever the others have. */
export const look = (host: Element, i: number): Pick<Line, "color" | "line" | "dot"> =>
  ({line: LINES[i % LINES.length], dot: DOTS[i % DOTS.length], color: themed(host, `--color-${i + 1}`, "#4269d0")});

export const share = (mm: number, due: number): number => Math.round(mm / due * 100);

/** What is said under a chart with water to spare: only then has it anything under 0% (D-75). */
export const spare = (t: T, lines: Line[]): string =>
  lines.some((l) => l.points.some((p) => p[1] < 0)) ? ` ${t("days_spare")}` : "";

export function legend(t: T, lines: Line[]): TemplateResult {
  const key = (name: string, color: string, dashes: string) => html`<li><svg width="28" height="12" aria-hidden="true">
    <line x1="0" x2="28" y1="6" y2="6" style="stroke:${color}" stroke-width="2" stroke-dasharray=${dashes}></line></svg>${name}</li>`;
  return html`<ul class="legend">${lines.map((l) => key(l.name, l.color, DASHES[l.line]))}
    ${key(t("days_limit"), "var(--secondary-text-color)", "none")}</ul>`;
}

const within = (percent: number): number => Math.min(SCALE.max, Math.max(SCALE.min, percent));
/** A point as the chart has it: where it is drawn, and its real figure, which is what the chart tells. */
const points = (all: Point[]) => all.map(([at, percent]) => [at, within(percent), percent]);
const TOLD = {x: 0, y: 1, tooltip: 2};

/** A mark for each stretch of the line past an end of the scale, at its middle. Its words are kept inside the chart. */
function past(t: T, line: Line, [from, to]: [number, number]): object[] {
  const side = ([, percent]: Point) => Math.sign(percent - within(percent));
  const stretches: Point[][] = [];
  line.points.forEach((p, i, all) => {
    if (!side(p)) return;
    if (i && side(all[i - 1]) === side(p)) stretches[stretches.length - 1].push(p);
    else stretches.push([p]);
  });
  return stretches.map((s) => s[s.length >> 1]).map((p) => {
    const over = side(p) > 0, across = (p[0] - from) / (to - from);
    return {value: points([p])[0], symbolRotate: over ? 0 : 180, label: {
      formatter: over ? t("days_over", {percent: SCALE.max}) : t("days_under", {percent: SCALE.min}),
      position: over ? "bottom" : "top", align: across < 0.25 ? "left" : across > 0.75 ? "right" : "center"}};
  });
}

/** Lines only: Home Assistant's chart comes with few kinds of series, and one it lacks (a scatter) throws. So the
 * waterings are a line that isn't drawn, with its dots. A line of a value `alone` is a point. */
const series = (host: Element, t: T, lines: Line[], [from, to]: [number, number], alone: boolean, dots: object): unknown[] => [
  ...lines.map((l) => ({type: "line", id: l.key, name: l.name, showSymbol: alone, data: points(l.points),
                        encode: TOLD, color: l.color, lineStyle: {width: 2, type: l.line}})),
  ...lines.map((l) => ({type: "line", id: `${l.key}-waterings`, name: t("days_waterings", {name: l.name}),
                        showSymbol: true, symbol: l.dot, symbolSize: 10, color: l.color, lineStyle: {width: 0}, data: points(l.waterings),
                        encode: TOLD, ...dots})),
  {type: "line", id: "limit", name: t("days_limit"), showSymbol: false, color: themed(host, "--secondary-text-color", "#727272"),
   lineStyle: {width: 1.5}, data: [[from, 100], [to, 100]]},
  ...lines.map((l) => ({type: "line", id: `${l.key}-past`, name: l.name, showSymbol: true, symbol: "triangle", symbolSize: 8, color: l.color,
                        lineStyle: {width: 0}, label: {show: true, color: themed(host, "--secondary-text-color", "#727272")},
                        labelLayout: {hideOverlap: true}, tooltip: {show: false}, data: past(t, l, [from, to]), ...dots}))
    .filter((s) => s.data.length)];

/** `limits`: where the line at 100% begins and ends. `days`: the table's rows, each with a value a line, if it has one. */
export const drawn = (host: Element, t: T, lines: Line[], {limits, alone = false, xAxis, dots = {}, key, days, locale}: {
  limits: [number, number]; alone?: boolean; xAxis: object; dots?: object; key: TemplateResult | typeof nothing; days: [date: string, values: (number | undefined)[]][];
  locale: Locale}): TemplateResult =>
  chart(() => series(host, t, lines, limits, alone, dots),
    () => ({xAxis, yAxis: {type: "value", axisLabel: {formatter: (v: number) => percent(v, locale)}, ...SCALE},
            grid: {top: 12, left: 4, right: 12, bottom: 4, containLabel: true},
            tooltip: {trigger: "axis", valueFormatter: (v: number) => percent(v, locale)}, legend: {show: false}}),
    () => key,
    html`<table class="shares"><thead><tr><th scope="col">${t("days_day")}</th>${lines.map((l) => html`<th scope="col">${l.name}</th>`)}</tr></thead>
      <tbody>${days.map(([date, values]) => html`<tr><th scope="row">${day(date, locale)}</th>${values.map((v) => html`<td>${
        v === undefined ? "—" : percent(v, locale)}</td>`)}</tr>`)}</tbody></table>`);

export const deficitStyle = css`
  .legend { list-style: none; display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 8px 0; padding: 0; font-size: 13px; }
  .legend li { display: flex; align-items: center; gap: 6px; }
  .shares { border-collapse: collapse; width: 100%; }
  .shares th, .shares td { text-align: start; padding: 6px 12px 6px 0; border-bottom: 1px solid var(--divider-color); font-weight: 400;
                             font-variant-numeric: tabular-nums; }
  .shares thead th { color: var(--secondary-text-color); }`;
