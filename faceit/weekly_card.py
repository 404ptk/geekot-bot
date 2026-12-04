"""Renders the weekly Faceit summary (tygodniówka) as one image, in the /last and /faceit style."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import (
    BG, CT_COL, GREEN, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TXT, WIDE_W, YELLOW,
    fetch_image, fit_text, font, level_icon, nick_font, paste, position_for, grade, text, to_png,
)

ROOT = Path(__file__).resolve().parent.parent
EMOJI_DIR = ROOT / "images/emoji/twemoji"
# Twemoji graphics by Twitter / jdecked, CC-BY 4.0
EMOJI_URL = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@15.1.0/assets/72x72/{code}.png"
ROW_H = 92


def mix(base, color, amount):
    return tuple(int(b + (c - b) * amount) for b, c in zip(base, color))

AWARD_H = 96


def circle_avatar(image, size):
    if image is None:
        return None
    image = ImageOps.fit(image.convert("RGBA"), (size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4, size * 4), fill=255)
    image.putalpha(mask.resize((size, size), Image.LANCZOS))
    return image


def get_emoji(code):
    """Twemoji PNG for a codepoint (e.g. "1f410"), downloaded once and cached like the flags."""
    path = EMOJI_DIR / f"{code}.png"
    if path.exists():
        try:
            return Image.open(path).convert("RGBA")
        except OSError:
            path.unlink(missing_ok=True)
    emoji = fetch_image(EMOJI_URL.format(code=code))
    if emoji is not None:
        EMOJI_DIR.mkdir(parents=True, exist_ok=True)
        emoji.save(path)
    return emoji


def draw_header(draw, data, x, y, width):
    """Title block at the top of the left column."""
    height = 150
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=ORANGE)
    title_font = nick_font(44)
    while draw.textlength("PODSUMOWANIE TYGODNIA", font=title_font) > width - 48 and title_font.size > 28:
        title_font = nick_font(title_font.size - 2)
    text(draw, (x + 24, y + 62), "PODSUMOWANIE ", title_font, TXT, "ls")
    tx = x + 24 + draw.textlength("PODSUMOWANIE ", font=title_font)
    text(draw, (tx, y + 62), "TYGODNIA", title_font, ORANGE, "ls")
    text(draw, (x + 24, y + 94), data["period"], fit_text(draw, data["period"], "SemiBold", 24, width - 48, 16),
         TXT, "lm")
    games = sum(p["games"] for p in data["players"])
    text(draw, (x + 24, y + 126), f"{len(data['players'])} graczy  ·  {games} gier", font("Medium", 22), MUTED, "lm")
    return y + height


def draw_awards(img, draw, awards, x, y, width):
    for label, nick, value, color, emoji_code in awards:
        h = AWARD_H - 12
        # tinted gradient from the award colour into the panel, with a faded emoji on the right
        card = Image.new("RGB", (width, h), PANEL2)
        cd = ImageDraw.Draw(card)
        for i in range(width):
            t = max(0.0, 1 - i / (width * 0.75))
            cd.line((i, 0, i, h), fill=mix(PANEL2, color, 0.22 * t))
        emoji = get_emoji(emoji_code)
        if emoji is not None:
            ghost = emoji.resize((120, 120), Image.LANCZOS)
            ghost.putalpha(ghost.getchannel("A").point(lambda a: int(a * 0.06)))
            card.paste(ghost, (int(width * 0.52), (h - 120) // 2 + 14), ghost)
        mask = Image.new("L", (width, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, h - 1), 12, fill=255)
        img.paste(card, (x, y), mask)
        draw.rounded_rectangle((x, y, x + 6, y + h), 3, fill=color)

        if emoji is not None:
            draw.ellipse((x + 22, y + h // 2 - 28, x + 78, y + h // 2 + 28), fill=mix(PANEL, color, 0.25))
            paste(img, emoji.resize((36, 36), Image.LANCZOS), (x + 32, y + h // 2 - 18))
        tx = x + 96
        text(draw, (tx, y + 26), label, font("Bold", 18), color, "lm")
        text(draw, (tx, y + 58), nick, fit_text(draw, nick, "Bold", 30, width - 300), TXT, "lm")
        text(draw, (x + width - 22, y + h // 2), value, font("Bold", 30), TXT, "rm")
        y += AWARD_H
    return y


def draw_players(img, draw, players, avatars, x, y, width):
    def col(offset):
        return x + offset
    columns = [("ELO", col(600), "ma"), ("GRY", col(710), "ma"), ("W / L", col(810), "ma"),
               ("K/D", col(920), "ma"), ("ADR", col(1020), "ma"), ("ENTRY", col(1110), "ma"),
               ("CLUTCH", col(1200), "ma")]
    height = 64 + ROW_H * len(players) + 10
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=CT_COL)
    text(draw, (x + 100, y + 40), "GRACZ", font("SemiBold", 19), MUTED, "lm")
    for label, cx, anchor in columns:
        text(draw, (cx, y + 40), label, font("SemiBold", 19), MUTED, "mm")
    for i, p in enumerate(players):
        top = y + 64 + i * ROW_H
        mid = top + ROW_H // 2
        if i % 2:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=PANEL2)
        paste(img, avatars.get(p["nick"]), (x + 22, mid - 32))
        badge = level_icon(p["level"], 30) if p.get("level") else None
        paste(img, badge, (x + 66, mid + 4))
        text(draw, (x + 100, mid - 12), p["nick"], fit_text(draw, p["nick"], "Bold", 30, 420), TXT, "lm")
        if p["partner"]:
            partner = f"najczęściej z: {p['partner'][0]} ({p['partner'][1]})"
        else:
            partner = "solo"
        sub = f"premade {p['premade']:.0f}%  ·  {partner}"
        text(draw, (x + 100, mid + 22), sub, fit_text(draw, sub, "Medium", 19, 430, 14), MUTED, "lm")

        # ELO now + change since the snapshot
        elo = str(p["elo"]) if p["elo"] is not None else "—"
        diff = p["elo_diff"]
        # without a saved start ELO there is no second line, so the value is centred like K/D
        text(draw, (columns[0][1], mid - 12 if diff is not None else mid), elo, font("Bold", 30), TXT, "mm")
        if diff is not None:
            diff_color = GREEN if diff > 0 else RED if diff < 0 else MUTED
            text(draw, (columns[0][1], mid + 22), f"{diff:+d}" if diff else "±0", font("Bold", 21), diff_color, "mm")

        text(draw, (columns[1][1], mid), str(p["games"]), font("Bold", 30), TXT, "mm")
        winrate = p["wins"] / p["games"] if p["games"] else 0
        wr_color = GREEN if winrate >= 0.55 else RED if winrate < 0.45 else YELLOW
        text(draw, (columns[2][1], mid - 12), f"{p['wins']} / {p['losses']}", font("Medium", 26), TXT, "mm")
        text(draw, (columns[2][1], mid + 22), f"{100 * winrate:.0f}%", font("Bold", 21), wr_color, "mm")
        for (metric, value, shown), (_, cx, _) in zip(
                (("kd", p["kd"], f"{p['kd']:.2f}"), ("adr", p["adr"], f"{p['adr']:.0f}")), columns[3:5]):
            _, color = grade(position_for(metric, value))
            text(draw, (cx, mid), shown, font("Bold", 30), color, "mm")
        for (rate, count), (_, cx, _) in zip(((p["entry_wr"], p["entry_count"]), (p["clutch_wr"], p["clutch_count"])),
                                              columns[5:7]):
            if count:
                text(draw, (cx, mid - 12), f"{rate:.0f}%", font("Medium", 26), TXT, "mm")
                text(draw, (cx, mid + 22), f"z {count}", font("Medium", 19), MUTED, "mm")
            else:
                text(draw, (cx, mid), "—", font("Medium", 26), MUTED, "mm")
    return y + height


def render_weekly(data):
    """Returns PNG bytes; see collect_weekly_data in faceit/tygodniowka.py for the data shape."""
    players = data["players"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        images = list(pool.map(lambda p: circle_avatar(fetch_image(p["avatar"]), 64) if p.get("avatar") else None,
                               players))
    avatars = {p["nick"]: image for p, image in zip(players, images)}

    img = Image.new("RGB", (WIDE_W, 2400), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)
    left_w = LEFT_W - 56
    y = draw_header(draw, data, 28, 28, left_w) + 16
    awards_bottom = draw_awards(img, draw, data["awards"], 28, y, left_w)
    if players:
        table_bottom = draw_players(img, draw, players, avatars, LEFT_W, 28, WIDE_W - LEFT_W - 28)
    else:
        table_bottom = 128
        text(draw, (LEFT_W + 20, 80), "Nikt nie zagrał w tym okresie.", font("SemiBold", 30), MUTED, "lm")
    bottom = max(awards_bottom, table_bottom) + 16
    text(draw, (WIDE_W - 28, bottom + 10), "Aby być na liście, zagraj co najmniej jedną grę w tygodniu.",
         font("Medium", 19), MUTED, "rm")
    return to_png(img.crop((0, 0, WIDE_W, bottom + 40)))
