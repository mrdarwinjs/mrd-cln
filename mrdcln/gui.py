"""mrd cleaner grafik arayuzu (customtkinter + cam efekti).

Tasarim notlari:
- Uzun listeler `widgets.CanvasList` ile TEK tuvale cizilir; kaydirirken
  yazilar kaymaz/ust uste binmez.
- Sayfalar kaydirma gerektirmeyecek sekilde yerlestirilir; esnek alanlar
  (liste, log) kalan yuksekligi doldurur.
- Windows 11'de pencere arka plani DWM acrylic (cam) ile cizilir; tum
  yazilar opak cam kartlarin ustunde durur, boylece okunur kalir.
"""
from __future__ import annotations

import queue
import threading
import tkinter.font as tkfont
from tkinter import messagebox
from typing import Callable, Optional

import customtkinter as ctk

from . import APP_NAME, VERSION, cleaner, conflicts, debloat, glass, maintenance, optimizer, paths, system
from .settings import Settings
from .widgets import CanvasList, Item

# ----------------------------------------------------------------- yazi tipi
_FONT_CHOICES = {
    "display": ("Segoe UI Variable Display", "Segoe UI"),
    "text": ("Segoe UI Variable Text", "Segoe UI"),
    "icon": ("Segoe Fluent Icons", "Segoe MDL2 Assets"),
    "mono": ("Cascadia Mono", "Consolas"),
}
FONT_DISPLAY = FONT_TEXT = FONT_ICON = FONT_MONO = "Segoe UI"

# -------------------------------------------------------------------- temalar
# glass=True: Windows 11'de cam arka plan kullanilabilir (koyu temalar).
THEMES = {
    "Karanlık": {"bg": "#0b0e14", "side": "#11151d", "card": "#161b24", "card2": "#1e2430", "text": "#e6edf3",
                 "subtext": "#9aa7b4", "border": "#2b3340", "accent": "#7c5cff", "accent_hover": "#9478ff",
                 "accent_text": "#b9a8ff", "warn": "#f0b429", "good": "#3fb950", "box": "#4a5464",
                 "hover": "#1f2632", "mode": "dark", "glass": True},
    "Aydınlık": {"bg": "#eef1f6", "side": "#ffffff", "card": "#ffffff", "card2": "#f3f5f9", "text": "#1f2328",
                 "subtext": "#57606a", "border": "#d6dbe3", "accent": "#0969da", "accent_hover": "#218bff",
                 "accent_text": "#0969da", "warn": "#9a6700", "good": "#1a7f37", "box": "#8c959f",
                 "hover": "#eef3fb", "mode": "light", "glass": False},
    "Mor": {"bg": "#0e0a14", "side": "#160f1f", "card": "#1b1326", "card2": "#251a33", "text": "#efe7fa",
            "subtext": "#b3a3c7", "border": "#3a2a50", "accent": "#a855f7", "accent_hover": "#c084fc",
            "accent_text": "#d8b4fe", "warn": "#f5c451", "good": "#4ade80", "box": "#5b4a73",
            "hover": "#24193a", "mode": "dark", "glass": True},
    "Cyber": {"bg": "#050806", "side": "#0a100c", "card": "#0d1510", "card2": "#132019", "text": "#c8ffd6",
              "subtext": "#7fc796", "border": "#1d3a26", "accent": "#00c853", "accent_hover": "#2ee67a",
              "accent_text": "#4dff88", "warn": "#ffd54f", "good": "#4dff88", "box": "#2f5a3d",
              "hover": "#122019", "mode": "dark", "glass": True},
    "Okyanus": {"bg": "#060b14", "side": "#0b1322", "card": "#0f192b", "card2": "#15223a", "text": "#dbe9ff",
                "subtext": "#8fb0d9", "border": "#1f3557", "accent": "#2f81f7", "accent_hover": "#58a6ff",
                "accent_text": "#79b8ff", "warn": "#e3b341", "good": "#56d364", "box": "#3b5478",
                "hover": "#14233b", "mode": "dark", "glass": True},
}

# (ad, Segoe Fluent Icons glifi)
TABS = [("Temizlik", ""), ("Hızlandır", ""), ("Debloat", ""), ("Onarım", ""),
        ("Güncellemeler", ""), ("Tema", ""), ("Ayarlar", "")]
TAB_NAMES = [t for t, _ in TABS]
KEEP = "keep"
REC_LABEL = {"safe": "güvenli", "optional": "isteğe bağlı", "unsafe": "RİSKLİ"}


def _resolve_fonts() -> None:
    global FONT_DISPLAY, FONT_TEXT, FONT_ICON, FONT_MONO
    try:
        fams = set(tkfont.families())
    except Exception:
        fams = set()
    pick = {k: next((f for f in v if f in fams), v[-1]) for k, v in _FONT_CHOICES.items()}
    FONT_DISPLAY, FONT_TEXT, FONT_ICON, FONT_MONO = pick["display"], pick["text"], pick["icon"], pick["mono"]


