"""/ranking cards (server activity: voice time and messages) in the badge style of the level cards."""
from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import GREEN, GREY, MUTED, TXT, finish, font, text
from faceit.profile_card import mix

VOICE = (88, 166, 255)
MSG = (163, 113, 247)
GOLD, SILVER, BRONZE = (255, 200, 87), (192, 202, 216), (205, 127, 50)
SELF = GREEN
MEDALS = {1: GOLD, 2: SILVER, 3: BRONZE}


def fit_font(draw, value, make, size, max_width, min_size=16):
    while size > min_size and draw.textlength(value, font=make(size)) > max_width:
        size -= 2
    return make(size)


def _badge_style():
    # imported lazily: commands.levels_card imports this module for the medal colours
    from commands import levels_card
    return levels_card


def _podium(img, draw, column, x, y, width):
    """Places 1-3 as hexagonal badges: #1 in the middle, bigger and higher."""
    lc = _badge_style()
    data, accent = column["data"], column["accent"]
    slot_w = width / 3
    for place, slot in ((2, 0), (1, 1), (3, 2)):
        if place > len(data):
            continue
        uid, value = data[place - 1]
        medal = MEDALS[place]
        is_self = uid == column["self"]
        cx = x + slot_w * slot + slot_w / 2
        r = 74 if place == 1 else 58
        cy = y + (92 if place == 1 else 112)
        if place == 1:
            img.paste(lc.glow(img, medal, (int(cx), int(cy)), 120, 50))
            draw = ImageDraw.Draw(img)
        draw.polygon(lc.hexagon(cx, cy, r + 8), fill=mix(lc.BG, medal, 0.35))
        draw.polygon(lc.hexagon(cx, cy, r + 4), fill=lc.BG)
        draw.polygon(lc.hexagon(cx, cy, r), fill=SELF if is_self else medal)
        lc._hex_avatar(img, column["avatars"].get(uid), (cx, cy), r - 7, accent, column["names"].get(uid, "?"))
        draw = ImageDraw.Draw(img)
        mr = 26 if place == 1 else 22
        draw.polygon(lc.hexagon(cx, cy + r, mr, rotation=0), fill=lc.BG)
        draw.polygon(lc.hexagon(cx, cy + r, mr * 0.86, rotation=0), fill=medal)
        text(draw, (cx, cy + r), str(place), font("Bold", int(mr * 0.95)), lc.BG, "mm")
        name = column["names"].get(uid, "?")
        nf = fit_font(draw, name, lambda s: font("Bold", s), 28 if place == 1 else 24, slot_w - 16, 14)
        ny = cy + r + mr + 26
        text(draw, (cx, ny), name, nf, SELF if is_self else TXT, "mm")
        text(draw, (cx, ny + 32), column["format"](value), font("Bold", 24 if place == 1 else 20), accent, "mm")
    return y + 300


def _list_row(img, draw, column, place, uid, value, x, y, width, highlight=False):
    lc = _badge_style()
    accent = column["accent"]
    h = 76
    color = SELF if highlight else accent
    draw.rounded_rectangle((x, y, x + width, y + h), 14, fill=mix(lc.PANEL, color, 0.2 if highlight else 0.07))
    if highlight:
        draw.rounded_rectangle((x, y, x + width, y + h), 14, outline=mix(lc.BG, SELF, 0.8), width=2)
    mid = y + h / 2
    text(draw, (x + 38, mid), f"#{place}", font("Bold", 26), SELF if highlight else MUTED, "mm")
    hx = x + 104
    draw.polygon(lc.hexagon(hx, mid, 30), fill=color if highlight else mix(lc.PANEL, accent, 0.6))
    lc._hex_avatar(img, column["avatars"].get(uid), (hx, mid), 26, accent, column["names"].get(uid, "?"))
    draw = ImageDraw.Draw(img)
    value_str = column["format"](value)
    vw = draw.textlength(value_str, font=font("Bold", 26))
    name = column["names"].get(uid, "?")
    nf = fit_font(draw, name, lambda s: font("Bold", s), 26, width - 150 - vw - 40, 14)
    text(draw, (x + 148, mid - 12), name, nf, SELF if highlight else TXT, "lm")
    text(draw, (x + width - 22, mid - 12), value_str, font("Bold", 26), TXT, "rm")
    leader = column["data"][0][1] if column["data"] else 0
    lc.xp_bar(draw, x + 148, mid + 16, width - 148 - 22, 8, value / leader if leader else 0, color)
    return y + h


