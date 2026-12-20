#!/usr/bin/env python3
"""
YouTube -> audio / video / clip converter (GUI + command line), built on yt-dlp.

Setup:
    pip install -U yt-dlp static-ffmpeg pillow
    (A system ffmpeg + ffprobe on your PATH also works. static-ffmpeg is only a fallback.)

Usage:
    python yt_converter.py                        # opens the window
    python yt_converter.py URL --format mp3       # command line
    python yt_converter.py URL --format flac --out ~/Music
    python yt_converter.py URL --format mp4 --quality 720 --fit-mb 25
    python yt_converter.py --cut file.mp4         # window with the cut tool for a local file
    python yt_converter.py --cut-url URL          # window with the parts editor open
    python yt_converter.py --check URL            # window with the link already checked

Only download content you own, that is in the public domain / Creative Commons,
or that you otherwise have permission to download. Respect YouTube's Terms of
Service and copyright law in your country.
"""
import argparse
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path

try:
    import ytc_core as C
    import ytc_theme as T
    import ytc_widgets as W
except ImportError as e:  # pragma: no cover
    sys.exit(f"Missing app file: {e}. Keep yt_converter.py, ytc_core.py, ytc_theme.py and "
             f"ytc_widgets.py in the same folder.")


def work_area(root):
    """Left, top, width, height of the main monitor area (without taskbar)."""
    if os.name == "nt":
        try:
            import ctypes

            class RECT(ctypes.Structure):
                _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                            ("r", ctypes.c_long), ("b", ctypes.c_long)]

            rc = RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0):
                w, h = rc.r - rc.l, rc.b - rc.t
                if w > 200 and h > 200:
                    return rc.l, rc.t, w, h
        except Exception:
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def is_http(u):
    return u.startswith(("http://", "https://"))


# ------------------------------------------------------------------- CLI ----
def run_cli(args):
    ffmpeg = C.find_ffmpeg()
    if not ffmpeg:
        sys.exit("ffmpeg was not found. Run:  pip install -U static-ffmpeg")
    urls = [u for u in args.url if u.strip()]
    embed = not args.no_embed
    fmt = args.format
    quality = args.quality or C.DEFAULT_QUALITY.get(fmt)
    failures = 0
    outdir = Path(args.out)
    for i, url in enumerate(urls, 1):
        prefix = f"[{i}/{len(urls)}] " if len(urls) > 1 else ""
        tmp = None
        try:
            print(f"{prefix}Reading video info...")
            info = C.fetch_info(url)
            title = info.get("title") or "video"
            print(f"{prefix}{title}")
            tmp = tempfile.mkdtemp(prefix="ytc_cli_")
            last = [0.0]

            def hook(d):
                now = time.time()
                if d.get("status") == "downloading":
                    if now - last[0] < 0.2:
                        return
                    last[0] = now
                    total = d.get("total_bytes") or d.get("total_bytes_estimate")
                    done = d.get("downloaded_bytes") or 0
                    speed = C.human_speed(d.get("speed"))
                    if total:
                        line = f"{prefix}Downloading... {done / total * 100:5.1f}%  {speed}"
                    else:
                        line = f"{prefix}Downloading... {done / 1048576:.1f} MB  {speed}"
                    print("\r" + line.ljust(70), end="", flush=True)
                elif d.get("status") == "finished":
                    print(f"\r{prefix}Download finished, converting...".ljust(70))

            class _Log:
                def debug(self, m): pass
                def info(self, m): pass
                def warning(self, m): pass
                def error(self, m): print(f"\n{prefix}{str(m).replace('ERROR: ', '').strip()}")

            sq = {"fmt": fmt, "quality": quality, "size_limit": 0}
            sources = C.download_source(url, fmt, C.source_quality(sq), tmp, ffmpeg,
                                        playlist=args.playlist, hook=hook, logger=_Log())
            ext = C.FORMATS[fmt]["ext"]
            cover = C.prepare_cover(info, tmp) if embed else None
            for sp in sources:
                final = outdir / f"{sp.stem}.{ext}"
                print(f"{prefix}Converting to {ext.upper()}...")
                C.render_output(
                    sp, final, fmt, quality=quality,
                    extras={"normalize": args.normalize, "fade_in": args.fade_in,
                            "fade_out": args.fade_out, "speed": args.speed},
                    cover=cover, meta={"title": info.get("title") or sp.stem,
                                       "artist": info.get("uploader") or ""},
                    embed=embed, size_limit=(int(args.fit_mb * C.MB) if args.fit_mb else None),
                    log=lambda m: print(f"{prefix}{m}"))
                print("\r" + f"{prefix}Done. Saved {final}".ljust(70))
        except Exception as e:
            failures += 1
            print(f"\n{prefix}Error: {str(e).replace('ERROR: ', '').strip()}")
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        sys.exit(1)


