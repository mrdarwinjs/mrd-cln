import { getCurrentWindow } from "@tauri-apps/api/window";
import { call, connect, relaunchAsAdmin } from "./api";
import { setCatalog, t } from "./i18n";
import { cleanup } from "./pages/cleanup";
import { dashboard } from "./pages/dashboard";
import { debloat } from "./pages/debloat";
import { repair, restore, updates } from "./pages/maintenance";
import { difference, disk, services, startup } from "./pages/readonly";
import { settings, theme } from "./pages/settings";
import { speed } from "./pages/speed";
import "./styles.css";
import { applyTheme } from "./themes";
import { ask, h, onBusy, run, state, tell, type Page } from "./ui";

// [name (also the translation key), Segoe Fluent Icons glyph], same order as the Python sidebar
const TABS: [string, string][] = [
  ["Dashboard", ""], ["Cleanup", ""], ["Speed up", ""], ["Startup", ""], ["Disk", ""],
  ["Debloat", ""], ["Services", ""], ["Repair", ""], ["Restore", ""], ["Updates", ""],
  ["Difference", ""], ["Theme", ""], ["Settings", ""],
];

let info: any;

function build(active: string): void {
  const status = h("div", { class: "status" });
  const badge = h("div", { class: "status sub" });
  const content = h("main");
  const pages = new Map<string, Page>();
  const nav = new Map<string, HTMLButtonElement>();
  let current = "";

  function paintStatus() {
    status.replaceChildren(h("span", { class: "dot" }, "●"), ` ${state.busy ? t("Working…") : t("Ready")}`);
    status.classList.toggle("busy", state.busy);
    badge.replaceChildren(state.admin ? t("✔ Administrator") : t("Standard user ·"));
    if (!state.admin) {
      badge.append(" ", h("a", { onclick: () => void relaunchAsAdmin().catch((e) => tell(String(e))) }, t("Elevate ›")));
    }
    if (state.settings.dry_run) badge.append(h("span", { class: "dry" }, t("DRY RUN MODE")));
  }

  const factories: Record<string, () => Page> = {
    "Dashboard": () => dashboard(info, go), "Cleanup": cleanup, "Speed up": speed, "Startup": startup, "Disk": disk,
    "Debloat": debloat, "Services": services, "Repair": repair, "Restore": restore, "Updates": updates,
    "Difference": difference, "Theme": theme,
    "Settings": () => settings(info, changeLanguage, paintStatus),
  };

  // A page is created on its first visit and kept, so results survive switching tabs.
  function go(name: string) {
    if (name === current) return;
    pages.get(current)?.hidden?.();
    let page = pages.get(name);
    if (!page) {
      page = factories[name]();
      pages.set(name, page);
      content.append(page.element);
    }
    for (const [other, p] of pages) {
      p.element.hidden = other !== name;
      // Animate real tab switches only, not the first page of a build (start, language change).
      p.element.classList.toggle("enter", other === name && current !== "");
    }
    for (const [other, b] of nav) b.classList.toggle("on", other === name);
    current = name;
    page.shown?.();
  }

  async function changeLanguage(code: string) {
    if (state.busy) return tell(t("Another task is still running, please wait."));
    state.settings.language = await call("settings.set", { key: "language", value: code });
    await loadLanguage(code);
    pages.get(current)?.hidden?.();
    build(current);
  }

  const side = h("aside", {}, h("div", { class: "logo" }, "✦ mrd cleaner"),
    h("div", { class: "sub version" }, `v${info.version} · Win11Debloat ${info.win11debloat || "—"}`));
  for (const [name, glyph] of TABS) {
    const b = h("button", { type: "button", class: "nav", onclick: () => go(name) }, h("span", { class: "icon" }, glyph), t(name));
    nav.set(name, b);
    side.append(b);
  }
  side.append(h("div", { class: "foot" }, status, badge));
  onBusy.length = 0;
  onBusy.push(paintStatus);
  document.body.replaceChildren(side, content);
  paintStatus();
  go(active);
}

async function loadLanguage(code: string): Promise<void> {
  const catalog = await call<any>("i18n", { code });
  setCatalog(catalog.strings);
  document.documentElement.lang = catalog.code;
}

// Automatic speed-up at app start, as in the Python interface: only when due; a conflict turns it off.
async function startupAuto(): Promise<void> {
  const result = await run<any>("auto.startup");
  if (result?.blocked) {
    state.settings.auto_optimize = false;
    await tell(result.blocked + t("\n\nAutomatic speed-up has been turned off."));
  }
}

async function boot(): Promise<void> {
  applyTheme("Dark");
  await connect();
  info = await call("hello");
  state.admin = info.admin;
  state.settings = info.settings;
  applyTheme(state.settings.theme);
  await loadLanguage(state.settings.language);
  void getCurrentWindow().setTitle(`mrd cleaner ${info.version}${info.admin ? "  [ADMIN]" : ""}`);
  void getCurrentWindow().onCloseRequested(async (event) => {
    if (state.busy && !(await ask(`${t("Another task is still running, please wait.")}\n\n${t("Close anyway?")}`))) event.preventDefault();
  });
  build("Dashboard");
  if (state.settings.auto_optimize) void startupAuto();
}

boot().catch((error) => {
  document.body.textContent = `mrd cleaner could not start: ${(error as Error).message}`;
});
