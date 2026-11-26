"""Tek tuval (canvas) uzerine cizilen liste.

customtkinter'in kaydirilabilir cercevesi her satir icin ayri yerel pencere
olusturur; yuzlerce satirda kaydirirken yazilar kayar/ust uste biner.
CanvasList tum satirlari TEK bir tk.Canvas uzerine cizer: kaydirma tek
bir boyama islemidir, yazilar her an keskin kalir.

Satir turleri: header, text, check, radio, toggle, action.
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
    kind: str                      # header | text | check | radio | toggle | action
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


def _rounded(canvas, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


class CanvasList(ctk.CTkFrame):
    PAD_X = 14
    BOX = 20

    def __init__(self, master, palette: Callable[[], dict], fonts: dict,
                 on_change: Optional[Callable[[Item], None]] = None, **kw):
        super().__init__(master, corner_radius=14, border_width=1, **kw)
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
        self.scroll = ctk.CTkScrollbar(self, command=self.canvas.yview, width=12)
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

    def render(self) -> None:
        self._pending = None
        c, p, f = self.canvas, self.palette(), self.fonts
        c.configure(bg=p["card"])
        c.delete("all")
        self.rows, self.anchors = [], {}
        w = max(self.canvas.winfo_width(), 200)
        x = self.PAD_X
        y = 8
        for idx, it in enumerate(self.items):
            y0 = y
            color = {"warn": p["warn"], "muted": p["subtext"], "good": p["good"]}.get(it.tone, p["text"])
            if not it.enabled:
                color = p["subtext"]
            if it.kind == "header":
                if idx:
                    y += 14
                    c.create_line(x, y - 7, w - x, y - 7, fill=p["border"])
                self.anchors[it.key] = y
                t = c.create_text(x, y + 4, text=tr_upper(it.text), anchor="nw", font=f["head"], fill=p["accent_text"])
                y = c.bbox(t)[3] + 8
                if it.sub:
                    s = c.create_text(x, y, text=it.sub, anchor="nw", font=f["small"], fill=p["subtext"], width=w - 2 * x)
                    y = c.bbox(s)[3] + 8
                self.rows.append((y0, y, it, ()))
                continue
            if it.kind == "text":
                t = c.create_text(x, y + 4, text=it.text, anchor="nw", font=f["body"], fill=color, width=w - 2 * x)
                y = c.bbox(t)[3] + 8
                self.rows.append((y0, y, it, ()))
                continue

            # sag taraf: aksiyon dugmesi / toggle / etiket
            right_w = 0
            btn_box: tuple = ()
            if it.kind == "action" and it.action:
                tw = f["button"].measure(it.action) + 28
                right_w = tw + 8
            elif it.kind == "toggle":
                right_w = 56
            if it.right:
                right_w += f["small"].measure(it.right) + 14

            text_x = x + (self.BOX + 12 if it.kind in ("check", "radio") else 0)
            wrap = max(120, w - text_x - x - right_w)
            t = c.create_text(text_x, y + 10, text=it.text, anchor="nw", font=f["body_b"] if it.kind == "action" else f["body"],
                              fill=color, width=wrap)
            by = c.bbox(t)[3]
            if it.sub:
                s = c.create_text(text_x, by + 2, text=it.sub, anchor="nw", font=f["small"], fill=p["subtext"], width=wrap)
                by = c.bbox(s)[3]
            y1 = max(by + 10, y + 40)
            mid = (y0 + y1) // 2

            if it.kind in ("check", "radio"):
                b0, b1 = mid - self.BOX // 2, mid + self.BOX // 2
                on = it.checked
                fill = p["accent"] if on else p["card"]
                if it.kind == "check":
                    _rounded(c, x, b0, x + self.BOX, b1, 6, fill=fill, outline=p["accent"] if on else p["box"], width=2)
                    if on:
                        c.create_line(x + 5, mid, x + 9, mid + 4, x + 15, mid - 4, fill="#ffffff", width=2.4,
                                      capstyle="round", joinstyle="round")
                else:
                    c.create_oval(x, b0, x + self.BOX, b1, outline=p["accent"] if on else p["box"], width=2, fill=p["card"])
                    if on:
                        c.create_oval(x + 5, b0 + 5, x + self.BOX - 5, b1 - 5, fill=p["accent"], outline="")
            rx = w - x
            if it.kind == "toggle":
                on = it.checked
                _rounded(c, rx - 44, mid - 11, rx, mid + 11, 11, fill=p["accent"] if on else p["box"], outline="")
                kx = rx - 13 if on else rx - 33
                c.create_oval(kx - 8, mid - 8, kx + 8, mid + 8, fill="#ffffff" if it.enabled else p["subtext"], outline="")
                rx -= 56
            if it.kind == "action" and it.action:
                tw = f["button"].measure(it.action) + 28
                btn_box = (rx - tw, mid - 16, rx, mid + 16)
                hover = self._hover is it
                _rounded(c, *btn_box, 10, fill=p["accent_hover"] if hover else p["accent"], outline="")
                c.create_text((btn_box[0] + btn_box[2]) // 2, mid, text=it.action, font=f["button"], fill="#ffffff")
                rx -= tw + 8
            if it.right:
                rc = {"warn": p["warn"], "good": p["good"]}.get(it.tone, p["subtext"])
                c.create_text(rx - 4, mid, text=it.right, anchor="e", font=f["small_b"], fill=rc)
            if self._hover is it and it.kind in ("check", "radio", "toggle") and it.enabled:
                hl = _rounded(c, x - 8, y0 + 2, w - x + 8, y1 - 2, 10, fill=p["hover"], outline="")
                c.tag_lower(hl)
            self.rows.append((y0, y1, it, btn_box))
            y = y1
        c.configure(scrollregion=(0, 0, w, y + 8))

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
            self.render_keep_scroll()

    def render_keep_scroll(self):
        top = self.canvas.yview()[0]
        self.render()
        self.canvas.yview_moveto(top)

    def _on_motion(self, event):
        it, box, cx, cy = self._row_at(event)
        clickable = it is not None and it.enabled and (
            it.kind in ("check", "radio", "toggle") or (box and box[0] <= cx <= box[2]))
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
        elif it.kind == "action":
            if box and box[0] <= cx <= box[2] and box[1] <= cy <= box[3] and it.callback:
                it.callback(it)
            return
        else:
            return
        self.render_keep_scroll()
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