def _column(img, draw, column, x, y, width, height):
    lc = _badge_style()
    accent = column["accent"]
    draw.rounded_rectangle((x, y, x + width, y + height), 18, fill=lc.PANEL)
    lc.rank_title(draw, x + width / 2, y + 44, column["title"], accent, size=26, wings=70)
    if column.get("total"):
        text(draw, (x + width / 2, y + 80), column["total"], font("Medium", 18), MUTED, "mm")
    data = column["data"]
    if not data:
        text(draw, (x + width / 2, y + height / 2), "Brak danych", font("SemiBold", 28), MUTED, "mm")
        return
    bottom = _podium(img, draw, column, x + 20, y + 110, width - 40) + 14
    draw = ImageDraw.Draw(img)
    for place in range(4, len(data) + 1):
        uid, value = data[place - 1]
        bottom = _list_row(img, draw, column, place, uid, value, x + 20, bottom, width - 40,
                           uid == column["self"]) + 10
    if column.get("self_rank"):
        rank, value = column["self_rank"]
        text(draw, (x + width / 2, bottom + 10), "· · ·", font("Bold", 22), GREY, "mm")
        _list_row(img, draw, column, rank, column["self"], value, x + 20, bottom + 26, width - 40, True)


def render_ranking(columns, reset_label, stamp):
    """columns: two dicts with title, accent, data (top N (uid, value)), format, names, avatars, self,
    self_rank ((place, value) when the caller is outside the top) and an optional total label."""
    lc = _badge_style()
    has_self = any(c.get("self_rank") for c in columns)
    rows = max(0, max(len(c["data"]) for c in columns) - 3)
    col_h = 110 + 300 + 14 + rows * 86 + (112 if has_self else 0) + 16
    width = 1600
    height = 140 + col_h + 70
    img = Image.new("RGB", (width, height), lc.BG)
    img = lc.glow(img, VOICE, (width // 4, 60), 320, 40)
    img = lc.glow(img, MSG, (3 * width // 4, 60), 320, 40)
    draw = ImageDraw.Draw(img)
    lc.rank_title(draw, width // 2, 56, "Ranking aktywności", TXT, size=32, wings=140)
    text(draw, (width // 2, 100), f"{stamp}  ·  {reset_label}", font("Medium", 19), MUTED, "mm")
    gap = 24
    col_w = (width - 80 - gap) // 2
    for i, column in enumerate(columns):
        _column(img, draw, column, 40 + i * (col_w + gap), 130, col_w, col_h)
        draw = ImageDraw.Draw(img)
    text(draw, (width // 2, height - 34), "Twoje miejsce jest zaznaczone na zielono  ·  /ranking nick: karta osoby",
         font("Medium", 19), GREY, "mm")
    return finish(img)


def render_user(*, name, role_color, avatar, tiles, stamp, reset_label, live=False):
    """Personal /ranking card in the badge style: the person's emblem on top, a tile per activity below.

    avatar: PIL image or None. tiles: dicts with label, accent, value, rank (place or None), total, share,
    gap_text, last_label, last_value."""
    lc = _badge_style()
    width, height = 1000, 900
    color = role_color or VOICE
    img = Image.new("RGB", (width, height), lc.BG)
    img = lc.glow(img, VOICE, (width // 2 - 160, 190), 260, 45)
    img = lc.glow(img, MSG, (width // 2 + 160, 190), 260, 45)
    draw = ImageDraw.Draw(img)
    text(draw, (40, 44), "RANKING AKTYWNOŚCI", font("Bold", 20), MUTED, "lm")
    text(draw, (width - 40, 44), stamp, font("SemiBold", 18), MUTED, "rm")

    cx, cy, r = width // 2, 205, 120
    draw.polygon(lc.hexagon(cx, cy, r + 18), fill=mix(lc.BG, color, 0.35))
    draw.polygon(lc.hexagon(cx, cy, r + 10), fill=lc.BG)
    draw.polygon(lc.hexagon(cx, cy, r), fill=color)
    lc._hex_avatar(img, avatar, (cx, cy), r - 12, color, name)
    draw = ImageDraw.Draw(img)
    if live:
        label = "TERAZ NA GŁOSOWYM"
        lw = draw.textlength(label, font=font("Bold", 18)) + 46
        draw.rounded_rectangle((cx - lw / 2, cy + r - 6, cx + lw / 2, cy + r + 30), 18, fill=GREEN, outline=lc.BG,
                               width=4)
        draw.ellipse((cx - lw / 2 + 16, cy + r + 6, cx - lw / 2 + 28, cy + r + 18), fill=lc.BG)
        text(draw, (cx + 10, cy + r + 12), label, font("Bold", 18), lc.BG, "mm")
    nf = fit_font(draw, name, lambda s: font("Bold", s), 46, width - 160, 22)
    text(draw, (cx, 405), name, nf, role_color or TXT, "mm")
    text(draw, (cx, 445), f"aktywność od ostatniego resetu  ·  {reset_label}", font("Medium", 19), MUTED, "mm")

    gap, ty, th = 24, 490, 370
    tw = (width - 80 - gap) / 2
    for i, tile in enumerate(tiles):
        tx = 40 + i * (tw + gap)
        accent = tile["accent"]
        draw.rounded_rectangle((tx, ty, tx + tw, ty + th), 18, fill=mix(lc.PANEL, accent, 0.06))
        lc.rank_title(draw, tx + tw / 2, ty + 42, tile["label"], accent, size=20, wings=40)
        place = tile["rank"]
        medal = MEDALS.get(place)
        mx, my = tx + tw / 2, ty + 120
        if place:
            pc = medal or accent
            draw.polygon(lc.hexagon(mx, my, 46, rotation=0), fill=lc.BG)
            draw.polygon(lc.hexagon(mx, my, 41, rotation=0), fill=pc)
            draw.polygon(lc.hexagon(mx, my, 35, rotation=0), fill=mix(lc.BG, pc, 0.25))
            place_text = f"#{place}"
            text(draw, (mx, my - 6), place_text, font("Bold", 30 if len(place_text) < 4 else 24), TXT, "mm")
            text(draw, (mx, my + 22), f"z {tile['total']}", font("Bold", 12), pc, "mm")
        else:
            text(draw, (mx, my), "—", font("Bold", 40), MUTED, "mm")
        vf = fit_font(draw, tile["value"], lambda s: font("Bold", s), 52, tw - 60, 24)
        text(draw, (mx, ty + 210), tile["value"], vf, TXT, "mm")
        lc.xp_bar(draw, tx + 30, ty + 250, tw - 60, 10, tile.get("share") or 0, accent)
        text(draw, (mx, ty + 284), tile["gap_text"], font("SemiBold", 19), (200, 206, 216), "mm")
        lv = tile["last_value"]
        text(draw, (mx, ty + 326), f"{tile['last_label']}: ", font("Medium", 17), MUTED, "mm")
        text(draw, (mx, ty + 350), lv, font("Bold", 19), GREEN if lv.startswith("Teraz") else TXT, "mm")
    return finish(img)


def circle_from(image, size=256):
    """RGBA circle from any PIL image (for the ranking avatars)."""
    image = ImageOps.fit(image.convert("RGB"), (size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(image, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out
