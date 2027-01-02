// The everyday view as `sprink_o_matic/subscribe` pushes it (core/view.py, PANEL_VERSION). Every sentence
// arrives ready in the user's language; the page decides nothing (D-57).

import type {TemplateResult} from "lit";

export const PANEL_VERSION = 18;

export interface Call {
  domain: string;
  service: string;
  data: Record<string, unknown>;
}

/** A press: what it calls, what stands before it, and why it can't be pressed now. */
export interface Action {
  label: string;
  call: Call;
  asks: "nothing" | "question" | "page";
  ask: string | null;                     // the question, and
  confirm: string | null;                 // what a yes does
  no: string | null;                      // the button that does nothing, when it isn't Cancel
  refused: string | null;
}

/** What a dialog asks: the question, what a yes does, and the button that says so, by the action's name. */
export interface Question {
  title: string;
  says: (string | TemplateResult)[];      // a sentence, or something drawn already
  yes: string;
  no?: string | null;                     // the other button; Cancel without it
  danger?: boolean;                       // it takes something away
}

/** One of a few things to choose among, and what it does. */
export interface Choice {
  value: string;
  says: string;
  action: Action;
}

export interface Picker {
  label: string;
  value: string;
  says?: string;                          // what the one in use does
  choices: Choice[] | null;
}

export interface Window {
  night: string;
  start: string;
  end: string;
  problem: string | null;
}

/** What a colour means, everywhere (docs/UX.md, 7): fine; due or waiting; wrong; paused, off or on paper. */
export type Tone = "good" | "wait" | "bad" | "off";

/** How it is, in a sentence: Home's first card (D-73). */
export interface Banner {
  tone: Tone;
  title: string;
  says: string[];
}

export type Card = "limit" | "water" | "zones" | "tank" | "month_cost" | "month_litres" | "last_rain" | "last_watering";

/** One watering of the night, for its timeline. */
export interface Pass {
  zone: string;
  start: string;
  end: string;
  now: boolean;                  // it runs
}

/** One day of a zone, by the night that began on it. */
export interface Day {
  day: string;
  kind: "watered" | "paper" | "rained" | "waited" | "problem" | "nothing" | "paused" | "none";
  tone: Tone;
  says: string;
  at: string | null;             // its first watering
}

export interface Tonight {
  night: string | null;
  phase: string;
  doing: string | null;
  litres: number | null;         // planned, or given so far; null: no plan yet
  minutes: number | null;
  estimated: boolean;            // some of the litres are worked out from an estimated flow
  passes: Pass[];                // of the plan, or of the night so far with the one that runs
  plan: boolean;
  under_way: boolean;
  dry_run: boolean;
  forced: boolean;
  cost: string | null;
  as_of: string | null;
  window: Window | null;
  cut: Action | null;
  limit: NightLimit | null;
}

/** Tonight's limit (F-200, D-58): litres with minutes beside them; null minutes when no flow is known. */
export interface NightLimit {
  litres: number | null;         // null: no nightly limit, `off` says why
  minutes: number | null;
  off: string | null;
  room_l: number | null;         // what the night may use; null: no limit at all
  room_min: number | null;
  by: string;                    // what set it: tonight's limit, the money left, the absolute maximum, nothing
  max_l: number;
  reached: string | null;        // the absolute maximum bound the night: the error
}

/** The last short night, split by importance (F-201, D-58). */
export interface ShortNight {
  night: string;
  litres: number;
  minutes: number | null;
  zones: {key: string; name: string; weight: number; litres: number; left: string; dropped: boolean}[];
}

export interface Probe {
  name: string;
  entity: string;
  status: string;
  says: string;
  points: string | null;         // its soaked and dry readings; null for a water balance, which has none
}

export interface Probes {
  says: string;                  // the zone's deficit by them and by the balance
  trust: number;
  trust_used: number;
  probes: Probe[];
  short: string | null;          // in a few words, one of those that don't count in full yet; null: none
  waits: {stage: string; names: string[]; says: string}[];      // in full, once for those that share it; no names: all
  until: string | null;          // what the zone goes by meanwhile
  how: string | null;            // how a probe's reading comes to mean something; null: all of it typed
  skip_wait: string | null;
  settings: string | null;       // the page where the readings are typed, for an administrator
}

export interface Zone {
  key: string;
  name: string;
  weight: number;
  deficit: string;               // or what it has to spare (D-94)
  due_mm: number;
  fraction: number;
  water_l: number;
  paused: boolean;
  skipped: boolean;
  valve_open: boolean;
  state: {tone: Tone; says: string};
  days: Day[];                   // the last ones (core/home.py, DAYS), the oldest first
  deficit_id: string | null;     // its sensor; null when it is disabled
  last_watering: string;         // when, how much and whose, or that there is none (D-95)
  flow: {lpm: number; estimated: boolean; says: string} | null;     // null: no flow known
  tonight: {why: string; says: string; says_deficit: boolean; start: string | null; end: string | null; minutes: number; litres: number;
            estimated: boolean;           // its own litres; `flow` says of the flow
            owed_l: number | null; outside: string | null} | null;
  probes: Probes | null;
  skip: Action;
  pause: Action;
}

export interface Figures {
  litres: number;
  minutes: number;
  cost: string;
  budget_cost: string;
  extra_cost: string;
  extra: boolean;
  estimated: boolean;            // the litres, by an estimated flow; the money always is
  start: string | null;
  as_of: string | null;
  zones: {key: string; name: string; mm: number; litres: number; estimated: boolean; minutes: number;
          says: string | null}[];                       // why it gets none, or what cuts it; null: it gets it all
}

