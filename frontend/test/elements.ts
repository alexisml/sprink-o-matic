// Home Assistant's own elements as the panel relies on them (docs/UX.md, 1): plain copies of their interface, not of
// their look. `RELIED` is what is relied on; `real.spec.ts` checks it in a real Home Assistant (`npm run test:real`), and a
// test here checks the copies against it, so the two can't drift apart.

/** Each element, with the properties the panel sets on it. */
export const RELIED: Record<string, string[]> = {
  "ha-card": [],
  "ha-button": ["appearance", "variant", "disabled", "loading"],
  "ha-icon-button": ["path", "label", "disabled"],
  "hass-tabs-subpage": ["mainPage", "backPath", "backCallback", "route", "tabs"],
  "ha-tab-group": ["activation"],
  "ha-tab-group-tab": ["panel", "active"],
  "ha-list-base": [],
  "ha-list-item-button": ["disabled"],
  "ha-alert": ["alertType"],
  "ha-expansion-panel": ["header", "secondary", "expanded", "outlined"],
  "ha-spinner": ["size"],
  "ha-switch": ["checked", "disabled"],
  "ha-settings-row": [],
  "ha-input": ["value", "label", "hint", "invalid", "validationMessage", "required", "disabled", "placeholder",
               "inputmode"],
  "ha-selector": ["hass", "label", "helper", "required", "disabled", "selector", "value"],
  "ha-adaptive-dialog": ["open", "headerTitle", "width"],
  "ha-dialog-footer": [],
  "ha-tooltip": ["for"],
  "ha-chart-base": ["data", "options", "height"],
};

