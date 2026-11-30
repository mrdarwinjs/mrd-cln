// Repair, restore points and app updates.
import { size, t, when } from "../i18n";
import { call } from "../api";
import { action, ask, button, get, h, header, list, logPanel, needAdmin, note, row, run, section, state, summary, tell, type Page } from "../ui";

export function repair(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();

  async function start(tool: string, title: string) {
    if (!(await needAdmin(t("Repair")))) return;
    if (!state.settings.dry_run && !(await ask(`${title}\n\n${t("Continue?")}`))) return;
    top.progress(true);
    top.set("⟳", t("Running: {title}", { title }), t("This can take a while; don't close the window."));
    const result = await run<any>("repair.run", { tool }, { log: log.write });
    top.progress(false);
    if (!result) return top.set("✖", t("{title} failed", { title }), "", "warn");
    log.write(t("[DONE] Exit code: {rc}", { rc: result.rc_text }));
    if (result.rc === 0) top.set("✔", t("{title} complete", { title }), t("✔ No problems found, or they were repaired; see the log for details."), "good");
    else top.set("✖", t("{title} failed", { title }), t("✖ Exit code {code}. See the log below for details.", { code: result.rc_text }), "warn");
  }

  const tool = (key: string, title: string, sub: string, duration: string) =>
    row({ title: t(title), sub: t(sub), right: `⏱ ${t(duration)}`, button: { label: t("Run"), run: () => void start(key, t(title)) } });

  top.set("✚", t("Ready to repair"), t("Recommended order: DISM repair first, then an SFC scan. These tools never delete files."));
  rows.append(section(t("Scan and repair")),
    tool("dism_fix", "DISM repair", "Repairs the Windows image using Windows Update. Recommended before SFC.", "15–30 min"),
    tool("sfc", "SFC scan", "Checks protected system files and replaces corrupted ones with the originals.", "10–20 min"),
    tool("dism_scan", "DISM health scan", "Only checks whether the Windows image is corrupted.", "5–10 min"),
    section(t("Restore")),
    row({ title: t("System Restore"), sub: t("Go back to an earlier restore point (opens the Windows wizard)."),
      button: { label: t("Open"), run: () => void get("open", { target: "rstrui" }) } }));
  return {
    element: h("div", { class: "page" },
      header("", t("System Repair"), t("Windows' built-in repair tools. They replace corrupted system files with the originals and never delete anything.")),
      top.element, rows, log.element),
  };
}

export function restore(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();
  const name = h("input", { type: "text", maxLength: 60, placeholder: "mrd-cln manual" });

  async function refresh() {
    if (!(await needAdmin(t("Listing restore points")))) return;
    top.progress(true);
    const result = await run<any>("restore.list", {}, { log: log.write });
    top.progress(false);
    if (!result) return;
    if (result.status !== "ok") return top.set("!", result.message, "", "warn");
    const newest = result.points[0]?.time;
    if (result.points.length) top.set(String(result.points.length), t("Restore points: {n}", { n: result.points.length }), newest ? t("Newest: {date}", { date: when(newest) }) : "", "good");
    else top.set("0", t("No restore points"), t("System Protection may be turned off."), "warn");
    rows.replaceChildren(...result.points.map((p: any) => row({ title: p.description || "—", sub: p.time ? when(p.time) : "", right: t(p.type) })));
    if (!result.points.length) rows.append(note(t("No restore points found. System Protection may be turned off: click «Open System Protection», pick the system drive, press Configure and turn it on."), "warn"));
  }

  async function create() {
    if (!state.settings.dry_run) {
      if (!(await needAdmin(t("Creating a restore point")))) return;
      if (!(await ask(t("Create a restore point now?\n\nWindows may take a minute. Your files are not changed.")))) return;
    }
    top.progress(true);
    const result = await run<any>("restore.create", { name: name.value }, { log: log.write });
    top.progress(false);
    if (!result) return;
    const messages: Record<string, string> = {
      created: t("Restore point created: {name}", { name: name.value || "mrd-cln manual" }),
      recent: t("A restore point from the last {minutes} minutes already exists; Windows allows one per 24 hours by default.", { minutes: result.minutes }),
      dry_run: `[DRY RUN] ${t("Nothing new was created")}`,
    };
    log.write(messages[result.status] ?? `[ERROR] ${result.message}`);
    if (result.status === "created") await refresh();
  }

  top.set("", t("Restore"), t("Click «Refresh» to list the restore points of this PC."));
  top.buttons.append(button(t("Open System Protection"), () => void get("open", { target: "protection" }), "secondary"),
    action(t("Refresh"), refresh, "secondary"), name, action(t("Create"), create));
  return {
    element: h("div", { class: "page" },
      header("", t("Restore point"), t("Saves the current system state so you can go back if something goes wrong.")),
      top.element, rows, log.element),
  };
}

