"""/ranking cards (server activity: voice time and messages) in the style of the Faceit cards."""
from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import (
    BG, GREEN, GREY, LEFT_W, MUTED, PANEL, PANEL2, TRACK, TXT, WIDE_W,
    atmosphere, avatar_panel, finish, font, nick_font, text,
)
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


def ring_avatar(img, avatar, center, size, color, width=6):
    """Circular avatar with a coloured ring; `avatar` is an RGBA circle image or None."""
    cx, cy = center
    draw = ImageDraw.Draw(img)
    draw.ellipse((cx - size / 2 - width - 3, cy - size / 2 - width - 3, cx + size / 2 + width + 3,
                  cy + size / 2 + width + 3), fill=color)
    draw.ellipse((cx - size / 2 - 3, cy - size / 2 - 3, cx + size / 2 + 3, cy + size / 2 + 3), fill=BG)
    if avatar is not None:
        face = avatar.resize((size, size), Image.LANCZOS)
        img.paste(face, (int(cx - size / 2), int(cy - size / 2)), face)


def draw_podium(img, draw, column, x, y, width):
    """Places 1-3: #1 in the middle and higher, avatars above coloured blocks."""
    data, accent = column["data"], column["accent"]
    slots = [(2, 0), (1, 1), (3, 2)]  # (place, horizontal slot)
    slot_w = (width - 40) / 3
    heights = {1: 172, 2: 140, 3: 116}
    base = y + 400
    for place, slot in slots:
        if place > len(data):
            continue
        uid, value = data[place - 1]
        cx = x + 20 + slot_w * slot + slot_w / 2
        medal = MEDALS[place]
        top = base - heights[place]
        draw.rounded_rectangle((cx - slot_w / 2 + 10, top, cx + slot_w / 2 - 10, base), 12,
                               fill=mix(PANEL2, medal, 0.16))
        draw.rounded_rectangle((cx - slot_w / 2 + 10, top, cx + slot_w / 2 - 10, top + 6), 3, fill=medal)
        text(draw, (cx, top + 44), f"#{place}", nick_font(44 if place == 1 else 36), medal, "mm")
        text(draw, (cx, top + 92), column["format"](value), font("Bold", 26 if place == 1 else 22), TXT, "mm")

        size = 128 if place == 1 else 100
        acy = top - size / 2 - 66
        ring_avatar(img, column["avatars"].get(uid), (cx, acy), size, SELF if uid == column["self"] else medal)
        name = column["names"].get(uid, "?")
        nf = fit_font(draw, name, nick_font, 32 if place == 1 else 28, slot_w - 20, 18)
        text(draw, (cx + 2, top - 26 + 2), name, nf, (0, 0, 0), "mm")
        text(draw, (cx, top - 26), name, nf, SELF if uid == column["self"] else TXT, "mm")
    return base


def draw_row(img, draw, column, place, uid, value, x, y, width, highlight=False):
    accent = column["accent"]
    h = 76
    draw.rounded_rectangle((x, y, x + width, y + h), 12, fill=mix(PANEL2, SELF, 0.14) if highlight else PANEL2)
    if highlight:
        draw.rounded_rectangle((x, y, x + width, y + h), 12, outline=SELF, width=2)
    text(draw, (x + 40, y + h / 2), f"#{place}", font("Bold", 26), SELF if highlight else MUTED, "mm")
    ring_avatar(img, column["avatars"].get(uid), (x + 108, y + h / 2), 50, SELF if highlight else TRACK, 3)
    name = column["names"].get(uid, "?")
    value_str = column["format"](value)
    vw = draw.textlength(value_str, font=font("Bold", 26))
    nf = fit_font(draw, name, nick_font, 30, width - 170 - vw - 40, 16)
    text(draw, (x + 150, y + 30), name, nf, SELF if highlight else TXT, "lm")
    text(draw, (x + width - 22, y + 30), value_str, font("Bold", 26), TXT, "rm")
    leader = column["data"][0][1] if column["data"] else 0
    bx0, bx1 = x + 150, x + width - 22
    draw.rounded_rectangle((bx0, y + 54, bx1, y + 62), 4, fill=TRACK)
    if leader:
        draw.rounded_rectangle((bx0, y + 54, bx0 + max(8, int((bx1 - bx0) * value / leader)), y + 62), 4,
                               fill=SELF if highlight else mix(PANEL2, accent, 0.8))
    return y + h