class App(ctk.CTk):
    def __init__(self, dry_run: bool = False):
        super().__init__()
        _resolve_fonts()
        self.settings = Settings()
        if dry_run:
            self.settings.data["dry_run"] = True
        self.theme_name = self.settings["theme"] if self.settings["theme"] in THEMES else "Karanlık"
        self.active_tab = TAB_NAMES[0]
        self.busy = False
        self.glass_on = False
        self.themed: list[tuple[object, str]] = []
        self.lists: list[CanvasList] = []
        self.nav: dict[str, tuple] = {}
        self.frames: dict[str, ctk.CTkFrame] = {}
        self._ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.fonts = {
            "head": tkfont.Font(family=FONT_DISPLAY, size=11, weight="bold"),
            "body": tkfont.Font(family=FONT_TEXT, size=11),
            "body_b": tkfont.Font(family=FONT_TEXT, size=11, weight="bold"),
            "small": tkfont.Font(family=FONT_TEXT, size=10),
            "small_b": tkfont.Font(family=FONT_TEXT, size=10, weight="bold"),
            "button": tkfont.Font(family=FONT_TEXT, size=10, weight="bold"),
        }
        self.bridge: Optional[debloat.Win11Debloat] = None
        self.bridge_error = ""
        try:
            self.bridge = debloat.Win11Debloat()
        except Exception as exc:  # vendor klasoru eksik/bozuk
            self.bridge_error = str(exc)

        self.title(f"{APP_NAME} {VERSION}" + ("  [YÖNETİCİ]" if system.is_admin() else ""))
        self.geometry("1180x820")
        self.minsize(1020, 700)
        try:
            if paths.ICON_PATH.exists():
                self.iconbitmap(str(paths.ICON_PATH))
        except Exception:
            pass
        self._build_shell()
        self.apply_theme(self.theme_name)
        self.switch_tab(TAB_NAMES[0])
        self.after(50, self._drain_ui_queue)
        if self.settings["auto_optimize"]:
            self.after(2000, self._startup_auto)

    # ================================================================ yardimci
    @property
    def pal(self) -> dict:
        return THEMES[self.theme_name]

    def reg(self, widget, role: str):
        self.themed.append((widget, role))
        return widget

    def ui(self, fn: Callable, *args) -> None:
        """Is parcacigindan arayuz guncellemesi (Tkinter thread-safe degil)."""
        self._ui_queue.put(lambda: fn(*args))

    def _drain_ui_queue(self) -> None:
        try:
            while True:
                job = self._ui_queue.get_nowait()
                try:
                    job()
                except Exception as exc:
                    print(f"[UI] {exc}")
        except queue.Empty:
            pass
        try:
            self.after(50, self._drain_ui_queue)
        except Exception:
            pass

    def card(self, parent, **kw) -> ctk.CTkFrame:
        return self.reg(ctk.CTkFrame(parent, corner_radius=14, border_width=1, **kw), "card")

    def label(self, parent, text, role="text", size=13, weight="normal", family=None, **kw) -> ctk.CTkLabel:
        lb = ctk.CTkLabel(parent, text=text, font=(family or FONT_TEXT, size, weight), justify="left", anchor="w", **kw)
        return self.reg(lb, role)

    def button(self, parent, text, command, kind="primary", **kw) -> ctk.CTkButton:
        b = ctk.CTkButton(parent, text=text, command=command, height=kw.pop("height", 38), corner_radius=10,
                          font=(FONT_TEXT, 13, "bold"), **kw)
        return self.reg(b, kind)

    def make_list(self, parent, on_change=None) -> CanvasList:
        lst = CanvasList(parent, palette=lambda: self.pal, fonts=self.fonts, on_change=on_change)
        self.reg(lst, "card")
        self.reg(lst.scroll, "scroll")
        self.lists.append(lst)
        return lst

    def make_log(self, parent, height=140):
        c = self.card(parent)
        box = ctk.CTkTextbox(c, height=height, corner_radius=10, font=(FONT_MONO, 12), border_width=0,
                             state="disabled", wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=8)
        self.reg(box, "log")

        def write(msg: str) -> None:
            if msg is None:
                return

            def _do():
                box.configure(state="normal")
                box.insert("end", f"{msg}\n")
                box.see("end")
                box.configure(state="disabled")
            self.ui(_do)
        return c, box, write

    def page_header(self, page, title: str, subtitle: str, row: int = 0):
        c = self.card(page)
        c.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.label(c, title, size=26, weight="bold", family=FONT_DISPLAY).pack(anchor="w", padx=20, pady=(14, 0))
        self.label(c, subtitle, role="sub", size=13, wraplength=820).pack(anchor="w", padx=20, pady=(0, 14))
        return c

    def run_bg(self, work: Callable[[], None], done: Optional[Callable[[], None]] = None) -> None:
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        self.busy = True
        self._set_status("Çalışıyor…")

        def runner():
            try:
                work()
            except Exception as exc:
                self.ui(self.error, f"Beklenmeyen hata: {exc}")
            finally:
                def fin():
                    self.busy = False
                    self._set_status("Hazır")
                    if done:
                        done()
                self.ui(fin)
        threading.Thread(target=runner, daemon=True).start()

    # --- iletisim kutulari (tek noktadan; testlerde gui.messagebox yamalanir) ---
    def info(self, msg: str) -> None:
        messagebox.showinfo(APP_NAME, msg, parent=self)

    def warn(self, msg: str) -> None:
        messagebox.showwarning(APP_NAME, msg, parent=self)

    def error(self, msg: str) -> None:
        messagebox.showerror(APP_NAME, msg, parent=self)

    def ask(self, msg: str) -> bool:
        return bool(messagebox.askyesno(APP_NAME, msg, parent=self))

    def _set_status(self, text: str) -> None:
        self.status.configure(text=text)
        self.badge_admin.configure(text="● Yönetici" if system.is_admin() else "● Standart kullanıcı")
        self.badge_dry.configure(text="● SİMÜLASYON MODU" if self.settings["dry_run"] else "")

    def need_admin(self, what: str) -> bool:
        if system.is_admin():
            return True
        if self.ask(f"{what} için yönetici yetkisi gerekiyor.\n\n"
                                         "Uygulama yönetici olarak yeniden başlatılsın mı?"):
            if system.relaunch_as_admin():
                self.destroy()
        return False

    # ==================================================================== kabuk
    def _build_shell(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = self.reg(ctk.CTkFrame(self, width=230, corner_radius=16, border_width=1), "side")
        side.grid(row=0, column=0, sticky="nsw", padx=(12, 6), pady=12)
        side.grid_propagate(False)
        side.pack_propagate(False)
        self.side = side
        self.logo = self.label(side, "✦ mrd cleaner", role="accent", size=22, weight="bold", family=FONT_DISPLAY)
        self.logo.pack(anchor="w", padx=20, pady=(22, 0))
        self.label(side, f"v{VERSION} · Win11Debloat {self.bridge.version if self.bridge else '—'}",
                   role="sub", size=11).pack(anchor="w", padx=20, pady=(0, 18))

        for name, glyph in TABS:
            row = ctk.CTkFrame(side, corner_radius=10, height=42, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=2)
            row.pack_propagate(False)
            ic = ctk.CTkLabel(row, text=glyph, font=(FONT_ICON, 16), width=28)
            ic.pack(side="left", padx=(12, 6))
            tx = ctk.CTkLabel(row, text=name, font=(FONT_TEXT, 14), anchor="w")
            tx.pack(side="left", fill="x", expand=True)
            for w in (row, ic, tx):
                w.bind("<Button-1>", lambda e, n=name: self.switch_tab(n))
                w.bind("<Enter>", lambda e, n=name: self._nav_hover(n, True))
                w.bind("<Leave>", lambda e, n=name: self._nav_hover(n, False))
                w.configure(cursor="hand2")
            self.nav[name] = (row, ic, tx)

        foot = ctk.CTkFrame(side, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=20, pady=16)
        self.badge_dry = self.label(foot, "", role="warn", size=11, weight="bold")
        self.badge_dry.pack(anchor="w")
        self.badge_admin = self.label(foot, "", role="sub", size=11)
        self.badge_admin.pack(anchor="w")
        self.status = self.label(foot, "Hazır", role="sub", size=11)
        self.status.pack(anchor="w")

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        builders = {"Temizlik": self._page_clean, "Hızlandır": self._page_speed, "Debloat": self._page_debloat,
                    "Onarım": self._page_repair, "Güncellemeler": self._page_updates, "Tema": self._page_theme,
                    "Ayarlar": self._page_settings}
        for name in TAB_NAMES:
            f = ctk.CTkFrame(self.content, fg_color="transparent")
            f.grid_columnconfigure(0, weight=1)
            self.frames[name] = f
            builders[name](f)
        self._set_status("Hazır")

    def switch_tab(self, name: str):
        self.active_tab = name
        for f in self.frames.values():
            f.grid_forget()
        self.frames[name].grid(row=0, column=0, sticky="nsew")
        self._paint_nav()

    def _nav_hover(self, name, inside):
        if name != self.active_tab:
            self.nav[name][0].configure(fg_color=self.pal["hover"] if inside else "transparent")

    def _paint_nav(self):
        p = self.pal
        for n, (row, ic, tx) in self.nav.items():
            on = n == self.active_tab
            row.configure(fg_color=p["accent"] if on else "transparent")
            ic.configure(text_color="#ffffff" if on else p["subtext"])
            tx.configure(text_color="#ffffff" if on else p["text"], font=(FONT_TEXT, 14, "bold" if on else "normal"))

    def apply_theme(self, name: str):
        self.theme_name = name
        p = self.pal
        ctk.set_appearance_mode(p["mode"])
        use_glass = bool(p["glass"] and self.settings.get("glass", True) and glass.supported())
        bg = glass.GLASS_BG if use_glass else p["bg"]
        self._paint_bg(bg)
        alive = []
        for w, role in self.themed:
            try:
                if not w.winfo_exists():
                    continue
            except Exception:
                continue
            alive.append((w, role))
            if role == "card":
                w.configure(fg_color=p["card"], border_color=p["border"])
            elif role == "side":
                w.configure(fg_color=p["side"], border_color=p["border"])
            elif role == "text":
                w.configure(text_color=p["text"])
            elif role == "sub":
                w.configure(text_color=p["subtext"])
            elif role == "warn":
                w.configure(text_color=p["warn"])
            elif role == "accent":
                w.configure(text_color=p["accent_text"])
            elif role == "log":
                w.configure(fg_color=p["card2"], text_color=p["text"], scrollbar_button_color=p["box"])
            elif role == "primary":
                w.configure(fg_color=p["accent"], text_color="#ffffff", hover_color=p["accent_hover"])
            elif role == "secondary":
                w.configure(fg_color=p["card2"], border_width=1, border_color=p["border"], text_color=p["text"],
                            hover_color=p["hover"])
            elif role == "option":
                w.configure(fg_color=p["card2"], button_color=p["accent"], button_hover_color=p["accent_hover"],
                            text_color=p["text"])
            elif role == "entry":
                w.configure(fg_color=p["card2"], border_color=p["border"], text_color=p["text"])
            elif role == "progress":
                w.configure(fg_color=p["card2"], progress_color=p["accent"])
            elif role == "scroll":
                w.configure(button_color=p["box"], button_hover_color=p["subtext"])
        self.themed = alive
        for lst in self.lists:
            lst.render_keep_scroll()
        self._paint_nav()
        self.update_idletasks()
        if use_glass:
            self.glass_on = glass.enable(self)
            if not self.glass_on:  # desteklenmedi: duz arka plana don
                self._paint_bg(p["bg"])
        else:
            if self.glass_on:
                glass.disable(self)
            self.glass_on = False
            glass.dark_titlebar(self, p["mode"] == "dark")

    def _paint_bg(self, bg: str) -> None:
        self.configure(fg_color=bg)
        self.content.configure(fg_color=bg)
        for f in self.frames.values():
            f.configure(fg_color=bg)

    # ================================================================ TEMIZLIK
    def _page_clean(self, f):
        self.page_header(f, "Sistem Temizliği", "Yalnızca güvenli geçici klasörler temizlenir. Windows, Program Files "
                                                "ve kişisel dosyalarınıza dokunulmaz.")
        self.clean_list = self.make_list(f, on_change=lambda it: self._save_clean_targets())
        self.clean_list.grid(row=1, column=0, sticky="nsew")
        selected = {t.id for t in cleaner.default_targets(self.settings["clean_targets"])}
        self.clean_list.set_items([
            Item(t.id, "check", t.name, sub=t.description + ("  ·  yönetici gerekir" if t.needs_admin else ""),
                 right="—", checked=t.id in selected) for t in cleaner.TARGETS])
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", pady=10)
        self.button(bar, "Tara", self.do_scan, kind="secondary", width=150).pack(side="left")
        self.button(bar, "Temizle", self.do_clean, width=180).pack(side="left", padx=10)
        log, self.clean_log, self.clean_out = self.make_log(f)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(1, weight=3)
        f.grid_rowconfigure(3, weight=2)

    def _save_clean_targets(self):
        self.settings["clean_targets"] = [i.key for i in self.clean_list.checked()]

    def _selected_targets(self):
        return cleaner.default_targets([i.key for i in self.clean_list.checked()])

    def _show_sizes(self, results):
        for r in results:
            it = self.clean_list.get(r.target.id)
            if it:
                it.right = cleaner.human_size(r.bytes) if r.available else (r.reason or "yok")[:40]
        self.clean_list.render_keep_scroll()

    def do_scan(self):
        def work():
            self.clean_out("» Taranıyor…")
            res = cleaner.scan(list(cleaner.TARGETS))
            self.ui(self._show_sizes, res)
            sel = {i.key for i in self.clean_list.checked()}
            total = sum(r.bytes for r in res if r.available and r.target.id in sel)
            self.clean_out(f"Seçili alanlarda temizlenebilir: ~{cleaner.human_size(total)} "
                           f"(son {self.settings['min_file_age_hours']} saatte değişen dosyalar korunur)")
        self.run_bg(work)

    def do_clean(self):
        targets = self._selected_targets()
        if not targets:
            self.info("Temizlenecek bir alan seçin.")
            return
        if any(t.id == "recycle_bin" for t in targets) and not self.settings["dry_run"]:
            if not self.ask("Geri Dönüşüm Kutusu kalıcı olarak boşaltılacak. Emin misiniz?"):
                return

        def work():
            self.clean_out("» Temizlik başladı…")
            cleaner.clean(targets, dry_run=self.settings["dry_run"],
                          min_age_hours=self.settings["min_file_age_hours"], log=self.clean_out)
            self.ui(self._show_sizes, cleaner.scan(list(cleaner.TARGETS)))
        self.run_bg(work)

    # =============================================================== HIZLANDIR
    def _page_speed(self, f):
        self.page_header(f, "PC Hızlandırma", "Sisteminizi salt okunur analiz eder ve size özel öneriler sunar.")
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        self.button(top, "Güvenli önerileri uygula", self.do_apply_safe, kind="secondary", width=210).pack(
            side="right", padx=(6, 14), pady=12)
        self.button(top, "Analiz et", self.do_analyze, width=130).pack(side="right", pady=12)
        self.speed_summary = self.label(top, "Analiz için «Analiz et» düğmesine basın.", role="sub", size=13,
                                        wraplength=560)
        self.speed_summary.pack(side="left", padx=18, pady=14, fill="x", expand=True)

        self.sugg_list = self.make_list(f)
        self.sugg_list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.sugg_list.set_items([Item("hint", "text", "Henüz analiz yapılmadı.", tone="muted")])
        self.suggestions: list[optimizer.Suggestion] = []
        log, self.speed_log, self.speed_out = self.make_log(f, height=120)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=3)
        f.grid_rowconfigure(3, weight=1)

    def do_analyze(self):
        holder = {}

        def work():
            self.speed_out("» Sistem analiz ediliyor (salt okunur)…")
            snap = optimizer.collect_snapshot(self.settings)
            holder.update(snap=snap, sugg=optimizer.suggest(snap), conf=conflicts.detect())
            self.speed_out("Analiz tamamlandı.")

        def done():
            if "snap" in holder:
                self._render_suggestions(holder["snap"], holder["sugg"], holder["conf"])
        self.run_bg(work, done)

    def _render_suggestions(self, snap, suggs, found):
        self.suggestions = suggs
        plan = optimizer.POWER_NAMES.get(snap.power_scheme or "", "özel")
        self.speed_summary.configure(
            text=f"RAM %{snap.ram_used_pct:.0f}  ·  Disk boş %{snap.disk_free_pct:.0f}  ·  "
                 f"Gereksiz {cleaner.human_size(snap.junk_bytes)}  ·  Başlangıç {snap.startup_count}  ·  "
                 f"Güç: {plan}  ·  Açık {snap.uptime_hours:.0f} sa")
        items: list[Item] = []
        if found:
            items.append(Item("conf", "text", "⚠ Çakışan optimizasyon programı: " +
                              ", ".join(sorted({x.program for x in found})) +
                              ". Önerileri tek tek uygulayabilirsiniz; otomatik hızlandırma engellenir.", tone="warn"))
        if not suggs:
            items.append(Item("ok", "text", "✓ Sisteminiz iyi durumda, önerilecek bir şey bulunamadı.", tone="good"))
        for i, s in enumerate(suggs):
            tag = "  ·  otomatik uygulanabilir" if s.auto_safe else ""
            label = "Aç" if (s.action or "").startswith("open") else "Uygula"
            items.append(Item(f"s{i}", "action", s.title, sub=s.detail + tag, right=f"{s.impact} etki",
                              tone="warn" if s.impact == "Yüksek" else "normal",
                              action=label if s.action else "",
                              callback=(lambda it, x=s: self.do_apply([x])) if s.action else None))
        self.sugg_list.set_items(items)

    def _confirm_apply(self, suggs) -> bool:
        changing = [s for s in suggs if s.action and not s.action.startswith("open")]
        if not changing or self.settings["dry_run"]:
            return True
        needs_admin = any(s.action in ("debloat", "power_balanced", "power_high") for s in changing)
        if needs_admin and not self.need_admin("Bu iyileştirme"):
            return False
        lines = "\n".join(f"  • {s.title}" for s in changing)
        rp = "\n\nÖnce sistem geri yükleme noktası oluşturulacak." if (
            self.settings["create_restore_point"] and any(s.action == "debloat" for s in changing)) else ""
        found = conflicts.detect()
        warn = ("\n\n⚠ UYARI: " + ", ".join(sorted({c.program for c in found})) +
                " kurulu/çalışıyor. Aynı ayarları değiştirebilir.") if found else ""
        return self.ask(f"Şunlar uygulanacak:\n{lines}{rp}{warn}\n\nDevam edilsin mi?")

    def do_apply(self, suggs):
        if not self._confirm_apply(suggs):
            return

        def work():
            for s in suggs:
                self.speed_out(f"» {s.title}")
                optimizer.apply_suggestion(s, settings=self.settings, log=self.speed_out, bridge=self.bridge)
            self.speed_out("[BİTTİ]")
        self.run_bg(work)

    def do_apply_safe(self):
        safe = [s for s in self.suggestions if s.auto_safe]
        if not safe:
            self.info("Önce «Analiz et»; otomatik uygulanabilir öneri yok.")
            return
        self.do_apply(safe)

    # ================================================================= DEBLOAT
    def _page_debloat(self, f):
        self.page_header(f, "Win11Debloat", "Gereksiz uygulamaları kaldırın, telemetriyi kapatın, Windows'u "
                                            "sadeleştirin. Önce geri yükleme noktası oluşturulur.")
        if not self.bridge:
            c = self.card(f)
            c.grid(row=1, column=0, sticky="ew")
            self.label(c, f"Win11Debloat yüklenemedi: {self.bridge_error}", role="warn").pack(padx=18, pady=18)
            return
        f.grid_columnconfigure(0, weight=0)
        f.grid_columnconfigure(1, weight=1)

        nav = self.card(f, width=210)
        nav.grid(row=1, column=0, rowspan=4, sticky="nsw", padx=(0, 10))
        nav.pack_propagate(False)
        self.label(nav, "KATEGORİLER", role="accent", size=11, weight="bold").pack(anchor="w", padx=16, pady=(14, 6))
        build = system.windows_build()
        cats = [(cid, lbl) for cid, lbl in self.bridge.categories if self.bridge.features_in(cid, build)
                or any(g.category_id == cid for g in self.bridge.groups.values())]
        for cid, lbl in cats + [("__apps__", "Uygulamalar")]:
            self.button(nav, lbl, lambda c=cid: self._db_show(c), kind="secondary", height=32, anchor="w").pack(
                fill="x", padx=10, pady=2)

        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.grid(row=1, column=1, sticky="ew")
        self.button(bar, "Önerilenleri seç", self._db_select_defaults, kind="secondary", width=140).pack(side="left")
        self.button(bar, "Performans ön ayarı", self._db_select_perf, kind="secondary", width=160).pack(
            side="left", padx=6)
        self.button(bar, "Temizle", self._db_clear, kind="secondary", width=90).pack(side="left")
        self.button(bar, "Orijinal arayüz", self._db_original_gui, kind="secondary", width=140).pack(side="right")

        self.db_stack = ctk.CTkFrame(f, fg_color="transparent")
        self.db_stack.grid(row=2, column=1, sticky="nsew", pady=10)
        self.db_stack.grid_columnconfigure(0, weight=1)
        self.db_stack.grid_rowconfigure(0, weight=1)

        # --- ozellik listesi (tek tuval)
        self.db_list = self.make_list(self.db_stack)
        items: list[Item] = []
        for cid, lbl in cats:
            items.append(Item(f"cat:{cid}", "header", lbl))
            for g in [g for g in self.bridge.groups.values() if g.category_id == cid]:
                opts = [(fid, l) for fid, l in g.options
                        if fid in self.bridge.features and self.bridge.features[fid].supported_on(build)]
                if not opts:
                    continue
                items.append(Item(f"grp:{g.id}", "text", g.label, tone="muted"))
                items.append(Item(f"{g.id}:{KEEP}", "radio", "Değiştirme", group=g.id, checked=True,
                                  data={"feature": None}))
                for fid, l in opts:
                    items.append(Item(f"{g.id}:{fid}", "radio", l, group=g.id, data={"feature": fid}))
            for feat in self.bridge.features_in(cid, build):
                if feat.group_id:
                    continue
                items.append(Item(feat.id, "check", feat.label,
                                  sub=("⚠ " + debloat.RISKY_FEATURES[feat.id]) if feat.risky else "",
                                  right="yeniden başlatma" if feat.requires_reboot else "",
                                  tone="warn" if feat.risky else "normal", data={"feature": feat.id}))
        self.db_list.set_items(items)
        self.db_list.grid(row=0, column=0, sticky="nsew")

        # --- uygulama paneli
        self.db_apps_panel = ctk.CTkFrame(self.db_stack, fg_color="transparent")
        self.db_apps_panel.grid_columnconfigure(0, weight=1)
        self.db_apps_panel.grid_rowconfigure(1, weight=1)
        sb = ctk.CTkFrame(self.db_apps_panel, fg_color="transparent")
        sb.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.db_search = self.reg(ctk.CTkEntry(sb, placeholder_text="Uygulama ara…", height=36, corner_radius=10,
                                               font=(FONT_TEXT, 13)), "entry")
        self.db_search.pack(side="left", fill="x", expand=True)
        self.db_search.bind("<KeyRelease>", lambda e: self._db_filter_apps())
        self.button(sb, "Önerilen uygulamalar", self._db_select_default_apps, kind="secondary", width=180).pack(
            side="left", padx=(8, 0))
        self.db_app_state: dict[str, bool] = {"pkg:RemoveGamingApps": False, "pkg:RemoveHPApps": False}
        self.db_apps_list = self.make_list(self.db_apps_panel, on_change=self._db_app_changed)
        self.db_apps_list.grid(row=1, column=0, sticky="nsew")
        self._db_filter_apps()

        log, self.db_log, self.db_out = self.make_log(f, height=90)
        log.grid(row=3, column=1, sticky="nsew")
        self.button(f, "Seçilenleri uygula", self._db_apply, height=46).grid(row=4, column=1, sticky="ew", pady=(10, 0))
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)
        self._db_view = "features"

    def _db_show(self, cid):
        if cid == "__apps__":
            self.db_list.grid_forget()
            self.db_apps_panel.grid(row=0, column=0, sticky="nsew")
            self._db_view = "apps"
            return
        if self._db_view != "features":
            self.db_apps_panel.grid_forget()
            self.db_list.grid(row=0, column=0, sticky="nsew")
            self._db_view = "features"
        self.db_list.scroll_to(f"cat:{cid}")

    def _db_toggle_apps(self):
        if self._db_view == "apps":
            self.db_apps_panel.grid_forget()
            self.db_list.grid(row=0, column=0, sticky="nsew")
            self._db_view = "features"
        else:
            self._db_show("__apps__")

    def _db_app_items(self) -> list[Item]:
        q = self.db_search.get().strip().lower()
        items = [Item("hdr_pkg", "header", "Uygulama paketleri"),
                 Item("pkg:RemoveGamingApps", "check", "Xbox uygulamaları ve Oyun Çubuğu",
                      checked=self.db_app_state["pkg:RemoveGamingApps"]),
                 Item("pkg:RemoveHPApps", "check", "HP üretici uygulamaları",
                      checked=self.db_app_state["pkg:RemoveHPApps"]),
                 Item("hdr_apps", "header", "Tek tek uygulamalar",
                      sub="RİSKLİ işaretliler sistem bileşenidir; kaldırmadan önce iki kez düşünün.")]
        order = {"safe": 0, "optional": 1, "unsafe": 2}
        for a in sorted(self.bridge.apps.values(), key=lambda x: (order.get(x.recommendation, 3), x.name.lower())):
            if q and q not in a.name.lower() and q not in a.id.lower() and q not in a.description.lower():
                continue
            items.append(Item(a.id, "check", a.name, sub=a.description, right=REC_LABEL.get(a.recommendation, ""),
                              tone="warn" if a.recommendation == "unsafe" else "normal",
                              checked=self.db_app_state.get(a.id, False)))
        return items

    def _db_filter_apps(self):
        self.db_apps_list.set_items(self._db_app_items())

    def _db_app_changed(self, it: Item):
        self.db_app_state[it.key] = it.checked

    def _db_select_default_apps(self):
        for aid, a in self.bridge.apps.items():
            self.db_app_state[aid] = a.selected_by_default and a.recommendation == "safe"
        self._db_filter_apps()

    def _db_set(self, ids):
        ids = set(ids)
        groups: dict[str, Optional[str]] = {}
        for it in self.db_list.items:
            if it.kind == "radio" and it.data.get("feature") in ids:
                groups[it.group] = it.data["feature"]
        for it in self.db_list.items:
            if it.kind == "check":
                it.checked = it.key in ids
            elif it.kind == "radio":
                it.checked = it.data.get("feature") == groups.get(it.group)
        self.db_list.render_keep_scroll()

    def _db_select_defaults(self):
        self._db_set(self.bridge.defaults)

    def _db_select_perf(self):
        self._db_set(self.bridge.performance_preset())

    def _db_clear(self):
        self._db_set([])
        for k in self.db_app_state:
            self.db_app_state[k] = False
        self._db_filter_apps()

    def _db_selection(self):
        feats = [it.key for it in self.db_list.items if it.kind == "check" and it.checked]
        feats += [it.data["feature"] for it in self.db_list.items
                  if it.kind == "radio" and it.checked and it.data.get("feature")]
        if self.db_app_state.get("pkg:RemoveGamingApps"):
            feats.append("RemoveGamingApps")
        if self.db_app_state.get("pkg:RemoveHPApps"):
            feats.append("RemoveHPApps")
        apps = [k for k, v in self.db_app_state.items() if v and not k.startswith("pkg:")]
        return feats, apps

    def _db_apply(self):
        feats, apps = self._db_selection()
        if not feats and not apps:
            self.info("Hiçbir değişiklik seçilmedi.")
            return
        try:
            self.bridge.validate(feats, apps)
        except ValueError as exc:
            self.error(str(exc))
            return
        dry = self.settings["dry_run"]
        if not dry and not self.need_admin("Win11Debloat"):
            return
        b = self.bridge
        risky = [b.features[x].label for x in feats if x in b.features and b.features[x].risky]
        unsafe_apps = [b.apps[a].name for a in apps if b.apps[a].recommendation == "unsafe"]
        names = [b.features[x].label if x in b.features else x for x in feats]
        summary = "\n".join(f"  • {n}" for n in names[:18]) + (f"\n  … +{len(names) - 18}" if len(names) > 18 else "")
        if apps:
            summary += f"\n  • {len(apps)} uygulama kaldırılacak"
        warn = ""
        if risky:
            warn += "\n\n⚠ Güvenliği etkileyen ayarlar: " + ", ".join(risky)
        if unsafe_apps:
            warn += "\n\n⚠ RİSKLİ uygulamalar kaldırılacak: " + ", ".join(unsafe_apps)
        found = conflicts.detect()
        if found:
            warn += "\n\n⚠ Çakışan program: " + ", ".join(sorted({c.program for c in found}))
        rp = "\n\nÖnce geri yükleme noktası oluşturulacak." if self.settings["create_restore_point"] else \
            "\n\n⚠ Geri yükleme noktası KAPALI (Ayarlar)."
        if not self.ask(f"Win11Debloat şunları uygulayacak:\n{summary}{warn}{rp}\n\nDevam?"):
            return

        def work():
            rc = debloat.run(b, feats, apps, restore_point=self.settings["create_restore_point"],
                             dry_run=dry, log=self.db_out)
            self.db_out(f"[BİTTİ] Çıkış kodu: {rc}")
        self.run_bg(work)

    def _db_original_gui(self):
        if not self.need_admin("Win11Debloat arayüzü"):
            return
        try:
            import subprocess
            script = self.bridge.runtime_copy()
            system._popen(self.bridge.gui_command(script), stdin=subprocess.DEVNULL)
            self.db_out("[BİLGİ] Orijinal Win11Debloat arayüzü açılıyor…")
        except Exception as exc:
            self.error(f"Açılamadı: {exc}")

    # ================================================================== ONARIM
    def _page_repair(self, f):
        self.page_header(f, "Sistem Onarımı", "Windows'un kendi onarım araçları. Bozuk sistem dosyalarını "
                                              "orijinalleriyle değiştirir, hiçbir şey silmez.")
        lst = self.make_list(f)
        lst.grid(row=1, column=0, sticky="nsew")
        rows = [
            ("sfc", "SFC taraması", "Korunan sistem dosyalarını denetler ve onarır (10-20 dk).",
             lambda it: self._repair(maintenance.SFC_CMD)),
            ("dism_scan", "DISM sağlık taraması", "Windows görüntüsünde bozulma olup olmadığını denetler.",
             lambda it: self._repair(maintenance.DISM_CHECK_CMD)),
            ("dism_fix", "DISM onarımı", "Windows görüntüsünü Windows Update üzerinden onarır (SFC'den önce önerilir).",
             lambda it: self._repair(maintenance.DISM_RESTORE_CMD)),
            ("rp", "Geri yükleme noktası oluştur", "Şimdiki sistem durumunu kaydeder.",
             lambda it: self._restore_point()),
            ("rstrui", "Sistem Geri Yükleme", "Önceki bir geri yükleme noktasına dönün.",
             lambda it: system.open_target("rstrui.exe")),
        ]
        lst.set_items([Item(k, "action", t, sub=d, action="Çalıştır", callback=cb) for k, t, d, cb in rows])
        log, self.repair_log, self.repair_out = self.make_log(f, height=200)
        log.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        f.grid_rowconfigure(1, weight=1)
        f.grid_rowconfigure(2, weight=1)

    def _repair(self, cmd):
        if not self.need_admin("Onarım"):
            return
        self.run_bg(lambda: self.repair_out(f"[BİTTİ] Çıkış kodu: {maintenance.run_repair(cmd, self.repair_out)}"))

    def _restore_point(self):
        if not self.need_admin("Geri yükleme noktası"):
            return
        self.run_bg(lambda: debloat.create_restore_point("mrd-cln manuel", self.repair_out))

    # =========================================================== GUNCELLEMELER
    def _page_updates(self, f):
        self.page_header(f, "Yazılım Güncelleme", "winget ile kurulu uygulamalarınızı denetleyin ve tek tıkla "
                                                  "güncelleyin.")
        # --- ozet karti: buyuk sayac + durum + ilerleme cubugu + dugmeler
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.upd_count = self.label(top, "–", role="accent", size=34, weight="bold", family=FONT_DISPLAY)
        self.upd_count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.upd_title = self.label(top, "Henüz denetlenmedi", size=16, weight="bold")
        self.upd_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.upd_sub = self.label(top, "«Denetle» ile güncellemesi olan uygulamaları bulun.", role="sub", size=12,
                                  wraplength=430)
        self.upd_sub.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.upd_btn_update = self.button(btns, "Seçilenleri güncelle", self._upd_selected, kind="secondary",
                                          width=190)
        self.upd_btn_update.pack(side="right", padx=(8, 0))
        self.upd_btn_update.configure(state="disabled")
        self.upd_btn_check = self.button(btns, "Denetle", self._upd_check, width=120)
        self.upd_btn_check.pack(side="right")
        self.upd_bar = self.reg(ctk.CTkProgressBar(top, height=6, corner_radius=3), "progress")
        self.upd_bar.set(0)

        # --- paket listesi
        self.upd_list = self.make_list(f, on_change=lambda it: self._upd_refresh())
        self.upd_list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.upd_list.set_items([Item("hint", "text", "Uygulamalarınızın güncel olup olmadığını görmek için "
                                                      "«Denetle»ye basın.", tone="muted")])
        log, self.upd_log, self.upd_out = self.make_log(f, height=110)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)

    # durum yardimcilari
    def _upd_progress(self, value=None, indeterminate=False):
        """value=None: cubugu gizle; indeterminate: bekleme animasyonu."""
        bar = self.upd_bar
        if value is None and not indeterminate:
            bar.stop()
            bar.grid_forget()
            return
        bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
        if indeterminate:
            bar.configure(mode="indeterminate")
            bar.start()
        else:
            bar.stop()
            bar.configure(mode="determinate")
            bar.set(max(0.0, min(1.0, value)))

    def _upd_status(self, count: str, title: str, sub: str, tone: str = "accent"):
        p = self.pal
        self.upd_count.configure(text=count, text_color={"good": p["good"], "warn": p["warn"]}.get(tone, p["accent_text"]))
        self.upd_title.configure(text=title)
        self.upd_sub.configure(text=sub)

    def _upd_packages(self) -> list:
        return [it for it in self.upd_list.items if it.key.startswith("pkg:")]

    def _upd_refresh(self):
        """Secim degisince dugme yazisi ve 'tumunu sec' satiri guncellenir."""
        pkgs = [it for it in self._upd_packages() if it.enabled]
        sel = [it for it in pkgs if it.checked]
        self.upd_btn_update.configure(text=f"Seçilenleri güncelle ({len(sel)})" if sel else "Seçilenleri güncelle",
                                      state="normal" if sel and not self.busy else "disabled")
        allrow = self.upd_list.get("all")
        if allrow:
            allrow.action = "Hiçbirini seçme" if pkgs and len(sel) == len(pkgs) else "Tümünü seç"
            allrow.right = f"{len(sel)}/{len(pkgs)} seçili"
            self.upd_list.render_keep_scroll()

    def _upd_toggle_all(self, _it=None):
        pkgs = [it for it in self._upd_packages() if it.enabled]
        target = not all(it.checked for it in pkgs)
        for it in pkgs:
            it.checked = target
        self._upd_refresh()

    def _upd_mark(self, key: str, right: str, tone: str, **changes):
        it = self.upd_list.get(key)
        if it:
            it.right, it.tone = right, tone
            for k, v in changes.items():
                setattr(it, k, v)
            self.upd_list.render_keep_scroll()

    # akislar
    def _upd_check(self):
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        holder = {}

        def work():
            self.upd_out("» winget ile güncellemeler denetleniyor…")
            holder["res"] = maintenance.check_updates()

        self.upd_btn_check.configure(state="disabled")
        self.upd_btn_update.configure(state="disabled")
        self._upd_status("…", "Denetleniyor…", "winget kaynakları sorgulanıyor, bu biraz sürebilir.")
        self._upd_progress(indeterminate=True)
        self.run_bg(work, done=lambda: self._upd_render(holder.get("res")))

    def _upd_render(self, res):
        from datetime import datetime
        self._upd_progress(None)
        self.upd_btn_check.configure(state="normal")
        stamp = f"Son denetim {datetime.now():%H:%M}"
        if res is None or not res.ok:
            msg = res.message if res else "Denetim tamamlanamadı."
            self._upd_status("!", "Denetlenemedi", msg, tone="warn")
            self.upd_list.set_items([Item("err", "text", msg, tone="warn")])
            self.upd_out("[HATA] " + msg)
            self._upd_refresh()
            return
        ups = res.updates
        if not ups:
            self._upd_status("✔", "Her şey güncel", f"{stamp} · güncellemesi olan uygulama yok.", tone="good")
            self.upd_list.set_items([Item("none", "text", "✔  Tüm uygulamalarınız güncel.", tone="good")])
            self.upd_out("Güncelleme bulunamadı.")
            self._upd_refresh()
            return
        self._upd_status(str(len(ups)), "güncelleme mevcut",
                         f"{stamp} · güncellemek istediklerinizi seçin.")
        items = [Item("all", "action", "Güncelleme bekleyen uygulamalar", sub="Sürüm değişimi sağda gösterilir.",
                      action="Tümünü seç", callback=self._upd_toggle_all)]
        for u in ups:
            sub = f"{u.id}  ·  {u.source or 'winget'}"
            if u.truncated:
                sub += "  ·  kimlik kısaltılmış, buradan güncellenemez"
            items.append(Item(f"pkg:{u.id}", "check", u.name or u.id, sub=sub,
                              right=f"{u.current or '?'}  →  {u.available}", checked=not u.truncated,
                              enabled=not u.truncated, tone="muted" if u.truncated else "normal",
                              data={"pkg": u}))
        self.upd_list.set_items(items)
        self.upd_out(f"{len(ups)} güncelleme bulundu.")
        self._upd_refresh()

    def _upd_selected(self):
        sel = [it for it in self._upd_packages() if it.enabled and it.checked]
        if not sel:
            self.info("Güncellenecek uygulama seçin.")
            return
        n = len(sel)
        if self.settings["dry_run"]:
            for it in sel:
                self._upd_mark(it.key, "simülasyon: güncellenecekti", "muted")
            self.upd_out(f"[SİMÜLASYON] {n} uygulama güncellenecekti: " + ", ".join(it.text for it in sel))
            return
        names = "\n".join(f"  • {it.text}  ({it.data['pkg'].current} → {it.data['pkg'].available})"
                          for it in sel[:12]) + (f"\n  … ve {n - 12} uygulama daha" if n > 12 else "")
        if not self.ask(f"{n} uygulama güncellenecek:\n{names}\n\nGüncellenen programlar kapanabilir. Devam?"):
            return
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        result = {"ok": 0}

        def work():
            for i, it in enumerate(sel, 1):
                pkg = it.data["pkg"]
                self.ui(self._upd_mark, it.key, "⟳ güncelleniyor…", "normal")
                self.ui(self._upd_status, f"{i}/{n}", f"Güncelleniyor: {it.text}", f"{pkg.current} → {pkg.available}")
                self.ui(self._upd_progress, (i - 1) / n)
                self.upd_out(f"» {it.text} ({pkg.id})")
                rc = maintenance.upgrade_one(pkg.id, self.upd_out)
                if rc == 0:
                    result["ok"] += 1
                    self.ui(self._upd_mark, it.key, f"✔ {pkg.available}", "good", checked=False, enabled=False)
                else:
                    self.ui(self._upd_mark, it.key, f"✖ başarısız ({maintenance.rc_text(rc)})", "warn")
                    self.upd_out(f"[HATA] {it.text}: çıkış kodu {maintenance.rc_text(rc)}")
                self.ui(self._upd_progress, i / n)

        def done():
            ok = result["ok"]
            self._upd_progress(None)
            self.upd_btn_check.configure(state="normal")
            tone = "good" if ok == n else "warn"
            self._upd_status(f"{ok}/{n}", "Güncelleme tamamlandı" if ok == n else "Bazı güncellemeler başarısız",
                             "Başarısız olanlar için ayrıntılar aşağıdaki kayıtta.", tone=tone)
            self.upd_out(f"[BİTTİ] {ok}/{n} uygulama güncellendi.")
            self._upd_refresh()

        self.upd_btn_check.configure(state="disabled")
        self.upd_btn_update.configure(state="disabled")
        self._upd_progress(0)
        self.run_bg(work, done=done)

    # ==================================================================== TEMA
    def _page_theme(self, f):
        self.page_header(f, "Görünüm", "Tema ve cam efekti anında uygulanır, seçiminiz kaydedilir.")
        self.theme_list = self.make_list(f, on_change=self._theme_changed)
        self.theme_list.grid(row=1, column=0, sticky="nsew")
        items = [Item("hdr_theme", "header", "Tema")]
        for name, p in THEMES.items():
            items.append(Item(f"theme:{name}", "radio", name, group="theme", checked=name == self.theme_name,
                              sub="Koyu · cam efekti destekler" if p["glass"] else "Açık · düz arka plan"))
        support = "" if glass.supported() else "  (Bu Windows sürümünde desteklenmiyor: Windows 11 22H2+ gerekir.)"
        items += [Item("hdr_fx", "header", "Efektler"),
                  Item("glass", "toggle", "Cam efekti (acrylic)",
                       sub="Pencere arka planı bulanık cam gibi görünür. Kapatırsanız düz renk kullanılır." + support,
                       checked=bool(self.settings.get("glass", True)), enabled=glass.supported(),
                       callback=self._toggle_glass)]
        self.theme_list.set_items(items)
        f.grid_rowconfigure(1, weight=1)

    def _theme_changed(self, it: Item):
        if it.kind == "radio" and it.checked:
            self._set_theme(it.key.split(":", 1)[1])

    def _set_theme(self, name):
        self.settings["theme"] = name
        self.apply_theme(name)

    def _toggle_glass(self, it, value):
        self.settings["glass"] = bool(value)
        self.after(10, lambda: self.apply_theme(self.theme_name))
        return True

    # ================================================================= AYARLAR
    AUTO_SUB = ("Uygulama açıldığında güvenli iyileştirmeleri uygular. Başka bir optimizasyon programı kurulu "
                "veya çalışıyorsa izin verilmez.")

    def _page_settings(self, f):
        self.page_header(f, "Ayarlar", "Otomatik hızlandırma ve güvenlik tercihleri.")
        self.set_list = self.make_list(f)
        self.set_list.grid(row=1, column=0, sticky="nsew")
        s = self.settings
        self.set_list.set_items([
            Item("hdr_auto", "header", "Otomatik hızlandırma"),
            Item("auto_optimize", "toggle", "Otomatik PC hızlandırma", sub=self.AUTO_SUB,
                 checked=bool(s["auto_optimize"]), callback=self._toggle_auto),
            Item("auto_include_debloat", "toggle", "Otomatik modda Win11Debloat performans ayarları",
                 sub="Telemetri, Bing, öneriler, oyun kaydı vb. arka plan yükünü kapatır (geri alınabilir).",
                 checked=bool(s["auto_include_debloat"]), callback=self._toggle_simple),
            Item("task", "toggle", "Oturum açılışında arka planda çalıştır",
                 sub="Görev Zamanlayıcı'ya görev ekler (yönetici gerekir).", checked=False, callback=self._toggle_task),
            Item("hdr_safe", "header", "Güvenlik"),
            Item("create_restore_point", "toggle", "Değişiklikten önce geri yükleme noktası oluştur",
                 sub="Önerilir. Oluşturulamazsa sistem ayarları değiştirilmez.",
                 checked=bool(s["create_restore_point"]), callback=self._toggle_simple),
            Item("dry_run", "toggle", "Simülasyon modu",
                 sub="Hiçbir dosya silinmez, hiçbir ayar değişmez; yalnızca ne yapılacağı gösterilir.",
                 checked=bool(s["dry_run"]), callback=self._toggle_simple),
        ])

        opt = self.card(f)
        opt.grid(row=2, column=0, sticky="ew", pady=10)
        intervals = {"6 saat": 6, "12 saat": 12, "Günde bir": 24, "3 günde bir": 72, "Haftada bir": 168}
        ages = {"1 saat": 1, "6 saat": 6, "24 saat": 24, "3 gün": 72, "1 hafta": 168}
        for col, (title, mapping, key, default) in enumerate((
                ("Otomatik çalışma sıklığı", intervals, "auto_interval_hours", "Günde bir"),
                ("Dosya yaş sınırı", ages, "min_file_age_hours", "24 saat"))):
            box = ctk.CTkFrame(opt, fg_color="transparent")
            box.grid(row=0, column=col, sticky="w", padx=18, pady=12)
            self.label(box, title, size=13, weight="bold").pack(anchor="w")
            om = ctk.CTkOptionMenu(box, values=list(mapping), width=180, corner_radius=10, font=(FONT_TEXT, 13),
                                   command=lambda k, m=mapping, key=key: self._save_value(key, m[k]))
            om.set(next((k for k, v in mapping.items() if v == self.settings[key]), default))
            om.pack(anchor="w", pady=(6, 0))
            self.reg(om, "option")
        btns = ctk.CTkFrame(opt, fg_color="transparent")
        btns.grid(row=0, column=2, sticky="e", padx=14, pady=8)
        opt.grid_columnconfigure(2, weight=1)
        self.button(btns, "Çakışmaları denetle", self._check_conflicts, kind="secondary", width=170).grid(
            row=0, column=0, padx=3, pady=3)
        self.button(btns, "Şimdi hızlandır", self._auto_now, kind="secondary", width=170).grid(
            row=0, column=1, padx=3, pady=3)
        if not system.is_admin():
            self.button(btns, "Yönetici olarak aç", self._relaunch, width=170).grid(row=1, column=1, padx=3, pady=3)

        log, self.set_log, self.set_out = self.make_log(f, height=100)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(1, weight=3)
        f.grid_rowconfigure(3, weight=1)
        threading.Thread(target=lambda: self.ui(lambda v: self.set_list.update_item("task", checked=v),
                                                maintenance.task_exists()), daemon=True).start()

    def _save_value(self, key, value):
        self.settings[key] = value

    def _toggle_simple(self, it, value):
        self.settings[it.key] = bool(value)
        if it.key == "dry_run":
            self.after(10, lambda: self._set_status("Hazır"))
        return True

    def _toggle_auto(self, it, value):
        if not value:
            self.settings["auto_optimize"] = False
            self.set_out("[AYAR] Otomatik hızlandırma kapatıldı.")
            return True
        self.set_list.update_item("auto_optimize", enabled=False, sub="Çakışan programlar denetleniyor…")
        self.set_out("[DENETİM] Çakışan optimizasyon programları aranıyor…")
        threading.Thread(target=lambda: self.ui(self._finish_toggle_auto, conflicts.detect()), daemon=True).start()
        return False   # sonuc gelene kadar anahtar kapali kalir

    def _finish_toggle_auto(self, found):
        if found:
            self.settings["auto_optimize"] = False
            self.set_list.update_item("auto_optimize", enabled=True, checked=False, sub=self.AUTO_SUB)
            self.set_out("[ENGELLENDİ] " + ", ".join(str(c) for c in found))
            self.warn(conflicts.blocking_message(found))
            return
        self.settings["auto_optimize"] = True
        self.set_list.update_item("auto_optimize", enabled=True, checked=True, sub=self.AUTO_SUB)
        self.set_out("[AYAR] Otomatik hızlandırma AÇIK. Çakışan program bulunamadı.")

    def _toggle_task(self, it, value):
        if not self.need_admin("Görev Zamanlayıcı"):
            return False
        if value and not self.settings["auto_optimize"]:
            self.info("Önce «Otomatik PC hızlandırma»yı açın.")
            return False

        def work():
            ok = maintenance.set_autorun(value, self.set_out)
            self.ui(lambda: self.set_list.update_item("task", checked=value if ok else not value))
        self.run_bg(work)
        return False

    def _check_conflicts(self):
        def work():
            found = conflicts.detect()
            self.set_out("Çakışan program yok. ✓" if not found else "\n".join(f"  • {c}" for c in found))
            if found:
                self.ui(self.warn, conflicts.blocking_message(found))
        self.run_bg(work)

    def _auto_now(self):
        def work():
            res = optimizer.auto_optimize(self.settings, log=self.set_out, force=True)
            if res.conflicts:
                self.ui(self.warn, conflicts.blocking_message(res.conflicts))
            else:
                self.set_out(f"[OTOMATİK] {res.reason} Uygulanan: {', '.join(res.applied) or 'yok'}")
        if self.settings["dry_run"] or self.ask("Güvenli iyileştirmeler şimdi otomatik uygulanacak. Devam?"):
            self.run_bg(work)

    def _relaunch(self):
        if system.relaunch_as_admin():
            self.destroy()

    def _startup_auto(self):
        def work():
            res = optimizer.auto_optimize(self.settings, log=self.set_out)
            if res.conflicts:
                self.settings["auto_optimize"] = False
                self.ui(lambda: self.set_list.update_item("auto_optimize", checked=False))
                self.ui(self.warn, conflicts.blocking_message(res.conflicts) +
                        "\n\nOtomatik hızlandırma kapatıldı.")
            elif res.ran:
                self.set_out(f"[OTOMATİK] Açılışta çalıştı. Uygulanan: {', '.join(res.applied) or 'yok'}")
        self.run_bg(work)


def run_gui(dry_run: bool = False) -> int:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # keskin yazilar (yuksek DPI)
    except Exception:
        pass
    ctk.set_default_color_theme("blue")
    app = App(dry_run=dry_run)
    app.mainloop()
    return 0