export function updates(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();
  const chosen = new Set<string>();
  let found: any[] = [];
  let generation = 0;

  const updateButton = action(t("Update selected"), apply, "secondary");
  const label = () => (updateButton.textContent = chosen.size ? t("Update selected ({v})", { v: chosen.size }) : t("Update selected"));

  function render() {
    rows.replaceChildren(...found.map((u) => row({
      title: u.name || u.id,
      sub: `${u.id}  ·  ${u.source || "winget"}` + (u.truncated ? t("  ·  ID is truncated, can't be updated from here")
        : u.size ? t("  ·  download {size}", { size: size(u.size) }) : u.size === null ? t("  ·  size unknown") : ""),
      right: u.status ?? `${u.current || "?"}  →  ${u.available}`,
      tone: u.truncated ? "muted" : u.tone ?? "",
      checked: chosen.has(u.id),
      onToggle: u.truncated || u.tone === "good" ? undefined : (on) => {
        if (on) chosen.add(u.id);
        else chosen.delete(u.id);
        label();
      },
    })));
    label();
  }

  async function sizes(mine: number) {
    for (const u of found.filter((x) => !x.truncated)) {
      const bytes = await call<number | null>("updates.size", { id: u.id }).catch(() => null);
      if (mine !== generation) return;
      u.size = bytes;
      render();
    }
  }

  async function check() {
    const mine = ++generation;
    top.progress(true);
    top.set("…", t("Checking…"), t("Querying winget sources, this may take a moment."));
    log.write(t("» Checking for updates with winget…"));
    const result = await run<any>("updates.check", {}, { log: log.write });
    top.progress(false);
    if (!result || !result.ok) return top.set("!", t("Couldn't check"), result?.message ?? "", "warn");
    found = result.updates;
    chosen.clear();
    found.filter((u) => !u.truncated).forEach((u) => chosen.add(u.id));
    if (!found.length) {
      top.set("✔", t("Everything is up to date"), "", "good");
      rows.replaceChildren(note(t("✔  All your apps are up to date."), "good"));
      return label();
    }
    top.set(String(found.length), t("updates available"), t("The version change is shown on the right."));
    render();
    void sizes(mine);
  }

  async function apply() {
    const ids = found.filter((u) => chosen.has(u.id)).map((u) => u.id);
    if (!ids.length) return tell(t("Select an app to update."));
    const picked = found.filter((u) => chosen.has(u.id));
    if (!state.settings.dry_run) {
      const names = picked.slice(0, 12).map((u) => `  • ${u.name}  (${u.current} → ${u.available})`).join("\n");
      if (!(await ask(t("{n} apps will be updated:\n{names}\n\nPrograms being updated may close. Continue?", { n: ids.length, names })))) return;
    }
    generation++; // stop the size lookups
    top.progress(true);
    const result = await run<any>("updates.apply", { ids }, {
      log: log.write,
      progress: (p) => {
        const u = found.find((x) => x.id === p.id);
        top.set(`${p.index + 1}/${p.count}`, t("Updating: {text}", { text: u?.name ?? p.id }), p.fraction === null ? "" : `${Math.round(p.fraction * 100)}%`);
        top.progress(true, p.fraction === null ? null : (p.index + p.fraction) / p.count);
      },
    });
    top.progress(false);
    if (!result) return;
    let ok = 0;
    for (const u of picked) {
      const rc = result.results[u.id];
      if (rc === 0) ok++;
      u.status = result.dry_run ? t("dry run: would be updated") : rc === 0 ? `✔ ${u.available}` : t("✖ failed ({v})", { v: result.codes[u.id] });
      u.tone = result.dry_run ? "muted" : rc === 0 ? "good" : "warn";
      if (!result.dry_run && rc === 0) chosen.delete(u.id);
    }
    if (result.dry_run) top.set(String(ids.length), t("dry run: would be updated"), "", "warn");
    else top.set(`${ok}/${ids.length}`, ok === ids.length ? t("Updates complete") : t("Some updates failed"), "", ok === ids.length ? "good" : "warn");
    render();
  }

  top.set("", t("Not checked yet"), t("Click «Check» to find apps with available updates."));
  top.buttons.append(updateButton, action(t("Check"), check));
  rows.append(note(t("Click «Check» to see whether your apps are up to date.")));
  return {
    element: h("div", { class: "page" },
      header("", t("Software Updates"), t("Check your installed apps with winget and update them in one click.")),
      top.element, rows, log.element),
  };
}
