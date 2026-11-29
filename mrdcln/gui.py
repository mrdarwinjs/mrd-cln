"""mrd cleaner graphical interface (customtkinter + glass effect).

Design notes:
- Long lists are drawn on a SINGLE canvas by `widgets.CanvasList`, so text
  doesn't drift or overlap while scrolling.
- Pages are laid out so they never need to scroll; flexible areas
  (list, log) fill the remaining height.
- On Windows 11 the whole window is tinted acrylic glass (see glass.py). In
  glass mode the palette switches to `glass_palette()`: cards and the sidebar
  become light translucent layers over the blur, like macOS vibrancy.
"""
from __future__ import annotations

import queue
import threading
import time
import tkinter.font as tkfont
from tkinter import messagebox
from typing import Callable, Optional

import customtkinter as ctk

from . import APP_NAME, VERSION, cleaner, conflicts, debloat, difference, glass, glass_probe, icons, maintenance, optimizer, paths, system
from . import fonts as app_fonts
from . import i18n
from . import pages as page_mods
from .i18n import N_, t
from .settings import Settings
from .widgets import CanvasList, Item, _rounded

# --------------------------------------------------------------------- fonts
_FONT_CHOICES = {
    "display": ("Segoe UI Variable Display", "Segoe UI"),
    "text": ("Segoe UI Variable Text", "Segoe UI"),
    "icon": ("Segoe Fluent Icons", "Segoe MDL2 Assets"),
    "mono": ("Cascadia Mono", "Consolas"),
}
FONT_DISPLAY = FONT_TEXT = FONT_ICON = FONT_MONO = "Segoe UI"

# -------------------------------------------------------------------- themes
# glass=True: the glass background can be used on Windows 11 (dark themes).
THEMES = {
    "Dark": {"bg": "#0b0e14", "side": "#11151d", "card": "#161b24", "card2": "#1e2430", "text": "#e6edf3",
                 "subtext": "#9aa7b4", "border": "#2b3340", "sep": "#1c2330", "accent": "#7c5cff", "accent_hover": "#9478ff",
                 "accent_text": "#b9a8ff", "warn": "#f0b429", "good": "#3fb950", "box": "#4a5464",
                 "hover": "#1f2632", "mode": "dark", "glass": True},
    "Light": {"bg": "#eef1f6", "side": "#ffffff", "card": "#ffffff", "card2": "#f3f5f9", "text": "#1f2328",
                 "subtext": "#57606a", "border": "#d6dbe3", "sep": "#e5e5ea", "accent": "#0969da", "accent_hover": "#218bff",
                 "accent_text": "#0969da", "warn": "#9a6700", "good": "#1a7f37", "box": "#8c959f",
                 "hover": "#eef3fb", "mode": "light", "glass": False},
    # GitHub's own Primer palettes (dark default / light default)
    "GitHub Dark": {"bg": "#0d1117", "side": "#010409", "card": "#161b22", "card2": "#21262d", "text": "#e6edf3",
                    "subtext": "#8b949e", "border": "#30363d", "sep": "#21262d", "accent": "#1f6feb",
                    "accent_hover": "#388bfd", "accent_text": "#58a6ff", "warn": "#d29922", "good": "#3fb950",
                    "box": "#484f58", "hover": "#1c2128", "mode": "dark", "glass": True},
    "GitHub Light": {"bg": "#f6f8fa", "side": "#ffffff", "card": "#ffffff", "card2": "#f6f8fa", "text": "#1f2328",
                     "subtext": "#59636e", "border": "#d1d9e0", "sep": "#d1d9e0", "accent": "#0969da",
                     "accent_hover": "#0550ae", "accent_text": "#0969da", "warn": "#9a6700", "good": "#1a7f37",
                     "box": "#818b98", "hover": "#eaeef2", "mode": "light", "glass": False},
    "Purple": {"bg": "#0e0a14", "side": "#160f1f", "card": "#1b1326", "card2": "#251a33", "text": "#efe7fa",
            "subtext": "#b3a3c7", "border": "#3a2a50", "sep": "#2a1e3d", "accent": "#a855f7", "accent_hover": "#c084fc",
            "accent_text": "#d8b4fe", "warn": "#f5c451", "good": "#4ade80", "box": "#5b4a73",
            "hover": "#24193a", "mode": "dark", "glass": True},
    "Cyber": {"bg": "#050806", "side": "#0a100c", "card": "#0d1510", "card2": "#132019", "text": "#c8ffd6",
              "subtext": "#7fc796", "border": "#1d3a26", "sep": "#17291d", "accent": "#00c853", "accent_hover": "#2ee67a",
              "accent_text": "#4dff88", "warn": "#ffd54f", "good": "#4dff88", "box": "#2f5a3d",
              "hover": "#122019", "mode": "dark", "glass": True},
    "Ocean": {"bg": "#060b14", "side": "#0b1322", "card": "#0f192b", "card2": "#15223a", "text": "#dbe9ff",
                "subtext": "#8fb0d9", "border": "#1f3557", "sep": "#182a46", "accent": "#2f81f7", "accent_hover": "#58a6ff",
                "accent_text": "#79b8ff", "warn": "#e3b341", "good": "#56d364", "box": "#3b5478",
                "hover": "#14233b", "mode": "dark", "glass": True},
}

# Speed-up impact levels (keys are internal; the texts are translated when shown)
IMPACT_COUNT = {"High": N_("{n} high"), "Medium": N_("{n} medium"), "Low": N_("{n} low")}
IMPACT_HEAD = {"High": (N_("High impact"), N_("The improvements that will make the biggest difference.")),
               "Medium": (N_("Medium impact"), ""), "Low": (N_("Low impact"), "")}
# Short category names for the Difference summary line
DIFF_SHORT = {difference.FOLDERS: N_("folders"), difference.PATH: N_("PATH entries"),
              difference.SHELL: N_("context menu entries"), difference.PROGRAMS: N_("programs")}

# (name, Segoe Fluent Icons glyph)
TABS = [(N_("Cleanup"), ""), (N_("Speed up"), ""), (N_("Debloat"), ""), (N_("Repair"), ""),
        (N_("Updates"), ""), (N_("Difference"), ""), (N_("Theme"), ""), (N_("Settings"), "")]
TABS = page_mods.merge_tabs(TABS)          # Dashboard, Startup, Disk, Services, Restore (mrdcln/pages)
TAB_NAMES = [name for name, _ in TABS]
KEEP = "keep"
REC_LABEL = {"safe": "safe", "optional": "optional", "unsafe": "RISKY"}


def _scale(color: str, k: float) -> str:
    """Scales a '#rrggbb' color's channels by k (k < 1 = darker)."""
    h = color.lstrip("#")
    return "#" + "".join(f"{min(255, round(int(h[i:i + 2], 16) * k)):02x}" for i in (0, 2, 4))


def _lift(color: str, toward: str, k: float) -> str:
    """Mixes color toward another '#rrggbb' color by k (0 = color, 1 = toward). Used for soft hover fills."""
    a, b = color.lstrip("#"), toward.lstrip("#")
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - k) + int(b[i:i + 2], 16) * k):02x}" for i in (0, 2, 4))


def glass_palette(t: dict) -> dict:
    """The theme's colors for glass mode.

    DWM adds Tk's pixels ON TOP of the tinted blur (see glass.py), so a surface color is
    "how much lighter than the glass" it looks: black = clear glass, a dim color = a
    frosted translucent layer. Surfaces are therefore dimmed versions of the theme
    colors; text and accents stay as they are.
    """
    return {**t,
            "bg": glass.GLASS_BG,
            "side": _scale(t["side"], 0.55),
            "card": _scale(t["card"], 0.6),
            "card2": _scale(t["card2"], 0.75),
            "hover": _scale(t["hover"], 0.95),
            "border": _scale(t["border"], 0.85),
            "sep": t["sep"],                    # hairlines stay light enough to read as a lit edge on the dimmed card
            "menu": t["card2"],                 # native popup menus are not glass: keep them solid
            "tint": t["bg"], "tint_opacity": 0.72}


def _resolve_fonts(lang: str) -> None:
    """Picks the families: the bundled Figtree where it has the language's letters, else Segoe."""
    global FONT_DISPLAY, FONT_TEXT, FONT_ICON, FONT_MONO
    try:
        fams = set(tkfont.families())
    except Exception:
        fams = set()
    pick = {k: next((f for f in v if f in fams), v[-1]) for k, v in _FONT_CHOICES.items()}
    if app_fonts.FAMILY in fams and lang not in app_fonts.UNSUPPORTED_LANGS:
        pick["display"] = pick["text"] = app_fonts.FAMILY
    FONT_DISPLAY, FONT_TEXT, FONT_ICON, FONT_MONO = pick["display"], pick["text"], pick["icon"], pick["mono"]


def _is_glyph(text: str) -> bool:
    """A single Segoe Fluent Icons character (private-use area)."""
    return len(text) == 1 and 0xE000 <= ord(text) <= 0xF8FF


class _Stat(ctk.CTkLabel):
    """Summary-card number: shows an icon glyph while empty, and switches to the big display font for numbers."""

    def configure(self, require_redraw=False, **kw):
        if "text" in kw and "font" not in kw:
            kw["font"] = (FONT_ICON, 30) if _is_glyph(kw["text"]) else (FONT_DISPLAY, 34, "bold")
        super().configure(require_redraw=require_redraw, **kw)


class _LogBox(ctk.CTkTextbox):
    """CTkTextbox that cancels its scrollbar poll when destroyed.

    customtkinter re-schedules that poll every 200 ms and never cancels it. After a language switch the
    stale timer could hit a new event binding that got the same Tcl name (TypeError in the sidebar).
    """
    _poll = None

    def after(self, ms, func=None, *args):      # the poll is the only thing the textbox schedules
        self._poll = super().after(ms, func, *args)
        return self._poll

    def destroy(self):
        if self._poll is not None:
            self.after_cancel(self._poll)
            self._poll = None
        super().destroy()


