#!/usr/bin/env python3
"""Custom rounded widgets for YT Converter (tkinter + Pillow)."""
import tkinter as tk
import tkinter.font as tkfont

import ytc_theme as T
import ytc_core as C

try:
    from PIL import Image, ImageDraw, ImageTk
except Exception:  # pragma: no cover
    Image = None
    ImageDraw = None
    ImageTk = None


# --------------------------------------------------------- image helpers -----
from collections import OrderedDict

_PIL_CACHE = OrderedDict()
_PHOTO_CACHE = OrderedDict()
_CACHE_MAX = 180


def rounded_photo(w, h, radius=0, fill=None, grad=None, outline=None, ow=1,
                  direction="diag"):
    w = max(1, int(round(w)))
    h = max(1, int(round(h)))
    if Image is None or ImageTk is None:
        return None
    rkey = round(float(radius), 1)
    key = (w, h, rkey, fill, grad, outline, ow, direction)
    ph = _PHOTO_CACHE.get(key)
    if ph is not None:
        _PHOTO_CACHE.move_to_end(key)
        return ph
    img = _PIL_CACHE.get(key)
    if img is None:
        img = T.rounded_image(w, h, rkey, fill=fill or "#000000", grad=grad,
                              outline=outline, ow=ow, direction=direction)
        if img is None:
            return None
        _PIL_CACHE[key] = img
        if len(_PIL_CACHE) > _CACHE_MAX:
            _PIL_CACHE.popitem(last=False)
    else:
        _PIL_CACHE.move_to_end(key)
    try:
        ph = ImageTk.PhotoImage(img)
    except Exception:
        return None
    _PHOTO_CACHE[key] = ph
    if len(_PHOTO_CACHE) > _CACHE_MAX:
        _PHOTO_CACHE.popitem(last=False)
    return ph


def photo_of(pil_img):
    if pil_img is None or ImageTk is None:
        return None
    try:
        return ImageTk.PhotoImage(pil_img)
    except Exception:
        return None


def parent_bg(widget, fallback="#000000"):
    try:
        return widget.cget("bg")
    except Exception:
        return fallback