/** Runs in the page: defines the copies. */
export function define(relied: Record<string, string[]>): void {
  type Draw = (e: any, root: ShadowRoot) => void;
  const make = (tag: string, draw: Draw, more: (e: any) => void = () => {}) => {
    const props = relied[tag];
    if (!props) throw new Error(`not relied on: ${tag}`);
    customElements.define(tag, class extends HTMLElement {
      static observedAttributes = props.map((p) => p.toLowerCase());
      private at: Record<string, any> = {};
      private due = false;
      constructor() {
        super();
        this.attachShadow({mode: "open", delegatesFocus: tag !== "ha-tab-group-tab"});
        for (const p of props) {
          const was = (this as any)[p];
          Object.defineProperty(this, p, {configurable: true, get: () => this.at[p],
            set: (v) => { if (this.at[p] !== v) { this.at[p] = v; this.draw(); } }});
          if (was !== undefined) (this as any)[p] = was;
        }
        more(this);
      }
      attributeChangedCallback(name: string, _: string | null, now: string | null) {
        const p = props.find((x) => x.toLowerCase() === name)!;
        (this as any)[p] = now === "" ? true : now ?? false;
      }
      connectedCallback() { this.draw(); }
      draw() {                                           // as Lit does: once, after what is under way
        if (this.due) return;
        this.due = true;
        queueMicrotask(() => { this.due = false; draw(this, this.shadowRoot!); });
      }
    });
  };
  const say = (e: Element, type: string, detail: unknown) => e.dispatchEvent(new CustomEvent(type, {detail, bubbles: true, composed: true}));
  /** The first drawing builds; the next ones only change it, so that the focus and the cursor stay. */
  const built = (root: ShadowRoot, html: string): boolean => {
    if (root.childNodes.length) return false;
    root.innerHTML = `<style>:host{display:block} button,select,input:not([type=checkbox]):not([type=radio]),textarea{font:inherit;min-height:44px;
      box-sizing:border-box;max-width:100%} [hidden]{display:none!important}</style>${html}`;
    return true;
  };
  const $ = (root: ShadowRoot, q: string): any => root.querySelector(q);

  make("ha-card", (_, r) => { built(r, "<slot></slot>"); });
  make("ha-chart-base", (_, r) => { built(r, "<canvas style=\"max-width:100%\"></canvas>"); });
  // On what has the id: shown by a pointer, after a while, and by focus; a press closes it, and its own focus opens none.
  // Over the page, as Home Assistant's: taking up room, it would move what it is for from under the pointer, and close.
  make("ha-tooltip", (e, r) => {
    if (!built(r, '<style>div{position:fixed;pointer-events:none}</style><div role="tooltip" hidden><slot></slot></div>')) return;
    const on = (e.getRootNode() as ShadowRoot).getElementById(e.for)!, box = $(r, "div");
    e.id = `tooltip-${e.for}`;
    on.setAttribute("aria-labelledby", e.id);                      // as Home Assistant's: closed, that is no name at all
    let soon = 0, pressed = false;
    const show = (now: boolean) => { clearTimeout(soon); box.hidden = !now; e.toggleAttribute("open", now); };
    on.addEventListener("mouseover", () => { if (!pressed) soon = window.setTimeout(() => show(true), 50); });
    on.addEventListener("mouseout", () => { pressed = false; show(false); });
    on.addEventListener("mousedown", () => { pressed = true; show(false); });
    on.addEventListener("focus", () => { if (!pressed) show(true); }, true);
    on.addEventListener("blur", () => { pressed = false; show(false); }, true);
  });
  make("ha-spinner", (_, r) => { built(r, "<i></i>"); });
  make("ha-settings-row", (_, r) => { built(r, '<slot name="heading"></slot><slot name="description"></slot><slot></slot>'); });
  make("ha-list-base", (_, r) => { built(r, "<slot></slot>"); });
  make("ha-dialog-footer", (_, r) => { built(r, '<slot name="secondaryAction"></slot><slot name="primaryAction"></slot>'); });

  const pressable = (label: boolean): Draw => (e, r) => {
    if (built(r, `<style>:host{display:inline-block}</style><button>${label ? "×" : "<slot></slot>"}</button>`)) {
      e.addEventListener("click", (ev: Event) => { if (e.disabled || e.loading) ev.stopImmediatePropagation(); }, true);
    }
    $(r, "button").disabled = !!e.disabled;
    if (label) $(r, "button").setAttribute("aria-label", e.label ?? "");
  };
  make("ha-button", pressable(false));
  make("ha-icon-button", pressable(true));
  // Home Assistant's settings frame: on a phone the tabs are at the bottom. It leaves room for the
  // phone's own bars itself, but with the tabs at the top not at the left or the bottom. A press of a tab nobody prevented replaces the page.
  customElements.define("ha-icon-button-arrow-prev", class extends HTMLElement {});
  make("hass-tabs-subpage", (e, r) => {
    const narrow = matchMedia("(max-width: 870px)").matches, tabs = e.tabs ?? [], shown = tabs.length > 1;
    const at = `${e.route?.prefix}${e.route?.path}`, active = tabs.find((t: any) => at === t.path || at.startsWith(`${t.path}/`));
    if (built(r, `<style>:host{display:flex!important;flex-direction:column} #bar{display:flex;height:56px;flex:none;align-items:center;padding-top:var(--safe-area-inset-top)}
        #tabbar{display:flex;flex:1;justify-content:space-around;height:56px;overflow:hidden} #tabbar a{overflow:hidden;flex:0 1 auto;min-width:0;text-align:center;font-size:12px}
        #content{flex:1;overflow:auto;position:relative;padding-right:var(--safe-area-inset-right)} :host([narrow]) #content{padding-left:var(--safe-area-inset-left)} #tabbar.bottom{flex:none;padding-bottom:var(--safe-area-inset-bottom)}</style>
        <div id="bar"><button id="menu" aria-label="Sidebar toggle">=</button><ha-icon-button-arrow-prev><a><button aria-label="Back">&lt;</button></a></ha-icon-button-arrow-prev>
        <slot name="header"></slot></div><div id="content"><slot></slot></div><nav id="tabbar"></nav>`)) {
      $(r, "#menu").onclick = () => say(e, "hass-toggle-menu", undefined);
      $(r, "ha-icon-button-arrow-prev").onclick = (ev: MouseEvent) => { ev.preventDefault(); e.backCallback(); };
      $(r, "#tabbar").onclick = (ev: MouseEvent) => { if (!ev.defaultPrevented && !ev.metaKey) throw new Error("a tab pressed past the panel"); };
    }
    e.toggleAttribute("narrow", narrow);
    $(r, "#menu").hidden = !e.mainPage || !narrow;
    $(r, "ha-icon-button-arrow-prev").hidden = !!e.mainPage;
    $(r, "slot[name=header]").hidden = shown && !narrow;
    const bar = $(r, "#tabbar");
    bar.className = narrow ? "bottom" : "";
    bar.hidden = !shown;
    if (!narrow && bar.parentNode === r) $(r, "#bar").append(bar);
    while (bar.children.length < tabs.length) bar.append(document.createElement("a"));
    while (bar.children.length > tabs.length) bar.lastChild.remove();
    tabs.forEach((t: any, i: number) => {
      const a = bar.children[i];
      a.href = t.path;
      if (t === active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      a.innerHTML = `<svg width="24" height="24" aria-hidden="true"><path d="${t.iconPath}"></path></svg><div class="name"></div>${t.badge ? '<span class="badge"></span>' : ""}`;
      a.querySelector(".name").textContent = t.name;
      if (t.badge) a.querySelector(".badge").textContent = t.badge;
    });
  });
  make("ha-list-item-button", (e, r) => {
    built(r, `<button style="display:block;width:100%;text-align:start"><slot name="headline"></slot><slot name="supporting-text"></slot>
      <slot name="end"></slot></button>`);
    $(r, "button").disabled = !!e.disabled;
  });
  make("ha-alert", (_, r) => { built(r, '<div role="alert"><slot></slot><slot name="action"></slot></div>'); });

  // The group keeps the tab shown itself, and says so also when the page changed it; a press of the tab shown says nothing.
  make("ha-tab-group", (e, r) => {
    if (built(r, '<div role="tablist" style="display:flex;overflow-x:auto"><slot name="nav"></slot></div>')) {
      e.show = (tab: any) => {
        if (e.shown === tab) return;
        const first = !e.shown;
        e.shown = tab;
        for (const t of e.querySelectorAll("ha-tab-group-tab")) t.active = t === tab;
        tab.scrollIntoView({block: "nearest", inline: "center"});
        if (!first) say(e, "wa-tab-show", {name: tab.panel});
      };
      e.addEventListener("keydown", (ev: KeyboardEvent) => {
        const all = [...e.querySelectorAll("ha-tab-group-tab")] as any[], i = all.indexOf(ev.target);
        if (ev.key === "ArrowRight") all[(i + 1) % all.length].focus();
        if (ev.key === "ArrowLeft") all[(i + all.length - 1) % all.length].focus();
        if (ev.key === "Enter" || ev.key === " ") (ev.target as HTMLElement).click();
      });
      e.addEventListener("click", (ev: Event) => { const t = (ev.target as Element).closest("ha-tab-group-tab"); if (t) e.show(t); });
    }
    const label = e.getAttribute("aria-label");
    if (label) $(r, "[role=tablist]").setAttribute("aria-label", label);
  });
  make("ha-tab-group-tab", (e, r) => {
    built(r, '<style>:host{display:block;flex:none;box-sizing:border-box;height:48px;padding:14px;white-space:nowrap}</style><slot></slot>');
    e.setAttribute("role", "tab");
    e.setAttribute("aria-selected", String(!!e.active));
    e.tabIndex = e.active ? 0 : -1;
    if (e.active) queueMicrotask(() => e.closest("ha-tab-group")?.show?.(e));
  });

  make("ha-expansion-panel", (e, r) => {
    if (built(r, `<div role="button" tabindex="0" style="min-height:48px"><span class="header"></span> <small></small> <slot
        name="icons"></slot></div><div class="content"><slot></slot></div>`)) {
      const turn = () => { e.expanded = !e.expanded; say(e, "expanded-changed", {expanded: e.expanded}); };
      $(r, "[role=button]").onclick = turn;
      $(r, "[role=button]").onkeydown = (ev: KeyboardEvent) => { if (ev.key === "Enter" || ev.key === " ") turn(); };
    }
    $(r, ".header").textContent = e.header ?? "";
    $(r, "small").textContent = e.secondary ?? "";
    $(r, "[role=button]").setAttribute("aria-expanded", String(!!e.expanded));
    $(r, ".content").hidden = !e.expanded;
  });

  make("ha-switch", (e, r) => {
    if (built(r, '<label><input type="checkbox" role="switch" style="width:44px;height:44px;margin:0"><slot></slot></label>')) {
      $(r, "input").onchange = () => { e.checked = $(r, "input").checked; e.dispatchEvent(new Event("change", {bubbles: true})); };
    }
    $(r, "input").checked = !!e.checked;
    $(r, "input").disabled = !!e.disabled;
  });

  make("ha-input", (e, r) => {
    if (built(r, "<label><span></span><input type=text style='width:100%'></label><slot name=end></slot><p></p>")) {
      $(r, "input").addEventListener("input", () => { e.value = $(r, "input").value; });        // the native event goes on from here
    }
    const input = $(r, "input");
    $(r, "label span").textContent = `${e.label ?? ""}${e.required ? "*" : ""}`;
    $(r, "p").textContent = e.invalid ? e.validationMessage : e.hint;
    $(r, "p").className = e.invalid ? "problem" : "help";
    input.setAttribute("aria-label", e.label ?? "");
    if (input.value !== (e.value ?? "")) input.value = e.value ?? "";
    input.disabled = !!e.disabled;
    input.placeholder = e.placeholder ?? "";
    if (e.inputmode) input.setAttribute("inputmode", e.inputmode);
  });

  make("ha-adaptive-dialog", (e, r) => {
    if (built(r, '<style>:host{display:contents}</style><dialog><button aria-label="Close">×</button><h2></h2><slot></slot><slot name="footer"></slot></dialog>')) {
      const d = $(r, "dialog");
      $(r, "button").onclick = () => d.close();
      d.onclick = (ev: Event) => { if (ev.target === d) d.close(); };
      d.onclose = () => say(e, "closed", undefined);
    }
    $(r, "h2").textContent = e.headerTitle;
    $(r, "dialog").setAttribute("aria-label", e.headerTitle ?? "");
    if (e.open && e.isConnected && !$(r, "dialog").open) $(r, "dialog").showModal();
  });

  // By what it takes: the kinds the panel asks for, each with a control of the browser's.
  make("ha-selector", (e, r) => {
    const [kind, how] = Object.entries(e.selector ?? {})[0] as [string, any] ?? ["", {}];
    const give = (value: unknown, isValid = true) => { e.value = value; say(e, "value-changed", {value, isValid}); };
    const values = [e.value ?? []].flat().map(String);
    const label = document.createElement("div");
    label.textContent = `${e.label ?? ""}${e.required ? "*" : ""}`;
    const help = document.createElement("p");
    help.textContent = e.helper ?? "";
    help.className = "help";
    let field: HTMLElement;
    const choose = (all: {value: string; label: string}[], multiple: boolean) => {
      const s = document.createElement("select");
      s.multiple = multiple;
      if (!multiple) s.add(new Option("", ""));
      for (const o of all) s.add(new Option(o.label, o.value, false, values.includes(o.value)));
      s.onchange = () => { const v = [...s.selectedOptions].map((o) => o.value); give(multiple ? v : v[0] || undefined); };
      return s;
    };
    const ticks = (type: "radio" | "checkbox") => {
      const box = document.createElement("div");
      box.setAttribute("role", type === "radio" ? "radiogroup" : "group");
      for (const o of how.options) {
        const l = document.createElement("label"), i = document.createElement("input");
        l.style.cssText = "display:flex;align-items:center;min-height:44px";
        Object.assign(i, {type, name: "o", value: o.value, checked: values.includes(o.value), disabled: !!e.disabled || !!o.disabled});
        i.onchange = () => give(type === "radio" ? o.value
          : [...box.querySelectorAll("input")].filter((x) => x.checked).map((x) => x.value));
        l.append(i, o.label);
        if (o.description) l.append(Object.assign(document.createElement("small"), {textContent: o.description}));
        box.append(l);
      }
      return box;
    };
    if (kind === "select" && how.mode === "box") field = ticks("radio");
    else if (kind === "select" && how.mode === "list") field = ticks("checkbox");
    else if (kind === "select") {
      const all = how.options.map((o: any) => typeof o === "string" ? {value: o, label: o} : o);
      for (const v of values) if (how.custom_value && !all.some((o: any) => o.value === v)) all.push({value: v, label: v});
      field = choose(all, false);
    } else if (kind === "entity") {
      const domains = how.filter[0].domain;
      field = choose(Object.keys(e.hass?.states ?? {}).filter((id) => domains.includes(id.split(".")[0])).sort()
        .map((id) => ({value: id, label: id})), !!how.multiple);
    } else if (kind === "time") {
      const i = document.createElement("input");
      i.type = "time";
      i.value = String(e.value ?? "").slice(0, 5);
      i.oninput = () => { if (i.value) give(`${i.value}:00`); };
      const x = Object.assign(document.createElement("button"), {textContent: "×", onclick: () => give(undefined)});
      x.setAttribute("aria-label", `Clear ${e.label}`);
      field = document.createElement("div");
      field.append(i, ...(e.value && !e.required ? [x] : []));
    } else {
      const t = document.createElement("textarea");
      t.value = e.value === undefined ? "" : JSON.stringify(e.value, null, 1);
      t.onchange = () => { try { give(t.value ? JSON.parse(t.value) : undefined); } catch { give(undefined, false); } };
      field = t;
    }
    for (const c of [field, ...field.querySelectorAll("input, button")]) {
      if (e.disabled) (c as any).disabled = true;
      if (c.matches("select, textarea, input[type=time]")) c.setAttribute("aria-label", e.label ?? "");
    }
    if (field.matches("div")) field.setAttribute("aria-label", e.label ?? "");
    const at = r.activeElement as HTMLInputElement | null, was = at && [...r.querySelectorAll("input, select, textarea")].indexOf(at);
    const typed = r.querySelector("textarea");
    if (typed) {                                                   // the same thing, as it was typed
      try { if (JSON.stringify(JSON.parse(typed.value || "null")) === JSON.stringify(e.value ?? null)) return; } catch { return; }
    }
    r.replaceChildren(label, field, help);
    if (was !== null && was >= 0) ([...r.querySelectorAll("input, select, textarea")][was] as HTMLElement | undefined)?.focus();
  });
}
