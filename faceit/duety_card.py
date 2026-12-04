"""Renders the /duety card: the player's win rate with every tracked teammate, in the /faceit style."""
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from faceit.last_card import (
    BG, CT_COL, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TRACK, TXT, WIDE_W, YELLOW,
    atmosphere, fetch_image, finish, font, level_icon, nick_font, paste, text,
)
from faceit.profile_card import draw_profile_panel, mix
from faceit.weekly_card import circle_avatar

ROW_H = 104
HEAD_H = 64


def rate_color(rate, games, min_games):
    if games < min_games:
        return MUTED
    return GREEN if rate >= 55 else RED if rate < 45 else YELLOW


def kd_color(kd):
    return GREEN if kd >= 1.1 else RED if kd < 0.9 else TXT


def draw_split(draw, data, x, y, width):
    """Solo vs with the squad: games and win rate side by side."""
    text(draw, (x, y), "SOLO  VS  Z EKIPĄ", font("Bold", 20), MUTED, "lm")
    y += 30
    half = (width - 20) // 2
    for i, (label, bucket, accent) in enumerate((("SOLO", data["solo"], GREY), ("Z EKIPĄ", data["premade"], ORANGE))):
        bx = x + i * (half + 20)
        draw.rounded_rectangle((bx, y, bx + half, y + 150), 12, fill=PANEL2)
        draw.rounded_rectangle((bx, y, bx + 6, y + 150), 3, fill=accent)
        games, wins = bucket["games"], bucket["wins"]
        rate = 100 * wins / games if games else None
        text(draw, (bx + 26, y + 32), label, font("Bold", 20), TXT, "lm")
        value = "—" if rate is None else f"{rate:.0f}%"
        text(draw, (bx + 26, y + 84), value, font("Bold", 54), rate_color(rate or 0, games, 1) if games else MUTED, "lm")
        text(draw, (bx + 26, y + 128), f"{games} gier  ·  {wins}W {games - wins}L", font("Medium", 19), MUTED, "lm")
    return y + 150


def draw_duo_badge(img, draw, duo, avatar, label, color, x, y, width):
    draw.rounded_rectangle((x, y, x + width, y + 96), 12, fill=mix(PANEL, color, 0.14))
    draw.rounded_rectangle((x, y, x + 6, y + 96), 3, fill=color)
    paste(img, avatar, (x + 22, y + 16))
    text(draw, (x + 102, y + 30), label, font("Bold", 17), color, "lm")
    text(draw, (x + 102, y + 64), duo["nick"], nick_font(32), TXT, "lm")
    text(draw, (x + width - 22, y + 42), f"{duo['winrate']:.0f}%", font("Bold", 40), color, "rm")
    text(draw, (x + width - 22, y + 74), f"{duo['games']} gier", font("Medium", 18), MUTED, "rm")
    return y + 96


