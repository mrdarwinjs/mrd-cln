// Small DOM helpers shared by the pages. Text is always set as text, never as HTML.
import { call, relaunchAsAdmin, type Handlers } from "./api";
import { t } from "./i18n";

export const state = {
  admin: false,
  settings: {} as Record<string, any>,
  busy: false,
};

type Child = Node | string | null | undefined | false;

export function h<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  props: Record<string, any> = {},
  ...children: Child[]
): HTMLElementTagNameMap[K] {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (key === "class") element.className = value;
    else if (key in element) (element as any)[key] = value;
    else element.setAttribute(key, String(value));
  }
  element.append(...children.filter((c): c is Node | string => Boolean(c) || c === ""));
  return element;
}

export const button = (label: string, onclick: () => void, kind = "primary") =>
  h("button", { class: kind, type: "button", onclick }, label);

/** A button that changes something: disabled while a task is running. */
export function action(label: string, onclick: () => void, kind = "primary"): HTMLButtonElement {
  const b = button(label, onclick, kind);
  b.dataset.action = "1";
  b.disabled = state.busy;
  return b;
}

export function header(glyph: string, title: string, subtitle: string): HTMLElement {
  return h("div", { class: "card head" }, h("div", { class: "tile icon" }, glyph),
    h("div", {}, h("h1", {}, title), h("p", { class: "sub" }, subtitle)));
}

/** A progress/gauge bar. Unlike <progress> and <meter>, its fill can transition. */
export function meterBar(kind = "") {
  const fill = h("i");
  const element = h("div", { class: `bar ${kind}`, role: kind === "gauge" ? "meter" : "progressbar", "aria-valuemin": 0, "aria-valuemax": 100 });
  element.append(fill);
  return {
    element,
    /** fraction is 0..1; null means unknown (indeterminate). */
    set(fraction: number | null) {
      const percent = fraction === null ? null : Math.min(Math.max(fraction, 0), 1) * 100;
      element.classList.toggle("indeterminate", percent === null);
      fill.style.width = `${percent ?? 0}%`;
      if (percent === null) element.removeAttribute("aria-valuenow");
      else element.setAttribute("aria-valuenow", String(Math.round(percent)));
    },
  };
}

export function summary() {
  const big = h("div", { class: "big" });
  const title = h("h2");
  const sub = h("p", { class: "sub" });
  const buttons = h("div", { class: "buttons" });
  const bar = meterBar();
  bar.element.hidden = true;
  const element = h("div", { class: "card summary" }, big, h("div", { class: "grow" }, title, sub), buttons, bar.element);
  return {
    element, buttons,
    set(value: string, head: string, text = "", tone = "") {
      big.textContent = value;
      big.className = `big ${tone}`;
      title.textContent = head;
      sub.textContent = text;
    },
    progress(on: boolean, fraction?: number | null) {
      bar.element.hidden = !on;
      bar.set(on ? fraction ?? null : 0);
    },
  };
}

export function logPanel() {
  const out = h("pre", { class: "log" });
  const element = h("div", { class: "card logcard" },
    h("div", { class: "logtop" }, h("strong", {}, t("Activity log")), button(t("Clear"), () => (out.textContent = ""), "ghost")),
    out);
  return {
    element,
    write(line: string) {
      out.append(`${line}\n`);
      out.scrollTop = out.scrollHeight;
    },
  };
}

export type Row = {
  title: string;
  sub?: string;
  right?: string;
  tone?: string;
  icon?: string;
  checked?: boolean;
  radio?: string;
  onToggle?: (checked: boolean) => void;
  button?: { label: string; run: () => void };
};

export function row(r: Row): HTMLElement {
  let control: HTMLInputElement | null = null;
  if (r.onToggle) {
    control = h("input", { type: r.radio ? "radio" : "checkbox", name: r.radio, checked: Boolean(r.checked) });
    control.addEventListener("change", () => r.onToggle!(control!.checked));
  }
  const icon = r.icon === undefined ? null
    : r.icon ? h("img", { class: "appicon", src: r.icon, alt: "" })
    : h("span", { class: "appicon letter" }, r.title.slice(0, 1).toUpperCase());
  return h(control ? "label" : "div", { class: `row ${r.tone ?? ""}` },
    control, icon,
    h("div", { class: "grow" }, h("div", {}, r.title), r.sub ? h("div", { class: "sub" }, r.sub) : null),
    r.right ? h("span", { class: "right" }, r.right) : null,
    r.button ? action(r.button.label, r.button.run, "small") : null);
}

export const section = (title: string, sub = "") =>
  h("div", { class: "section" }, h("h3", {}, title), sub ? h("p", { class: "sub" }, sub) : null);

export const note = (text: string, tone = "muted") => h("p", { class: `note ${tone}` }, text);

export const list = () => h("div", { class: "card list" });

function dialog(message: string, buttons: [string, boolean, string][]): Promise<boolean> {
  return new Promise((resolve) => {
    const box = h("dialog", { class: "card" }, h("p", {}, message));
    const done = (value: boolean) => {
      box.close();
      box.remove();
      resolve(value);
    };
    box.append(h("div", { class: "buttons" }, ...buttons.map(([label, value, kind]) => button(label, () => done(value), kind))));
    box.addEventListener("cancel", (event) => {
      event.preventDefault();
      done(false);
    });
    document.body.append(box);
    box.showModal();
  });
}

export const ask = (message: string) => dialog(message, [[t("No"), false, "secondary"], [t("Yes"), true, "primary"]]);
export const tell = (message: string) => dialog(message, [["OK", true, "primary"]]).then(() => undefined);

export async function needAdmin(what: string): Promise<boolean> {
  if (state.admin) return true;
  const yes = await ask(t("{what} requires administrator rights.\n\nRestart the app as administrator?", { what }));
  if (yes) await relaunchAsAdmin().catch((error) => tell(String(error)));
  return false;
}

export const onBusy: ((busy: boolean) => void)[] = [];

function setBusy(busy: boolean) {
  state.busy = busy;
  for (const b of document.querySelectorAll<HTMLButtonElement>("button[data-action]")) b.disabled = busy;
  onBusy.forEach((listener) => listener(busy));
}

/** Runs a long task: one at a time, errors are shown, never thrown. */
export async function run<T>(method: string, params: object = {}, handlers: Handlers = {}): Promise<T | undefined> {
  if (state.busy) {
    await tell(t("Another task is still running, please wait."));
    return undefined;
  }
  setBusy(true);
  try {
    return await call<T>(method, params, handlers);
  } catch (error) {
    handlers.log?.(`[ERROR] ${(error as Error).message}`);
    await tell((error as Error).message);
    return undefined;
  } finally {
    setBusy(false);
  }
}

/** A quick request whose failure is only shown, without the busy state. */
export async function get<T>(method: string, params: object = {}): Promise<T | undefined> {
  try {
    return await call<T>(method, params);
  } catch (error) {
    await tell((error as Error).message);
    return undefined;
  }
}

export async function setSetting(key: string, value: unknown): Promise<void> {
  const saved = await get<any>("settings.set", { key, value });
  if (saved !== undefined) state.settings[key] = saved;
}

export type Page = { element: HTMLElement; shown?: () => void; hidden?: () => void };
