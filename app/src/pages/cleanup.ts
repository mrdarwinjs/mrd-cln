import { call } from "../api";
import { size, t } from "../i18n";
import { action, ask, h, header, list, logPanel, row, run, setSetting, state, summary, tell, type Page } from "../ui";

export function cleanup(): Page {
  const top = summary();
  const rows = list();
  const log = logPanel();
  let targets: any[] = [];
  let scanned = false;

  const selected = () => targets.filter((x) => x.selected);

  function render() {
    rows.replaceChildren(...targets.map((x) => row({
      title: t(x.name),
      sub: t(x.description) + (x.admin ? t("  ·  requires administrator") : ""),
      right: !scanned ? t("not scanned") : x.available ? size(x.bytes) : x.reason,
      checked: x.selected,
      onToggle: (on) => {
        x.selected = on;
        setSetting("clean_targets", selected().map((s) => s.id));
        refresh();
      },
    })));
  }

  function refresh() {
    const n = selected().length;
    if (!scanned) {
      top.set("", t("Not scanned yet"), t("Click «Scan» to see how much space you can free up."));
      return;
    }
    const total = selected().reduce((sum, x) => sum + x.bytes, 0);
    top.set(size(total), total ? t("can be freed") : n ? t("Nothing to clean") : t("No areas selected"), `${n}/${targets.length}`);
  }

  function show(result: any[]) {
    targets = result.map((x) => ({ ...x, selected: targets.find((o) => o.id === x.id)?.selected ?? x.selected }));
    scanned = true;
    render();
    refresh();
  }

  async function scan() {
    top.progress(true);
    log.write(t("» Scanning…"));
    const result = await run<any[]>("clean.scan", {}, { log: log.write });
    top.progress(false);
    if (result) show(result);
  }

  async function clean() {
    const ids = selected().map((x) => x.id);
    if (!ids.length) return tell(t("Select an area to clean."));
    if (!state.settings.dry_run) {
      const bin = ids.includes("recycle_bin") ? t("The Recycle Bin will be emptied permanently. Are you sure?") + "\n\n" : "";
      const names = selected().map((x) => `• ${t(x.name)}`).join("\n");
      if (!(await ask(`${bin}${names}\n\n${t("Continue?")}`))) return;
    }
    top.progress(true);
    log.write(t("» Cleanup started…"));
    const result = await run<any>("clean.run", { ids }, { log: log.write });
    top.progress(false);
    if (!result) return;
    show(result.rows);
    top.set(size(result.bytes), result.dry_run ? t("dry run: would be freed") : t("freed"),
      t("{files} files{extra}", { files: result.files, extra: result.skipped ? t("  ·  {n} skipped (in use/recent)", { n: result.skipped }) : "" }), result.dry_run ? "warn" : "good");
  }

  top.buttons.append(action(t("Scan"), scan, "secondary"), action(t("Clean"), clean));
  refresh();
  call<any[]>("clean.targets").then((result) => {
    if (!scanned) {
      targets = result;
      render();
    }
  }).catch(() => undefined);

  return {
    element: h("div", { class: "page" },
      header("", t("System Cleanup"), t("Only safe temporary folders are cleaned. Windows, Program Files and your personal files are never touched.")),
      top.element, rows, log.element),
  };
}