# ------------------------------------------------------------------ RButton --
class RButton(tk.Canvas):
    """Rounded button. style: primary | secondary | chip | ghost."""

    def __init__(self, parent, text, command=None, P=None, style="chip", font=None,
                 sub=None, sub_font=None, icon=None, icon_font=None, padx=16, pady=8,
                 radius=None, min_width=0, fixed_w=None, fixed_h=None, base=None):
        self.P = P or {}
        self._base = base or parent_bg(parent, self.P.get("card", "#000"))
        super().__init__(parent, width=10, height=10, bg=self._base,
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self._text = text or ""
        self._sub = sub
        self._icon = icon
        self._cmd = command
        self._style = style
        self._font = font or (self.P.get("ui", "Segoe UI"), 10, "bold")
        self._mf = tkfont.Font(font=self._font)
        self._subfont = sub_font or (self.P.get("ui", "Segoe UI"), 8)
        self._sf = tkfont.Font(font=self._subfont)
        self._ifont = icon_font or (self.P.get("icon_font", "Segoe UI Symbol"), 11)
        self._imf = tkfont.Font(font=self._ifont)
        self._padx, self._pady = padx, pady
        self._radius = radius
        self._min_width, self._fixed_w, self._fixed_h = min_width, fixed_w, fixed_h
        self._on = True
        self._hot = False
        self._pressed = False
        self._img = None
        self._resize_req()
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", lambda e: self.invoke())
        self.bind("<space>", lambda e: self.invoke())
        self.draw()

    def _resize_req(self):
        tl = self._mf.metrics("linespace")
        tw = self._mf.measure(self._text)
        th = tl
        if self._sub:
            tw = max(tw, self._sf.measure(self._sub))
            th = tl + self._sf.metrics("linespace") + 2
        if self._icon:
            iw = self._imf.measure(self._icon) + (5 if self._text else 0)
            tw += iw
        self._tw, self._th = tw, th
        w = self._fixed_w or max(self._min_width, tw + 2 * self._padx + 4)
        h = self._fixed_h or (th + 2 * self._pady)
        self.configure(width=w, height=h)

    def invoke(self):
        if self._on and self._cmd:
            self._cmd()

    def set_text(self, text, sub=None):
        text = text or ""
        if text == self._text and (sub is None or sub == self._sub):
            return
        self._text = text
        if sub is not None:
            self._sub = sub
        if not self._fixed_w:
            self._resize_req()
        self.draw()

    def set_on(self, flag):
        flag = bool(flag)
        if flag == self._on:
            return
        self._on = flag
        self._hot = False
        self._pressed = False
        self.config(cursor="hand2" if flag else "arrow")
        self.draw()

    def set_style(self, style, sub=None):
        if style == self._style and (sub is None or sub == self._sub):
            return
        self._style = style
        if sub is not None:
            self._sub = sub
        self.draw()

    def refresh(self):
        self.draw()

    def _colors(self):
        P = self.P
        st = self._style
        if not self._on:
            if st in ("primary", "secondary"):
                return {"fill": P["track"], "grad": None, "outline": None,
                        "fg": P["dim"], "sub": P["dim"]}
            if st == "ghost":
                return {"fill": self._base, "grad": None, "outline": None,
                        "fg": P["dim"], "sub": P["dim"]}
            return {"fill": P["card"], "grad": None, "outline": P["border"],
                    "fg": P["dim"], "sub": P["dim"]}
        d = 0.10 if self._hot else 0.0
        if self._pressed:
            d = -0.10
        flat = bool(P.get("flat_buttons"))
        if st == "primary":
            if flat:
                return {"fill": T.lighten(P["primary"], d) if d else P["primary"],
                        "grad": None, "outline": None,
                        "fg": P["on_primary"], "sub": P["on_primary"]}
            g = (T.lighten(P["primary_sub"], d), T.lighten(P["primary"], d))
            return {"fill": None, "grad": g, "outline": None,
                    "fg": P["on_primary"], "sub": P["on_primary"]}
        if st == "secondary":
            if flat:
                return {"fill": T.lighten(P["secondary"], d) if d else P["secondary"],
                        "grad": None, "outline": None,
                        "fg": P["on_secondary"], "sub": P["on_secondary"]}
            g = (T.lighten(P["secondary_sub"], d), T.lighten(P["secondary"], d))
            return {"fill": None, "grad": g, "outline": None,
                    "fg": P["on_secondary"], "sub": P["on_secondary"]}
        if st == "chip":
            fill = P["card_hover"] if self._hot else P["card2"]
            if self._pressed:
                fill = T.darken(fill, 0.12)
            return {"fill": fill, "grad": None,
                    "outline": T.blend(P["border"], P["text"], 0.18) if self._hot else P["border"],
                    "fg": P["text"], "sub": P["muted"]}
        # ghost
        fill = P["card2"] if self._hot else self._base
        return {"fill": fill, "grad": None, "outline": None,
                "fg": P["text"] if self._hot else P["muted"], "sub": P["muted"]}

    def draw(self):
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1:
            w = int(self.cget("width"))
        if h <= 1:
            h = int(self.cget("height"))
        self.delete("all")
        col = self._colors()
        r = self._radius if self._radius is not None else min(h / 2.0, 18)
        dir_key = self.P.get("grad_dir", "diag")
        self._img = rounded_photo(w, h, r, fill=col["fill"], grad=col["grad"],
                                  outline=col["outline"], ow=1,
                                  direction=dir_key if col["grad"] else "diag")
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw")
        else:
            fill = col["fill"] or (col["grad"][1] if col["grad"] else "#222222")
            self.create_rectangle(0, 0, w, h, fill=fill, outline="")
        cx, cy = w / 2.0, h / 2.0 - 1
        fg = col["fg"]
        if self._sub:
            sh = self._sf.metrics("linespace")
            half = (self._th) / 2.0
            self.create_text(cx, cy - half + self._mf.metrics("linespace") / 2.0, text=self._text,
                             fill=fg, font=self._font)
            self.create_text(cx, cy - half + self._mf.metrics("linespace") + 2 + sh / 2.0,
                             text=self._sub, fill=col["sub"], font=self._subfont)
        elif self._icon and not self._text:
            self.create_text(cx, cy, text=self._icon, fill=fg, font=self._ifont)
        elif self._icon:
            iw = self._imf.measure(self._icon) + 5
            total = self._tw
            x = cx - total / 2.0
            self.create_text(x, cy, text=self._icon, fill=fg, font=self._ifont, anchor="w")
            self.create_text(x + iw, cy, text=self._text, fill=fg, font=self._font, anchor="w")
        else:
            self.create_text(cx, cy, text=self._text, fill=fg, font=self._font)

    def _enter(self, e):
        if not self._on:
            return
        self._hot = True
        self.draw()

    def _leave(self, e):
        self._hot = False
        self._pressed = False
        self.draw()

    def _press(self, e):
        if not self._on:
            return
        self._pressed = True
        self.draw()

    def _release(self, e):
        if not self._on:
            return
        was = self._pressed
        self._pressed = False
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        self.draw()
        if was and inside:
            self.after_idle(self.invoke)


# --------------------------------------------------------------------- Card --
class Card(tk.Canvas):
    """Rounded panel. Put child widgets inside card.body."""

    def __init__(self, parent, P, fill_key="card", radius=18, pad=(18, 16),
                 border_key="border"):
        self.P = P
        self._base = parent_bg(parent, P["bg"])
        super().__init__(parent, bg=self._base, highlightthickness=0, bd=0, height=4)
        self._fill_key, self._border_key, self._radius = fill_key, border_key, radius
        self._padx, self._pady = pad
        self._drawn = None
        self._sync_job = None
        self.body = tk.Frame(self, bg=P[fill_key])
        self._win = self.create_window(pad[0], pad[1], window=self.body, anchor="nw")
        self._img = None
        self.body.bind("<Configure>", self._schedule)
        self.bind("<Configure>", self._on_canvas)
        self.after(30, self.sync)

    def _schedule(self, e=None):
        if self._sync_job is None:
            self._sync_job = self.after(30, self._do_sync)

    def _do_sync(self):
        self._sync_job = None
        self.sync()

    def sync(self):
        try:
            h = self.body.winfo_reqheight() + 2 * self._pady
            if abs(float(self.cget("height")) - h) > 0.5:
                self.configure(height=h)
        except Exception:
            pass
        self.redraw()

    def _on_canvas(self, e):
        try:
            self.itemconfigure(self._win, width=max(1, e.width - 2 * self._padx))
        except Exception:
            pass
        self.sync()

    def redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 4 or h <= 4:
            return
        key = (w, h, self.P[self._fill_key], self.P[self._border_key])
        if key == self._drawn:
            return
        self._drawn = key
        img = rounded_photo(w, h, self._radius, fill=self.P[self._fill_key],
                            outline=self.P[self._border_key], ow=1)
        self._img = img
        self.delete("cardbg")
        if img is not None:
            self.create_image(0, 0, image=img, anchor="nw", tags=("cardbg",))
        else:
            self.create_rectangle(0, 0, w, h, fill=self.P[self._fill_key],
                                  outline=self.P[self._border_key], tags=("cardbg",))
        self.tag_lower("cardbg")

    def refresh(self):
        try:
            self.body.config(bg=self.P[self._fill_key])
            self.redraw()
        except Exception:
            pass


# ---------------------------------------------------------------- ScrollArea --
class ScrollArea(tk.Frame):
    """Vertical scroll area with a slim draggable scrollbar and smooth wheel scroll."""

    def __init__(self, parent, P, bg_key="bg"):
        super().__init__(parent, bg=P[bg_key])
        self.P = P
        self._bg_key = bg_key
        self.canvas = tk.Canvas(self, bg=P[bg_key], highlightthickness=0, bd=0,
                                yscrollincrement=1)
        self.vbar = tk.Canvas(self, width=8, bg=P[bg_key], highlightthickness=0,
                              bd=0, cursor="hand2")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="right", fill="y", padx=(2, 0))
        self.inner = tk.Frame(self.canvas, bg=P[bg_key])
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self._drag = None
        self._thumb = None
        self._cur = 0.0
        self._target = 0.0
        self._anim = None
        self._reg = None
        self._thumbs = {}
        self._bar_key = None
        self._win_w = 0
        self._pending_w = 0
        self._reflow_job = None
        self.inner.bind("<Configure>", lambda e: self.sync())
        self.canvas.bind("<Configure>", self._on_canvas)
        self.vbar.bind("<Button-1>", self._bar_press)
        self.vbar.bind("<B1-Motion>", self._bar_drag)
        self.vbar.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))

    def _on_canvas(self, e):
        # Content reflow is the costly part, so it waits until a resize pause.
        # During a drag the canvas just resizes; the content snaps in after.
        self._pending_w = max(1, e.width)
        if self._reflow_job is not None:
            try:
                self.after_cancel(self._reflow_job)
            except Exception:
                pass
        self._reflow_job = self.after(260, self._reflow)
        self._draw_bar()

    def _reflow(self):
        self._reflow_job = None
        w = self._pending_w
        if w and w != self._win_w:
            self._win_w = w
            try:
                self.canvas.itemconfigure(self._win, width=w)
            except Exception:
                pass
        self.sync()

    def _total(self):
        return max(1, self.inner.winfo_reqheight())

    def _max_scroll(self):
        return max(0.0, self._total() - max(1, self.canvas.winfo_height()))

    def sync(self):
        w = max(1, self.canvas.winfo_width())
        h = self._total()
        reg = (0, 0, w, h)
        if reg != self._reg:
            self._reg = reg
            self.canvas.configure(scrollregion=reg)
        m = self._max_scroll()
        if self._cur > m or self._target > m:
            self._cur = min(self._cur, m)
            self._target = min(self._target, m)
            self._apply()
        self._draw_bar()

    def wheel_scroll(self, delta):
        if self._max_scroll() <= 0:
            return False
        try:
            delta = float(delta)
        except Exception:
            return True
        if delta == 0:
            return True
        self._target = max(0.0, min(self._max_scroll(), self._target - delta * 0.85))
        self._start_anim()
        return True

    def scroll_top(self):
        self._stop_anim()
        self._cur = 0.0
        self._target = 0.0
        self._apply()

    def _stop_anim(self):
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except Exception:
                pass
        self._anim = None

    def _start_anim(self):
        if self._anim is None:
            self._tick()

    def _tick(self):
        self._anim = None
        diff = self._target - self._cur
        if abs(diff) < 0.6:
            self._cur = self._target
            self._apply()
            return
        self._cur += diff * 0.36
        if abs(self._target - self._cur) < 0.4:
            self._cur = self._target
        self._apply()
        if self._cur != self._target:
            self._anim = self.after(12, self._tick)

    def _apply(self):
        total = self._total()
        self.canvas.yview_moveto(max(0.0, min(1.0, self._cur / total)))
        self._draw_bar()

    def _draw_bar(self):
        vh = max(1, self.vbar.winfo_height())
        ch = max(1, self.canvas.winfo_height())
        total = self._total()
        if total <= ch + 2:
            if self._bar_key is not None:
                self._bar_key = None
                self.vbar.delete("all")
            return
        y0 = int((self._cur / total) * vh)
        y1 = max(y0 + 28, int(((self._cur + ch) / total) * vh))
        y1 = min(y1, vh)
        key = (y0, y1)
        if key == self._bar_key:
            return
        self._bar_key = key
        tkey = (y1 - y0, self.P["dim"])
        thumb = self._thumbs.get(tkey)
        if thumb is None:
            thumb = rounded_photo(8, tkey[0], 4, fill=tkey[1])
            if len(self._thumbs) > 80:
                self._thumbs.clear()
            self._thumbs[tkey] = thumb
        self._thumb = thumb
        self.vbar.delete("all")
        if thumb is not None:
            self.vbar.create_image(0, y0, image=thumb, anchor="nw")

    def _bar_press(self, e):
        self._drag = True
        self._scroll_to_px(e.y)

    def _bar_drag(self, e):
        if not self._drag:
            return
        self._scroll_to_px(e.y)

    def _scroll_to_px(self, y):
        m = self._max_scroll()
        if m <= 0:
            return
        vh = max(1, self.vbar.winfo_height())
        frac = max(0.0, min(1.0, (y - 14.0) / max(1.0, vh - 28.0)))
        self._stop_anim()
        self._cur = self._target = frac * m
        self._apply()


