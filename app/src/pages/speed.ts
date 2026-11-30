import { size, t } from "../i18n";
import { action, ask, get, h, header, list, logPanel, needAdmin, note, row, run, section, state, summary, tell, type Page } from "../ui";

const IMPACT: Record<string, string> = { High: "High impact", Medium: "Medium impact", Low: "Low impact" };

export function speed(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();
  let suggestions: any[] = [];

  const opens = (s: any) => String(s.action ?? "").startsWith("open");

  function render() {
    const children: HTMLElement[] = [];
    for (const [level, title] of Object.entries(IMPACT)) {
      const group = suggestions.filter((s) => s.impact === level);
      if (!group.length) continue;
      children.push(section(`${t(title)}  ·  ${group.length}`));
      for (const s of group) {
        children.push(row({
          title: s.title,
          sub: s.detail + (s.auto_safe ? t("  ·  can be applied automatically") : ""),
          right: s.done ?? (s.auto_safe ? t("safe") : ""),
          tone: s.done ? "good" : level === "High" ? "warn" : "",
          button: s.action && !s.done ? { label: opens(s) ? t("Open") : t("Apply"), run: () => apply([s]) } : undefined,
        }));
      }
    }
    if (!children.length) children.push(note(t("✓ Your system is in good shape, nothing to suggest."), "good"));
    rows.replaceChildren(...children);
  }

  async function analyze() {
    top.progress(true);
    top.set("", t("Analyzing…"), t("Checking RAM, disk, startup apps and power plan."));
    log.write(t("» Analyzing the system (read-only)…"));
    const result = await run<any>("speed.analyze", {}, { log: log.write });
    top.progress(false);
    if (!result) return top.set("", t("Analysis failed"));
    suggestions = result.suggestions;
    const score = result.score;
    top.set(String(score), score >= 80 ? t("System is in good shape") : score >= 50 ? t("Improvements recommended") : t("Maintenance needed"),
      `RAM ${Math.round(result.ram)}%  ·  ${t("Free disk")} ${Math.round(result.disk_free)}%  ·  ${t("Junk files")} ${size(result.junk)}  ·  ${t("Startup apps")} ${result.startup}`,
      score >= 80 ? "good" : score < 50 ? "warn" : "");
    log.write(t("Analysis complete."));
    render();
    const found = (await get<any[]>("conflicts")) ?? [];
    if (found.length) {
      rows.prepend(note(t("⚠ Conflicting optimization program: {programs}. You can still apply suggestions one by one; automatic speed-up is blocked.",
        { programs: [...new Set(found.map((c) => c.program))].join(", ") }), "warn"));
    }
  }

  async function apply(chosen: any[]) {
    const changing = chosen.filter((s) => s.action && !opens(s));
    if (changing.length && !state.settings.dry_run) {
      if (changing.some((s) => ["debloat", "power_balanced", "power_high"].includes(s.action)) &&
          !(await needAdmin(t("This improvement")))) return;
      const found = (await get<any[]>("conflicts")) ?? [];
      const warn = found.length
        ? t("\n\n⚠ WARNING: {programs} is installed/running and may change the same settings.", { programs: [...new Set(found.map((c) => c.program))].join(", ") })
        : "";
      const lines = changing.map((s) => `  • ${s.title}`).join("\n");
      const rp = state.settings.create_restore_point && changing.some((s) => s.action === "debloat")
        ? t("\n\nA system restore point will be created first.") : "";
      if (!(await ask(t("The following will be applied:\n{lines}{rp}{warn}\n\nContinue?", { lines, rp, warn })))) return;
    }
    top.progress(true);
    const result = await run<any>("speed.apply", { indices: chosen.map((s) => s.index) }, { log: log.write });
    top.progress(false);
    if (!result) return;
    for (const s of changing) {
      if (!result.results[s.index]) log.write(`✖ ${s.title}`);
      else if (!result.dry_run) s.done = t("✔ applied");
    }
    render();
  }

  async function applySafe() {
    const safe = suggestions.filter((s) => s.auto_safe && !s.done);
    if (!safe.length) return tell(t("Run «Analyze» first; there are no automatically applicable suggestions."));
    await apply(safe);
  }

  top.set("", t("Not analyzed yet"), t("«Analyze» inspects your system read-only; nothing is changed."));
  top.buttons.append(action(t("Apply safe suggestions"), applySafe, "secondary"), action(t("Analyze"), analyze));
  rows.append(note(t("Click «Analyze» to see suggestions.")));
  return {
    element: h("div", { class: "page" },
      header("", t("PC Speed-up"), t("Analyzes your system read-only and gives you tailored suggestions.")),
      top.element, rows, log.element),
  };
}
