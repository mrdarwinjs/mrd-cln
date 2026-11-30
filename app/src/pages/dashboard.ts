import { call } from "../api";
import { size, t, when } from "../i18n";
import { button, h, header, state, type Page } from "../ui";

export function dashboard(info: any, go: (tab: string) => void): Page {
  const gauge = (title: string) => {
    const value = h("div", { class: "big" }, "—");
    const meter = h("meter", { min: 0, max: 100, high: 85, value: 0 });
    const sub = h("div", { class: "sub" });
    const element = h("div", { class: "card tilebox" }, h("div", { class: "sub" }, title), value, meter, sub);
    return {
      element,
      set(percent: number | null, text = "") {
        value.textContent = percent === null ? "—" : `${Math.round(percent)}%`;
        meter.value = percent ?? 0;
        sub.textContent = text;
      },
    };
  };
  const memory = gauge(t("Memory"));
  const cpu = gauge(t("Processor"));
  const drive = gauge(t("System drive {drive}", { drive: info.system_drive || "" }).trim());

  const tile = (title: string, tab: string) => {
    const value = h("div", { class: "mid" }, "—");
    const element = h("button", { class: "card tilebox", type: "button", onclick: () => go(tab) },
      h("div", { class: "sub" }, title), value);
    return { element, value };
  };
  const clean = tile(t("Last cleanup"), "Cleanup");
  const speed = tile(t("Speed score"), "Speed up");
  const updates = tile(t("Pending updates"), "Updates");
  const startup = tile(t("Startup apps"), "Startup");

  const uptime = h("p", { class: "sub" });
  const privileges = state.admin ? t("Administrator") : t("Standard user");

  async function refresh() {
    const data = await call("dashboard").catch(() => null);
    if (!data) return;
    const m = data.memory;
    memory.set(m ? m.percent : null, m ? `${size(m.used)} / ${size(m.total)}` : "");
    cpu.set(data.cpu);
    const d = data.drive;
    drive.set(d ? (100 * d.used) / d.total : null, d ? `${d.label}  ${size(d.used)} / ${size(d.total)}` : "");
    if (data.uptime) {
      const [days, hours, minutes] = data.uptime;
      uptime.textContent = `${t("Uptime")}: ${days} d ${hours} h ${minutes} min  ·  ${privileges}`;
    }
    const never = t("Never");
    clean.value.textContent = data.last_clean ? `${size(data.last_clean.bytes)} · ${when(data.last_clean.time)}` : never;
    speed.value.textContent = data.last_speed ? `${data.last_speed.score} / 100` : never;
    updates.value.textContent = data.last_update_check ? String(data.last_update_check.count) : never;
    startup.value.textContent = String(data.startup ?? "—");
  }

  let timer = 0;
  const element = h("div", { class: "page" },
    header("", t("Dashboard"), `Windows ${info.windows} (build ${info.build})`),
    uptime,
    h("div", { class: "grid three" }, memory.element, cpu.element, drive.element),
    h("div", { class: "grid four" }, clean.element, speed.element, updates.element, startup.element),
    h("div", { class: "buttons" },
      button(t("Clean up"), () => go("Cleanup")), button(t("Analyze PC"), () => go("Speed up"), "secondary"),
      button(t("Check for updates"), () => go("Updates"), "secondary")));
  return {
    element,
    shown() {
      refresh();
      clearInterval(timer);
      timer = window.setInterval(refresh, 2000); // only while this page is visible
    },
    hidden: () => clearInterval(timer),
  };
}
