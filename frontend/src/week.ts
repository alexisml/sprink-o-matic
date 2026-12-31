// The last days of every zone in one chart (D-73), drawn by deficit.ts. The figures are Home Assistant's own long-term
// statistics of the deficit sensors, read when the chart is opened: the integration keeps none of its own.

import {LitElement, css, html, type PropertyValues, type TemplateResult} from "lit";
import {property, state} from "lit/decorators.js";

import {deficitStyle, drawn, legend, look, share, spare, type Line, type Point} from "./deficit";
import {ENGLISH, say, type Locale, type Vars, type Words} from "./format";
import {alert, elements, failure, spinner} from "./ha";
import {shared} from "./styles";
import type {Hass, Zone} from "./types";

const DAY = 86_400_000;

/** A row of `recorder/statistics_during_period`: the start in ms, and the hour's mean. */
interface Row { start: number; mean: number | null }

export class SprinkOMaticWeek extends LitElement {
  @property({attribute: false}) hass?: Hass;
  @property({attribute: false}) words: Words = {};
  @property({attribute: false}) zones: Zone[] = [];
  @property({attribute: false}) locale: Locale = ENGLISH;
  @property({type: Boolean}) lost = false;

  @state() private rows: Record<string, Row[]> | null = null;
  @state() private error: string | null = null;              // why there are no figures
  private from = 0;

  private readonly t = (key: string, vars: Vars = {}): string => say(this.words, `page.${key}`, vars, this.locale);

  protected firstUpdated(): void {
    void this.load();
  }

  protected updated(changed: PropertyValues<this>): void {
    if (changed.get("lost") && this.error) void this.load();         // back: what it couldn't read is asked again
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
      this.error = null;
    } catch (err) {
      this.error = failure(this.t, err, "days_failed").says;
    }
  }

  /** The zones that have figures. */
  private get lines(): Line[] {
    return this.zones.map((zone, i) => {
      const points = (this.rows?.[zone.deficit_id ?? ""] ?? []).filter((r) => r.mean !== null && zone.due_mm > 0)
        .map((r): Point => [r.start, share(r.mean!, zone.due_mm)]);
      return {key: zone.key, name: zone.name, ...look(this, i), points, waterings: points.length ? this.waterings(zone, points) : []};
    }).filter((l) => l.points.length);
  }

  protected render(): TemplateResult {
    if (this.error) return alert("warning", this.error);
    if (!this.rows) return spinner(this.t("loading"));
    const lines = this.lines;
    if (!lines.length) return html`<p class="none">${this.t("days_none")}</p>`;
    const to = Date.now();
    return html`<p class="quiet small">${this.t("days_chart", {days: this.days})}${spare(this.t, lines)}</p>
      ${drawn(this, this.t, lines, {limits: [this.from, to], xAxis: {type: "time", min: new Date(this.from), max: new Date(to)},
        key: legend(this.t, lines), days: this.most(lines), locale: this.locale})}`;
  }

  /** Each day's first watering, on the zone's line at its hour. */
  private waterings(zone: Zone, points: Point[]): Point[] {
    return zone.days.filter((d) => d.at && d.kind === "watered").map((d) => Date.parse(d.at!)).filter((at) => at >= points[0][0])
      .map((at): Point => [at, points.reduce((best, p) => p[0] <= at ? p : best, points[0])[1]]);
  }

  /** The most each day, by Home Assistant's own day. */
  private most(lines: Line[]): [string, (number | undefined)[]][] {
    const date = new Intl.DateTimeFormat("en-CA", {timeZone: this.hass?.config?.time_zone});
    const most = lines.map((l) => {
      const days = new Map<string, number>();
      for (const [at, percent] of l.points) days.set(date.format(at), Math.max(percent, days.get(date.format(at)) ?? -Infinity));
      return days;
    });
    return [...new Set(most.flatMap((m) => [...m.keys()]))].sort().map((d) => [d, most.map((m) => m.get(d))]);
  }

  static styles = [shared, elements, deficitStyle, css`:host { display: block; }`];
}

if (!customElements.get("sprink-o-matic-week")) customElements.define("sprink-o-matic-week", SprinkOMaticWeek);
