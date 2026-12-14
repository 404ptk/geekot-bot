"""Level cards in the badge style: level-up announcement, personal /level card and the /toplvl leaderboard.

Every card is built around the same emblem: the avatar inside a hexagon in the rank colour, a small hexagonal
level medal pinned to its bottom and the rank name as a spaced title. The emblem grows with the rank:
an outer frame from LVL 10, a laurel wreath from LVL 30 and a crown at LVL 50."""
import math

from PIL import Image, ImageDraw, ImageFilter

from commands.ranking_card import GOLD, SILVER, BRONZE, fit_font
from faceit.last_card import GREY, MUTED, TRACK, TXT, finish, font, nick_font, nick_text, text
from faceit.profile_card import mix

MEDALS = {1: GOLD, 2: SILVER, 3: BRONZE}
BG = (16, 18, 23)
PANEL = (24, 27, 34)
FRAME_FROM, LAUREL_FROM, CROWN_FROM = 10, 30, 50


# --- shapes --------------------------------------------------------------------------------------------------
def hexagon(cx, cy, r, rotation=30):
    return [(cx + r * math.cos(math.radians(60 * i + rotation)), cy + r * math.sin(math.radians(60 * i + rotation)))
            for i in range(6)]


def fmt(value):
    return f"{int(value):,}".replace(",", " ")


def short(value):
    """Big XP totals shortened so tiles never overflow: 9 870, 13k, 132,7k, 1,25M (Polish decimal comma)."""
    value = int(value)
    if value < 10_000:
        return fmt(value)
    if value < 1_000_000:
        return f"{value / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "k"
    return f"{value / 1_000_000:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "M"


