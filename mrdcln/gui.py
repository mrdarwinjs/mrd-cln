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
from .widgets import CanvasList, Item, _rounded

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
        self._pulse_job = None
        self.is_admin = system.is_admin()      # surec boyunca degismez; her durum guncellemesinde sorgulanmaz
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
        # gorunum modu ve pencere zemini widget'lar olusturulmadan ONCE: sonradan degisirse her sey yeniden cizilir
        ctk.set_appearance_mode(self.pal["mode"])
        self.configure(fg_color=glass.GLASS_BG if self._want_glass() else self.pal["bg"])
        self._build_shell()
        self.apply_theme(self.theme_name, initial=True)
        self.switch_tab(TAB_NAMES[0])
        # Tab gezinmesi gizli sekme sayfalarini atlar (sayfalar titrememek icin yerlesik kalir)
        self.bind_all("<<NextWindow>>", lambda e: self._focus_step(e, True))
        self.bind_all("<<PrevWindow>>", lambda e: self._focus_step(e, False))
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

    # Widget'lar tema renkleriyle OLUSTURULUR (sonradan configure = her biri icin fazladan yeniden cizim).
    def styled(self, cls, parent, role: str, **kw):
        return self.reg(cls(parent, **{**self._style(role), **kw}), role)

    def card(self, parent, **kw) -> ctk.CTkFrame:
        return self.styled(ctk.CTkFrame, parent, "card", corner_radius=14, border_width=1, **kw)

    def label(self, parent, text, role="text", size=13, weight="normal", family=None, **kw) -> ctk.CTkLabel:
        return self.styled(ctk.CTkLabel, parent, role, text=text, font=(family or FONT_TEXT, size, weight),
                           justify="left", anchor="w", **kw)

    def button(self, parent, text, command, kind="primary", **kw) -> ctk.CTkButton:
        return self.styled(ctk.CTkButton, parent, kind, text=text, command=command, height=kw.pop("height", 38),
                           corner_radius=10, font=(FONT_TEXT, 13, "bold"), **kw)

    def make_list(self, parent, on_change=None) -> CanvasList:
        lst = CanvasList(parent, palette=lambda: self.pal, fonts=self.fonts, on_change=on_change,
                         **self._style("card"))
        self.reg(lst, "card")
        self.reg(lst.scroll, "scroll")
        self.lists.append(lst)
        return lst

    def make_log(self, parent, height=140):
        c = self.card(parent)
        box = self.styled(ctk.CTkTextbox, c, "log", height=height, corner_radius=10, font=(FONT_MONO, 12),
                          border_width=0, state="disabled", wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=8)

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
        """Sayfa basligi: sekmenin simgesi (yuvarlak karo) + baslik + aciklama."""
        c = self.card(page)
        c.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        c.grid_columnconfigure(1, weight=1)
        name = next((n for n, fr in self.frames.items() if fr is page), None)
        glyph = dict(TABS).get(name, "")
        if glyph:
            tile = self.styled(ctk.CTkLabel, c, "headicon", text=glyph, font=(FONT_ICON, 20), width=48, height=48,
                               corner_radius=12)
            tile.grid(row=0, column=0, rowspan=2, padx=(18, 0), pady=14, sticky="w")
        padx = (14 if glyph else 20, 20)
        self.label(c, title, size=24, weight="bold", family=FONT_DISPLAY).grid(row=0, column=1, sticky="sw",
                                                                             padx=padx, pady=(14, 0))
        self.label(c, subtitle, role="sub", size=13, wraplength=760).grid(row=1, column=1, sticky="nw", padx=padx,
                                                                         pady=(0, 14))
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
                    self._db_sync_apply_btn()
                    if done:
                        done()
                self.ui(fin)
        threading.Thread(target=runner, daemon=True).start()

    def _db_sync_apply_btn(self) -> None:
        """Mesgul durumu bitince Debloat 'Uygula' dugmesini secime gore yeniden etkinlestirir
        (ozet metnine dokunmaz; son Debloat sonucu ekranda kalir)."""
        btn = getattr(self, "db_btn_apply", None)
        if btn is None or not self.bridge:
            return
        try:
            feats, apps = self._db_selection()
            btn.configure(state="normal" if (feats or apps) and not self.busy else "disabled")
        except Exception:
            pass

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
        self._paint_footer()
        if self.busy and not self._pulse_job:
            self._pulse()

    def _paint_footer(self) -> None:
        """Durum karti renkleri: yesil = hazir, vurgu (yanip soner) = calisiyor."""
        p = self.pal
        self.status_dot.configure(text_color=p["accent"] if self.busy else p["good"])
        if self.is_admin:
            self.badge_admin.configure(text="✔ Yönetici yetkisi", text_color=p["good"])
            self.admin_link.pack_forget()
        else:
            self.badge_admin.configure(text="Standart yetki ·", text_color=p["subtext"])
            self.admin_link.pack(side="left", padx=(4, 0))
        if self.settings["dry_run"]:
            self.badge_dry.configure(fg_color=p["warn"], text_color=p["card"])
            self.badge_dry.pack(anchor="w", padx=12, pady=(0, 10))
        else:
            self.badge_dry.pack_forget()

    def _pulse(self, on: bool = True) -> None:
        if not self.busy:
            self._pulse_job = None
            self._paint_footer()
            return
        p = self.pal
        self.status_dot.configure(text_color=p["accent"] if on else p["box"])
        self._pulse_job = self.after(450, self._pulse, not on)

    def _relaunch_ask(self) -> None:
        if self.ask("Uygulama yönetici olarak yeniden başlatılsın mı?\n\n"
                    "Debloat, onarım ve oturum açılışı görevi yönetici yetkisi gerektirir."):
            self._relaunch()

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

        side = self.styled(ctk.CTkFrame, self, "side", width=230, corner_radius=16, border_width=1)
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

        # --- durum karti: islem durumu, yetki, simulasyon
        foot = self.styled(ctk.CTkFrame, side, "panel", corner_radius=12)
        foot.pack(side="bottom", fill="x", padx=12, pady=12)
        self.foot = foot
        st = ctk.CTkFrame(foot, fg_color="transparent")
        st.pack(fill="x", padx=12, pady=(10, 0))
        self.status_dot = ctk.CTkLabel(st, text="●", font=(FONT_TEXT, 13), width=16, anchor="w")
        self.status_dot.pack(side="left")
        self.status = self.label(st, "Hazır", size=12, weight="bold")
        self.status.pack(side="left", padx=(4, 0))
        ad = ctk.CTkFrame(foot, fg_color="transparent")
        ad.pack(fill="x", padx=12, pady=(2, 10))
        self.badge_admin = self.label(ad, "", role="sub", size=11)
        self.badge_admin.pack(side="left")
        self.admin_link = self.label(ad, "Yükselt ›", role="accent", size=11, weight="bold", cursor="hand2")
        self.admin_link.bind("<Button-1>", lambda e: self._relaunch_ask())
        self.badge_dry = ctk.CTkLabel(foot, text="SİMÜLASYON MODU", font=(FONT_TEXT, 10, "bold"), corner_radius=6,
                                      height=22)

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
        f = self.frames[name]
        # Sayfa ilk ziyarette yerlesir (acilis hizli) ve bir daha gizlenmez: secilen one getirilir.
        # Gizle/goster yapilmadigi icin icerik alani hic bos kalmaz (cam acikken yanip sonme olmaz).
        if not f.grid_info():
            f.grid(row=0, column=0, sticky="nsew")
        f.tkraise()
        # Gizli sayfalar hala yerlesik oldugundan klavye odagi onlarda kalmasin (bkz. _focus_step).
        try:
            cur = self.focus_get()
        except Exception:  # odak tkinter'in tanimadigi bir widget'ta (or. acik menu)
            cur = None
        if cur is not None and not self._focus_allowed(cur):
            self.focus_set()
        self._paint_nav()

    def _focus_allowed(self, w) -> bool:
        """Etkin olmayan (arkada kalan) sekme sayfalarindaki widget'lar odak alamaz."""
        path = str(w)
        for name, f in self.frames.items():
            if name != self.active_tab and path.startswith(str(f) + "."):
                return False
        return True

    def _focus_step(self, event, forward: bool):
        """Tab / Shift+Tab: Tk'nin varsayilan gezinmesi, gizli sayfalardaki widget'lar atlanarak."""
        start = w = event.widget
        if isinstance(w, str):
            try:
                w = self.nametowidget(w)
            except Exception:
                return None  # bilinmeyen widget: Tk'nin kendi davranisina birak
        for _ in range(1000):
            try:
                w = w.tk_focusNext() if forward else w.tk_focusPrev()
            except Exception:
                return "break"
            if w is None or str(w) == str(start):
                break
            if self._focus_allowed(w):
                w.focus_set()
                break
        return "break"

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

    def _style(self, role: str) -> dict:
        """Bir rolun tema renkleri. Hem olusturmada (kurucuya) hem tema degisiminde kullanilir."""
        p = self.pal
        return {
            "card": dict(fg_color=p["card"], border_color=p["border"]),
            "side": dict(fg_color=p["side"], border_color=p["border"]),
            "text": dict(text_color=p["text"]),
            "sub": dict(text_color=p["subtext"]),
            "warn": dict(text_color=p["warn"]),
            "good": dict(text_color=p["good"]),
            "accent": dict(text_color=p["accent_text"]),
            "log": dict(fg_color=p["card2"], text_color=p["text"], scrollbar_button_color=p["box"]),
            "primary": dict(fg_color=p["accent"], text_color="#ffffff", hover_color=p["accent_hover"]),
            "secondary": dict(fg_color=p["card2"], border_width=1, border_color=p["border"], text_color=p["text"],
                              hover_color=p["hover"]),
            "option": dict(fg_color=p["card2"], button_color=p["accent"], button_hover_color=p["accent_hover"],
                           text_color=p["text"]),
            "entry": dict(fg_color=p["card2"], border_color=p["border"], text_color=p["text"]),
            "progress": dict(fg_color=p["card2"], progress_color=p["accent"]),
            "scroll": dict(button_color=p["box"], button_hover_color=p["subtext"]),
            "panel": dict(fg_color=p["card2"]),
            "headicon": dict(fg_color=p["card2"], text_color=p["accent_text"]),
        }.get(role, {})

    def _want_glass(self) -> bool:
        p = self.pal
        return bool(p["glass"] and self.settings.get("glass", True) and glass.supported())

    def apply_theme(self, name: str, initial: bool = False):
        """Temayi uygular. initial=True: widget'lar zaten dogru renklerle olusturuldu, yeniden boyama yok."""
        self.theme_name = name
        p = self.pal
        use_glass = self._want_glass()
        if not initial:
            ctk.set_appearance_mode(p["mode"])
            self._paint_bg(glass.GLASS_BG if use_glass else p["bg"])
            alive = []
            for w, role in self.themed:
                try:
                    if not w.winfo_exists():
                        continue
                except Exception:
                    continue
                alive.append((w, role))
                style = self._style(role)
                if style:
                    w.configure(**style)
            self.themed = alive
            for lst in self.lists:
                lst.render_keep_scroll()
            self._paint_theme_cards()
            self._paint_footer()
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
        self._clean_sizes: dict[str, int] = {}      # son taramada hedef -> bayt
        self._clean_scanned_at = ""
        # --- ozet karti: buyuk boyut + durum + ilerleme + dugmeler
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.clean_total = self.label(top, "—", role="accent", size=34, weight="bold", family=FONT_DISPLAY)
        self.clean_total.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.clean_title = self.label(top, "Henüz taranmadı", size=16, weight="bold")
        self.clean_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.clean_sub = self.label(top, "«Tara» ile ne kadar yer açabileceğinizi görün.", role="sub", size=12,
                                    wraplength=420)
        self.clean_sub.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.clean_btn_clean = self.button(btns, "Temizle", self.do_clean, width=130)
        self.clean_btn_clean.pack(side="right", padx=(8, 0))
        self.clean_btn_scan = self.button(btns, "Tara", self.do_scan, kind="secondary", width=100)
        self.clean_btn_scan.pack(side="right", padx=(8, 0))
        self.clean_btn_all = self.button(btns, "Tümünü seç", self._clean_toggle_all, kind="secondary", width=120)
        self.clean_btn_all.pack(side="right")
        self.clean_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.clean_bar.set(0)

        # --- hedef listesi
        self.clean_list = self.make_list(f, on_change=lambda it: self._save_clean_targets())
        self.clean_list.grid(row=2, column=0, sticky="nsew", pady=10)
        selected = {t.id for t in cleaner.default_targets(self.settings["clean_targets"])}
        self.clean_list.set_items([
            Item(t.id, "check", t.name, sub=t.description + ("  ·  yönetici gerekir" if t.needs_admin else ""),
                 right="taranmadı", checked=t.id in selected)
            for t in cleaner.TARGETS])
        log, self.clean_log, self.clean_out = self.make_log(f, height=100)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)
        self._clean_refresh()

    def _clean_progress(self, on: bool) -> None:
        bar = self.clean_bar
        if on:
            bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            bar.configure(mode="indeterminate")
            bar.start()
        else:
            bar.stop()
            bar.grid_forget()
        state = "disabled" if on else "normal"
        for b in (self.clean_btn_scan, self.clean_btn_clean, self.clean_btn_all):
            b.configure(state=state)

    def _clean_refresh(self) -> None:
        """Secim/tarama degisince ozet karti ve 'tumunu sec' dugmesi guncellenir."""
        items = [i for i in self.clean_list.items if i.kind == "check"]
        sel = [i for i in items if i.checked]
        self.clean_btn_all.configure(text="Hiçbirini seçme" if items and len(sel) == len(items) else "Tümünü seç")
        if not self._clean_sizes:
            self.clean_sub.configure(text=f"{len(sel)}/{len(items)} alan seçili  ·  «Tara» ile ne kadar yer "
                                          f"açabileceğinizi görün.")
            return
        total = sum(self._clean_sizes.get(i.key, 0) for i in sel)
        self.clean_total.configure(text=cleaner.human_size(total), text_color=self.pal["accent_text"])
        self.clean_title.configure(text="temizlenebilir" if total else "Temizlenecek bir şey yok")
        self.clean_sub.configure(text=f"{len(sel)}/{len(items)} alan seçili  ·  son tarama {self._clean_scanned_at}"
                                      f"  ·  yeni dosyalar korunur")

    def _clean_toggle_all(self) -> None:
        items = [i for i in self.clean_list.items if i.kind == "check"]
        target = not all(i.checked for i in items)
        for i in items:
            i.checked = target
        self.clean_list.render_keep_scroll()
        self._save_clean_targets()

    def _save_clean_targets(self):
        self.settings["clean_targets"] = [i.key for i in self.clean_list.checked()]
        self._clean_refresh()

    def _selected_targets(self):
        return cleaner.default_targets([i.key for i in self.clean_list.checked()])

    def _show_sizes(self, results, before: Optional[dict] = None, cleaned: Optional[set] = None):
        """Tarama sonucunu satirlara yazar. before verilirse (temizlik sonrasi) acilan yer yesil gosterilir;
        cleaned verilirse yalnizca o hedefler 'temizlendi' olarak isaretlenir."""
        from datetime import datetime
        self._clean_scanned_at = f"{datetime.now():%H:%M}"
        for r in results:
            it = self.clean_list.get(r.target.id)
            if not it:
                continue
            size = r.bytes if r.available else 0
            self._clean_sizes[r.target.id] = size
            freed = (before or {}).get(r.target.id, 0) - size
            if before is not None and freed > 0 and (cleaned is None or r.target.id in cleaned):
                it.right, it.tone = f"✔ {cleaner.human_size(freed)} temizlendi", "good"
            elif not r.available:
                it.right, it.tone = (r.reason or "yok")[:40], "muted"
            else:
                it.right = cleaner.human_size(r.bytes) if r.bytes else "boş"
                it.tone = "warn" if r.bytes >= 500 * 1024 * 1024 else "normal"
        self.clean_list.render_keep_scroll()
        self._clean_refresh()

    def do_scan(self):
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        holder = {}

        def work():
            self.clean_out("» Taranıyor…")
            holder["res"] = cleaner.scan(list(cleaner.TARGETS))

        def done():
            self._clean_progress(False)
            if "res" in holder:
                self._show_sizes(holder["res"])
                sel = {i.key for i in self.clean_list.checked()}
                total = sum(self._clean_sizes.get(k, 0) for k in sel)
                self.clean_out(f"Seçili alanlarda temizlenebilir: ~{cleaner.human_size(total)}")
            else:
                self.clean_title.configure(text="Tarama tamamlanamadı")
                self.clean_sub.configure(text="Bir hata oluştu; ayrıntılar aşağıdaki kayıtta. «Tara» ile yeniden "
                                              "deneyin.")

        self.clean_title.configure(text="Taranıyor…")
        self._clean_progress(True)
        self.run_bg(work, done)

    def do_clean(self):
        targets = self._selected_targets()
        if not targets:
            self.info("Temizlenecek bir alan seçin.")
            return
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        if any(t.id == "recycle_bin" for t in targets) and not self.settings["dry_run"]:
            if not self.ask("Geri Dönüşüm Kutusu kalıcı olarak boşaltılacak. Emin misiniz?"):
                return
        before = dict(self._clean_sizes)
        holder = {}

        def work():
            self.clean_out("» Temizlik başladı…")
            holder["report"] = cleaner.clean(targets, dry_run=self.settings["dry_run"],
                                             min_age_hours=self.settings["min_file_age_hours"], log=self.clean_out)
            holder["res"] = cleaner.scan(list(cleaner.TARGETS))

        def done():
            self._clean_progress(False)
            if "res" in holder:
                self._show_sizes(holder["res"], before=None if self.settings["dry_run"] else before,
                                 cleaned={t.id for t in targets})
            rep = holder.get("report")
            if rep is not None:
                self._clean_show_report(rep)
            else:
                self.clean_title.configure(text="Temizlik tamamlanamadı")
                self.clean_sub.configure(text="Bir hata oluştu; ayrıntılar aşağıdaki kayıtta.")

        self.clean_title.configure(text="Temizleniyor…")
        self._clean_progress(True)
        self.run_bg(work, done)

    def _clean_show_report(self, rep) -> None:
        p = self.pal
        if rep.dry_run:
            self.clean_total.configure(text=cleaner.human_size(rep.bytes), text_color=p["warn"])
            self.clean_title.configure(text="simülasyon: temizlenecekti")
        else:
            self.clean_total.configure(text=cleaner.human_size(rep.bytes), text_color=p["good"])
            self.clean_title.configure(text="temizlendi" if rep.bytes else "Temizlenecek bir şey yoktu")
        extra = f"  ·  {rep.skipped} atlandı (kullanımda/yeni)" if rep.skipped else ""
        self.clean_sub.configure(text=f"{rep.files} dosya{extra}")

    # =============================================================== HIZLANDIR
    def _page_speed(self, f):
        self.page_header(f, "PC Hızlandırma", "Sisteminizi salt okunur analiz eder ve size özel öneriler sunar.")
        # --- ozet karti: sistem puani + durum + ilerleme + dugmeler
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.speed_score = self.label(top, "—", role="accent", size=34, weight="bold", family=FONT_DISPLAY)
        self.speed_score.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.speed_title = self.label(top, "Henüz analiz edilmedi", size=16, weight="bold")
        self.speed_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.speed_summary = self.label(top, "«Analiz et» sisteminizi salt okunur inceler; hiçbir şey değiştirmez.",
                                        role="sub", size=12, wraplength=420)
        self.speed_summary.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.speed_btn_safe = self.button(btns, "Güvenli önerileri uygula", self.do_apply_safe, kind="secondary",
                                          width=200)
        self.speed_btn_safe.pack(side="right", padx=(8, 0))
        self.speed_btn_analyze = self.button(btns, "Analiz et", self.do_analyze, width=120)
        self.speed_btn_analyze.pack(side="right")
        self.speed_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.speed_bar.set(0)

        # --- istatistik kutucuklari (analizden sonra dolar)
        tiles = ctk.CTkFrame(f, fg_color="transparent")
        tiles.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.speed_tiles: dict[str, tuple] = {}
        for col, (key, caption) in enumerate((("ram", "RAM kullanımı"), ("disk", "Boş disk"),
                                              ("junk", "Gereksiz dosya"), ("startup", "Başlangıç uygulaması"),
                                              ("uptime", "Açık kalma süresi"))):
            tiles.grid_columnconfigure(col, weight=1, uniform="tile")
            t = self.card(tiles)
            t.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 5, 0 if col == 4 else 5))
            val = self.label(t, "—", size=20, weight="bold", family=FONT_DISPLAY)
            val.pack(anchor="w", padx=14, pady=(10, 0))
            cap = self.label(t, caption, role="sub", size=11)
            cap.pack(anchor="w", padx=14, pady=(0, 10))
            self.speed_tiles[key] = (val, cap)

        self.sugg_list = self.make_list(f)
        self.sugg_list.grid(row=3, column=0, sticky="nsew", pady=10)
        self.sugg_list.set_items([Item("hint", "text", "Önerileri görmek için «Analiz et»e basın.", tone="muted")])
        self.suggestions: list[optimizer.Suggestion] = []
        self._applied_suggs: set[int] = set()       # id(Suggestion): basariyla uygulananlar (tekrar uygulanmaz)
        log, self.speed_log, self.speed_out = self.make_log(f, height=90)
        log.grid(row=4, column=0, sticky="nsew")
        f.grid_rowconfigure(3, weight=4)
        f.grid_rowconfigure(4, weight=1)

    def _speed_progress(self, on: bool) -> None:
        bar = self.speed_bar
        if on:
            bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            bar.configure(mode="indeterminate")
            bar.start()
        else:
            bar.stop()
            bar.grid_forget()
        for b in (self.speed_btn_analyze, self.speed_btn_safe):
            b.configure(state="disabled" if on else "normal")

    @staticmethod
    def speed_score_of(suggs) -> int:
        """Basit sistem puani: 100'den etkiye gore duser (Yuksek 25, Orta 10, Dusuk 4)."""
        cost = {"Yüksek": 25, "Orta": 10, "Düşük": 4}
        return max(0, 100 - sum(cost.get(s.impact, 0) for s in suggs if s.action))

    def _speed_tile(self, key: str, value: str, caption: Optional[str] = None, bad: bool = False) -> None:
        val, cap = self.speed_tiles[key]
        val.configure(text=value, text_color=self.pal["warn"] if bad else self.pal["text"])
        if caption:
            cap.configure(text=caption)

    def do_analyze(self):
        holder = {}

        def work():
            self.speed_out("» Sistem analiz ediliyor (salt okunur)…")
            snap = optimizer.collect_snapshot(self.settings)
            holder.update(snap=snap, sugg=optimizer.suggest(snap), conf=conflicts.detect())
            self.speed_out("Analiz tamamlandı.")

        def done():
            self._speed_progress(False)
            if "snap" in holder:
                self._render_suggestions(holder["snap"], holder["sugg"], holder["conf"])
            else:
                self.speed_title.configure(text="Analiz tamamlanamadı")
                self.speed_summary.configure(text="Bir hata oluştu; ayrıntılar aşağıdaki kayıtta. «Analiz et» ile "
                                                  "yeniden deneyin.")

        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        self.speed_title.configure(text="Analiz ediliyor…")
        self.speed_summary.configure(text="RAM, disk, başlangıç uygulamaları ve güç planı inceleniyor.")
        self._speed_progress(True)
        self.run_bg(work, done)

    def _render_suggestions(self, snap, suggs, found):
        from datetime import datetime
        self.suggestions = suggs
        self._applied_suggs: set[int] = set()      # yeni analiz: uygulanmis takibi sifirlanir
        p = self.pal
        plan = optimizer.POWER_NAMES.get(snap.power_scheme or "", "özel")

        # puan ve ozet
        score = self.speed_score_of(suggs)
        tone = p["good"] if score >= 80 else (p["warn"] if score < 50 else p["accent_text"])
        self.speed_score.configure(text=str(score), text_color=tone)
        self.speed_title.configure(text="Sistem iyi durumda" if score >= 80 else
                                   ("İyileştirme önerilir" if score >= 50 else "Bakım gerekiyor"))
        counts = {lvl: sum(1 for s in suggs if s.impact == lvl) for lvl in ("Yüksek", "Orta", "Düşük")}
        parts = [f"{n} {lvl.lower()}" for lvl, n in counts.items() if n]
        safe_n = sum(1 for s in suggs if s.auto_safe)
        self.speed_summary.configure(
            text=f"100 üzerinden  ·  {', '.join(parts) + ' etkili öneri' if parts else 'öneri yok'}"
                 f"{f'  ·  {safe_n} otomatik' if safe_n else ''}  ·  güç: {plan}  ·  {datetime.now():%H:%M}")

        # istatistik kutucuklari
        gb = 1024 ** 3
        self._speed_tile("ram", f"%{snap.ram_used_pct:.0f}",
                         f"RAM kullanımı · {snap.ram_total / gb:.0f} GB" if snap.ram_total else None,
                         bad=snap.ram_used_pct >= 85)
        self._speed_tile("disk", f"%{snap.disk_free_pct:.0f}" if snap.disk_total else "—",
                         f"Boş disk · {snap.disk_free / gb:.0f} GB" if snap.disk_total else None,
                         bad=bool(snap.disk_total) and snap.disk_free_pct < 15)
        self._speed_tile("junk", cleaner.human_size(snap.junk_bytes), bad=snap.junk_bytes >= gb)
        self._speed_tile("startup", str(snap.startup_count), bad=snap.startup_count > 10)
        self._speed_tile("uptime", f"{snap.uptime_hours:.0f} sa" if snap.uptime_hours < 48
                         else f"{snap.uptime_hours / 24:.0f} gün", bad=snap.uptime_hours >= 72)

        # oneriler: etkiye gore gruplanir
        items: list[Item] = []
        if found:
            items.append(Item("conf", "text", "⚠ Çakışan optimizasyon programı: " +
                              ", ".join(sorted({x.program for x in found})) +
                              ". Önerileri tek tek uygulayabilirsiniz; otomatik hızlandırma engellenir.", tone="warn"))
        if not suggs:
            items.append(Item("ok", "text", "✓ Sisteminiz iyi durumda, önerilecek bir şey bulunamadı.", tone="good"))
        heads = {"Yüksek": ("Yüksek etki", "En çok fark yaratacak iyileştirmeler."),
                 "Orta": ("Orta etki", ""), "Düşük": ("Düşük etki", "")}
        for lvl in ("Yüksek", "Orta", "Düşük"):
            group = [(i, s) for i, s in enumerate(suggs) if s.impact == lvl]
            if not group:
                continue
            title, sub = heads[lvl]
            items.append(Item(f"hdr_{lvl}", "header", f"{title}  ·  {len(group)}", sub=sub))
            for i, s in group:
                tag = "  ·  otomatik uygulanabilir" if s.auto_safe else ""
                label = "Aç" if (s.action or "").startswith("open") else "Uygula"
                items.append(Item(f"s{i}", "action", s.title, sub=s.detail + tag,
                                  right="güvenli" if s.auto_safe else "",
                                  tone="warn" if s.impact == "Yüksek" else "normal",
                                  action=label if s.action else "",
                                  callback=(lambda it, x=s: self.do_apply([x])) if s.action else None,
                                  data={"sugg": s}))
        # bilinmeyen etki seviyeleri de kaybolmasin
        for i, s in enumerate(suggs):
            if s.impact not in heads:
                items.append(Item(f"s{i}", "action", s.title, sub=s.detail, right=f"{s.impact} etki",
                                  action="Uygula" if s.action else "", data={"sugg": s},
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

        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
        results: dict[int, bool] = {}

        def work():
            for s in suggs:
                self.speed_out(f"» {s.title}")
                results[id(s)] = bool(optimizer.apply_suggestion(s, settings=self.settings, log=self.speed_out,
                                                                 bridge=self.bridge))
            self.speed_out("[BİTTİ]")

        def done():
            self._speed_progress(False)
            self._speed_mark_applied(results)

        self._speed_progress(True)
        self.run_bg(work, done)

    def _speed_mark_applied(self, results: dict) -> None:
        """Uygulanan onerilerin satirlari: yesil ✔ (simulasyonda 'simülasyon'), basarisiz: uyari."""
        dry = self.settings["dry_run"]
        for it in self.sugg_list.items:
            s = it.data.get("sugg") if it.data else None
            if s is None or id(s) not in results or (s.action or "").startswith("open"):
                continue
            if results[id(s)]:
                it.right, it.tone = ("simülasyon" if dry else "✔ uygulandı"), ("muted" if dry else "good")
                if not dry:
                    it.action, it.callback = "", None
                    self._applied_suggs.add(id(s))
            else:
                it.right, it.tone = "✖ uygulanamadı", "warn"
        self.sugg_list.render_keep_scroll()

    def do_apply_safe(self):
        safe = [s for s in self.suggestions if s.auto_safe and id(s) not in self._applied_suggs]
        if not safe and any(s.auto_safe for s in self.suggestions):
            self.info("Otomatik uygulanabilir önerilerin hepsi zaten uygulandı.")
            return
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
        build = system.windows_build()
        cats = [(cid, lbl) for cid, lbl in self.bridge.categories if self.bridge.features_in(cid, build)
                or any(g.category_id == cid for g in self.bridge.groups.values())]

        # --- ozet karti: secili degisiklik sayisi + on ayarlar (bolumlu) + belirgin Uygula
        top = self.card(f)
        top.grid(row=1, column=0, columnspan=2, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.db_count = self.label(top, "0", role="accent", size=34, weight="bold", family=FONT_DISPLAY)
        self.db_count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.db_title = self.label(top, "Henüz seçim yok", size=16, weight="bold")
        self.db_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.db_sub = self.label(top, "Bir ön ayar seçin veya listeden tek tek işaretleyin.", role="sub", size=12,
                                 wraplength=380)
        self.db_sub.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        seg = self.styled(ctk.CTkFrame, btns, "panel", corner_radius=12)
        seg.pack(side="left", padx=(0, 10))
        for text, cmd in (("Önerilen", self._db_select_defaults), ("Performans", self._db_select_perf),
                          ("Temizle", self._db_clear)):
            self.button(seg, text, cmd, kind="secondary", width=96, height=32).pack(side="left", padx=3, pady=3)
        self.db_btn_apply = self.button(btns, "Uygula", self._db_apply, width=130, height=40)
        self.db_btn_apply.pack(side="left")
        self.db_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.db_bar.set(0)

        # --- kategori gezintisi: tek tuval (14 ayri dugmeden cok daha hizli), sagda secili sayisi
        nav = ctk.CTkFrame(f, fg_color="transparent", width=236)
        nav.grid(row=2, column=0, rowspan=2, sticky="nsw", padx=(0, 10), pady=(10, 0))
        nav.grid_propagate(False)
        nav.grid_rowconfigure(0, weight=1)
        nav.grid_columnconfigure(0, weight=1)
        self.db_nav = self.make_list(nav, on_change=self._db_nav_changed)
        self.db_nav.grid(row=0, column=0, sticky="nsew")
        self.db_nav.set_items([Item("nav_hdr", "header", "Kategoriler")] +
                              [Item(f"nav:{cid}", "radio", lbl, group="nav", checked=i == 0)
                               for i, (cid, lbl) in enumerate(cats)] +
                              [Item("nav:__apps__", "radio", "Uygulamalar", group="nav")])
        self.button(nav, "Orijinal Win11Debloat ›", self._db_original_gui, kind="secondary", height=34).grid(
            row=1, column=0, sticky="ew", pady=(8, 0))

        self.db_stack = ctk.CTkFrame(f, fg_color="transparent")
        self.db_stack.grid(row=2, column=1, sticky="nsew", pady=10)
        self.db_stack.grid_columnconfigure(0, weight=1)
        self.db_stack.grid_rowconfigure(0, weight=1)

        # --- ozellik listesi (tek tuval)
        self.db_list = self.make_list(self.db_stack, on_change=self._db_refresh)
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
                                  data={"feature": None, "cat": cid}))
                for fid, l in opts:
                    items.append(Item(f"{g.id}:{fid}", "radio", l, group=g.id, data={"feature": fid, "cat": cid}))
            for feat in self.bridge.features_in(cid, build):
                if feat.group_id:
                    continue
                tags = (["RİSKLİ"] if feat.risky else []) + (["yeniden başlatma"] if feat.requires_reboot else [])
                items.append(Item(feat.id, "check", feat.label,
                                  sub=("⚠ " + debloat.RISKY_FEATURES[feat.id]) if feat.risky else "",
                                  right="  ·  ".join(tags),
                                  tone="warn" if feat.risky else "normal", data={"feature": feat.id, "cat": cid}))
        self.db_list.set_items(items)
        self.db_list.grid(row=0, column=0, sticky="nsew")

        # --- uygulama paneli
        self.db_apps_panel = ctk.CTkFrame(self.db_stack, fg_color="transparent")
        self.db_apps_panel.grid_columnconfigure(0, weight=1)
        self.db_apps_panel.grid_rowconfigure(1, weight=1)
        sb = ctk.CTkFrame(self.db_apps_panel, fg_color="transparent")
        sb.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.db_search = self.styled(ctk.CTkEntry, sb, "entry", placeholder_text="Uygulama ara…", height=36,
                                     corner_radius=10, font=(FONT_TEXT, 13))
        self.db_search.pack(side="left", fill="x", expand=True)
        self.db_search.bind("<KeyRelease>", lambda e: self._db_filter_apps())
        self.button(sb, "Önerilen uygulamalar", self._db_select_default_apps, kind="secondary", width=180).pack(
            side="left", padx=(8, 0))
        self.db_app_state: dict[str, bool] = {"pkg:RemoveGamingApps": False, "pkg:RemoveHPApps": False}
        self.db_apps_list = self.make_list(self.db_apps_panel, on_change=self._db_app_changed)
        self.db_apps_list.grid(row=1, column=0, sticky="nsew")
        self._db_filter_apps()

        log, self.db_log, self.db_out = self.make_log(f, height=80)
        log.grid(row=3, column=1, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)
        self._db_view = "features"
        self._db_refresh()

    # ozet karti ve kategori sayaclari
    def _db_refresh(self, _it=None):
        """Secim degisince: buyuk sayac, ozet satiri, Uygula dugmesi ve kategori basina secili sayisi."""
        feats, apps = self._db_selection()
        b, p = self.bridge, self.pal
        n = len(feats) + len(apps)
        risky = sum(1 for x in feats if x in b.features and b.features[x].risky)
        reboot = any(b.features[x].requires_reboot for x in feats if x in b.features)
        self.db_count.configure(text=str(n), text_color=p["accent_text"] if n else p["subtext"])
        if n:
            self.db_title.configure(text="değişiklik seçildi")
            parts = [f"{len(feats)} ayar"] + ([f"{len(apps)} uygulama kaldırılacak"] if apps else [])
            if reboot:
                parts.append("yeniden başlatma gerekir")
            if risky:
                parts.append(f"⚠ {risky} riskli ayar")
            self.db_sub.configure(text="  ·  ".join(parts), text_color=p["warn"] if risky else p["subtext"])
        else:
            self.db_title.configure(text="Henüz seçim yok")
            self.db_sub.configure(text="Bir ön ayar seçin veya listeden tek tek işaretleyin.", text_color=p["subtext"])
        self.db_btn_apply.configure(state="normal" if n and not self.busy else "disabled")
        per: dict[str, int] = {}
        for it in self.db_list.items:
            if it.checked and it.kind in ("check", "radio") and it.data.get("feature"):
                per[it.data.get("cat", "")] = per.get(it.data.get("cat", ""), 0) + 1
        per["__apps__"] = len(apps) + sum(1 for k, v in self.db_app_state.items() if v and k.startswith("pkg:"))
        for it in self.db_nav.items:
            if it.key.startswith("nav:"):
                c = per.get(it.key[4:], 0)
                it.right = str(c) if c else ""
        self.db_nav.render_keep_scroll()

    def _db_nav_changed(self, it: Item):
        if it.key.startswith("nav:"):
            self._db_show(it.key[4:])

    def _db_mark_nav(self, cid: str):
        for it in self.db_nav.items:
            if it.kind == "radio":
                it.checked = it.key == f"nav:{cid}"
        self.db_nav.render_keep_scroll()

    def _db_show(self, cid):
        self._db_mark_nav(cid)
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
            first = next((it.key[4:] for it in self.db_nav.items if it.key.startswith("nav:")), "")
            self._db_show(first)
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
        self._db_refresh()

    def _db_select_default_apps(self):
        for aid, a in self.bridge.apps.items():
            self.db_app_state[aid] = a.selected_by_default and a.recommendation == "safe"
        self._db_filter_apps()
        self._db_refresh()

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
        self._db_refresh()

    def _db_select_defaults(self):
        self._db_set(self.bridge.defaults)

    def _db_select_perf(self):
        self._db_set(self.bridge.performance_preset())

    def _db_clear(self):
        self._db_set([])
        for k in self.db_app_state:
            self.db_app_state[k] = False
        self._db_filter_apps()
        self._db_refresh()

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
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return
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
        holder: dict = {}

        def work():
            holder["rc"] = rc = debloat.run(b, feats, apps, restore_point=self.settings["create_restore_point"],
                                            dry_run=dry, log=self.db_out)
            self.db_out(f"[BİTTİ] Çıkış kodu: {rc}")

        self.db_btn_apply.configure(state="disabled")
        self.db_title.configure(text="uygulanıyor…")
        self.db_sub.configure(text="Win11Debloat çalışıyor; ayrıntılar aşağıdaki kayıtta.", text_color=self.pal["subtext"])
        self._db_progress(True)
        self.run_bg(work, done=lambda: self._db_finish(holder.get("rc", -1), dry))

    def _db_progress(self, on: bool):
        if on:
            self.db_bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            self.db_bar.configure(mode="indeterminate")
            self.db_bar.start()
        else:
            self.db_bar.stop()
            self.db_bar.grid_forget()

    def _db_finish(self, rc, dry: bool):
        self._db_progress(False)
        self._db_refresh()
        p = self.pal
        if rc == 0:
            self.db_title.configure(text="simülasyon tamamlandı" if dry else "değişiklik uygulandı")
            self.db_sub.configure(text="✔ Win11Debloat başarıyla tamamlandı. Bazı ayarlar için yeniden başlatın.",
                                  text_color=p["good"])
        else:
            self.db_title.configure(text="uygulama tamamlanamadı")
            self.db_sub.configure(text=f"✖ Çıkış kodu {maintenance.rc_text(rc)}. Ayrıntılar aşağıdaki kayıtta.",
                                  text_color=p["warn"])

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
        # --- durum karti: calisan arac + belirsiz ilerleme + son sonuc
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.rep_icon = self.label(top, "✚", role="accent", size=30, weight="bold", family=FONT_DISPLAY, width=48)
        self.rep_icon.grid(row=0, column=0, rowspan=2, padx=(20, 12), pady=12, sticky="w")
        self.rep_title = self.label(top, "Onarıma hazır", size=16, weight="bold")
        self.rep_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.rep_sub = self.label(top, "Önerilen sıra: önce DISM onarımı, ardından SFC taraması. "
                                       "Araçlar hiçbir dosyayı silmez.", role="sub", size=12, wraplength=600)
        self.rep_sub.grid(row=1, column=1, sticky="nw", pady=(0, 14))
        if not self.is_admin:
            self.button(top, "Yönetici olarak aç", self._relaunch_ask, kind="secondary", width=160).grid(
                row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.rep_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.rep_bar.set(0)

        lst = self.make_list(f)
        lst.grid(row=2, column=0, sticky="nsew", pady=10)
        self.rep_list = lst
        adm = "" if self.is_admin else "  ·  yönetici gerekir"
        tools = [
            ("dism_fix", "DISM onarımı", "Windows görüntüsünü Windows Update üzerinden onarır. SFC'den önce önerilir.",
             "15–30 dk", lambda it: self._repair(maintenance.DISM_RESTORE_CMD, "DISM onarımı", it.key)),
            ("sfc", "SFC taraması", "Korunan sistem dosyalarını denetler, bozuk olanları orijinalleriyle değiştirir.",
             "10–20 dk", lambda it: self._repair(maintenance.SFC_CMD, "SFC taraması", it.key)),
            ("dism_scan", "DISM sağlık taraması", "Windows görüntüsünde bozulma olup olmadığını yalnızca denetler.",
             "5–10 dk", lambda it: self._repair(maintenance.DISM_CHECK_CMD, "DISM sağlık taraması", it.key)),
        ]
        restore = [
            ("rp", "Geri yükleme noktası oluştur", "Şimdiki sistem durumunu kaydeder; sorun olursa geri dönersiniz.",
             "~1 dk", lambda it: self._restore_point()),
        ]
        items = [Item("hdr_fix", "header", "Tarama ve onarım", sub="Windows'un kendi araçları; sonuç aşağıdaki "
                                                                     "kayıtta ve satırın sağında görünür.")]
        items += [Item(k, "action", t, sub=d + adm, right=f"⏱ {dur}", action="Çalıştır", callback=cb)
                  for k, t, d, dur, cb in tools]
        items += [Item("hdr_restore", "header", "Geri yükleme")]
        items += [Item(k, "action", t, sub=d + adm, right=f"⏱ {dur}", action="Oluştur", callback=cb)
                  for k, t, d, dur, cb in restore]
        items += [Item("rstrui", "action", "Sistem Geri Yükleme", sub="Önceki bir geri yükleme noktasına dönün "
                                                                       "(Windows sihirbazı açılır).",
                       action="Aç", callback=lambda it: system.open_target("rstrui.exe"))]
        lst.set_items(items)
        log, self.repair_log, self.repair_out = self.make_log(f, height=80)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)

    def _rep_status(self, icon: str, title: str, sub: str, tone: str = "accent", running: bool = False):
        p = self.pal
        self.rep_icon.configure(text=icon, text_color={"good": p["good"], "warn": p["warn"]}.get(tone, p["accent_text"]))
        self.rep_title.configure(text=title)
        self.rep_sub.configure(text=sub)
        if running:
            self.rep_bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 14))
            self.rep_bar.configure(mode="indeterminate")
            self.rep_bar.start()
        else:
            self.rep_bar.stop()
            self.rep_bar.grid_forget()

    def _rep_result(self, key: str, title: str, ok: bool, detail: str):
        """Bitis: durum karti + satirin sagindaki sonuc etiketi."""
        if ok:
            self._rep_status("✔", f"{title} tamamlandı", detail, tone="good")
        else:
            self._rep_status("✖", f"{title} başarısız", detail, tone="warn")
        it = self.rep_list.get(key)
        if it:
            it.right, it.tone = ("✔ tamam" if ok else "✖ hata"), ("good" if ok else "warn")
            self.rep_list.render_keep_scroll()

    def _rep_start(self, key: str, title: str) -> bool:
        if self.busy:
            self.warn("Başka bir işlem devam ediyor, lütfen bekleyin.")
            return False
        self._rep_status("⟳", f"Çalışıyor: {title}", "Bu işlem uzun sürebilir; pencereyi kapatmayın.", running=True)
        it = self.rep_list.get(key)
        if it:
            it.right, it.tone = "⟳ çalışıyor…", "normal"
            self.rep_list.render_keep_scroll()
        return True

    def _repair(self, cmd, title: str = "Onarım", key: str = ""):
        if not self.need_admin("Onarım"):
            return
        if not self._rep_start(key, title):
            return
        holder: dict = {}

        def work():
            holder["rc"] = rc = maintenance.run_repair(cmd, self.repair_out)
            self.repair_out(f"[BİTTİ] Çıkış kodu: {rc}")

        def done():
            rc = holder.get("rc", -1)
            self._rep_result(key, title, rc == 0, "✔ Sorun bulunmadı veya onarıldı; ayrıntılar kayıtta." if rc == 0
                             else f"✖ Çıkış kodu {maintenance.rc_text(rc)}. Ayrıntılar aşağıdaki kayıtta.")
        self.run_bg(work, done=done)

    def _restore_point(self):
        if not self.need_admin("Geri yükleme noktası"):
            return
        if not self._rep_start("rp", "Geri yükleme noktası"):
            return
        holder: dict = {}

        def work():
            holder["ok"] = debloat.create_restore_point("mrd-cln manuel", self.repair_out)

        self.run_bg(work, done=lambda: self._rep_result(
            "rp", "Geri yükleme noktası", bool(holder.get("ok")),
            "Sistem durumu kaydedildi." if holder.get("ok") else "Oluşturulamadı; Sistem Koruması açık mı?"))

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
        self.upd_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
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
        self.page_header(f, "Görünüm", "Bir temaya tıklayın; anında uygulanır ve kaydedilir.")
        # --- tema onizleme kartlari: her biri temanin KENDI renkleriyle cizilmis mini pencere
        box = self.card(f)
        box.grid(row=1, column=0, sticky="ew")
        hdr = ctk.CTkFrame(box, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(14, 2))
        self.label(hdr, "TEMA", role="accent", size=12, weight="bold").pack(side="left")
        self.theme_hint = self.label(hdr, "", role="sub", size=11)
        self.theme_hint.pack(side="right")
        grid = ctk.CTkFrame(box, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(2, 12))
        self._theme_cards: dict[str, dict] = {}
        cols = 3
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1, uniform="theme")
        for i, (name, tp) in enumerate(THEMES.items()):
            p = self.pal
            card = ctk.CTkFrame(grid, corner_radius=12, border_width=2, fg_color=p["card2"], border_color=p["border"])
            card.grid(row=i // cols, column=i % cols, sticky="ew", padx=6, pady=6)
            cv = ctk.CTkCanvas(card, height=96, highlightthickness=0, bd=0, bg=tp["bg"], cursor="hand2")
            cv.pack(fill="x", padx=10, pady=(10, 6))
            cv.bind("<Configure>", lambda e, c=cv, t=tp: self._draw_theme_mock(c, t))
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=12)
            nm = self.label(row, name, size=13, weight="bold")
            nm.pack(side="left")
            mark = ctk.CTkLabel(row, text="", font=(FONT_TEXT, 11, "bold"))
            mark.pack(side="right")
            sub = self.label(card, "Koyu · cam destekli" if tp["glass"] else "Açık · düz arka plan", role="sub",
                             size=11)
            sub.pack(anchor="w", padx=12, pady=(0, 10))
            for w in (card, cv, row, nm, mark, sub):
                w.bind("<Button-1>", lambda e, n=name: self._pick_theme(n))
                w.bind("<Enter>", lambda e, n=name: self._theme_card_hover(n, True), add="+")
                w.bind("<Leave>", lambda e, n=name: self._theme_card_hover(n, False), add="+")
                w.configure(cursor="hand2")
            self._theme_cards[name] = {"card": card, "mark": mark}
        # tema degisince (apply_theme listeleri yeniden cizer) kartlar da yeniden boyanir
        self._paint_theme_cards()

        # --- efektler
        self.theme_list = self.make_list(f)  # tek oge (cam efekti) kendi callback'iyle calisir
        self.theme_list.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        support = "" if glass.supported() else "  (Bu Windows sürümünde desteklenmiyor: Windows 11 22H2+ gerekir.)"
        self.theme_list.set_items([
            Item("hdr_fx", "header", "Efektler"),
            Item("glass", "toggle", "Cam efekti (acrylic)",
                 sub="Kartların arasındaki boşluklar bulanık cam olur. Yalnızca koyu temalarda; kapatırsanız düz "
                     "renk kullanılır." + support,
                 checked=bool(self.settings.get("glass", True)), enabled=glass.supported(),
                 callback=self._toggle_glass)])
        f.grid_rowconfigure(2, weight=1)

    @staticmethod
    def _draw_theme_mock(cv, t: dict) -> None:
        """Temanin kendi renkleriyle kucuk bir pencere taslagi: kenar cubugu, baslik karti, liste."""
        cv.delete("all")
        w, h = max(cv.winfo_width(), 120), max(cv.winfo_height(), 60)

        def rr(x0, y0, x1, y1, r, **kw):
            _rounded(cv, x0, y0, x1, y1, r, **kw)

        sx = int(w * 0.27)
        rr(5, 5, sx, h - 5, 7, fill=t["side"], outline=t["border"])
        cv.create_line(12, 15, sx - 16, 15, fill=t["accent_text"], width=3, capstyle="round")
        rr(10, 26, sx - 6, 38, 4, fill=t["accent"], outline="")
        for k in range(3):
            yy = 47 + k * 10
            cv.create_line(14, yy, sx - 18 - k * 6, yy, fill=t["subtext"], width=2, capstyle="round")
        cx = sx + 6
        rr(cx, 5, w - 5, 27, 6, fill=t["card"], outline=t["border"])
        cv.create_line(cx + 8, 13, cx + 8 + (w - cx) * 0.35, 13, fill=t["text"], width=3, capstyle="round")
        cv.create_line(cx + 8, 20, cx + 8 + (w - cx) * 0.55, 20, fill=t["subtext"], width=2, capstyle="round")
        rr(cx, 32, w - 5, h - 5, 6, fill=t["card"], outline=t["border"])
        for k in range(3):
            yy = 44 + k * 15
            if yy > h - 12:
                break
            rr(cx + 8, yy - 4, cx + 16, yy + 4, 2, fill=t["accent"] if k != 1 else t["card"],
               outline=t["accent"] if k != 1 else t["box"])
            cv.create_line(cx + 22, yy, cx + 22 + (w - cx) * (0.45 - k * 0.08), yy, fill=t["text"], width=2,
                           capstyle="round")
        rr(w - 30, 39, w - 12, 49, 5, fill=t["accent"], outline="")
        cv.create_oval(w - 19, 40, w - 13, 48, fill="#ffffff", outline="")

    def _paint_theme_cards(self) -> None:
        if not getattr(self, "_theme_cards", None):
            return
        p = self.pal
        for name, parts in self._theme_cards.items():
            on = name == self.theme_name
            parts["card"].configure(fg_color=p["card2"], border_color=p["accent"] if on else p["border"])
            parts["mark"].configure(text="✓ Seçili" if on else "", text_color=p["accent_text"])
        self.theme_hint.configure(text=f"Etkin tema: {self.theme_name}")

    def _theme_card_hover(self, name: str, inside: bool) -> None:
        if name == self.theme_name:
            return
        p = self.pal
        self._theme_cards[name]["card"].configure(border_color=p["box"] if inside else p["border"])

    def _pick_theme(self, name: str) -> None:
        if name != self.theme_name:
            self._set_theme(name)

    def _set_theme(self, name):
        self.settings["theme"] = name
        self.apply_theme(name)  # initial=False: tema kartlarini da yeniden boyar

    def _toggle_glass(self, it, value):
        self.settings["glass"] = bool(value)
        self.after(10, lambda: self.apply_theme(self.theme_name))
        return True

    # ================================================================= AYARLAR
    AUTO_SUB = ("Uygulama açıldığında güvenli iyileştirmeleri uygular. Başka bir optimizasyon programı kurulu "
                "veya çalışıyorsa izin verilmez.")

    INTERVALS = [("6 saatte bir", 6), ("12 saatte bir", 12), ("Günde bir", 24), ("3 günde bir", 72),
                 ("Haftada bir", 168)]
    FILE_AGES = [("1 saatten eski", 1), ("6 saatten eski", 6), ("24 saatten eski", 24), ("3 günden eski", 72),
                 ("1 haftadan eski", 168)]

    def _choice_label(self, options, value, default):
        return next((lbl for lbl, v in options if v == value), default)

    def _page_settings(self, f):
        self.page_header(f, "Ayarlar", "Otomatik hızlandırma, güvenlik ve uygulama tercihleri. "
                                       "Değişiklikler anında kaydedilir.")
        self.set_list = self.make_list(f)
        self.set_list.grid(row=1, column=0, sticky="nsew")
        s = self.settings
        save = lambda it, v: self._save_value(it.key, v)   # noqa: E731
        admin_row = (
            Item("admin", "text", "✔  Uygulama yönetici yetkisiyle çalışıyor; tüm özellikler kullanılabilir.",
                 tone="good")
            if self.is_admin else
            Item("admin", "action", "Yönetici olarak yeniden başlat",
                 sub="Şu an standart yetkiyle çalışıyor. Debloat, onarım ve oturum açılışı görevi yönetici ister.",
                 action="Yükselt", callback=lambda it: self._relaunch_ask()))
        self.set_list.set_items([
            Item("hdr_auto", "header", "Otomatik hızlandırma",
                 sub="Başka bir optimizasyon programı varsa otomatik mod açılmaz."),
            Item("auto_optimize", "toggle", "Otomatik PC hızlandırma", sub=self.AUTO_SUB,
                 checked=bool(s["auto_optimize"]), callback=self._toggle_auto),
            Item("auto_interval_hours", "choice", "Çalışma sıklığı", sub="Otomatik iyileştirmeler en sık bu aralıkla çalışır.",
                 right=self._choice_label(self.INTERVALS, s["auto_interval_hours"], "Günde bir"),
                 data={"options": self.INTERVALS}, callback=save),
            Item("auto_include_debloat", "toggle", "Win11Debloat performans ayarlarını dahil et",
                 sub="Telemetri, Bing, öneriler, oyun kaydı gibi arka plan yükünü kapatır (geri alınabilir).",
                 checked=bool(s["auto_include_debloat"]), callback=self._toggle_simple),
            Item("task", "toggle", "Oturum açılışında arka planda çalıştır",
                 sub="Görev Zamanlayıcı'ya görev ekler (yönetici gerekir).", checked=False, callback=self._toggle_task),
            Item("hdr_clean", "header", "Temizlik"),
            Item("min_file_age_hours", "choice", "Korunacak yeni dosyalar",
                 sub="Bundan yeni geçici dosyalar silinmez; açık programların dosyaları korunur.",
                 right=self._choice_label(self.FILE_AGES, s["min_file_age_hours"], "24 saatten eski"),
                 data={"options": self.FILE_AGES}, callback=save),
            Item("hdr_safe", "header", "Güvenlik"),
            Item("create_restore_point", "toggle", "Değişiklikten önce geri yükleme noktası oluştur",
                 sub="Önerilir. Oluşturulamazsa sistem ayarları değiştirilmez.",
                 checked=bool(s["create_restore_point"]), callback=self._toggle_simple),
            Item("dry_run", "toggle", "Simülasyon modu",
                 sub="Hiçbir dosya silinmez, hiçbir ayar değişmez; yalnızca ne yapılacağı gösterilir.",
                 checked=bool(s["dry_run"]), callback=self._toggle_simple),
            Item("hdr_tools", "header", "Araçlar"),
            Item("conflicts", "action", "Çakışan programları denetle",
                 sub="CCleaner, Razer Cortex, Advanced SystemCare gibi programları arar.",
                 action="Denetle", callback=lambda it: self._check_conflicts()),
            Item("auto_now", "action", "Güvenli iyileştirmeleri şimdi uygula",
                 sub="Otomatik modun yaptığını bir kez, hemen çalıştırır.",
                 action="Çalıştır", callback=lambda it: self._auto_now()),
            Item("hdr_app", "header", "Uygulama"),
            admin_row,
            Item("data_dir", "action", "Ayarlar ve kayıt klasörü", sub=str(paths.data_dir()),
                 action="Klasörü aç", callback=lambda it: system.open_target(str(paths.data_dir()))),
            Item("about", "text", f"{APP_NAME} v{VERSION}  ·  Win11Debloat "
                                  f"{self.bridge.version if self.bridge else '—'}  ·  GPL-3.0", tone="muted"),
        ])
        log, self.set_log, self.set_out = self.make_log(f, height=90)
        log.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        f.grid_rowconfigure(1, weight=1)
        threading.Thread(target=lambda: self.ui(lambda v: self.set_list.update_item("task", checked=v),
                                                maintenance.task_exists()), daemon=True).start()

    def _save_value(self, key, value):
        self.settings[key] = value

    def _toggle_simple(self, it, value):
        self.settings[it.key] = bool(value)
        if it.key == "dry_run":
            self.after(10, self._paint_footer)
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