def draw_table(img, draw, data, avatars, x, y, width):
    duos, min_games = data["duos"], data["min_games"]
    height = HEAD_H + ROW_H * max(1, len(duos)) + 10
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=CT_COL)
    columns = [("GRY", 460), ("W / L", 575), ("WINRATE", 705), ("TWÓJ K/D", 845), ("JEGO K/D", 970)]
    text(draw, (x + 110, y + 40), "PARTNER", font("SemiBold", 19), MUTED, "lm")
    for label, off in columns:
        text(draw, (x + off, y + 40), label, font("SemiBold", 19), MUTED, "mm")
    text(draw, (x + width - 24, y + 40), "FORMA", font("SemiBold", 19), MUTED, "rm")
    if not duos:
        text(draw, (x + width // 2, y + HEAD_H + ROW_H // 2), "Brak wspólnych gier z nikim z ekipy",
             font("SemiBold", 26), MUTED, "mm")
        return y + height

    for i, duo in enumerate(duos):
        top = y + HEAD_H + i * ROW_H
        mid = top + ROW_H // 2
        if i % 2:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=PANEL2)
        color = rate_color(duo["winrate"], duo["games"], min_games)
        badge = duo.get("badge")
        if badge:
            bcolor = GREEN if badge == "best" else RED
            draw.rectangle((x, top, x + 6, top + ROW_H), fill=bcolor)
        paste(img, avatars.get(duo["nick"]), (x + 26, mid - 32))
        paste(img, level_icon(duo.get("level"), 30) if duo.get("level") else None, (x + 70, mid + 4))
        text(draw, (x + 110, mid - 12), duo["nick"], nick_font(36), TXT, "lm")
        sub = f"{duo['elo']} ELO" if duo.get("elo") else ""
        if duo["games"] < min_games:
            sub += ("  ·  " if sub else "") + "mało gier"
        text(draw, (x + 110, mid + 24), sub, font("Medium", 19), MUTED, "lm")
        if badge:
            # badge on the second line, after the ELO, so long nicks never reach the GRY column
            label = "NAJLEPSZY" if badge == "best" else "NAJGORSZY"
            sw = draw.textlength(sub, font=font("Medium", 19)) if sub else 0
            bw = draw.textlength(label, font=font("Bold", 14)) + 20
            bx = x + 110 + sw + (14 if sub else 0)
            draw.rounded_rectangle((bx, mid + 12, bx + bw, mid + 36), 12, fill=mix(PANEL, bcolor, 0.3), outline=bcolor)
            text(draw, (bx + bw / 2, mid + 24), label, font("Bold", 14), bcolor, "mm")

        text(draw, (x + 460, mid), str(duo["games"]), font("Bold", 36), TXT, "mm")
        losses = duo["games"] - duo["wins"]
        text(draw, (x + 575, mid), f"{duo['wins']} / {losses}", font("SemiBold", 28), TXT, "mm")
        text(draw, (x + 705, mid - 10), f"{duo['winrate']:.0f}%", font("Bold", 38), color, "mm")
        bx0, bx1 = x + 655, x + 755
        draw.rounded_rectangle((bx0, mid + 20, bx1, mid + 28), 4, fill=TRACK)
        draw.rounded_rectangle((bx0, mid + 20, bx0 + max(8, int((bx1 - bx0) * duo["winrate"] / 100)), mid + 28), 4,
                               fill=color)
        text(draw, (x + 845, mid), f"{duo['kd']:.2f}", font("Bold", 34), kd_color(duo["kd"]), "mm")
        text(draw, (x + 970, mid), f"{duo['partner_kd']:.2f}", font("Bold", 34), kd_color(duo["partner_kd"]), "mm")

        recent = duo["recent"][:5]
        box, gap = 22, 5
        rx = x + width - 24 - 5 * box - 4 * gap
        for j in range(5):
            fx = rx + j * (box + gap)
            if j < len(recent):
                draw.rounded_rectangle((fx, mid - box // 2, fx + box, mid + box // 2), 5,
                                       fill=GREEN if recent[j] else RED)
                text(draw, (fx + box / 2, mid), "W" if recent[j] else "L", font("Bold", 13), TXT, "mm")
            else:
                draw.rounded_rectangle((fx, mid - box // 2, fx + box, mid + box // 2), 5, outline=TRACK, width=2)
    return y + height


def render_duo(data):
    """Returns PNG bytes; see collect_duo_data in faceit/duety.py for the data shape."""
    duos = data["duos"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        images = list(pool.map(lambda d: circle_avatar(fetch_image(d["avatar"]), 64) if d.get("avatar") else None,
                               duos))
    avatars = {d["nick"]: image for d, image in zip(duos, images)}

    accent = CT_COL
    img = atmosphere((WIDE_W, 2000), accent, seed=13)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)

    draw.rectangle((0, 6, LEFT_W, 2000), fill=PANEL)
    draw_profile_panel(img, draw, data["player"], 0, 6, (LEFT_W, 420))
    draw.rectangle((0, 426, LEFT_W, 432), fill=ORANGE)
    y = draw_split(draw, data, 40, 470, LEFT_W - 80) + 40
    best = next((d for d in duos if d.get("badge") == "best"), None)
    worst = next((d for d in duos if d.get("badge") == "worst"), None)
    if best or worst:
        text(draw, (40, y), "DUETY", font("Bold", 20), MUTED, "lm")
        y += 26
        for duo, label, color in ((best, "NAJLEPSZY DUET", GREEN), (worst, "NAJGORSZY DUET", RED)):
            if duo:
                y = draw_duo_badge(img, draw, duo, avatars.get(duo["nick"]), label, color, 40, y, LEFT_W - 80) + 16
    left_bottom = y + 60

    table_bottom = draw_table(img, draw, data, avatars, LEFT_W + 28, 28, WIDE_W - LEFT_W - 56)
    height = max(left_bottom, table_bottom + 28, 900)
    note = f"z ostatnich {data['games']} gier  ·  wspólny mecz = ta sama drużyna  ·  duety od {data['min_games']} gier"
    text(draw, (LEFT_W // 2, height - 30), note, font("Medium", 17), GREY, "mm")
    return finish(img.crop((0, 0, WIDE_W, height)), accent)
