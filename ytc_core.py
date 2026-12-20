#!/usr/bin/env python3
"""Backend for YT Converter. No GUI code lives here."""
import html
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled
except ImportError:  # pragma: no cover
    sys.exit("yt-dlp is not installed. Run:  pip install -U yt-dlp static-ffmpeg pillow")

APP_NAME = "YT Converter"
APP_VERSION = "2.0"

MB = 1024 * 1024
DEFAULT_DIR = Path.home() / "Downloads"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
JS_RUNTIMES = {"deno": {}, "node": {}, "bun": {}}

# ------------------------------------------------------------------ formats --
FORMATS = {
    "mp3":  {"kind": "audio", "ext": "mp3",  "lossy": True,  "cover": True,  "sub": "audio"},
    "m4a":  {"kind": "audio", "ext": "m4a",  "lossy": True,  "cover": True,  "sub": "audio"},
    "flac": {"kind": "audio", "ext": "flac", "lossy": False, "cover": True,  "sub": "lossless"},
    "ogg":  {"kind": "audio", "ext": "ogg",  "lossy": True,  "cover": False, "sub": "audio"},
    "wav":  {"kind": "audio", "ext": "wav",  "lossy": False, "cover": False, "sub": "lossless"},
    "mp4":  {"kind": "video", "ext": "mp4",  "lossy": True,  "cover": True,  "sub": "video"},
    "webm": {"kind": "video", "ext": "webm", "lossy": True,  "cover": False, "sub": "video"},
    "gif":  {"kind": "gif",   "ext": "gif",  "lossy": False, "cover": False, "sub": "short clip"},
}
FORMAT_ORDER = ["mp3", "m4a", "flac", "ogg", "wav", "mp4", "webm", "gif"]
AUDIO_BITRATES = ["64", "96", "128", "160", "192", "256", "320"]
VIDEO_HEIGHTS = ["360", "480", "720", "1080", "1440", "2160", "best"]
DEFAULT_QUALITY = {"mp3": "192", "m4a": "192", "ogg": "192", "mp4": "1080", "webm": "1080"}
SPEED_STEPS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
SPEED_LABELS = ["0.5x", "0.75x", "1x", "1.25x", "1.5x", "2x"]
GIF_MAX_LEN = 10.0
GIF_FPS = 12
GIF_WIDTH = 480

SIZE_PRESETS = {
    "none": 0,
    "discord": 10 * MB,
    "discord25": 25 * MB,
    "discord50": 50 * MB,
    "email": 8 * MB,
}
SIZE_LABELS = {
    "none": "Off",
    "discord": "Discord 10 MB",
    "discord25": "Discord 25 MB",
    "discord50": "Discord 50 MB",
    "email": "Email 8 MB",
}
SIZE_ORDER = ["none", "discord", "discord25", "email"]

PRESETS = {
    "Original": {"reset": True},
    "Phone ringtone": {"fmt": "mp3", "quality": "96",
                       "extras": {"normalize": True, "fade_in": 0.2, "fade_out": 0.8, "speed": 1.0}},
    "Podcast": {"fmt": "mp3", "quality": "128",
                "extras": {"normalize": True, "fade_in": 0.0, "fade_out": 0.0, "speed": 1.0}},
    "Audiobook": {"fmt": "m4a", "quality": "64",
                  "extras": {"normalize": True, "fade_in": 0.0, "fade_out": 0.0, "speed": 1.0}},
    "Lossless": {"fmt": "flac", "reset_extras": True},
}
PRESET_ORDER = ["Original", "Phone ringtone", "Podcast", "Audiobook", "Lossless"]

MEDIA_EXTS = {".mp3", ".mp4", ".m4a", ".webm", ".mkv", ".mov", ".flac", ".ogg", ".wav",
              ".opus", ".aac", ".ts"}
AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac")
IMAGE_EXTS = {".png", ".webp", ".jpg", ".jpeg", ".gif"}


# -------------------------------------------------------------- state files --
def _base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _state_dir():
    base = _base_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        probe = base / ".ytc_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return base
    except Exception:
        d = Path(os.environ.get("APPDATA") or str(Path.home())) / "YT Converter"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return d


STATE_DIR = _state_dir()
SETTINGS_FILE = STATE_DIR / "settings.json"
HISTORY_FILE = STATE_DIR / "history.json"


def default_settings():
    return {
        "theme": None,
        "look": {"surface": "midnight", "grad_dir": "diag",
                 "flat_buttons": False, "top_bar": True},
        "format": "mp3",
        "quality": dict(DEFAULT_QUALITY),
        "embed": True,
        "playlist": False,
        "normalize": False,
        "fade_in": 0.0,
        "fade_out": 0.0,
        "speed": 1.0,
        "subs_save": False,
        "subs_burn": False,
        "subs_lang": "en",
        "subs_format": "srt",
        "size_limit": "none",
        "auto_discord": False,
        "discord_limit": "discord",
        "outdir": str(DEFAULT_DIR),
        "history_max": 25,
    }