# ----------------------------------------------------------------- EntryBox --
class EntryBox(tk.Canvas):
    def __init__(self, parent, P, textvariable=None, height=36, font=None, radius=10,
                 width=0):
        self.P = P
        self._base = parent_bg(parent, P["card"])
        super().__init__(parent, bg=self._base, height=height, highlightthickness=0,
                         bd=0, width=width or 40)
        self._radius, self._focus = radius, False
        self.entry = tk.Entry(self, textvariable=textvariable, bg=P["field"], fg=P["text"],
                              insertbackground=P["text"], relief="flat", bd=0,
                              highlightthickness=0, font=font or (P["ui"], 10),
                              disabledbackground=P["field"], disabledforeground=P["muted"],
                              selectbackground=P["secondary"], selectforeground="#ffffff")
        if not width:
            wch = self.entry.winfo_reqwidth() + 26
            super().configure(width=max(60, wch))
        self._win = self.create_window(12, height / 2, window=self.entry, anchor="w")
        self._img = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.entry.bind("<FocusOut>", lambda e: self._set_focus(False))

    def _set_focus(self, flag):
        self._focus = flag
        self.redraw()

    def redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 4 or h <= 4:
            return
        self._img = rounded_photo(w, h, self._radius, fill=self.P["field"],
                                  outline=self.P["secondary"] if self._focus else self.P["border"],
                                  ow=1)
        self.delete("bg")
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw", tags=("bg",))
            self.tag_lower("bg")
        self.itemconfigure(self._win, width=max(10, w - 24), height=max(10, h - 10))
        self.coords(self._win, 12, h / 2)

    def refresh(self):
        try:
            self.entry.config(bg=self.P["field"], fg=self.P["text"], insertbackground=self.P["text"])
        except Exception:
            pass
        self.redraw()


