"""Renders the /ciekawostki card: six fact tiles about the player, in the /faceit style."""
from PIL import Image, ImageDraw

from faceit.last_card import (
    CT_COL, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TXT, WIDE_W, YELLOW,
    atmosphere, finish, font, nick_font, paste, text,
)
from faceit.profile_card import draw_profile_panel, mix
from faceit.weekly_card import draw_icon

TILE_H = 214
GAP = 18


def fit(draw, value, make_font, size, max_width, min_size=24):
    while size > min_size and draw.textlength(value, font=make_font(size)) > max_width:
        size -= 2
    return make_font(size)


def draw_fact(img, draw, item, x, y, width):
    color = item["color"]
    # tinted gradient from the fact colour, with a big faded copy of the icon
    card = Image.new("RGB", (width, TILE_H), PANEL)
    cd = ImageDraw.Draw(card)
    for i in range(width):
        t = max(0.0, 1 - i / (width * 0.8))
        cd.line((i, 0, i, TILE_H), fill=mix(PANEL, color, 0.2 * t))
    ghost = draw_icon(item["icon"], 190, color)
    ghost.putalpha(ghost.getchannel("A").point(lambda a: int(a * 0.07)))
    card.paste(ghost, (width - 200, (TILE_H - 190) // 2), ghost)
    mask = Image.new("L", (width, TILE_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, TILE_H - 1), 14, fill=255)
    img.paste(card, (x, y), mask)
    draw.rounded_rectangle((x, y, x + 6, y + TILE_H), 3, fill=color)

    draw.ellipse((x + 26, y + 24, x + 86, y + 84), fill=mix(PANEL, color, 0.25))
    paste(img, draw_icon(item["icon"], 34, color), (x + 39, y + 37))
    # bigger, extra heavy title (Inter Bold + a thin stroke in the same colour)
    title_font = fit(draw, item["title"], lambda s: font("Bold", s), 29, width - 140, 18)
    draw.text((x + 104, y + 54), item["title"], font=title_font, fill=color, anchor="lm",
              stroke_width=1, stroke_fill=color)
    value_font = fit(draw, item["value"], nick_font, 56, width - 56, 28)
    text(draw, (x + 31, y + 135), item["value"], value_font, (0, 0, 0), "lm")
    text(draw, (x + 28, y + 132), item["value"], value_font, TXT, "lm")
    text(draw, (x + 28, y + 184), item["sub"], fit(draw, item["sub"], lambda s: font("Medium", s), 21,
                                                     width - 56, 15), MUTED, "lm")


def draw_summary(draw, data, x, y, width):
    text(draw, (x, y), "CIEKAWOSTKI", nick_font(46), TXT, "lm")
    y += 44
    text(draw, (x, y), f"z ostatnich {data['games']} meczów  ·  od {data['since']:%d.%m.%Y}",
         font("Medium", 20), MUTED, "lm")
    y += 54
    rate = data["winrate"]
    blocks = [("WINRATE", f"{rate:.0f}%", GREEN if rate >= 52 else RED if rate < 48 else YELLOW),
              ("MECZE", str(data["games"]), TXT), ("GODZIN", f"{data['hours']:.0f}", TXT)]
    bw = (width - 2 * 14) // 3
    for i, (label, value, color) in enumerate(blocks):
        bx = x + i * (bw + 14)
        draw.rounded_rectangle((bx, y, bx + bw, y + 104), 12, fill=PANEL2)
        text(draw, (bx + bw // 2, y + 30), label, font("SemiBold", 17), MUTED, "mm")
        text(draw, (bx + bw // 2, y + 70), value, font("Bold", 40), color, "mm")
    return y + 104


def render_analysis(data):
    """Returns PNG bytes; see collect_analysis_data in faceit/analiza.py for the data shape."""
    facts = data["facts"]
    rows = max(1, (len(facts) + 1) // 2)
    height = max(28 + rows * (TILE_H + GAP) - GAP + 28, 760)
    img = atmosphere((WIDE_W, height), CT_COL, seed=21)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)

    draw.rectangle((0, 6, LEFT_W, height), fill=PANEL)
    draw_profile_panel(img, draw, data["player"], 0, 6, (LEFT_W, 420))
    draw.rectangle((0, 426, LEFT_W, 432), fill=ORANGE)
    bottom = draw_summary(draw, data, 40, 478, LEFT_W - 80)
    text(draw, (LEFT_W // 2, bottom + 46), "MAX 1 GENEROWANIE NA DZIEŃ", font("Bold", 22), MUTED, "mm")

    rx = LEFT_W + 28
    tile_w = (WIDE_W - rx - 28 - GAP) // 2
    if not facts:
        text(draw, (rx + (WIDE_W - rx - 28) // 2, height // 2), "Brak ciekawostek, zagraj więcej meczów",
             font("SemiBold", 28), MUTED, "mm")
    for i, item in enumerate(facts):
        draw_fact(img, draw, item, rx + (i % 2) * (tile_w + GAP), 28 + (i // 2) * (TILE_H + GAP), tile_w)
    return finish(img, CT_COL)