# ------------------------------------------------------------------- GUI ----
def run_gui(cut_file=None, cut_url=None, check_url=None, open_settings_first=False):
    ffmpeg = C.find_ffmpeg()
    ffprobe = C.find_ffprobe(ffmpeg)
    settings = C.load_settings()
    P = T.make_palette(settings=settings)

    root = tk.Tk()
    root.title("YT Converter")
    root.configure(bg=P["bg"])

    families = set(tkfont.families())
    UI = next((f for f in ("Segoe UI Variable Text", "Segoe UI", "Arial")
               if f in families), "TkDefaultFont")
    HEAD = next((f for f in ("Segoe UI Variable Display", UI) if f in families), UI)
    MONO = next((f for f in ("Cascadia Mono", "Cascadia Code", "Consolas")
                 if f in families), "TkFixedFont")
    ICON = next((f for f in ("Segoe MDL2 Assets", "Segoe Fluent Icons", "Segoe UI Symbol")
                 if f in families), UI)
    P.update({"ui": UI, "head": HEAD, "mono": MONO, "icon_font": ICON})

    msgs = queue.Queue()
    cancel_event = threading.Event()
    busy = [False]
    check_busy = [False]
    accent_hooks = []

    def accent(fn):
        accent_hooks.append(fn)

    def look_dict():
        return {"surface": P.get("surface", "midnight"),
                "grad_dir": P.get("grad_dir", "diag"),
                "flat_buttons": bool(P.get("flat_buttons")),
                "top_bar": bool(P.get("top_bar", True))}

    RECOLOR_OPTS = ("bg", "fg", "highlightbackground", "highlightcolor",
                    "insertbackground", "selectbackground", "selectforeground",
                    "disabledforeground", "activebackground", "activeforeground")

    def recolor_tree(w, mapping):
        """Swap old palette colours for new ones on every plain tk widget."""
        if not mapping:
            return
        try:
            for opt in RECOLOR_OPTS:
                try:
                    cur = w.cget(opt)
                except Exception:
                    continue
                if isinstance(cur, str):
                    nv = mapping.get(cur.lower())
                    if nv:
                        try:
                            w.configure(**{opt: nv})
                        except Exception:
                            pass
            base = getattr(w, "_base", None)
            if isinstance(base, str) and base.lower() in mapping:
                w._base = mapping[base.lower()]
            rf = getattr(w, "refresh", None)
            if callable(rf) and base is not None:
                try:
                    rf()
                except Exception:
                    pass
        except Exception:
            pass
        for c in w.winfo_children():
            recolor_tree(c, mapping)

    def apply_theme_live(save=True):
        T.derive_palette(P)
        for fn in list(accent_hooks):
            try:
                fn()
            except Exception:
                pass
        if save:
            settings["theme"] = {k: P[k] for k in T.THEME_KEYS}
            settings["look"] = look_dict()
            C.save_settings(settings)

    def num_text(v):
        try:
            return "%g" % float(v)
        except Exception:
            return "0"

    def parse_num(text, default=0.0, lo=0.0, hi=30.0):
        try:
            v = float(str(text).replace(",", ".").strip())
        except Exception:
            v = default
        return max(lo, min(hi, v))

    wrap_jobs = {}

    def wlabel(parent, text="", font=None, fg=None, bg=None, anchor="w",
               min_wrap=120):
        lbl = tk.Label(parent, text=text, font=font or (UI, 10), fg=fg or P["text"],
                       bg=bg or P["card"], anchor=anchor, justify="left")
        lbl.config(wraplength=280)

        def flush():
            wrap_jobs.pop(str(lbl), None)
            try:
                w = max(min_wrap, lbl.winfo_width() - 2)
                if abs(float(lbl.cget("wraplength") or 0) - w) > 8:
                    lbl.config(wraplength=w)
            except Exception:
                pass

        def on_cfg(e):
            w = max(min_wrap, e.width - 2)
            if abs(float(lbl.cget("wraplength") or 0) - w) > 8 and str(lbl) not in wrap_jobs:
                wrap_jobs[str(lbl)] = lbl.after(50, flush)
        lbl.bind("<Configure>", on_cfg, add="+")
        return lbl

    def caps(parent, text, bg=None):
        return tk.Label(parent, text=text, bg=bg or P["card"], fg=P["muted"],
                        font=(UI, 8, "bold"))

    def sep(parent, pady=(12, 12)):
        f = tk.Frame(parent, bg=P["border"], height=1)
        f.pack(fill="x", pady=pady)
        return f

    def card_head(parent, badge, title, sub=None, right=None):
        row = tk.Frame(parent, bg=P["card"])
        row.pack(fill="x")
        if badge is not None:
            b = W.Badge(row, P, badge, 24)
            b.pack(side="left", padx=(0, 10))
            accent(b.refresh)
        tk.Label(row, text=title, bg=P["card"], fg=P["text"],
                 font=(HEAD, 12, "bold")).pack(side="left")
        if sub:
            tk.Label(row, text=sub, bg=P["card"], fg=P["muted"],
                     font=(UI, 9)).pack(side="left", padx=(8, 0))
        if right:
            right(row)
        return row

    # window icon
    try:
        from PIL import Image as _PILImage, ImageDraw as _PILDraw
        ico = T.rounded_image(64, 64, 18, grad=P["grad_primary"])
        _PILDraw.Draw(ico).polygon([(25, 18), (25, 46), (47, 32)], fill=P["on_primary"])
        _icon_ph = W.photo_of(ico)
        if _icon_ph is not None:
            root.iconphoto(True, _icon_ph)
    except Exception:
        pass

    # top accent line
    top_line = tk.Canvas(root, height=4, bg=P["bg"], highlightthickness=0, bd=0)
    top_line.pack(fill="x")

    def draw_top_line(e=None):
        w = max(2, top_line.winfo_width())
        img = W.rounded_photo(w, 4, 2, grad=P["grad_primary"], direction="h")
        top_line._img = img
        top_line.delete("all")
        if img is not None:
            top_line.create_image(0, 0, image=img, anchor="nw")
    top_line.bind("<Configure>", draw_top_line)
    accent(draw_top_line)

    outer = tk.Frame(root, bg=P["bg"])
    outer.pack(fill="both", expand=True, padx=22, pady=(14, 16))

    def apply_topbar():
        try:
            if P.get("top_bar", True):
                if not top_line.winfo_manager():
                    top_line.pack(fill="x", before=outer)
                    draw_top_line()
            elif top_line.winfo_manager():
                top_line.pack_forget()
        except Exception:
            pass
    accent(apply_topbar)

    # ------------------------------------------------------------- header --
    header = tk.Frame(outer, bg=P["bg"])
    header.pack(fill="x", pady=(0, 14))
    logo = tk.Canvas(header, width=46, height=46, bg=P["bg"], highlightthickness=0, bd=0)
    logo.pack(side="left")

    def draw_logo():
        logo.delete("all")
        img = W.rounded_photo(46, 46, 15, grad=P["grad_primary"],
                              direction=P.get("grad_dir", "diag"))
        logo._img = img
        if img is not None:
            logo.create_image(0, 0, image=img, anchor="nw")
        logo.create_polygon(18, 14, 18, 32, 33, 23, fill=P["on_primary"], outline="")
    accent(draw_logo)
    draw_logo()
    title_col = tk.Frame(header, bg=P["bg"])
    title_col.pack(side="left", padx=(12, 0))
    tk.Label(title_col, text="YT Converter", bg=P["bg"], fg=P["text"],
             font=(HEAD, 20, "bold")).pack(anchor="w")
    tk.Label(title_col, text="YouTube to audio, video and clips", bg=P["bg"], fg=P["muted"],
             font=(UI, 9)).pack(anchor="w")

    ready = bool(ffmpeg and ffprobe)
    status_pill = W.StatPill(header, P, "ffmpeg ready" if ready else "ffmpeg missing", ok=ready)
    status_pill.pack(side="right")
    accent(status_pill.refresh)

    def toggle_settings():
        open_settings()

    cog = W.RButton(header, "", command=toggle_settings, P=P, style="chip",
                    icon="\uE713", icon_font=(ICON, 13), fixed_w=42, fixed_h=42,
                    padx=0, pady=0)
    cog.pack(side="right", padx=(0, 10))

    # --------------------------------------------------------------- body --
    body = tk.Frame(outer, bg=P["bg"])
    body.pack(fill="both", expand=True)
    body.grid_rowconfigure(0, weight=1)
    body.grid_columnconfigure(0, weight=1, minsize=470)
    body.grid_columnconfigure(1, weight=0)
    left = W.ScrollArea(body, P)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
    right = W.ScrollArea(body, P)
    right.grid(row=0, column=1, sticky="ns")
    right.canvas.configure(width=296)
    lc = left.inner
    rc = right.inner

    # ============================================================ CARD 1 ====
    c1 = W.Card(lc, P)
    c1.pack(fill="x", pady=(0, 12))
    b1 = c1.body
    card_head(b1, "1", "Paste a video link", "YouTube video, Shorts or playlist link")
    placeholder = "Paste a link here:  https://www.youtube.com/watch?v=..."
    url_wrap = W.TextBox(b1, P, lines=3, font=(UI, 10))
    url_wrap.pack(fill="x", pady=(12, 10))
    url_box = url_wrap.text
    url_box.config(fg=P["muted"])
    url_box.insert("1.0", placeholder)
    accent(url_wrap.refresh)

    def box_is_empty():
        return url_box.get("1.0", "end-1c").strip() in ("", placeholder)

    def box_focus_in(_=None):
        if url_box.get("1.0", "end-1c") == placeholder:
            url_box.delete("1.0", "end")
            url_box.config(fg=P["text"])

    def box_focus_out(_=None):
        if not url_box.get("1.0", "end-1c").strip():
            url_box.delete("1.0", "end")
            url_box.insert("1.0", placeholder)
            url_box.config(fg=P["muted"])

    url_box.bind("<FocusIn>", box_focus_in, add="+")
    url_box.bind("<FocusOut>", box_focus_out, add="+")

    def set_url_text(text):
        url_box.delete("1.0", "end")
        text = (text or "").strip()
        if text:
            url_box.config(fg=P["text"])
            url_box.insert("1.0", text)
        else:
            url_box.config(fg=P["muted"])
            url_box.insert("1.0", placeholder)

    checked = {"url": None, "info": None, "summ": None, "thumb": None}

    def auto_check_pasted():
        if check_busy[0] or busy[0]:
            return
        raw = "" if box_is_empty() else url_box.get("1.0", "end-1c").strip()
        urls = [u.strip() for u in raw.splitlines() if u.strip()]
        if len(urls) == 1 and is_http(urls[0]) and urls[0] != checked["url"]:
            check_link()

    def paste_url():
        try:
            clip = root.clipboard_get().strip()
        except tk.TclError:
            return
        if not clip:
            return
        was_empty = box_is_empty()
        box_focus_in()
        if was_empty:
            url_box.delete("1.0", "end")
            url_box.insert("1.0", clip)
        else:
            cur = url_box.get("1.0", "end-1c").strip()
            url_box.insert("end", "\n" + clip)
        url_box.config(fg=P["text"])
        url_box.see("end")
        root.after(30, auto_check_pasted)

    url_box.bind("<<Paste>>", lambda e: root.after(40, auto_check_pasted), add="+")

    lbtns = tk.Frame(b1, bg=P["card"])
    lbtns.pack(fill="x")
    paste_btn = W.RButton(lbtns, "Paste link", paste_url, P=P, style="chip",
                          font=(UI, 9, "bold"), padx=14, pady=7, base=P["card"])
    paste_btn.pack(side="left")
    check_btn = W.RButton(lbtns, "Check link", lambda: check_link(), P=P, style="primary",
                          font=(UI, 9, "bold"), padx=18, pady=7)
    check_btn.pack(side="left", padx=(8, 0))
    clear_btn = W.RButton(lbtns, "Clear", lambda: clear_urls(), P=P, style="ghost",
                          font=(UI, 9), padx=12, pady=7, base=P["card"])
    clear_btn.pack(side="left", padx=(8, 0))
    accent(lambda: (paste_btn.refresh(), check_btn.refresh(), clear_btn.refresh(),
                    clear_btn.config(bg=P["card"])))

    # preview (hidden until a link is checked)
    pv_frame = tk.Frame(b1, bg=P["card"])
    tk.Frame(pv_frame, bg=P["border"], height=1).pack(fill="x", pady=(12, 12))
    pv_row = tk.Frame(pv_frame, bg=P["card"])
    pv_row.pack(fill="x")
    thumb_box = tk.Canvas(pv_row, width=208, height=117, bg=P["card"],
                          highlightthickness=0, bd=0)
    thumb_box.pack(side="left", anchor="n")
    pv_col = tk.Frame(pv_row, bg=P["card"])
    pv_col.pack(side="left", fill="both", expand=True, padx=(14, 0))
    pv_title = wlabel(pv_col, "", font=(HEAD, 11, "bold"), min_wrap=180)
    pv_title.pack(fill="x")
    pv_meta = wlabel(pv_col, "", font=(UI, 9), fg=P["muted"], min_wrap=180)
    pv_meta.pack(fill="x", pady=(4, 0))
    pv_up = wlabel(pv_col, "", font=(UI, 9), fg=P["muted"], min_wrap=180)
    pv_up.pack(fill="x")
    pv_btns = tk.Frame(pv_col, bg=P["card"])
    pv_btns.pack(fill="x", pady=(10, 0))
    thumb_save_btn = W.RButton(pv_btns, "Save max thumbnail", lambda: save_thumb_click(),
                               P=P, style="chip", font=(UI, 9, "bold"), padx=12, pady=6,
                               base=P["card"])
    thumb_save_btn.pack(side="left")
    thumb_copy_btn = W.RButton(pv_btns, "Copy image", lambda: copy_thumb_click(),
                               P=P, style="chip", font=(UI, 9, "bold"), padx=12, pady=6,
                               base=P["card"])
    thumb_copy_btn.pack(side="left", padx=(8, 0))
    accent(lambda: (thumb_save_btn.config(bg=P["card"]), thumb_copy_btn.config(bg=P["card"]),
                    thumb_save_btn.refresh(), thumb_copy_btn.refresh()))
    pv_msg = wlabel(pv_col, "", font=(UI, 9), fg=P["muted"], min_wrap=180)
    pv_msg.pack(fill="x", pady=(6, 0))

    def show_thumb_placeholder(text="No preview"):
        thumb_box.delete("all")
        img = W.rounded_photo(208, 117, 12, fill=P["field"], outline=P["border"])
        thumb_box._img = img
        if img is not None:
            thumb_box.create_image(0, 0, image=img, anchor="nw")
        thumb_box.create_text(104, 58, text=text, fill=P["muted"], font=(UI, 9),
                              justify="center", width=180)

    def set_thumb_box(img):
        if img is None:
            show_thumb_placeholder()
            return
        try:
            pil = C._crop_to_aspect(img, 208.0 / 117.0).resize((208, 117), C._pil_image_module().LANCZOS)
            pil = T.rounded_mask_image(pil, 12)
            ph = W.photo_of(pil)
        except Exception:
            ph = None
        if ph is None:
            show_thumb_placeholder()
            return
        thumb_box.delete("all")
        thumb_box._img = ph
        thumb_box.create_image(0, 0, image=ph, anchor="nw")

    def show_pv_frame():
        if not pv_frame.winfo_manager():
            pv_frame.pack(fill="x")

    def show_preview(summ, img):
        show_pv_frame()
        set_thumb_box(img)
        bits = []
        if summ.get("duration"):
            bits.append("length " + C.fmt_clock(summ["duration"]))
        if summ.get("height"):
            line = f"{summ.get('width', 0)}x{summ['height']}"
            if summ.get("fps"):
                line += f" @ {summ['fps']:.0f} fps"
            bits.append(line)
        if summ.get("abr"):
            bits.append(f"audio ~{summ['abr']:.0f} kbps")
        if summ.get("has_subs"):
            bits.append("subtitles")
        if summ.get("is_live"):
            bits.append("LIVE")
        pv_title.config(text=summ.get("title") or "(no title)", fg=P["text"])
        pv_meta.config(text="  ·  ".join(bits))
        pv_up.config(text=summ.get("uploader") or "")
        pv_msg.config(text="Thumbnail: press Save for the largest size, or Copy to paste it.",
                      fg=P["muted"])
        thumb_save_btn.set_on(True)
        thumb_copy_btn.set_on(True)

    def show_preview_error(err):
        show_pv_frame()
        checked.update({"url": None, "info": None, "summ": None, "thumb": None})
        show_thumb_placeholder("No preview")
        pv_title.config(text="Could not read this link", fg=P["text"])
        pv_meta.config(text="")
        pv_up.config(text="")
        pv_msg.config(text=err, fg=P["red"])
        thumb_save_btn.set_on(False)
        thumb_copy_btn.set_on(False)

    def check_state_done():
        check_busy[0] = False
        check_btn.set_on(not busy[0])

    def check_worker(url):
        try:
            info = C.fetch_info(url)
            summ = C.summarize_info(info)
            img, _data, _u = C.fetch_thumbnail(info)
            msgs.put(("info", (url, summ, info, img, None)))
        except Exception as e:
            msgs.put(("info", (url, None, None, None, str(e).replace("ERROR: ", "").strip())))

    def check_link():
        if check_busy[0] or busy[0]:
            return
        raw = "" if box_is_empty() else url_box.get("1.0", "end-1c")
        urls = [u.strip() for u in raw.splitlines() if u.strip()]
        if not urls:
            messagebox.showwarning("Missing URL", "Paste a video link first.", parent=root)
            return
        url = urls[0]
        if not is_http(url):
            messagebox.showwarning("Bad link", "The link must start with http:// or https://",
                                   parent=root)
            return
        check_busy[0] = True
        check_btn.set_on(False)
        show_pv_frame()
        pv_title.config(text="Checking the link...", fg=P["muted"])
        pv_meta.config(text="")
        pv_up.config(text="")
        pv_msg.config(text="")
        show_thumb_placeholder("Loading...")
        thumb_save_btn.set_on(False)
        thumb_copy_btn.set_on(False)
        threading.Thread(target=check_worker, args=(url,), daemon=True).start()

    def save_thumb_click():
        if not checked["info"] or not checked["url"]:
            return
        outdir = Path(dir_var.get().strip() or str(C.DEFAULT_DIR))
        sid = checked["summ"].get("id") or ""
        stem = C.safe_name(checked["summ"].get("title") or "video") + (f" [{sid}]" if sid else "")
        pv_msg.config(text="Saving the biggest thumbnail...", fg=P["muted"])
        info = checked["info"]

        def job():
            try:
                path = C.save_max_thumbnail(info, outdir, stem)
                msgs.put(("thumb_saved", (str(path), None)))
            except Exception as ex:
                msgs.put(("thumb_saved", (None, str(ex))))
        threading.Thread(target=job, daemon=True).start()

    def copy_thumb_click():
        img = checked.get("thumb")
        if img is None:
            pv_msg.config(text="There is no thumbnail to copy.", fg=P["red"])
            return
        okc = C.copy_image_to_clipboard(img)
        pv_msg.config(text="Thumbnail copied. Press Ctrl+V in any app." if okc
                      else "Could not copy the thumbnail.", fg=P["green"] if okc else P["red"])

    def clear_urls():
        set_url_text("")
        checked.update({"url": None, "info": None, "summ": None, "thumb": None})
        if pv_frame.winfo_manager():
            pv_frame.pack_forget()
        if ed["open"] and ed["mode"] == "url":
            close_editor()
        main_parts.clear()
        main_parts_url[0] = None
        refresh_parts_ui()
        url_box.focus_set()

    # ============================================================ CARD 2 ====
    c2 = W.Card(lc, P)
    c2.pack(fill="x", pady=(0, 12))
    b2 = c2.body
    main_parts = []
    main_parts_url = [None]

    def parts_head_right(row):
        clear_main_btn = W.RButton(row, "Clear", lambda: clear_main_parts(), P=P,
                                   style="ghost", font=(UI, 9), padx=10, pady=5,
                                   base=P["card"])
        clear_main_btn.pack(side="right")
        choose_btn = W.RButton(row, "Choose parts", lambda: toggle_parts_editor(), P=P,
                               style="chip", font=(UI, 9, "bold"), padx=14, pady=6,
                               base=P["card"])
        choose_btn.pack(side="right", padx=(0, 8))
        accent(lambda: (choose_btn.config(bg=P["card"]), clear_main_btn.config(bg=P["card"]),
                        choose_btn.refresh(), clear_main_btn.refresh()))
        return clear_main_btn, choose_btn

    row2 = tk.Frame(b2, bg=P["card"])
    row2.pack(fill="x")
    b2_badge = W.Badge(row2, P, "2", 24)
    b2_badge.pack(side="left", padx=(0, 10))
    accent(b2_badge.refresh)
    tk.Label(row2, text="Pick parts", bg=P["card"], fg=P["text"],
             font=(HEAD, 12, "bold")).pack(side="left")
    tk.Label(row2, text="optional", bg=P["card"], fg=P["muted"],
             font=(UI, 9)).pack(side="left", padx=(8, 0))
    clear_main_btn, choose_btn = parts_head_right(row2)

    parts_summary = wlabel(b2, "", font=(UI, 9), fg=P["muted"])
    parts_summary.pack(fill="x", pady=(10, 0))

    # ---- inline parts editor
    editor = tk.Frame(b2, bg=P["card"])
    pvrow = tk.Frame(editor, bg=P["card"])
    pvrow.pack(fill="x", pady=(14, 10))
    pv_box = tk.Canvas(pvrow, width=288, height=162, bg=P["card"], highlightthickness=0, bd=0)
    pv_box.pack(side="left", anchor="n")
    ed_info = tk.Frame(pvrow, bg=P["card"])
    ed_info.pack(side="left", fill="both", expand=True, padx=(16, 0))
    ed_title = wlabel(ed_info, "", font=(UI, 9), fg=P["muted"], min_wrap=160)
    ed_title.pack(fill="x")
    caps(ed_info, "PREVIEW AT").pack(anchor="w", pady=(8, 0))
    ed_time = tk.Label(ed_info, text="0:00.0", bg=P["card"], fg=P["primary"],
                       font=(HEAD, 24, "bold"))
    ed_time.pack(anchor="w")
    accent(lambda: ed_time.config(fg=P["primary"]))
    ed_hint = wlabel(ed_info, "", font=(UI, 10, "bold"), min_wrap=160)
    ed_hint.pack(fill="x")
    ed_help = wlabel(ed_info,
                     "Drag the handles on the filmstrip to set where a part starts and ends. "
                     "Drag the middle to move a part. Click the ruler to look at any moment.",
                     font=(UI, 8), fg=P["muted"], min_wrap=160)
    ed_help.pack(fill="x", pady=(8, 0))

    ed = {"mode": None, "key": None, "open": False, "busy": False, "frames": [],
          "preview_cache": {}, "preview_t": 0.0, "info": None, "summ": None,
          "no_parts": False, "note": None, "time_labels": [], "token": 0}

    def ed_placeholder(text):
        pv_box.delete("all")
        img = W.rounded_photo(288, 162, 14, fill=P["field"], outline=P["border"])
        pv_box._bg = img
        if img is not None:
            pv_box.create_image(0, 0, image=img, anchor="nw")
        pv_box.create_text(144, 81, text=text, fill=P["muted"], font=(UI, 9),
                           justify="center", width=240)

    def preview_at(t):
        if not ed["open"]:
            return
        t = max(0.0, min(timeline.duration, float(t)))
        ed["preview_t"] = t
        timeline.set_marker(t)
        ed_time.config(text=C.fmt_precise(t))
        frames = ed["frames"]
        if not frames:
            ed_placeholder(ed.get("note") or "Loading preview...")
            return
        idx = min(range(len(frames)), key=lambda i: abs(frames[i][0] - t))
        cache = ed["preview_cache"]
        if idx not in cache:
            cache[idx] = W.photo_of(frames[idx][1])
        ph = cache.get(idx)
        pv_box.delete("all")
        if ph is not None:
            pv_box._bg = ph
            pv_box.create_image(0, 0, image=ph, anchor="nw")

    def on_scrub(t):
        preview_at(t)

    def on_tl_change(live=False):
        if not ed["open"]:
            return
        refresh_parts_ui(bool(live))

    timeline = W.Timeline(editor, P, on_tl_change, on_scrub)
    timeline.pack(fill="x", pady=(0, 8))
    accent(timeline.refresh)

    plist_wrap = tk.Canvas(editor, bg=P["card"], highlightthickness=0, bd=0, height=4,
                           yscrollincrement=1)
    plist_wrap.pack(fill="x")
    plist = tk.Frame(plist_wrap, bg=P["card"])
    plist_win = plist_wrap.create_window(0, 0, window=plist, anchor="nw")

    def sync_plist():
        h = plist.winfo_reqheight()
        ch = min(h, 140) if h > 0 else 4
        if int(plist_wrap.cget("height")) != ch:
            plist_wrap.configure(height=ch)
        plist_wrap.configure(scrollregion=(0, 0, max(1, plist_wrap.winfo_width()), max(1, h)))

    def plist_on_cfg(e):
        plist_wrap.itemconfigure(plist_win, width=max(1, e.width))
        sync_plist()
    plist_wrap.bind("<Configure>", plist_on_cfg)
    plist.bind("<Configure>", lambda e: sync_plist())

    def plist_wheel(delta):
        if plist.winfo_reqheight() <= plist_wrap.winfo_height() + 1:
            return False
        dy = int(round(-float(delta) * 0.45))
        if dy:
            plist_wrap.yview_scroll(dy, "units")
        return True
    plist_wrap.wheel_scroll = plist_wheel

    ed_btns = tk.Frame(editor, bg=P["card"])
    ed_btns.pack(fill="x", pady=(10, 0))
    add_btn = W.RButton(ed_btns, "+ Add part", lambda: add_part(), P=P, style="chip",
                        font=(UI, 10, "bold"), padx=14, pady=8, base=P["card"])
    add_btn.pack(side="left")
    ed_clear_btn = W.RButton(ed_btns, "Clear parts", lambda: clear_parts_ed(), P=P,
                             style="ghost", font=(UI, 9, "bold"), padx=12, pady=8,
                             base=P["card"])
    ed_clear_btn.pack(side="left", padx=(8, 0))
    ed_go_btn = W.RButton(ed_btns, "Download parts", lambda: edit_primary(), P=P,
                          style="primary", font=(UI, 10, "bold"), padx=18, pady=8)
    ed_go_btn.pack(side="right")
    accent(lambda: (add_btn.config(bg=P["card"]), ed_clear_btn.config(bg=P["card"]),
                    add_btn.refresh(), ed_clear_btn.refresh(), ed_go_btn.refresh()))

    def rebuild_parts_list():
        for ch in plist.winfo_children():
            ch.destroy()
        ed["time_labels"] = []
        for i, (s, e) in enumerate(timeline.parts):
            sel = (i == timeline.sel)
            row = tk.Frame(plist, bg=P["card"])
            row.pack(fill="x", pady=1)
            dot = tk.Label(row, text="\u25cf", bg=P["card"],
                           fg=P["primary"] if sel else P["dim"], font=(UI, 9))
            dot.pack(side="left", padx=(2, 8), pady=5)
            name = tk.Label(row, text=f"Part {i + 1}", bg=P["card"],
                            fg=P["text"] if sel else P["muted"],
                            font=(UI, 10, "bold" if sel else "normal"), width=7, anchor="w")
            name.pack(side="left")
            tlbl = tk.Label(row, text=f"{C.fmt_clock(s)}  \u2013  {C.fmt_clock(e)}   ({C.fmt_clock(e - s)})",
                            bg=P["card"], fg=P["text"] if sel else P["muted"],
                            font=(MONO, 10), anchor="w")
            tlbl.pack(side="left")
            ed["time_labels"].append(tlbl)
            rm = W.RButton(row, "Remove", lambda idx=i: remove_at(idx), P=P, style="ghost",
                           font=(UI, 9), padx=10, pady=4, base=P["card"])
            rm.pack(side="right", padx=(4, 0))
            for wdg in (row, dot, name, tlbl):
                wdg.bind("<Button-1>", lambda ev, idx=i: select_at(idx))
        plist.update_idletasks()
        sync_plist()

    def refresh_parts_ui(live=False):
        n = len(main_parts)
        if n:
            txt = f"{n} part{'s' if n != 1 else ''}:  " + ",  ".join(
                f"{C.fmt_clock(s)} \u2013 {C.fmt_clock(e)}" for s, e in main_parts[:3])
            if n > 3:
                txt += f",  +{n - 3} more"
            parts_summary.config(text=txt, fg=P["text"])
        else:
            parts_summary.config(
                text="Whole video. Pick parts to download only the sections you want, "
                     "without downloading the whole video first.", fg=P["muted"])
        cur_url = None
        if not box_is_empty():
            ls = [u.strip() for u in url_box.get("1.0", "end-1c").splitlines() if u.strip()]
            cur_url = ls[0] if ls else None
        uses_parts = bool(main_parts) and main_parts_url[0] == cur_url
        running = busy[0] or ed["busy"]
        dl_btn.set_text(f"Download {len(main_parts)} part{'s' if len(main_parts) != 1 else ''}"
                        if uses_parts else "Download")
        choose_btn.set_on(not running)
        clear_main_btn.set_on(bool(n) and not running)
        if not ed["open"]:
            return
        tl = timeline
        en = len(tl.parts)
        ed_clear_btn.set_on(en > 0 and not running)
        add_btn.set_on(en < 24 and not running and not ed.get("no_parts") and not ed.get("loading"))
        if ed["mode"] == "file":
            ed_go_btn.set_text(f"Save {en} clip{'s' if en != 1 else ''}" if en else "Save clips")
        else:
            ed_go_btn.set_text(f"Download {en} part{'s' if en != 1 else ''}" if en else "Download parts")
        ed_go_btn.set_on(en > 0 and not running)
        if live:
            for i, lbl in enumerate(ed["time_labels"]):
                if i < en:
                    s, e = tl.parts[i]
                    lbl.config(text=f"{C.fmt_clock(s)}  \u2013  {C.fmt_clock(e)}   ({C.fmt_clock(e - s)})")
        else:
            rebuild_parts_list()
        if 0 <= tl.sel < en:
            s, e = tl.parts[tl.sel]
            ed_hint.config(text=f"Part {tl.sel + 1}:  {C.fmt_clock(s)} \u2013 {C.fmt_clock(e)}   ({C.fmt_clock(e - s)})",
                           fg=P["text"])
        elif ed.get("no_parts"):
            ed_hint.config(text="Parts are not available for this video.", fg=P["muted"])
        elif ed.get("loading"):
            ed_hint.config(text="Reading the video...", fg=P["muted"])
        else:
            ed_hint.config(text="No part yet. Press + Add part.", fg=P["muted"])

    def select_at(i):
        if not ed["open"]:
            return
        timeline.sel = i
        timeline.draw()
        if 0 <= i < len(timeline.parts):
            preview_at(timeline.parts[i][0])
        refresh_parts_ui()

    def remove_at(i):
        if not ed["open"] or ed["busy"] or busy[0]:
            return
        if 0 <= i < len(timeline.parts):
            timeline.parts.pop(i)
            timeline.sel = min(i, len(timeline.parts) - 1)
            timeline.draw()
            refresh_parts_ui()
            if 0 <= timeline.sel < len(timeline.parts):
                preview_at(timeline.parts[timeline.sel][0])
            else:
                preview_at(ed["preview_t"])

    def add_part():
        if not ed["open"] or ed["busy"] or busy[0] or ed.get("no_parts") or ed.get("loading"):
            return
        tl = timeline
        d = tl.duration
        if d <= 0.5:
            return
        if not tl.parts:
            ns, ne = 0.0, round(min(10.0, d), 1)
        else:
            last_end = max(e for s, e in tl.parts)
            if last_end + 1.0 < d:
                ns = round(min(last_end + 0.25, d - 1.0), 1)
                ne = round(min(d, ns + max(2.0, min(10.0, d - ns))), 1)
            else:
                ln = min(10.0, max(1.0, d * 0.2))
                ns = round(max(0.0, d / 2 - ln / 2), 1)
                ne = round(min(d, ns + ln), 1)
        if ne - ns < 0.5:
            return
        tl.parts.append([ns, ne])
        tl.sel = len(tl.parts) - 1
        tl.draw()
        refresh_parts_ui()
        preview_at(ns)
        plist_wrap.yview_moveto(1.0)

    def clear_parts_ed():
        if not ed["open"] or ed["busy"] or busy[0]:
            return
        timeline.parts.clear()
        timeline.sel = -1
        timeline.draw()
        refresh_parts_ui()
        preview_at(ed["preview_t"])

    def clear_main_parts():
        if busy[0] or ed["busy"]:
            return
        main_parts.clear()
        main_parts_url[0] = None
        if ed["open"] and ed["mode"] == "url":
            timeline.parts.clear()
            timeline.sel = -1
            timeline.draw()
            preview_at(ed["preview_t"])
        refresh_parts_ui()

    def build_ed_frames(pil_frames):
        PILImage = C._pil_image_module()
        frames, strip = [], []
        if W.ImageTk is not None and PILImage is not None:
            for t, img in pil_frames:
                try:
                    pv = C._fit_image(img, 288, 162)
                    canvas_im = PILImage.new("RGB", (288, 162), P["field"])
                    canvas_im.paste(pv, ((288 - pv.width) // 2, (162 - pv.height) // 2))
                    rounded = T.rounded_mask_image(canvas_im, 14)
                    tile = C._crop_to_aspect(img, W.Timeline.CELL_W / W.Timeline.CELL_H).resize(
                        (W.Timeline.CELL_W, W.Timeline.CELL_H), PILImage.LANCZOS)
                    ph = W.photo_of(tile)
                except Exception:
                    continue
                frames.append((t, rounded))
                if ph is not None:
                    strip.append((t, ph))
        ed["frames"] = frames
        ed["preview_cache"] = {}
        timeline.frames = strip
        timeline.draw()
        note = None
        if not frames:
            if ed["mode"] == "file" and str(ed["key"]).lower().endswith(C.AUDIO_EXTS):
                note = "Audio file - no video preview"
            elif W.ImageTk is None:
                note = "Preview needs Pillow (pip install pillow)"
            else:
                note = "No video preview for this link"
        ed["note"] = note
        preview_at(ed.get("preview_t") or 0.0)

    def ed_load_worker(mode, key, token):
        try:
            if mode == "url":
                info = checked["info"] if (checked["url"] == key and checked["info"]) else None
                if info is None:
                    info = C.fetch_info(key)
                summ = C.summarize_info(info)
                msgs.put(("ed_info", (mode, key, token, summ)))
                frames = C.fetch_cut_frames(info, float(summ.get("duration") or 0))
                msgs.put(("ed_frames", (mode, key, token, frames)))
            else:
                src = Path(key)
                pm = C.probe_media(src, ffprobe)
                summ = {"title": src.name, "duration": pm["duration"],
                        "width": pm["width"], "height": pm["height"]}
                msgs.put(("ed_info", (mode, key, token, summ)))
                frames, _d = C.extract_frames_file(src, ffmpeg, 24)
                msgs.put(("ed_frames", (mode, key, token, frames)))
        except Exception as ex:
            msgs.put(("ed_error", (mode, key, token, str(ex).replace("ERROR: ", "").strip())))

    def open_editor(mode, key):
        if ed["busy"]:
            return
        ed["token"] += 1
        token = ed["token"]
        ed.update({"mode": mode, "key": key, "open": True, "frames": [],
                   "preview_cache": {}, "preview_t": 0.0, "info": None, "summ": None,
                   "no_parts": False, "note": None, "loading": True})
        timeline.frames = []
        timeline.parts = []
        timeline.sel = -1
        timeline.marker = None
        timeline.duration = 60.0
        timeline.draw()
        ed_title.config(text="Reading video info..." if mode == "url" else Path(key).name)
        ed_time.config(text="0:00.0")
        ed_hint.config(text="", fg=P["muted"])
        ed_placeholder("Loading preview...")
        if not editor.winfo_manager():
            editor.pack(fill="x")
        choose_btn.set_text("Hide parts")
        refresh_parts_ui()
        threading.Thread(target=ed_load_worker, args=(mode, key, token), daemon=True).start()

    def close_editor():
        if ed["busy"]:
            return
        ed["token"] += 1
        ed["open"] = False
        ed["mode"] = None
        if editor.winfo_manager():
            editor.pack_forget()
        choose_btn.set_text("Choose parts")
        refresh_parts_ui()

    def toggle_parts_editor():
        if busy[0] or ed["busy"]:
            return
        if ed["open"]:
            close_editor()
            return
        raw = "" if box_is_empty() else url_box.get("1.0", "end-1c")
        urls = [u.strip() for u in raw.splitlines() if u.strip()]
        if not urls:
            messagebox.showwarning("Missing URL", "Paste a video link first, then check it and pick parts.", parent=root)
            return
        url = urls[0]
        if not is_http(url):
            messagebox.showwarning("Bad link", "The link must start with http:// or https://", parent=root)
            return
        if main_parts and main_parts_url[0] != url:
            main_parts.clear()
            main_parts_url[0] = None
            refresh_parts_ui()
        open_editor("url", url)

    def open_file_editor(path=None):
        if busy[0] or ed["busy"]:
            return
        if path is None:
            if last_files:
                path = last_files[-1]
            else:
                path = filedialog.askopenfilename(parent=root, title="Choose a video or audio file",
                                                  filetypes=[("Media files", "*.mp4 *.mkv *.webm *.mov *.mp3 *.m4a *.wav *.ogg *.flac"), ("All files", "*.*")])
                if not path:
                    return
        p = Path(path)
        if not p.is_file():
            messagebox.showerror("File missing", "That file is not in the folder any more.", parent=root)
            return
        open_editor("file", str(p))

    def edit_primary():
        if ed["mode"] == "url":
            apply_parts_and_download()
        else:
            save_clips()

    def apply_parts_and_download():
        if not ed["open"] or ed["mode"] != "url" or busy[0] or ed["busy"]:
            return
        parts = [[round(s, 2), round(e, 2)] for s, e in timeline.parts if e - s >= 0.2]
        if not parts:
            messagebox.showwarning("No parts", "Add a part first, or drag the handles.", parent=root)
            return
        main_parts[:] = parts
        main_parts_url[0] = ed["key"]
        refresh_parts_ui()
        start()

    # ============================================================ CARD 3 ====
    def values_for(fmt):
        kind = C.FORMATS[fmt]["kind"]
        if kind == "video":
            return list(C.VIDEO_HEIGHTS)
        if kind == "audio" and C.FORMATS[fmt]["lossy"]:
            return list(C.AUDIO_BITRATES)
        return None

    def valid_quality(fmt, q):
        vals = values_for(fmt)
        if not vals:
            return None
        return q if q in vals else C.DEFAULT_QUALITY.get(fmt)

    saved_q = settings.get("quality") or {}
    q_state = {k: valid_quality(k, saved_q.get(k) or C.DEFAULT_QUALITY.get(k))
               for k in C.DEFAULT_QUALITY}
    fmt_var = tk.StringVar(value=settings.get("format") if settings.get("format") in C.FORMATS else "mp3")

    c3 = W.Card(lc, P)
    c3.pack(fill="x", pady=(0, 12))
    b3 = c3.body
    card_head(b3, "3", "Format & quality")

    fmt_grid = tk.Frame(b3, bg=P["card"])
    fmt_grid.pack(fill="x", pady=(12, 0))
    for col in range(4):
        fmt_grid.grid_columnconfigure(col, weight=1, uniform="fmt")
    fmt_btns = {}
    for i, key in enumerate(C.FORMAT_ORDER):
        info = C.FORMATS[key]
        b = W.RButton(fmt_grid, key.upper(), lambda k=key: set_format(k), P=P, style="chip",
                      font=(UI, 10, "bold"), sub=info["sub"], sub_font=(UI, 8),
                      padx=6, pady=6, min_width=78, base=P["card"])
        b.grid(row=i // 4, column=i % 4, sticky="ew", padx=3, pady=3)
        fmt_btns[key] = b

    q_block = tk.Frame(b3, bg=P["card"])
    q_block.pack(fill="x", pady=(10, 0))
    q_head = tk.Frame(q_block, bg=P["card"])
    q_head.pack(fill="x")
    caps(q_head, "QUALITY").pack(side="left")
    q_value = tk.Label(q_head, text="", bg=P["card"], fg=P["primary"],
                       font=(HEAD, 13, "bold"))
    q_value.pack(side="right")
    accent(lambda: q_value.config(fg=P["primary"]))
    q_holder = tk.Frame(q_block, bg=P["card"])
    q_holder.pack(fill="x", pady=(2, 0))
    q_hint = wlabel(q_holder, "", font=(UI, 8), fg=P["muted"], min_wrap=160)
    q_note = wlabel(q_holder, "", font=(UI, 9), fg=P["muted"], min_wrap=160)

    def quality_text(fmt, q):
        kind = C.FORMATS[fmt]["kind"]
        if kind == "audio":
            txt = f"{q} kbps"
        else:
            txt = "Best available" if q == "best" else f"{q}p"
        if q == C.DEFAULT_QUALITY.get(fmt):
            txt += "  ·  default"
        return txt

    def quality_hint(fmt, q):
        kind = C.FORMATS[fmt]["kind"]
        if kind == "audio":
            if q == "320":
                return "Highest quality. Big files. Good for music."
            if q == "64":
                return "Small files. Good for speech and audiobooks."
            if q == "128":
                return "Good sound for speech. Small files."
            if q == "192":
                return "Good sound for most videos. This is the default."
            return "Higher kbps = better sound and a bigger file."
        if q == "best":
            return "Best = the highest resolution and frame rate this video has."
        if q == "4320":
            return "8K. Only works when the video is 8K."
        if int(q) >= 2160:
            return "4K and up. Only works when the video has it."
        if q == "1080":
            return "Full HD. The default for video."
        return "Higher number = sharper picture and a bigger file."

    def on_slider_change():
        fmt = fmt_var.get()
        vals = values_for(fmt)
        if not vals:
            return
        q = vals[quality_slider.index]
        q_state[fmt] = q
        q_value.config(text=quality_text(fmt, q))
        q_hint.config(text=quality_hint(fmt, q))

    quality_slider = W.Slider(q_holder, P, on_slider_change)
    accent(quality_slider.refresh)

    def current_quality():
        vals = values_for(fmt_var.get())
        if not vals:
            return None
        return vals[quality_slider.index]

    def apply_format():
        fmt = fmt_var.get()
        info = C.FORMATS[fmt]
        kind = info["kind"]
        for k, b in fmt_btns.items():
            b.set_style("primary" if k == fmt else "chip")
        vals = values_for(fmt)
        if not vals:
            quality_slider.pack_forget()
            q_hint.pack_forget()
            if not q_note.winfo_manager():
                q_note.pack(fill="x", pady=(6, 0))
            if kind == "gif":
                q_value.config(text="Short clip")
                q_note.config(text="GIF makes a short silent loop: up to 10 seconds, 12 frames per second, "
                                   "480 px wide. Pick parts (card 2) to choose the exact moment.")
            else:
                q_value.config(text="Lossless")
                q_note.config(text="Lossless audio. There is no quality setting. Files are much bigger "
                                   "than MP3, but nothing is lost.")
            return
        if q_note.winfo_manager():
            q_note.pack_forget()
        if not quality_slider.winfo_manager():
            quality_slider.pack(fill="x", pady=(4, 0))
        if not q_hint.winfo_manager():
            q_hint.pack(fill="x")
        cur = q_state.get(fmt) or C.DEFAULT_QUALITY[fmt]
        if cur not in vals:
            cur = C.DEFAULT_QUALITY[fmt]
        labels = [("Best" if v == "best" else (v if kind == "video" else v + "k")) for v in vals]
        quality_slider.set_data(labels, vals.index(cur))
        q_value.config(text=quality_text(fmt, cur))
        q_hint.config(text=quality_hint(fmt, cur))

    def set_format(fmt):
        if busy[0] or ed["busy"] or fmt == fmt_var.get():
            return
        cur = current_quality()
        if cur:
            q_state[fmt_var.get()] = cur
        fmt_var.set(fmt)
        apply_format()
        refresh_size_ui()

    accent(lambda: [b.refresh() for b in fmt_btns.values()])

    # presets
    sep(b3)
    caps(b3, "PRESETS").pack(anchor="w")
    preset_grid = tk.Frame(b3, bg=P["card"])
    preset_grid.pack(fill="x", pady=(6, 0))
    for col in range(3):
        preset_grid.grid_columnconfigure(col, weight=1, uniform="preset")
    preset_btns = []
    for i, name in enumerate(C.PRESET_ORDER):
        b = W.RButton(preset_grid, name, lambda n=name: apply_preset(n), P=P, style="chip",
                      font=(UI, 9, "bold"), padx=8, pady=7, base=P["card"])
        b.grid(row=i // 3, column=i % 3, sticky="ew", padx=3, pady=3)
        preset_btns.append(b)
    tk.Label(b3, text="Presets set the format, quality and audio extras in one click.",
             bg=P["card"], fg=P["muted"], font=(UI, 8), anchor="w").pack(fill="x", pady=(4, 0))

    # size limit
    sep(b3)
    caps(b3, "SIZE LIMIT").pack(anchor="w")
    size_hint = wlabel(b3, "", font=(UI, 8), fg=P["muted"], min_wrap=160)
    size_hint.pack(fill="x", pady=(2, 6))
    size_var = tk.StringVar(value=settings.get("size_limit") or "none")
    size_grid = tk.Frame(b3, bg=P["card"])
    size_grid.pack(fill="x")
    for col in range(4):
        size_grid.grid_columnconfigure(col, weight=1, uniform="size")
    size_btns = {}
    for i, k in enumerate(C.SIZE_ORDER):
        b = W.RButton(size_grid, C.SIZE_LABELS[k], lambda key=k: set_size(key), P=P, style="chip",
                      font=(UI, 9, "bold"), padx=6, pady=7, base=P["card"])
        b.grid(row=0, column=i, sticky="ew", padx=3, pady=3)
        size_btns[k] = b
    accent(lambda: [b.refresh() for b in size_btns.values()])

    def set_size(k):
        if busy[0] or ed["busy"] or settings.get("auto_discord"):
            return
        size_var.set(k)
        settings["size_limit"] = k
        refresh_size_ui()
        C.save_settings(settings)

    def refresh_size_ui():
        auto = bool(settings.get("auto_discord"))
        running = busy[0] or ed["busy"]
        sel = settings.get("discord_limit") if auto else size_var.get()
        for k, b in size_btns.items():
            b.set_on(not running)
            b.set_style("primary" if k == sel else "chip")
        if auto:
            lim = C.SIZE_PRESETS.get(settings.get("discord_limit") or "discord", C.SIZE_PRESETS["discord"])
            size_hint.config(text=f"Auto Discord limit is ON: every file is made under {C.fmt_size(lim)} "
                                  "so it can always be sent. Change it with the cog (Settings).")
        else:
            size_hint.config(text="Compresses the file to fit the limit. Works for MP3, M4A, OGG, MP4 and WebM. "
                                  "Lossless formats and GIF are not changed.")

    # ==================================================== CARD: EXTRAS ====
    c4 = W.Card(lc, P)
    c4.pack(fill="x", pady=(0, 12))
    b4 = c4.body
    row4 = tk.Frame(b4, bg=P["card"])
    row4.pack(fill="x")
    tk.Label(row4, text="Audio extras & captions", bg=P["card"], fg=P["text"],
             font=(HEAD, 12, "bold")).pack(side="left")
    tk.Label(row4, text="optional", bg=P["card"], fg=P["muted"],
             font=(UI, 9)).pack(side="left", padx=(8, 0))

    norm_var = tk.BooleanVar(value=bool(settings.get("normalize")))
    norm_chk = W.Check(b4, P, "Normalize volume (even loudness)", norm_var)
    norm_chk.pack(anchor="w", pady=(12, 0))
    accent(norm_chk.refresh)

    fade_row = tk.Frame(b4, bg=P["card"])
    fade_row.pack(fill="x", pady=(10, 0))
    tk.Label(fade_row, text="Fade in", bg=P["card"], fg=P["text"],
             font=(UI, 10)).pack(side="left")
    fi_var = tk.StringVar(value=num_text(settings.get("fade_in") or 0))
    fi_box = W.EntryBox(fade_row, P, fi_var, height=32, width=56, font=(UI, 10))
    fi_box.pack(side="left", padx=(8, 3))
    accent(fi_box.refresh)
    tk.Label(fade_row, text="s", bg=P["card"], fg=P["muted"], font=(UI, 9)).pack(side="left")
    tk.Label(fade_row, text="Fade out", bg=P["card"], fg=P["text"],
             font=(UI, 10)).pack(side="left", padx=(18, 0))
    fo_var = tk.StringVar(value=num_text(settings.get("fade_out") or 0))
    fo_box = W.EntryBox(fade_row, P, fo_var, height=32, width=56, font=(UI, 10))
    fo_box.pack(side="left", padx=(8, 3))
    accent(fo_box.refresh)
    tk.Label(fade_row, text="s", bg=P["card"], fg=P["muted"], font=(UI, 9)).pack(side="left")
    tk.Label(fade_row, text="seconds (0 = off)", bg=P["card"], fg=P["muted"],
             font=(UI, 8)).pack(side="left", padx=(10, 0))

    sp_head = tk.Frame(b4, bg=P["card"])
    sp_head.pack(fill="x", pady=(12, 0))
    caps(sp_head, "SPEED").pack(side="left")
    speed_value = tk.Label(sp_head, text="1x", bg=P["card"], fg=P["primary"],
                           font=(HEAD, 12, "bold"))
    speed_value.pack(side="right")
    accent(lambda: speed_value.config(fg=P["primary"]))

    def on_speed_change():
        try:
            speed_value.config(text=C.SPEED_LABELS[speed_slider.index])
        except Exception:
            pass

    speed_slider = W.Slider(b4, P, on_speed_change)
    speed_slider.pack(fill="x", pady=(2, 0))
    accent(speed_slider.refresh)
    try:
        saved_speed = float(settings.get("speed") or 1.0)
    except Exception:
        saved_speed = 1.0
    speed_slider.set_data(C.SPEED_LABELS,
                          min(range(len(C.SPEED_STEPS)), key=lambda i: abs(C.SPEED_STEPS[i] - saved_speed)))

    sep(b4)
    subs_row = tk.Frame(b4, bg=P["card"])
    subs_row.pack(fill="x")
    subs_var = tk.BooleanVar(value=bool(settings.get("subs_save")))
    subs_chk = W.Check(subs_row, P, "Save subtitles file", subs_var)
    subs_chk.pack(side="left")
    accent(subs_chk.refresh)
    sformat_var = tk.StringVar(value=settings.get("subs_format") or "srt")
    sf_btns = {}
    for key in ("vtt", "srt"):
        b = W.RButton(subs_row, key.upper(), lambda k=key: set_sformat(k), P=P, style="chip",
                      font=(UI, 8, "bold"), padx=9, pady=4, fixed_w=46, base=P["card"])
        b.pack(side="right", padx=(4, 0))
        sf_btns[key] = b
    accent(lambda: [b.refresh() for b in sf_btns.values()])
    tk.Label(subs_row, text="Language", bg=P["card"], fg=P["muted"],
             font=(UI, 9)).pack(side="right", padx=(10, 6))
    lang_var = tk.StringVar(value=settings.get("subs_lang") or "en")
    lang_box = W.EntryBox(subs_row, P, lang_var, height=30, width=52, font=(UI, 9))
    lang_box.pack(side="right")
    accent(lang_box.refresh)

    def refresh_sformat():
        for k, b in sf_btns.items():
            b.set_style("primary" if k == sformat_var.get() else "chip")

    def set_sformat(k):
        if busy[0] or ed["busy"]:
            return
        sformat_var.set(k)
        refresh_sformat()

    burn_row = tk.Frame(b4, bg=P["card"])
    burn_row.pack(fill="x", pady=(10, 0))
    burn_var = tk.BooleanVar(value=bool(settings.get("subs_burn")))
    burn_chk = W.Check(burn_row, P, "Burn captions into the video", burn_var)
    burn_chk.pack(side="left")
    accent(burn_chk.refresh)
    tk.Label(burn_row, text="MP4 and WebM only · automatic captions work too", bg=P["card"],
             fg=P["muted"], font=(UI, 8)).pack(side="left", padx=(10, 0))

    # ============================================================ CARD 4 ====
    c5 = W.Card(lc, P)
    c5.pack(fill="x", pady=(0, 4))
    b5 = c5.body
    card_head(b5, "4", "Save to")
    save_row = tk.Frame(b5, bg=P["card"])
    save_row.pack(fill="x", pady=(12, 0))
    dir_var = tk.StringVar(value=settings.get("outdir") or str(C.DEFAULT_DIR))
    dir_wrap = W.EntryBox(save_row, P, dir_var, height=38, font=(UI, 10))
    dir_wrap.pack(side="left", fill="x", expand=True, padx=(0, 8))
    accent(dir_wrap.refresh)

    def browse():
        d = filedialog.askdirectory(parent=root, initialdir=dir_var.get())
        if d:
            dir_var.set(d)

    browse_btn = W.RButton(save_row, "Browse", browse, P=P, style="chip",
                           font=(UI, 9, "bold"), padx=14, pady=8, base=P["card"])
    browse_btn.pack(side="left")
    accent(lambda: (browse_btn.config(bg=P["card"]), browse_btn.refresh()))

    opt_row = tk.Frame(b5, bg=P["card"])
    opt_row.pack(fill="x", pady=(12, 0))
    embed_var = tk.BooleanVar(value=bool(settings.get("embed", True)))
    embed_chk = W.Check(opt_row, P, "Embed cover art and tags", embed_var)
    embed_chk.pack(side="left")
    playlist_var = tk.BooleanVar(value=bool(settings.get("playlist", False)))
    playlist_chk = W.Check(opt_row, P, "Download whole playlist", playlist_var)
    playlist_chk.pack(side="left", padx=(18, 0))
    accent(lambda: (embed_chk.refresh(), playlist_chk.refresh()))
    tk.Label(b5, text="Files keep the video title and link ID in their names.", bg=P["card"],
             fg=P["muted"], font=(UI, 8), anchor="w").pack(fill="x", pady=(10, 0))

    # ========================================================= RIGHT COLUMN ==
    rc1 = W.Card(rc, P)
    rc1.pack(fill="x", pady=(0, 12))
    tk.Label(rc1.body, text="How it works", bg=P["card"], fg=P["text"],
             font=(HEAD, 12, "bold")).pack(anchor="w")
    steps = [("1", "Paste the link", "Copy a YouTube link and press Paste link."),
             ("2", "Press Check link", "The thumbnail, title and length show up."),
             ("3", "Pick a format or parts", "Parts gives you only the sections you want."),
             ("4", "Press Download", "The file is saved and shows up in Recent.")]
    for num, t, d in steps:
        row = tk.Frame(rc1.body, bg=P["card"])
        row.pack(fill="x", pady=(10, 0))
        bd = W.Badge(row, P, num, 20)
        bd.pack(side="left", anchor="n")
        accent(bd.refresh)
        col = tk.Frame(row, bg=P["card"])
        col.pack(side="left", fill="x", expand=True, padx=(10, 0))
        tk.Label(col, text=t, bg=P["card"], fg=P["text"], font=(UI, 10, "bold"),
                 anchor="w").pack(anchor="w")
        tk.Label(col, text=d, bg=P["card"], fg=P["muted"], font=(UI, 8), anchor="w",
                 justify="left", wraplength=214).pack(anchor="w", pady=(1, 0))
    tk.Label(rc1.body, text="Tip: parts download only what you pick. The whole video is never downloaded.",
             bg=P["card"], fg=P["muted"], font=(UI, 8), wraplength=236, justify="left",
             anchor="w").pack(fill="x", pady=(12, 0))

    rc2 = W.Card(rc, P)
    rc2.pack(fill="x")
    hh = tk.Frame(rc2.body, bg=P["card"])
    hh.pack(fill="x")
    tk.Label(hh, text="Recent", bg=P["card"], fg=P["text"],
             font=(HEAD, 12, "bold")).pack(side="left")
    hist_items = [C.load_history()]

    def hist_clear_click():
        if busy[0] or ed["busy"]:
            return
        C.clear_history()
        hist_items[0] = []
        rebuild_history()

    hist_clear_btn = W.RButton(hh, "Clear", hist_clear_click, P=P, style="ghost",
                               font=(UI, 9), padx=10, pady=4, base=P["card"])
    hist_clear_btn.pack(side="right")
    accent(lambda: (hist_clear_btn.config(bg=P["card"]), hist_clear_btn.refresh()))
    hist_list = tk.Frame(rc2.body, bg=P["card"])
    hist_list.pack(fill="x", pady=(6, 0))

    def short_title(s, n=46):
        s = " ".join((s or "").split())
        return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"

    def entry_meta(e):
        bits = [str(e.get("fmt") or "").upper()]
        if e.get("parts"):
            s, en = e["parts"][0]
            bits.append(f"{C.fmt_clock(s)} \u2013 {C.fmt_clock(en)}")
        elif e.get("quality"):
            q = str(e["quality"])
            fi = C.FORMATS.get(e.get("fmt"))
            if q == "best":
                bits.append("Best")
            elif fi and fi["kind"] == "video":
                bits.append(q + "p")
            elif fi and fi["lossy"]:
                bits.append(q + " kbps")
        if e.get("size"):
            bits.append(C.fmt_size(e["size"]))
        if e.get("time"):
            bits.append(C.time_ago(e["time"]))
        return "  \u00b7  ".join(b for b in bits if b)

    def rebuild_history():
        for ch in hist_list.winfo_children():
            ch.destroy()
        items = (hist_items[0] or [])[:15]
        if not items:
            tk.Label(hist_list, text="No downloads yet. Finished files show up here, ready to download again.",
                     bg=P["card"], fg=P["muted"], font=(UI, 9), wraplength=236,
                     justify="left", anchor="w").pack(fill="x", pady=(4, 0))
            return
        for idx, e in enumerate(items):
            row = tk.Frame(hist_list, bg=P["card"])
            row.pack(fill="x", pady=(6 if idx else 2, 0))
            row.grid_columnconfigure(0, weight=1)
            col = tk.Frame(row, bg=P["card"])
            col.grid(row=0, column=0, sticky="w")
            tk.Label(col, text=short_title(e.get("title") or e.get("url") or "video"),
                     bg=P["card"], fg=P["text"], font=(UI, 9, "bold"), anchor="w",
                     justify="left", wraplength=176).pack(anchor="w")
            tk.Label(col, text=entry_meta(e), bg=P["card"], fg=P["muted"], font=(UI, 8),
                     anchor="w", justify="left", wraplength=184).pack(anchor="w", pady=(1, 0))
            again = W.RButton(row, "Again", lambda en=e: redownload(en), P=P, style="chip",
                              font=(UI, 8, "bold"), padx=10, pady=5, base=P["card"])
            again.grid(row=0, column=1, sticky="e", padx=(4, 0))
            accent(lambda b=again: (b.config(bg=P["card"]), b.refresh()))
            if idx < len(items) - 1:
                tk.Frame(hist_list, bg=P["border"], height=1).pack(fill="x", pady=(6, 0))

    def apply_entry(entry):
        set_url_text(entry.get("url") or "")
        fmt = entry.get("fmt")
        if fmt in C.FORMATS and fmt != fmt_var.get():
            cur = current_quality()
            if cur:
                q_state[fmt_var.get()] = cur
            fmt_var.set(fmt)
            apply_format()
        if fmt in C.FORMATS:
            vals = values_for(fmt)
            q = entry.get("quality")
            if vals and q in vals:
                q_state[fmt] = q
            apply_format()
        ex = entry.get("extras") or {}
        norm_var.set(bool(ex.get("normalize", False)))
        fi_var.set(num_text(ex.get("fade_in", 0)))
        fo_var.set(num_text(ex.get("fade_out", 0)))
        try:
            sp = float(ex.get("speed", 1.0) or 1.0)
        except Exception:
            sp = 1.0
        speed_slider.set_index(min(range(len(C.SPEED_STEPS)), key=lambda i: abs(C.SPEED_STEPS[i] - sp)))
        on_speed_change()
        sb = entry.get("subs") or {}
        subs_var.set(bool(sb.get("save", False)))
        burn_var.set(bool(sb.get("burn", False)))
        if sb.get("lang"):
            lang_var.set(sb.get("lang"))
        if sb.get("format") in ("srt", "vtt"):
            sformat_var.set(sb["format"])
            refresh_sformat()
        sk = entry.get("size_key")
        if sk in C.SIZE_PRESETS and sk != "none":
            size_var.set(sk)
        refresh_size_ui()
        if "embed" in entry:
            embed_var.set(bool(entry.get("embed")))
        main_parts[:] = [list(p) for p in (entry.get("parts") or [])]
        main_parts_url[0] = entry.get("url") if main_parts else None
        refresh_parts_ui()

    def redownload(entry):
        if busy[0] or ed["busy"] or check_busy[0]:
            return
        if not entry.get("url"):
            return
        apply_entry(entry)
        start()

    def apply_preset(name):
        if busy[0] or ed["busy"]:
            return
        p = C.PRESETS.get(name) or {}

        def reset_extras():
            norm_var.set(False)
            fi_var.set("0")
            fo_var.set("0")
            speed_slider.set_index(C.SPEED_STEPS.index(1.0))
            on_speed_change()

        if p.get("reset"):
            reset_extras()
            cur = fmt_var.get()
            if cur in q_state and C.DEFAULT_QUALITY.get(cur):
                q_state[cur] = C.DEFAULT_QUALITY[cur]
            apply_format()
            return
        if p.get("fmt") and p["fmt"] != fmt_var.get():
            set_format(p["fmt"])
        fmt = fmt_var.get()
        if p.get("quality") and fmt in q_state:
            q_state[fmt] = p["quality"]
            apply_format()
        if p.get("reset_extras"):
            reset_extras()
        ex = p.get("extras") or {}
        if ex:
            if "normalize" in ex:
                norm_var.set(bool(ex["normalize"]))
            if "fade_in" in ex:
                fi_var.set(num_text(ex["fade_in"]))
            if "fade_out" in ex:
                fo_var.set(num_text(ex["fade_out"]))
            if "speed" in ex:
                speed_slider.set_index(min(range(len(C.SPEED_STEPS)),
                                            key=lambda i: abs(C.SPEED_STEPS[i] - float(ex["speed"]))))
                on_speed_change()

    # ================================================================ DOCK ==
    dock = W.Card(outer, P, pad=(18, 14))
    dock.pack(fill="x", pady=(12, 0))
    db = dock.body
    d_row1 = tk.Frame(db, bg=P["card"])
    d_row1.pack(fill="x")
    status_lbl = tk.Label(
        d_row1,
        text=("Ready. Paste a link to start." if ready else
              "ffmpeg or ffprobe not found. Run: pip install static-ffmpeg"),
        bg=P["card"], fg=P["text"], font=(UI, 10, "bold"), anchor="w")
    status_lbl.pack(side="left")
    pct_lbl = tk.Label(d_row1, text="", bg=P["card"], fg=P["primary"],
                       font=(HEAD, 14, "bold"))
    pct_lbl.pack(side="right")
    accent(lambda: pct_lbl.config(fg=P["primary"]))
    detail_lbl = tk.Label(d_row1, text="", bg=P["card"], fg=P["muted"], font=(UI, 9))
    detail_lbl.pack(side="right", padx=(0, 12))
    bar = W.Bar(db, P, height=12)
    bar.pack(fill="x", pady=(10, 12))
    accent(bar.refresh)
    d_row2 = tk.Frame(db, bg=P["card"])
    d_row2.pack(fill="x")
    dl_btn = W.RButton(d_row2, "Download", lambda: start(), P=P, style="primary",
                       font=(UI, 11, "bold"), padx=22, pady=10, min_width=150)
    dl_btn.pack(side="right")
    cancel_btn = W.RButton(d_row2, "Cancel", lambda: do_cancel(), P=P, style="chip",
                           font=(UI, 10, "bold"), padx=16, pady=10, base=P["card"])
    cancel_btn.pack(side="right", padx=(0, 8))
    cancel_btn.set_on(False)
    accent(lambda: (cancel_btn.config(bg=P["card"]), cancel_btn.refresh(), dl_btn.refresh()))

    last_files = []
    last_outdir = [str(C.DEFAULT_DIR)]

    def open_outdir():
        folder = last_outdir[0]
        try:
            if not folder or not os.path.isdir(folder):
                return
            if os.name == "nt":
                os.startfile(folder)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            pass

    open_btn = W.RButton(d_row2, "Open folder", open_outdir, P=P, style="chip",
                         font=(UI, 9, "bold"), padx=12, pady=10, base=P["card"])
    open_btn.pack(side="left")
    open_btn.set_on(False)
    cut_btn = W.RButton(d_row2, "Cut a file...", lambda: open_file_editor(), P=P, style="chip",
                        font=(UI, 9, "bold"), padx=12, pady=10, base=P["card"])
    cut_btn.pack(side="left", padx=(8, 0))
    accent(lambda: (open_btn.config(bg=P["card"]), cut_btn.config(bg=P["card"]),
                    open_btn.refresh(), cut_btn.refresh()))

    def set_status(text, color=None):
        status_lbl.config(text=text, fg=color or P["text"])

    def set_progress(pct, detail=None):
        bar.set(pct)
        pct_lbl.config(text=f"{pct:.0f}%" if pct > 0.05 else "")
        if detail is not None:
            detail_lbl.config(text=detail)

    # ============================================================ WORKER ====
    def collect_settings():
        settings["format"] = fmt_var.get()
        cur = current_quality()
        if cur:
            q_state[fmt_var.get()] = cur
        settings["quality"] = {k: v for k, v in q_state.items() if v}
        settings["embed"] = bool(embed_var.get())
        settings["playlist"] = bool(playlist_var.get())
        settings["normalize"] = bool(norm_var.get())
        settings["fade_in"] = parse_num(fi_var.get(), 0.0)
        settings["fade_out"] = parse_num(fo_var.get(), 0.0)
        settings["speed"] = C.SPEED_STEPS[speed_slider.index]
        settings["subs_save"] = bool(subs_var.get())
        settings["subs_burn"] = bool(burn_var.get())
        settings["subs_lang"] = (lang_var.get().strip() or "en")
        settings["subs_format"] = sformat_var.get()
        settings["size_limit"] = size_var.get()
        settings["outdir"] = dir_var.get().strip() or str(C.DEFAULT_DIR)
        settings["theme"] = {k: P[k] for k in T.THEME_KEYS}
        settings["look"] = look_dict()
        try:
            C.save_settings(settings)
        except Exception:
            pass

    def build_spec():
        fmt = fmt_var.get()
        kind = C.FORMATS[fmt]["kind"]
        auto = bool(settings.get("auto_discord"))
        size_key = (settings.get("discord_limit") or "discord") if auto else size_var.get()
        return {
            "fmt": fmt,
            "quality": current_quality(),
            "extras": {"normalize": bool(norm_var.get()),
                       "fade_in": parse_num(fi_var.get(), 0.0),
                       "fade_out": parse_num(fo_var.get(), 0.0),
                       "speed": C.SPEED_STEPS[speed_slider.index]},
            "subs": {"save": bool(subs_var.get()),
                     "burn": bool(burn_var.get()) and kind == "video",
                     "lang": lang_var.get().strip() or "en",
                     "format": sformat_var.get()},
            "size_limit": C.SIZE_PRESETS.get(size_key, 0),
            "size_key": size_key,
            "embed": bool(embed_var.get()),
            "playlist": bool(playlist_var.get()),
            "outdir": dir_var.get().strip() or str(C.DEFAULT_DIR),
            "gif": {"max_len": C.GIF_MAX_LEN, "fps": C.GIF_FPS, "width": C.GIF_WIDTH},
        }

    def refresh_busy():
        running = busy[0] or ed["busy"]
        check_btn.set_on(not running and not check_busy[0])
        open_btn.set_on(not running and bool(last_files))
        cut_btn.set_on(not running)
        for b in fmt_btns.values():
            b.set_on(not running)
        for b in preset_btns:
            b.set_on(not running)
        for b in sf_btns.values():
            b.set_on(not running)
        cancel_btn.set_on(running)
        dl_btn.set_on(not running)
        refresh_size_ui()
        refresh_parts_ui()

    def render_task(src, final, spec, info, meta, tmpdir, clip, get_cues, report, log):
        fmt = spec["fmt"]
        kind = C.FORMATS[fmt]["kind"]
        subs_file = None
        cues_pair = get_cues() if get_cues else None
        if cues_pair:
            lang_key, cues, _is_auto = cues_pair
            c2 = C.clip_cues(cues, clip[0], clip[1]) if clip else list(cues)
            sf = spec["subs"]["format"]
            if spec["subs"]["save"] and c2:
                sub_path = final.with_name(final.stem + f".{lang_key}.{sf}")
                try:
                    sub_path.write_text(C.cues_to_text(c2, sf), encoding="utf-8")
                    log(f"Saved subtitles: {sub_path.name}")
                except Exception as e:
                    log(f"Could not save subtitles: {e}")
            if spec["subs"]["burn"] and kind == "video" and c2:
                cand = os.path.join(tmpdir, "ytc_subs.srt")
                try:
                    with open(cand, "w", encoding="utf-8") as f:
                        f.write(C.cues_to_text(c2, "srt"))
                    subs_file = cand
                except Exception as e:
                    log(f"Could not prepare subtitles: {e}")
        cover = None
        if spec["embed"] and C.FORMATS[fmt]["cover"] and info:
            cover = C.prepare_cover(info, tmpdir)
        C.render_output(src, final, fmt, quality=spec.get("quality"), extras=spec["extras"],
                        cover=cover, meta=meta, subs_file=subs_file, burn=bool(subs_file),
                        size_limit=spec["size_limit"] or None, gif_opts=spec["gif"],
                        embed=bool(spec["embed"]), start=(clip[0] if clip else 0.0),
                        clip_dur=((clip[1] - clip[0]) if clip else None),
                        progress_cb=report, cancel_check=cancel_event.is_set, log=log)

    def worker(urls, spec, parts_map):
        outdir = Path(spec["outdir"])
        try:
            outdir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        fmt = spec["fmt"]
        ext = C.FORMATS[fmt]["ext"]
        kind = C.FORMATS[fmt]["kind"]
        units = []
        for u in urls:
            p = parts_map.get(u)
            if p:
                units += [(u, i + 1, len(p), part) for i, part in enumerate(p)]
            else:
                units.append((u, 0, 0, None))
        total = max(1, len(units))
        info_cache, cues_cache = {}, {}
        counts = {"ok": 0, "failed": 0}
        files = []
        aborted = False
        for idx, (url, part_no, part_count, part) in enumerate(units):
            if cancel_event.is_set():
                aborted = True
                break

            def report(frac, detail="", idx=idx):
                pct = (idx + max(0.0, min(1.0, frac))) / total * 100.0
                msgs.put(("progress", (pct, detail)))

            def log(text):
                msgs.put(("log", text))

            prefix = f"[{idx + 1}/{total}] " if total > 1 else ""
            tmp = None
            try:
                if url not in info_cache:
                    msgs.put(("status", prefix + "Reading video info..."))
                    info_cache[url] = C.fetch_info(url)
                info = info_cache[url]
                title = info.get("title") or "video"
                vid = info.get("id") or ""
                stem = f"{C.safe_name(title)} [{vid}]" if vid else C.safe_name(title)
                meta = {"title": title, "artist": info.get("uploader") or info.get("channel") or ""}
                subs_on = bool(spec["subs"]["save"] or (spec["subs"]["burn"] and kind == "video"))

                def get_cues(url=url, info=info):
                    if url not in cues_cache:
                        try:
                            cues_cache[url] = C.fetch_subtitle_cues(info, spec["subs"]["lang"])
                        except Exception as e:
                            cues_cache[url] = None
                            log(f"Subtitles: {e}")
                    return cues_cache[url]

                made = []
                if part is not None:
                    ps, pe = part
                    msgs.put(("status", f"{prefix}Part {part_no}/{part_count}:  "
                                           f"{C.fmt_clock(ps)} – {C.fmt_clock(pe)}"))
                    report(0.0, "Downloading part")
                    tmp = tempfile.mkdtemp(prefix="ytc_job_")
                    src, _sdur = C.download_part_media(
                        url, ps, pe, info, C.source_quality(spec), ffmpeg, tmp,
                        lambda f: report(f * 0.55, ""), cancel_event.is_set, fmt=fmt)
                    msgs.put(("status", f"{prefix}Converting part {part_no}..."))
                    final = outdir / f"{stem}_part{part_no}.{ext}"
                    render_task(src, final, spec, info, meta, tmp, (ps, pe, part_no),
                                (get_cues if subs_on else None),
                                lambda f: report(0.55 + 0.45 * f, ""), log)
                    made.append(final)
                else:
                    msgs.put(("status", prefix + f"Downloading “{short_title(title, 46)}”..."))
                    report(0.0, "Downloading")
                    tmp = tempfile.mkdtemp(prefix="ytc_job_")
                    dl_state = {"f": 0.0}

                    def hook(d, dl_state=dl_state):
                        if cancel_event.is_set():
                            raise C.DownloadCancelled("cancelled")
                        if d.get("status") == "downloading":
                            total_b = d.get("total_bytes") or d.get("total_bytes_estimate")
                            done_b = d.get("downloaded_bytes") or 0
                            frac = min(1.0, done_b / total_b) if total_b else 0.0
                            dl_state["f"] = frac * 0.5
                            bits = []
                            sp = C.human_speed(d.get("speed"))
                            if sp:
                                bits.append(sp)
                            if d.get("eta") is not None:
                                bits.append("ETA " + C.human_time(d.get("eta")))
                            report(dl_state["f"], "  ·  ".join(bits))
                        elif d.get("status") == "finished":
                            dl_state["f"] = 0.5
                            msgs.put(("status", prefix + "Converting..."))
                            report(0.5, "")

                    class QLogger:
                        def debug(self, m): pass
                        def info(self, m): pass
                        def warning(self, m): pass
                        def error(self, m):
                            log(f"yt-dlp: {str(m).replace('ERROR: ', '').strip()}")

                    sources = C.download_source(url, fmt, C.source_quality(spec), tmp, ffmpeg,
                                                playlist=bool(spec["playlist"]), hook=hook,
                                                logger=QLogger())
                    if not sources:
                        raise RuntimeError("The download finished but no media file was found.")
                    n_src = len(sources)
                    single = (n_src == 1 and not spec["playlist"])
                    for j, sp in enumerate(sources):
                        if cancel_event.is_set():
                            raise C.DownloadCancelled("cancelled")
                        if single:
                            fmeta, finfo = meta, info
                        else:
                            side = C.read_sidecar_info(sp)
                            fmeta = {"title": side.get("title") or sp.stem,
                                     "artist": side.get("uploader") or ""}
                            finfo = {"id": side.get("id") or "", "title": fmeta["title"],
                                     "thumbnail": side.get("thumbnail") or "",
                                     "thumbnails": side.get("thumbnails") or [],
                                     "uploader": fmeta["artist"]}
                        final = outdir / f"{sp.stem}.{ext}"
                        if n_src > 1:
                            msgs.put(("status", prefix + f"Converting {j + 1}/{n_src}..."))
                        render_task(sp, final, spec, finfo, fmeta, tmp, None,
                                    (get_cues if (single and subs_on) else None),
                                    lambda f, j=j, n=n_src: report(0.5 + 0.5 * (j + f) / n, ""), log)
                        made.append(final)
                counts["ok"] += 1
                files.extend(made)
                msgs.put(("progress", ((idx + 1) / total * 100.0, "")))
                if made:
                    hentry = {"url": url, "title": title, "fmt": fmt,
                              "quality": spec.get("quality") or "",
                              "parts": [[part[0], part[1]]] if part is not None else None,
                              "size": sum(p.stat().st_size for p in made if p.exists()),
                              "time": time.time(), "extras": dict(spec["extras"]),
                              "subs": dict(spec["subs"]), "embed": bool(spec["embed"]),
                              "size_key": spec.get("size_key") or "none"}
                    items = C.add_history(hentry, settings.get("history_max") or 25)
                    msgs.put(("history", items))
            except C.DownloadCancelled:
                log("Cancelled.")
                cancel_event.set()
                aborted = True
                break
            except Exception as e:
                counts["failed"] += 1
                log(f"{prefix}Error: {str(e).replace('ERROR: ', '').strip()}")
                report(1.0)
            finally:
                if tmp:
                    shutil.rmtree(tmp, ignore_errors=True)
        if aborted:
            msgs.put(("done", ("Cancelled. Files already saved stay in the folder.", False, files, str(outdir))))
        else:
            bits = []
            if counts["ok"]:
                bits.append(f"{counts['ok']} done")
            if counts["failed"]:
                bits.append(f"{counts['failed']} failed")
            summary = f"{', '.join(bits) or 'Nothing downloaded'}. Saved to {outdir}"
            msgs.put(("done", (summary, counts["failed"] == 0 and counts["ok"] > 0,
                                files, str(outdir))))

    def start():
        if busy[0] or ed["busy"]:
            return
        raw = "" if box_is_empty() else url_box.get("1.0", "end-1c")
        urls = [u.strip() for u in raw.splitlines() if u.strip()]
        if not urls:
            messagebox.showwarning("Missing URL", "Paste a video link first.", parent=root)
            return
        bad = [u for u in urls if not is_http(u)]
        if bad:
            messagebox.showwarning("Bad link",
                                   "These links do not start with http:// or https://:\n\n"
                                   + "\n".join(bad[:3]), parent=root)
            return
        if not ffmpeg:
            messagebox.showerror(
                "ffmpeg missing",
                "ffmpeg was not found.\n\nRun this in a terminal:\n"
                "    pip install -U static-ffmpeg\n\nThen open this app again.", parent=root)
            return
        if ed["open"] and ed["mode"] == "url" and ed["key"] == urls[0]:
            main_parts[:] = [[round(s, 2), round(e, 2)] for s, e in timeline.parts if e - s >= 0.2]
            main_parts_url[0] = urls[0] if main_parts else None
        if main_parts and main_parts_url[0] != urls[0]:
            main_parts.clear()
            main_parts_url[0] = None
        parts_map = {}
        if main_parts and main_parts_url[0] in urls:
            parts_map[main_parts_url[0]] = [(float(s), float(e)) for s, e in main_parts]
        spec = build_spec()
        collect_settings()
        cancel_event.clear()
        busy[0] = True
        refresh_busy()
        set_progress(0, "")
        set_status("Starting...")
        threading.Thread(target=worker, args=(urls, spec, parts_map), daemon=True).start()

    def do_cancel():
        if busy[0] or ed["busy"]:
            cancel_event.set()
            set_status("Cancelling...", P["muted"])
            cancel_btn.set_on(False)

    def clip_worker(src, parts, spec, outdir):
        made = []
        n = len(parts)
        ext = C.FORMATS[spec["fmt"]]["ext"]
        try:
            for i, (s, e) in enumerate(parts, 1):
                if cancel_event.is_set():
                    raise C.DownloadCancelled("cancelled")
                msgs.put(("status", f"Cutting clip {i}/{n}:  {C.fmt_clock(s)} – {C.fmt_clock(e)}"))
                msgs.put(("progress", ((i - 1) / n * 100.0, "")))
                final = outdir / f"{src.stem}_part{i}.{ext}"

                def cb(f, i=i, n=n):
                    msgs.put(("progress", (((i - 1) + f) / n * 100.0, "")))

                C.render_output(src, final, spec["fmt"], quality=spec.get("quality"),
                                extras=spec["extras"], cover=None, meta={"title": src.stem},
                                size_limit=spec["size_limit"] or None, gif_opts=spec["gif"],
                                embed=False, start=s, clip_dur=e - s, progress_cb=cb,
                                cancel_check=cancel_event.is_set,
                                log=lambda m: msgs.put(("log", m)))
                made.append(final)
            msgs.put(("clip_done", (True, made, str(outdir), None)))
        except C.DownloadCancelled:
            msgs.put(("clip_done", (False, made, str(outdir), "Cancelled.")))
        except Exception as ex:
            msgs.put(("clip_done", (False, made, str(outdir), str(ex).replace("ERROR: ", "").strip())))

    def save_clips():
        if not ed["open"] or ed["mode"] != "file" or ed["busy"] or busy[0]:
            return
        parts = [(round(s, 2), round(e, 2)) for s, e in timeline.parts if e - s >= 0.2]
        if not parts:
            messagebox.showwarning("No parts", "Add a part first, or drag the handles.", parent=root)
            return
        if not ffmpeg:
            messagebox.showerror("ffmpeg missing", "ffmpeg was not found. Run: pip install -U static-ffmpeg", parent=root)
            return
        src = Path(ed["key"])
        if not src.is_file():
            messagebox.showerror("File missing", "That file is not in the folder any more.", parent=root)
            return
        spec = build_spec()
        outdir = Path(spec["outdir"])
        try:
            outdir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        collect_settings()
        cancel_event.clear()
        ed["busy"] = True
        refresh_busy()
        set_progress(0, "")
        set_status("Starting...")
        threading.Thread(target=clip_worker, args=(src, parts, spec, outdir), daemon=True).start()

    # ============================================================ SETTINGS ==
    overlay = {"frame": None}

    def close_settings():
        fr = overlay["frame"]
        overlay["frame"] = None
        if fr is not None:
            try:
                fr.destroy()
            except Exception:
                pass
        collect_settings()
        refresh_size_ui()
        rebuild_history()

    def open_settings():
        fr = overlay["frame"]
        if fr is not None and fr.winfo_exists():
            fr.lift()
            return
        ov = tk.Frame(root, bg=P["bg"])
        ov.place(x=0, y=0, relwidth=1, relheight=1)
        ov.lift()
        overlay["frame"] = ov
        ov_widgets = []
        ov_hooks = []
        tl = tk.Canvas(ov, height=4, bg=P["bg"], highlightthickness=0, bd=0)
        tl.pack(fill="x")

        def draw_tl(e=None):
            w = max(2, tl.winfo_width())
            img = W.rounded_photo(w, 4, 2, grad=P["grad_primary"], direction="h")
            tl._img = img
            tl.delete("all")
            if img is not None:
                tl.create_image(0, 0, image=img, anchor="nw")
        tl.bind("<Configure>", draw_tl)
        ov_hooks.append(draw_tl)
        oh = tk.Frame(ov, bg=P["bg"])
        oh.pack(fill="x", padx=26, pady=(18, 12))
        tk.Label(oh, text="Settings", bg=P["bg"], fg=P["text"],
                 font=(HEAD, 20, "bold")).pack(side="left")
        tk.Label(oh, text="  Changes are saved as you go.", bg=P["bg"], fg=P["muted"],
                 font=(UI, 10)).pack(side="left", pady=(8, 0))
        done_btn = W.RButton(oh, "Done", close_settings, P=P, style="primary",
                             font=(UI, 10, "bold"), padx=22, pady=8)
        done_btn.pack(side="right")
        sc = W.ScrollArea(ov, P)
        sc.pack(fill="both", expand=True, padx=26, pady=(0, 18))
        sb = sc.inner

        # ---- appearance
        ac = W.Card(sb, P)
        ac.pack(fill="x", pady=(0, 12))
        ab = ac.body
        tk.Label(ab, text="Appearance", bg=P["card"], fg=P["text"],
                 font=(HEAD, 12, "bold")).pack(anchor="w")
        tk.Label(ab, text="Pick a ready-made scheme, or make your own with the colour wheel. "
                          "Each colour has a sub colour that it gradients into.", bg=P["card"],
                 fg=P["muted"], font=(UI, 9), anchor="w").pack(anchor="w", pady=(2, 0))
        caps(ab, "COLOUR SCHEMES").pack(anchor="w", pady=(12, 6))
        scheme_row = tk.Frame(ab, bg=P["card"])
        scheme_row.pack(fill="x")
        scheme_btns = {}
        ncol = 5
        for i, name in enumerate(T.SCHEME_ORDER):
            col = i % ncol
            if i < ncol:
                scheme_row.grid_columnconfigure(col, weight=1, uniform="scheme")
            b = W.RButton(scheme_row, name, lambda n=name: apply_scheme(n), P=P, style="chip",
                          font=(UI, 9, "bold"), padx=6, pady=6, base=P["card"])
            b.grid(row=i // ncol, column=col, sticky="ew", padx=3, pady=3)
            scheme_btns[name] = b
        osw = tk.Canvas(scheme_row, width=1, height=1, bg=P["card"], highlightthickness=0, bd=0)
        pick = {"group": "primary", "part": "main"}
        swatches = {}
        preview_bars = {}
        groups = (("primary", "Primary colour",
                   "Main buttons, progress bar, sliders, selected items"),
                  ("secondary", "Secondary colour",
                   "Step badges, part highlights, focus rings"))
        for group, title, desc in groups:
            row = tk.Frame(ab, bg=P["card"])
            row.pack(fill="x", pady=(14, 0))
            left = tk.Frame(row, bg=P["card"])
            left.pack(side="left", fill="x", expand=True)
            tk.Label(left, text=title, bg=P["card"], fg=P["text"],
                     font=(UI, 10, "bold")).pack(anchor="w")
            tk.Label(left, text=desc, bg=P["card"], fg=P["muted"],
                     font=(UI, 8)).pack(anchor="w")
            for part, tkey, label in (("main", group, "Main"),
                                      ("sub", group + "_sub", "Sub")):
                cv = tk.Canvas(row, width=50, height=50, bg=P["card"], highlightthickness=0,
                               bd=0, cursor="hand2")
                cv.pack(side="right", padx=(8, 0))
                swatches[(group, part)] = (cv, tkey)
                cv.bind("<Button-1>", lambda e, g=group, p=part: select_swatch(g, p))
            bar_c = tk.Canvas(row, width=150, height=16, bg=P["card"], highlightthickness=0, bd=0)
            bar_c.pack(side="right", padx=(12, 4))
            preview_bars[group] = (bar_c, "grad_" + group)

        pk_card = W.Card(ab, P, fill_key="field", radius=14, pad=(16, 12))
        pk_card.pack(fill="x", pady=(14, 0))
        pk = pk_card.body
        pick_title = tk.Label(pk, text="", bg=P["field"], fg=P["text"],
                              font=(UI, 10, "bold"), anchor="w")
        pick_title.pack(anchor="w")
        tk.Label(pk, text="Click the wheel for the colour, then the bar for how bright it is. "
                          "You can also type a HEX code.", bg=P["field"], fg=P["muted"],
                 font=(UI, 8), anchor="w").pack(anchor="w", pady=(1, 8))
        picker = W.ColorPicker(pk, P, on_change=lambda c: on_color_pick(c), bg=P["field"])
        picker.pack(anchor="w")
        reset_btn = W.RButton(ab, "Reset style and colours", lambda: reset_look(), P=P,
                              style="ghost", font=(UI, 9, "bold"), padx=12, pady=6,
                              base=P["card"])
        reset_btn.pack(anchor="w", pady=(12, 0))

        # ---- style (background, gradient, buttons, top bar)
        caps(ab, "STYLE").pack(anchor="w", pady=(16, 6))
        surf_row = tk.Frame(ab, bg=P["card"])
        surf_row.pack(fill="x")
        surf_btns = {}
        for i, key in enumerate(T.SURFACE_ORDER):
            surf_row.grid_columnconfigure(i, weight=1, uniform="surf")
            b = W.RButton(surf_row, T.SURFACE_LABELS[key], lambda k=key: set_look("surface", k),
                          P=P, style="chip", font=(UI, 9, "bold"), padx=6, pady=6,
                          base=P["card"])
            b.grid(row=0, column=i, sticky="ew", padx=3)
            surf_btns[key] = b
        tk.Label(ab, text="Changes the background, panels and fields. Accent colours stay the same.",
                 bg=P["card"], fg=P["muted"], font=(UI, 8), anchor="w").pack(anchor="w", pady=(6, 0))
        grow = tk.Frame(ab, bg=P["card"])
        grow.pack(fill="x", pady=(12, 0))
        tk.Label(grow, text="Gradient direction", bg=P["card"], fg=P["text"],
                 font=(UI, 10, "bold")).pack(side="left")
        dir_btns = {}
        for key, label in reversed(list(T.GRAD_DIRS)):
            b = W.RButton(grow, label, lambda k=key: set_look("grad_dir", k), P=P, style="chip",
                          font=(UI, 9, "bold"), padx=12, pady=5, base=P["card"])
            b.pack(side="right", padx=(6, 0))
            dir_btns[key] = b
        grad_var = tk.BooleanVar(value=not bool(P.get("flat_buttons")))
        grad_chk = W.Check(ab, P, "Gradient fill on main buttons (off = solid colour)", grad_var)
        grad_chk.pack(anchor="w", pady=(12, 0))
        top_var = tk.BooleanVar(value=bool(P.get("top_bar", True)))
        top_chk = W.Check(ab, P, "Show the colour bar at the top of the window", top_var)
        top_chk.pack(anchor="w", pady=(8, 0))
        ov_widgets.extend([grad_chk, top_chk])
        for b in list(surf_btns.values()) + list(dir_btns.values()):
            ov_widgets.append(b)

        def refresh_styles():
            for k, b in surf_btns.items():
                b.set_style("primary" if P.get("surface", "midnight") == k else "chip")
                b.refresh()
            for k, b in dir_btns.items():
                b.set_style("primary" if P.get("grad_dir", "diag") == k else "chip")
                b.refresh()
            grad_chk.refresh()
            top_chk.refresh()

        def set_look(key, value):
            if P.get(key) == value:
                return
            old = {k: P.get(k) for k in T.SURFACE_KEYS}
            P[key] = value
            T.derive_palette(P)
            if key == "surface":
                mapping = {}
                for k, o in old.items():
                    n = P.get(k)
                    if o and n and o.lower() != n.lower():
                        mapping[o.lower()] = n
                recolor_tree(root, mapping)
            apply_theme_live(save=True)
            refresh_styles()
            refresh_assets()

        def reset_look():
            old = {k: P.get(k) for k in T.SURFACE_KEYS}
            for k in T.THEME_KEYS:
                P[k] = T.SCHEMES["Ember"][k]
            P.update(T.LOOK_DEFAULTS)
            T.derive_palette(P)
            mapping = {}
            for k, o in old.items():
                n = P.get(k)
                if o and n and o.lower() != n.lower():
                    mapping[o.lower()] = n
            recolor_tree(root, mapping)
            apply_theme_live(save=True)
            grad_var.set(True)
            top_var.set(True)
            _cv, tkey = swatches[(pick["group"], pick["part"])]
            picker.set_color(P[tkey], notify=False)
            refresh_styles()
            refresh_assets()

        def on_grad_toggle(*_a):
            P["flat_buttons"] = not bool(grad_var.get())
            apply_theme_live(save=True)
            refresh_styles()

        def on_top_toggle(*_a):
            P["top_bar"] = bool(top_var.get())
            apply_theme_live(save=True)
            refresh_styles()

        grad_var.trace_add("write", on_grad_toggle)
        top_var.trace_add("write", on_top_toggle)

        def refresh_assets():
            for (g, p), (cv, tkey) in swatches.items():
                col = P[tkey]
                active = (pick["group"] == g and pick["part"] == p)
                cv.delete("all")
                img = W.rounded_photo(50, 50, 15, fill=col,
                                      outline=P["text"] if active else P["border"],
                                      ow=2 if active else 1)
                cv._img = img
                if img is not None:
                    cv.create_image(0, 0, image=img, anchor="nw")
                cv.create_text(25, 40, text="Main" if p == "main" else "Sub",
                               fill=T.text_on(col), font=(UI, 7, "bold"))
            for g, (c, gkey) in preview_bars.items():
                c.delete("all")
                img = W.rounded_photo(150, 16, 8, grad=P[gkey], direction="h")
                c._img = img
                if img is not None:
                    c.create_image(0, 0, image=img, anchor="nw")
            cur_scheme = None
            for name, sch in T.SCHEMES.items():
                if all(P[k].lower() == sch[k].lower() for k in T.THEME_KEYS):
                    cur_scheme = name
                    break
            for name, b in scheme_btns.items():
                b.set_on(True)
                b.set_style("primary" if name == cur_scheme else "chip")
                b.refresh()
            reset_btn.refresh()
            for wdg in ov_widgets:
                try:
                    wdg.refresh()
                except Exception:
                    pass
            for fn in ov_hooks:
                try:
                    fn()
                except Exception:
                    pass

        def select_swatch(g, p):
            pick["group"], pick["part"] = g, p
            _cv, tkey = swatches[(g, p)]
            picker.set_color(P[tkey], notify=False)
            pick_title.config(text="Editing: %s colour (%s)" % (
                "Primary" if g == "primary" else "Secondary",
                "main" if p == "main" else "sub"))
            refresh_assets()

        def on_color_pick(hexval):
            _cv, tkey = swatches[(pick["group"], pick["part"])]
            P[tkey] = T.valid_hex(hexval) or P[tkey]
            apply_theme_live(save=True)
            refresh_assets()

        def apply_scheme(name):
            sch = T.SCHEMES.get(name)
            if not sch:
                return
            for k in T.THEME_KEYS:
                P[k] = sch[k]
            apply_theme_live(save=True)
            _cv, tkey = swatches[(pick["group"], pick["part"])]
            picker.set_color(P[tkey], notify=False)
            refresh_assets()

        # ---- downloads
        dc = W.Card(sb, P)
        dc.pack(fill="x", pady=(0, 12))
        dcb = dc.body
        tk.Label(dcb, text="Downloads", bg=P["card"], fg=P["text"],
                 font=(HEAD, 12, "bold")).pack(anchor="w")
        for text, var in (("Embed cover art and tags", embed_var),
                          ("Download whole playlists", playlist_var),
                          ("Normalize volume by default", norm_var),
                          ("Save subtitles file by default", subs_var),
                          ("Burn captions into the video", burn_var)):
            chk = W.Check(dcb, P, text, var)
            chk.pack(anchor="w", pady=(8, 0))
            ov_widgets.append(chk)
        lrow = tk.Frame(dcb, bg=P["card"])
        lrow.pack(fill="x", pady=(10, 0))
        tk.Label(lrow, text="Subtitle language (for example: en, de, es, fr)", bg=P["card"],
                 fg=P["text"], font=(UI, 10)).pack(side="left")
        lang_box2 = W.EntryBox(lrow, P, lang_var, height=32, width=60, font=(UI, 9))
        lang_box2.pack(side="right")
        ov_widgets.append(lang_box2)
        sep(dcb, pady=(12, 10))
        caps(dcb, "DISCORD AUTO-FIT").pack(anchor="w")
        tk.Label(dcb, text="Discord's free upload limit is 10 MB. Turn this on and every download "
                           "is compressed to fit under the limit, so it can always be sent. "
                           "Lossless formats and GIF are not changed.", bg=P["card"], fg=P["muted"],
                 font=(UI, 9), anchor="w", justify="left", wraplength=660).pack(fill="x", pady=(2, 8))
        auto_var = tk.BooleanVar(value=bool(settings.get("auto_discord")))
        auto_chk = W.Check(dcb, P, "Always fit files under the Discord limit", auto_var)
        auto_chk.pack(anchor="w")
        ov_widgets.append(auto_chk)
        lim_row = tk.Frame(dcb, bg=P["card"])
        lim_row.pack(fill="x", pady=(10, 0))
        tk.Label(lim_row, text="Discord limit", bg=P["card"], fg=P["muted"],
                 font=(UI, 9)).pack(side="left", padx=(0, 10))
        lim_var = tk.StringVar(value=settings.get("discord_limit") or "discord")
        lim_btns = {}

        def refresh_lim():
            for k, b in lim_btns.items():
                b.set_style("primary" if k == lim_var.get() else "chip")

        def set_lim(k):
            lim_var.set(k)
            settings["discord_limit"] = k
            refresh_lim()
            collect_settings()
            refresh_size_ui()

        for k in ("discord", "discord25", "discord50"):
            b = W.RButton(lim_row, C.SIZE_LABELS[k], lambda key=k: set_lim(key), P=P, style="chip",
                          font=(UI, 9, "bold"), padx=14, pady=6)
            b.pack(side="left", padx=(0, 8))
            lim_btns[k] = b

        def on_auto_toggle(*_a):
            settings["auto_discord"] = bool(auto_var.get())
            collect_settings()
            refresh_size_ui()

        auto_var.trace_add("write", on_auto_toggle)
        refresh_lim()

        # ---- history
        hc = W.Card(sb, P)
        hc.pack(fill="x", pady=(0, 12))
        hcb = hc.body
        tk.Label(hcb, text="History & files", bg=P["card"], fg=P["text"],
                 font=(HEAD, 12, "bold")).pack(anchor="w")
        hrow = tk.Frame(hcb, bg=P["card"])
        hrow.pack(fill="x", pady=(12, 0))
        tk.Label(hrow, text="Items kept in Recent", bg=P["card"], fg=P["text"],
                 font=(UI, 10)).pack(side="left")
        hist_btns = {}

        def refresh_hbtns():
            cur = int(settings.get("history_max") or 25)
            for n, b in hist_btns.items():
                b.set_style("primary" if n == cur else "chip")

        def set_hmax(n):
            settings["history_max"] = n
            items = C.load_history()[:n]
            C.save_history(items)
            hist_items[0] = items
            rebuild_history()
            refresh_hbtns()

        for n in (10, 25, 50):
            b = W.RButton(hrow, str(n), lambda v=n: set_hmax(v), P=P, style="chip",
                          font=(UI, 9, "bold"), padx=14, pady=5)
            b.pack(side="right", padx=(6, 0))
            hist_btns[n] = b
        refresh_hbtns()
        clr_row = tk.Frame(hcb, bg=P["card"])
        clr_row.pack(fill="x", pady=(12, 0))

        def clear_hist_all():
            C.clear_history()
            hist_items[0] = []
            rebuild_history()

        clr_btn = W.RButton(clr_row, "Clear all history", clear_hist_all, P=P, style="chip",
                            font=(UI, 9, "bold"), padx=14, pady=6, base=P["card"])
        clr_btn.pack(side="left")
        ov_widgets.append(clr_btn)

        # ---- about
        xc = W.Card(sb, P)
        xc.pack(fill="x")
        xb = xc.body
        tk.Label(xb, text="About", bg=P["card"], fg=P["text"],
                 font=(HEAD, 12, "bold")).pack(anchor="w")
        tk.Label(xb, text=f"YT Converter {C.APP_VERSION}", bg=P["card"], fg=P["text"],
                 font=(UI, 10)).pack(anchor="w", pady=(8, 0))
        tk.Label(xb, text=("ffmpeg and ffprobe: ready" if ready else "ffmpeg or ffprobe: missing"),
                 bg=P["card"], fg=P["green"] if ready else P["red"],
                 font=(UI, 9)).pack(anchor="w", pady=(2, 0))
        tk.Label(xb, text=f"Settings file: {C.SETTINGS_FILE}", bg=P["card"], fg=P["muted"],
                 font=(MONO, 8), wraplength=640, justify="left", anchor="w").pack(fill="x", pady=(6, 0))
        tk.Label(xb, text="Only download content you have the right to download.",
                 bg=P["card"], fg=P["muted"], font=(UI, 8)).pack(anchor="w", pady=(6, 0))

        select_swatch("primary", "main")
        refresh_lim()
        sc.after(60, sc.sync)
        done_btn.focus_set()

    # ============================================================== POLLING ==
    pending = {"cut_url": cut_url}

    def poll():
        try:
            while True:
                kind, val = msgs.get_nowait()
                if kind == "progress":
                    pct, detail = val
                    set_progress(pct, detail)
                elif kind == "status":
                    set_status(val)
                elif kind == "log":
                    text = str(val)
                    print("[ytc]", text)
                    detail_lbl.config(text=short_title(text, 72))
                    if text.startswith("Error") or ": Error" in text or text.startswith("Subtitles:"):
                        set_status(short_title(text, 84), P["red"])
                elif kind == "info":
                    url, summ, info, img, err = val
                    check_busy[0] = False
                    check_btn.set_on(not busy[0])
                    if err:
                        show_preview_error(err)
                    else:
                        checked.update({"url": url, "info": info, "summ": summ, "thumb": img})
                        show_preview(summ, img)
                        if main_parts and main_parts_url[0] != url:
                            main_parts.clear()
                            main_parts_url[0] = None
                        if ed["open"] and ed["mode"] == "url" and ed["key"] != url and not busy[0]:
                            close_editor()
                        refresh_parts_ui()
                        if pending.get("cut_url") == url:
                            pending["cut_url"] = None
                            open_editor("url", url)
                elif kind == "thumb_saved":
                    path, err = val
                    if err:
                        pv_msg.config(text=err, fg=P["red"])
                    else:
                        p = Path(path)
                        sz = C.fmt_size(p.stat().st_size) if p.exists() else ""
                        pv_msg.config(text=f"Saved {p.name} ({sz})", fg=P["green"])
                        print("[ytc] Saved thumbnail:", path)
                elif kind == "history":
                    hist_items[0] = val
                    rebuild_history()
                elif kind == "ed_info":
                    mode, key, token, summ = val
                    if ed["open"] and ed["token"] == token and ed["mode"] == mode and ed["key"] == key:
                        ed["summ"] = summ
                        ed["loading"] = False
                        tl = timeline
                        dur = float(summ.get("duration") or 0)
                        ed_title.config(text=(summ.get("title") or key) if mode == "url" else Path(key).name,
                                        fg=P["text"] if mode == "url" else P["muted"])
                        if dur > 0.5 and not summ.get("is_live"):
                            tl.duration = dur
                            tl.parts = [[0.0, round(dur, 1)]]
                            tl.sel = 0
                            ed["no_parts"] = False
                        else:
                            tl.duration = 60.0
                            tl.parts = []
                            tl.sel = -1
                            ed["no_parts"] = True
                            ed["note"] = "No preview"
                        tl.draw()
                        refresh_parts_ui()
                        preview_at(0.0)
                elif kind == "ed_frames":
                    mode, key, token, frames = val
                    if ed["open"] and ed["token"] == token and ed["mode"] == mode and ed["key"] == key:
                        build_ed_frames(frames)
                elif kind == "ed_error":
                    mode, key, token, err = val
                    if ed["open"] and ed["token"] == token:
                        ed["loading"] = False
                        ed["no_parts"] = True
                        ed["note"] = "No preview"
                        ed_title.config(text=("Could not read this link" if mode == "url" else Path(key).name))
                        ed_placeholder("No preview")
                        set_status(err, P["red"])
                        refresh_parts_ui()
                elif kind == "done":
                    summary, success, files, outdir = val
                    last_files[:] = files
                    last_outdir[0] = outdir
                    busy[0] = False
                    if success:
                        set_status(summary, P["green"])
                        set_progress(100)
                    else:
                        set_status(summary, P["text"] if files else P["red"])
                        if files:
                            set_progress(100)
                    print("[ytc]", summary)
                    refresh_busy()
                elif kind == "clip_done":
                    success, made, outdir, err = val
                    ed["busy"] = False
                    if success:
                        last_files[:] = list(made)
                        last_outdir[0] = outdir
                        msg = f"Saved {len(made)} clip{'s' if len(made) != 1 else ''} to {outdir}"
                        set_status(msg, P["green"])
                        set_progress(100)
                        print("[ytc]", msg)
                    else:
                        if made:
                            last_files[:] = list(made)
                            last_outdir[0] = outdir
                        if err == "Cancelled.":
                            msg = "Cancelled." + (f" {len(made)} clip(s) saved." if made else "")
                            set_status(msg, P["muted"])
                        else:
                            msg = f"Error: {err}"
                            set_status(msg, P["red"])
                        print("[ytc]", msg)
                    refresh_busy()
        except queue.Empty:
            pass
        except Exception as e:  # never let a UI error stop the poll loop
            print("[ytc] poll error:", e)
        root.after(90, poll)

    def on_wheel(e):
        try:
            wdg = root.winfo_containing(e.x_root, e.y_root)
        except Exception:
            wdg = None
        while wdg is not None:
            fn = getattr(wdg, "wheel_scroll", None)
            if callable(fn):
                try:
                    fn(e.delta)
                except Exception:
                    pass
                break
            wdg = getattr(wdg, "master", None)

    root.bind_all("<MouseWheel>", on_wheel)

    # ------------------------------------------------------------- startup --
    apply_format()
    refresh_sformat()
    refresh_size_ui()
    refresh_parts_ui()
    rebuild_history()
    poll()
    root.update_idletasks()
    wl, wt, sw, sh = work_area(root)
    win_w = min(1220, max(880, sw - 80))
    win_h = min(950, max(660, sh - 60))
    x = wl + max(0, (sw - win_w) // 2)
    y = wt + max(0, (sh - win_h) // 2 - 8)
    root.geometry(f"{win_w}x{win_h}+{x}+{y}")
    root.minsize(min(860, win_w), min(640, win_h))

    def on_close():
        try:
            if busy[0] or ed["busy"]:
                cancel_event.set()
            collect_settings()
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    def startup():
        try:
            if check_url:
                set_url_text(check_url)
                check_link()
            elif cut_url:
                set_url_text(cut_url)
                check_link()
            if cut_file and Path(cut_file).is_file():
                open_editor("file", str(Path(cut_file).resolve()))
            if open_settings_first:
                open_settings()
        except Exception as e:
            print("[ytc] startup error:", e)

    root.after(160, startup)
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description="YouTube to audio / video / clips converter")
    p.add_argument("url", nargs="*", help="video URL(s) (omit to open the window)")
    p.add_argument("--format", choices=C.FORMAT_ORDER, default="mp3", help="output format")
    p.add_argument("--quality", help="audio bitrate in kbps (e.g. 192), or max video height (e.g. 1080, best)")
    p.add_argument("--out", default=str(C.DEFAULT_DIR), help="output folder")
    p.add_argument("--playlist", action="store_true", help="download the whole playlist")
    p.add_argument("--no-embed", action="store_true", help="do not embed cover art and tags")
    p.add_argument("--normalize", action="store_true", help="normalize volume (even loudness)")
    p.add_argument("--fade-in", type=float, default=0.0, help="fade in seconds")
    p.add_argument("--fade-out", type=float, default=0.0, help="fade out seconds")
    p.add_argument("--speed", type=float, default=1.0, help="playback speed (0.5 - 2.0)")
    p.add_argument("--fit-mb", type=float, default=0.0, help="compress the result under this many MB")
    p.add_argument("--cut", help="open the window with the cut tool for a local file")
    p.add_argument("--cut-url", help="open the window with the parts editor for a link")
    p.add_argument("--check", help="open the window with this link already checked")
    p.add_argument("--settings", action="store_true", help="open the window with Settings shown")
    args = p.parse_args()
    if args.url:
        run_cli(args)
    else:
        run_gui(args.cut, args.cut_url, args.check, args.settings)


if __name__ == "__main__":
    main()