# ------------------------------------------------------------------ TextBox --
class TextBox(tk.Canvas):
    def __init__(self, parent, P, lines=3, font=None, padx=12, pady=9, radius=12):
        self.P = P
        self._base = parent_bg(parent, P["card"])
        fnt = tkfont.Font(font=font or (P["ui"], 10))
        h = fnt.metrics("linespace") * lines + 2 * pady + 4
        super().__init__(parent, bg=self._base, height=h, highlightthickness=0, bd=0)
        self._padx, self._pady, self._radius, self._focus = padx, pady, radius, False
        self.text = tk.Text(self, height=lines, wrap="none", bg=P["field"], fg=P["text"],
                            insertbackground=P["text"], relief="flat", bd=0,
                            highlightthickness=0, font=font or (P["ui"], 10), padx=0, pady=0,
                            selectbackground=P["secondary"], selectforeground="#ffffff",
                            undo=True)
        self._win = self.create_window(padx, pady, window=self.text, anchor="nw")
        self._img = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", lambda e: self.text.focus_set())
        self.text.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.text.bind("<FocusOut>", lambda e: self._set_focus(False))

    def _set_focus(self, flag):
        self._focus = flag
        self.redraw()

    def redraw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 4 or h <= 4:
            return
        self._img = rounded_photo(w, h, self._radius, fill=self.P["field"],
                                  outline=self.P["secondary"] if self._focus else self.P["border"],
                                  ow=1)
        self.delete("bg")
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw", tags=("bg",))
            self.tag_lower("bg")
        self.itemconfigure(self._win, width=max(10, w - 2 * self._padx),
                           height=max(10, h - 2 * self._pady))
        self.coords(self._win, self._padx, self._pady)

    def refresh(self):
        try:
            self.text.config(bg=self.P["field"], fg=self.P["text"],
                             insertbackground=self.P["text"])
        except Exception:
            pass
        self.redraw()


