"""Design the Hextech Helper app icon (three augment cards: silver / gold / prismatic)."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_ASSETS = os.path.join(BASE, "assets")
os.makedirs(OUT_ASSETS, exist_ok=True)

S = 512  # draw at 512 then downsample for crisp edges


def vgrad(size, top, bottom):
    arr = np.zeros((size, size, 3), dtype=np.float32)
    for c in range(3):
        arr[:, :, c] = np.linspace(top[c], bottom[c], size)[:, None]
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def star4(cx, cy, r_long, r_short, fill, inner=None):
    """4-point sparkle."""
    pts = []
    for i in range(8):
        ang = np.pi / 2 * (i / 2.0) - np.pi / 2
        r = r_long if i % 2 == 0 else r_short
        pts.append((cx + r * np.cos(ang), cy + r * np.sin(ang)))
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon(pts, fill=fill)
    if inner:
        k = 0.45
        pts2 = [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts]
        d.polygon(pts2, fill=inner)
    return img


def diamond(cx, cy, r, fill, inner=None):
    pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon(pts, fill=fill)
    if inner:
        k = 0.45
        pts2 = [(cx + (x - cx) * k, cy + (y - cy) * k) for x, y in pts]
        d.polygon(pts2, fill=inner)
    return img


def make_card(w, h, border, angle, kind, glow=None):
    """Draw a card on its own square canvas, rotate by angle and return RGBA (size S)."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx, cy = S // 2, S // 2
    box = [cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2]
    r = 20
    # soft glow behind card
    if glow:
        gl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(gl).rounded_rectangle([box[0] - 10, box[1] - 10, box[2] + 10, box[3] + 10],
                                             radius=r + 8, fill=glow)
        gl = gl.filter(ImageFilter.GaussianBlur(14))
        layer = Image.alpha_composite(layer, gl)
        d = ImageDraw.Draw(layer)
        # border then re-draw card
    # card body
    d.rounded_rectangle(box, radius=r, fill=(12, 19, 33, 255), outline=border, width=9)
    # subtle top sheen
    inner = [box[0] + 12, box[1] + 12, box[2] - 12, box[3] - 12]
    d.rounded_rectangle(inner, radius=r - 8, outline=(255, 255, 255, 26), width=3)
    # card content: symbol + 2 text lines
    sx, sy = cx, cy - h * 0.13
    if kind == "gold":
        st = star4(sx, sy, w * 0.36, w * 0.12, (242, 205, 122, 255), (255, 240, 190, 255))
        # small orbit dots
        dd = ImageDraw.Draw(st)
        dd.ellipse([sx - w * 0.34, sy - 6, sx - w * 0.34 + 12, sy + 6], fill=(233, 196, 122, 220))
        dd.ellipse([sx + w * 0.34 - 12, sy - 6, sx + w * 0.34, sy + 6], fill=(233, 196, 122, 220))
        layer = Image.alpha_composite(layer, st)
    elif kind == "silver":
        st = diamond(sx, sy, w * 0.25, (206, 217, 232, 255), (240, 246, 255, 255))
        layer = Image.alpha_composite(layer, st)
    else:  # prismatic
        st = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        r0 = w * 0.27
        pts = []
        for i in range(6):
            a = np.pi / 3 * i - np.pi / 2
            pts.append((sx + r0 * np.cos(a), sy + r0 * np.sin(a)))
        sd.polygon(pts, fill=(200, 139, 255, 255))
        sd.polygon([(sx, sy - r0), (sx + r0 * 0.87, sy - r0 * 0.5), (sx, sy), (sx - r0 * 0.87, sy - r0 * 0.5)],
                   fill=(244, 214, 255, 235))
        sd.polygon([(sx, sy), (sx + r0 * 0.87, sy + r0 * 0.5), (sx, sy + r0), (sx - r0 * 0.87, sy + r0 * 0.5)],
                   fill=(160, 92, 230, 235))
        layer = Image.alpha_composite(layer, st)
    d = ImageDraw.Draw(layer)
    # text placeholder lines
    lw = w * 0.42
    ly = cy + h * 0.18
    d.rounded_rectangle([cx - lw, ly, cx + lw, ly + 11], radius=5, fill=(122, 138, 164, 210))
    d.rounded_rectangle([cx - lw * 0.7, ly + 26, cx + lw * 0.7, ly + 36], radius=4, fill=(84, 98, 122, 200))
    if angle:
        layer = layer.rotate(angle, resample=Image.BICUBIC, center=(S // 2, S // 2))
    return layer


def build():
    # background
    bg = vgrad(S, (30, 47, 80), (7, 11, 20))
    # radial-ish glow behind cards
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([70, 110, 442, 430], fill=(70, 100, 160, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(60))
    bg = Image.alpha_composite(bg, glow)

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img = Image.alpha_composite(img, bg)

    # card composition (draw left/right first, center on top)
    left = make_card(102, 182, (203, 214, 228, 255), 11, "silver")
    right = make_card(102, 182, (201, 139, 255, 255), -11, "prismatic")
    center = make_card(112, 200, (242, 205, 122, 255), 0, "gold", glow=(233, 196, 122, 90))

    # position cards via offsets
    def shifted(layer, dx, dy):
        out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        out.alpha_composite(layer, (dx, dy))
        return out

    img = Image.alpha_composite(img, shifted(left, -98, 22))
    img = Image.alpha_composite(img, shifted(right, 98, 22))
    img = Image.alpha_composite(img, shifted(center, 0, 0))

    # gold frame
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([14, 14, S - 15, S - 15], radius=108, outline=(217, 180, 106, 255), width=10)
    d.rounded_rectangle([34, 34, S - 35, S - 35], radius=92, outline=(247, 224, 168, 70), width=3)

    # small base accent under cards
    d.rounded_rectangle([S // 2 - 34, 452, S // 2 + 34, 462], radius=5, fill=(217, 180, 106, 230))

    # apply rounded mask to everything
    mask = rounded_mask(S, 108)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def main():
    big = build()
    png512 = os.path.join(OUT_ASSETS, "app_512.png")
    big.save(png512)
    icon256 = big.resize((256, 256), Image.LANCZOS)
    icon256.save(os.path.join(OUT_ASSETS, "app_256.png"))
    icon64 = big.resize((64, 64), Image.LANCZOS)
    icon64.save(os.path.join(OUT_ASSETS, "app_64.png"))
    # multi-size ico
    ico_path = os.path.join(OUT_ASSETS, "app.ico")
    icon256.save(ico_path, format="ICO",
                 sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    # preview sheet: 256, 64, 32, 16 on dark/light backgrounds
    sheet = Image.new("RGB", (560, 300), (240, 242, 246))
    sd = ImageDraw.Draw(sheet)
    sd.rectangle([0, 0, 279, 299], fill=(16, 22, 36))
    sheet.paste(icon256, (12, 22), icon256)
    x = 300
    for sz in (64, 48, 32, 24, 16):
        ic = big.resize((sz, sz), Image.LANCZOS)
        sheet.paste(ic, (x, 40), ic)
        ic2 = big.resize((sz, sz), Image.LANCZOS)
        sheet.paste(ic2, (x, 170), ic2)
        x += sz + 18
    sheet.save(os.path.join(os.path.dirname(BASE), "icon_preview.png"))
    print("icon written:", ico_path, os.path.getsize(ico_path), "bytes")


if __name__ == "__main__":
    main()
