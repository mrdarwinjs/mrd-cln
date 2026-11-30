// Startup, Services, Difference and Disk: they only read; changes are made in Windows' own tools.
import { call } from "../api";
import { size, t } from "../i18n";
import { action, button, get, h, header, list, note, row, run, section, summary, type Page } from "../ui";

const open = (target: string) => () => void get("open", { target });

const LOCATIONS: Record<string, string> = {
  hkcu_run: "Run key (current user)", hklm_run: "Run key (all users)", hklm_run32: "Run key (all users, 32-bit)",
  folder_user: "Startup folder (current user)", folder_common: "Startup folder (all users)",
};

export function startup(): Page {
  const top = summary();
  const rows = list();
  async function scan() {
    top.progress(true);
    const items = await run<any[]>("startup.list");
    top.progress(false);
    if (!items) return;
    const off = items.filter((i) => !i.enabled).length;
    top.set(String(items.length), t("{n} apps start with Windows", { n: items.length }),
      off ? t("{m} of them are turned off.", { m: off }) : t("None of them is turned off."));
    rows.replaceChildren(note(t("To turn an app on or off: open Task Manager and go to «Startup apps».")),
      ...items.map((i) => row({
        title: i.name, icon: i.icon,
        sub: `${i.publisher ? `${i.publisher}  ·  ` : ""}${t(LOCATIONS[i.location] ?? i.location)}`,
        right: i.enabled ? t("On") : t("Off"), tone: i.enabled ? "" : "muted",
      })));
  }
  top.set("", t("Not scanned yet"), t("Click «Scan» to list the apps that start with Windows."));
  top.buttons.append(button(t("Open Task Manager"), open("taskmgr"), "secondary"), action(t("Scan"), scan));
  return {
    element: h("div", { class: "page" },
      header("", t("Startup apps"), t("Click «Scan» to see what starts with Windows.")), top.element, rows),
  };
}

const START: Record<string, string> = {
  auto: "Automatic", auto_delayed: "Automatic (delayed)", demand: "Manual", disabled: "Disabled", boot: "Boot", system: "System",
};

export function services(): Page {
  const top = summary();
  const rows = list();
  let all: any[] = [];
  const everything = h("input", { type: "checkbox", onchange: render });
  const search = h("input", { type: "search", placeholder: t("Search…"), oninput: render });

  const label = (s: any) =>
    t(START[s.start] ?? "Manual") + (s.state === "RUNNING" ? `  ·  ${t("running")}` : s.state === "STOPPED" ? `  ·  ${t("stopped")}` : "");

  function render() {
    if (!all.length) return;
    const q = search.value.trim().toLowerCase();
    const match = (s: any) => !q || s.display.toLowerCase().includes(q) || s.name.toLowerCase().includes(q);
    const known = all.filter((s) => s.known && match(s));
    const others = all.filter((s) => !s.known && match(s) && (everything.checked || q || s.third_party));
    const children: HTMLElement[] = [];
    if (known.length) {
      children.push(section(t("Well-known services you may not need")));
      children.push(...known.map((s) => row({ title: s.display, sub: `${t(s.explain)}  ·  ${s.name}  ·  ${label(s)}` })));
    }
    if (others.length) {
      children.push(section(everything.checked || q ? t("Windows services ({n})", { n: others.length }) : t("Added by other software ({n})", { n: others.length })));
      children.push(...others.map((s) => row({ title: s.display, sub: [label(s), s.name, s.description].filter(Boolean).join("  ·  "), tone: "muted clip" })));
    }
    rows.replaceChildren(...children);
  }

  async function scan() {
    top.progress(true);
    const result = await run<any[]>("services.list");
    top.progress(false);
    if (!result) return;
    all = result;
    top.set(String(all.length), t("{n} services in total", { n: all.length }),
      t("{k} added by other software  ·  {r} running", { k: all.filter((s) => s.third_party).length, r: all.filter((s) => s.state === "RUNNING").length }));
    render();
  }

  top.set("", t("Not scanned yet"), t("Click «Scan» to list the services."));
  top.buttons.append(button(t("Open Services console"), open("services"), "secondary"), action(t("Scan"), scan));
  return {
    element: h("div", { class: "page" },
      header("", t("Services"), t("Read-only information. To change a service, open the Services console.")),
      top.element,
      h("div", { class: "toolbar" }, search, h("label", { class: "check" }, everything, t("Show Windows' own services too"))),
      rows),
  };
}

