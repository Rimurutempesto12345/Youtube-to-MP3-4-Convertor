#!/usr/bin/env python3
"""Theme helpers for YT Converter: colours, gradients and rounded images (PIL)."""
try:
    from PIL import Image, ImageChops, ImageDraw
except Exception:  # Pillow missing: the UI falls back to flat colours
    Image = None
    ImageChops = None
    ImageDraw = None

# Static dark palette (all widgets read colours from a palette dict P built
# by make_palette()).
BASE = {
    "bg": "#0A0C12",
    "card": "#121826",
    "card2": "#1B2335",
    "field": "#0C1018",
    "border": "#212B3F",
    "text": "#F2F5FB",
    "muted": "#8C96AC",
    "dim": "#4A556B",
    "green": "#34D399",
    "red": "#FF5D6C",
    "black": "#05070B",
}

SCHEMES = {
    "Ember":  {"primary": "#FF4D6D", "primary_sub": "#FF9F43",
               "secondary": "#7C5CFF", "secondary_sub": "#22D3EE"},
    "Lime":   {"primary": "#C8F04A", "primary_sub": "#5CE07A",
               "secondary": "#4ADEDE", "secondary_sub": "#7C6CFF"},
    "Ocean":  {"primary": "#38BDF8", "primary_sub": "#22D3EE",
               "secondary": "#818CF8", "secondary_sub": "#C084FC"},
    "Sunset": {"primary": "#FB7185", "primary_sub": "#F59E0B",
               "secondary": "#A855F7", "secondary_sub": "#EC4899"},
    "Violet": {"primary": "#A78BFA", "primary_sub": "#F472B6",
               "secondary": "#38BDF8", "secondary_sub": "#34D399"},
    "Rose":   {"primary": "#FB7185", "primary_sub": "#F9A8D4",
               "secondary": "#C084FC", "secondary_sub": "#818CF8"},
    "Forest": {"primary": "#34D399", "primary_sub": "#A3E635",
               "secondary": "#2DD4BF", "secondary_sub": "#60A5FA"},
    "Candy":  {"primary": "#F472B6", "primary_sub": "#FBBF24",
               "secondary": "#60A5FA", "secondary_sub": "#A78BFA"},
    "Gold":   {"primary": "#FBBF24", "primary_sub": "#FB923C",
               "secondary": "#F472B6", "secondary_sub": "#FB7185"},
    "Mono":   {"primary": "#F4F6FB", "primary_sub": "#94A3B8",
               "secondary": "#64748B", "secondary_sub": "#CBD5E1"},
}
SCHEME_ORDER = ["Ember", "Lime", "Ocean", "Sunset", "Violet", "Rose",
                "Forest", "Candy", "Gold", "Mono"]
THEME_KEYS = ("primary", "primary_sub", "secondary", "secondary_sub")

# Background styles (customisation). Only the surface colours change; the
# accent colours come from the theme.
SURFACES = {
    "midnight": {},
    "amoled": {"bg": "#000000", "card": "#0E1016", "card2": "#181C25",
               "field": "#06070A", "border": "#222731"},
    "slate":  {"bg": "#0F1420", "card": "#182031", "card2": "#222D44",
               "field": "#0B101A", "border": "#2B3854"},
    "plum":   {"bg": "#120D1A", "card": "#1D1529", "card2": "#2A1E3A",
               "field": "#0C0812", "border": "#36284A"},
    "forest": {"bg": "#0A1210", "card": "#11201B", "card2": "#1A2E26",
               "field": "#070D0B", "border": "#223A31"},
}
SURFACE_ORDER = ["midnight", "amoled", "slate", "plum", "forest"]
SURFACE_LABELS = {"midnight": "Midnight", "amoled": "AMOLED black", "slate": "Slate blue",
                  "plum": "Plum", "forest": "Forest"}
GRAD_DIRS = (("diag", "Diagonal"), ("h", "Horizontal"), ("v", "Vertical"))
LOOK_DEFAULTS = {"surface": "midnight", "grad_dir": "diag", "flat_buttons": False,
                 "top_bar": True}
SURFACE_KEYS = ("bg", "card", "card2", "field", "border", "text", "muted", "dim",
                "card_hover", "track", "primary_soft", "black")


def hex2rgb(h):
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def rgb2hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb[:3])


def blend(c1, c2, t):
    a, b = hex2rgb(c1), hex2rgb(c2)
    return rgb2hex(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))


def lighten(c, t):
    return blend(c, "#ffffff", t)


def darken(c, t):
    return blend(c, "#000000", t)