export interface ForceChoice {
  key: string;
  kind: "force" | "full";
  when: "now" | "tonight";
  label: string;
  /** Force full's only: an amount of the user's own, and the field's limits. */
  amount: {mm: number | null; min: number; step: number; max: number} | null;
  figures: Figures | null;
  press: Action;
}

export interface Force {
  mode: string;                  // what forcing does in the mode there is
  choices: ForceChoice[];
  set: {label: string; night: string; cancel: Action} | null;
}

export interface LastNight {
  night: string;
  dry_run: boolean;
  forced: boolean;
  estimated: boolean;
  stopped: string | null;
  waits: {says: string; minutes: number}[];
  outside: string | null;        // someone else watered too: the total, ours and theirs (F-213)
  zones: {key: string; name: string; says: string; minutes: number; litres: number; mm: number;
          start: string | null; end: string | null; outside: string | null}[];      // outside: by someone else (F-213)
}

/** The billing month's water (D-72): ours, as the cost counts it. */
export interface Water {
  month: string;
  litres: number;
  estimated: boolean;            // some of it, by a zone's flow and not by a meter
  zones: {key: string; name: string; litres: number; estimated: boolean}[];
  outside_l: number;             // what someone else watered: in none of the litres, nor in the money (F-213)
  outside_estimated: boolean;
  on_paper: boolean;             // the month has nights of a dry run, which are in none of the litres
  last_night: {night: string; litres: number; dry_run: boolean; estimated: boolean} | null;
  /** What the budget covers of the zones' need, by design (F-228); null while it isn't known. */
  need: string | null;
  /** What cuts it most: its key, and in words, whose setting it is and where (D-64); null when nothing does. */
  need_limit: string | null;
  need_hint: string | null;
}

export interface Money {
  spent: string;
  cap: string | null;            // none in yolo: money is no limit
  left: string | null;
  days_left: number;
  fraction: number | null;
  spent_12: string;
  year: string;
  fraction_12: number;
  extra: string;
  extra_12: string;
  /** What makes the sums an estimate; none: they aren't one. The house's usual month, some litres by their flow. */
  estimated_by: ("house" | "flow")[];
  estimated_12: boolean;         // any of the 12 months is one
  limit: string | null;
  care: Picker & {note: string};         // what the levels only do, said once by their list
  spread: {label: string; says: string};
  /** This billing month's money-gone notices (F-230): how many went, when the first did, in words. */
  gone: {sent: number; at: string | null; says: string};
}

export interface Tank {
  level_l: number | null;        // null: never known
  available_l: number;
  capacity_l: number;
  reserve_l: number;
  fraction: number;
  filling: boolean;
  estimated: boolean;            // counted, not read from a level sensor
  full_at: string | null;
  full: Action;
}

/** A dismissable warning that holds now, not dismissed (D-62). */
export interface Warning {
  key: string;
  says: string;
  error: boolean;
  /** It can't be dismissed: how the install stands, not an event (F-071). */
  stays: boolean;
  /** The address of the settings page that settles it (`tank`, `zones/lawn`, `tank?show=<setting>`), when there is one. */
  settings?: string | null;
  /** What else can be done about it, by an administrator. */
  act?: Action | null;
}

/** An entry of the dismissed list (D-62): administrators only. */
export interface Dismissed {
  key: string;
  says: string;
  holds: boolean;
  at: string;
}

export interface View {
  version: number;
  loaded: boolean;
  at?: string;
  entry_id?: string;
  admin?: boolean;
  mode?: Picker;
  alert?: {kind: string; text: string} | null;
  banner?: Banner;
  cards?: Card[];
  decimals?: number | null;     // of money, as set; null: as Home Assistant shows it (D-90)
  last?: Record<"last_rain" | "last_watering", {value: string; under: string}>;      // said (core/home.py)
  warnings?: Warning[];
  dismissed?: Dismissed[] | null;
  short_night?: ShortNight | null;
  tonight?: Tonight;
  zones?: Zone[];
  force?: Force;
  last_night?: LastNight | null;
  water?: Water;
  money?: Money | null;          // none: the water is free (D-72)
  tank?: Tank | null;
}

/** The little of Home Assistant's `hass` object the page uses. */
/** Where the panel is, as Home Assistant gives it: its own address, and what follows it. */
export interface Route {
  prefix: string;
  path: string;
}

/** The panel's parent, `ha-panel-custom`: its `navigate` is Home Assistant's, given to custom panels. */
export interface Host extends HTMLElement {
  navigate(path: string, options?: {replace?: boolean}): Promise<unknown>;
}

export interface EntityState {
  entity_id: string;
  state: string;
  attributes: Record<string, unknown>;
}

export interface Hass {
  language: string;
  states: Record<string, EntityState>;
  services?: Record<string, Record<string, unknown>>;         // the actions, by domain and name
  formatEntityState(state: EntityState): string;
  locale?: {language: string; number_format?: string; time_format?: string; first_weekday?: string};     // the user's profile
  config?: {time_zone: string; currency?: string};
  entities?: Record<string, {platform?: string; translation_key?: string; display_precision?: number | null}>;
  connection: {
    subscribeMessage<T>(callback: (message: T) => void, message: Record<string, unknown>):
      Promise<() => Promise<void> | void>;
    addEventListener?(event: "ready" | "disconnected", listener: () => void): void;
    removeEventListener?(event: "ready" | "disconnected", listener: () => void): void;
  };
  callWS<T>(message: Record<string, unknown>): Promise<T>;
  callService(domain: string, service: string, data?: Record<string, unknown>): Promise<unknown>;
}
