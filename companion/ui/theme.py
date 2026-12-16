import os

from PIL import Image, ImageDraw, ImageFont

BG = (12, 18, 31, 242)
ROW_TOP = (36, 46, 68, 240)
ROW = (21, 30, 48, 230)
BORDER = (216, 178, 106, 105)
BORDER_TOP = (233, 196, 122, 200)
GOLD = (233, 196, 122, 255)
GOLD_DIM = (190, 158, 96, 255)
TEXT = (242, 236, 224, 255)
MUTED = (152, 162, 180, 255)
DIM = (104, 114, 132, 255)
GOOD = (246, 201, 114, 255)
BAD = (150, 165, 188, 255)

_FONT_PATHS = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]
_font_cache = {}
_icon_cache = {}


def get_font(size, bold=False):
    key = (int(size), bool(bold))
    if key in _font_cache:
        return _font_cache[key]
    paths = [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc"] if bold else _FONT_PATHS
    f = None
    for p in paths:
        if os.path.isfile(p):
            try:
                f = ImageFont.truetype(p, int(size))
                break
            except Exception:
                continue
    if f is None:
        f = ImageFont.load_default()
    _font_cache[key] = f
    return f


def icon_tile(asset_path, size, radius=None, bg=(28, 38, 58, 255), border=(90, 102, 126, 140)):
    """Load an icon and return a rounded RGBA tile."""
    size = int(size)
    key = (asset_path, size, bg, border)
    if key in _icon_cache:
        return _icon_cache[key]
    radius = int(radius if radius is not None else max(4, size * 0.2))
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=bg, outline=border, width=1)
    try:
        im = Image.open(asset_path).convert("RGBA")
        pad = max(2, int(size * 0.08))
        inner = size - pad * 2
        im.thumbnail((inner, inner), Image.LANCZOS)
        ox = (size - im.width) // 2
        oy = (size - im.height) // 2
        tile.alpha_composite(im, (ox, oy))
    except Exception:
        pass
    _icon_cache[key] = tile
    return tile


def ellipsis(draw, text, font, max_w):
    text = str(text or "")
    if draw.textlength(text, font=font) <= max_w:
        return text
    out = text
    while out and draw.textlength(out + "…", font=font) > max_w:
        out = out[:-1]
    return (out + "…") if out else ""


def wrap_text(draw, text, font, max_w, max_lines=2):
    text = str(text or "")
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if draw.textlength(cur + ch, font=font) > max_w and cur:
            lines.append(cur)
            cur = ch
            if len(lines) >= max_lines:
                break
        else:
            cur += ch
    if cur and len(lines) < max_lines:
        lines.append(cur)
    if len(lines) == max_lines and len("".join(lines)) < len(text.replace("\n", "")):
        lines[-1] = ellipsis(draw, lines[-1] + "…", font, max_w)
    return lines


def gain_color(v):
    try:
        v = float(v)
    except Exception:
        return MUTED
    if v > 0:
        return GOOD
    return BAD


def fmt_gain(v):
    if v is None:
        return "—"
    return ("+" if v > 0 else "") + ("%.2f" % v) + "%"