class App(ctk.CTk):
    # Only the visible page is built at startup; the rest follow one by one once the window is up.
    LAZY_PAGES = True          # tests turn this off to get every page right away
    IDLE_BUILD_DELAY = 250     # ms before the first background page (lets the window paint first)
    IDLE_BUILD_GAP = 40        # ms between background pages (keeps clicks responsive)

    def __init__(self, dry_run: bool = False):
        app_fonts.load()                                  # before Tk lists the font families
        super().__init__()
        self.settings = Settings()
        i18n.set_language(self.settings["language"])      # before any widget is built
        _resolve_fonts(i18n.current())
        if dry_run:
            self.settings.data["dry_run"] = True
        self.theme_name = self.settings["theme"] if self.settings["theme"] in THEMES else "Dark"
        self.active_tab = TAB_NAMES[0]
        self.busy = False
        self._pulse_job = None
        self.is_admin = system.is_admin()      # fixed for the process lifetime; not re-queried on every status update
        self.glass_on = False
        self._glass_failed = False   # enable() refused once: stay solid for this session
        self.glass_mode = self._want_glass()   # decides pal: widgets are created with the right palette
        self.themed: list[tuple[object, str]] = []
        self.lists: list[CanvasList] = []
        self.logs: list[ctk.CTkTextbox] = []
        self.nav: dict[str, tuple] = {}
        self.frames: dict[str, ctk.CTkFrame] = {}
        self._idle_job = None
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
        except Exception as exc:  # vendor folder missing/broken
            self.bridge_error = str(exc)

        self.title(f"{APP_NAME} {VERSION}" + ("  [ADMIN]" if system.is_admin() else ""))
        self.geometry("1180x820")
        self.minsize(1020, 700)
        try:
            if paths.ICON_PATH.exists():
                self.iconbitmap(str(paths.ICON_PATH))
        except Exception:
            pass
        # appearance mode and window background BEFORE widgets are created: changing them later redraws everything
        ctk.set_appearance_mode(self.pal["mode"])
        self.configure(fg_color=self.pal["bg"])
        self._build_shell()
        self.apply_theme(self.theme_name, initial=True)
        self.switch_tab(TAB_NAMES[0])
        # Tab navigation skips hidden tab pages (pages stay mapped to avoid flicker)
        self.bind_all("<<NextWindow>>", lambda e: self._focus_step(e, True))
        self.bind_all("<<PrevWindow>>", lambda e: self._focus_step(e, False))
        self._schedule_idle_build(self.IDLE_BUILD_DELAY)
        self.after(50, self._drain_ui_queue)
        self.after(1500, self._maybe_probe_glass)  # first run only: is the glass effect too slow here?
        if self.settings["auto_optimize"]:
            self.after(2000, self._startup_auto)

    # ================================================================= helpers
    @property
    def pal(self) -> dict:
        t = THEMES[self.theme_name]
        if not self.glass_mode:
            return t
        cache = self.__dict__.setdefault("_glass_pal", {})
        if self.theme_name not in cache:
            cache[self.theme_name] = glass_palette(t)
        return cache[self.theme_name]

    def reg(self, widget, role: str):
        self.themed.append((widget, role))
        return widget

    def ui(self, fn: Callable, *args, **kwargs) -> None:
        """UI update from a worker thread (Tkinter is not thread-safe)."""
        self._ui_queue.put(lambda: fn(*args, **kwargs))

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

    # Widgets are CREATED with theme colors (configuring afterwards = an extra redraw for each one).
    def styled(self, cls, parent, role: str, **kw):
        return self.reg(cls(parent, **{**self._style(role), **kw}), role)

    def stat(self, parent, tab: str) -> "_Stat":
        """Big number/status on a summary card. Empty state: the page's own icon (same glyph as the sidebar)."""
        return self.styled(_Stat, parent, "accent", text=dict(TABS)[tab], font=(FONT_ICON, 30),
                           text_color=self.pal["subtext"])

    def card(self, parent, **kw) -> ctk.CTkFrame:
        return self.styled(ctk.CTkFrame, parent, "card", corner_radius=10, border_width=0, **kw)

    def label(self, parent, text, role="text", size=13, weight="normal", family=None, **kw) -> ctk.CTkLabel:
        return self.styled(ctk.CTkLabel, parent, role, text=text, font=(family or FONT_TEXT, size, weight),
                           justify="left", anchor="w", **kw)

    def button(self, parent, text, command, kind="primary", **kw) -> ctk.CTkButton:
        return self.styled(ctk.CTkButton, parent, kind, text=text, command=command, height=kw.pop("height", 38),
                           corner_radius=8, font=(FONT_TEXT, 13, "bold"), **kw)

    def make_list(self, parent, on_change=None, fit_content=False) -> CanvasList:
        lst = CanvasList(parent, palette=lambda: self.pal, fonts=self.fonts, on_change=on_change,
                         fit_content=fit_content,
                         **self._style("card"))
        self.reg(lst, "card")
        self.reg(lst.scroll, "scroll")
        self.lists.append(lst)
        return lst

    def make_log(self, parent, height=140):
        c = self.card(parent)
        hdr = ctk.CTkFrame(c, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(8, 0))
        self.label(hdr, t("Activity log"), role="sub", size=11, weight="bold").pack(side="left")
        box = self.styled(_LogBox, c, "log", height=height, corner_radius=6, font=(FONT_MONO, 12),
                          border_width=0, state="disabled", wrap="word")
        box.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        box.tag_config("placeholder", foreground=self.pal["subtext"])
        self.logs.append(box)
        empty = True  # True while only the placeholder is shown

        def show_placeholder() -> None:
            nonlocal empty
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.insert("1.0", t("Task output will appear here."), "placeholder")
            box.configure(state="disabled")
            empty = True

        self.button(hdr, t("Clear"), show_placeholder, kind="secondary", width=64, height=26).pack(side="right")
        show_placeholder()

        def write(msg: str) -> None:
            if msg is None:
                return

            def _do():
                nonlocal empty
                box.configure(state="normal")
                if empty:  # first real line replaces the placeholder
                    box.delete("1.0", "end")
                    empty = False
                box.insert("end", f"{msg}\n")
                box.see("end")
                box.configure(state="disabled")
            self.ui(_do)
        return c, box, write

    def page_header(self, page, title: str, subtitle: str, row: int = 0):
        """Page header: the tab icon (rounded tile) + title + description."""
        c = self.card(page)
        c.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        c.grid_columnconfigure(1, weight=1)
        name = next((n for n, fr in self.frames.items() if fr is page), None)
        glyph = dict(TABS).get(name, "")
        if glyph:
            tile = self.styled(ctk.CTkLabel, c, "headicon", text=glyph, font=(FONT_ICON, 20), width=48, height=48,
                               corner_radius=10)
            tile.grid(row=0, column=0, rowspan=2, padx=(18, 0), pady=14, sticky="w")
        padx = (14 if glyph else 20, 20)
        self.label(c, title, size=24, weight="bold", family=FONT_DISPLAY).grid(row=0, column=1, sticky="sw",
                                                                             padx=padx, pady=(14, 0))
        sub = self.label(c, subtitle, role="sub", size=13, wraplength=600)
        self._auto_wrap(sub).grid(row=1, column=1, sticky="ew", padx=padx, pady=(0, 14))
        return c

    def _auto_wrap(self, label, slack: int = 8):
        """Keeps a wrapping label's wraplength equal to its real width so its text never runs under the buttons."""
        state = {"width": 0, "wrap": None}

        def fit(_event=None):
            w = label.winfo_width()
            if w < 50 or abs(w - state["width"]) <= 3:
                return
            state["width"] = w
            # winfo sizes are physical pixels; wraplength is scaled again by customtkinter (display scaling)
            wrap = int(label._reverse_widget_scaling(w)) - slack
            if wrap != state["wrap"]:
                state["wrap"] = wrap
                label.configure(wraplength=wrap)

        label.bind("<Configure>", fit, add="+")
        return label

    def run_bg(self, work: Callable[[], None], done: Optional[Callable[[], None]] = None) -> None:
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        self.busy = True
        self._set_status(t("Working…"))

        def runner():
            try:
                work()
            except Exception as exc:
                self.ui(self.error, t("Unexpected error: {exc}", exc=exc))
            finally:
                def fin():
                    self.busy = False
                    self._set_status(t("Ready"))
                    self._db_sync_apply_btn()
                    if done:
                        done()
                self.ui(fin)
        threading.Thread(target=runner, daemon=True).start()

    def _db_sync_apply_btn(self) -> None:
        """When the busy state ends, re-enables the Debloat 'Apply' button based on the selection
        (leaves the summary text alone; the last Debloat result stays on screen)."""
        btn = getattr(self, "db_btn_apply", None)
        if btn is None or not self.bridge:
            return
        try:
            feats, apps = self._db_selection()
            btn.configure(state="normal" if (feats or apps) and not self.busy else "disabled")
        except Exception:
            pass

    # --- dialog boxes (single entry point; tests patch gui.messagebox) ---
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
        """Status card colors: green = ready, accent (blinking) = working."""
        p = self.pal
        self.status_dot.configure(text_color=p["accent"] if self.busy else p["good"])
        if self.is_admin:
            self.badge_admin.configure(text=t("✔ Administrator"), text_color=p["good"])
            self.admin_link.pack_forget()
        else:
            self.badge_admin.configure(text=t("Standard user ·"), text_color=p["subtext"])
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
        if self.ask(t("Restart the app as administrator?\n\nDebloat, repair and the sign-in "
                      "task require administrator rights.")):
            self._relaunch()

    def need_admin(self, what: str) -> bool:
        if system.is_admin():
            return True
        if self.ask(t("{what} requires administrator rights.\n\nRestart the app as "
                      "administrator?", what=what)):
            if system.relaunch_as_admin():
                self.destroy()
        return False

    # ==================================================================== shell
    def _build_shell(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = self.styled(ctk.CTkFrame, self, "side", width=230, corner_radius=0, border_width=0)
        side.grid(row=0, column=0, sticky="nsw", padx=0, pady=0)
        side.grid_propagate(False)
        side.pack_propagate(False)
        self.side = side
        self.logo = self.label(side, "✦ mrd cleaner", role="accent", size=22, weight="bold", family=FONT_DISPLAY)
        self.logo.pack(anchor="w", padx=20, pady=(16, 0))
        self.label(side, f"v{VERSION} · Win11Debloat {self.bridge.version if self.bridge else '—'}",
                   role="sub", size=11).pack(anchor="w", padx=20, pady=(0, 10))

        for name, glyph in TABS:
            row = ctk.CTkFrame(side, corner_radius=10, height=33, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=1)
            row.pack_propagate(False)
            ic = ctk.CTkLabel(row, text=glyph, font=(FONT_ICON, 16), width=28)
            ic.pack(side="left", padx=(12, 6))
            tx = ctk.CTkLabel(row, text=t(name), font=(FONT_TEXT, 13), anchor="w")
            tx.pack(side="left", fill="x", expand=True)
            for w in (row, ic, tx):
                w.bind("<Button-1>", lambda e, n=name: self.switch_tab(n))
                w.bind("<Enter>", lambda e, n=name: self._nav_hover(n, True))
                w.bind("<Leave>", lambda e, n=name: self._nav_hover(n, False))
                w.configure(cursor="hand2")
            self.nav[name] = (row, ic, tx)

        # --- status block: task status, privileges, dry run
        foot = ctk.CTkFrame(side, fg_color="transparent")   # no box: the status sits on the sidebar like the nav
        foot.pack(side="bottom", fill="x", padx=10, pady=(0, 12))   # text lines up with the nav icons
        self.foot = foot
        st = ctk.CTkFrame(foot, fg_color="transparent")
        st.pack(fill="x", padx=12, pady=(10, 0))
        self.status_dot = ctk.CTkLabel(st, text="●", font=(FONT_TEXT, 13), width=16, anchor="w")
        self.status_dot.pack(side="left")
        self.status = self.label(st, t("Ready"), size=12, weight="bold")
        self.status.pack(side="left", padx=(4, 0))
        ad = ctk.CTkFrame(foot, fg_color="transparent")
        ad.pack(fill="x", padx=12, pady=(2, 10))
        self.badge_admin = self.label(ad, "", role="sub", size=11)
        self.badge_admin.pack(side="left")
        self.admin_link = self.label(ad, t("Elevate ›"), role="accent", size=11, weight="bold", cursor="hand2")
        self.admin_link.bind("<Button-1>", lambda e: self._relaunch_ask())
        self.badge_dry = ctk.CTkLabel(foot, text=t("DRY RUN MODE"), font=(FONT_TEXT, 10, "bold"), corner_radius=6,
                                      height=22)

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=(0, 10), pady=10)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        builders = {"Cleanup": self._page_clean, "Speed up": self._page_speed, "Debloat": self._page_debloat,
                    "Repair": self._page_repair, "Updates": self._page_updates,
                    "Difference": self._page_difference, "Theme": self._page_theme,
                    "Settings": self._page_settings}
        for mod in page_mods.MODULES:
            builders[mod.NAME] = lambda fr, m=mod: m.build(self, fr)
        self._builders = builders
        self._built: set[str] = set()
        self._nav_painted: dict[str, tuple] = {}
        for name in TAB_NAMES:
            f = ctk.CTkFrame(self.content, fg_color="transparent")
            f.grid_columnconfigure(0, weight=1)
            self.frames[name] = f
        if not self.LAZY_PAGES:
            for name in TAB_NAMES:
                self._build_page(name)
        self._set_status(t("Ready"))

    def _build_page(self, name: str) -> None:
        """Creates a page's widgets; does nothing if the page already exists."""
        if name in self._built:
            return
        self._built.add(name)
        self._builders[name](self.frames[name])

    def _schedule_idle_build(self, delay: int) -> None:
        if self._idle_job is None and len(self._built) < len(TAB_NAMES):
            self._idle_job = self.after(delay, self._idle_build)

    def _idle_build(self) -> None:
        """Builds one pending page, then yields to the event loop."""
        self._idle_job = None
        name = next((n for n in TAB_NAMES if n not in self._built), None)
        if name is None:
            return
        try:
            self._build_page(name)
        finally:
            self._schedule_idle_build(self.IDLE_BUILD_GAP)

    def switch_tab(self, name: str):
        self.active_tab = name
        self._build_page(name)
        f = self.frames[name]
        # A page is mapped on its first visit and stays mapped (until a theme change): the selected one is raised.
        # Since nothing is hidden/shown, the content area is never empty (no blinking while glass is on).
        if not f.grid_info():
            f.grid(row=0, column=0, sticky="nsew")
        f.tkraise()
        # Hidden pages are still mapped, so keyboard focus must not stay on them (see _focus_step).
        try:
            cur = self.focus_get()
        except Exception:  # focus is on a widget tkinter doesn't know (e.g. an open menu)
            cur = None
        if cur is not None and not self._focus_allowed(cur):
            self.focus_set()
        self._paint_nav()
        hook = self.__dict__.get("_tab_hooks", {}).get(name)     # pages that need to know when they are shown
        if hook:
            hook()

    def _focus_allowed(self, w) -> bool:
        """Widgets on inactive (background) tab pages cannot take focus."""
        path = str(w)
        for name, f in self.frames.items():
            if name != self.active_tab and path.startswith(str(f) + "."):
                return False
        return True

    def _focus_step(self, event, forward: bool):
        """Tab / Shift+Tab: Tk's default traversal, skipping widgets on hidden pages."""
        start = w = event.widget
        if isinstance(w, str):
            try:
                w = self.nametowidget(w)
            except Exception:
                return None  # unknown widget: leave it to Tk's own behavior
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
            look = (on, p["accent"], p["subtext"], p["text"])
            if self._nav_painted.get(n) == look:    # redrawing all 13 rows made every tab switch slow
                continue
            self._nav_painted[n] = look
            row.configure(fg_color=p["accent"] if on else "transparent")
            ic.configure(text_color="#ffffff" if on else p["subtext"])
            tx.configure(text_color="#ffffff" if on else p["text"], font=(FONT_TEXT, 13, "bold" if on else "normal"))

    def _style(self, role: str) -> dict:
        """Theme colors for a role. Used both at creation (passed to the constructor) and on theme change."""
        p = self.pal
        return {
            "card": dict(fg_color=p["card"], border_color=p["sep"]),
            "side": dict(fg_color=p["bg"]),   # the sidebar sits on the window ground: no panel edge
            "text": dict(text_color=p["text"]),
            "sub": dict(text_color=p["subtext"]),
            "warn": dict(text_color=p["warn"]),
            "good": dict(text_color=p["good"]),
            "accent": dict(text_color=p["accent_text"]),
            "log": dict(fg_color=p["card2"], text_color=p["text"], scrollbar_button_color=p["box"]),
            "primary": dict(fg_color=p["accent"], text_color="#ffffff", hover_color=p["accent_hover"]),
            "secondary": dict(fg_color=p["card2"], border_width=0, text_color=p["text"],
                              hover_color=_lift(p["card2"], p["text"], 0.08)),
            "option": dict(fg_color=p["card2"], button_color=p["accent"], button_hover_color=p["accent_hover"],
                           text_color=p["text"]),
            "entry": dict(fg_color=p["card2"], border_color=p["border"], text_color=p["text"]),
            "progress": dict(fg_color=p["card2"], progress_color=p["accent"]),
            "scroll": dict(button_color=p["box"], button_hover_color=p["subtext"]),
            "panel": dict(fg_color=p["card2"]),
            "headicon": dict(fg_color=p["card2"], text_color=p["accent_text"]),
            "langicon": dict(fg_color=p["card2"], text_color=p["accent_text"]),
        }.get(role, {})

    def _want_glass(self) -> bool:
        return bool(THEMES[self.theme_name]["glass"] and self.settings.get("glass", True) and glass.supported()
                    and not getattr(self, "_glass_failed", False))

    def apply_theme(self, name: str, initial: bool = False):
        """Applies the theme. initial=True: widgets were already created with the right colors, no repaint."""
        self.theme_name = name
        use_glass = self._want_glass()
        if initial and use_glass != self.glass_mode:
            initial = False  # created with the other palette: repaint
        self.glass_mode = use_glass
        p = self.pal
        if not initial:
            # background pages are unmapped so they aren't redrawn now; switch_tab maps them again
            for tab, frame in self.frames.items():
                if tab != self.active_tab:
                    frame.grid_remove()
            ctk.set_appearance_mode(p["mode"])
            self._paint_bg(p["bg"])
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
            for log in self.logs:
                log.tag_config("placeholder", foreground=p["subtext"])
            self._paint_theme_cards()
            self._paint_footer()
            self._paint_placeholders()
        self._paint_nav()
        self.update_idletasks()
        if use_glass:
            self.glass_on = glass.enable(self, p["tint"], p["tint_opacity"], p["tint"])  # hairline blends into the glass
            if not self.glass_on:  # refused by the system: repaint everything with the solid palette
                self._glass_failed = True
                self.apply_theme(name)
        else:
            if self.glass_on:
                glass.disable(self)
            self.glass_on = False
            glass.dark_titlebar(self, p["mode"] == "dark")

    def _paint_placeholders(self) -> None:
        """The empty-state glyphs are neutral gray; the role repaint above made them accent-colored."""
        for name in ("clean_total", "speed_score", "upd_count", "diff_count"):
            w = getattr(self, name, None)
            if w is not None and _is_glyph(w.cget("text")):
                w.configure(text_color=self.pal["subtext"])

    def _paint_bg(self, bg: str) -> None:
        self.configure(fg_color=bg)
        self.content.configure(fg_color=bg)
        for f in self.frames.values():
            f.configure(fg_color=bg)

    # ================================================================= CLEANUP
    def _page_clean(self, f):
        self.page_header(f, t("System Cleanup"), t("Only safe temporary folders are cleaned. Windows, Program Files and "
                                                "your personal files are never touched."))
        self._clean_sizes: dict[str, int] = {}      # target -> bytes from the last scan
        self._clean_scanned_at = ""
        # --- summary card: big size + status + progress + buttons
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.clean_total = self.stat(top, "Cleanup")
        self.clean_total.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.clean_title = self.label(top, t("Not scanned yet"), size=16, weight="bold")
        self.clean_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.clean_sub = self._auto_wrap(self.label(top, t("Click «Scan» to see how much space you can free up."),
                                                    role="sub", size=12, wraplength=420))
        self.clean_sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.clean_btn_clean = self.button(btns, t("Clean"), self.do_clean, width=130)
        self.clean_btn_clean.pack(side="right", padx=(8, 0))
        self.clean_btn_scan = self.button(btns, t("Scan"), self.do_scan, kind="secondary", width=100)
        self.clean_btn_scan.pack(side="right", padx=(8, 0))
        self.clean_btn_all = self.button(btns, t("Select all"), self._clean_toggle_all, kind="secondary", width=120)
        self.clean_btn_all.pack(side="right")
        self.clean_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.clean_bar.set(0)

        # --- target list
        self.clean_list = self.make_list(f, on_change=lambda it: self._save_clean_targets())
        self.clean_list.grid(row=2, column=0, sticky="nsew", pady=10)
        selected = {tg.id for tg in cleaner.default_targets(self.settings["clean_targets"])}
        self.clean_list.set_items([
            Item(tg.id, "check", t(tg.name), sub=t(tg.description) + (t("  ·  requires administrator") if tg.needs_admin else ""),
                 right=t("not scanned"), checked=tg.id in selected)
            for tg in cleaner.TARGETS])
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
        """Updates the summary card and the 'select all' button when the selection/scan changes."""
        items = [i for i in self.clean_list.items if i.kind == "check"]
        sel = [i for i in items if i.checked]
        self.clean_btn_all.configure(text=t("Select none") if items and len(sel) == len(items) else t("Select all"))
        if self.busy:
            return  # a scan/cleanup owns the summary card until it finishes
        if not self._clean_sizes:
            self.clean_sub.configure(text=t("{v}/{v2} areas selected  ·  Click «Scan» to see how much space you "
                                            "can free up.", v=len(sel), v2=len(items)))
            return
        total = sum(self._clean_sizes.get(i.key, 0) for i in sel)
        self.clean_total.configure(text=cleaner.human_size(total), text_color=self.pal["accent_text"])
        self.clean_title.configure(text=t("can be freed") if total else
                                   t("Nothing to clean") if sel else t("No areas selected"))
        self.clean_sub.configure(text=t("{v}/{v2} areas selected  ·  last scan {clean_scanned_at}  ·  recent "
                                        "files are kept", v=len(sel), v2=len(items), clean_scanned_at=self._clean_scanned_at))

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
        """Writes scan results into the rows. If before is given (after a cleanup), freed space is shown in green;
        if cleaned is given, only those targets are marked as 'cleaned'."""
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
                it.right, it.tone = f"✔ {cleaner.human_size(freed)} cleaned", "good"
            elif not r.available:
                it.right, it.tone = (r.reason or "n/a")[:40], "muted"
            else:
                it.right = cleaner.human_size(r.bytes) if r.bytes else "empty"
                it.tone = "warn" if r.bytes >= 500 * 1024 * 1024 else "normal"
        self.clean_list.render_keep_scroll()
        self._clean_refresh()

    def do_scan(self):
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        holder = {}

        def work():
            self.clean_out(t("» Scanning…"))
            holder["res"] = cleaner.scan(list(cleaner.TARGETS))

        def done():
            self._clean_progress(False)
            if "res" in holder:
                self._show_sizes(holder["res"])
                sel = {i.key for i in self.clean_list.checked()}
                total = sum(self._clean_sizes.get(k, 0) for k in sel)
                self.clean_out(t("Can be freed in selected areas: ~{v}", v=cleaner.human_size(total)))
            else:
                self.clean_title.configure(text=t("Scan failed"))
                self.clean_sub.configure(text=t("Something went wrong; see the log below for details. Click «Scan» to "
                                                "try again."))

        self.clean_title.configure(text=t("Scanning…"))
        self._clean_progress(True)
        self.run_bg(work, done)

    def do_clean(self):
        targets = self._selected_targets()
        if not targets:
            self.info(t("Select an area to clean."))
            return
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        if any(t.id == "recycle_bin" for t in targets) and not self.settings["dry_run"]:
            if not self.ask(t("The Recycle Bin will be emptied permanently. Are you sure?")):
                return
        before = dict(self._clean_sizes)
        holder = {}

        def work():
            self.clean_out(t("» Cleanup started…"))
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
                self.clean_title.configure(text=t("Cleanup failed"))
                self.clean_sub.configure(text=t("Something went wrong; see the log below for details."))

        self.clean_title.configure(text=t("Cleaning…"))
        self._clean_progress(True)
        self.run_bg(work, done)

    def _clean_show_report(self, rep) -> None:
        p = self.pal
        if rep.dry_run:
            self.clean_total.configure(text=cleaner.human_size(rep.bytes), text_color=p["warn"])
            self.clean_title.configure(text=t("dry run: would be freed"))
        else:
            page_mods.dashboard.record_clean(self.settings, rep)
            self.clean_total.configure(text=cleaner.human_size(rep.bytes), text_color=p["good"])
            self.clean_title.configure(text=t("freed") if rep.bytes else t("There was nothing to clean"))
        extra = t("  ·  {n} skipped (in use/recent)", n=rep.skipped) if rep.skipped else ""
        self.clean_sub.configure(text=t("{files} files{extra}", files=rep.files, extra=extra))

    # ================================================================ SPEED UP
    def _page_speed(self, f):
        self.page_header(f, t("PC Speed-up"), t("Analyzes your system read-only and gives you tailored suggestions."))
        # --- summary card: system score + status + progress + buttons
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.speed_score = self.stat(top, "Speed up")
        self.speed_score.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.speed_title = self.label(top, t("Not analyzed yet"), size=16, weight="bold")
        self.speed_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.speed_summary = self._auto_wrap(self.label(top, t("«Analyze» inspects your system read-only; nothing is changed."), role="sub", size=12, wraplength=420))
        self.speed_summary.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.speed_btn_safe = self.button(btns, t("Apply safe suggestions"), self.do_apply_safe, kind="secondary",
                                          width=200)
        self.speed_btn_safe.pack(side="right", padx=(8, 0))
        self.speed_btn_analyze = self.button(btns, t("Analyze"), self.do_analyze, width=120)
        self.speed_btn_analyze.pack(side="right")
        self.speed_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.speed_bar.set(0)

        # --- stat tiles (filled in after analysis)
        tiles = ctk.CTkFrame(f, fg_color="transparent")
        tiles.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.speed_tiles: dict[str, tuple] = {}
        for col, (key, caption) in enumerate((("ram", N_("RAM usage")), ("disk", N_("Free disk")),
                                              ("junk", N_("Junk files")), ("startup", N_("Startup apps")),
                                              ("uptime", N_("Uptime")))):
            tiles.grid_columnconfigure(col, weight=1, uniform="tile")
            tile = self.card(tiles)
            tile.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 5, 0 if col == 4 else 5))
            val = self.label(tile, "—", size=20, weight="bold", family=FONT_DISPLAY)
            val.pack(anchor="w", padx=14, pady=(10, 0))
            cap = self.label(tile, t(caption), role="sub", size=11)
            cap.pack(anchor="w", padx=14, pady=(0, 10))
            self.speed_tiles[key] = (val, cap)

        self.sugg_list = self.make_list(f)
        self.sugg_list.grid(row=3, column=0, sticky="nsew", pady=10)
        self.sugg_list.set_items([Item("hint", "text", t("Click «Analyze» to see suggestions."), tone="muted")])
        self.suggestions: list[optimizer.Suggestion] = []
        self._applied_suggs: set[int] = set()       # id(Suggestion): successfully applied (not applied again)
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
        """Simple system score: drops from 100 by impact (High 25, Medium 10, Low 4)."""
        cost = {"High": 25, "Medium": 10, "Low": 4}
        return max(0, 100 - sum(cost.get(s.impact, 0) for s in suggs if s.action))

    def _speed_tile(self, key: str, value: str, caption: Optional[str] = None, bad: bool = False) -> None:
        val, cap = self.speed_tiles[key]
        val.configure(text=value, text_color=self.pal["warn"] if bad else self.pal["text"])
        if caption:
            cap.configure(text=caption)

    def do_analyze(self):
        holder = {}

        def work():
            self.speed_out(t("» Analyzing the system (read-only)…"))
            snap = optimizer.collect_snapshot(self.settings)
            holder.update(snap=snap, sugg=optimizer.suggest(snap), conf=conflicts.detect())
            self.speed_out(t("Analysis complete."))

        def done():
            self._speed_progress(False)
            if "snap" in holder:
                self._render_suggestions(holder["snap"], holder["sugg"], holder["conf"])
            else:
                self.speed_title.configure(text=t("Analysis failed"))
                self.speed_summary.configure(text=t("Something went wrong; see the log below for details. Click «Analyze» "
                                                    "to try again."))

        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        self.speed_title.configure(text=t("Analyzing…"))
        self.speed_summary.configure(text=t("Checking RAM, disk, startup apps and power plan."))
        self._speed_progress(True)
        self.run_bg(work, done)

    def _render_suggestions(self, snap, suggs, found):
        from datetime import datetime
        self.suggestions = suggs
        self._applied_suggs: set[int] = set()      # new analysis: reset applied tracking
        p = self.pal
        plan = optimizer.POWER_NAMES.get(snap.power_scheme or "", "custom")

        # score and summary
        score = self.speed_score_of(suggs)
        page_mods.dashboard.record_speed(self.settings, score)
        tone = p["good"] if score >= 80 else (p["warn"] if score < 50 else p["accent_text"])
        self.speed_score.configure(text=str(score), text_color=tone)
        self.speed_title.configure(text=t("System is in good shape") if score >= 80 else
                                   (t("Improvements recommended") if score >= 50 else t("Maintenance needed")))
        counts = {lvl: sum(1 for s in suggs if s.impact == lvl) for lvl in ("High", "Medium", "Low")}
        parts = [t(IMPACT_COUNT[lvl], n=n) for lvl, n in counts.items() if n]
        safe_n = sum(1 for s in suggs if s.auto_safe)
        impact = t("{parts} impact suggestions", parts=", ".join(parts)) if parts else t("no suggestions")
        auto = t("  ·  {n} automatic", n=safe_n) if safe_n else ""
        self.speed_summary.configure(
            text=t("out of 100  ·  {impact}{auto}  ·  power: {plan}  ·  {time}", impact=impact, auto=auto, plan=plan,
                   time=f"{datetime.now():%H:%M}"))

        # stat tiles
        gb = 1024 ** 3
        self._speed_tile("ram", f"%{snap.ram_used_pct:.0f}",
                         t("RAM usage · {size:.0f} GB", size=snap.ram_total / gb) if snap.ram_total else None,
                         bad=snap.ram_used_pct >= 85)
        self._speed_tile("disk", f"%{snap.disk_free_pct:.0f}" if snap.disk_total else "—",
                         t("Free disk · {size:.0f} GB", size=snap.disk_free / gb) if snap.disk_total else None,
                         bad=bool(snap.disk_total) and snap.disk_free_pct < 15)
        self._speed_tile("junk", cleaner.human_size(snap.junk_bytes), bad=snap.junk_bytes >= gb)
        self._speed_tile("startup", str(snap.startup_count), bad=snap.startup_count > 10)
        self._speed_tile("uptime", t("{h:.0f} h", h=snap.uptime_hours) if snap.uptime_hours < 48
                         else t("{d:.0f} days", d=snap.uptime_hours / 24), bad=snap.uptime_hours >= 72)

        # suggestions: grouped by impact
        items: list[Item] = []
        if found:
            items.append(Item("conf", "text", t("⚠ Conflicting optimization program: {programs}. You can still apply "
                                                "suggestions one by one; automatic speed-up is blocked.",
                                                programs=", ".join(sorted({x.program for x in found}))), tone="warn"))
        if not suggs:
            items.append(Item("ok", "text", t("✓ Your system is in good shape, nothing to suggest."), tone="good"))
        for lvl in ("High", "Medium", "Low"):
            group = [(i, s) for i, s in enumerate(suggs) if s.impact == lvl]
            if not group:
                continue
            title, sub = (t(x) if x else "" for x in IMPACT_HEAD[lvl])
            items.append(Item(f"hdr_{lvl}", "header", f"{title}  ·  {len(group)}", sub=sub))
            for i, s in group:
                tag = t("  ·  can be applied automatically") if s.auto_safe else ""
                label = t("Open") if (s.action or "").startswith("open") else t("Apply")
                items.append(Item(f"s{i}", "action", s.title, sub=s.detail + tag,
                                  right=t("safe") if s.auto_safe else "",
                                  tone="warn" if s.impact == "High" else "normal",
                                  action=label if s.action else "",
                                  callback=(lambda it, x=s: self.do_apply([x])) if s.action else None,
                                  data={"sugg": s}))
        # don't drop unknown impact levels either
        for i, s in enumerate(suggs):
            if s.impact not in IMPACT_HEAD:
                items.append(Item(f"s{i}", "action", s.title, sub=s.detail, right=t("{impact} impact", impact=s.impact),
                                  action=t("Apply") if s.action else "", data={"sugg": s},
                                  callback=(lambda it, x=s: self.do_apply([x])) if s.action else None))
        self.sugg_list.set_items(items)

    def _confirm_apply(self, suggs) -> bool:
        changing = [s for s in suggs if s.action and not s.action.startswith("open")]
        if not changing or self.settings["dry_run"]:
            return True
        needs_admin = any(s.action in ("debloat", "power_balanced", "power_high") for s in changing)
        if needs_admin and not self.need_admin(t("This improvement")):
            return False
        lines = "\n".join(f"  • {s.title}" for s in changing)
        rp = t("\n\nA system restore point will be created first.") if (
            self.settings["create_restore_point"] and any(s.action == "debloat" for s in changing)) else ""
        found = conflicts.detect()
        warn = t("\n\n⚠ WARNING: {programs} is installed/running and may change the same settings.",
                 programs=", ".join(sorted({c.program for c in found}))) if found else ""
        return self.ask(t("The following will be applied:\n{lines}{rp}{warn}\n\nContinue?", lines=lines, rp=rp, warn=warn))

    def do_apply(self, suggs):
        if not self._confirm_apply(suggs):
            return

        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        results: dict[int, bool] = {}

        def work():
            for s in suggs:
                self.speed_out(f"» {s.title}")
                results[id(s)] = bool(optimizer.apply_suggestion(s, settings=self.settings, log=self.speed_out,
                                                                 bridge=self.bridge))
            self.speed_out(t("[DONE]"))

        def done():
            self._speed_progress(False)
            self._speed_mark_applied(results)

        self._speed_progress(True)
        self.run_bg(work, done)

    def _speed_mark_applied(self, results: dict) -> None:
        """Rows of applied suggestions: green ✔ ('dry run' in dry-run mode), failed: warning."""
        dry = self.settings["dry_run"]
        for it in self.sugg_list.items:
            s = it.data.get("sugg") if it.data else None
            if s is None or id(s) not in results or (s.action or "").startswith("open"):
                continue
            if results[id(s)]:
                it.right, it.tone = (t("dry run") if dry else t("✔ applied")), ("muted" if dry else "good")
                if not dry:
                    it.action, it.callback = "", None
                    self._applied_suggs.add(id(s))
            else:
                it.right, it.tone = t("✖ failed"), "warn"
        self.sugg_list.render_keep_scroll()

    def do_apply_safe(self):
        safe = [s for s in self.suggestions if s.auto_safe and id(s) not in self._applied_suggs]
        if not safe and any(s.auto_safe for s in self.suggestions):
            self.info(t("All automatically applicable suggestions have already been applied."))
            return
        if not safe:
            self.info(t("Run «Analyze» first; there are no automatically applicable "
                        "suggestions."))
            return
        self.do_apply(safe)

    # ================================================================= DEBLOAT
    def _page_debloat(self, f):
        self.page_header(f, t("Win11Debloat"), t("Remove unneeded apps, turn off telemetry and declutter Windows. A "
                                              "restore point is created first."))
        if not self.bridge:
            c = self.card(f)
            c.grid(row=1, column=0, sticky="ew")
            self.label(c, t("Couldn't load Win11Debloat: {bridge_error}", bridge_error=self.bridge_error), role="warn").pack(padx=18, pady=18)
            return
        f.grid_columnconfigure(0, weight=0)
        f.grid_columnconfigure(1, weight=1)
        build = system.windows_build()
        cats = [(cid, lbl) for cid, lbl in self.bridge.categories if self.bridge.features_in(cid, build)
                or any(g.category_id == cid for g in self.bridge.groups.values())]

        # --- summary card: number of selected changes + presets (segmented) + prominent Apply
        top = self.card(f)
        top.grid(row=1, column=0, columnspan=2, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.db_count = self.label(top, "0", role="accent", size=34, weight="bold", family=FONT_DISPLAY)
        self.db_count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.db_title = self.label(top, t("Nothing selected yet"), size=16, weight="bold")
        self.db_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.db_sub = self._auto_wrap(self.label(top, t("Pick a preset or check items one by one in the list."),
                                                 role="sub", size=12, wraplength=380))
        self.db_sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        seg = self.styled(ctk.CTkFrame, btns, "panel", corner_radius=8)
        seg.pack(side="left", padx=(0, 10))
        for text, cmd in (("Recommended", self._db_select_defaults), ("Performance", self._db_select_perf),
                          ("Clear", self._db_clear)):
            self.button(seg, text, cmd, kind="secondary", width=96, height=32).pack(side="left", padx=3, pady=3)
        self.db_btn_apply = self.button(btns, t("Apply"), self._db_apply, width=130, height=40)
        self.db_btn_apply.pack(side="left")
        self.db_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.db_bar.set(0)

        # --- category navigation: one canvas (much faster than 14 separate buttons), selected count on the right
        nav = ctk.CTkFrame(f, fg_color="transparent", width=236)
        nav.grid(row=2, column=0, rowspan=2, sticky="nsw", padx=(0, 10), pady=(10, 0))
        nav.grid_propagate(False)
        nav.grid_rowconfigure(0, weight=1)
        nav.grid_columnconfigure(0, weight=1)
        self.db_nav = self.make_list(nav, on_change=self._db_nav_changed)
        self.db_nav.grid(row=0, column=0, sticky="nsew")
        self.db_nav.set_items([Item("nav_hdr", "header", t("Categories"))] +
                              [Item(f"nav:{cid}", "radio", lbl, group="nav", checked=i == 0)
                               for i, (cid, lbl) in enumerate(cats)] +
                              [Item("nav:__apps__", "radio", t("Apps"), group="nav")])
        self.button(nav, t("Original Win11Debloat ›"), self._db_original_gui, kind="secondary", height=34).grid(
            row=1, column=0, sticky="ew", pady=(8, 0))

        self.db_stack = ctk.CTkFrame(f, fg_color="transparent")
        self.db_stack.grid(row=2, column=1, sticky="nsew", pady=10)
        self.db_stack.grid_columnconfigure(0, weight=1)
        self.db_stack.grid_rowconfigure(0, weight=1)

        # --- feature list (single canvas)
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
                items.append(Item(f"{g.id}:{KEEP}", "radio", t("Don't change"), group=g.id, checked=True,
                                  data={"feature": None, "cat": cid}))
                for fid, l in opts:
                    items.append(Item(f"{g.id}:{fid}", "radio", l, group=g.id, data={"feature": fid, "cat": cid}))
            for feat in self.bridge.features_in(cid, build):
                if feat.group_id:
                    continue
                tags = (["RISKY"] if feat.risky else []) + (["restart"] if feat.requires_reboot else [])
                items.append(Item(feat.id, "check", feat.label,
                                  sub=("⚠ " + debloat.RISKY_FEATURES[feat.id]) if feat.risky else "",
                                  right="  ·  ".join(tags),
                                  tone="warn" if feat.risky else "normal", data={"feature": feat.id, "cat": cid}))
        self.db_list.set_items(items)
        self.db_list.grid(row=0, column=0, sticky="nsew")

        # --- apps panel
        self.db_apps_panel = ctk.CTkFrame(self.db_stack, fg_color="transparent")
        self.db_apps_panel.grid_columnconfigure(0, weight=1)
        self.db_apps_panel.grid_rowconfigure(1, weight=1)
        sb = ctk.CTkFrame(self.db_apps_panel, fg_color="transparent")
        sb.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.db_search = self.styled(ctk.CTkEntry, sb, "entry", placeholder_text=t("Search apps…"), height=36,
                                     corner_radius=10, font=(FONT_TEXT, 13))
        self.db_search.pack(side="left", fill="x", expand=True)
        self.db_search.bind("<KeyRelease>", lambda e: self._db_filter_apps())
        self.button(sb, t("Recommended apps"), self._db_select_default_apps, kind="secondary", width=180).pack(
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
        self._db_load_applied()

    def _db_load_applied(self) -> None:
        """Checks which settings are already in effect (registry, read-only) without blocking the UI."""
        bridge = self.bridge

        def work():
            try:
                states = bridge.applied_states()
            except Exception:  # a broken .reg file or registry access must never break the page
                return
            self.ui(self._db_mark_applied, states)

        threading.Thread(target=work, daemon=True).start()

    def _db_mark_applied(self, states: dict) -> None:
        """Tags settings that are already applied; they stay unchecked so nothing is re-applied by accident."""
        self.db_applied = {fid for fid, on in states.items() if on}
        for it in self.db_list.items:
            if it.kind not in ("check", "radio"):
                continue
            base = it.data.setdefault("right_base", it.right)
            fid = it.data.get("feature")
            it.right = "  ·  ".join(x for x in (t("✔ applied") if fid in self.db_applied else "", base) if x)
        self.db_list.render_keep_scroll()

    # summary card and category counters
    def _db_refresh(self, _it=None):
        """On selection change: big counter, summary line, Apply button and selected count per category."""
        feats, apps = self._db_selection()
        b, p = self.bridge, self.pal
        n = len(feats) + len(apps)
        risky = sum(1 for x in feats if x in b.features and b.features[x].risky)
        reboot = any(b.features[x].requires_reboot for x in feats if x in b.features)
        self.db_count.configure(text=str(n), text_color=p["accent_text"] if n else p["subtext"])
        if self.busy:
            pass  # Win11Debloat is running: keep the "applying…" title and sub-line
        elif n:
            self.db_title.configure(text=t("changes selected"))
            parts = [t("{n} settings", n=len(feats))] + ([t("{n} apps to remove", n=len(apps))] if apps else [])
            if reboot:
                parts.append(t("restart required"))
            if risky:
                parts.append(t("⚠ {n} risky settings", n=risky))
            self.db_sub.configure(text="  ·  ".join(parts), text_color=p["warn"] if risky else p["subtext"])
        else:
            self.db_title.configure(text=t("Nothing selected yet"))
            self.db_sub.configure(text=t("Pick a preset or check items one by one in the list."), text_color=p["subtext"])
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
        items = [Item("hdr_pkg", "header", t("App bundles")),
                 Item("pkg:RemoveGamingApps", "check", t("Xbox apps and Game Bar"),
                      checked=self.db_app_state["pkg:RemoveGamingApps"]),
                 Item("pkg:RemoveHPApps", "check", t("HP manufacturer apps"),
                      checked=self.db_app_state["pkg:RemoveHPApps"]),
                 Item("hdr_apps", "header", t("Individual apps"),
                      sub=t("Items marked RISKY are system components; think twice before removing "
                            "them."))]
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
            self.warn(t("Another task is still running, please wait."))
            return
        feats, apps = self._db_selection()
        if not feats and not apps:
            self.info(t("No changes selected."))
            return
        try:
            self.bridge.validate(feats, apps)
        except ValueError as exc:
            self.error(str(exc))
            return
        dry = self.settings["dry_run"]
        if not dry and not self.need_admin(t("Win11Debloat")):
            return
        b = self.bridge
        risky = [b.features[x].label for x in feats if x in b.features and b.features[x].risky]
        unsafe_apps = [b.apps[a].name for a in apps if b.apps[a].recommendation == "unsafe"]
        names = [b.features[x].label if x in b.features else x for x in feats]
        summary = "\n".join(f"  • {n}" for n in names[:18]) + (f"\n  … +{len(names) - 18}" if len(names) > 18 else "")
        if apps:
            summary += t("\n  • {n} apps will be removed", n=len(apps))
        warn = ""
        if risky:
            warn += t("\n\n⚠ Settings that affect security: {items}", items=", ".join(risky))
        if unsafe_apps:
            warn += t("\n\n⚠ RISKY apps will be removed: {items}", items=", ".join(unsafe_apps))
        found = conflicts.detect()
        if found:
            warn += t("\n\n⚠ Conflicting program: {items}", items=", ".join(sorted({c.program for c in found})))
        rp = t("\n\nA restore point will be created first.") if self.settings["create_restore_point"] else \
            t("\n\n⚠ Restore point is OFF (Settings).")
        if not self.ask(t("Win11Debloat will apply the following:\n{summary}{warn}{rp}\n\nContinue?", summary=summary, warn=warn, rp=rp)):
            return
        holder: dict = {}

        def work():
            holder["rc"] = rc = debloat.run(b, feats, apps, restore_point=self.settings["create_restore_point"],
                                            dry_run=dry, log=self.db_out)
            self.db_out(t("[DONE] Exit code: {rc}", rc=rc))

        self.db_btn_apply.configure(state="disabled")
        self.db_title.configure(text=t("applying…"))
        self.db_sub.configure(text=t("Win11Debloat is running; see the log below for details."), text_color=self.pal["subtext"])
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
        p = self.pal
        if rc == 0 and not dry:
            self._db_clear()  # applied: clear the selection so Apply can't re-run the same changes by accident
            self._db_load_applied()
        else:
            self._db_refresh()
        if rc == 0:
            self.db_title.configure(text=t("dry run complete") if dry else t("changes applied"))
            self.db_sub.configure(text=t("✔ Dry run finished; nothing was changed. See the log below.") if dry else
                                  t("✔ Win11Debloat finished successfully. Some settings need a restart."),
                                  text_color=p["good"])
        else:
            self.db_title.configure(text=t("couldn't finish applying"))
            self.db_sub.configure(text=t("✖ Exit code {v}. See the log below for details.", v=maintenance.rc_text(rc)),
                                  text_color=p["warn"])

    def _db_original_gui(self):
        if not self.need_admin(t("The Win11Debloat interface")):
            return
        try:
            import subprocess
            script = self.bridge.runtime_copy()
            system._popen(self.bridge.gui_command(script), stdin=subprocess.DEVNULL)
            self.db_out(t("[INFO] Opening the original Win11Debloat interface…"))
        except Exception as exc:
            self.error(t("Couldn't open it: {exc}", exc=exc))

    # ================================================================== REPAIR
    def _page_repair(self, f):
        self.page_header(f, t("System Repair"), t("Windows' built-in repair tools. They replace corrupted system files "
                                               "with the originals and never delete anything."))
        # --- status card: running tool + indeterminate progress + last result
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.rep_icon = self.label(top, "✚", role="accent", size=30, weight="bold", family=FONT_DISPLAY, width=48)
        self.rep_icon.grid(row=0, column=0, rowspan=2, padx=(20, 12), pady=12, sticky="w")
        self.rep_title = self.label(top, t("Ready to repair"), size=16, weight="bold")
        self.rep_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.rep_sub = self._auto_wrap(self.label(top, t("Recommended order: DISM repair first, then an SFC scan. These tools "
                                                         "never delete files."), role="sub", size=12,
                                                  wraplength=600))
        self.rep_sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        if not self.is_admin:
            self.button(top, t("Open as administrator"), self._relaunch_ask, kind="secondary", width=160).grid(
                row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.rep_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.rep_bar.set(0)

        lst = self.make_list(f)
        lst.grid(row=2, column=0, sticky="nsew", pady=10)
        self.rep_list = lst
        adm = "" if self.is_admin else t("  ·  requires administrator")
        tools = [
            ("dism_fix", N_("DISM repair"), N_("Repairs the Windows image using Windows Update. Recommended before SFC."),
             N_("15–30 min"), lambda it: self._repair(maintenance.DISM_RESTORE_CMD, t("DISM repair"), it.key)),
            ("sfc", N_("SFC scan"), N_("Checks protected system files and replaces corrupted ones with the originals."),
             N_("10–20 min"), lambda it: self._repair(maintenance.SFC_CMD, t("SFC scan"), it.key)),
            ("dism_scan", N_("DISM health scan"), N_("Only checks whether the Windows image is corrupted."),
             N_("5–10 min"), lambda it: self._repair(maintenance.DISM_CHECK_CMD, t("DISM health scan"), it.key)),
        ]
        restore = [
            ("rp", N_("Create restore point"),
             N_("Saves the current system state so you can go back if something goes wrong."),
             N_("~1 min"), lambda it: self._restore_point()),
        ]
        items = [Item("hdr_fix", "header", t("Scan and repair"), sub=t("Windows' built-in tools; the result appears in the log below and on "
                                                                    "the right of the row."))]
        items += [Item(k, "action", t(title), sub=t(d) + adm, right=f"⏱ {t(dur)}", action=t("Run"), callback=cb)
                  for k, title, d, dur, cb in tools]
        items += [Item("hdr_restore", "header", t("Restore"))]
        items += [Item(k, "action", t(title), sub=t(d) + adm, right=f"⏱ {t(dur)}", action=t("Create"), callback=cb)
                  for k, title, d, dur, cb in restore]
        items += [Item("rstrui", "action", t("System Restore"), sub=t("Go back to an earlier restore point (opens the Windows wizard)."),
                       action=t("Open"), callback=lambda it: system.open_target("rstrui.exe"))]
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
        """Finish: status card + result label on the right of the row."""
        if ok:
            self._rep_status("✔", t("{title} complete", title=title), detail, tone="good")
        else:
            self._rep_status("✖", t("{title} failed", title=title), detail, tone="warn")
        it = self.rep_list.get(key)
        if it:
            it.right, it.tone = (t("✔ done") if ok else t("✖ error")), ("good" if ok else "warn")
            self.rep_list.render_keep_scroll()

    def _rep_start(self, key: str, title: str) -> bool:
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return False
        self._rep_status("⟳", t("Running: {title}", title=title), t("This can take a while; don't close the window."), running=True)
        it = self.rep_list.get(key)
        if it:
            it.right, it.tone = t("⟳ running…"), "normal"
            self.rep_list.render_keep_scroll()
        return True

    def _repair(self, cmd, title: str = "Repair", key: str = ""):
        if not self.need_admin(t("Repair")):
            return
        if not self._rep_start(key, title):
            return
        holder: dict = {}

        def work():
            holder["rc"] = rc = maintenance.run_repair(cmd, self.repair_out)
            self.repair_out(t("[DONE] Exit code: {rc}", rc=rc))

        def done():
            rc = holder.get("rc", -1)
            self._rep_result(key, title, rc == 0, t("✔ No problems found, or they were repaired; see the log for details.")
                             if rc == 0 else t("✖ Exit code {code}. See the log below for details.",
                                               code=maintenance.rc_text(rc)))
        self.run_bg(work, done=done)

    def _restore_point(self):
        if not self.need_admin(t("Creating a restore point")):
            return
        if not self._rep_start("rp", t("Restore point")):
            return
        holder: dict = {}

        def work():
            holder["ok"] = debloat.create_restore_point("mrd-cln manual", self.repair_out)

        self.run_bg(work, done=lambda: self._rep_result(
            "rp", t("Restore point"), bool(holder.get("ok")),
            t("System state saved.") if holder.get("ok") else t("Couldn't create it; is System Protection turned on?")))

    # ================================================================= DIFFERENCE
    def _page_difference(self, f):
        self.page_header(f, t("Difference"), t("What has been added to this PC compared with a clean Windows 11 "
                                            "install. Read-only: nothing is changed or removed here."))
        # --- summary card: total + per-category counts + scan button
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.diff_count = self.stat(top, "Difference")
        self.diff_count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.diff_title = self.label(top, t("Not scanned yet"), size=16, weight="bold")
        self.diff_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.diff_sub = self._auto_wrap(self.label(top, t("Click «Scan» to compare this PC with a stock Windows 11 install."), role="sub", size=12, wraplength=430))
        self.diff_sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        self.diff_btn = self.button(top, t("Scan"), self._diff_scan, width=120)
        self.diff_btn.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")

        # --- result list: one header per category
        self.diff_list = self.make_list(f)
        self.diff_list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.diff_list.set_items([Item("hint", "text", t("Click «Scan» to see what was added."), tone="muted")])
        f.grid_rowconfigure(2, weight=1)

    def _diff_scan(self):
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        self.diff_btn.configure(state="disabled")
        self.diff_title.configure(text=t("Scanning…"))
        self.diff_sub.configure(text=t("Reading folders, PATH, context menus and installed programs. This "
                                       "takes a few seconds."))
        holder: dict = {}

        def work():
            res = difference.scan()
            # extract the program icons here (worker thread); the page turns them into images
            png = {id(e): icons.png_for(e.icon) for e in res.get(difference.PROGRAMS, []) if e.icon}
            for e in res.get(difference.FOLDERS, []):       # the app's own icon, else the normal folder icon
                exe = difference.folder_exe(e.path)
                png[id(e)] = (icons.png_for(exe) if exe else None) or icons.folder_png()
            holder["png"] = png
            holder["res"] = res

        self.run_bg(work, done=lambda: self._diff_show(holder.get("res"), holder.get("png")))

    def _png_image(self, png):
        """PNG bytes -> tk image ('' if there is no icon). Keeps a reference so Tk doesn't drop it."""
        if not png:
            return ""
        cache = self.__dict__.setdefault("_icon_cache", {})   # the same PNG (folder icon) shares one image
        if png in cache:
            return cache[png]
        import base64
        import tkinter as tk
        try:
            img = tk.PhotoImage(master=self, data=base64.b64encode(png))
        except Exception:
            return ""
        self.__dict__.setdefault("_icon_refs", []).append(img)
        cache[png] = img
        return img

    def _diff_show(self, res, pngs=None):
        self.diff_btn.configure(state="normal")
        if res is None:
            self.diff_title.configure(text=t("Scan failed"))
            self.diff_sub.configure(text=t("Could not read the system. Try again."))
            return
        p = self.pal
        counts = {k: len(res.get(k, [])) for k in difference.CATEGORIES}
        total = sum(counts.values())
        self.diff_count.configure(text=str(total), text_color=p["accent_text"] if total else p["good"])
        self.diff_title.configure(text=t("{total} additions found", total=total) if total else t("Matches a clean install"))
        self.diff_sub.configure(text="  ·  ".join(f"{t(DIFF_SHORT[k])}: {counts[k]}" for k in difference.CATEGORIES))
        items: list[Item] = []
        for cat in difference.CATEGORIES:
            entries = res.get(cat, [])
            items.append(Item(f"hdr_{cat}", "header", f"{t(difference.CATEGORY_TITLES[cat])} ({len(entries)})"))
            if not entries:
                items.append(Item(f"none_{cat}", "text", t("Nothing extra found."), tone="muted"))
            for i, e in enumerate(entries):
                it = Item(f"{cat}_{i}", "text", e.name, sub=e.detail)
                if cat in (difference.PROGRAMS, difference.FOLDERS):    # icon left of the name ("" = placeholder tile)
                    it.icon = self._png_image((pngs or {}).get(id(e)))
                items.append(it)
        self.diff_list.set_items(items)

    # ================================================================= UPDATES
    def _page_updates(self, f):
        self.page_header(f, t("Software Updates"), t("Check your installed apps with winget and update them in one click."))
        # --- summary card: big counter + status + progress bar + buttons
        top = self.card(f)
        top.grid(row=1, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)
        self.upd_count = self.stat(top, "Updates")
        self.upd_count.grid(row=0, column=0, rowspan=2, padx=(20, 14), pady=12, sticky="w")
        self.upd_title = self.label(top, t("Not checked yet"), size=16, weight="bold")
        self.upd_title.grid(row=0, column=1, sticky="sw", pady=(14, 0))
        self.upd_sub = self._auto_wrap(self.label(top, t("Click «Check» to find apps with available updates."),
                                                  role="sub", size=12, wraplength=430))
        self.upd_sub.grid(row=1, column=1, sticky="ew", pady=(0, 14))
        btns = ctk.CTkFrame(top, fg_color="transparent")
        btns.grid(row=0, column=2, rowspan=2, padx=14, pady=12, sticky="e")
        self.upd_btn_update = self.button(btns, t("Update selected"), self._upd_selected, kind="secondary",
                                          width=190)
        self.upd_btn_update.pack(side="right", padx=(8, 0))
        self.upd_btn_update.configure(state="disabled")
        self.upd_btn_check = self.button(btns, t("Check"), self._upd_check, width=120)
        self.upd_btn_check.pack(side="right")
        self.upd_bar = self.styled(ctk.CTkProgressBar, top, "progress", height=6, corner_radius=3)
        self.upd_bar.set(0)

        # --- package list
        self.upd_list = self.make_list(f, on_change=lambda it: self._upd_refresh())
        self.upd_list.grid(row=2, column=0, sticky="nsew", pady=10)
        self.upd_list.set_items([Item("hint", "text", t("Click «Check» to see whether your apps are up to date."), tone="muted")])
        log, self.upd_log, self.upd_out = self.make_log(f, height=110)
        log.grid(row=3, column=0, sticky="nsew")
        f.grid_rowconfigure(2, weight=4)
        f.grid_rowconfigure(3, weight=1)

    # status helpers
    def _upd_progress(self, value=None, indeterminate=False):
        """value=None: hide the bar; indeterminate: waiting animation."""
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
        """Updates the button text and the 'select all' row when the selection changes."""
        pkgs = [it for it in self._upd_packages() if it.enabled]
        sel = [it for it in pkgs if it.checked]
        self.upd_btn_update.configure(text=t("Update selected ({v})", v=len(sel)) if sel else t("Update selected"),
                                      state="normal" if sel and not self.busy else "disabled")
        allrow = self.upd_list.get("all")
        if allrow:
            allrow.action = t("Select none") if pkgs and len(sel) == len(pkgs) else t("Select all")
            allrow.right = f"{len(sel)}/{len(pkgs)} selected"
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

    # flows
    def _upd_check(self):
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        holder = {}

        def work():
            self.upd_out(t("» Checking for updates with winget…"))
            holder["res"] = maintenance.check_updates()

        self.upd_btn_check.configure(state="disabled")
        self.upd_btn_update.configure(state="disabled")
        self._upd_status("…", t("Checking…"), t("Querying winget sources, this may take a moment."))
        self._upd_progress(indeterminate=True)
        self.run_bg(work, done=lambda: self._upd_render(holder.get("res")))

    def _upd_render(self, res):
        from datetime import datetime
        self._upd_progress(None)
        self.upd_btn_check.configure(state="normal")
        stamp = t("Last checked {time}", time=f"{datetime.now():%H:%M}")
        if res is None or not res.ok:
            msg = res.message if res else t("The check couldn't be completed.")
            self._upd_status("!", t("Couldn't check"), msg, tone="warn")
            self.upd_list.set_items([Item("err", "text", msg, tone="warn")])
            self.upd_out("[ERROR] " + msg)
            self._upd_refresh()
            return
        ups = res.updates
        page_mods.dashboard.record_updates(self.settings, len(ups))
        if not ups:
            self._upd_status("✔", t("Everything is up to date"), t("{stamp} · no apps have updates.", stamp=stamp), tone="good")
            self.upd_list.set_items([Item("none", "text", t("✔  All your apps are up to date."), tone="good")])
            self.upd_out(t("No updates found."))
            self._upd_refresh()
            return
        self._upd_status(str(len(ups)), t("updates available"),
                         t("{stamp} · select the ones you want to update.", stamp=stamp))
        items = [Item("all", "action", t("Apps with pending updates"), sub=t("The version change is shown on the right."),
                      action=t("Select all"), callback=self._upd_toggle_all)]
        for u in ups:
            sub = f"{u.id}  ·  {u.source or 'winget'}"
            if u.truncated:
                sub += t("  ·  ID is truncated, can't be updated from here")
            items.append(Item(f"pkg:{u.id}", "check", u.name or u.id, sub=sub,
                              right=f"{u.current or '?'}  →  {u.available}", checked=not u.truncated,
                              enabled=not u.truncated, tone="muted" if u.truncated else "normal",
                              data={"pkg": u}))
        self.upd_list.set_items(items)
        self.upd_out(t("{v} updates found.", v=len(ups)))
        self._upd_refresh()
        self._upd_fetch_sizes([u for u in ups if not u.truncated])

    def _upd_fetch_sizes(self, ups: list) -> None:
        """Looks up every installer's download size in the background and shows it in the list."""
        self._upd_size_gen = gen = getattr(self, "_upd_size_gen", 0) + 1

        def work():
            for u in ups:
                if gen != self._upd_size_gen:       # a newer check replaced this list
                    return
                u.size = maintenance.installer_size(u.id, u.available)
                self.ui(self._upd_size_ready, gen, u)

        threading.Thread(target=work, daemon=True).start()

    def _upd_size_ready(self, gen: int, u) -> None:
        if gen != getattr(self, "_upd_size_gen", 0):
            return
        it = self.upd_list.get(f"pkg:{u.id}")
        if it is None:
            return
        base = f"{u.id}  ·  {u.source or 'winget'}"
        it.sub = base + (t("  ·  download {size}", size=maintenance.fmt_size(u.size)) if u.size
                         else t("  ·  size unknown"))
        self.upd_list.render_keep_scroll()
        pkgs = [x.data["pkg"] for x in self._upd_packages() if x.enabled]
        known = [x.size for x in pkgs if x.size]
        if known and self.active_tab == "Updates" and not self.busy:
            pending = len(pkgs) - sum(1 for x in pkgs if x.size is not None or x is u)
            tail = "" if not pending else t(" (+{n} sizes loading…)", n=pending)
            self.upd_sub.configure(text=t("Total download ≈ {v}{tail} · select the ones you want to update.", v=maintenance.fmt_size(sum(known)), tail=tail))

    def _upd_selected(self):
        sel = [it for it in self._upd_packages() if it.enabled and it.checked]
        if not sel:
            self.info(t("Select an app to update."))
            return
        n = len(sel)
        if self.settings["dry_run"]:
            for it in sel:
                self._upd_mark(it.key, t("dry run: would be updated"), "muted")
            self.upd_out(t("[DRY RUN] {n} apps would be updated: {names}", n=n, names=", ".join(it.text for it in sel)))
            return
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        names = "\n".join(f"  • {it.text}  ({it.data['pkg'].current} → {it.data['pkg'].available})"
                          for it in sel[:12]) + (t("\n  … and {n} more apps", n=n - 12) if n > 12 else "")
        if not self.ask(t("{n} apps will be updated:\n{names}\n\nPrograms being updated may close. "
                          "Continue?", n=n, names=names)):
            return
        result = {"ok": 0, "bytes": 0}

        def work():
            for i, it in enumerate(sel, 1):
                pkg = it.data["pkg"]
                versions = f"{pkg.current} → {pkg.available}"
                known = f" · {maintenance.fmt_size(pkg.size)}" if pkg.size else ""
                self.ui(self._upd_mark, it.key, t("⟳ starting…{known}", known=known), "normal")
                self.ui(self._upd_status, f"{i}/{n}", t("Updating: {text}", text=it.text), t("{versions}{known} · preparing…", versions=versions, known=known))
                self.ui(self._upd_progress, indeterminate=True)     # moving bar until real numbers arrive
                self.upd_out(f"» {it.text} ({pkg.id})")
                last = {"t": 0.0, "total": pkg.size, "phase": ""}

                def on_progress(p, i=i, it=it, versions=versions, last=last):
                    # repaint at most ~6 times a second (the final 100% always goes through)
                    now = time.monotonic()
                    frac = p.fraction
                    if now - last["t"] < 0.15 and (frac or 0) < 1:
                        return
                    last["t"] = now
                    pct = f"{frac * 100:.0f}%" if frac is not None else ""
                    if p.total:
                        last["total"] = p.total
                    if p.total and (p.done or 0) >= p.total:
                        # the whole installer is on disk: now it is being installed (no numbers for that)
                        if last["phase"] != "install":
                            last["phase"] = "install"
                            self.ui(self._upd_mark, it.key, t("⟳ installing…"), "normal")
                            self.ui(self._upd_status, f"{i}/{n}", t("Installing: {text}", text=it.text),
                                    t("{versions} · downloaded {v} · installing… if a Windows permission "
                                      "(UAC) prompt appears, approve it", versions=versions, v=maintenance.fmt_size(p.total)))
                            self.ui(self._upd_progress, indeterminate=True)
                        return
                    last["phase"] = "download"
                    if p.total:
                        size = f"{maintenance.fmt_size(p.done)} / {maintenance.fmt_size(p.total)}"
                        right, sub = f"⟳ {size}", t("{versions} · Downloading {size} ({pct})", versions=versions, size=size, pct=pct)
                    else:
                        of = t(" of {size}", size=maintenance.fmt_size(last["total"])) if last["total"] else ""
                        right, sub = f"⟳ {pct}{of}", t("{versions} · Working… {pct}{of}", versions=versions, pct=pct, of=of)
                    self.ui(self._upd_mark, it.key, right, "normal")
                    self.ui(self._upd_status, f"{i}/{n}", t("Updating: {text}", text=it.text), sub)
                    if frac is not None:
                        self.ui(self._upd_progress, (i - 1 + frac) / n)

                rc = maintenance.upgrade_one(pkg.id, self.upd_out, on_progress, size=pkg.size, version=pkg.available)
                size = f" · {maintenance.fmt_size(last['total'])}" if last["total"] else ""
                if rc == 0:
                    result["ok"] += 1
                    result["bytes"] += last["total"] or 0
                    self.ui(self._upd_mark, it.key, f"✔ {pkg.available}{size}", "good", checked=False, enabled=False)
                else:
                    self.ui(self._upd_mark, it.key, t("✖ failed ({v})", v=maintenance.rc_text(rc)), "warn")
                    self.upd_out(t("[ERROR] {text}: exit code {v}", text=it.text, v=maintenance.rc_text(rc)))
                self.ui(self._upd_progress, i / n)

        def done():
            ok = result["ok"]
            self._upd_progress(None)
            self.upd_btn_check.configure(state="normal")
            tone = "good" if ok == n else "warn"
            got = t("{size} downloaded. ", size=maintenance.fmt_size(result["bytes"])) if result["bytes"] else ""
            self._upd_status(f"{ok}/{n}", t("Updates complete") if ok == n else t("Some updates failed"),
                             got + (t("See the log below for details.") if ok == n
                                    else t("See the log below for details on the failed ones.")), tone=tone)
            self.upd_out(t("[DONE] {ok}/{n} apps updated.", ok=ok, n=n) + (f" {got.strip()}" if got else ""))
            self._upd_refresh()

        self.upd_btn_check.configure(state="disabled")
        self.upd_btn_update.configure(state="disabled")
        self._upd_progress(0)
        self.run_bg(work, done=done)

    # =================================================================== THEME
    GLASS_SUB = ("The whole window becomes tinted frosted glass and the cards float on it as translucent "
                 "layers. Dark themes only; when off, a solid color is used. On first run it is turned off "
                 "automatically if the window is slow with it.")
    GLASS_SUB_LIGHT = "Not available in the Light theme. Pick a dark theme to use glass."
    GLASS_SUB_UNSUPPORTED = "  (Not supported on this Windows version: requires Windows 11 22H2+.)"

    def _page_theme(self, f):
        self.page_header(f, t("Appearance"), t("Click a theme; it's applied and saved right away."))
        # --- theme preview cards: each one is a mini window drawn in that theme's OWN colors
        box = self.card(f)
        box.grid(row=1, column=0, sticky="ew")
        hdr = ctk.CTkFrame(box, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(14, 2))
        self.label(hdr, t("THEME"), role="accent", size=12, weight="bold").pack(side="left")
        self.theme_hint = self.label(hdr, "", role="sub", size=11)
        self.theme_hint.pack(side="right")
        grid = ctk.CTkFrame(box, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(2, 12))
        self._theme_cards: dict[str, dict] = {}
        cols = 4
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1, uniform="theme")
        for i, (name, tp) in enumerate(THEMES.items()):
            p = self.pal
            card = ctk.CTkFrame(grid, corner_radius=10, border_width=2, fg_color=p["card2"], border_color=p["sep"])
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
            sub = self.label(card, t("Dark · supports glass") if tp["glass"] else t("Light · solid background"), role="sub",
                             size=11)
            sub.pack(anchor="w", padx=12, pady=(0, 10))
            for w in (card, cv, row, nm, mark, sub):
                w.bind("<Button-1>", lambda e, n=name: self._pick_theme(n))
                w.bind("<Enter>", lambda e, n=name: self._theme_card_hover(n, True), add="+")
                w.bind("<Leave>", lambda e, n=name: self._theme_card_hover(n, False), add="+")
                w.configure(cursor="hand2")
            self._theme_cards[name] = {"card": card, "mark": mark}
        # --- effects: content-sized card (header + one toggle row), not stretched to the page height
        self.theme_list = self.make_list(f, fit_content=True)  # single item (glass) works via its own callback
        self.theme_list.grid(row=2, column=0, sticky="new", pady=(10, 0))
        self.theme_list.grid_propagate(False)
        self.theme_list.set_items([
            Item("hdr_fx", "header", t("Effects")),
            Item("glass", "toggle", t("Glass effect (acrylic)"), sub=self.GLASS_SUB,
                 checked=bool(self.settings.get("glass", True)), callback=self._toggle_glass)])
        # the glass row's sub text and enabled state depend on the theme; repaint cards and row together
        self._paint_theme_cards()

    @staticmethod
    def _draw_theme_mock(cv, t: dict) -> None:
        """A small window mock-up in the theme's own colors: sidebar, header card, list."""
        cv.delete("all")
        w, h = max(cv.winfo_width(), 120), max(cv.winfo_height(), 60)

        def rr(x0, y0, x1, y1, r, **kw):
            _rounded(cv, x0, y0, x1, y1, r, **kw)

        sx = int(w * 0.27)
        rr(5, 5, sx, h - 5, 7, fill=t["side"], outline=t["sep"])
        cv.create_line(12, 15, sx - 16, 15, fill=t["accent_text"], width=3, capstyle="round")
        rr(10, 26, sx - 6, 38, 4, fill=t["accent"], outline="")
        for k in range(3):
            yy = 47 + k * 10
            cv.create_line(14, yy, sx - 18 - k * 6, yy, fill=t["subtext"], width=2, capstyle="round")
        cx = sx + 6
        rr(cx, 5, w - 5, 27, 6, fill=t["card"], outline=t["sep"])
        cv.create_line(cx + 8, 13, cx + 8 + (w - cx) * 0.35, 13, fill=t["text"], width=3, capstyle="round")
        cv.create_line(cx + 8, 20, cx + 8 + (w - cx) * 0.55, 20, fill=t["subtext"], width=2, capstyle="round")
        rr(cx, 32, w - 5, h - 5, 6, fill=t["card"], outline=t["sep"])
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
        if getattr(self, "_theme_cards", None):
            p = self.pal
            for name, parts in self._theme_cards.items():
                on = name == self.theme_name
                parts["card"].configure(fg_color=p["card2"], border_color=p["accent"] if on else p["sep"])
                parts["mark"].configure(text=t("✓ Selected") if on else "", text_color=p["accent_text"])
            self.theme_hint.configure(text=t("Active theme: {theme_name}", theme_name=self.theme_name))
        lst = getattr(self, "theme_list", None)
        if lst is not None and lst.get("glass") is not None:
            # glass is only used by dark themes; the saved setting itself is left untouched here
            theme_ok = bool(THEMES.get(self.theme_name, {}).get("glass"))
            sys_ok = glass.supported()
            if not theme_ok:
                sub = self.GLASS_SUB_LIGHT
            else:
                sub = self.GLASS_SUB + ("" if sys_ok else self.GLASS_SUB_UNSUPPORTED)
            lst.update_item("glass", sub=sub, enabled=theme_ok and sys_ok,
                            checked=bool(self.settings.get("glass", True)))

    def _theme_card_hover(self, name: str, inside: bool) -> None:
        if name == self.theme_name:
            return
        p = self.pal
        self._theme_cards[name]["card"].configure(border_color=p["box"] if inside else p["sep"])

    def _pick_theme(self, name: str) -> None:
        if name != self.theme_name:
            self._set_theme(name)

    def _set_theme(self, name):
        self.settings["theme"] = name
        self.apply_theme(name)  # initial=False: also repaints the theme cards

    def _toggle_glass(self, it, value):
        self.settings["glass"] = bool(value)
        self.settings["glass_user_set"] = True  # an explicit choice: the automatic check never overrides it
        self._glass_failed = False  # let the user retry
        self.after(10, lambda: self.apply_theme(self.theme_name))
        return True

    # first-run glass performance check (see glass_probe.py)
    GLASS_PROBE_ENABLED = True   # tests set this to False
    GLASS_AUTO_OFF_MSG = N_("Glass effect turned off automatically: the window was slow with it.")

    def _maybe_probe_glass(self) -> None:
        """Runs once, only when glass is really on and the user has not chosen it themselves."""
        if self.GLASS_PROBE_ENABLED and self._idle_job is not None:
            self.after(500, self._maybe_probe_glass)    # pages still being built would count as lag
            return
        if (not self.GLASS_PROBE_ENABLED or not self.glass_mode or not self.glass_on
                or self.settings.get("glass_auto_checked") or self.settings.get("glass_user_set")):
            return
        probe = glass_probe.Probe(schedule=self.after, redraw=self._glass_probe_redraw,
                                  on_done=self._finish_glass_probe)
        probe.start()

    def _glass_probe_redraw(self) -> None:
        """One full repaint, timed by the probe."""
        self._paint_bg(self.pal["bg"])
        self._paint_theme_cards()
        self.update_idletasks()

    def _finish_glass_probe(self, laggy: bool) -> None:
        if self.settings.get("glass_user_set"):  # the user toggled glass during the check: their choice wins
            return
        self.settings["glass_auto_checked"] = True
        if laggy and self.glass_on:
            self.settings["glass"] = False
            self._glass_failed = False
            self.apply_theme(self.theme_name)   # switches to the solid background and updates the Theme row
            self._set_status(t(self.GLASS_AUTO_OFF_MSG))

    # ================================================================ SETTINGS
    AUTO_SUB = N_("Applies safe improvements when the app starts. Not allowed if another optimization program is "
                  "installed or running.")

    INTERVALS = [(N_("Every 6 hours"), 6), (N_("Every 12 hours"), 12), (N_("Once a day"), 24),
                 (N_("Every 3 days"), 72), (N_("Once a week"), 168)]
    FILE_AGES = [(N_("Older than 1 hour"), 1), (N_("Older than 6 hours"), 6), (N_("Older than 24 hours"), 24),
                 (N_("Older than 3 days"), 72), (N_("Older than 1 week"), 168)]

    def _choice_label(self, options, value, default):
        return next((lbl for lbl, v in options if v == value), default)

    def _page_settings(self, f):
        self.page_header(f, t("Settings"), t("Automatic speed-up, safety and app preferences. Changes are saved "
                                          "right away."))
        self._language_card(f).grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.set_list = self.make_list(f)
        self.set_list.grid(row=2, column=0, sticky="nsew")
        s = self.settings
        save = lambda it, v: self._save_value(it.key, v)   # noqa: E731
        intervals = [(t(lbl), v) for lbl, v in self.INTERVALS]       # translated when the page is built
        file_ages = [(t(lbl), v) for lbl, v in self.FILE_AGES]
        admin_row = (
            Item("admin", "text", t("✔  Running as administrator; all features are available."),
                 tone="good")
            if self.is_admin else
            Item("admin", "action", t("Restart as administrator"),
                 sub=t("Currently running as a standard user. Debloat, repair and the sign-in "
                       "task need administrator rights."),
                 action=t("Elevate"), callback=lambda it: self._relaunch_ask()))
        self.set_list.set_items([
            Item("hdr_auto", "header", t("Automatic speed-up"),
                 sub=t("Automatic mode can't be turned on if another optimization program is "
                       "present.")),
            Item("auto_optimize", "toggle", t("Automatic PC speed-up"), sub=t(self.AUTO_SUB),
                 checked=bool(s["auto_optimize"]), callback=self._toggle_auto),
            Item("auto_interval_hours", "choice", t("How often to run"), sub=t("Automatic improvements run at most this often."),
                 right=self._choice_label(intervals, s["auto_interval_hours"], t("Once a day")),
                 data={"options": intervals}, callback=save),
            Item("auto_include_debloat", "toggle", t("Include Win11Debloat performance settings"),
                 sub=t("Turns off background load such as telemetry, Bing, suggestions and "
                       "game recording (reversible)."),
                 checked=bool(s["auto_include_debloat"]), callback=self._toggle_simple),
            Item("task", "toggle", t("Run in the background at sign-in"),
                 sub=t("Adds a task to Task Scheduler (requires administrator)."), checked=False, callback=self._toggle_task),
            Item("hdr_clean", "header", t("Cleanup")),
            Item("min_file_age_hours", "choice", t("Keep recent files"),
                 sub=t("Temporary files newer than this aren't deleted; files of open "
                       "programs are kept."),
                 right=self._choice_label(file_ages, s["min_file_age_hours"], t("Older than 24 hours")),
                 data={"options": file_ages}, callback=save),
            Item("hdr_safe", "header", t("Safety")),
            Item("create_restore_point", "toggle", t("Create a restore point before changes"),
                 sub=t("Recommended. If it can't be created, system settings are left "
                       "unchanged."),
                 checked=bool(s["create_restore_point"]), callback=self._toggle_simple),
            Item("dry_run", "toggle", t("Dry run mode"),
                 sub=t("No files are deleted and no settings change; it only shows what would "
                       "be done."),
                 checked=bool(s["dry_run"]), callback=self._toggle_simple),
            Item("hdr_tools", "header", t("Tools")),
            Item("conflicts", "action", t("Check for conflicting programs"),
                 sub=t("Looks for programs like CCleaner, Razer Cortex and Advanced "
                       "SystemCare."),
                 action=t("Check"), callback=lambda it: self._check_conflicts()),
            Item("auto_now", "action", t("Apply safe improvements now"),
                 sub=t("Runs what automatic mode does, once, right now."),
                 action=t("Run"), callback=lambda it: self._auto_now()),
            Item("hdr_app", "header", t("App")),
            admin_row,
            Item("data_dir", "action", t("Settings and log folder"), sub=str(paths.data_dir()),
                 action=t("Open folder"), callback=lambda it: system.open_target(str(paths.data_dir()))),
            Item("about", "text", f"{APP_NAME} v{VERSION}  ·  Win11Debloat "
                                  f"{self.bridge.version if self.bridge else '—'}  ·  GPL-3.0", tone="muted"),
        ])
        log, self.set_log, self.set_out = self.make_log(f, height=90)
        log.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        f.grid_rowconfigure(2, weight=1)
        threading.Thread(target=lambda: self.ui(lambda v: self.set_list.update_item("task", checked=v),
                                                maintenance.task_exists()), daemon=True).start()

    LANG_GLYPH = ""   # Segoe Fluent Icons: "Language"

    def _language_card(self, page):
        """Language picker: the language icon, a title and a drop-down with the native + English names."""
        card = self.card(page)
        card.grid_columnconfigure(1, weight=1)
        self.lang_icon = self.styled(ctk.CTkLabel, card, "langicon", text=self.LANG_GLYPH, font=(FONT_ICON, 20),
                                     width=44, height=44, corner_radius=10)
        self.lang_icon.grid(row=0, column=0, rowspan=2, padx=(18, 12), pady=12, sticky="w")
        self.label(card, t("Language"), size=15, weight="bold").grid(row=0, column=1, sticky="sw", pady=(12, 0))
        self.lang_hint = self._auto_wrap(self.label(card, t("The interface language changes right away."),
                                                    role="sub", size=12, wraplength=480))
        self.lang_hint.grid(row=1, column=1, sticky="new", pady=(0, 12))
        self.lang_names = {code: i18n.lang_name(code) for code, _, _ in i18n.LANGS}      # Turkish first
        self.lang_menu = self.styled(ctk.CTkOptionMenu, card, "option", values=list(self.lang_names.values()),
                                     command=self._on_language, width=240, height=36, dynamic_resizing=False,
                                     font=(FONT_TEXT, 13), dropdown_font=(FONT_TEXT, 13))
        self.lang_menu.set(self.lang_names.get(self.settings["language"], self.lang_names[i18n.DEFAULT]))
        self.lang_menu.grid(row=0, column=2, rowspan=2, padx=18, pady=12, sticky="e")
        return card

    def _on_language(self, label: str) -> None:
        code = next((c for c, n in self.lang_names.items() if n == label), i18n.DEFAULT)
        if code == i18n.current():
            return
        self.settings["language"] = code
        if self.busy:       # a task is running: its widgets can't be rebuilt now
            self.lang_hint.configure(text=t("The interface language is applied after the app is restarted."))
            return
        # not inside the menu's own callback: the menu is destroyed by the rebuild
        self.after(30, self._rebuild_ui, code)

    def _rebuild_ui(self, code: str, tab: Optional[str] = None) -> None:
        """Switches the interface language right away: rebuilds the sidebar and every page in the new language."""
        if self.busy:
            return
        tab = tab or self.active_tab
        i18n.set_language(code)
        self._ui_lang = code
        _resolve_fonts(code)
        for key, font in self.fonts.items():              # the canvas lists share these objects
            font.configure(family=FONT_DISPLAY if key == "head" else FONT_TEXT)
        if self._pulse_job:
            try:
                self.after_cancel(self._pulse_job)
            except Exception:
                pass
            self._pulse_job = None
        if self._idle_job is not None:
            self.after_cancel(self._idle_job)
            self._idle_job = None
        # theme changes look these up: they must not point at destroyed widgets while pages are pending
        for attr in ("_theme_cards", "theme_list", "clean_total", "speed_score", "upd_count", "diff_count",
                     "db_btn_apply"):
            self.__dict__.pop(attr, None)
        for child in list(self.winfo_children()):
            child.destroy()
        self.themed, self.lists, self.logs, self.nav, self.frames = [], [], [], {}, {}
        self._build_shell()
        self.apply_theme(self.theme_name, initial=True)
        self.switch_tab(tab if tab in TAB_NAMES else TAB_NAMES[0])
        self._schedule_idle_build(self.IDLE_BUILD_DELAY)
        self.update_idletasks()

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
            self.set_out(t("[SETTING] Automatic speed-up turned off."))
            return True
        self.set_list.update_item("auto_optimize", enabled=False, sub=t("Checking for conflicting programs…"))
        self.set_out(t("[CHECK] Looking for conflicting optimization programs…"))
        threading.Thread(target=lambda: self.ui(self._finish_toggle_auto, conflicts.detect()), daemon=True).start()
        return False   # the switch stays off until the result arrives

    def _finish_toggle_auto(self, found):
        if found:
            self.settings["auto_optimize"] = False
            self.set_list.update_item("auto_optimize", enabled=True, checked=False, sub=t(self.AUTO_SUB))
            self.set_out("[BLOCKED] " + ", ".join(str(c) for c in found))
            self.warn(conflicts.blocking_message(found))
            return
        self.settings["auto_optimize"] = True
        self.set_list.update_item("auto_optimize", enabled=True, checked=True, sub=t(self.AUTO_SUB))
        self.set_out(t("[SETTING] Automatic speed-up is ON. No conflicting programs found."))

    def _toggle_task(self, it, value):
        if not self.need_admin(t("Task Scheduler")):
            return False
        if value and not self.settings["auto_optimize"]:
            self.info(t("Turn on «Automatic PC speed-up» first."))
            return False

        def work():
            ok = maintenance.set_autorun(value, self.set_out)
            self.ui(lambda: self.set_list.update_item("task", checked=value if ok else not value))
        self.run_bg(work)
        return False

    def _check_conflicts(self):
        def work():
            found = conflicts.detect()
            self.set_out(t("No conflicting programs. ✓") if not found else "\n".join(f"  • {c}" for c in found))
            if found:
                self.ui(self.warn, conflicts.blocking_message(found))
        self.run_bg(work)

    def _auto_now(self):
        def work():
            res = optimizer.auto_optimize(self.settings, log=self.set_out, force=True)
            if res.conflicts:
                self.ui(self.warn, conflicts.blocking_message(res.conflicts))
            else:
                self.set_out(t("[AUTO] {reason} Applied: {applied}", reason=res.reason,
                               applied=", ".join(res.applied) or t("none")))
        if self.busy:
            self.warn(t("Another task is still running, please wait."))
            return
        if self.settings["dry_run"] or self.ask(t("Safe improvements will now be applied automatically. Continue?")):
            self.run_bg(work)

    def _relaunch(self):
        if system.relaunch_as_admin():
            self.destroy()

    def _startup_auto(self):
        self._build_page("Settings")    # the log and the switch live there

        def work():
            res = optimizer.auto_optimize(self.settings, log=self.set_out)
            if res.conflicts:
                self.settings["auto_optimize"] = False
                self.ui(lambda: self.set_list.update_item("auto_optimize", checked=False))
                self.ui(self.warn, conflicts.blocking_message(res.conflicts) +
                        t("\n\nAutomatic speed-up has been turned off."))
            elif res.ran:
                self.set_out(t("[AUTO] Ran at startup. Applied: {applied}", applied=", ".join(res.applied) or t("none")))
        self.run_bg(work)


def run_gui(dry_run: bool = False) -> int:
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # crisp text (high DPI)
    except Exception:
        pass
    try:
        import ctypes   # own taskbar identity: the taskbar shows the app icon, not Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mrdarwinjs.mrdcleaner")
    except Exception:
        pass
    ctk.set_default_color_theme("blue")
    app = App(dry_run=dry_run)
    app.mainloop()
    return 0
