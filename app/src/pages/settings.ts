// Theme and Settings.
import { relaunchAsAdmin } from "../api";
import { t } from "../i18n";
import { applyTheme, THEMES } from "../themes";
import { ask, get, h, header, list, logPanel, needAdmin, row, run, section, setSetting, state, tell, type Page } from "../ui";

export function theme(): Page {
  const cards = h("div", { class: "grid four" });
  function render() {
    cards.replaceChildren(...Object.entries(THEMES).map(([name, c]) =>
      h("button", {
        type: "button",
        class: `card themecard${state.settings.theme === name ? " on" : ""}`,
        onclick: async () => {
          applyTheme(name);
          await setSetting("theme", name);
          render();
        },
      },
        h("span", { class: "swatch", style: `background:${c.bg};border-color:${c.border}` },
          h("i", { style: `background:${c.card}` }), h("i", { style: `background:${c.accent}` })),
        h("strong", {}, name),
        h("span", { class: "sub" }, state.settings.theme === name ? t("✓ Selected") : ""))));
  }
  render();
  return {
    element: h("div", { class: "page" }, header("", t("Appearance"), t("Click a theme; it's applied and saved right away.")), cards),
  };
}

const INTERVALS: [string, number][] = [["Every 6 hours", 6], ["Every 12 hours", 12], ["Once a day", 24], ["Every 3 days", 72], ["Once a week", 168]];
const AGES: [string, number][] = [["Older than 1 hour", 1], ["Older than 6 hours", 6], ["Older than 24 hours", 24], ["Older than 3 days", 72], ["Older than 1 week", 168]];

export function settings(info: any, changeLanguage: (code: string) => void, statusChanged: () => void): Page {
  const rows = list();
  const log = logPanel();
  let task = false;

  const language = h("select", { onchange: () => changeLanguage(language.value) },
    ...info.languages.map((l: any) => h("option", { value: l.code }, l.name)));
  language.value = state.settings.language;

  const toggle = (key: string, title: string, sub: string) => row({
    title: t(title), sub: t(sub), checked: Boolean(state.settings[key]),
    onToggle: async (on) => {
      await setSetting(key, on);
      statusChanged();
    },
  });

  const choice = (key: string, title: string, sub: string, options: [string, number][]) => {
    const select = h("select", { onchange: () => void setSetting(key, Number(select.value)) },
      ...options.map(([label, value]) => h("option", { value: String(value) }, t(label))));
    select.value = String(state.settings[key]);
    const element = row({ title: t(title), sub: t(sub), tone: "choice" });
    element.append(select);
    return element;
  };

  async function auto(on: boolean) {
    const result = await get<any>("auto.set", { enabled: on });
    if (result) {
      state.settings.auto_optimize = result.enabled;
      if (result.blocked) await tell(result.blocked);
    }
    render();
  }

  async function signIn(on: boolean) {
    if (await needAdmin(t("Task Scheduler"))) {
      const result = await run<boolean>("task.set", { enabled: on }, { log: log.write });
      if (result !== undefined) task = result;
    }
    render();
  }

  async function checkConflicts() {
    const found = await run<any[]>("conflicts", {}, { log: log.write });
    if (!found) return;
    if (!found.length) log.write(t("No conflicting programs. ✓"));
    found.forEach((c) => log.write(`  • ${c.program} (${c.how}: ${c.detail})`));
  }

  async function autoNow() {
    if (!state.settings.dry_run && !(await ask(t("Safe improvements will now be applied automatically. Continue?")))) return;
    const result = await run<any>("auto.now", {}, { log: log.write });
    if (!result) return;
    if (result.blocked) return tell(result.blocked);
    log.write(t("[AUTO] {reason} Applied: {applied}", { reason: result.reason, applied: result.applied.join(", ") || t("none") }));
  }

  function render() {
    rows.replaceChildren(
      section(t("Automatic speed-up"), t("Automatic mode can't be turned on if another optimization program is present.")),
      row({ title: t("Automatic PC speed-up"), sub: t("Applies safe improvements when the app starts. Not allowed if another optimization program is installed or running."),
        checked: Boolean(state.settings.auto_optimize), onToggle: (on) => void auto(on) }),
      choice("auto_interval_hours", "How often to run", "Automatic improvements run at most this often.", INTERVALS),
      toggle("auto_include_debloat", "Include Win11Debloat performance settings", "Turns off background load such as telemetry, Bing, suggestions and game recording (reversible)."),
      row({ title: t("Run in the background at sign-in"), sub: t("Adds a task to Task Scheduler (requires administrator)."), checked: task, onToggle: (on) => void signIn(on) }),
      section(t("Cleanup")),
      choice("min_file_age_hours", "Keep recent files", "Temporary files newer than this aren't deleted; files of open programs are kept.", AGES),
      section(t("Safety")),
      toggle("create_restore_point", "Create a restore point before changes", "Recommended. If it can't be created, system settings are left unchanged."),
      toggle("dry_run", "Dry run mode", "No files are deleted and no settings change; it only shows what would be done."),
      section(t("Tools")),
      row({ title: t("Check for conflicting programs"), sub: t("Looks for programs like CCleaner, Razer Cortex and Advanced SystemCare."), button: { label: t("Check"), run: () => void checkConflicts() } }),
      row({ title: t("Apply safe improvements now"), sub: t("Runs what automatic mode does, once, right now."), button: { label: t("Run"), run: () => void autoNow() } }),
      section(t("App")),
      state.admin
        ? row({ title: t("✔  Running as administrator; all features are available."), tone: "good" })
        : row({ title: t("Restart as administrator"), sub: t("Currently running as a standard user. Debloat, repair and the sign-in task need administrator rights."),
            button: { label: t("Elevate"), run: () => void relaunchAsAdmin().catch((e) => tell(String(e))) } }),
      row({ title: t("Settings and log folder"), sub: info.data_dir, button: { label: t("Open folder"), run: () => void get("open", { target: "data" }) } }),
      row({ title: `mrd cleaner v${info.version}  ·  Win11Debloat ${info.win11debloat}  ·  GPL-3.0`, tone: "muted" }));
  }
  render();

  return {
    element: h("div", { class: "page" },
      header("", t("Settings"), t("Automatic speed-up, safety and app preferences. Changes are saved right away.")),
      h("div", { class: "card summary" }, h("div", { class: "icon tile" }, ""),
        h("div", { class: "grow" }, h("h2", {}, t("Language")), h("p", { class: "sub" }, t("The interface language changes right away."))), language),
      rows, log.element),
    shown: async () => {
      const exists = await get<boolean>("task.get");
      if (exists !== undefined && exists !== task) {
        task = exists;
        render();
      }
    },
  };
}
