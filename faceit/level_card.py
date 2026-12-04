"""Level-up / level-down announcement card: a CS-styled, futuristic image (several styles to choose from)."""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from faceit.last_card import ROOT, fetch_image, level_icon, to_png

W, H = 1600, 640
ROBOTO = ROOT / "images/font/roboto"
INTER = ROOT / "images/font/inter"

# Faceit's own level colours
LEVEL_COLORS = {1: (238, 238, 238), 2: (28, 227, 0), 3: (28, 227, 0), 4: (255, 192, 0), 5: (255, 192, 0),
                6: (255, 192, 0), 7: (255, 192, 0), 8: (255, 102, 0), 9: (255, 102, 0), 10: (254, 31, 0)}
UP = (60, 230, 140)
DOWN = (235, 60, 70)
_fonts = {}


def rf(name, size):
    key = (name, size)
    if key not in _fonts:
        folder = INTER if name.startswith("Inter") else ROBOTO
        _fonts[key] = ImageFont.truetype(str(folder / f"{name}.ttf"), size)
    return _fonts[key]


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def glow(size, center, radius, color, strength=1.0):
    """Soft radial light as an RGBA layer."""
    layer = Image.new("RGBA", size, color + (0,))
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    cx, cy = center
    for i in range(24, 0, -1):
        r = radius * i / 24
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(255 * strength * (1 - i / 24) ** 1.6))
    layer.putalpha(mask.filter(ImageFilter.GaussianBlur(radius / 3)))
    return layer


def scanlines(img, alpha=22, step=4):
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for y in range(0, img.height, step):
        d.line((0, y, img.width, y), fill=(0, 0, 0, alpha))
    img.alpha_composite(over)