def load_settings():
    data = default_settings()
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    for k in data:
        if k in ("quality", "theme"):
            continue
        if k in raw:
            data[k] = raw[k]
    # Saved custom colours (theme) must survive a restart.
    th = raw.get("theme")
    data["theme"] = None
    if isinstance(th, dict):
        clean = {}
        for k in ("primary", "primary_sub", "secondary", "secondary_sub"):
            v = th.get(k)
            if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v.strip()):
                clean[k] = v.strip().lower()
        if len(clean) == 4:
            data["theme"] = clean
    # Old single-quality keys become the new per-format quality dict.
    q = {}
    if isinstance(raw.get("quality"), dict):
        q.update(raw["quality"])
    if raw.get("mp3_quality"):
        q.setdefault("mp3", raw["mp3_quality"])
    if raw.get("mp4_quality"):
        q.setdefault("mp4", raw["mp4_quality"])
    quality = dict(DEFAULT_QUALITY)
    for k, v in q.items():
        if k in quality and v:
            quality[k] = str(v)
    data["quality"] = quality
    if data.get("format") not in FORMATS:
        data["format"] = "mp3"
    if data.get("size_limit") not in SIZE_PRESETS:
        data["size_limit"] = "none"
    if data.get("discord_limit") not in ("discord", "discord25", "discord50"):
        data["discord_limit"] = "discord"
    if data.get("subs_format") not in ("srt", "vtt"):
        data["subs_format"] = "srt"
    try:
        data["history_max"] = max(1, min(200, int(data.get("history_max") or 25)))
    except Exception:
        data["history_max"] = 25
    try:
        data["speed"] = float(data.get("speed") or 1.0)
    except Exception:
        data["speed"] = 1.0
    for k in ("fade_in", "fade_out"):
        try:
            data[k] = max(0.0, min(30.0, float(data.get(k) or 0.0)))
        except Exception:
            data[k] = 0.0
    look = data.get("look") if isinstance(data.get("look"), dict) else {}
    lk = {"surface": "midnight", "grad_dir": "diag", "flat_buttons": False, "top_bar": True}
    if look.get("surface") in ("midnight", "amoled", "slate", "plum", "forest"):
        lk["surface"] = look["surface"]
    if look.get("grad_dir") in ("diag", "h", "v"):
        lk["grad_dir"] = look["grad_dir"]
    lk["flat_buttons"] = bool(look.get("flat_buttons", False))
    lk["top_bar"] = bool(look.get("top_bar", True))
    data["look"] = lk
    return data


def save_settings(data):
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


def effective_size_limit(settings):
    if settings.get("auto_discord"):
        return SIZE_PRESETS.get(settings.get("discord_limit") or "discord", SIZE_PRESETS["discord"])
    return SIZE_PRESETS.get(settings.get("size_limit") or "none", 0)


# ------------------------------------------------------------------- history --
def load_history():
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return [h for h in data if isinstance(h, dict)] if isinstance(data, list) else []
    except Exception:
        return []


def save_history(items):
    try:
        HISTORY_FILE.write_text(json.dumps(items, indent=1), encoding="utf-8")
    except Exception:
        pass


def add_history(entry, limit=25):
    items = load_history()
    sig = (entry.get("url"), entry.get("fmt"), entry.get("quality"),
           json.dumps(entry.get("parts")))
    items = [h for h in items
             if (h.get("url"), h.get("fmt"), h.get("quality"),
                 json.dumps(h.get("parts"))) != sig]
    items.insert(0, entry)
    items = items[:max(1, int(limit))]
    save_history(items)
    return items


def clear_history():
    save_history([])


# ------------------------------------------------------------------ ffmpeg ----
def _add_to_path(folder):
    folder = str(Path(folder).resolve())
    cur = os.environ.get("PATH", "")
    parts = [p.lower().strip('"') for p in cur.split(os.pathsep)]
    if folder.lower() not in parts:
        os.environ["PATH"] = folder + os.pathsep + cur


def find_ffmpeg():
    found = None
    env = os.environ.get("FFMPEG_PATH")
    if env and Path(env).exists():
        found = env
    if not found:
        for base in (Path(__file__).resolve().parent, Path(sys.executable).resolve().parent,
                     Path.cwd()):
            for name in ("ffmpeg.exe", "ffmpeg"):
                local = base / name
                if local.is_file():
                    found = str(local)
                    break
            if found:
                break
    if not found:
        for name in ("ffmpeg", "ffmpeg.exe"):
            hit = shutil.which(name)
            if hit:
                found = hit
                break
    if not found:
        try:
            from static_ffmpeg.run import get_or_fetch_platform_executables_else_raise
            ffmpeg_path, _ = get_or_fetch_platform_executables_else_raise()
            if ffmpeg_path and Path(ffmpeg_path).is_file():
                found = ffmpeg_path
        except Exception:
            pass
    if not found:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).is_file():
                found = exe
        except Exception:
            pass
    if found:
        _add_to_path(Path(found).resolve().parent)
    return found


def find_ffprobe(ffmpeg):
    if not ffmpeg:
        return None
    folder = Path(ffmpeg).resolve().parent
    for name in ("ffprobe.exe", "ffprobe"):
        p = folder / name
        if p.is_file():
            return str(p)
    for name in ("ffprobe.exe", "ffprobe"):
        hit = shutil.which(name)
        if hit:
            return hit
    return None


def probe_media(path, ffprobe):
    out = {"duration": 0.0, "audio": False, "video": False, "width": 0, "height": 0,
           "sample_rate": 0}
    if not ffprobe:
        return out
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height,sample_rate:stream_disposition=attached_pic",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        d = json.loads(r.stdout or "{}")
        try:
            out["duration"] = max(0.0, float((d.get("format") or {}).get("duration") or 0))
        except Exception:
            pass
        for s in d.get("streams") or []:
            ct = s.get("codec_type")
            if ct == "audio":
                out["audio"] = True
                if not out["sample_rate"]:
                    try:
                        out["sample_rate"] = int(s.get("sample_rate") or 0)
                    except Exception:
                        pass
            elif ct == "video":
                disp = s.get("disposition") or {}
                if disp.get("attached_pic"):
                    continue
                out["video"] = True
                if not out["width"]:
                    out["width"] = int(s.get("width") or 0)
                    out["height"] = int(s.get("height") or 0)
    except Exception:
        pass
    return out


def probe_duration(path, ffprobe):
    return probe_media(path, ffprobe)["duration"]


