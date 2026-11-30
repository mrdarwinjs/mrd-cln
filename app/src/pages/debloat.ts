import { call } from "../api";
import { t } from "../i18n";
import { action, ask, button, get, h, header, list, logPanel, needAdmin, note, row, run, section, state, summary, tell, type Page } from "../ui";

export function debloat(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();
  const nav = h("select", { onchange: render });
  const search = h("input", { type: "search", placeholder: t("Search apps…"), oninput: render });
  const features = new Set<string>();
  const apps = new Set<string>();
  let data: any = null;
  let loading = false;

  function refresh(text = "") {
    const n = features.size + apps.size;
    const risky = data ? data.features.filter((f: any) => features.has(f.id) && f.risky).length : 0;
    const parts = [t("{n} settings", { n: features.size })];
    if (apps.size) parts.push(t("{n} apps to remove", { n: apps.size }));
    if (risky) parts.push(t("⚠ {n} risky settings", { n: risky }));
    top.set(String(n), text || (n ? t("changes selected") : t("Nothing selected yet")),
      n ? parts.join("  ·  ") : t("Pick a preset or check items one by one in the list."), risky ? "warn" : "");
  }

  const toggle = (set: Set<string>, id: string) => (on: boolean) => {
    if (on) set.add(id);
    else set.delete(id);
    refresh();
  };

  function featureRow(f: any, label = f.label) {
    return row({
      title: label,
      sub: f.warning ? `⚠ ${f.warning}` : "",
      right: [f.applied ? t("✔ applied") : "", f.risky ? "RISKY" : "", f.reboot ? "restart" : ""].filter(Boolean).join("  ·  "),
      tone: f.risky ? "warn" : "",
      checked: features.has(f.id),
      onToggle: toggle(features, f.id),
    });
  }

  function render() {
    if (!data) return;
    const apptab = nav.value === "__apps__";
    search.hidden = !apptab;
    const children: HTMLElement[] = [];
    if (apptab) {
      const q = search.value.trim().toLowerCase();
      children.push(section(t("App bundles")));
      for (const [id, label] of [["RemoveGamingApps", "Xbox apps and Game Bar"], ["RemoveHPApps", "HP manufacturer apps"]]) {
        children.push(row({ title: t(label), checked: features.has(id), onToggle: toggle(features, id) }));
      }
      children.push(section(t("Individual apps"), t("Items marked RISKY are system components; think twice before removing them.")));
      const order: Record<string, number> = { safe: 0, optional: 1, unsafe: 2 };
      const found = data.apps
        .filter((a: any) => !q || `${a.name} ${a.id} ${a.description}`.toLowerCase().includes(q))
        .sort((a: any, b: any) => (order[a.recommendation] ?? 3) - (order[b.recommendation] ?? 3) || a.name.localeCompare(b.name));
      children.push(...found.map((a: any) => row({
        title: a.name, sub: a.description, right: a.recommendation === "unsafe" ? "RISKY" : a.recommendation,
        tone: a.recommendation === "unsafe" ? "warn" : "", checked: apps.has(a.id), onToggle: toggle(apps, a.id),
      })));
    } else {
      const cat = nav.value;
      for (const g of data.groups.filter((g: any) => g.category === cat && g.options.length)) {
        children.push(section(g.label));
        const pick = (id: string | null) => () => {
          g.options.forEach((o: any) => features.delete(o.id));
          if (id) features.add(id);
          refresh();
        };
        children.push(row({ title: t("Don't change"), radio: g.id, checked: !g.options.some((o: any) => features.has(o.id)), onToggle: pick(null) }));
        for (const o of g.options) {
          const f = data.features.find((x: any) => x.id === o.id);
          children.push(row({ title: o.label, radio: g.id, right: f?.applied ? t("✔ applied") : "", checked: features.has(o.id), onToggle: pick(o.id) }));
        }
      }
      const single = data.features.filter((f: any) => f.category === cat && !f.group);
      if (single.length) children.push(section(data.categories.find((c: any) => c.id === cat)?.label ?? ""));
      children.push(...single.map((f: any) => featureRow(f)));
    }
    rows.replaceChildren(...children);
  }

  async function load() {
    if (loading) return;
    loading = true;
    try {
      data = await call("debloat.catalog");
    } catch (error) {
      rows.replaceChildren(note(t("Couldn't load Win11Debloat: {bridge_error}", { bridge_error: (error as Error).message }), "warn"));
      loading = false;
      return;
    }
    const selected = nav.value;
    const cats = data.categories.filter((c: any) => data.features.some((f: any) => f.category === c.id));
    nav.replaceChildren(...cats.map((c: any) => h("option", { value: c.id }, c.label)), h("option", { value: "__apps__" }, t("Apps")));
    if (selected) nav.value = selected;
    loading = false;
    render();
    refresh();
  }

  function preset(ids: string[]) {
    features.clear();
    ids.forEach((id) => features.add(id));
    render();
    refresh();
  }

  function clear() {
    features.clear();
    apps.clear();
    render();
    refresh();
  }

  async function apply() {
    if (!data || (!features.size && !apps.size)) return tell(t("No changes selected."));
    if (!state.settings.dry_run) {
      if (!(await needAdmin("Win11Debloat"))) return;
      const names = [...features].map((id) => data.features.find((f: any) => f.id === id)?.label ?? id);
      let lines = names.slice(0, 18).map((n) => `  • ${n}`).join("\n") + (names.length > 18 ? `\n  … +${names.length - 18}` : "");
      if (apps.size) lines += t("\n  • {n} apps will be removed", { n: apps.size });
      let warn = "";
      const risky = data.features.filter((f: any) => features.has(f.id) && f.risky).map((f: any) => f.label);
      if (risky.length) warn += t("\n\n⚠ Settings that affect security: {items}", { items: risky.join(", ") });
      const unsafe = data.apps.filter((a: any) => apps.has(a.id) && a.recommendation === "unsafe").map((a: any) => a.name);
      if (unsafe.length) warn += t("\n\n⚠ RISKY apps will be removed: {items}", { items: unsafe.join(", ") });
      const found = (await get<any[]>("conflicts")) ?? [];
      if (found.length) warn += t("\n\n⚠ Conflicting program: {items}", { items: [...new Set(found.map((c) => c.program))].join(", ") });
      const rp = state.settings.create_restore_point
        ? t("\n\nA restore point will be created first.")
        : t("\n\n⚠ Restore point is OFF (Settings).");
      if (!(await ask(t("Win11Debloat will apply the following:\n{summary}{warn}{rp}\n\nContinue?", { summary: lines, warn, rp })))) return;
    }
    top.progress(true);
    refresh(t("applying…"));
    const result = await run<any>("debloat.apply", { features: [...features], apps: [...apps] }, { log: log.write });
    top.progress(false);
    if (!result) return refresh(t("couldn't finish applying"));
    log.write(t("[DONE] Exit code: {rc}", { rc: result.rc_text }));
    if (result.rc !== 0) return refresh(t("couldn't finish applying"));
    if (result.dry_run) return refresh(t("dry run complete"));
    clear();
    await load();
    refresh(t("changes applied"));
  }

  async function original() {
    if (await needAdmin(t("The Win11Debloat interface"))) await get("debloat.original");
  }

  top.buttons.append(
    button(t("Recommended"), () => data && preset(data.defaults), "secondary"),
    button(t("Performance"), () => data && preset(data.performance), "secondary"),
    button(t("Clear"), clear, "secondary"),
    action(t("Apply"), apply));
  refresh();
  search.hidden = true;
  return {
    element: h("div", { class: "page" },
      header("", "Win11Debloat", t("Remove unneeded apps, turn off telemetry and declutter Windows. A restore point is created first.")),
      top.element,
      h("div", { class: "toolbar" }, nav, search,
        button(t("Recommended apps"), () => {
          apps.clear();
          data?.apps.filter((a: any) => a.default && a.recommendation === "safe").forEach((a: any) => apps.add(a.id));
          render();
          refresh();
        }, "ghost"),
        button(t("Original Win11Debloat ›"), original, "ghost")),
      rows, log.element),
    shown: () => void (data || load()),
  };
}