def draw_column(img, draw, column, x, y, width, height):
    accent = column["accent"]
    draw.rounded_rectangle((x, y, x + width, y + height), 16, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=accent)
    text(draw, (x + 28, y + 48), column["title"], nick_font(40), TXT, "lm")
    total = column.get("total")
    if total:
        text(draw, (x + width - 28, y + 48), total, font("SemiBold", 20), MUTED, "rm")
    data = column["data"]
    if not data:
        text(draw, (x + width / 2, y + height / 2), "Brak danych", font("SemiBold", 28), MUTED, "mm")
        return
    bottom = draw_podium(img, draw, column, x, y + 90, width) + 22
    for place in range(4, len(data) + 1):
        uid, value = data[place - 1]
        bottom = draw_row(img, draw, column, place, uid, value, x + 20, bottom, width - 40,
                          uid == column["self"]) + 10
    if column.get("self_rank"):
        rank, value = column["self_rank"]
        text(draw, (x + width / 2, bottom + 12), "· · ·", font("Bold", 22), GREY, "mm")
        draw_row(img, draw, column, rank, column["self"], value, x + 20, bottom + 30, width - 40, True)


def render_ranking(columns, reset_label, stamp):
    """columns: two dicts with title, accent, data (top N (uid, value)), format, names, avatars, self,
    self_rank ((place, value) when the caller is outside the top) and an optional total label."""
    has_self = any(c.get("self_rank") for c in columns)
    rows = max(0, max(len(c["data"]) for c in columns) - 3)
    col_h = 90 + 400 + 22 + rows * 86 + (116 if has_self else 0) + 20
    height = 28 + 110 + col_h + 70
    img = atmosphere((WIDE_W, height), VOICE, seed=41)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=VOICE)
    draw.rectangle((WIDE_W // 2, 0, WIDE_W, 6), fill=MSG)

    text(draw, (40, 82), "RANKING", nick_font(60), TXT, "lm")
    text(draw, (40 + draw.textlength("RANKING ", font=nick_font(60)), 82), "AKTYWNOŚCI", nick_font(60), VOICE, "lm")
    text(draw, (WIDE_W - 40, 70), stamp, font("SemiBold", 22), TXT, "rm")
    text(draw, (WIDE_W - 40, 100), reset_label, font("Medium", 19), MUTED, "rm")

    gap = 28
    width = (WIDE_W - 2 * 40 - gap) // 2
    for i, column in enumerate(columns):
        draw_column(img, draw, column, 40 + i * (width + gap), 138, width, col_h)
    text(draw, (WIDE_W // 2, height - 34), "Twoje miejsce jest zaznaczone na zielono  ·  /ranking nick: karta osoby",
         font("Medium", 19), GREY, "mm")
    return finish(img)  # no panel overlay: it starts at LEFT_W, which would cut the voice column in half


def render_user(*, name, role_color, avatar, tiles, stamp, reset_label, live=False):
    """Personal card: big photo on the left like /last, two activity tiles on the right.

    tiles: dicts with label, accent, value, rank (place or None), total, gap_text, last_label, last_value."""
    height = 640
    img = atmosphere((WIDE_W, height), VOICE, seed=43)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=VOICE)
    draw.rectangle((WIDE_W // 2, 0, WIDE_W, 6), fill=MSG)

    photo = avatar_panel(avatar, name, (LEFT_W, height - 6))
    img.paste(photo, (0, 6))
    color = role_color or TXT
    draw.rectangle((LEFT_W - 6, 6, LEFT_W, height), fill=color)
    nf = fit_font(draw, name, nick_font, 64, LEFT_W - 60, 30)
    text(draw, (27, height - 70 + 3), name, nf, (0, 0, 0), "ls")
    text(draw, (24, height - 70), name, nf, TXT, "ls")
    text(draw, (26, height - 34), "aktywność od ostatniego resetu", font("SemiBold", 22), MUTED, "lm")
    if live:
        label = "TERAZ NA GŁOSOWYM"
        lw = draw.textlength(label, font=font("Bold", 20)) + 52
        draw.rounded_rectangle((24, 28, 24 + lw, 66), 19, fill=mix(PANEL, GREEN, 0.5), outline=GREEN, width=2)
        draw.ellipse((40, 40, 54, 54), fill=TXT)
        text(draw, (62, 47), label, font("Bold", 20), TXT, "lm")

    rx = LEFT_W + 40
    text(draw, (rx, 74), "RANKING", nick_font(50), TXT, "lm")
    text(draw, (rx + draw.textlength("RANKING ", font=nick_font(50)), 74), "AKTYWNOŚCI", nick_font(50), VOICE, "lm")
    text(draw, (WIDE_W - 40, 64), stamp, font("SemiBold", 20), TXT, "rm")
    text(draw, (WIDE_W - 40, 92), reset_label, font("Medium", 18), MUTED, "rm")

    gap = 24
    tw = (WIDE_W - rx - 40 - gap) // 2
    ty, th = 130, height - 130 - 40
    for i, tile in enumerate(tiles):
        tx = rx + i * (tw + gap)
        accent = tile["accent"]
        card = Image.new("RGB", (tw, th), PANEL)
        cd = ImageDraw.Draw(card)
        for yy in range(th):
            t = max(0.0, 1 - yy / (th * 0.7))
            cd.line((0, yy, tw, yy), fill=mix(PANEL, accent, 0.16 * t))
        mask = Image.new("L", (tw, th), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, tw - 1, th - 1), 16, fill=255)
        img.paste(card, (tx, ty), mask)
        draw.rounded_rectangle((tx, ty, tx + tw, ty + 6), 3, fill=accent)

        draw.text((tx + 30, ty + 46), tile["label"], font=font("Bold", 26), fill=accent, anchor="lm",
                  stroke_width=1, stroke_fill=accent)
        place = tile["rank"]
        medal = MEDALS.get(place, TXT)
        rank_text = f"#{place}" if place else "—"
        text(draw, (tx + tw - 30, ty + 52), rank_text, nick_font(56), medal if place else MUTED, "rm")
        if place:
            text(draw, (tx + tw - 30, ty + 92), f"z {tile['total']}", font("Medium", 20), MUTED, "rm")

        vf = fit_font(draw, tile["value"], nick_font, 74, tw - 60, 36)
        text(draw, (tx + 33, ty + 160 + 3), tile["value"], vf, (0, 0, 0), "lm")
        text(draw, (tx + 30, ty + 160), tile["value"], vf, TXT, "lm")

        # progress to the leader
        bx0, bx1, by = tx + 30, tx + tw - 30, ty + 236
        draw.rounded_rectangle((bx0, by, bx1, by + 12), 6, fill=TRACK)
        if tile.get("share"):
            draw.rounded_rectangle((bx0, by, bx0 + max(12, int((bx1 - bx0) * tile["share"])), by + 12), 6,
                                   fill=accent)
        text(draw, (bx0, by + 40), tile["gap_text"], font("SemiBold", 21), (200, 206, 216), "lm")

        draw.line((tx + 30, ty + th - 98, tx + tw - 30, ty + th - 98), fill=TRACK, width=2)
        text(draw, (tx + 30, ty + th - 66), tile["last_label"], font("SemiBold", 19), MUTED, "lm")
        lv = tile["last_value"]
        text(draw, (tx + 30, ty + th - 34), lv, font("Bold", 26), GREEN if lv.startswith("Teraz") else TXT, "lm")
    return finish(img, VOICE)


def circle_from(image, size=256):
    """RGBA circle from any PIL image (for the ranking avatars)."""
    image = ImageOps.fit(image.convert("RGB"), (size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(image, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out
