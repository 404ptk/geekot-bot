"""Renders the /faceit player profile card (same style as the /last card)."""
import math

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from faceit.last_card import (
    section_title,
    result_chip,
    BG, CT_COL, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TXT, WIDE_W,
    avatar_panel, corner_level_glow, draw_bars, paste_level_badge, draw_chips, draw_rating, draw_result_icon, fetch_image, fit_text,
    font, get_flag, grade, level_icon, nick_font, paste, player_metrics, position_for, text, to_png,
    LEVEL_COLORS, fit_nick, smooth_badge,
)

TABLE_ROW_H = 54


def mix(base, color, amount):
    return tuple(int(b + (c - b) * amount) for b, c in zip(base, color))


def _soft_glow(img, color, center, radius, alpha):
    """Blurred light in place (img keeps its identity, so callers' ImageDraw stays valid)."""
    cx, cy = center
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=alpha)
    mask = mask.filter(ImageFilter.GaussianBlur(radius // 2))
    img.paste(Image.new("RGB", img.size, color), (0, 0), mask)


def _hexagon(cx, cy, r, rotation=30):
    return [(cx + r * math.cos(math.radians(60 * i + rotation)), cy + r * math.sin(math.radians(60 * i + rotation)))
            for i in range(6)]


def _hex_photo(img, photo, nickname, center, r, color):
    size = int(r * 2)
    if photo is None:
        tile = Image.new("RGB", (size, size), mix(BG, color, 0.3))
        letter = next((ch for ch in nickname if ch.isalnum()), "?").upper()
        text(ImageDraw.Draw(tile), (size / 2, size / 2), letter, font("Bold", int(size * 0.5)), TXT, "mm")
    else:
        tile = ImageOps.fit(photo.convert("RGB"), (size, size), Image.LANCZOS, centering=(0.5, 0.35))
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).polygon(_hexagon(size * 2, size * 2, size * 2), fill=255)
    img.paste(tile, (int(center[0] - r), int(center[1] - r)), mask.resize((size, size), Image.LANCZOS))


def draw_profile_panel(img, draw, player, x, y, size):
    """Player emblem: avatar in a hexagon framed in the Faceit level colour, the level icon as a medal on the
    bottom tip, then the nick, flag + ELO and the rankings, all centred."""
    width, height = size
    cx = x + width // 2
    color = LEVEL_COLORS.get(player.get("level"), ORANGE)
    ranked = bool(player.get("rank_country") or player.get("rank_region"))
    r = 104
    cy = y + 30 + r
    _soft_glow(img, color, (cx, cy), int(r * 1.7), 34)
    draw.polygon(_hexagon(cx, cy, r + 16), fill=BG)
    draw.polygon(_hexagon(cx, cy, r + 10), fill=color)
    draw.polygon(_hexagon(cx, cy, r + 4), fill=BG)
    _hex_photo(img, fetch_image(player["avatar"]) if player.get("avatar") else None,
               player["nickname"], (cx, cy), r, color)
    level = player.get("level")
    if level:
        badge_size = 62
        badge = smooth_badge(level, badge_size, color, glow_strength=0.6)
        pad = (badge.width - badge_size) // 2
        draw.ellipse((cx - badge_size // 2 - 6, cy + r - badge_size // 2 - 6,
                      cx + badge_size // 2 + 6, cy + r + badge_size // 2 + 6), fill=BG)
        img.paste(badge, (cx - badge_size // 2 - pad, cy + r - badge_size // 2 - pad), badge)

    nick = player["nickname"]
    nick_y = cy + r + 72
    text(draw, (cx, nick_y), nick, fit_nick(draw, nick, 58, width - 60), TXT, "mm")

    # flag + ELO + today's change, centred as one row
    row_y = nick_y + 50
    flag = get_flag(player.get("country"))
    elo_text = f"{player['elo']} ELO"
    elo_font = font("Bold", 30) if ranked else font("SemiBold", 26)
    change = player.get("elo_today")
    change_text = f"{change:+d} dziś" if change else ""
    change_font = font("SemiBold", 22)
    row_w = (48 if flag is not None else 0) + draw.textlength(elo_text, font=elo_font)
    if change_text:
        row_w += 12 + draw.textlength(change_text, font=change_font)
    row_x = cx - row_w / 2
    if flag is not None:
        flag = flag.resize((36, int(36 * flag.height / flag.width)), Image.LANCZOS)
        paste(img, flag, (int(row_x), row_y - flag.height // 2))
        row_x += 48
    text(draw, (row_x, row_y), elo_text, elo_font, TXT if ranked else MUTED, "lm")
    if change_text:
        row_x += draw.textlength(elo_text, font=elo_font) + 12
        text(draw, (row_x, row_y), change_text, change_font, GREEN if change > 0 else RED, "lm")

    # rankings: "#position" + flag (text code without a flag), centred under the ELO
    parts = []
    if player.get("rank_country"):
        parts.append((player["rank_country"], player.get("country", "")))
    if player.get("rank_region"):
        parts.append((player["rank_region"], player.get("region", "")))
    if parts:
        rank_y = row_y + 40
        fnt = font("SemiBold", 21)
        items = []
        for position, code in parts:
            label = f"#{position:,}".replace(",", " ")
            flag = get_flag(code)
            if flag is not None:
                flag = flag.resize((30, int(30 * flag.height / flag.width)), Image.LANCZOS)
            w = draw.textlength(label, font=fnt) + 8 + (30 if flag is not None else draw.textlength(code.upper(), font=fnt))
            items.append((label, flag, code, w))
        total = sum(i[3] for i in items) + 30 * (len(items) - 1)
        px = cx - total / 2
        for i, (label, flag, code, w) in enumerate(items):
            if i:
                draw.line((px + 10, rank_y - 11, px + 10, rank_y + 11), fill=GREY, width=2)
                px += 30
            text(draw, (px, rank_y), label, fnt, MUTED, "lm")
            fx = px + draw.textlength(label, font=fnt) + 8
            if flag is not None:
                paste(img, flag, (int(fx), rank_y - flag.height // 2))
            else:
                text(draw, (fx, rank_y), code.upper(), fnt, MUTED, "lm")
            px += w


def draw_form(draw, summary, x, y, width):
    """Winrate, W/L and a strip of the last results (newest left, oldest right)."""
    height = 168
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    games = len(summary["results"])
    wins = sum(1 for r in summary["results"] if r is True)
    winrate = wins / games if games else 0
    section_title(draw, (x + 24, y + 40), f"OSTATNIE {games} GIER", font("Bold", 24))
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
        result_chip(draw, (bx, by, bx + box, by + box), fill)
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
    section_title(draw, (x + 24, y + 38), f"OSTATNIE {len(rows)} MECZÓW", font("Bold", 24))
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

    # left column: player, average rating and bars over the last games
    draw.rectangle((0, 0, LEFT_W, 1400), fill=PANEL)
    draw_profile_panel(img, draw, data["player"], 0, 0, (LEFT_W, 420))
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
