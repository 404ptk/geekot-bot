"""Level cards: level-up announcement, personal /level card and the /toplvl leaderboard."""
import math

from PIL import Image, ImageDraw, ImageFilter

from commands.ranking_card import GOLD, SILVER, BRONZE, fit_font, ring_avatar
from faceit.last_card import (
    BG, GREY, LEFT_W, MUTED, PANEL, PANEL2, TRACK, TXT, WIDE_W,
    atmosphere, avatar_panel, finish, font, nick_font, text,
)
from faceit.profile_card import mix

MEDALS = {1: GOLD, 2: SILVER, 3: BRONZE}


def hexagon(cx, cy, r, rotation=30):
    return [(cx + r * math.cos(math.radians(60 * i + rotation)), cy + r * math.sin(math.radians(60 * i + rotation)))
            for i in range(6)]


def level_badge(img, level, center, radius, color):
    """Glowing hexagon with the level number, coloured by tier."""
    cx, cy = center
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(hexagon(cx, cy, radius * 1.15), fill=color + (120,))
    glow = glow.filter(ImageFilter.GaussianBlur(radius * 0.35))
    base = img.convert("RGBA")
    base.alpha_composite(glow)
    img.paste(base.convert("RGB"))
    draw = ImageDraw.Draw(img)
    draw.polygon(hexagon(cx, cy, radius), fill=color)
    draw.polygon(hexagon(cx, cy, radius * 0.86), fill=mix(BG, color, 0.22))
    value = str(level)
    size = int(radius * (0.95 if len(value) < 3 else 0.72) * (1 if radius >= 45 else 1.1))
    text(draw, (cx + 3, cy + 3), value, nick_font(size), (0, 0, 0), "mm")
    text(draw, (cx, cy), value, nick_font(size), TXT, "mm")
    if radius >= 45:
        text(draw, (cx, cy + radius * 0.62), "LVL", font("Bold", max(12, int(radius * 0.2))), color, "mm")