def noise(img, amount=10, seed=7):
    rnd = random.Random(seed)
    small = Image.new("L", (img.width // 2, img.height // 2))
    small.putdata([rnd.randint(0, 255) for _ in range(small.width * small.height)])
    grain = small.resize(img.size).convert("RGBA")
    grain.putalpha(amount)
    img.alpha_composite(grain)


def hex_grid(img, color, alpha=26, r=34):
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    w = r * math.sqrt(3)
    for row in range(-1, int(img.height / (1.5 * r)) + 2):
        for col in range(-1, int(img.width / w) + 2):
            cx = col * w + (w / 2 if row % 2 else 0)
            cy = row * 1.5 * r
            pts = [(cx + r * math.cos(math.radians(60 * k + 30)), cy + r * math.sin(math.radians(60 * k + 30)))
                   for k in range(6)]
            d.polygon(pts, outline=color + (alpha,))
    img.alpha_composite(over)


def corner_brackets(d, box, color, length=46, width=4):
    x0, y0, x1, y1 = box
    for (x, y, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        d.line((x, y, x + dx * length, y), fill=color, width=width)
        d.line((x, y, x, y + dy * length), fill=color, width=width)


def chevrons(d, cx, cy, count, color, up=True, size=46, gap=26, width=12):
    """Stacked CS-rank style chevrons."""
    sign = -1 if up else 1
    for i in range(count):
        y = cy + sign * i * gap
        a = (cx - size, y - sign * size * 0.45)
        b = (cx, y)
        c = (cx + size, y - sign * size * 0.45)
        alpha = int(255 * (1 - i / (count + 0.5)))
        d.line((a, b, c), fill=color + (alpha,), width=width, joint="curve")


def hazard_stripes(img, box, color, alpha=60, step=28):
    x0, y0, x1, y1 = box
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for x in range(x0 - (y1 - y0), x1, step):
        d.polygon([(x, y1), (x + step / 2, y1), (x + step / 2 + (y1 - y0), y0), (x + (y1 - y0), y0)],
                  fill=color + (alpha,))
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    over.putalpha(ImageChops.multiply(over.getchannel("A"), mask))
    img.alpha_composite(over)


def circle(image, size, ring=None, ring_w=6):
    image = ImageOps.fit(image.convert("RGBA"), (size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4, size * 4), fill=255)
    image.putalpha(mask.resize((size, size), Image.LANCZOS))
    if ring:
        out = Image.new("RGBA", (size + ring_w * 2, size + ring_w * 2), (0, 0, 0, 0))
        ImageDraw.Draw(out).ellipse((0, 0, out.width - 1, out.height - 1), fill=ring)
        out.alpha_composite(image, (ring_w, ring_w))
        return out
    return image


def glow_text(img, xy, value, fnt, color, anchor="la", blur=14, strength=2):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(xy, value, font=fnt, fill=color + (255,), anchor=anchor)
    halo = layer.filter(ImageFilter.GaussianBlur(blur))
    for _ in range(strength):
        img.alpha_composite(halo)
    img.alpha_composite(layer)


def big_level(level, size, color):
    """Level badge enlarged with a coloured halo."""
    icon = level_icon(level, size)
    out = Image.new("RGBA", (size + 120, size + 120), (0, 0, 0, 0))
    if icon is not None:
        out.alpha_composite(icon, (60, 60))
    return out


def _avatar(data, size, ring):
    image = fetch_image(data["avatar"]) if data.get("avatar") else None
    if image is None:
        image = Image.new("RGB", (size, size), (50, 55, 66))
    return circle(image, size, ring)


# ---------------------------------------------------------------------------------------------- style A: HUD
LEVEL_RANGES = {1: (100, 500), 2: (501, 750), 3: (751, 900), 4: (901, 1050), 5: (1051, 1200), 6: (1201, 1350),
                7: (1351, 1530), 8: (1531, 1750), 9: (1751, 2000), 10: (2001, None)}


def smooth_badge(level, size, color, glow_strength=1.0, dim=1.0):
    """Level icon with an anti-aliased edge, a thin light rim and a soft coloured halo."""
    pad = int(size * 0.45)
    out = Image.new("RGBA", (size + 2 * pad, size + 2 * pad), (0, 0, 0, 0))
    src = Image.open(ROOT / f"images/fc-lvl/{level}.png").convert("RGBA") if 1 <= level <= 10 else None
    if src is None:
        return out
    big = size * 4
    src = src.resize((big, big), Image.LANCZOS)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((10, 10, big - 10, big - 10), fill=255)   # cut the hard pixel edge
    src.putalpha(ImageChops.multiply(src.getchannel("A"), mask))
    icon = src.resize((size, size), Image.LANCZOS)
    if dim < 1:
        icon.putalpha(icon.getchannel("A").point(lambda v: int(v * dim)))
    # halo: blurred silhouette in the level colour, two radii
    if glow_strength:
        sil = Image.new("RGBA", out.size, color + (0,))
        alpha = Image.new("L", out.size, 0)
        alpha.paste(icon.getchannel("A"), (pad, pad))
        for radius, k in ((size * 0.28, 0.9), (size * 0.09, 0.8)):
            blurred = alpha.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: int(min(255, v * k * glow_strength)))
            sil.putalpha(blurred)
            out.alpha_composite(sil)
    out.alpha_composite(icon, (pad, pad))
    # rim light, drawn at 4x
    rim = Image.new("RGBA", (out.width * 4, out.height * 4), (0, 0, 0, 0))
    r0 = pad * 4 + 6
    ImageDraw.Draw(rim).ellipse((r0, r0, rim.width - r0, rim.height - r0), outline=color + (int(150 * dim),),
                                width=max(4, size // 40))
    out.alpha_composite(rim.resize(out.size, Image.LANCZOS))
    return out


def particles(img, area, color, up, count=60, seed=3):
    """Small sparks drifting up (promotion) or falling down (demotion)."""
    rnd = random.Random(seed)
    x0, y0, x1, y1 = area
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for _ in range(count):
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        length = rnd.uniform(6, 26)
        a = rnd.randint(40, 200)
        w = rnd.choice((2, 2, 3, 4))
        dy = -length if up else length
        d.line((x, y, x, y + dy), fill=color + (a,), width=w)
        d.rectangle((x - w / 2, y + dy - w / 2, x + w / 2, y + dy + w / 2), fill=color + (min(255, a + 50),))
    img.alpha_composite(over.filter(ImageFilter.GaussianBlur(0.6)))
    img.alpha_composite(over.filter(ImageFilter.GaussianBlur(5)))


def style_hud(data):
    up = data["new_level"] > data["old_level"]
    accent = UP if up else DOWN
    lvl_col = LEVEL_COLORS.get(data["new_level"], accent)
    old_col = LEVEL_COLORS.get(data["old_level"], accent)
    img = Image.new("RGBA", (W, H), (9, 11, 17, 255))
    img.alpha_composite(glow((W, H), (1240, H * 0.5), 560, lvl_col, 0.5))
    img.alpha_composite(glow((W, H), (0, H), 420, accent, 0.3))
    hex_grid(img, (255, 255, 255), 12)

    # giant faded level number behind the badge
    ghost = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ghost).text((1250, H // 2 + 10), str(data["new_level"]), font=rf("Roboto-BlackItalic", 640),
                               fill=lvl_col + (20,), anchor="mm")
    img.alpha_composite(ghost)
    # diagonal light sweep
    sweep = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sweep).polygon([(900, 0), (1010, 0), (790, H), (680, H)], fill=(255, 255, 255, 10))
    img.alpha_composite(sweep.filter(ImageFilter.GaussianBlur(18)))
    particles(img, (760, 40, W - 40, H - 40), lvl_col if up else accent, up)

    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(0, 0), (720, 0), (600, H), (0, H)], fill=(6, 8, 12, 215))
    edge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(edge).line((720, 0, 600, H), fill=accent + (255,), width=5)
    img.alpha_composite(edge.filter(ImageFilter.GaussianBlur(8)))
    img.alpha_composite(edge)
    hazard_stripes(img, (0, H - 30, 606, H), accent, 70)
    d = ImageDraw.Draw(img, "RGBA")
    corner_brackets(d, (24, 24, W - 24, H - 24), accent + (210,))
    # small HUD ticks along the top edge
    for i in range(18):
        x = 780 + i * 40
        d.line((x, 34, x, 44 if i % 4 else 52), fill=(255, 255, 255, 60), width=2)

    title = "LEVEL UP" if up else "LEVEL DOWN"
    d.text((64, 68), "// FACEIT  ·  CS2  ·  " + ("AWANS" if up else "SPADEK"), font=rf("Inter-SemiBold", 22),
           fill=(160, 168, 180, 255))
    title_f = rf("Roboto-BlackItalic", 104)
    while d.textlength(title, font=title_f) > 600:
        title_f = rf("Roboto-BlackItalic", title_f.size - 4)
    glow_text(img, (60, 108), title, title_f, accent, blur=18)
    d = ImageDraw.Draw(img, "RGBA")

    av = _avatar(data, 140, accent + (255,))
    img.alpha_composite(av, (64, 262))
    nick_f = rf("Roboto-BlackItalic", 60)
    while d.textlength(data["nickname"], font=nick_f) > 330:
        nick_f = rf("Roboto-BlackItalic", nick_f.size - 2)
    # nick and ELO centred as one block on the avatar's middle (avatar with ring: 262..414)
    av_mid = 262 + av.height // 2
    d.text((236, av_mid - 6), data["nickname"], font=nick_f, fill=(240, 242, 246, 255), anchor="ls")
    diff = data["new_elo"] - data["old_elo"]
    elo_y = av_mid + 50
    d.text((238, elo_y), f"{data['new_elo']}", font=rf("Roboto-BlackItalic", 44), fill=(230, 234, 240, 255),
           anchor="ls")
    ew = d.textlength(f"{data['new_elo']}", font=rf("Roboto-BlackItalic", 44))
    d.text((238 + ew + 10, elo_y), "ELO", font=rf("Inter-Bold", 22), fill=(150, 158, 170, 255), anchor="ls")
    d.text((238 + ew + 62, elo_y), f"{diff:+d}", font=rf("Inter-Bold", 26), fill=accent + (255,), anchor="ls")

    # progress inside the new level
    low, high = LEVEL_RANGES.get(data["new_level"], (0, None))
    bx0, bx1, by = 64, 560, 500
    if high:
        progress = max(0.0, min(1.0, (data["new_elo"] - low) / (high - low)))
        label_l = f"POZIOM {data['new_level']}"
        label_r = f"{high + 1 - data['new_elo']} ELO do poziomu {data['new_level'] + 1}"
    else:
        progress, label_l, label_r = 1.0, "POZIOM 10", f"{data['new_elo'] - low} ELO ponad próg"
    d.text((bx0, by - 20), label_l, font=rf("Inter-Bold", 18), fill=lvl_col + (255,), anchor="ls")
    d.text((bx1, by - 20), label_r, font=rf("Inter-SemiBold", 18), fill=(160, 168, 180, 255), anchor="rs")
    segments = 20
    seg_w = (bx1 - bx0 - (segments - 1) * 5) / segments
    for i in range(segments):
        x = bx0 + i * (seg_w + 5)
        on = (i + 0.5) / segments <= progress
        d.polygon([(x + 6, by), (x + seg_w + 6, by), (x + seg_w, by + 16), (x, by + 16)],
                  fill=lvl_col if on else (40, 45, 56))
    if high and not up:
        d.text((bx0, by + 46), f"{data['new_elo'] - low + 1} ELO nad spadkiem na poziom {data['new_level'] - 1}"
               if data["new_level"] > 1 else "", font=rf("Inter-Medium", 18), fill=(150, 158, 170, 255), anchor="ls")

    # level transition: old (dim) -> arrows -> new (big, glowing)
    cy = H // 2 + 6
    old = smooth_badge(data["old_level"], 130, old_col, glow_strength=0.35, dim=0.55)
    img.alpha_composite(old, (860 - old.width // 2, cy - old.height // 2))
    arrows = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(arrows)
    for i in range(3):
        x = 970 + i * 30
        ad.line((x, cy - 30, x + 24, cy, x, cy + 30), fill=accent + (90 + 70 * i,), width=9, joint="curve")
    img.alpha_composite(arrows.filter(ImageFilter.GaussianBlur(6)))
    img.alpha_composite(arrows)
    big = smooth_badge(data["new_level"], 300, lvl_col)
    img.alpha_composite(big, (1270 - big.width // 2, cy - big.height // 2))

    scanlines(img, 16)
    noise(img, 8)
    return img


# ---------------------------------------------------------------------------------- style B: rank reveal
def style_reveal(data):
    up = data["new_level"] > data["old_level"]
    accent = UP if up else DOWN
    lvl_col = LEVEL_COLORS.get(data["new_level"], accent)
    img = Image.new("RGBA", (W, H), (8, 9, 14, 255))
    cx, cy = W // 2, H // 2 - 20
    # light rays from the badge
    rays = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    for k in range(36):
        a = math.radians(k * 10 + 5)
        b = math.radians(k * 10 + 9)
        rd.polygon([(cx, cy), (cx + 1400 * math.cos(a), cy + 1400 * math.sin(a)),
                    (cx + 1400 * math.cos(b), cy + 1400 * math.sin(b))], fill=lvl_col + (26 if up else 14,))
    img.alpha_composite(rays.filter(ImageFilter.GaussianBlur(3)))
    img.alpha_composite(glow((W, H), (cx, cy), 460, lvl_col, 0.6 if up else 0.35))
    if not up:  # red vignette + cracked feel
        img.alpha_composite(glow((W, H), (0, 0), 600, DOWN, 0.3))
        img.alpha_composite(glow((W, H), (W, H), 600, DOWN, 0.3))
    d = ImageDraw.Draw(img, "RGBA")
    # stacked rank chevrons on both sides of the badge
    for side in (-1, 1):
        x = cx + side * 300
        for i in range(3):
            y = cy + (40 - i * 40 if up else -40 + i * 40)
            col = accent + (110 + 70 * i,)
            if up:
                d.line((x - 46, y + 22, x, y - 10, x + 46, y + 22), fill=col, width=14, joint="curve")
            else:
                d.line((x - 46, y - 22, x, y + 10, x + 46, y - 22), fill=col, width=14, joint="curve")
    big = big_level(data["new_level"], 280, lvl_col)
    img.alpha_composite(big, (cx - big.width // 2, cy - big.height // 2))
    d = ImageDraw.Draw(img, "RGBA")
    title = "AWANS" if up else "SPADEK"
    glow_text(img, (cx, 70), title, rf("Roboto-BlackItalic", 76), accent, anchor="mm", blur=16)
    d = ImageDraw.Draw(img, "RGBA")
    d.text((cx, 128), f"POZIOM {data['old_level']}  →  POZIOM {data['new_level']}", font=rf("Inter-Bold", 26),
           fill=(190, 196, 206, 255), anchor="mm")
    # name plate
    plate_y = H - 120
    d.polygon([(cx - 420, plate_y), (cx + 420, plate_y), (cx + 380, plate_y + 86), (cx - 380, plate_y + 86)],
              fill=(14, 16, 22, 235), outline=accent + (255,))
    av = _avatar(data, 64, accent + (255,))
    nick_f = rf("Roboto-BlackItalic", 50)
    nick_w = d.textlength(data["nickname"], font=nick_f)
    start = cx - (nick_w + 84) / 2
    img.alpha_composite(av, (int(start), plate_y + 8))
    d.text((start + 92, plate_y + 43), data["nickname"], font=nick_f, fill=(240, 242, 246, 255), anchor="lm")
    diff = data["new_elo"] - data["old_elo"]
    d.text((cx - 370, plate_y - 18), f"{data['new_elo']} ELO", font=rf("Inter-Bold", 26), fill=(220, 224, 232, 255),
           anchor="ls")
    d.text((cx + 370, plate_y - 18), f"{diff:+d}", font=rf("Inter-Bold", 26), fill=accent + (255,), anchor="rs")
    scanlines(img, 16)
    noise(img, 9)
    return img


# --------------------------------------------------------------------------------- style C: tactical / radar
def style_tactical(data):
    up = data["new_level"] > data["old_level"]
    accent = UP if up else DOWN
    lvl_col = LEVEL_COLORS.get(data["new_level"], accent)
    img = Image.new("RGBA", (W, H), (11, 14, 12, 255) if up else (16, 10, 11, 255))
    d = ImageDraw.Draw(img, "RGBA")
    # tactical map grid with coordinates
    for x in range(0, W, 80):
        d.line((x, 0, x, H), fill=(255, 255, 255, 10))
    for y in range(0, H, 80):
        d.line((0, y, W, y), fill=(255, 255, 255, 10))
    for i, x in enumerate(range(40, W, 160)):
        d.text((x, 14), "ABCDEFGHIJ"[i % 10], font=rf("Inter-Medium", 14), fill=(255, 255, 255, 50))
    # radar around the badge
    rx, ry = 1180, H // 2
    for r in (90, 160, 230, 300):
        d.ellipse((rx - r, ry - r, rx + r, ry + r), outline=accent + (45,), width=2)
    d.line((rx - 320, ry, rx + 320, ry), fill=accent + (40,), width=2)
    d.line((rx, ry - 320, rx, ry + 320), fill=accent + (40,), width=2)
    sweep = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sweep)
    for k in range(40):
        sd.pieslice((rx - 300, ry - 300, rx + 300, ry + 300), -90 + k, -89 + k, fill=accent + (int(3 + k * 2.2),))
    img.alpha_composite(sweep)
    img.alpha_composite(glow((W, H), (rx, ry), 330, lvl_col, 0.55))
    big = big_level(data["new_level"], 250, lvl_col)
    img.alpha_composite(big, (rx - big.width // 2, ry - big.height // 2))
    d = ImageDraw.Draw(img, "RGBA")
    # bomb-site style tag
    d.rectangle((60, 60, 60 + 14, 200), fill=accent + (255,))
    d.text((96, 54), "FACEIT  /  CS2  /  " + ("AWANS" if up else "SPADEK"), font=rf("Inter-SemiBold", 22),
           fill=(165, 172, 180, 255))
    lvl_f = rf("Roboto-BlackItalic", 110)
    glow_text(img, (92, 84), "LVL", lvl_f, lvl_col, blur=16)
    d = ImageDraw.Draw(img, "RGBA")
    tx = 92 + d.textlength("LVL", font=lvl_f) + 30
    tri = [(tx, 176), (tx + 60, 176), (tx + 30, 120)] if up else [(tx, 124), (tx + 60, 124), (tx + 30, 180)]
    d.polygon(tri, fill=accent + (255,))
    glow_text(img, (tx + 84, 84), str(data["new_level"]), lvl_f, lvl_col, blur=16)
    d = ImageDraw.Draw(img, "RGBA")
    av = _avatar(data, 120, accent + (255,))
    img.alpha_composite(av, (62, 300))
    d.text((210, 330), data["nickname"], font=rf("Roboto-BlackItalic", 58), fill=(240, 242, 246, 255))
    d.text((212, 404), f"poprzednio: poziom {data['old_level']}", font=rf("Inter-Medium", 24),
           fill=(160, 166, 176, 255))
    # elo readout like a HUD money counter
    diff = data["new_elo"] - data["old_elo"]
    d.rounded_rectangle((60, 470, 640, 560), 10, fill=(0, 0, 0, 120), outline=accent + (120,), width=2)
    d.text((86, 515), f"{data['new_elo']}", font=rf("Roboto-BlackItalic", 58), fill=(240, 242, 246, 255), anchor="lm")
    d.text((86 + d.textlength(f"{data['new_elo']}", font=rf("Roboto-BlackItalic", 58)) + 14, 525), "ELO",
           font=rf("Inter-Bold", 26), fill=(160, 166, 176, 255), anchor="lm")
    d.text((614, 515), f"{diff:+d}", font=rf("Roboto-BlackItalic", 52), fill=accent + (255,), anchor="rm")
    hazard_stripes(img, (0, H - 18, W, H), accent, 90, step=36)
    noise(img, 8)
    return img


STYLES = {"hud": style_hud, "reveal": style_reveal, "tactical": style_tactical}


def render_level_card(data, style="hud"):
    """data: nickname, avatar, old_level, new_level, old_elo, new_elo. Returns PNG bytes."""
    return to_png(STYLES[style](data).convert("RGB"))
