// The last days of every zone in one chart (D-73): its water deficit, as a share of the deficit at which it waters.
// So one line, at 100%, is the limit of them all. The figures are Home Assistant's own long-term statistics of the deficit
// sensors, read when the chart is opened: the integration keeps none of its own. Drawn by Home Assistant's chart; where
// that isn't there, the same figures as a table, which a screen reader has either way.

import {LitElement, css, html, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {day, number, say, type Words} from "./format";
import {alert, chart, elements, spinner} from "./ha";
import {shared} from "./styles";
import type {Hass, Zone} from "./types";

const DAY = 86_400_000;
const LINES = ["solid", "dashed", "dotted"], DOTS = ["circle", "rect", "triangle", "diamond"];     // never by colour alone

/** A row of `recorder/statistics_during_period`: the start in ms, and the hour's mean. */
interface Row { start: number; mean: number | null }
type Point = [at: number, percent: number];

export class SprinkOMaticWeek extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property({attribute: false}) zones: Zone[] = [];
  @property() language = "en";

  @state() private rows: Record<string, Row[]> | null = null;
  @state() private error: string | null = null;
  private from = 0;

  private t(key: string, vars: Record<string, string | number> = {}): string {
    return say(this.words, `page.${key}`, vars);
  }

  protected firstUpdated(): void {
    void this.load();
  }

  /** As many as each zone has marks for (core/home.py's DAYS). */
  private get days(): number {
    return this.zones[0]?.days.length ?? 0;
  }

  private async load(): Promise<void> {
    this.from = Date.now() - this.days * DAY;
    const ids = this.zones.map((z) => z.deficit_id).filter((id): id is string => !!id);
    try {
      this.rows = !ids.length ? {} : await this.hass!.callWS<Record<string, Row[]>>({
        type: "recorder/statistics_during_period", start_time: new Date(this.from).toISOString(), statistic_ids: ids,
        period: "hour", types: ["mean"]});
    } catch (err) {
      this.error = (err as {message?: string})?.message ?? String(err);
    }
  }

  /** The zones that have figures, each with its own colour whatever the others have. */
  private get lines(): {zone: Zone; color: string; line: string; dot: string; points: Point[]}[] {
    const theme = getComputedStyle(this);
    return this.zones.map((zone, i) => ({zone, line: LINES[i % LINES.length], dot: DOTS[i % DOTS.length],
      color: theme.getPropertyValue(`--color-${i + 1}`).trim() || "#4269d0",
      points: (this.rows?.[zone.deficit_id ?? ""] ?? []).filter((r) => r.mean !== null && zone.due_mm > 0)
        .map((r): Point => [r.start, Math.round(r.mean! / zone.due_mm * 100)])})).filter((l) => l.points.length);
  }

  protected render(): TemplateResult {
    if (this.error) return alert("warning", this.t("days_failed", {error: this.error}));
    if (!this.rows) return spinner(this.t("loading"));
    const lines = this.lines;
    if (!lines.length) return html`<p class="none">${this.t("days_none")}</p>`;
    return html`<p class="quiet small">${this.t("days_chart", {days: this.days})}${
        lines.some((l) => l.points.some((p) => p[1] < 0)) ? ` ${this.t("days_spare")}` : ""}</p>
      ${chart(() => this.series(lines), () => this.options(), () => this.legend(lines), this.table(lines))}`;
  }

  private legend(lines: SprinkOMaticWeek["lines"]): TemplateResult {
    const key = (name: string, color: string, dashes: string) => html`<li><svg width="28" height="12" aria-hidden="true">
      <line x1="0" x2="28" y1="6" y2="6" style="stroke:${color}" stroke-width="2" stroke-dasharray=${dashes}></line></svg>${name}</li>`;
    return html`<ul class="legend">${lines.map((l) => key(l.zone.name, l.color, {solid: "none", dashed: "7 4", dotted: "2 3"}[l.line]!))}
      ${key(this.t("days_limit"), "var(--secondary-text-color)", "none")}</ul>`;
  }

  /** Lines only: Home Assistant's chart comes with few kinds of series, and one it lacks (a scatter) throws. So the
   * waterings are a line that isn't drawn, with its dots. */
  private series(lines: SprinkOMaticWeek["lines"]): unknown[] {
    const to = Date.now(), ink = getComputedStyle(this).getPropertyValue("--secondary-text-color").trim() || "#727272";
    return [...lines.map((l) => ({type: "line", id: l.zone.key, name: l.zone.name, showSymbol: false, data: l.points,
                                  color: l.color, lineStyle: {width: 2, type: l.line}})),
      ...lines.map((l) => ({type: "line", id: `${l.zone.key}-waterings`, name: this.t("days_waterings", {name: l.zone.name}),
                            showSymbol: true, symbol: l.dot, symbolSize: 10, color: l.color, lineStyle: {width: 0}, data: this.waterings(l.zone, l.points)})),
      {type: "line", id: "limit", name: this.t("days_limit"), showSymbol: false, color: ink, lineStyle: {width: 1.5},
       data: [[this.from, 100], [to, 100]]}];
  }

  /** Each day's first watering, on the zone's line at its hour. */
  private waterings(zone: Zone, points: Point[]): Point[] {
    return zone.days.filter((d) => d.at && d.kind === "watered").map((d) => Date.parse(d.at!)).filter((at) => at >= points[0][0])
      .map((at): Point => [at, points.reduce((best, p) => p[0] <= at ? p : best, points[0])[1]]);
  }

  /** From 0%, or from under it when the soil had water to spare: a floor at 0 would cut those lines (D-75). */
  private options(): unknown {
    return {xAxis: {type: "time", min: new Date(this.from), max: new Date()},
            yAxis: {type: "value", axisLabel: {formatter: "{value}%"}},
            grid: {top: 12, left: 4, right: 12, bottom: 4, containLabel: true},
            tooltip: {trigger: "axis", valueFormatter: (v: number) => `${v}%`}, legend: {show: false}};
  }

  /** The most each day, by Home Assistant's own day. */
  private table(lines: SprinkOMaticWeek["lines"]): TemplateResult {
    const date = new Intl.DateTimeFormat("en-CA", {timeZone: this.hass?.config?.time_zone});
    const most = lines.map((l) => {
      const days = new Map<string, number>();
      for (const [at, percent] of l.points) days.set(date.format(at), Math.max(percent, days.get(date.format(at)) ?? -Infinity));
      return days;
    });
    const days = [...new Set(most.flatMap((m) => [...m.keys()]))].sort();
    return html`<table><thead><tr><th scope="col">${this.t("days_day")}</th>${
      lines.map((l) => html`<th scope="col">${l.zone.name}</th>`)}</tr></thead>
      <tbody>${days.map((d) => html`<tr><th scope="row">${day(d, this.language)}</th>${most.map((m) => html`<td>${
        m.has(d) ? `${number(m.get(d)!, this.language)}%` : "—"}</td>`)}</tr>`)}</tbody></table>`;
  }

  static styles = [shared, elements, css`
    :host { display: block; }
    .legend { list-style: none; display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 8px 0; padding: 0; font-size: 13px; }
    .legend li { display: flex; align-items: center; gap: 6px; }
    table { border-collapse: collapse; width: 100%; }
    th, td { text-align: start; padding: 6px 12px 6px 0; border-bottom: 1px solid var(--divider-color); font-weight: 400;
             font-variant-numeric: tabular-nums; }
    thead th { color: var(--secondary-text-color); }
  `];
}

if (!customElements.get("sprink-o-matic-week")) customElements.define("sprink-o-matic-week", SprinkOMaticWeek);
