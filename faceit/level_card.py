"""Level-up / level-down announcement card: a CS-styled, futuristic HUD image."""
import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

from faceit.last_card import ROOT, fetch_image, to_png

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


def render_level_card(data):
    """data: nickname, avatar, old_level, new_level, old_elo, new_elo. Returns PNG bytes."""
    return to_png(style_hud(data).convert("RGB"))
