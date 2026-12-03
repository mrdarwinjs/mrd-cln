import { call } from "../api";
import { size, t, when } from "../i18n";
import { button, h, header, meterBar, state, type Page } from "../ui";

const REFRESH_MS = 2000;
const HISTORY = 30; // samples kept for the sparklines (one minute at REFRESH_MS)
const SVG = "http://www.w3.org/2000/svg";
const DAY = 24 * 60 * 60;

/** A tiny line chart of the last HISTORY values (0..100). Purely decorative: the number above it is the data. */
function sparkline() {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "spark");
  svg.setAttribute("viewBox", `0 0 ${HISTORY - 1} 100`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  const area = document.createElementNS(SVG, "polygon");
  const line = document.createElementNS(SVG, "polyline");
  svg.append(area, line);
  const values: number[] = [];
  return {
    element: svg,
    push(value: number | null) {
      if (value === null) return;
      values.push(Math.min(Math.max(value, 0), 100));
      if (values.length > HISTORY) values.shift();
      const offset = HISTORY - values.length; // new values enter from the right
      const points = values.map((v, i) => `${i + offset},${100 - v}`).join(" ");
      line.setAttribute("points", points);
      area.setAttribute("points", values.length ? `${offset},100 ${points} ${HISTORY - 1},100` : "");
    },
  };
}

export function dashboard(info: any, go: (tab: string) => void): Page {
  const gauge = (title: string, warnAt: number, history = false) => {
    const value = h("div", { class: "big" }, "—");
    const meter = meterBar("gauge");
    meter.element.setAttribute("aria-label", title);
    meter.set(0);
    const spark = history ? sparkline() : null;
    const sub = h("div", { class: "sub" });
    const top = h("div", { class: "gaugetop" }, value);
    if (spark) top.append(spark.element);
    const element = h("div", { class: "card tilebox" }, h("div", { class: "sub" }, title), top, meter.element, sub);
    return {
      element,
      set(percent: number | null, text = "") {
        const high = (percent ?? 0) > warnAt;
        value.textContent = percent === null ? "—" : `${Math.round(percent)}%`;
        value.classList.toggle("warn", high);
        meter.set((percent ?? 0) / 100);
        meter.element.classList.toggle("high", high);
        spark?.push(percent);
        spark?.element.classList.toggle("high", high);
        sub.textContent = text;
      },
    };
  };
  const memory = gauge(t("Memory"), 85, true);
  const cpu = gauge(t("Processor"), 85, true);
  const drive = gauge(t("System drive {drive}", { drive: info.system_drive || "" }).trim(), 90);

  const tile = (title: string, tab: string) => {
    const value = h("div", { class: "mid" }, "—");
    const element = h("button", { class: "card tilebox tile", type: "button", onclick: () => go(tab) },
      h("div", { class: "sub" }, title), value);
    return {
      element,
      /** tone: "good", "warn" or "" (neutral); shown as the tile's accent stripe and value color. */
      set(text: string, tone = "") {
        value.textContent = text;
        for (const name of ["good", "warn"]) element.classList.toggle(name, tone === name);
      },
    };
  };
  const clean = tile(t("Last cleanup"), "Cleanup");
  const speed = tile(t("Speed score"), "Speed up");
  const updates = tile(t("Pending updates"), "Updates");
  const startup = tile(t("Startup apps"), "Startup");

  const uptime = h("p", { class: "sub" });
  const privileges = state.admin ? t("Administrator") : t("Standard user");

  let loading = false;
  async function refresh() {
    if (loading || document.hidden) return; // no piling up calls, nothing to draw while minimized
    loading = true;
    const data = await call("dashboard").catch(() => null);
    loading = false;
    if (!data) return;
    const m = data.memory;
    memory.set(m ? m.percent : null, m ? `${size(m.used)} / ${size(m.total)}` : "");
    cpu.set(data.cpu ?? null);
    const d = data.drive;
    drive.set(d && d.total ? (100 * d.used) / d.total : null,
      d ? `${d.label}  ${t("{used} used of {total}  ·  {free} free",
        { used: size(d.used), total: size(d.total), free: size(d.total - d.used) })}` : "");
    if (data.uptime) {
      const [days, hours, minutes] = data.uptime;
      uptime.textContent = `${t("Uptime")}: ${days} d ${hours} h ${minutes} min  ·  ${privileges}`;
    }

    const never = t("Never");
    const now = Date.now() / 1000;
    const last = data.last_clean;
    clean.set(last ? `${size(last.bytes)} · ${when(last.time)}` : never,
      !last ? "" : now - last.time > 30 * DAY ? "warn" : "good");
    const score = data.last_speed?.score;
    speed.set(score === undefined ? never : `${score} / 100`,
      score === undefined ? "" : score < 60 ? "warn" : score >= 80 ? "good" : "");
    const pending = data.last_update_check?.count;
    updates.set(pending === undefined ? never : String(pending),
      pending === undefined ? "" : pending > 0 ? "warn" : "good");
    const apps = data.startup;
    startup.set(apps === null || apps === undefined ? "—" : String(apps), typeof apps === "number" && apps > 10 ? "warn" : "");
  }

  let timer = 0;
  const element = h("div", { class: "page" },
    header("", t("Dashboard"), `Windows ${info.windows} (build ${info.build})`),
    uptime,
    h("div", { class: "grid three" }, memory.element, cpu.element, drive.element),
    h("div", { class: "grid four" }, clean.element, speed.element, updates.element, startup.element),
    h("div", { class: "buttons" },
      button(t("Clean up"), () => go("Cleanup")), button(t("Analyze PC"), () => go("Speed up"), "secondary"),
      button(t("Check for updates"), () => go("Updates"), "secondary")));
  const onVisibility = () => { if (!document.hidden) refresh(); };
  return {
    element,
    shown() {
      refresh();
      clearInterval(timer);
      timer = window.setInterval(refresh, REFRESH_MS); // only while this page is visible
      document.addEventListener("visibilitychange", onVisibility);
    },
    hidden() {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    },
  };
}
