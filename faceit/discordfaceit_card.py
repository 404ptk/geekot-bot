"""Renders the /discordfaceit card: the crew sorted by ELO, in the style of the other Faceit cards."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PIL import Image, ImageDraw

from faceit.last_card import (
    CT_COL, GREEN, GREY, LEVEL_COLORS, MUTED, ORANGE, PANEL, PANEL2, RED, TRACK, TXT, WIDE_W,
    atmosphere, fetch_image, finish, font, get_flag, level_icon, nick_font, paste, text,
)
from faceit.profile_card import mix
from faceit.weekly_card import circle_avatar

ROW_H = 104
GOLD, SILVER, BRONZE = (255, 200, 87), (192, 202, 216), (205, 127, 50)
MEDALS = {0: GOLD, 1: SILVER, 2: BRONZE}
# column centres, measured from the table's left edge
COL_ELO, COL_CHANGE, COL_TODAY, COL_FORM = 880, 1150, 1340, 1620


def signed(value):
    return f"{value:+d}" if value else "0"


def change_color(value):
    return GREEN if value and value > 0 else RED if value and value < 0 else MUTED


def draw_header(draw, players, x, y, width):
    text(draw, (x, y + 40), "RANKING", nick_font(60), TXT, "lm")
    text(draw, (x + draw.textlength("RANKING ", font=nick_font(60)), y + 40), "FACEIT", nick_font(60), ORANGE, "lm")
    text(draw, (x, y + 92), f"{len(players)} graczy z Discorda  ·  stan na {datetime.now():%d.%m.%Y %H:%M}",
         font("Medium", 22), MUTED, "lm")
    if not players:
        return y + 130
    avg = sum(p["elo"] for p in players) / len(players)
    today = [p for p in players if p["today"]]
    chips = [("ŚREDNIE ELO", f"{avg:.0f}", TXT)]
    if today:
        best = max(today, key=lambda p: p["today"])
        worst = min(today, key=lambda p: p["today"])
        if best["today"] > 0:
            chips.append(("DZIŚ NAJLEPIEJ", f"{best['nickname']} {best['today']:+d}", GREEN))
        if worst["today"] < 0:
            chips.append(("DZIŚ NAJGORZEJ", f"{worst['nickname']} {worst['today']:+d}", RED))
    cx = x + width
    for label, value, color in reversed(chips):
        vw = draw.textlength(value, font=font("Bold", 28))
        lw = draw.textlength(label, font=font("SemiBold", 16))
        cw = int(max(vw, lw) + 44)
        cx -= cw
        draw.rounded_rectangle((cx, y + 14, cx + cw, y + 104), 14, fill=PANEL2)
        draw.rounded_rectangle((cx, y + 14, cx + 5, y + 104), 2, fill=color if color != TXT else ORANGE)
        text(draw, (cx + 22, y + 42), label, font("SemiBold", 16), MUTED, "lm")
        text(draw, (cx + 22, y + 76), value, font("Bold", 28), color, "lm")
        cx -= 14
    return y + 130


def draw_table(img, draw, players, avatars, x, y, width):
    height = 60 + ROW_H * max(1, len(players)) + 10
    draw.rounded_rectangle((x, y, x + width, y + height), 16, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=ORANGE)
    head = font("SemiBold", 19)
    text(draw, (x + 260, y + 36), "GRACZ", head, MUTED, "lm")
    for label, col in (("ELO", COL_ELO), ("OD OSTATNIO", COL_CHANGE), ("DZIŚ", COL_TODAY), ("FORMA", COL_FORM)):
        text(draw, (x + col, y + 36), label, head, MUTED, "mm")
    if not players:
        text(draw, (x + width // 2, y + 60 + ROW_H // 2), "Brak graczy na liście Faceit LIVE", font("SemiBold", 28),
             MUTED, "mm")
        return y + height

    for i, p in enumerate(players):
        top = y + 60 + i * ROW_H
        mid = top + ROW_H // 2
        medal = MEDALS.get(i)
        if i % 2:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=PANEL2)
        if medal:
            draw.rectangle((x, top, x + 6, top + ROW_H), fill=medal)

        # position and movement since the previous call
        text(draw, (x + 56, mid - 6), f"#{i + 1}", nick_font(40), medal or TXT, "mm")
        moved = p["moved"]
        if moved:
            arrow = f"▲ {moved}" if moved > 0 else f"▼ {-moved}"
            text(draw, (x + 56, mid + 30), arrow, font("Bold", 17), GREEN if moved > 0 else RED, "mm")
        elif moved == 0:
            text(draw, (x + 56, mid + 30), "–", font("Bold", 17), GREY, "mm")

        # avatar with level badge, nick and flag
        paste(img, avatars.get(p["nickname"]), (x + 118, mid - 38))
        badge = level_icon(p["level"], 36) if p["level"] else None
        paste(img, badge, (x + 170, mid + 6))
        nick = p["nickname"]
        size = 42
        while size > 24 and draw.textlength(nick, font=nick_font(size)) > 430:
            size -= 2
        text(draw, (x + 228, mid - 10), nick, nick_font(size), TXT, "lm")
        flag = get_flag(p["country"])
        if flag is not None:
            flag = flag.resize((30, int(30 * flag.height / flag.width)), Image.LANCZOS)
            paste(img, flag, (x + 230, mid + 24 - flag.height // 2))
        streak = p["form"][:3]
        if len(streak) == 3 and len(set(streak)) == 1:
            label = "SERIA W" if streak[0] else "SERIA L"
            color = GREEN if streak[0] else RED
            lx = x + 230 + (42 if flag is not None else 0)
            lw = draw.textlength(label, font=font("Bold", 14)) + 18
            draw.rounded_rectangle((lx, mid + 12, lx + lw, mid + 36), 12, fill=mix(PANEL, color, 0.3), outline=color)
            text(draw, (lx + lw / 2, mid + 24), label, font("Bold", 14), color, "mm")

        # ELO in the level colour, with a slider showing the progress to the next level
        from faceit.discordfaceit import LEVEL_FLOORS, next_level_gap
        color = LEVEL_COLORS.get(p["level"], TXT)
        text(draw, (x + COL_ELO, mid - 14), str(p["elo"]), font("Bold", 54), color, "mm")
        gap = next_level_gap(p["elo"])
        bx0, bx1, by = x + COL_ELO - 105, x + COL_ELO + 105, mid + 26
        if gap:
            floor = LEVEL_FLOORS[gap[0] - 1]
            share = max(0.0, min(1.0, (p["elo"] - floor) / (LEVEL_FLOORS[gap[0]] - floor)))
        else:
            share = 1.0
        draw.rounded_rectangle((bx0, by, bx1, by + 10), 5, fill=TRACK)
        draw.rounded_rectangle((bx0, by, bx0 + max(10, int((bx1 - bx0) * share)), by + 10), 5, fill=color)
        if gap:  # next level badge at the end of the slider
            paste(img, level_icon(gap[0], 26), (bx1 + 8, by - 8))

        for col, value in ((COL_CHANGE, p["elo_change"]), (COL_TODAY, p["today"])):
            label = "—" if value is None else signed(value)
            text(draw, (x + col, mid), label, font("Bold", 46), change_color(value), "mm")

        # last 5 results, newest left
        box, gap_px = 44, 8
        fx = x + COL_FORM - (5 * box + 4 * gap_px) / 2
        for j in range(5):
            bx = fx + j * (box + gap_px)
            if j < len(p["form"]):
                won = p["form"][j]
                draw.rounded_rectangle((bx, mid - box / 2, bx + box, mid + box / 2), 9, fill=GREEN if won else RED)
                text(draw, (bx + box / 2, mid), "W" if won else "L", font("Bold", 22), TXT, "mm")
            else:
                draw.rounded_rectangle((bx, mid - box / 2, bx + box, mid + box / 2), 9, outline=TRACK, width=2)
    return y + height


def render_team_ranking(players):
    """Returns PNG bytes; see collect_ranking in faceit/discordfaceit.py for the player dicts."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        images = list(pool.map(lambda p: circle_avatar(fetch_image(p["avatar"]), 76) if p.get("avatar") else None,
                               players))
    avatars = {p["nickname"]: image for p, image in zip(players, images)}

    height = 28 + 130 + 60 + ROW_H * max(1, len(players)) + 10 + 70
    img = atmosphere((WIDE_W, height), ORANGE, seed=51)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)
    x, width = 40, WIDE_W - 80
    y = draw_header(draw, players, x, 28, width)
    draw_table(img, draw, players, avatars, x, y, width)
    text(draw, (WIDE_W // 2, height - 32),
         "OD OSTATNIO = zmiana od poprzedniego /discordfaceit  ·  DZIŚ = zmiana od początku dnia  ·  forma: najnowszy po lewej",
         font("Medium", 18), GREY, "mm")
    return finish(img)