export function difference(): Page {
  const top = summary();
  const rows = list();
  async function scan() {
    top.progress(true);
    top.set("", t("Scanning…"), t("Reading folders, PATH, context menus and installed programs. This takes a few seconds."));
    const groups = await run<any[]>("difference.scan");
    top.progress(false);
    if (!groups) return top.set("!", t("Scan failed"), "", "warn");
    const total = groups.reduce((sum, g) => sum + g.entries.length, 0);
    top.set(String(total), total ? t("{total} additions found", { total }) : t("Matches a clean install"),
      groups.map((g) => `${t(g.title)}: ${g.entries.length}`).join("  ·  "), total ? "" : "good");
    const children: HTMLElement[] = [];
    for (const g of groups) {
      children.push(section(`${t(g.title)} (${g.entries.length})`));
      if (!g.entries.length) children.push(note(t("Nothing extra found.")));
      const icons = g.entries.some((e: any) => e.icon);
      children.push(...g.entries.map((e: any) => row({ title: e.name, sub: e.detail, icon: icons ? e.icon : undefined })));
    }
    rows.replaceChildren(...children);
  }
  top.set("", t("Not scanned yet"), t("Click «Scan» to compare this PC with a stock Windows 11 install."));
  top.buttons.append(action(t("Scan"), scan));
  rows.append(note(t("Click «Scan» to see what was added.")));
  return {
    element: h("div", { class: "page" },
      header("", t("Difference"), t("What has been added to this PC compared with a clean Windows 11 install. Read-only: nothing is changed or removed here.")),
      top.element, rows),
  };
}

export function disk(): Page {
  const top = summary();
  const rows = list();
  const drives = h("select", {});
  let root = "";
  let current = "";
  let generation = 0;

  async function scan(path: string) {
    const mine = ++generation; // a newer scan replaces the running one
    current = path;
    top.progress(true);
    top.set("", t("Scanning {path}…", { path }));
    const result = await call<any>("disk.scan", { path }, {
      progress: (p) => mine === generation && top.set(size(p.bytes), t("Scanning {path}…", { path }), t("{n} files", { n: p.files })),
    }).catch((error: Error) => error);
    if (mine !== generation) return;
    top.progress(false);
    if (result instanceof Error) return top.set("!", result.message, "", "warn");
    if (result.cancelled) return top.set("", t("Scan cancelled"), t("Click «Scan» to try again."));
    top.set(size(result.total), t("{size} in {path}", { size: size(result.total), path }),
      t("{n} files", { n: result.files.toLocaleString() }) + (result.errors ? `  ·  ${t("{n} items could not be read", { n: result.errors })}` : ""));
    const share = (bytes: number) => {
      const f = bytes / (result.total || 1);
      return h("meter", { min: 0, max: 1, value: f });
    };
    const children: HTMLElement[] = [];
    if (result.dirs.length) children.push(section(t("Folders ({n})", { n: result.dirs.length })));
    for (const c of result.dirs) {
      const element = row({ title: c.name, sub: t("{n} files", { n: c.files.toLocaleString() }), right: size(c.size),
        button: { label: t("Open"), run: () => void scan(c.path) } });
      const openButton = element.querySelector("button")!; // browsing stays possible during other tasks
      openButton.removeAttribute("data-action");
      openButton.disabled = false;
      element.querySelector(".grow")!.append(share(c.size));
      children.push(element);
    }
    if (result.loose_files) children.push(row({ title: t("Files directly in this folder"), sub: t("{n} files", { n: result.loose_files }), right: size(result.loose_size), tone: "muted" }));
    if (result.top_files.length) {
      children.push(section(t("Largest files ({n})", { n: result.top_files.length })));
      children.push(...result.top_files.map((f: any) => row({ title: f.path.split("\\").pop(), sub: f.path, right: size(f.size) })));
    }
    if (!children.length) children.push(note(result.errors ? t("No access to this folder.") : t("This folder is empty.")));
    rows.replaceChildren(...children);
  }

  function up() {
    if (!current || current.toLowerCase() === root.toLowerCase()) return;
    const parent = current.replace(/\\+$/, "").split("\\").slice(0, -1).join("\\");
    void scan(parent.length <= 2 ? `${parent}\\` : parent);
  }

  top.set("", t("Not scanned yet"), t("Pick a drive and click «Scan» to see where the space goes."));
  top.buttons.append(drives,
    button(t("Up"), up, "secondary"),
    button(t("Open in Explorer"), () => current && void get("disk.open", { path: current }), "secondary"),
    button(t("Cancel"), () => void get("disk.cancel"), "secondary"),
    button(t("Scan"), () => { root = drives.value; void scan(root); }));
  call<any[]>("disk.drives").then((found) => {
    drives.replaceChildren(...found.map((d) => h("option", { value: d.root }, d.total ? `${d.root}  ${size(d.free)} / ${size(d.total)}` : d.root)));
  }).catch(() => undefined);

  return {
    element: h("div", { class: "page" },
      header("", t("Disk"), t("Pick a drive and click «Scan» to see where the space goes.")), top.element, rows),
  };
}