def xp_bar(draw, x, y, width, height, share, color):
    draw.rounded_rectangle((x, y, x + width, y + height), height // 2, fill=TRACK)
    if share > 0:
        filled = max(height, int(width * min(1.0, share)))
        draw.rounded_rectangle((x, y, x + filled, y + height), height // 2, fill=color)
        draw.rounded_rectangle((x, y, x + filled, y + height // 2), height // 4, fill=mix(color, (255, 255, 255), 0.25))


def fmt(value):
    return f"{int(value):,}".replace(",", " ")


def render_levelup(*, name, avatar, old_level, level, tier, new_tier, xp_into, xp_needed):
    """Announcement card posted on the ranks channel. tier/new_tier: dicts with name and color;
    new_tier is set only when the level-up also crossed into a new rank."""
    width, height = 1600, 560
    accent = tier["color"]
    img = atmosphere((width, height), accent, seed=7)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, width, 6), fill=accent)

    # rays behind the avatar
    rays = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rays)
    cx, cy = 300, height // 2 + 10
    for i in range(16):
        a0, a1 = math.radians(i * 22.5), math.radians(i * 22.5 + 9)
        rd.polygon([(cx, cy), (cx + 900 * math.cos(a0), cy + 900 * math.sin(a0)),
                    (cx + 900 * math.cos(a1), cy + 900 * math.sin(a1))], fill=accent + (26,))
    rays = rays.filter(ImageFilter.GaussianBlur(6))
    base = img.convert("RGBA")
    base.alpha_composite(rays)
    img = base.convert("RGB")
    draw = ImageDraw.Draw(img)

    ring_avatar(img, avatar, (cx, cy), 300, accent, 10)
    level_badge(img, level, (cx + 128, cy + 112), 62, accent)
    draw = ImageDraw.Draw(img)

    x = 600
    label = "NOWA RANGA!" if new_tier else "AWANS!"
    text(draw, (x + 4, 120 + 4), label, nick_font(92), (0, 0, 0), "lm")
    text(draw, (x, 120), label, nick_font(92), accent, "lm")
    nf = fit_font(draw, name, nick_font, 58, width - x - 60, 30)
    text(draw, (x, 210), name, nf, TXT, "lm")

    lv_font = nick_font(70)
    text(draw, (x, 300), f"LVL {old_level}", lv_font, MUTED, "lm")
    ax = x + draw.textlength(f"LVL {old_level}", font=lv_font) + 30
    draw.polygon([(ax, 280), (ax + 34, 300), (ax, 320)], fill=accent)
    text(draw, (ax + 64, 300), f"LVL {level}", lv_font, TXT, "lm")

    pill = tier["name"].upper()
    pw = draw.textlength(pill, font=font("Bold", 26)) + 48
    tx = ax + 64 + draw.textlength(f"LVL {level}", font=lv_font) + 34
    draw.rounded_rectangle((tx, 278, tx + pw, 322), 22, fill=mix(PANEL, accent, 0.35), outline=accent, width=2)
    text(draw, (tx + pw / 2, 300), pill, font("Bold", 26), TXT, "mm")

    bw = width - x - 80
    xp_bar(draw, x, 380, bw, 22, xp_into / xp_needed if xp_needed else 0, accent)
    text(draw, (x, 432), f"{fmt(xp_into)} / {fmt(xp_needed)} XP do LVL {level + 1}", font("SemiBold", 24),
         (200, 206, 216), "lm")
    footer = (f"Odblokowano rangę {new_tier['name']}" if new_tier else "Pisz na czacie i siedź na głosowych, żeby awansować")
    text(draw, (x, 490), footer, font("Medium", 21), MUTED, "lm")
    text(draw, (width - 40, 490), "/level  ·  /toplvl", font("Medium", 21), GREY, "rm")
    return finish(img, accent)


def render_profile(*, name, role_color, avatar, level, tier, next_tier, xp_total, xp_into, xp_needed,
                   rank, total, sources, tiers, stamp):
    """/level card: big photo left, level badge, XP progress, rank ladder and XP sources on the right.

    sources: list of (label, value_text, color). tiers: list of dicts with name, color, min_level."""
    height = 640
    accent = tier["color"]
    img = atmosphere((WIDE_W, height), accent, seed=17)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=accent)

    img.paste(avatar_panel(avatar, name, (LEFT_W, height - 6)), (0, 6))
    draw.rectangle((LEFT_W - 6, 6, LEFT_W, height), fill=role_color or accent)
    nf = fit_font(draw, name, nick_font, 64, LEFT_W - 60, 30)
    text(draw, (27, height - 70 + 3), name, nf, (0, 0, 0), "ls")
    text(draw, (24, height - 70), name, nf, TXT, "ls")
    text(draw, (26, height - 34), f"ranga: {tier['name']}", font("SemiBold", 22), accent, "lm")

    rx = LEFT_W + 40
    text(draw, (rx, 74), "POZIOM", nick_font(50), TXT, "lm")
    text(draw, (rx + draw.textlength("POZIOM ", font=nick_font(50)), 74), "KONTA", nick_font(50), accent, "lm")
    text(draw, (WIDE_W - 40, 64), stamp, font("SemiBold", 20), TXT, "rm")
    text(draw, (WIDE_W - 40, 92), "XP nie resetuje się razem z /ranking", font("Medium", 18), MUTED, "rm")

    # main tile
    ty, th = 130, 250
    tw = WIDE_W - rx - 40
    draw.rounded_rectangle((rx, ty, rx + tw, ty + th), 16, fill=PANEL)
    draw.rounded_rectangle((rx, ty, rx + tw, ty + 6), 3, fill=accent)
    level_badge(img, level, (rx + 130, ty + th // 2 + 4), 92, accent)
    draw = ImageDraw.Draw(img)
    bx = rx + 270
    text(draw, (bx, ty + 58), tier["name"].upper(), nick_font(46), accent, "lm")
    text(draw, (bx, ty + 108), f"{fmt(xp_total)} XP łącznie", font("SemiBold", 26), TXT, "lm")
    medal = MEDALS.get(rank, TXT)
    text(draw, (rx + tw - 30, ty + 62), f"#{rank}" if rank else "—", nick_font(64), medal if rank else MUTED, "rm")
    if rank:
        text(draw, (rx + tw - 30, ty + 108), f"z {total}", font("Medium", 20), MUTED, "rm")
    xp_bar(draw, bx, ty + 152, tw - (bx - rx) - 30, 20, xp_into / xp_needed if xp_needed else 0, accent)
    text(draw, (bx, ty + 205), f"{fmt(xp_into)} / {fmt(xp_needed)} XP", font("Bold", 24), TXT, "lm")
    text(draw, (rx + tw - 30, ty + 205), f"brakuje {fmt(xp_needed - xp_into)} XP do LVL {level + 1}",
         font("SemiBold", 21), (200, 206, 216), "rm")

    # rank ladder
    ly, lh = ty + th + 24, height - (ty + th + 24) - 40
    lw = (tw - 24) * 3 // 5
    draw.rounded_rectangle((rx, ly, rx + lw, ly + lh), 16, fill=PANEL)
    text(draw, (rx + 28, ly + 36), "RANGI", font("Bold", 22), MUTED, "lm")
    if next_tier:
        text(draw, (rx + lw - 28, ly + 36), f"następna: {next_tier['name']} od LVL {next_tier['min_level']}",
             font("SemiBold", 20), next_tier["color"], "rm")
    else:
        text(draw, (rx + lw - 28, ly + 36), "najwyższa ranga!", font("SemiBold", 20), accent, "rm")
    seg_w = (lw - 56 - (len(tiers) - 1) * 8) / len(tiers)
    for i, t in enumerate(tiers):
        sx = rx + 28 + i * (seg_w + 8)
        reached = level >= t["min_level"]
        current = t["name"] == tier["name"]
        color = t["color"] if reached else mix(PANEL2, t["color"], 0.25)
        draw.rounded_rectangle((sx, ly + 74, sx + seg_w, ly + 92), 9, fill=color)
        if current:
            draw.rounded_rectangle((sx - 3, ly + 71, sx + seg_w + 3, ly + 95), 12, outline=TXT, width=2)
        nf2 = fit_font(draw, t["name"], lambda s: font("Bold", s), 20, seg_w, 12)
        text(draw, (sx + seg_w / 2, ly + 122), t["name"], nf2, TXT if reached else GREY, "mm")
        text(draw, (sx + seg_w / 2, ly + 150), f"LVL {t['min_level']}+", font("Medium", 16), MUTED, "mm")

    # xp sources
    sx0 = rx + lw + 24
    sw = tw - lw - 24
    draw.rounded_rectangle((sx0, ly, sx0 + sw, ly + lh), 16, fill=PANEL)
    text(draw, (sx0 + 28, ly + 36), "SKĄD XP", font("Bold", 22), MUTED, "lm")
    for i, (label, value, color) in enumerate(sources):
        yy = ly + 82 + i * 48
        draw.ellipse((sx0 + 28, yy - 8, sx0 + 44, yy + 8), fill=color)
        text(draw, (sx0 + 58, yy), label, font("SemiBold", 22), (200, 206, 216), "lm")
        text(draw, (sx0 + sw - 28, yy), value, font("Bold", 24), TXT, "rm")
    return finish(img, accent)


def render_leaderboard(rows, self_row, stamp):
    """rows: list of dicts with place, name, avatar, level, tier, xp_total, share, is_self.
    self_row: the caller's row when outside the shown top, else None."""
    row_h, gap = 84, 12
    shown = rows + ([None, self_row] if self_row else [])
    height = 160 + len(shown) * (row_h + gap) + 70
    width = 1400
    accent = (255, 200, 87)
    img = atmosphere((width, height), accent, seed=29)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, width, 6), fill=accent)
    text(draw, (40, 82), "RANKING", nick_font(60), TXT, "lm")
    text(draw, (40 + draw.textlength("RANKING ", font=nick_font(60)), 82), "LEVELI", nick_font(60), accent, "lm")
    text(draw, (width - 40, 70), stamp, font("SemiBold", 22), TXT, "rm")
    text(draw, (width - 40, 100), "XP za wiadomości i czas na głosowych", font("Medium", 19), MUTED, "rm")

    y = 150
    for row in shown:
        if row is None:
            text(draw, (width / 2, y + 10), "· · ·", font("Bold", 24), GREY, "mm")
            y += 30
            continue
        x0, x1 = 40, width - 40
        color = row["tier"]["color"]
        highlight = row["is_self"]
        medal = MEDALS.get(row["place"])
        draw.rounded_rectangle((x0, y, x1, y + row_h), 14, fill=mix(PANEL2, color, 0.12 if not highlight else 0.22))
        draw.rounded_rectangle((x0, y, x0 + 8, y + row_h), 4, fill=medal or color)
        if highlight:
            draw.rounded_rectangle((x0, y, x1, y + row_h), 14, outline=TXT, width=2)
        text(draw, (x0 + 58, y + row_h / 2), f"#{row['place']}", nick_font(34), medal or MUTED, "mm")
        ring_avatar(img, row["avatar"], (x0 + 146, y + row_h / 2), 58, medal or color, 3)
        level_badge(img, row["level"], (x0 + 236, y + row_h / 2), 34, color)
        draw = ImageDraw.Draw(img)
        nf = fit_font(draw, row["name"], nick_font, 34, 460, 18)
        text(draw, (x0 + 292, y + 30), row["name"], nf, TXT, "lm")
        text(draw, (x0 + 292, y + 62), row["tier"]["name"], font("Bold", 20), color, "lm")
        bx0, bx1 = x0 + 780, x1 - 220
        xp_bar(draw, bx0, y + row_h / 2 - 7, bx1 - bx0, 14, row["share"], color)
        text(draw, (x1 - 24, y + 32), f"{fmt(row['xp_total'])} XP", font("Bold", 26), TXT, "rm")
        text(draw, (x1 - 24, y + 60), f"{int(row['share'] * 100)}% do LVL {row['level'] + 1}",
             font("Medium", 17), MUTED, "rm")
        y += row_h + gap
    text(draw, (width // 2, height - 34), "/level nick: karta osoby  ·  awanse na kanale z rangami",
         font("Medium", 19), GREY, "mm")
    return finish(img)