def glow(img, color, center, radius, alpha=60):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cx, cy = center
    ImageDraw.Draw(layer).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color + (alpha,))
    layer = layer.filter(ImageFilter.GaussianBlur(radius // 2))
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    return base.convert("RGB")


def xp_bar(draw, x, y, width, height, share, color):
    draw.rounded_rectangle((x, y, x + width, y + height), height // 2, fill=TRACK)
    if share > 0:
        draw.rounded_rectangle((x, y, x + max(height, int(width * min(1.0, share))), y + height), height // 2,
                               fill=color)


def _leaf(draw, x, y, angle, length, width, color):
    points = []
    for k in range(24):
        t = 2 * math.pi * k / 24
        lx = length / 2 * math.cos(t)
        ly = width / 2 * math.sin(t) * (1 - 0.35 * math.cos(t))
        points.append((x + lx * math.cos(angle) - ly * math.sin(angle), y + lx * math.sin(angle) + ly * math.cos(angle)))
    draw.polygon(points, fill=color)


def _laurel(draw, cx, cy, radius, color, count, scale):
    """Two laurel branches: a stem along a circle from the bottom up each side, with pairs of leaves
    pointing up the stem."""
    start, step = 150, 17
    for side in (-1, 1):
        def point(deg, rr=radius):
            a = math.radians(deg)
            return cx - side * rr * math.sin(a), cy + rr * math.cos(a)
        stem = [point(start - k) for k in range(0, count * step + 1, 2)]
        draw.line(stem, fill=color, width=max(2, int(3 * scale)), joint="curve")
        for i in range(count):
            deg = start - 6 - i * step
            a = math.radians(deg)
            # direction along the stem towards the top
            tx, ty = side * math.cos(a), math.sin(a)
            heading = math.atan2(ty, tx)
            for offset in (-1, 1):
                px, py = point(deg, radius + offset * 11 * scale)
                _leaf(draw, px, py, heading + offset * side * math.radians(-32), 34 * scale, 13 * scale, color)


def _hex_avatar(img, avatar, center, r, fallback_color, name):
    """Avatar cropped to a hexagon; without one, a tinted hexagon with the first letter of the name."""
    size = max(2, int(r * 2))
    if avatar is None:
        tile = Image.new("RGB", (size, size), mix(BG, fallback_color, 0.35))
        text(ImageDraw.Draw(tile), (size / 2, size / 2), (name or "?")[:1].upper(), font("Bold", int(size * 0.5)),
             TXT, "mm")
    else:
        tile = avatar.convert("RGBA").resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).polygon(hexagon(size * 2, size * 2, size * 2), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    if tile.mode == "RGBA":
        mask = Image.composite(mask, Image.new("L", (size, size), 0), tile.split()[3])
    img.paste(tile.convert("RGB"), (int(center[0] - r), int(center[1] - r)), mask)


def emblem(img, avatar, name, level, tier, center, r):
    """The rank emblem: avatar in a hexagon, ornaments by rank, the level medal on its bottom edge."""
    cx, cy = center
    color = tier["color"]
    draw = ImageDraw.Draw(img)
    scale = r / 125
    if tier["min_level"] >= LAUREL_FROM:
        _laurel(draw, cx, cy + 10 * scale, r + 34 * scale, mix(BG, color, 0.8),
                6 if tier["min_level"] >= CROWN_FROM else 4, scale)
    if tier["min_level"] >= FRAME_FROM:
        draw.polygon(hexagon(cx, cy, r + 18 * scale), fill=mix(BG, color, 0.35))
        draw.polygon(hexagon(cx, cy, r + 10 * scale), fill=BG)
    draw.polygon(hexagon(cx, cy, r), fill=color)
    _hex_avatar(img, avatar, (cx, cy), r - 12 * scale, color, name)
    draw = ImageDraw.Draw(img)
    if tier["min_level"] >= CROWN_FROM:
        tx, ty, w = cx, cy - r - 30 * scale, 40 * scale
        draw.polygon([(tx - w, ty + 22 * scale), (tx - w, ty - 8 * scale), (tx - w / 2, ty + 8 * scale),
                      (tx, ty - 18 * scale), (tx + w / 2, ty + 8 * scale), (tx + w, ty - 8 * scale),
                      (tx + w, ty + 22 * scale)], fill=color)
    level_medal(draw, cx, cy + r + 3 * scale, level, color, 54 * scale)
    return draw


def level_medal(draw, cx, cy, level, color, r=54):
    """The level as a badge of its own: double hexagonal frame, the number and a small LVL."""
    draw.polygon(hexagon(cx, cy, r, rotation=0), fill=BG)
    draw.polygon(hexagon(cx, cy, r * 0.89, rotation=0), fill=color)
    draw.polygon(hexagon(cx, cy, r * 0.78, rotation=0), fill=mix(BG, color, 0.25))
    draw.polygon(hexagon(cx, cy, r * 0.67, rotation=0), outline=mix(BG, color, 0.6), width=1)
    value = str(level)
    size = r * (0.63 if len(value) < 3 else 0.5)
    text(draw, (cx, cy - r * 0.11), value, font("Bold", max(10, int(size))), TXT, "mm")
    if r >= 30:
        text(draw, (cx, cy + r * 0.37), "LVL", font("Bold", max(9, int(r * 0.22))), color, "mm")


def corner_note(draw, width, height, note):
    """The date of the last reset in small print in the bottom-right corner."""
    if note:
        text(draw, (width - 24, height - 16), note, font("Medium", 14), GREY, "rs")


def rank_title(draw, cx, cy, name, color, size=34, wings=86):
    """Spaced rank name between two thin lines with diamonds."""
    title = " ".join(name.upper())
    title_font = nick_font(size)
    width = draw.textlength(title, font=title_font)
    text(draw, (cx, cy), title, title_font, color, "mm")
    for side in (-1, 1):
        x0 = cx + side * (width / 2 + size * 0.7)
        x1 = x0 + side * wings
        draw.line((x0, cy, x1, cy), fill=mix(BG, color, 0.6), width=2)
        d = size * 0.18
        draw.polygon([(x0, cy - d), (x0 + side * d, cy), (x0, cy + d), (x0 - side * d, cy)], fill=color)


# --- cards ---------------------------------------------------------------------------------------------------
def render_levelup(*, name, avatar, old_level, level, tier, new_tier, xp_into, xp_needed):
    """Announcement card posted on the ranks channel. avatar: PIL image or None; tier/new_tier: dicts with
    name, color and min_level; new_tier is set only when the level-up also crossed into a new rank."""
    width, height = 900, 630
    color = tier["color"]
    img = glow(Image.new("RGB", (width, height), BG), color, (width // 2, 200), 250)
    cx = width // 2
    draw = emblem(img, avatar, name, level, tier, (cx, 190), 125)
    rank_title(draw, cx, 410, tier["name"], color)
    name_font = fit_font(draw, name, nick_font, 40, width - 160, 22)
    nick_text(draw, (cx, 475), name, name_font, TXT)
    text(draw, (cx, 513), "odblokowuje nową rangę" if new_tier else f"awans z LVL {old_level}", font("Medium", 21),
         color if new_tier else MUTED, "mm")
    xp_bar(draw, 190, 550, width - 380, 9, xp_into / xp_needed if xp_needed else 0, color)
    text(draw, (cx, 585), f"{fmt(xp_into)} / {fmt(xp_needed)} XP do LVL {level + 1}", font("Medium", 18), MUTED, "mm")
    return finish(img)


def render_profile(*, name, role_color, avatar, level, tier, next_tier, xp_total, xp_into, xp_needed,
                   rank, total, sources, tiers, stamp):
    """/level card: the emblem on top, progress, place and XP sources, and the ladder of all ranks.

    avatar: PIL image or None. sources: list of (label, value_text, color). tiers: dicts with name, color, min_level."""
    width, height = 1000, 1010
    color = tier["color"]
    img = glow(Image.new("RGB", (width, height), BG), color, (width // 2, 200), 280)
    draw = ImageDraw.Draw(img)
    cx = width // 2
    text(draw, (40, 44), "POZIOM KONTA", font("Bold", 20), MUTED, "lm")

    draw = emblem(img, avatar, name, level, tier, (cx, 200), 125)
    rank_title(draw, cx, 420, tier["name"], color)
    name_font = fit_font(draw, name, nick_font, 44, width - 160, 22)
    nick_text(draw, (cx, 483), name, name_font, role_color or TXT)

    # progress
    bx, bw = 120, width - 240
    xp_bar(draw, bx, 535, bw, 12, xp_into / xp_needed if xp_needed else 0, color)
    text(draw, (bx, 572), f"{fmt(xp_into)} / {fmt(xp_needed)} XP", font("SemiBold", 20), TXT, "lm")
    text(draw, (bx + bw, 572), f"brakuje {fmt(xp_needed - xp_into)} XP do LVL {level + 1}", font("Medium", 20),
         MUTED, "rm")

    # stats: place, total XP and the sources
    tiles = [("MIEJSCE", f"#{rank}" if rank else "—", MEDALS.get(rank, TXT) if rank else MUTED,
              f"z {total}" if rank else ""),
             ("XP ŁĄCZNIE", short(xp_total), TXT, "")]
    tiles += [(label.upper(), value, TXT, "") for label, value, _ in sources]
    tiles = tiles[:5]
    gap, ty, th = 14, 620, 112
    tw = (width - 80 - gap * (len(tiles) - 1)) / len(tiles)
    for i, (label, value, value_color, sub) in enumerate(tiles):
        x = 40 + i * (tw + gap)
        draw.rounded_rectangle((x, ty, x + tw, ty + th), 14, fill=PANEL)
        label_font = fit_font(draw, label, lambda s: font("Bold", s), 15, tw - 24, 10)
        text(draw, (x + tw / 2, ty + 30), label, label_font, MUTED, "mm")
        value_font = fit_font(draw, value, lambda s: font("Bold", s), 32, tw - 24, 16)
        text(draw, (x + tw / 2, ty + 70), value, value_font, value_color, "mm")
        if sub:
            text(draw, (x + tw / 2, ty + 97), sub, font("Medium", 15), MUTED, "mm")

    # ladder of all ranks as small emblems
    ly = 770
    draw.rounded_rectangle((40, ly, width - 40, height - 40), 16, fill=PANEL)
    text(draw, (68, ly + 36), "RANGI", font("Bold", 18), MUTED, "lm")
    hint = (f"następna: {next_tier['name']} od LVL {next_tier['min_level']}" if next_tier else "najwyższa ranga!")
    text(draw, (width - 68, ly + 36), hint, font("SemiBold", 18), next_tier["color"] if next_tier else color, "rm")
    slot = (width - 80 - 40) / len(tiers)
    for i, t in enumerate(tiers):
        sx = 60 + slot * i + slot / 2
        reached = level >= t["min_level"]
        current = t["name"] == tier["name"]
        tc = t["color"] if reached else mix(PANEL, t["color"], 0.3)
        r = 34 if current else 28
        if current:
            draw.polygon(hexagon(sx, ly + 110, r + 7), fill=mix(PANEL, t["color"], 0.4))
            draw.polygon(hexagon(sx, ly + 110, r + 3), fill=PANEL)
        draw.polygon(hexagon(sx, ly + 110, r), fill=tc)
        draw.polygon(hexagon(sx, ly + 110, r * 0.78), fill=mix(PANEL, t["color"], 0.25 if reached else 0.08))
        text(draw, (sx, ly + 110), str(t["min_level"]), font("Bold", 20), TXT if reached else GREY, "mm")
        label_font = fit_font(draw, t["name"].upper(), lambda s: font("Bold", s), 15, slot - 10, 10)
        text(draw, (sx, ly + 170), t["name"].upper(), label_font, t["color"] if reached else GREY, "mm")
    corner_note(draw, width, height, stamp)
    return finish(img)


def _leader_row(img, draw, row, x0, y, x1, row_h):
    color = row["tier"]["color"]
    medal = MEDALS.get(row["place"])
    draw.rounded_rectangle((x0, y, x1, y + row_h), 16, fill=mix(PANEL, color, 0.22 if row["is_self"] else 0.08))
    if row["is_self"]:
        draw.rounded_rectangle((x0, y, x1, y + row_h), 16, outline=mix(BG, color, 0.8), width=2)
    mid = y + row_h / 2
    text(draw, (x0 + 46, mid), f"#{row['place']}", font("Bold", 32), medal or MUTED, "mm")
    hx = x0 + 132
    draw.polygon(hexagon(hx, mid - 4, 42), fill=medal or color)
    _hex_avatar(img, row["avatar"], (hx, mid - 4), 37, color, row["name"])
    draw = ImageDraw.Draw(img)
    level_medal(draw, hx + 36, mid + 26, row["level"], color, 25)
    tx = x0 + 204
    right = x1 - 28
    level_text = f"LVL {row['level']}"
    level_font = font("Bold", 34)
    level_w = draw.textlength(level_text, font=level_font)
    name_font = fit_font(draw, row["name"], nick_font, 32, right - level_w - 24 - tx, 16)
    nick_text(draw, (tx, mid - 22), row["name"], name_font, TXT, "l")
    text(draw, (right, mid - 22), level_text, level_font, TXT, "rm")
    # rank and xp, then a thick bar with the share to the next level
    text(draw, (tx, mid + 12), " ".join(row["tier"]["name"].upper()), nick_font(18), color, "lm")
    text(draw, (right, mid + 12), f"{short(row['xp_total'])} XP", font("SemiBold", 19), MUTED, "rm")
    xp_bar(draw, tx, mid + 32, right - tx, 10, row["share"], color)
    return draw


def render_leaderboard(rows, self_row, stamp):
    """Two columns (places 1-5 left, 6-10 right): Discord shows a wide picture much larger than a tall one.
    rows: list of dicts with place, name, avatar, level, tier, xp_total, share, is_self.
    self_row: the caller's row when outside the shown top (drawn full width below), else None."""
    width, row_h, gap, top = 1600, 112, 14, 118
    per_column = max(1, (len(rows) + 1) // 2)
    height = top + per_column * (row_h + gap) - gap + (row_h + gap + 20 if self_row else 0) + 70
    accent = GOLD
    img = glow(Image.new("RGB", (width, height), BG), accent, (width // 2, 0), 320, 45)
    draw = ImageDraw.Draw(img)
    rank_title(draw, width // 2, 60, "Ranking poziomów", accent, size=32, wings=140)

    col_w = (width - 80 - 24) / 2
    for i, row in enumerate(rows):
        column, slot = divmod(i, per_column)
        x0 = 40 + column * (col_w + 24)
        draw = _leader_row(img, draw, row, x0, top + slot * (row_h + gap), x0 + col_w, row_h)
    if self_row:
        y = top + per_column * (row_h + gap) + 6
        text(draw, (width / 2, y + 2), "· · ·", font("Bold", 24), GREY, "mm")
        x0 = 40 + (col_w + 24) / 2
        draw = _leader_row(img, draw, self_row, x0, y + 20, x0 + col_w, row_h)
    text(draw, (width // 2, height - 34), "/level nick: karta osoby  ·  awanse na kanale z rangami",
         font("Medium", 19), GREY, "mm")
    corner_note(draw, width, height, stamp)
    return finish(img)
