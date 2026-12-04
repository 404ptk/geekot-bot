"""Renders the /newlast match card image with Pillow."""
import io
import logging
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "images/font/inter"
LEVEL_DIR = ROOT / "images/fc-lvl"
FLAG_DIR = ROOT / "images/flags"
FLAG_URL = "https://flagcdn.com/w80/{code}.png"

W = 1200
HEAD_H = 500
AVATAR_W = 330
ROW_H = 58
TEAM_H = 70 + 46 + ROW_H * 5

BG = (24, 27, 34)
PANEL = (32, 36, 45)
PANEL2 = (39, 44, 55)
TXT = (236, 239, 244)
MUTED = (150, 158, 172)
ORANGE = (255, 85, 0)
PREMADE = (255, 200, 150)
T_COL = (222, 155, 53)
CT_COL = (93, 156, 236)
RED = (229, 72, 77)
YELLOW = (230, 180, 60)
GREEN = (70, 190, 110)
TRACK = (58, 63, 76)
GREY = (95, 102, 115)

_fonts = {}


def font(weight, size):
    key = (weight, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(FONT_DIR / f"Inter-{weight}.ttf"), size)
    return _fonts[key]


def text(draw, xy, value, fnt, fill=TXT, anchor="la"):
    draw.text(xy, value, font=fnt, fill=fill, anchor=anchor)


def fetch_image(url, timeout=5):
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        return Image.open(io.BytesIO(response.content)).convert("RGBA")
    except Exception:
        logger.warning("Could not download image %s", url)
        return None


def get_flag(code):
    """Returns a flag image, downloaded once from flagcdn and cached on disk."""
    code = (code or "").lower()
    if len(code) != 2 or not code.isalpha():
        return None
    path = FLAG_DIR / f"{code}.png"
    if path.exists():
        try:
            return Image.open(path).convert("RGBA")
        except OSError:
            path.unlink(missing_ok=True)
    flag = fetch_image(FLAG_URL.format(code=code))
    if flag is not None:
        FLAG_DIR.mkdir(parents=True, exist_ok=True)
        flag.save(path)
    return flag


def level_icon(level, size):
    path = LEVEL_DIR / f"{level}.png"
    if not path.exists():
        return None
    return Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS)


def paste(img, icon, xy):
    if icon is not None:
        img.paste(icon, xy, icon)


def bar_position(value, poor, good, higher_better=True):
    """Position 0..1 on the bar; 0.5 is the standard, 0.2 poor and 0.8 good."""
    if not higher_better:
        value, poor, good = -value, -poor, -good
    t = (value - poor) / (good - poor)
    return max(0.0, min(1.0, 0.2 + 0.6 * t))


def grade(position):
    if position < 0.4:
        return "SŁABO", RED
    if position < 0.6:
        return "ŚREDNIO", YELLOW
    return "DOBRZE", GREEN