# -------------------------------------------------------------------- Check --
class Check(tk.Canvas):
    def __init__(self, parent, P, text, var, font=None):
        self.P = P
        self._base = parent_bg(parent, P["card"])
        f = font or (P["ui"], 10)
        mf = tkfont.Font(font=f)
        w = 30 + mf.measure(text) + 2
        h = max(26, mf.metrics("linespace") + 4)
        super().__init__(parent, width=w, height=h, bg=self._base,
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.var = var
        self._text = text
        self._font = f
        self._hover = False
        self._img = None
        self.bind("<Button-1>", lambda e: self.var.set(not self.var.get()))
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Configure>", lambda e: self.draw())
        self.var.trace_add("write", lambda *a: self.draw())
        self.draw()

    def _set_hover(self, flag):
        self._hover = flag
        self.draw()

    def draw(self):
        self.delete("all")
        w = max(self.winfo_width(), self.winfo_reqwidth(), 10)
        h = max(self.winfo_height(), self.winfo_reqheight(), 10)
        on = bool(self.var.get())
        box = 18
        x0 = 1
        y0 = (h - box) / 2.0
        if on:
            self._img = rounded_photo(box, box, 6, grad=self.P["grad_primary"])
            self.create_line(x0 + 5, y0 + 9.5, x0 + 8.2, y0 + 12.6, x0 + 13.6, y0 + 6.4,
                             fill=self.P["on_primary"], width=2, capstyle="round",
                             joinstyle="round")
        else:
            self._img = rounded_photo(box, box, 6,
                                      fill=self.P["card2"] if self._hover else self.P["field"],
                                      outline=self.P["muted"] if self._hover else self.P["border"])
        if self._img is not None:
            self.create_image(x0, y0, image=self._img, anchor="nw")
        self.create_text(28, h / 2.0 - 1, text=self._text, fill=self.P["text"],
                         font=self._font, anchor="w")

    def refresh(self):
        self.config(bg=self.P["card"])
        self.draw()


# ------------------------------------------------------------------- Slider --
class Slider(tk.Canvas):
    """Step slider with gradient fill, knob and labels."""

    def __init__(self, parent, P, on_change):
        self.P = P
        super().__init__(parent, height=54, bg=P["card"], highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.count = 1
        self.index = 0
        self.labels = []
        self.on_change = on_change
        self.pad = 14
        self._img = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<Left>", lambda e: self.step(-1))
        self.bind("<Right>", lambda e: self.step(1))

    def set_data(self, labels, index):
        self.labels = list(labels)
        self.count = max(1, len(self.labels))
        self.index = max(0, min(self.count - 1, index))
        self.draw()

    def pos_x(self, i):
        w = max(self.winfo_width(), 60)
        span = w - 2 * self.pad
        if self.count <= 1:
            return w / 2.0
        return self.pad + span * i / (self.count - 1)

    def idx_from_x(self, x):
        w = max(self.winfo_width(), 60)
        span = w - 2 * self.pad
        if span <= 0:
            return 0
        frac = (x - self.pad) / span
        return max(0, min(self.count - 1, int(round(frac * (self.count - 1)))))

    def set_index(self, i):
        i = max(0, min(self.count - 1, i))
        if i != self.index:
            self.index = i
            self.draw()
            self.on_change()

    def on_click(self, e):
        self.focus_set()
        self.set_index(self.idx_from_x(e.x))

    def on_drag(self, e):
        self.set_index(self.idx_from_x(e.x))

    def step(self, delta):
        self.set_index(self.index + delta)

    def draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 4 or self.count < 1:
            return
        P = self.P
        cy = 18
        th = 6
        x0, x1 = self.pad, w - self.pad
        img = rounded_photo(x1 - x0, th, th / 2, fill=P["track"])
        if img is not None:
            self.create_image(x0, cy - th / 2, image=img, anchor="nw")
        kx = self.pos_x(self.index)
        if kx - x0 > 3:
            img = rounded_photo(kx - x0, th, th / 2, grad=P["grad_primary"], direction="h")
            if img is not None:
                self.create_image(x0, cy - th / 2, image=img, anchor="nw")
        for i in range(self.count):
            x = self.pos_x(i)
            if i == self.index:
                continue
            r = 2.5
            color = "#ffffff" if i < self.index else P["dim"]
            self.create_oval(x - r, cy - r, x + r, cy + r, fill=color, outline="")
        r = 10
        self.create_oval(kx - r - 2, cy - r - 2, kx + r + 2, cy + r + 2,
                         fill=P["primary_soft"], outline="")
        self.create_oval(kx - r + 2, cy - r + 2, kx + r - 2, cy + r - 2,
                         fill="#ffffff", outline="")
        for i, label in enumerate(self.labels):
            x = self.pos_x(i)
            color = P["text"] if i == self.index else P["muted"]
            font = (P["ui"], 8, "bold") if i == self.index else (P["ui"], 8)
            self.create_text(x, 43, text=label, fill=color, font=font, anchor="center")

    def refresh(self):
        self.config(bg=self.P["card"])
        self.draw()


# ---------------------------------------------------------------------- Bar --
class Bar(tk.Canvas):
    def __init__(self, parent, P, height=12, bg=None):
        self.P = P
        self.h = height
        self.value = 0.0
        self._img = None
        super().__init__(parent, height=height, bg=bg or P["card"],
                         highlightthickness=0, bd=0)
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, v):
        self.value = max(0.0, min(100.0, float(v)))
        self.draw()

    def draw(self):
        w, h = self.winfo_width(), self.h
        self.delete("all")
        if w <= 2:
            return
        img = rounded_photo(w, h, h / 2, fill=self.P["track"])
        if img is not None:
            self.create_image(0, 0, image=img, anchor="nw")
        if self.value > 0:
            fw = max(h, w * self.value / 100.0)
            img = rounded_photo(int(fw), h, h / 2, grad=self.P["grad_secondary"], direction="h")
            if img is not None:
                self.create_image(0, 0, image=img, anchor="nw")
                if fw > 14:
                    self.create_line(8, 2.5, fw - 8, 2.5, fill="#ffffff", stipple="gray50")

    def refresh(self):
        self.draw()


# -------------------------------------------------------------------- Badge --
class Badge(tk.Canvas):
    def __init__(self, parent, P, text, size=24):
        self.P = P
        self._text = text
        self._size = size
        self._base = parent_bg(parent, P["card"])
        super().__init__(parent, width=size, height=size, bg=self._base,
                         highlightthickness=0, bd=0)
        self._img = None
        self.bind("<Configure>", lambda e: self.draw())
        self.draw()

    def draw(self):
        self.delete("all")
        d = self._size
        self._img = rounded_photo(d, d, d * 0.34, grad=self.P["grad_secondary"],
                                  direction=self.P.get("grad_dir", "diag"))
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw")
        self.create_text(d / 2.0, d / 2.0 - 1, text=self._text, fill=self.P["on_secondary"],
                         font=(self.P["ui"], 9, "bold"))

    def refresh(self):
        self.draw()


# ----------------------------------------------------------------- StatPill --
class StatPill(tk.Canvas):
    def __init__(self, parent, P, text, ok=True):
        self.P = P
        self._text = text
        self._ok = ok
        f = (P["ui"], 9)
        mf = tkfont.Font(font=f)
        w = mf.measure(text) + 34
        h = 28
        self._base = parent_bg(parent, P["bg"])
        super().__init__(parent, width=w, height=h, bg=self._base,
                         highlightthickness=0, bd=0)
        self._img = None
        self.draw()

    def draw(self):
        self.delete("all")
        w = int(self.cget("width"))
        h = int(self.cget("height"))
        self._img = rounded_photo(w, h, h / 2, fill=self.P["card"],
                                  outline=self.P["border"])
        if self._img is not None:
            self.create_image(0, 0, image=self._img, anchor="nw")
        col = self.P["green"] if self._ok else self.P["red"]
        self.create_oval(11, h / 2 - 4, 19, h / 2 + 4, fill=col, outline="")
        self.create_text(26, h / 2 - 1, text=self._text, fill=self.P["muted"],
                         font=(self.P["ui"], 9), anchor="w")

    def refresh(self):
        self.draw()


# ----------------------------------------------------------------- Timeline --
class Timeline(tk.Canvas):
    """Filmstrip timeline with draggable parts and a scrub ruler."""

    TOP, BOT = 20, 82
    CELL_W, CELL_H = 92, 56

    def __init__(self, parent, P, on_change, on_scrub):
        self.P = P
        super().__init__(parent, height=118, bg=P["card"], highlightthickness=0, bd=0,
                         cursor="hand2")
        self.duration = 60.0
        self.parts = []
        self.sel = -1
        self.drag = None
        self.frames = []
        self._keep = []
        self.marker = None
        self.on_change = on_change
        self.on_scrub = on_scrub
        self.pad = 12
        self._bg = None
        self._ov = None
        self._handles = []
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.motion)
        self.bind("<Motion>", self.motion)
        self.bind("<ButtonRelease-1>", self.release)

    def x_of(self, t):
        w = max(self.winfo_width(), 80)
        t = max(0.0, min(self.duration, t))
        return self.pad + (w - 2 * self.pad) * t / max(1e-6, self.duration)

    def t_of(self, x):
        w = max(self.winfo_width(), 80)
        span = max(1.0, w - 2 * self.pad)
        return max(0.0, min(self.duration, (x - self.pad) / span * self.duration))

    def _draw_handle(self, hx, top, bot, sel):
        P = self.P
        hw = 6
        img = rounded_photo(hw * 2, (bot - top) - 22, hw,
                            fill=P["primary"] if sel else "#FFFFFF",
                            outline=P["primary"] if sel else P["border"])
        if img is not None:
            self.create_image(hx - hw, top + 11, image=img, anchor="nw")
        line_col = P["on_primary"] if sel else P["muted"]
        self.create_line(hx, top + 22, hx, bot - 22, fill=line_col, width=1)

    def draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 8:
            return
        P = self.P
        top, bot = self.TOP, self.BOT
        x0, x1 = self.pad, w - self.pad
        self._bg = rounded_photo(w, 118, 14, fill=P["field"], outline=P["border"])
        if self._bg is not None:
            self.create_image(0, 0, image=self._bg, anchor="nw")
        # filmstrip
        self._keep = []
        if self.frames:
            n_slots = max(1, int((x1 - x0 - 4) // self.CELL_W))
            total_w = n_slots * self.CELL_W
            start = x0 + 2 + ((x1 - x0 - 4) - total_w) / 2.0
            for s in range(n_slots):
                idx = (round(s * (len(self.frames) - 1) / max(1, n_slots - 1))
                       if n_slots > 1 else 0)
                t, ph = self.frames[idx]
                self.create_image(start + self.CELL_W * s + self.CELL_W / 2.0, top + 2,
                                  image=ph, anchor="n")
                self._keep.append(ph)
        # part overlays (RGBA image over the filmstrip)
        self._ov = None
        if self.parts and Image is not None and ImageTk is not None:
            S = 2
            ov = Image.new("RGBA", (w * S, 118 * S), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            for i, (s, e) in enumerate(self.parts):
                px0 = self.x_of(s) * S
                px1 = max(self.x_of(e) * S, self.x_of(s) * S + 16 * S)
                lo, hi = max(x0 * S, px0), min(x1 * S, px1)
                if hi <= lo + 2:
                    continue
                sel = (i == self.sel)
                c = T.hex2rgb(P["primary"] if sel else P["secondary"])
                d.rounded_rectangle([lo, top * S + 2, hi, bot * S - 2], radius=8 * S,
                                    fill=c + (125 if sel else 86,), outline=c + (255,),
                                    width=(3 if sel else 2) * S)
            ov = ov.resize((w, 118), Image.LANCZOS)
            try:
                self._ov = ImageTk.PhotoImage(ov, master=self)
                self.create_image(0, 0, image=self._ov, anchor="nw")
            except Exception:
                self._ov = None
        # ruler
        step = 3600
        for cand in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200, 1800, 3600):
            if self.duration / cand <= 8:
                step = cand
                break
        t = 0.0
        while t <= self.duration + 1e-6:
            x = self.x_of(t)
            self.create_line(x, bot + 1, x, bot + 6, fill=P["dim"])
            self.create_text(x, bot + 17, text=C.fmt_clock(t), fill=P["muted"],
                             font=(P["ui"], 8))
            t += step
        # handles + labels
        for i, (s, e) in enumerate(self.parts):
            px0 = max(x0, self.x_of(s))
            px1 = min(x1, max(self.x_of(e), self.x_of(s) + 12))
            sel = (i == self.sel)
            self._draw_handle(px0, top, bot, sel)
            self._draw_handle(px1, top, bot, sel)
            if px1 - px0 > 56:
                label = f"Part {i + 1}"
                cx = (px0 + px1) / 2.0
                self.create_text(cx + 1, top + 15, text=label, fill="#000000",
                                 font=(P["ui"], 8, "bold"))
                self.create_text(cx, top + 14, text=label, fill="#FFFFFF",
                                 font=(P["ui"], 8, "bold"))
        self._draw_marker()

    def _draw_marker(self):
        self.delete("marker")
        if self.marker is None:
            return
        t = max(0.0, min(self.duration, float(self.marker)))
        x = self.x_of(t)
        P = self.P
        self.create_line(x, self.TOP - 7, x, self.BOT + 2, fill=P["primary"], width=2,
                         tags=("marker",))
        self.create_oval(x - 4.5, self.TOP - 12, x + 4.5, self.TOP - 3, fill=P["primary"],
                         outline="#ffffff", width=1.5, tags=("marker",))
        self.tag_raise("marker")

    def set_marker(self, t):
        self.marker = t
        self._draw_marker()

    def hit(self, x, y):
        if y > self.BOT:
            return "scrub", None
        if y < self.TOP - 8 or y < 0:
            return None, None
        for i in range(len(self.parts) - 1, -1, -1):
            s, e = self.parts[i]
            px0, px1 = self.x_of(s), self.x_of(e)
            if px1 - px0 < 12:
                px1 = px0 + 12
            if abs(x - px0) <= 9:
                return i, "left"
            if abs(x - px1) <= 9:
                return i, "right"
            if px0 <= x <= px1:
                return i, "move"
        return None, None

    def press(self, e):
        idx, mode = self.hit(e.x, e.y)
        if mode == "scrub":
            self.drag = ["scrub"]
            self.on_scrub(self.t_of(e.x))
            return
        if idx is None:
            if self.sel != -1:
                self.sel = -1
                self.on_change(False)
            self.drag = None
            self.draw()
            return
        if idx != self.sel:
            self.sel = idx
            self.on_change(False)
        if mode:
            off = self.t_of(e.x) - self.parts[idx][0] if mode == "move" else 0
            self.drag = [idx, mode, off, e.x, False]
            s, en = self.parts[idx]
            self.on_scrub(s if mode in ("left", "move") else en)
        self.draw()

    def motion(self, e):
        if not self.drag:
            idx, mode = self.hit(e.x, e.y)
            cur = {"left": "sb_h_double_arrow", "right": "sb_h_double_arrow",
                   "move": "fleur", "scrub": "hand2"}.get(mode, "hand2")
            self.config(cursor=cur)
            return
        if self.drag[0] == "scrub":
            self.on_scrub(self.t_of(e.x))
            return
        idx, mode, off, start_x, moved = self.drag
        if not moved:
            if abs(e.x - start_x) < 3:
                return
            self.drag[4] = True
        if idx >= len(self.parts):
            return
        s, en = self.parts[idx]
        t = self.t_of(e.x)
        min_len = min(0.5, self.duration)
        if mode == "move":
            ln = en - s
            ns = max(0.0, min(max(0.0, self.duration - ln), t - off))
            self.parts[idx] = [round(ns, 1), round(ns + ln, 1)]
            self.on_scrub(self.parts[idx][0])
        elif mode == "left":
            ns = max(0.0, min(en - min_len, t))
            self.parts[idx] = [round(ns, 1), en]
            self.on_scrub(self.parts[idx][0])
        elif mode == "right":
            ne = max(s + min_len, min(self.duration, t))
            self.parts[idx] = [s, round(ne, 1)]
            self.on_scrub(self.parts[idx][1])
        self.draw()
        self.on_change(True)

    def release(self, e):
        if self.drag and self.drag[0] != "scrub" and self.drag[4]:
            self.on_change(False)
        self.drag = None

    def refresh(self):
        self.config(bg=self.P["card"])
        self.draw()


# -------------------------------------------------------------- ColorPicker --
class ColorPicker(tk.Frame):
    """Hue/saturation wheel, brightness bar and hex field."""

    SIZE = 190

    def __init__(self, parent, P, on_change=None, bg=None):
        super().__init__(parent, bg=bg or P["card"])
        self.P = P
        self.on_change = on_change
        self.hue, self.sat, self.val = 0.0, 0.8, 1.0
        self._wheel_img = None
        self._wheel_key = None
        self._bar_img = None
        self._bar_key = None
        S = self.SIZE
        self.wheel = tk.Canvas(self, width=S, height=S, bg=bg or P["card"],
                               highlightthickness=0, bd=0, cursor="hand2")
        self.wheel.pack(side="left")
        side = tk.Frame(self, bg=bg or P["card"])
        side.pack(side="left", fill="both", expand=True, padx=(18, 0))
        tk.Label(side, text="BRIGHTNESS", bg=bg or P["card"], fg=P["muted"],
                 font=(P["ui"], 8, "bold")).pack(anchor="w")
        self.bar = tk.Canvas(side, width=220, height=18, bg=bg or P["card"],
                             highlightthickness=0, bd=0, cursor="hand2")
        self.bar.pack(anchor="w", pady=(6, 12))
        row = tk.Frame(side, bg=bg or P["card"])
        row.pack(anchor="w")
        tk.Label(row, text="HEX", bg=bg or P["card"], fg=P["muted"],
                 font=(P["ui"], 8, "bold")).pack(side="left", padx=(0, 8))
        self.hex_var = tk.StringVar(value="#000000")
        self.hex_box = tk.Entry(row, textvariable=self.hex_var, width=9, bg=P["field"],
                                fg=P["text"], insertbackground=P["text"], relief="flat",
                                highlightthickness=1, highlightbackground=P["border"],
                                highlightcolor=P["secondary"], font=(P["mono"], 10), bd=4)
        self.hex_box.pack(side="left")
        self.hex_box.bind("<Return>", self._apply_hex)
        self.hex_box.bind("<FocusOut>", self._apply_hex)
        self.swatch = tk.Canvas(side, width=150, height=34, bg=bg or P["card"],
                                highlightthickness=0, bd=0)
        self.swatch.pack(anchor="w", pady=(14, 0))
        self._swatch_img = None
        self.wheel.bind("<Button-1>", self._pick)
        self.wheel.bind("<B1-Motion>", self._pick)
        self.bar.bind("<Button-1>", self._pick_val)
        self.bar.bind("<B1-Motion>", self._pick_val)
        self.wheel.bind("<Configure>", lambda e: self._redraw())
        self.bar.bind("<Configure>", lambda e: self._redraw())
        self.after(20, self._redraw)

    # colour state --------------------------------------------------------
    def set_color(self, hexstr, notify=False):
        h = T.valid_hex(hexstr)
        if not h:
            return
        r, g, b = T.hex2rgb(h)
        self.hue, self.sat, self.val = T.rgb_to_hsv(r, g, b)
        self._redraw()
        if notify and self.on_change:
            self.on_change(self.get_color())

    def get_color(self):
        return T.rgb2hex(T.hsv_to_rgb(self.hue, self.sat, self.val))

    def _notify(self):
        if self.on_change:
            self.on_change(self.get_color())

    def _pick(self, e):
        R = self.SIZE / 2.0 - 1
        dx, dy = e.x - self.SIZE / 2.0, e.y - self.SIZE / 2.0
        self.sat = max(0.0, min(1.0, (dx * dx + dy * dy) ** 0.5 / R))
        self.hue = (__import__("math").atan2(dy, dx) / (2 * 3.141592653589793)) % 1.0
        self._redraw()
        self._notify()

    def _pick_val(self, e):
        w = max(1, self.bar.winfo_width())
        self.val = max(0.0, min(1.0, e.x / w))
        self._redraw()
        self._notify()

    def _apply_hex(self, e=None):
        h = T.valid_hex(self.hex_var.get())
        if h:
            self.set_color(h, notify=True)
        else:
            self.hex_var.set(self.get_color())

    # drawing -------------------------------------------------------------
    def _redraw(self):
        P = self.P
        S = self.SIZE
        # wheel
        key = (round(self.val * 40), S)
        if key != self._wheel_key and Image is not None and ImageTk is not None:
            wi = T.wheel_image(S, max(0.02, self.val))
            try:
                self._wheel_img = ImageTk.PhotoImage(wi, master=self)
            except Exception:
                self._wheel_img = None
            self._wheel_key = key
        self.wheel.delete("all")
        if self._wheel_img is not None:
            self.wheel.create_image(0, 0, image=self._wheel_img, anchor="nw")
        else:
            self.wheel.create_oval(2, 2, S - 2, S - 2, fill=self.get_color(), outline=P["border"])
        import math
        R = S / 2.0 - 1
        ang = self.hue * 2 * math.pi
        mx = S / 2.0 + math.cos(ang) * self.sat * R
        my = S / 2.0 + math.sin(ang) * self.sat * R
        self.wheel.create_oval(mx - 8, my - 8, mx + 8, my + 8, outline=P["bg"], width=4)
        self.wheel.create_oval(mx - 7, my - 7, mx + 7, my + 7, outline="#ffffff", width=2)
        # value bar
        bw = max(60, self.bar.winfo_width())
        base = T.hsv_to_rgb(self.hue, self.sat, 1.0)
        key2 = (T.rgb2hex(base), bw)
        if key2 != self._bar_key and Image is not None and ImageTk is not None:
            gi = T.gradient_image(bw, 18, "#000000", T.rgb2hex(base), "h")
            try:
                self._bar_img = ImageTk.PhotoImage(T.rounded_image(bw, 18, 9, grad=("#000000", T.rgb2hex(base)), direction="h", outline=P["border"]), master=self)
            except Exception:
                self._bar_img = None
            self._bar_key = key2
        self.bar.delete("all")
        if self._bar_img is not None:
            self.bar.create_image(0, 0, image=self._bar_img, anchor="nw")
        kx = max(8, min(bw - 8, self.val * bw))
        self.bar.create_oval(kx - 7, 2, kx + 7, 16, fill="#ffffff", outline=P["border"], width=1)
        self.hex_var.set(self.get_color())
        self.swatch.delete("all")
        self._swatch_img = rounded_photo(150, 34, 10, fill=self.get_color(),
                                         outline=P["border"])
        if self._swatch_img is not None:
            self.swatch.create_image(0, 0, image=self._swatch_img, anchor="nw")

    def refresh(self):
        self.configure(bg=self.P["card"])
        self.hex_box.config(bg=self.P["field"], fg=self.P["text"],
                            highlightbackground=self.P["border"],
                            highlightcolor=self.P["secondary"])
        self._wheel_key = None
        self._bar_key = None
        self._redraw()
