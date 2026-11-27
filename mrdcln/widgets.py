"""Tek tuval (canvas) uzerine cizilen liste.

customtkinter'in kaydirilabilir cercevesi her satir icin ayri yerel pencere
olusturur; yuzlerce satirda kaydirirken yazilar kayar/ust uste biner.
CanvasList tum satirlari TEK bir tk.Canvas uzerine cizer: kaydirma tek
bir boyama islemidir, yazilar her an keskin kalir.

Satir turleri: header, text, check, radio, toggle, action, choice.
choice: sagda secili degeri gosteren hap; tiklayinca acilir menu (data["options"] = [(etiket, deger), ...]).
"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass, field
from typing import Callable, Optional

import customtkinter as ctk


@dataclass
class Item:
    key: str
    kind: str                      # header | text | check | radio | toggle | action | choice
    text: str
    sub: str = ""
    right: str = ""                # sag tarafta kucuk yazi (boyut, etiket)
    tone: str = "normal"           # normal | warn | muted | good
    group: str = ""                # radio grubu
    checked: bool = False
    enabled: bool = True
    action: str = ""               # action dugmesi yazisi
    callback: Optional[Callable] = None
    data: dict = field(default_factory=dict)


def tr_upper(text: str) -> str:
    """Turkce buyuk harf: i -> İ, ı -> I (str.upper() 'i'yi 'I' yapar)."""
    return text.replace("i", "İ").replace("ı", "I").upper()


def _rounded_pts(x0, y0, x1, y1, r):
    return [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
            x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]


def _rounded(canvas, x0, y0, x1, y1, r, **kw):
    return canvas.create_polygon(_rounded_pts(x0, y0, x1, y1, r), smooth=True, **kw)


class CanvasList(ctk.CTkFrame):
    PAD_X = 14
    BOX = 20

    def __init__(self, master, palette: Callable[[], dict], fonts: dict,
                 on_change: Optional[Callable[[Item], None]] = None, **kw):
        kw.setdefault("corner_radius", 14)
        kw.setdefault("border_width", 1)
        super().__init__(master, **kw)
        self.palette = palette
        self.fonts = fonts
        self.on_change = on_change
        self.items: list[Item] = []
        self.rows: list[tuple[int, int, Item, tuple]] = []   # y0, y1, item, aksiyon kutusu
        self.anchors: dict[str, int] = {}
        self._hover: Optional[Item] = None
        self._pending = None
        self._width = 0

        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, yscrollincrement=1)
        p = palette()
        self.canvas.configure(bg=p["card"])
        self.scroll = ctk.CTkScrollbar(self, command=self.canvas.yview, width=12, button_color=p["box"],
                                       button_hover_color=p["subtext"])
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=8)
        self.scroll.grid(row=0, column=1, sticky="ns", padx=(2, 6), pady=10)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda e: self._set_hover(None))
        for w in (self.canvas, self):
            w.bind("<Enter>", self._bind_wheel)
            w.bind("<Leave>", self._unbind_wheel, add="+")

    # ------------------------------------------------------------------ API
    def set_items(self, items: list[Item]) -> None:
        self.items = items
        self.canvas.yview_moveto(0)
        self.render()

    def get(self, key: str) -> Optional[Item]:
        return next((i for i in self.items if i.key == key), None)

    def update_item(self, key: str, **changes) -> None:
        it = self.get(key)
        if it:
            for k, v in changes.items():
                setattr(it, k, v)
            self.render()

    def scroll_to(self, key: str) -> None:
        self.canvas.update_idletasks()
        y = self.anchors.get(key)
        region = self.canvas.bbox("all")
        if y is not None and region:
            self.canvas.yview_moveto(max(0.0, (y - 6) / max(1, region[3])))

    def checked(self, kind: str = "check") -> list[Item]:
        return [i for i in self.items if i.kind == kind and i.checked]

    # --------------------------------------------------------------- render
    def _on_configure(self, event):
        if abs(event.width - self._width) > 2:
            self._width = event.width
            if self._pending:
                self.after_cancel(self._pending)
            self._pending = self.after(40, self.render)

    # olculer: tum satirlarda ayni ritim
    ROW_MIN = 46          # en kucuk satir yuksekligi
    ROW_PAD = 11          # satir ici dikey bosluk
    CTRL_H = 30           # aksiyon dugmesi / secim hapi yuksekligi
    BTN_MIN = 92          # aksiyon dugmesi en kucuk genisligi
    TOGGLE_W, TOGGLE_H = 42, 24
    HOVER_KINDS = ("check", "radio", "toggle", "choice")

    def render(self) -> None:
        self._pending = None
        c, p, f = self.canvas, self.palette(), self.fonts
        c.configure(bg=p["card"])
        c.delete("all")
        self.rows, self.anchors = [], {}
        self._shapes: dict[str, tuple[int, str, str]] = {}   # key -> (sekil id, normal renk, hover rengi)
        w = max(self.canvas.winfo_width(), 200)
        self._row_w = w     # NOT: self._w Tkinter'in widget yolu; asla ustune yazma
        x = self.PAD_X
        y = 6
        # tek hover vurgusu: satir degisince yalnizca tasinir (tum tuval yeniden cizilmez)
        self._hl = _rounded(c, 0, 0, 1, 1, 10, fill=p["hover"], outline="", state="hidden")
        for idx, it in enumerate(self.items):
            y0 = y
            # "good" yalnizca sagdaki durum yazisini yesil yapar; baslik okunur kalir
            tones = {"warn": p["warn"], "muted": p["subtext"]}
            if it.kind == "text":
                tones["good"] = p["good"]          # bilgi mesajlari ("✔ her sey guncel") yesil kalir
            color = tones.get(it.tone, p["text"])
            if not it.enabled:
                color = p["subtext"]
            if it.kind == "header":
                if idx:
                    y += 18
                    c.create_line(x, y - 9, w - x, y - 9, fill=p["border"])
                self.anchors[it.key] = y
                # vurgu cubugu + baslik (+ istege bagli sag sayac)
                _rounded(c, x, y + 4, x + 4, y + 18, 2, fill=p["accent"], outline="")
                t = c.create_text(x + 12, y + 3, text=tr_upper(it.text), anchor="nw", font=f["head"],
                                  fill=p["accent_text"])
                if it.right:
                    c.create_text(w - x, y + 3, text=it.right, anchor="ne", font=f["small_b"], fill=p["subtext"])
                y = c.bbox(t)[3] + 6
                if it.sub:
                    s = c.create_text(x + 12, y, text=it.sub, anchor="nw", font=f["small"], fill=p["subtext"],
                                      width=w - 2 * x - 12)
                    y = c.bbox(s)[3] + 6
                y += 2
                self.rows.append((y0, y, it, ()))
                continue
            if it.kind == "text":
                t = c.create_text(x, y + 8, text=it.text, anchor="nw", font=f["body"], fill=color, width=w - 2 * x)
                y = c.bbox(t)[3] + 10
                self.rows.append((y0, y, it, ()))
                continue

            # sag taraf genisligi: aksiyon dugmesi / toggle / secim hapi / etiket
            right_w = 0
            btn_box: tuple = ()
            if it.kind == "action" and it.action:
                right_w = max(self.BTN_MIN, f["button"].measure(it.action) + 30) + 10
            elif it.kind == "toggle":
                right_w = self.TOGGLE_W + 14
            elif it.kind == "choice":
                right_w = f["small_b"].measure(f"{it.right}  ▾") + 40
            if it.right and it.kind != "choice":
                right_w += f["small"].measure(it.right) + 16

            text_x = x + (self.BOX + 14 if it.kind in ("check", "radio") else 0)
            wrap = max(120, w - text_x - x - right_w)
            t = c.create_text(text_x, y + self.ROW_PAD, text=it.text, anchor="nw",
                              font=f["body_b"] if it.kind == "action" else f["body"], fill=color, width=wrap)
            by = c.bbox(t)[3]
            if it.sub:
                s = c.create_text(text_x, by + 3, text=it.sub, anchor="nw", font=f["small"],
                                  fill=p["subtext"] if it.enabled else p["box"], width=wrap)
                by = c.bbox(s)[3]
            y1 = max(by + self.ROW_PAD, y + self.ROW_MIN)
            mid = (y0 + y1) // 2

            if it.kind in ("check", "radio"):
                b0, b1 = mid - self.BOX // 2, mid + self.BOX // 2
                on = it.checked
                edge = p["accent"] if on else (p["box"] if it.enabled else p["border"])
                if it.kind == "check":
                    _rounded(c, x, b0, x + self.BOX, b1, 6, fill=p["accent"] if on else p["card"], outline=edge, width=2)
                    if on:
                        c.create_line(x + 5, mid, x + 9, mid + 4, x + 15, mid - 4, fill="#ffffff", width=2.4,
                                      capstyle="round", joinstyle="round")
                else:
                    c.create_oval(x, b0, x + self.BOX, b1, outline=edge, width=2, fill=p["card"])
                    if on:
                        c.create_oval(x + 5, b0 + 5, x + self.BOX - 5, b1 - 5, fill=p["accent"], outline="")
            rx = w - x
            if it.kind == "toggle":
                on = it.checked
                tw_, th = self.TOGGLE_W, self.TOGGLE_H
                track = p["accent"] if on else p["box"]
                if not it.enabled:
                    track = p["border"]
                _rounded(c, rx - tw_, mid - th // 2, rx, mid + th // 2, th // 2, fill=track, outline="")
                r = th // 2 - 3
                kx = rx - th // 2 if on else rx - tw_ + th // 2
                c.create_oval(kx - r, mid - r, kx + r, mid + r,
                              fill="#ffffff" if it.enabled else p["subtext"], outline="")
                rx -= tw_ + 14
            if it.kind == "action" and it.action:
                tw = max(self.BTN_MIN, f["button"].measure(it.action) + 30)
                h = self.CTRL_H // 2
                btn_box = (rx - tw, mid - h, rx, mid + h)
                normal = p["accent"] if it.enabled else p["box"]
                shape = _rounded(c, *btn_box, 9, fill=p["accent_hover"] if self._hover is it else normal, outline="")
                self._shapes[it.key] = (shape, normal, p["accent_hover"])
                c.create_text((btn_box[0] + btn_box[2]) // 2, mid, text=it.action, font=f["button"], fill="#ffffff")
                rx -= tw + 10
            if it.kind == "choice":
                label = f"{it.right}  ▾"
                tw = f["small_b"].measure(label) + 30
                h = self.CTRL_H // 2
                btn_box = (rx - tw, mid - h, rx, mid + h)
                shape = _rounded(c, *btn_box, 9, fill=p["hover"] if self._hover is it else p["card2"],
                                 outline=p["border"])
                self._shapes[it.key] = (shape, p["card2"], p["hover"])
                c.create_text((btn_box[0] + btn_box[2]) // 2, mid, text=label, font=f["small_b"], fill=p["text"])
            elif it.right:
                rc = {"warn": p["warn"], "good": p["good"]}.get(it.tone, p["subtext"])
                c.create_text(rx - 4, mid, text=it.right, anchor="e", font=f["small_b"], fill=rc)
            self.rows.append((y0, y1, it, btn_box))
            y = y1
        c.tag_lower(self._hl)
        self._place_hover()
        c.configure(scrollregion=(0, 0, w, y + 8))

    def _place_hover(self) -> None:
        """Hover vurgusunu ve dugme rengini gunceller (yeniden cizim yok)."""
        c = self.canvas
        it = self._hover
        row = next((r for r in self.rows if r[2] is it), None) if it is not None else None
        if row and it.kind in self.HOVER_KINDS and it.enabled:
            y0, y1 = row[0], row[1]
            x = self.PAD_X
            c.coords(self._hl, *_rounded_pts(x - 8, y0 + 2, self._row_w - x + 8, y1 - 2, 10))
            c.itemconfigure(self._hl, state="normal")
        else:
            c.itemconfigure(self._hl, state="hidden")
        for key, (shape, normal, hover) in self._shapes.items():
            c.itemconfigure(shape, fill=hover if (it is not None and it.key == key) else normal)

    # ---------------------------------------------------------- etkilesim
    def _row_at(self, event):
        cy = self.canvas.canvasy(event.y)
        for y0, y1, it, box in self.rows:
            if y0 <= cy < y1:
                return it, box, self.canvas.canvasx(event.x), cy
        return None, (), 0, 0

    def _set_hover(self, it):
        if it is not self._hover:
            self._hover = it
            if getattr(self, "_shapes", None) is None:
                self.render_keep_scroll()
            else:
                self._place_hover()

    def render_keep_scroll(self):
        top = self.canvas.yview()[0]
        self.render()
        self.canvas.yview_moveto(top)

    def _on_motion(self, event):
        it, box, cx, cy = self._row_at(event)
        clickable = it is not None and it.enabled and (
            it.kind in ("check", "radio", "toggle", "choice") or (box and box[0] <= cx <= box[2]))
        self.canvas.configure(cursor="hand2" if clickable else "")
        self._set_hover(it if clickable else None)

    def _on_click(self, event):
        it, box, cx, cy = self._row_at(event)
        if it is None or not it.enabled:
            return
        if it.kind == "check":
            it.checked = not it.checked
        elif it.kind == "radio":
            for o in self.items:
                if o.kind == "radio" and o.group == it.group:
                    o.checked = o is it
        elif it.kind == "toggle":
            new = not it.checked
            if it.callback and it.callback(it, new) is False:
                return
            it.checked = new
        elif it.kind == "choice":
            self._popup_choice(it, event)
            return
        elif it.kind == "action":
            if box and box[0] <= cx <= box[2] and box[1] <= cy <= box[3] and it.callback:
                it.callback(it)
            return
        else:
            return
        self.render_keep_scroll()
        if self.on_change:
            self.on_change(it)

    def _popup_choice(self, it: Item, event) -> None:
        p, f = self.palette(), self.fonts
        # tek menu yeniden kullanilir (her tiklamada yeni tk.Menu olusturup sizdirmamak icin);
        # renkler her acilista guncellenir ki tema degisimi yansisin
        menu = getattr(self, "_choice_menu", None)
        if menu is None:
            menu = self._choice_menu = tk.Menu(self, tearoff=0, bd=0, relief="flat")
        menu.delete(0, "end")
        menu.configure(bg=p["card2"], fg=p["text"], activebackground=p["accent"], activeforeground="#ffffff",
                       font=f["body"])
        for label, value in it.data.get("options", []):
            mark = "✓  " if label == it.right else "     "
            menu.add_command(label=mark + label, command=lambda l=label, v=value: self.choose(it.key, l, v))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def choose(self, key: str, label: str, value) -> None:
        """choice satirinda deger secer (menu ve testler bunu cagirir)."""
        it = self.get(key)
        if it is None:
            return
        it.right = label
        self.render_keep_scroll()
        if it.callback:
            it.callback(it, value)
        if self.on_change:
            self.on_change(it)

    def _bind_wheel(self, _e=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _e=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        first, last = self.canvas.yview()
        if first <= 0 and last >= 1:
            return
        self.canvas.yview_scroll(int(-event.delta / 120 * 60), "units")