def draw_stat_bar(draw, x, y, width, label, value, position):
    if position is None:
        word, color = "N/A", GREY
    else:
        word, color = grade(position)
    text(draw, (x + width // 2, y), value, font("Bold", 44), TXT if position is not None else MUTED, "ma")
    by = y + 62
    draw.rounded_rectangle((x, by, x + width, by + 10), 5, fill=TRACK)
    if position is not None:
        draw.rounded_rectangle((x, by, x + max(10, int(width * position)), by + 10), 5, fill=color)
        mx = x + int(width * position)
        draw.polygon([(mx - 9, by - 12), (mx + 9, by - 12), (mx, by - 1)], fill=TXT)
    sx = x + width // 2
    draw.line((sx, by - 4, sx, by + 14), fill=(200, 205, 215), width=2)
    text(draw, (x, by + 20), word, font("SemiBold", 16), color)
    text(draw, (x + width, by + 20), label, font("SemiBold", 19), MUTED, "ra")


def avatar_panel(avatar, nickname, size):
    width, height = size
    if avatar is not None:
        panel = ImageOps.fit(avatar.convert("RGB"), size, Image.LANCZOS, centering=(0.5, 0.3))
    else:
        panel = Image.new("RGB", size)
        draw = ImageDraw.Draw(panel)
        for i in range(height):
            c = int(45 + 35 * i / height)
            draw.line((0, i, width, i), fill=(c, c - 8, c - 20))
        letter = next((ch for ch in nickname if ch.isalnum()), "?").upper()
        text(draw, (width // 2, height // 2 - 40), letter, font("Bold", 160), (95, 100, 115), "mm")
    shade = Image.new("L", size, 0)
    shade_draw = ImageDraw.Draw(shade)
    for i in range(height // 3, height):
        shade_draw.line((0, i, width, i), fill=int(235 * (i - height / 3) / (height * 2 / 3)))
    panel.paste(Image.new("RGB", size, (18, 20, 26)), (0, 0), shade)
    return panel


def fit_text(draw, value, weight, size, max_width, min_size=18):
    while size > min_size and draw.textlength(value, font=font(weight, size)) > max_width:
        size -= 2
    return font(weight, size)


def render_card(data):
    """Draws the card and returns PNG bytes. See faceit/newlast.py for the data shape."""
    player = data["player"]
    stats = data["stats"]
    rounds = max(1, stats["rounds"])
    kpr = stats["kills"] / rounds
    dpr = stats["deaths"] / rounds
    mk_share = stats["multikill_rounds"] / rounds
    survived = max(0, rounds - stats["deaths"]) / rounds
    rating = (kpr / 0.679 + 0.7 * survived / 0.317 + mk_share / 0.12) / 2.7  # HLTV 1.0 approximation

    height = HEAD_H + 112 + 2 * (TEAM_H + 24) + 220
    img = Image.new("RGB", (W, height), BG)
    draw = ImageDraw.Draw(img)

    # header with avatar
    draw.rectangle((0, 0, W, HEAD_H), fill=PANEL)
    img.paste(avatar_panel(fetch_image(player["avatar"]) if player.get("avatar") else None,
                           player["nickname"], (AVATAR_W, HEAD_H - 6)), (0, 6))
    draw.rectangle((0, 0, W, 6), fill=ORANGE)
    paste(img, level_icon(player["level"], 64), (22, 22))
    text(draw, (24, HEAD_H - 112), player["nickname"],
         fit_text(draw, player["nickname"], "Bold", 48, AVATAR_W - 40))
    flag = get_flag(player.get("country"))
    info_x = 24
    if flag is not None:
        flag = flag.resize((36, int(36 * flag.height / flag.width)), Image.LANCZOS)
        paste(img, flag, (24, HEAD_H - 56 + (24 - flag.height) // 2))
        info_x = 70
    text(draw, (info_x, HEAD_H - 56), f"{player['elo']} ELO", font("Medium", 24), MUTED)

    # rating gauge
    rx = AVATAR_W + 40
    rw = W - rx - 40
    cx, cy, r = rx + rw // 2, 140, 115
    position = bar_position(rating, 0.75, 1.25)
    word, color = grade(position)
    draw.arc((cx - r, cy - r, cx + r, cy + r), 180, 360, fill=TRACK, width=12)
    draw.arc((cx - r, cy - r, cx + r, cy + r), 180, 180 + int(180 * position), fill=color, width=12)
    text(draw, (cx, cy - r + 28), word, font("SemiBold", 18), color, "ma")
    text(draw, (cx, cy - 2), f"{rating:.2f}", font("Bold", 66), TXT, "ms")
    text(draw, (cx, cy + 12), "RATING (≈1.0)", font("SemiBold", 18), MUTED, "ma")
    text(draw, (cx - 210, 92), "—", font("Bold", 46), T_COL, "ra")
    text(draw, (cx - 210, 145), "T RATING", font("SemiBold", 18), MUTED, "ra")
    text(draw, (cx + 210, 92), "—", font("Bold", 46), CT_COL, "la")
    text(draw, (cx + 210, 145), "CT RATING", font("SemiBold", 18), MUTED, "la")

    # stat bars (None = placeholder, not available from Faceit)
    bars = [
        ("ROUND SWING", "—", None),
        ("DPR", f"{dpr:.2f}", bar_position(dpr, 0.80, 0.55, higher_better=False)),
        ("KAST", "—", None),
        ("MULTI-KILL", f"{100 * mk_share:.1f}%", bar_position(mk_share, 0.08, 0.20)),
        ("ADR", f"{stats['adr']:.1f}", bar_position(stats["adr"], 60, 90)),
        ("KPR", f"{kpr:.2f}", bar_position(kpr, 0.55, 0.85)),
    ]
    gap = 50
    bw = (rw - gap * 2) // 3
    for i, (label, value, pos) in enumerate(bars):
        draw_stat_bar(draw, rx + (i % 3) * (bw + gap), 216 + (i // 3) * 132, bw, label, value, pos)

    # match strip
    match = data["match"]
    y = HEAD_H + 18
    draw.rounded_rectangle((24, y, W - 24, y + 76), 12, fill=PANEL)
    result_color = GREEN if match["won"] is True else RED if match["won"] is False else MUTED
    draw.rounded_rectangle((24, y, 34, y + 76), 5, fill=result_color)
    text(draw, (56, y + 38), match["map"].upper(), font("Bold", 34), TXT, "lm")
    result_word = {True: "WYGRANA", False: "PRZEGRANA"}.get(match["won"], "WYNIK")
    text(draw, (270, y + 38), f"{result_word} {match['score'] or ''}".strip(), font("Bold", 32), result_color, "lm")
    for line_y, line in ((y + 24, match.get("line1")), (y + 54, match.get("line2"))):
        if line:
            text(draw, (W - 48, line_y), line, fit_text(draw, line, "Medium", 20, W - 620, 14), MUTED, "rm")

    # team tables
    columns = [("NICK", 150, "la"), ("K", 640, "ma"), ("D", 720, "ma"), ("A", 800, "ma"),
               ("K/D", 900, "ma"), ("ADR", 1010, "ma"), ("HS%", 1110, "ma")]
    y = HEAD_H + 18 + 76 + 18
    for team_index, team in enumerate(data["teams"]):
        draw.rounded_rectangle((24, y, W - 24, y + TEAM_H), 14, fill=PANEL)
        draw.rounded_rectangle((24, y, W - 24, y + 6), 3, fill=ORANGE if team_index == 0 else CT_COL)
        text(draw, (48, y + 38), team["name"], font("Bold", 30), TXT, "lm")
        for label, x, anchor in columns:
            text(draw, (x, y + 84), label, font("SemiBold", 20), MUTED, anchor)
        for i, row in enumerate(team["players"][:5]):
            top = y + 116 + i * ROW_H
            mid = top + ROW_H // 2
            if row["is_target"]:
                draw.rectangle((24, top, W - 24, top + ROW_H), fill=(70, 42, 25))
                draw.rectangle((24, top, 30, top + ROW_H), fill=ORANGE)
            elif i % 2:
                draw.rectangle((24, top, W - 24, top + ROW_H), fill=PANEL2)
            paste(img, level_icon(row["level"], 40), (44, top + 9))
            row_flag = get_flag(row.get("country"))
            if row_flag is not None:
                row_flag = row_flag.resize((36, int(36 * row_flag.height / row_flag.width)), Image.LANCZOS)
                paste(img, row_flag, (94, mid - row_flag.height // 2))
            nick_color = ORANGE if row["is_target"] else PREMADE if row["is_premade"] else TXT
            text(draw, (150, mid), row["nickname"],
                 fit_text(draw, row["nickname"], "SemiBold", 28, 460), nick_color, "lm")
            kd = row["kills"] / row["deaths"] if row["deaths"] else float(row["kills"])
            values = [str(row["kills"]), str(row["deaths"]), str(row["assists"]),
                      f"{kd:.2f}", f"{row['adr']:.0f}", str(row["hs"])]
            for (label, x, _), value in zip(columns[1:], values):
                color = TXT
                if label == "K/D":
                    color = GREEN if kd >= 1.1 else RED if kd < 0.9 else TXT
                text(draw, (x, mid), value, font("Medium", 28), color, "mm")
        y += TEAM_H + 24

    # extra stats chips
    text(draw, (32, y + 4), "STATYSTYKI MECZU", font("Bold", 24), MUTED)
    cx_, cy_ = 24, y + 46
    for label, value in data["extra"]:
        cw = int(draw.textlength(label, font=font("Medium", 22))
                 + draw.textlength(value, font=font("Bold", 26)) + 44)
        if cx_ + cw > W - 24:
            cx_, cy_ = 24, cy_ + 62
        draw.rounded_rectangle((cx_, cy_, cx_ + cw, cy_ + 50), 10, fill=PANEL)
        text(draw, (cx_ + 16, cy_ + 25), label, font("Medium", 22), MUTED, "lm")
        text(draw, (cx_ + cw - 16, cy_ + 25), value, font("Bold", 26), TXT, "rm")
        cx_ += cw + 12

    img = img.crop((0, 0, W, cy_ + 74))
    buffer = io.BytesIO()
    img.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()
