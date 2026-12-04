"""Renders the /faceit player profile card (same style as the /last card)."""
from PIL import Image, ImageDraw

from faceit.last_card import (
    BG, CT_COL, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TXT, WIDE_W,
    avatar_panel, corner_level_glow, draw_bars, paste_level_badge, draw_chips, draw_rating, draw_result_icon, fetch_image, fit_text,
    font, get_flag, grade, level_icon, nick_font, paste, player_metrics, position_for, text, to_png,
)

TABLE_ROW_H = 54


def mix(base, color, amount):
    return tuple(int(b + (c - b) * amount) for b, c in zip(base, color))


def draw_profile_panel(img, draw, player, x, y, size):
    width, height = size
    img.paste(avatar_panel(fetch_image(player["avatar"]) if player.get("avatar") else None,
                           player["nickname"], size), (x, y))
    corner_level_glow(img, player["level"], (x, y, x + width, y + height))
    paste_level_badge(img, player["level"], (x + 22, y + 16), 64, (x, y, x + width, y + height))

    nick = player["nickname"]
    nick_size = 60
    while nick_size > 28 and draw.textlength(nick, font=nick_font(nick_size)) > width - 48:
        nick_size -= 2
    # without rankings (/maps, /duety, /ciekawostki) the nick and ELO sit at the bottom, exactly like in /last
    ranked = bool(player.get("rank_country") or player.get("rank_region"))
    nick_y = y + height - (104 if ranked else 64)
    text(draw, (x + 27, nick_y + 3), nick, nick_font(nick_size), (0, 0, 0), "ls")
    text(draw, (x + 24, nick_y), nick, nick_font(nick_size), TXT, "ls")

    # flag + ELO + today's change
    row_y = y + height - (70 if ranked else 30)
    row_x = x + 26
    flag = get_flag(player.get("country"))
    if flag is not None:
        flag = flag.resize((36, int(36 * flag.height / flag.width)), Image.LANCZOS)
        paste(img, flag, (row_x, row_y - flag.height // 2))
        row_x += 48
    elo_text = f"{player['elo']} ELO"
    elo_font = font("Bold", 30) if ranked else font("SemiBold", 24)
    text(draw, (row_x, row_y), elo_text, elo_font, TXT if ranked else MUTED, "lm")
    change = player.get("elo_today")
    if change:
        row_x += draw.textlength(elo_text, font=elo_font) + 12
        text(draw, (row_x, row_y), f"{change:+d} dziś", font("SemiBold", 22), GREEN if change > 0 else RED, "lm")

    # rankings: "#position" followed by the country / region flag (text code if there is no flag)
    parts = []
    if player.get("rank_country"):
        parts.append((player["rank_country"], player.get("country", "")))
    if player.get("rank_region"):
        parts.append((player["rank_region"], player.get("region", "")))
    if parts:
        row_y = y + height - 28
        fnt = font("SemiBold", 21)
        cx = x + 26
        for i, (position, code) in enumerate(parts):
            if i:
                cx += 10
                draw.line((cx, row_y - 13, cx, row_y + 13), fill=MUTED, width=2)
                cx += 20
            label = f"#{position:,}".replace(",", " ")
            text(draw, (cx, row_y), label, fnt, MUTED, "lm")
            cx += draw.textlength(label, font=fnt) + 8
            flag = get_flag(code)
            if flag is not None:
                flag = flag.resize((30, int(30 * flag.height / flag.width)), Image.LANCZOS)
                paste(img, flag, (int(cx), row_y - flag.height // 2))
                cx += 30 + 8
            else:
                text(draw, (cx, row_y), code.upper(), fnt, MUTED, "lm")
                cx += draw.textlength(code.upper(), font=fnt) + 8


def draw_form(draw, summary, x, y, width):
    """Winrate, W/L and a strip of the last results (newest left, oldest right)."""
    height = 168
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=ORANGE)
    games = len(summary["results"])
    wins = sum(1 for r in summary["results"] if r is True)
    winrate = wins / games if games else 0
    text(draw, (x + 24, y + 40), f"OSTATNIE {games} GIER", font("Bold", 24), MUTED, "lm")
    color = GREEN if winrate >= 0.55 else RED if winrate < 0.45 else ORANGE
    text(draw, (x + 24, y + 108), f"{100 * winrate:.0f}%", font("Bold", 64), color, "lm")
    wr_w = draw.textlength(f"{100 * winrate:.0f}%", font=font("Bold", 64))
    text(draw, (x + 36 + wr_w, y + 90), "WINRATE", font("SemiBold", 22), MUTED, "lm")
    text(draw, (x + 36 + wr_w, y + 124), f"{wins}W  ·  {games - wins}L", font("Bold", 28), TXT, "lm")

    # streak of results
    box, gap = 34, 7
    strip_w = games * box + (games - 1) * gap
    sx = x + width - 24 - strip_w
    label_y = y + 108 - box // 2 - 16
    text(draw, (sx, label_y), "najnowszy", font("Medium", 18), MUTED, "ls")
    text(draw, (sx + strip_w, label_y), "najstarszy", font("Medium", 18), MUTED, "rs")
    for i, result in enumerate(summary["results"]):
        bx = sx + i * (box + gap)
        by = y + 108 - box // 2
        fill = GREEN if result is True else RED if result is False else GREY
        draw.rounded_rectangle((bx, by, bx + box, by + box), 8, fill=fill)
        text(draw, (bx + box // 2, by + box // 2), "W" if result is True else "L" if result is False else "?",
             font("Bold", 18), TXT, "mm")
    return y + height


def draw_match_table(img, draw, rows, x, y, width):
    def col(offset):
        return x + offset
    columns = [("MAPA", col(78), "la"), ("WYNIK", col(330), "ma"), ("K/D/A", col(520), "ma"),
               ("K/D", col(660), "ma"), ("ADR", col(770), "ma"), ("HS%", col(870), "ma"),
               ("RATING", col(985), "ma"), ("KIEDY", x + width - 24, "ra")]
    height = 116 + TABLE_ROW_H * len(rows) + 10
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=CT_COL)
    text(draw, (x + 24, y + 38), f"OSTATNIE {len(rows)} MECZÓW", font("Bold", 24), MUTED, "lm")
    for label, cx, anchor in columns:
        text(draw, (cx, y + 84), label, font("SemiBold", 19), MUTED, anchor)
    for i, row in enumerate(rows):
        top = y + 116 + i * TABLE_ROW_H
        mid = top + TABLE_ROW_H // 2
        result_color = GREEN if row["won"] is True else RED if row["won"] is False else MUTED
        # faint result tint (darker on odd rows to keep the zebra), plus a thin edge accent
        base = PANEL2 if i % 2 else PANEL
        if row["won"] is not None:
            draw.rectangle((x, top, x + width, top + TABLE_ROW_H), fill=mix(base, result_color, 0.09))
            draw.rectangle((x, top, x + 4, top + TABLE_ROW_H), fill=mix(base, result_color, 0.6))
        elif i % 2:
            draw.rectangle((x, top, x + width, top + TABLE_ROW_H), fill=PANEL2)
        draw_result_icon(draw, x + 42, mid, row["won"], result_color, r=15)
        text(draw, (columns[0][1], mid), row["map"].capitalize(), font("SemiBold", 27), TXT, "lm")
        text(draw, (columns[1][1], mid), row["score"] or "—", font("Bold", 27), result_color, "mm")
        # K right-aligned, D centred, A left-aligned around fixed slashes so every part lines up
        kda_x, kda_font = columns[2][1], font("Medium", 26)
        text(draw, (kda_x - 38, mid), str(row["kills"]), kda_font, TXT, "rm")
        text(draw, (kda_x - 28, mid), "/", kda_font, MUTED, "mm")
        text(draw, (kda_x, mid), str(row["deaths"]), kda_font, TXT, "mm")
        text(draw, (kda_x + 28, mid), "/", kda_font, MUTED, "mm")
        text(draw, (kda_x + 38, mid), str(row["assists"]), kda_font, TXT, "lm")
        kd = row["kills"] / row["deaths"] if row["deaths"] else float(row["kills"])
        kd_color = GREEN if kd >= 1.1 else RED if kd < 0.9 else TXT
        text(draw, (columns[3][1], mid), f"{kd:.2f}", font("Medium", 26), kd_color, "mm")
        text(draw, (columns[4][1], mid), f"{row['adr']:.0f}", font("Medium", 26), TXT, "mm")
        text(draw, (columns[5][1], mid), f"{row['hs']}", font("Medium", 26), TXT, "mm")
        _, rating_color = grade(position_for("rating", row["rating"]))
        text(draw, (columns[6][1], mid), f"{row['rating']:.2f}", font("Bold", 27), rating_color, "mm")
        text(draw, (columns[7][1], mid), row["when"], font("Medium", 22), MUTED, "rm")
    return y + height


def render_profile(data):
    """Returns PNG bytes; see collect_profile_data in faceit/faceit.py for the data shape."""
    rating, sides, bars = player_metrics(data["totals"])
    from faceit.last_card import LEVEL_COLORS, atmosphere, finish

    accent = LEVEL_COLORS.get(data["player"].get("level"), ORANGE)
    img = atmosphere((WIDE_W, 1400), accent, seed=9)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)

    # left column: player, average rating and bars over the last games
    draw.rectangle((0, 6, LEFT_W, 1400), fill=PANEL)
    draw_profile_panel(img, draw, data["player"], 0, 6, (LEFT_W, 420))
    y = draw_rating(draw, LEFT_W // 2, 430, rating, sides, side_offset=218)
    text(draw, (LEFT_W // 2, y - 6), f"średnio z {data['summary']['games']} gier", font("Medium", 17), MUTED, "ma")
    left_bottom = draw_bars(draw, bars, 40, y + 34, LEFT_W - 80, columns=2, gap=60, row_h=128) + 10

    # right column: form, last matches, extra averages
    rx, rw = LEFT_W + 28, WIDE_W - LEFT_W - 56
    y = draw_form(draw, data["summary"], rx, 28, rw) + 20
    y = draw_match_table(img, draw, data["matches"], rx, y, rw) + 20
    right_bottom = draw_chips(draw, data["extra"], rx, y, rw, title=False)

    height = max(left_bottom, right_bottom + 28)
    return finish(img.crop((0, 0, WIDE_W, height)), accent)
