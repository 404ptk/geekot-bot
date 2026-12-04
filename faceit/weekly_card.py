"""Renders the weekly Faceit summary (tygodniówka) as one image, in the /last and /faceit style."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import (
    BG, CT_COL, GREEN, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TXT, WIDE_W, YELLOW,
    fetch_image, fit_text, font, level_icon, nick_font, paste, position_for, grade, text, to_png,
)

ROOT = Path(__file__).resolve().parent.parent
FACEIT_LOGO = ROOT / "images/fc-lvl/faceitlogo.webp"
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


def draw_icon(name, size, color):
    """Simple line icons drawn at 4x and downsampled for smooth edges."""
    scale = 4
    n = size * scale
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = max(2, int(n * 0.09))  # stroke width

    def P(x, y):
        return (x * n, y * n)

    if name == "crown":
        d.polygon([P(.12, .78), P(.12, .32), P(.33, .52), P(.5, .2), P(.67, .52), P(.88, .32), P(.88, .78)], fill=color)
        for cx, cy in ((.12, .27), (.5, .15), (.88, .27)):
            d.ellipse((P(cx - .06, cy - .06), P(cx + .06, cy + .06)), fill=color)
    elif name == "frown":
        d.ellipse((P(.1, .1), P(.9, .9)), outline=color, width=w)
        d.ellipse((P(.31, .33), P(.41, .43)), fill=color)
        d.ellipse((P(.59, .33), P(.69, .43)), fill=color)
        d.arc((P(.3, .58), P(.7, .9)), 200, 340, fill=color, width=w)
    elif name == "hourglass":
        d.line((P(.2, .12), P(.8, .12)), fill=color, width=w)
        d.line((P(.2, .88), P(.8, .88)), fill=color, width=w)
        d.line((P(.27, .12), P(.5, .5), P(.73, .12)), fill=color, width=w, joint="curve")
        d.line((P(.27, .88), P(.5, .5), P(.73, .88)), fill=color, width=w, joint="curve")
        d.polygon([P(.33, .86), P(.5, .64), P(.67, .86)], fill=color)
    elif name == "trend_down":
        d.line((P(.1, .25), P(.38, .52), P(.55, .38), P(.86, .74)), fill=color, width=w, joint="curve")
        d.polygon([P(.92, .82), P(.62, .8), P(.88, .54)], fill=color)
    elif name == "bolt":
        d.polygon([P(.58, .06), P(.2, .56), P(.46, .56), P(.38, .94), P(.8, .4), P(.53, .4)], fill=color)
    elif name == "crosshair":
        d.ellipse((P(.18, .18), P(.82, .82)), outline=color, width=w)
        for a, b in (((.5, .04), (.5, .34)), ((.5, .66), (.5, .96)), ((.04, .5), (.34, .5)), ((.66, .5), (.96, .5))):
            d.line((P(*a), P(*b)), fill=color, width=w)
        d.ellipse((P(.44, .44), P(.56, .56)), fill=color)
    elif name == "entry":
        d.line((P(.55, .12), P(.86, .12), P(.86, .88), P(.55, .88)), fill=color, width=w, joint="curve")
        d.line((P(.1, .5), P(.6, .5)), fill=color, width=w)
        d.polygon([P(.7, .5), P(.44, .27), P(.44, .73)], fill=color)
    elif name == "shield":
        d.polygon([P(.5, .06), P(.88, .2), P(.84, .56), P(.5, .94), P(.16, .56), P(.12, .2)], fill=color)
        d.line((P(.32, .5), P(.46, .65), P(.7, .36)), fill=PANEL, width=w, joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def draw_header(img, draw, data, x, y, width):
    """Title block at the top of the left column; the faded Faceit logo, cut by the right edge, underlines the title."""
    height = 150
    panel = Image.new("RGB", (width, height), PANEL)
    if FACEIT_LOGO.exists():
        logo = Image.open(FACEIT_LOGO).convert("RGBA").resize((250, 250), Image.LANCZOS)
        logo.putalpha(logo.getchannel("A").point(lambda a: int(a * 0.13)))
        panel.paste(logo, (width - 205, -40), logo)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), 14, fill=255)
    img.paste(panel, (x, y), mask)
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
    for label, nick, value, color, icon, streak in awards:
        h = AWARD_H - 12
        # tinted gradient from the award colour into the panel, with a faded copy of the icon
        card = Image.new("RGB", (width, h), PANEL2)
        cd = ImageDraw.Draw(card)
        for i in range(width):
            t = max(0.0, 1 - i / (width * 0.75))
            cd.line((i, 0, i, h), fill=mix(PANEL2, color, 0.22 * t))
        ghost = draw_icon(icon, 120, color)
        ghost.putalpha(ghost.getchannel("A").point(lambda a: int(a * 0.07)))
        card.paste(ghost, (int(width * 0.52), (h - 120) // 2 + 14), ghost)
        mask = Image.new("L", (width, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, h - 1), 12, fill=255)
        img.paste(card, (x, y), mask)
        draw.rounded_rectangle((x, y, x + 6, y + h), 3, fill=color)

        draw.ellipse((x + 22, y + h // 2 - 28, x + 78, y + h // 2 + 28), fill=mix(PANEL, color, 0.22))
        paste(img, draw_icon(icon, 32, color), (x + 34, y + h // 2 - 16))
        tx = x + 96
        text(draw, (tx, y + 22), label, font("Bold", 22), color, "lm")
        size = 34
        while size > 20 and draw.textlength(nick, font=nick_font(size)) > width - 300:
            size -= 2
        text(draw, (tx, y + 58), nick, nick_font(size), TXT, "lm")
        if streak > 1:  # same winner as in the previous summary(ies)
            bx = tx + draw.textlength(nick, font=nick_font(size)) + 12
            label_w = draw.textlength(f"×{streak}", font=font("Bold", 20))
            draw.rounded_rectangle((bx, y + 45, bx + label_w + 20, y + 71), 13, fill=mix(PANEL, color, 0.35),
                                   outline=color, width=2)
            text(draw, (bx + 10 + label_w / 2, y + 58), f"×{streak}", font("Bold", 20), TXT, "mm")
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
        size = 36
        while size > 22 and draw.textlength(p["nick"], font=nick_font(size)) > 420:
            size -= 2
        text(draw, (x + 100, mid - 14), p["nick"], nick_font(size), TXT, "lm")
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
    y = draw_header(img, draw, data, 28, 28, left_w) + 16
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
