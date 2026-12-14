"""Faceit level-up / level-down announcement card, plus small image effects shared by other cards."""
import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from faceit.last_card import LEVEL_COLORS, ROOT, fetch_image, smooth_badge, to_png

ROBOTO = ROOT / "images/font/roboto"
INTER = ROOT / "images/font/inter"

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





# ---------------------------------------------------------------------------------------------- style A: HUD
LEVEL_RANGES = {1: (100, 500), 2: (501, 750), 3: (751, 900), 4: (901, 1050), 5: (1051, 1200), 6: (1201, 1350),
                7: (1351, 1530), 8: (1531, 1750), 9: (1751, 2000), 10: (2001, None)}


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


# ---------------------------------------------------------------------------------------------- style B: badge
def _hexagon(cx, cy, r):
    return [(cx + r * math.cos(math.radians(60 * i + 30)), cy + r * math.sin(math.radians(60 * i + 30)))
            for i in range(6)]


def _soft_glow(img, color, center, radius, alpha):
    cx, cy = center
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=alpha)
    img.paste(Image.new("RGB", img.size, color), (0, 0), mask.filter(ImageFilter.GaussianBlur(radius // 2)))


def _badge(img, level, size, center, glow_strength=1.0, dim=1.0):
    from faceit.last_card import GREY
    b = smooth_badge(level, size, LEVEL_COLORS.get(level, GREY), glow_strength=glow_strength, dim=dim)
    img.paste(b, (int(center[0] - b.width / 2), int(center[1] - b.height / 2)), b)


def style_badge(data):
    """Square card in the badge style of the other cards: title, the avatar in a hexagon with the Faceit level
    icon as a medal, the nick, a big ELO with the change, "POZIOM a -> b" and a scale of the new level."""
    from faceit.last_card import BG, GREEN, MUTED, RED, TRACK, TXT, font, nick_font, text
    from faceit.profile_card import mix

    W, H = 1000, 960
    new, old = data["new_level"], data["old_level"]
    up = new > old
    acc = GREEN if up else RED
    col = LEVEL_COLORS.get(new, acc)
    img = Image.new("RGB", (W, H), BG)

    # giant faded level number and a glow behind the emblem
    ghost = Image.new("L", (W, H), 0)
    ImageDraw.Draw(ghost).text((W // 2, 300), str(new), font=rf("Roboto-BlackItalic", 620), fill=22, anchor="mm")
    img.paste(Image.new("RGB", (W, H), col), (0, 0), ghost)
    _soft_glow(img, col, (W // 2, 250), 360, 95)
    d = ImageDraw.Draw(img)

    # title between two lines with diamonds
    title = " ".join("AWANS" if up else "SPADEK")
    tf = font("Bold", 40)
    text(d, (W // 2, 60), title, tf, acc, "mm")
    half = d.textlength(title, font=tf) / 2
    for side in (-1, 1):
        x0 = W // 2 + side * (half + 24)
        d.line((x0, 60, x0 + side * 110, 60), fill=mix(BG, acc, 0.6), width=2)
        d.polygon([(x0, 53), (x0 + side * 7, 60), (x0, 67), (x0 - side * 7, 60)], fill=acc)

    # avatar in a hexagon framed in the level colour, the level icon as a medal on the bottom tip
    cx, cy, r = W // 2, 250, 130
    d.polygon(_hexagon(cx, cy, r + 14), fill=BG)
    d.polygon(_hexagon(cx, cy, r + 9), fill=col)
    d.polygon(_hexagon(cx, cy, r + 3), fill=BG)
    photo = fetch_image(data["avatar"]) if data.get("avatar") else None
    size = r * 2
    if photo is not None:
        tile = ImageOps.fit(photo.convert("RGB"), (size, size), Image.LANCZOS, centering=(0.5, 0.35))
    else:  # no avatar: tinted hexagon with the nick's first letter
        tile = Image.new("RGB", (size, size), mix(BG, col, 0.3))
        letter = next((ch for ch in data["nickname"] if ch.isalnum()), "?").upper()
        text(ImageDraw.Draw(tile), (size / 2, size / 2), letter, font("Bold", size // 2), TXT, "mm")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).polygon(_hexagon(size * 2, size * 2, size * 2), fill=255)
    img.paste(tile, (cx - r, cy - r), mask.resize((size, size), Image.LANCZOS))
    _badge(img, new, 110, (cx, cy + 135))
    d = ImageDraw.Draw(img)

    nick = data["nickname"]
    nf = nick_font(64)
    while d.textlength(nick, font=nf) > W - 120 and nf.size > 32:
        nf = nick_font(nf.size - 2)
    text(d, (W // 2, 535), nick, nf, TXT, "mm")

    # big ELO, the change and "ELO" stacked next to it
    diff = data["new_elo"] - data["old_elo"]
    elo = str(data["new_elo"])
    ef, uf = font("Bold", 92), font("Bold", 30)
    ew = d.textlength(elo, font=ef)
    side_w = max(d.textlength(f"{diff:+d}", font=uf), d.textlength("ELO", font=uf))
    sx = W // 2 - (ew + 14 + side_w) / 2
    text(d, (sx, 665), elo, ef, TXT, "lm")
    text(d, (sx + ew + 14, 650), f"{diff:+d}", uf, acc, "lm")
    text(d, (sx + ew + 14, 688), "ELO", uf, MUTED, "lm")
    d.line((W // 2 - 220, 740, W // 2 + 220, 740), fill=(45, 50, 60), width=2)
    text(d, (W // 2, 775), f"P O Z I O M   {old}   →   {new}", font("Bold", 22), col, "mm")

    # scale of the new level: its icon on the left, the next one (dim) on the right, a marker at the ELO
    low, high = LEVEL_RANGES.get(new, (0, None))
    progress = max(0.0, min(1.0, (data["new_elo"] - low) / (high + 1 - low))) if high else 1.0
    x0, x1, y = 230, W - 230, 860
    _badge(img, new, 62, (x0 - 62, y), glow_strength=0.6)
    if high:
        _badge(img, new + 1, 62, (x1 + 62, y), glow_strength=0.0, dim=0.4)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x0, y - 7, x1, y + 7), 7, fill=TRACK)
    mx = x0 + 14 + (x1 - x0 - 28) * progress  # keep the marker fully on the bar
    d.rounded_rectangle((x0, y - 7, mx, y + 7), 7, fill=col)
    d.ellipse((mx - 14, y - 14, mx + 14, y + 14), fill=TXT)
    d.ellipse((mx - 7, y - 7, mx + 7, y + 7), fill=col)
    small = font("SemiBold", 17)
    text(d, (x0, y + 34), str(low), small, MUTED, "lm")
    if high:
        text(d, (x1, y + 34), str(high + 1), small, MUTED, "rm")
        text(d, (W // 2, y + 34), f"{high + 1 - data['new_elo']} ELO do poziomu {new + 1}", font("SemiBold", 19),
             MUTED, "mm")
    else:
        text(d, (W // 2, y + 34), f"{data['new_elo'] - low} ELO ponad próg", font("SemiBold", 19), MUTED, "mm")

    out = img.convert("RGBA")
    noise(out, 6)
    return out


def render_level_card(data):
    """data: nickname, avatar, old_level, new_level, old_elo, new_elo. Returns PNG bytes."""
    return to_png(style_badge(data).convert("RGB"))