def run_ffmpeg(args, cwd=None, timeout=None):
    """Run ffmpeg quietly. Returns (returncode, stderr text)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=NO_WINDOW, cwd=cwd,
                           timeout=timeout)
        return r.returncode, (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def _run_ffmpeg_progress(args, duration, progress_cb=None, cancel_check=None, cwd=None):
    """Run ffmpeg and report progress from its -progress output."""
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW, cwd=cwd)
    err_chunks = []

    def read_err():
        try:
            err_chunks.append(proc.stderr.read())
        except Exception:
            pass

    th = threading.Thread(target=read_err, daemon=True)
    th.start()
    try:
        for line in proc.stdout:
            if cancel_check and cancel_check():
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass
                raise DownloadCancelled("cancelled")
            line = line.strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                try:
                    val = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                if val > 0 and duration > 0 and progress_cb:
                    progress_cb(min(1.0, (val / 1000000.0) / duration))
    finally:
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        th.join(timeout=2)
    if proc.returncode != 0:
        lines = "".join(err_chunks).strip().splitlines()
        msg = lines[-1] if lines else "ffmpeg failed"
        raise RuntimeError(msg)


# ------------------------------------------------------------- small helpers --
def fmt_clock(sec):
    sec = max(0, int(round(float(sec))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_precise(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:04.1f}" if h else f"{m}:{s:04.1f}"


def human_speed(bps):
    if not bps:
        return ""
    bps = float(bps)
    for unit in ("B", "KB", "MB", "GB"):
        if bps < 1024 or unit == "GB":
            return f"{bps:.1f} {unit}/s"
        bps /= 1024
    return ""


def human_time(sec):
    if sec is None:
        return ""
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s"
    return f"{sec // 3600}h {(sec % 3600) // 60:02d}m"


def fmt_size(n):
    try:
        n = float(n)
    except Exception:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def time_ago(ts):
    try:
        d = time.time() - float(ts)
    except Exception:
        return ""
    if d < 60:
        return "now"
    if d < 3600:
        return f"{int(d // 60)}m ago"
    if d < 86400:
        return f"{int(d // 3600)}h ago"
    return f"{int(d // 86400)}d ago"


def safe_name(name):
    try:
        from yt_dlp.utils import sanitize_filename
        s = sanitize_filename(name or "video", restricted=False)
    except Exception:
        s = re.sub(r'[\\/:*?"<>|]+', "_", name or "video")
    s = s.strip().rstrip(". ")
    return (s[:120] or "video")


def unique_path(path):
    """Same path if free, else name (2).ext, name (3).ext ..."""
    path = Path(path)
    if not path.exists():
        return path
    for i in range(2, 500):
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
    return path


def _pil_image_module():
    try:
        from PIL import Image
        return Image
    except Exception:
        return None


# ------------------------------------------------------------------- info ----
def fetch_info(url):
    """Extract info for one video (playlist links give the first entry)."""
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "playlist_items": "1", "skip_download": True,
            "js_runtimes": dict(JS_RUNTIMES)}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    entries = info.get("entries")
    if entries:
        entries = [e for e in entries if e]
        if entries:
            first = entries[0]
            if first.get("formats") or first.get("title"):
                info = first
            elif first.get("id"):
                info = fetch_info(first.get("webpage_url") or first["id"])
    return info


fetch_formats = fetch_info


def summarize_info(info):
    fmts = info.get("formats") or []
    vids = [f for f in fmts if f.get("vcodec") not in (None, "none") and f.get("height")]
    auds = [f for f in fmts if f.get("acodec") not in (None, "none") and f.get("abr")]
    best_v = max(vids, key=lambda f: (f.get("height") or 0, f.get("fps") or 0,
                                      f.get("tbr") or 0), default=None) or {}
    best_a = max(auds, key=lambda f: (f.get("abr") or 0), default=None) or {}
    has_subs = bool(info.get("subtitles") or info.get("automatic_captions"))
    return {
        "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "id": info.get("id") or "",
        "duration": info.get("duration") or 0,
        "width": best_v.get("width") or 0,
        "height": best_v.get("height") or 0,
        "fps": best_v.get("fps") or 0,
        "abr": best_a.get("abr") or 0,
        "is_live": bool(info.get("is_live")),
        "has_subs": has_subs,
    }


def pick_formats(info, fmt, quality):
    """Choose the source video/audio format for a partial download."""
    def usable(f):
        return (not (f.get("format_id") or "").endswith("-drc")
                and "DRC" not in (f.get("format_note") or ""))

    fmts = [f for f in (info.get("formats") or []) if f.get("url") and usable(f)]
    vids = [f for f in fmts if f.get("vcodec") not in (None, "none") and f.get("height")]
    auds = [f for f in fmts if f.get("acodec") not in (None, "none")]

    def aud_key(f):
        return (1 if (f.get("acodec") or "").startswith("mp4a") else 0,
                f.get("abr") or 0, f.get("tbr") or 0)

    best_aud = max(auds, key=aud_key) if auds else None
    kind = FORMATS.get(fmt, {}).get("kind", "video")
    if kind == "audio":
        return None, best_aud
    if not quality or quality == "best":
        cand = vids
    else:
        try:
            h = int(quality)
        except Exception:
            h = 0
        cand = [f for f in vids if (f.get("height") or 0) <= h] or vids

    def vid_key(f):
        return (f.get("height") or 0, f.get("fps") or 0,
                1 if (f.get("vcodec") or "").startswith("avc1") else 0,
                1 if f.get("acodec") in (None, "none") else 0,
                f.get("tbr") or 0)

    best_vid = max(cand, key=vid_key) if cand else None
    if best_vid and best_vid.get("acodec") not in (None, "none"):
        return best_vid, None
    return best_vid, best_aud


def source_quality(spec):
    """Quality cap for the source download (keeps downloads small)."""
    fmt = spec["fmt"]
    kind = FORMATS[fmt]["kind"]
    q = spec.get("quality")
    if kind not in ("video", "gif"):
        return "best"
    cap = None
    if q and q != "best":
        try:
            cap = int(q)
        except Exception:
            cap = None
    limit = spec.get("size_limit") or 0
    if limit and kind == "video":
        max_h = 1080 if limit >= 20 * MB else 720
        cap = min(cap or max_h, max_h)
    return str(cap) if cap else "best"


# ------------------------------------------------------------ thumbnails -----
def thumbnail_candidates(info):
    cands = []

    def add(u):
        if u and u not in cands:
            cands.append(u)

    thumbs = sorted(info.get("thumbnails") or [],
                    key=lambda t: (t.get("width") or 0) * (t.get("height") or 0),
                    reverse=True)
    for t in thumbs:
        add(t.get("url"))
    vid = info.get("id") or ""
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid or ""):
        for name in ("maxresdefault", "sddefault", "hqdefault"):
            add(f"https://i.ytimg.com/vi/{vid}/{name}.jpg")
    add(info.get("thumbnail"))
    return cands


def fetch_thumbnail(info):
    """Best thumbnail as (PIL RGB image or None, raw bytes or None, url)."""
    Image = _pil_image_module()
    fallback = (None, None, None)
    for u in thumbnail_candidates(info)[:8]:
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read()
            if not data:
                continue
            if Image is None:
                return None, data, u
            img = Image.open(io.BytesIO(data))
            img.load()
            if img.width < 200 and img.height < 200:
                if fallback[1] is None:
                    fallback = (img.convert("RGB"), data, u)
                continue  # 120x90 placeholder for a missing maxres image
            return img.convert("RGB"), data, u
        except Exception:
            continue
    return fallback


def prepare_cover(info, folder):
    """Save the best thumbnail as JPEG 'cover.jpg' in folder. Returns path or None."""
    Image = _pil_image_module()
    img, data, _ = fetch_thumbnail(info)
    if data is None or Image is None:
        return None
    path = os.path.join(folder, "cover.jpg")
    try:
        im = img if img is not None else Image.open(io.BytesIO(data))
        im.load()
        if im.mode != "RGB":
            im = im.convert("RGB")
        if im.width > 1280:
            im = im.resize((1280, max(1, int(im.height * 1280 / im.width))), Image.LANCZOS)
        im.save(path, "JPEG", quality=90)
        return path
    except Exception:
        return None


def save_max_thumbnail(info, outdir, stem):
    """Save the highest quality thumbnail as JPEG. Returns the new path."""
    Image = _pil_image_module()
    img, data, _ = fetch_thumbnail(info)
    if data is None:
        raise RuntimeError("No thumbnail was found for this video.")
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    dst = unique_path(outdir / f"{stem}_thumbnail.jpg")
    try:
        if Image is not None:
            im = img if img is not None else Image.open(io.BytesIO(data))
            im.load()
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.save(dst, "JPEG", quality=95)
        else:
            dst.write_bytes(data)
    except Exception as e:
        raise RuntimeError(f"Could not save the thumbnail: {e}")
    return dst


def copy_image_to_clipboard(img):
    """Copy a PIL image to the Windows clipboard (CF_DIB)."""
    if os.name != "nt" or img is None:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        out = io.BytesIO()
        img.convert("RGB").save(out, "BMP")
        data = out.getvalue()[14:]  # strip the BITMAPFILEHEADER
        k = ctypes.windll.kernel32
        u = ctypes.windll.user32
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        k.GlobalFree.argtypes = [ctypes.c_void_p]
        u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        u.SetClipboardData.restype = ctypes.c_void_p
        if not u.OpenClipboard(None):
            return False
        try:
            u.EmptyClipboard()
            h = k.GlobalAlloc(2, len(data))  # GMEM_MOVEABLE
            if not h:
                return False
            p = k.GlobalLock(h)
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(8, h):  # CF_DIB
                k.GlobalFree(h)
                return False
        finally:
            u.CloseClipboard()
        return True
    except Exception:
        return False


# ------------------------------------------------------------- subtitles -----
_TS_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{1,2})[.,](\d{1,3})")
_TAG_RE = re.compile(r"<[^>]+>")


def _parse_ts(text):
    m = _TS_RE.search(text or "")
    if not m:
        return None
    h = int(m.group(1) or 0)
    mi = int(m.group(2))
    s = int(m.group(3))
    ms = int((m.group(4) or "0").ljust(3, "0")[:3])
    return h * 3600 + mi * 60 + s + ms / 1000.0


def _clean_cue_lines(lines):
    out = []
    for ln in lines:
        t = html.unescape(_TAG_RE.sub("", ln)).replace("\u200b", "").strip()
        if t and (not out or out[-1] != t):
            out.append(t)
    return "\n".join(out)


def parse_cues(text, ext):
    text = (text or "").replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    if ext == "json3":
        try:
            data = json.loads(text)
        except Exception:
            return cues
        for ev in data.get("events") or []:
            segs = ev.get("segs") or []
            t = "".join((s.get("utf8") or "") for s in segs).strip()
            if not t:
                continue
            st = float(ev.get("tStartMs") or 0) / 1000.0
            du = float(ev.get("dDurationMs") or 0) / 1000.0
            if du <= 0.01:
                du = 1.0
            cues.append((st, st + du, " ".join(t.split())))
    else:
        for block in re.split(r"\n\s*\n", text):
            lines = block.split("\n")
            idx = None
            for i, l in enumerate(lines):
                if "-->" in l:
                    idx = i
                    break
            if idx is None:
                continue
            a, _, rest = lines[idx].partition("-->")
            st = _parse_ts(a)
            en = _parse_ts(rest)
            if st is None or en is None:
                continue
            body = _clean_cue_lines(lines[idx + 1:])
            if not body:
                continue
            if en <= st:
                en = st + 0.8
            cues.append((st, en, body))
    cues.sort(key=lambda c: c[0])
    return cues


def _fmt_ts(sec, sep=","):
    ms = int(round(max(0.0, sec) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def cues_to_text(cues, fmt="srt"):
    if fmt == "vtt":
        parts = ["WEBVTT", ""]
        for s, e, t in cues:
            parts += [f"{_fmt_ts(s, '.')} --> {_fmt_ts(e, '.')}", t, ""]
        return "\n".join(parts)
    parts = []
    for i, (s, e, t) in enumerate(cues, 1):
        parts += [str(i), f"{_fmt_ts(s)} --> {_fmt_ts(e)}", t, ""]
    return "\n".join(parts)


def clip_cues(cues, start=None, end=None):
    """Cut cues to [start, end] and shift them to zero."""
    if start is None and end is None:
        return list(cues)
    start = float(start or 0.0)
    end = float(end) if end is not None else 1e12
    out = []
    for s, e, t in cues:
        ns, ne = max(s, start), min(e, end)
        if ne - ns >= 0.05 and t.strip():
            out.append((ns - start, ne - start, t))
    return out


def _sub_lang_order(info, lang):
    lang = (lang or "en").strip().lower() or "en"
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    base = lang.split("-")[0]
    order = []
    for want in (lang, base, "en"):
        for is_auto, table in ((False, manual), (True, auto)):
            low = {k.lower(): k for k in table}
            keys = []
            if want in low:
                keys.append(low[want])
            wbase = want.split("-")[0]
            keys += [orig for k, orig in low.items()
                     if k.split("-")[0] == wbase and orig not in keys]
            for k in keys:
                item = (is_auto, k)
                if item not in order:
                    order.append(item)
    return order


def fetch_subtitle_cues(info, lang="en"):
    """Return (lang_key, cues, is_auto) or raise RuntimeError."""
    order = _sub_lang_order(info, lang)
    if not order:
        raise RuntimeError("This video has no subtitles.")
    last = None
    for is_auto, key in order[:8]:
        table = (info.get("automatic_captions") if is_auto else info.get("subtitles")) or {}
        formats = table.get(key) or []
        by_ext = {}
        for f in formats:
            e = (f.get("ext") or "").lower()
            if e in ("srt", "vtt", "json3") and f.get("url") and e not in by_ext:
                by_ext[e] = f
        for e in ("srt", "vtt", "json3"):
            if e not in by_ext:
                continue
            try:
                req = urllib.request.Request(by_ext[e]["url"],
                                             headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read().decode("utf-8", "replace")
                cues = parse_cues(raw, e)
                if cues:
                    return key, cues, is_auto
            except Exception as ex:
                last = ex
                continue
    raise RuntimeError(f"Could not load subtitles ({last})" if last
                       else "This video has no subtitles in that language.")


# --------------------------------------------------------- partial download ---
def _is_retryable(err):
    text = str(err).lower()
    return any(k in text for k in ("403", "forbidden", "server returned", "timed out",
                                   "connection", "ffmpeg failed", "wrong length",
                                   "no such file", "temporarily", "reset by peer"))


def download_part_media(url, start, end, info, src_quality, ffmpeg, tmpdir,
                        progress_cb=None, cancel_check=None, fmt="mp4"):
    """Download ONLY [start, end] of a URL into tmpdir. Returns (path, duration).
    The whole video is never downloaded."""
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found.")
    ffprobe = find_ffprobe(ffmpeg)
    s = max(0.0, float(start))
    e = float(end)
    dur = e - s
    if dur < 0.2:
        raise RuntimeError("Part is too short.")
    last_err = None
    for attempt in range(3):
        if cancel_check and cancel_check():
            raise DownloadCancelled("cancelled")
        try:
            vfmt, afmt = pick_formats(info, fmt or "mp4", src_quality or "best")
            if not vfmt and not afmt:
                raise RuntimeError("No downloadable video or audio stream was found.")
            url_list = [f["url"] for f in (vfmt, afmt) if f]
            ua = next(((f.get("http_headers") or {}).get("User-Agent") for f in (vfmt, afmt)
                       if f and (f.get("http_headers") or {}).get("User-Agent")),
                      "Mozilla/5.0")
            sub = tempfile.mkdtemp(prefix="p", dir=tmpdir)
            raw = os.path.join(sub, "raw.mp4")
            args = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-progress", "pipe:1", "-nostats", "-user_agent", ua]
            ss_t = ["-ss", f"{s:.3f}", "-t", f"{dur:.3f}"]
            if vfmt is None:
                # Audio-only part. Copy the AAC track when possible; else decode
                # to FLAC (lossless and always an exact length).
                raw = os.path.join(sub, "raw.m4a")
                aac = (afmt.get("acodec") or "").startswith("mp4a")
                if not aac:
                    raw = os.path.join(sub, "raw.flac")
                args += ss_t + ["-i", afmt["url"], "-vn", "-sn", "-dn",
                                "-map_metadata", "-1", "-c:a", "copy" if aac else "flac", raw]
                exp_out = dur
            else:
                args += ss_t + ["-i", vfmt["url"]]
                if afmt is not None:
                    args += ss_t + ["-i", afmt["url"], "-map", "0:v:0", "-map", "1:a:0?"]
                else:
                    args += ["-map", "0:v:0"]
                args += ["-sn", "-dn", "-map_metadata", "-1",
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                         "-pix_fmt", "yuv420p"]
                if afmt is not None:
                    args += ["-c:a", "aac", "-b:a", "192k"]
                args += ["-movflags", "+faststart", raw]
                exp_out = dur
            _run_ffmpeg_progress(args, exp_out, progress_cb, cancel_check)
            if not os.path.exists(raw):
                raise RuntimeError("ffmpeg failed: no output")
            got = probe_duration(raw, ffprobe)
            if got <= 0:
                raise RuntimeError("ffmpeg failed: empty output")
            tol = max(1.0, dur * 0.08)
            if abs(got - dur) > tol:
                raise RuntimeError(f"ffmpeg failed: wrong length ({got:.1f}s vs {dur:.1f}s)")
            return raw, got
        except DownloadCancelled:
            raise
        except Exception as ex:
            last_err = ex
            if attempt < 2 and _is_retryable(ex):
                try:
                    info = fetch_info(url)
                except Exception:
                    pass
                time.sleep(1.0 * (attempt + 1))
                continue
            raise
    raise last_err or RuntimeError("Download failed.")


# ------------------------------------------------------------ whole source ---
def download_source(url, fmt, src_quality, tmpdir, ffmpeg, playlist=False,
                    hook=None, logger=None, cancel_check=None):
    """Download the full source media for one URL into tmpdir (yt-dlp).
    Returns the list of downloaded media files."""
    kind = FORMATS[fmt]["kind"]
    opts = {
        "outtmpl": str(Path(tmpdir) / "%(title)s [%(id)s].%(ext)s"),
        "noplaylist": not playlist,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "concurrent_fragment_downloads": 4,
        "overwrites": True,
        "merge_output_format": "mkv",
        "js_runtimes": dict(JS_RUNTIMES),
        "progress_hooks": [hook] if hook else [],
    }
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if logger:
        opts["logger"] = logger
    if kind == "audio":
        opts["format"] = "bestaudio/best"
    else:
        if src_quality and src_quality != "best":
            try:
                h = int(src_quality)
                opts["format"] = (f"bestvideo[height<=?{h}]+bestaudio/"
                                  f"best[height<=?{h}]/best")
            except Exception:
                opts["format"] = "bestvideo+bestaudio/best"
        else:
            opts["format"] = "bestvideo+bestaudio/best"
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    found = []
    for p in Path(tmpdir).iterdir():
        if p.is_file() and p.suffix.lower() in MEDIA_EXTS and p.stat().st_size > 0:
            found.append(p)
    found.sort(key=lambda p: p.stat().st_mtime)
    return found


def read_sidecar_info(media_path):
    """Info json + thumbnail that yt-dlp may have written next to a media file."""
    media_path = Path(media_path)
    info = {}
    info_path = media_path.with_name(media_path.stem + ".info.json")
    if info_path.is_file():
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
        except Exception:
            info = {}
    return info if isinstance(info, dict) else {}


# ------------------------------------------------------------ render pipeline --
def _atempo_chain(speed):
    out = []
    s = max(0.25, min(4.0, float(speed)))
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 0.001:
        out.append(f"atempo={s:.4f}")
    return out


def _fit_height(v_kbps, cap=None):
    if v_kbps >= 2500:
        h = 1080
    elif v_kbps >= 1100:
        h = 720
    elif v_kbps >= 520:
        h = 480
    elif v_kbps >= 220:
        h = 360
    else:
        h = 240
    if cap:
        h = min(h, int(cap))
    return h


def _audio_codec_args(fmt, kbps):
    kbps = max(16, int(kbps or 192))
    if fmt == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", f"{kbps}k"]
    if fmt == "m4a":
        return ["-c:a", "aac", "-b:a", f"{kbps}k", "-movflags", "+faststart"]
    if fmt == "ogg":
        return ["-c:a", "libvorbis", "-b:a", f"{kbps}k"]
    if fmt == "flac":
        return ["-c:a", "flac", "-compression_level", "5"]
    if fmt == "wav":
        return ["-c:a", "pcm_s16le"]
    return ["-c:a", "aac", "-b:a", f"{kbps}k"]


def _video_codec_args(fmt, v_kbps=None, a_kbps=192, cap=None):
    if fmt == "mp4":
        if v_kbps:
            v = ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{int(v_kbps)}k",
                 "-maxrate", f"{int(v_kbps)}k", "-bufsize", f"{int(v_kbps) * 2}k",
                 "-pix_fmt", "yuv420p"]
        else:
            crf = 24 if (cap and cap <= 480) else 20
            v = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                 "-pix_fmt", "yuv420p"]
        return v + ["-c:a", "aac", "-b:a", f"{int(a_kbps)}k", "-movflags", "+faststart"]
    # webm (VP9 + Opus)
    if v_kbps:
        v = ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "5", "-row-mt", "1",
             "-b:v", f"{int(v_kbps)}k", "-maxrate", f"{int(v_kbps)}k",
             "-bufsize", f"{int(v_kbps) * 2}k", "-pix_fmt", "yuv420p"]
    else:
        v = ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", "5", "-row-mt", "1",
             "-crf", "34", "-b:v", "0", "-pix_fmt", "yuv420p"]
    return v + ["-c:a", "libopus", "-b:a", f"{int(a_kbps)}k"]


def render_output(src, dst, fmt, quality=None, extras=None, cover=None, meta=None,
                  subs_file=None, burn=False, size_limit=None, gif_opts=None,
                  embed=False, start=0.0, clip_dur=None, progress_cb=None,
                  cancel_check=None, log=None):
    """Convert one local source file into the final output file.

    Applies audio extras (normalize, fade in/out, speed), subtitles (burn-in),
    size-limit compression, GIF conversion and cover/tag embedding.
    Returns Path(dst)."""
    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe(ffmpeg)
    if not ffmpeg:
        raise RuntimeError("ffmpeg was not found.")
    log = log or (lambda m: None)
    src_abs = str(Path(src).resolve())
    dst = Path(dst).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    spec = FORMATS[fmt]
    kind = spec["kind"]
    ext = spec["ext"]
    extras = extras or {}
    speed = max(0.25, min(4.0, float(extras.get("speed") or 1.0)))
    norm = bool(extras.get("normalize"))
    fi = max(0.0, min(30.0, float(extras.get("fade_in") or 0.0)))
    fo = max(0.0, min(30.0, float(extras.get("fade_out") or 0.0)))
    gif_opts = gif_opts or {}
    glen = max(1.0, float(gif_opts.get("max_len") or GIF_MAX_LEN))
    gfps = int(gif_opts.get("fps") or GIF_FPS)
    gw = int(gif_opts.get("width") or GIF_WIDTH)

    media = probe_media(src_abs, ffprobe)
    src_dur = float(clip_dur) if clip_dur is not None else media["duration"]
    has_audio = media["audio"]
    has_video = media["video"]
    if kind == "video" and not has_video:
        raise RuntimeError("This file has no video stream.")
    if kind in ("audio", "video") and not has_audio and not has_video:
        raise RuntimeError("This file has no playable streams.")
    out_dur = src_dur / speed if src_dur > 0 else 0.0
    if kind == "gif" and out_dur > glen:
        out_dur = glen

    tmpdir = tempfile.mkdtemp(prefix="ytc_render_")
    try:
        tmp_media = os.path.join(tmpdir, "media." + ext)
        user_cap = None
        if kind == "video" and quality and quality != "best":
            try:
                user_cap = int(quality)
            except Exception:
                user_cap = None
        # ---- encode plan
        plan = {}
        if kind == "audio":
            lossy = spec["lossy"]
            base = int(quality) if quality else 192
            if lossy and size_limit and out_dur > 0:
                fit = int(size_limit * 8 * 0.94 / out_dur / 1000.0)
                if fit < base:
                    base = max(32, fit)
            elif not lossy and size_limit:
                log("Size limit is skipped for lossless formats.")
            plan = {"a_kbps": base} if lossy else {}
        elif kind == "video":
            plan = {"height": user_cap, "a_kbps": 192, "v_kbps": None}
            if size_limit and out_dur > 0:
                budget = size_limit * 8 * 0.93 / out_dur / 1000.0
                if budget < 35:
                    log("This video is too long to fit under the size limit. It gets as small as possible.")
                ak = 128 if budget > 320 else (96 if budget > 170 else 64)
                vk = int(max(32, budget - ak))
                plan["a_kbps"] = ak
                plan["v_kbps"] = vk
                plan["height"] = _fit_height(vk, user_cap)
        elif kind == "gif" and size_limit:
            log("Size limit does not apply to GIF.")
        if kind == "video" and burn and not (subs_file and os.path.isfile(subs_file)):
            burn = False

        def meta_args():
            out = []
            for k, v in (meta or {}).items():
                if v:
                    out += ["-metadata", f"{k}={v}"]
            return out

        def build_af():
            ch = []
            ch += _atempo_chain(speed)
            if norm:
                ch.append("loudnorm=I=-16:TP=-1.5:LRA=11")
                sr = int(media.get("sample_rate") or 0)
                if sr >= 8000:
                    ch.append(f"aresample={sr}")
            if fi > 0:
                ch.append(f"afade=t=in:st=0:d={fi:.3f}")
            if fo > 0 and out_dur > 0.25:
                d = min(fo, out_dur / 2.0)
                st = max(0.0, out_dur - d)
                ch.append(f"afade=t=out:st={st:.3f}:d={d:.3f}")
            return ",".join(ch)

        def build_cmd(p):
            cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                   "-progress", "pipe:1", "-nostats"]
            if start and start > 0:
                cmd += ["-ss", f"{float(start):.3f}"]
                if clip_dur is not None:
                    cmd += ["-t", f"{float(clip_dur):.3f}"]
            cmd += ["-i", src_abs]
            if kind == "audio":
                if not has_audio:
                    raise RuntimeError("This file has no audio stream.")
                af = build_af()
                if af:
                    cmd += ["-af", af]
                cmd += ["-vn", "-sn", "-dn", "-map_metadata", "-1"]
                cmd += _audio_codec_args(fmt, p.get("a_kbps", 192))
                cmd += meta_args() + [tmp_media]
            elif kind == "video":
                vf = []
                if abs(speed - 1.0) > 0.001:
                    vf.append(f"setpts=PTS/{speed:.5f}")
                cap = p.get("height")
                if cap:
                    vf.append(f"scale=w=-2:h='min(ih,{int(cap)})'")
                if burn and subs_file:
                    vf.append("subtitles=ytc_subs.srt:force_style='Outline=1,Shadow=0,MarginV=18'")
                if vf:
                    cmd += ["-vf", ",".join(vf)]
                cmd += ["-map", "0:v:0"]
                if has_audio:
                    cmd += ["-map", "0:a:0?"]
                    af = build_af()
                    if af:
                        cmd += ["-af", af]
                else:
                    cmd += ["-an"]
                cmd += ["-sn", "-dn", "-map_metadata", "-1"]
                cmd += _video_codec_args(fmt, p.get("v_kbps"), p.get("a_kbps", 192), cap)
                cmd += meta_args() + [tmp_media]
            else:  # gif
                vf = []
                if abs(speed - 1.0) > 0.001:
                    vf.append(f"setpts=PTS/{speed:.5f}")
                vf.append(f"fps={gfps}")
                vf.append(f"scale=w='min(iw,{gw})':h=-2:flags=lanczos")
                chain = ",".join(vf)
                filt = (f"{chain},split[s0][s1];[s0]palettegen=max_colors=256:"
                        f"stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=4")
                cmd += ["-an", "-sn", "-dn", "-map", "0:v:0", "-vf", filt]
                cmd += ["-loop", "0", "-t", f"{glen:.3f}", tmp_media]
            return cmd

        # ---- subtitles for burn-in
        run_cwd = None
        if kind == "video" and burn and subs_file:
            shutil.copyfile(subs_file, os.path.join(tmpdir, "ytc_subs.srt"))
            run_cwd = tmpdir

        # ---- encode (with size-fit retries)
        cur = dict(plan)
        attempt = 0
        while True:
            attempt += 1
            cmd = build_cmd(cur)
            exp = out_dur if out_dur > 0 else 0.0
            _run_ffmpeg_progress(cmd, exp, progress_cb, cancel_check, cwd=run_cwd)
            if not os.path.exists(tmp_media):
                raise RuntimeError("ffmpeg failed: no output file")
            size = os.path.getsize(tmp_media)
            if (size_limit and spec["lossy"] and kind in ("audio", "video")
                    and attempt < 3 and size > size_limit * 0.995):
                cur = dict(cur)
                if kind == "audio":
                    cur["a_kbps"] = max(24, int(cur.get("a_kbps", 192) * size_limit / size * 0.9))
                else:
                    nv = max(24, int(cur["v_kbps"] * size_limit / size * 0.9))
                    cur["v_kbps"] = nv
                    cur["height"] = _fit_height(nv, user_cap)
                continue
            break
        if size_limit and spec["lossy"] and kind in ("audio", "video") and size > size_limit * 0.995:
            log(f"Could not fit under {fmt_size(size_limit)}. The file is {fmt_size(size)}.")

        # ---- cover art embed
        final_tmp = tmp_media
        if embed and cover and spec["cover"] and os.path.isfile(cover):
            emb = os.path.join(tmpdir, "embed." + ext)
            eargs = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                     "-i", tmp_media, "-i", cover, "-map", "0", "-map", "1", "-c", "copy"]
            if fmt == "mp3":
                eargs += ["-id3v2_version", "3",
                          "-metadata:s:v", "title=Album cover",
                          "-metadata:s:v", "comment=Cover (front)"] + meta_args() + [emb]
            elif kind == "video":
                eargs += ["-disposition:v:1", "attached_pic"]
                if fmt == "mp4":
                    eargs += ["-movflags", "+faststart"]
                eargs += meta_args() + [emb]
            else:  # m4a, flac
                eargs += ["-disposition:v:0", "attached_pic"]
                if fmt == "m4a":
                    eargs += ["-movflags", "+faststart"]
                eargs += meta_args() + [emb]
            rc, _ = run_ffmpeg(eargs)
            if rc == 0 and os.path.exists(emb):
                final_tmp = emb
            else:
                log("Cover art could not be added. Saved without it.")

        try:
            os.replace(final_tmp, str(dst))
        except Exception:
            try:
                if dst.exists():
                    dst.unlink()
            except OSError:
                pass
            shutil.move(final_tmp, str(dst))
        if progress_cb:
            progress_cb(1.0)
        return dst
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ------------------------------------------------------------ preview frames --
def _fit_image(img, max_w, max_h):
    Image = _pil_image_module()
    w, h = img.size
    s = min(max_w / w, max_h / h)
    size = (max(1, int(w * s)), max(1, int(h * s)))
    return img.resize(size, Image.LANCZOS)


def _crop_to_aspect(img, aspect):
    w, h = img.size
    if w / h > aspect:
        nw = int(h * aspect)
        x = (w - nw) // 2
        return img.crop((x, 0, x + nw, h))
    nh = int(w / aspect)
    y = (h - nh) // 2
    return img.crop((0, y, w, y + nh))


def fetch_storyboard_frames(info, count=28):
    """Evenly spaced preview frames from YouTube storyboard images."""
    Image = _pil_image_module()
    if Image is None:
        return []
    fmts = [f for f in (info.get("formats") or [])
            if f.get("format_note") == "storyboard" and f.get("fragments")]
    if not fmts:
        return []
    fmts.sort(key=lambda f: ((f.get("width") or 0) * (f.get("height") or 0)), reverse=True)
    chosen = next((f for f in fmts if len(f["fragments"]) <= 20), None)
    if chosen is None:
        chosen = min(fmts, key=lambda f: len(f["fragments"]))
    rows = int(chosen.get("rows") or 5)
    cols = int(chosen.get("columns") or 5)
    tw = int(chosen.get("width") or 160)
    th = int(chosen.get("height") or 90)
    frags = chosen["fragments"]
    starts = []
    acc = 0.0
    for fr in frags:
        starts.append(acc)
        acc += float(fr.get("duration") or 0)
    total = acc or float(info.get("duration") or 0)
    if total <= 0:
        return []
    picks = []
    for i in range(count):
        t = total * (i + 0.5) / count
        fi = len(frags) - 1
        for k in range(len(frags)):
            if starts[k] + float(frags[k].get("duration") or 0) > t:
                fi = k
                break
        fdur = float(frags[fi].get("duration") or 0) or total
        tile_dur = fdur / (rows * cols)
        ti = int((t - starts[fi]) / tile_dur) if tile_dur > 0 else 0
        ti = max(0, min(rows * cols - 1, ti))
        picks.append((t, fi, ti))
    out = []
    sheets = {}
    for t, fi, ti in picks:
        try:
            if fi not in sheets:
                req = urllib.request.Request(frags[fi]["url"],
                                             headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    sheets[fi] = Image.open(io.BytesIO(r.read())).convert("RGB")
            sheet = sheets[fi]
            row, col = divmod(ti, cols)
            x0, y0 = col * tw, row * th
            x1 = min(sheet.width, x0 + tw)
            y1 = min(sheet.height, y0 + th)
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            out.append((round(t, 2), sheet.crop((x0, y0, x1, y1))))
        except Exception:
            continue
    return out


def fetch_thumb_frames(info, duration):
    """Fallback for videos without storyboards: a few preview thumbnails."""
    Image = _pil_image_module()
    if Image is None or duration <= 0:
        return []
    out = []
    url = info.get("thumbnail") or ""
    m = re.search(r"/vi(?:ew)?(?:ed)?/([^/?#]+)/", url)
    if m:
        vid = m.group(1)
        for name, frac in (("hq1", 0.25), ("hq2", 0.5), ("hq3", 0.75)):
            try:
                u = f"https://i.ytimg.com/vi/{vid}/{name}.jpg"
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as r:
                    out.append((round(duration * frac, 2),
                                Image.open(io.BytesIO(r.read())).convert("RGB")))
            except Exception:
                continue
    if not out:
        img, data, _u = fetch_thumbnail(info)
        if img is not None:
            out.append((round(duration * 0.5, 2), img))
    return out


def fetch_cut_frames(info, duration):
    """Storyboard frames, or the thumbnail fallback, or one thumbnail."""
    try:
        frames = fetch_storyboard_frames(info, 28)
    except Exception:
        frames = []
    if not frames:
        try:
            frames = fetch_thumb_frames(info, duration)
        except Exception:
            frames = []
    return frames


def extract_frames_file(path, ffmpeg, count=24):
    """Return (frames, duration) for a local media file using ffmpeg."""
    Image = _pil_image_module()
    ffprobe = find_ffprobe(ffmpeg)
    dur = probe_duration(path, ffprobe)
    out = []
    if Image is None or not ffmpeg or dur <= 0:
        return out, dur
    if str(path).lower().endswith(AUDIO_EXTS):
        return out, dur
    for i in range(count):
        t = dur * (i + 0.5) / count
        cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}",
               "-i", str(path), "-frames:v", "1", "-vf", "scale=320:-2",
               "-f", "image2pipe", "-vcodec", "png", "-"]
        try:
            r = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=30)
            if r.stdout:
                out.append((round(t, 2),
                            Image.open(io.BytesIO(r.stdout)).convert("RGB")))
        except Exception:
            continue
    return out, dur