def luminance(c):
    r, g, b = [v / 255.0 for v in hex2rgb(c)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def text_on(c1, c2=None):
    """Readable text colour on top of a colour or a gradient."""
    lum = luminance(c1) if not c2 else (luminance(c1) + luminance(c2)) / 2.0
    return "#0A0C12" if lum > 0.58 else "#FFFFFF"


def valid_hex(value):
    v = (value or "").strip()
    if not v.startswith("#"):
        v = "#" + v
    if len(v) == 4:
        v = "#" + "".join(ch * 2 for ch in v[1:])
    if len(v) != 7:
        return None
    try:
        int(v[1:], 16)
    except ValueError:
        return None
    return v.lower()


def make_palette(theme=None, settings=None):
    """Build the palette dict used by all widgets."""
    P = dict(BASE)
    t = dict(SCHEMES["Ember"])
    saved = None
    if isinstance(theme, dict):
        saved = theme
    elif isinstance(settings, dict) and isinstance(settings.get("theme"), dict):
        saved = settings["theme"]
    if saved:
        for k in THEME_KEYS:
            v = valid_hex(saved.get(k))
            if v:
                t[k] = v
    P.update(t)
    P.update(LOOK_DEFAULTS)
    look = settings.get("look") if isinstance(settings, dict) else None
    if isinstance(look, dict):
        if look.get("surface") in SURFACES:
            P["surface"] = look["surface"]
        if look.get("grad_dir") in ("diag", "h", "v"):
            P["grad_dir"] = look["grad_dir"]
        P["flat_buttons"] = bool(look.get("flat_buttons", False))
        P["top_bar"] = bool(look.get("top_bar", True))
    derive_palette(P)
    return P


def derive_palette(P):
    P.update(BASE)
    P.update(SURFACES.get(P.get("surface") or "midnight", {}))
    P["grad_primary"] = (P["primary_sub"], P["primary"])
    P["grad_secondary"] = (P["secondary_sub"], P["secondary"])
    P["on_primary"] = text_on(P["primary_sub"], P["primary"])
    P["on_secondary"] = text_on(P["secondary_sub"], P["secondary"])
    P["card_hover"] = lighten(P["card2"], 0.08)
    P["track"] = darken(P["card2"], 0.25)
    P["primary_soft"] = blend(P["card"], P["primary"], 0.22)
    P["grad_dir"] = P.get("grad_dir") if P.get("grad_dir") in ("diag", "h", "v") else "diag"
    P["flat_buttons"] = bool(P.get("flat_buttons"))
    P["top_bar"] = bool(P.get("top_bar", True))


# ------------------------------------------------------------ PIL images ----
_grad_cache = {}


def _grad_base(c1, c2, direction):
    key = (c1, c2, direction)
    img = _grad_cache.get(key)
    if img is not None:
        return img
    a, b = hex2rgb(c1), hex2rgb(c2)
    n = 96
    px = []
    for y in range(n):
        for x in range(n):
            if direction == "h":
                t = x / (n - 1)
            elif direction == "v":
                t = y / (n - 1)
            elif direction == "d2":
                t = (x - y + (n - 1)) / (2 * (n - 1))
            else:  # diagonal
                t = (x + y) / (2 * (n - 1))
            px.append((int(round(a[0] + (b[0] - a[0]) * t)),
                       int(round(a[1] + (b[1] - a[1]) * t)),
                       int(round(a[2] + (b[2] - a[2]) * t))))
    img = Image.new("RGB", (n, n))
    img.putdata(px)
    if len(_grad_cache) > 96:
        _grad_cache.clear()
    _grad_cache[key] = img
    return img


def gradient_image(w, h, c1, c2, direction="h"):  # noqa: D401
    """RGB gradient image (small built-in fallback when Pillow is missing)."""
    w, h = max(1, int(w)), max(1, int(h))
    if Image is None:
        return None
    return _grad_base(c1, c2, direction).resize((w, h), Image.BILINEAR)


_corner_cache = {}


def _corner_alpha(r, corner):
    """Anti-aliased (r+1) square corner mask for a rounded rectangle."""
    key = ("a", r, corner)
    m = _corner_cache.get(key)
    if m is not None:
        return m
    S = 4
    p = r + 1
    N = p * S
    m = Image.new("L", (N, N), 0)
    ImageDraw.Draw(m).ellipse([0, 0, 2 * r * S, 2 * r * S], fill=255)
    m = m.resize((p, p), Image.LANCZOS)
    if corner == "tr":
        m = m.transpose(Image.FLIP_LEFT_RIGHT)
    elif corner == "bl":
        m = m.transpose(Image.FLIP_TOP_BOTTOM)
    elif corner == "br":
        m = m.transpose(Image.ROTATE_180)
    if len(_corner_cache) > 600:
        _corner_cache.clear()
    _corner_cache[key] = m
    return m


def _corner_ring(r, ow, corner):
    """(r+1) square mask of the outline arc of a rounded corner."""
    key = ("r", r, ow, corner)
    m = _corner_cache.get(key)
    if m is not None:
        return m
    p = r + 1
    outer = _corner_alpha(r, "tl")
    r2 = r - ow
    ring = outer
    if r2 > 0:
        S = 4
        q = r2 + 1
        mm = Image.new("L", (q * S, q * S), 0)
        ImageDraw.Draw(mm).ellipse([0, 0, 2 * r2 * S, 2 * r2 * S], fill=255)
        mm = mm.resize((q, q), Image.LANCZOS)
        inner = Image.new("L", (p, p), 0)
        inner.paste(mm, (ow, ow))
        ring = ImageChops.subtract(outer, inner)
    if corner == "tr":
        ring = ring.transpose(Image.FLIP_LEFT_RIGHT)
    elif corner == "bl":
        ring = ring.transpose(Image.FLIP_TOP_BOTTOM)
    elif corner == "br":
        ring = ring.transpose(Image.ROTATE_180)
    _corner_cache[key] = ring
    return ring


def _corner_positions(w, h, p):
    pw, ph = min(p, w), min(p, h)
    return pw, ph, (("tl", (0, 0)), ("tr", (w - pw, 0)),
                    ("bl", (0, h - ph)), ("br", (w - pw, h - ph)))


def rounded_image(w, h, radius=0, fill="#000000", grad=None, outline=None, ow=1,
                  direction="diag"):
    """RGBA image of a rounded rectangle, anti-aliased. grad = (c_start, c_end).

    Fast path: the body is drawn at full size and only the four corners are
    anti-aliased (small masks), so big panels take a few milliseconds.
    """
    w, h = max(1, int(round(w))), max(1, int(round(h)))
    if Image is None:
        return None
    if grad:
        base = _grad_base(grad[0], grad[1], direction).resize((w, h), Image.BILINEAR)
    else:
        base = Image.new("RGB", (w, h), fill or "#000000")
    r = int(max(0, min(radius, w / 2.0, h / 2.0)))
    o = int(max(0, ow))
    has_ring = bool(outline) and o > 0 and w > 2 * o + 1 and h > 2 * o + 1
    if has_ring:
        base.paste(outline, (r, 0, w - r, o))
        base.paste(outline, (r, h - o, w - r, h))
        base.paste(outline, (0, r, o, h - r))
        base.paste(outline, (w - o, r, w, h - r))
    out = base.convert("RGBA")
    if r > 0:
        pw, ph, corners = _corner_positions(w, h, r + 1)
        alpha = Image.new("L", (w, h), 255)
        for corner, pos in corners:
            a = _corner_alpha(r, corner)
            if (pw, ph) != (r + 1, r + 1):
                a = a.resize((pw, ph), Image.BILINEAR)
            alpha.paste(a, pos)
        out.putalpha(alpha)
        if has_ring:
            rgb = hex2rgb(outline)
            for corner, pos in corners:
                rg = _corner_ring(r, o, corner) if r > o else _corner_alpha(r, corner)
                if (pw, ph) != (r + 1, r + 1):
                    rg = rg.resize((pw, ph), Image.BILINEAR)
                patch = Image.new("RGBA", rg.size, rgb + (0,))
                patch.putalpha(rg)
                out.alpha_composite(patch, pos)
    return out


def rounded_mask_image(img, radius):
    """Apply rounded corners to an RGB PIL image; returns RGBA."""
    if Image is None or img is None:
        return img
    w, h = img.size
    S = 2
    alpha = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(alpha).rounded_rectangle(
        [0, 0, w * S - 1, h * S - 1], radius=int(radius * S), fill=255)
    out = img.convert("RGB").resize((w, h))
    out = out.copy()
    out.putalpha(alpha.resize((w, h), Image.LANCZOS))
    return out


def hsv_to_rgb(h, s, v):
    h = (h % 1.0) * 6.0
    i = int(h)
    f = h - i
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    r, g, b = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i % 6]
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def rgb_to_hsv(r, g, b):
    r, g, b = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        h = 0.0
    elif mx == r:
        h = ((g - b) / d) % 6
    elif mx == g:
        h = (b - r) / d + 2
    else:
        h = (r - g) / d + 4
    h = h / 6.0
    s = 0.0 if mx == 0 else d / mx
    return (h % 1.0, s, mx)


def wheel_image(size, value, S=2):
    """Hue/saturation wheel at a given brightness, RGBA."""
    if Image is None:
        return None
    N = size * S
    R = N / 2.0 - 1
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    px = img.load()
    for y in range(N):
        dy = y - R
        for x in range(N):
            dx = x - R
            d = (dx * dx + dy * dy) ** 0.5
            if d > R + 1:
                continue
            s = min(1.0, d / R)
            h = (__import__("math").atan2(dy, dx) / (2 * 3.141592653589793)) % 1.0
            r, g, b = hsv_to_rgb(h, s, value)
            a = 255 if d <= R - 1 else int(max(0.0, min(1.0, R + 1 - d)) * 255)
            px[x, y] = (r, g, b, a)
    return img.resize((size, size), Image.LANCZOS)
