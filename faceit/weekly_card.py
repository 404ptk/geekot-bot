"""Renders the weekly Faceit summary (tygodniówka) as one image, in the /last and /faceit style."""
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import (
    level_hex,
    BG, CT_COL, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TRACK, TXT, WIDE_W, YELLOW,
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
    # hexagon (pointy top), the avatar shape of the badge-style cards; the name is kept for the callers
    n = size * 4
    r = n / 2
    points = [(r + r * math.cos(math.radians(60 * i + 30)), r + r * math.sin(math.radians(60 * i + 30))) for i in range(6)]
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(points, fill=255)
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
    columns = [("ELO", col(500), "ma"), ("GRY", col(580), "ma"), ("W / L", col(658), "ma"),
               ("K/D", col(740), "ma"), ("ADR", col(822), "ma"), ("ENTRY", col(1115), "ma"),
               ("CLUTCH", col(1200), "ma"), ("KILLE", col(1005), "ma"), ("KPR", col(905), "ma")]
    height = 64 + ROW_H * len(players) + 10
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    text(draw, (x + 100, y + 40), "GRACZ", font("SemiBold", 19), MUTED, "lm")
    for label, cx, anchor in columns:
        text(draw, (cx, y + 40), label, font("SemiBold", 19), MUTED, "mm")
    for i, p in enumerate(players):
        top = y + 64 + i * ROW_H
        mid = top + ROW_H // 2
        if i % 2:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=PANEL2)
        paste(img, avatars.get(p["nick"]), (x + 22, mid - 32))
        badge = level_hex(p["level"], 32) if p.get("level") else None
        paste(img, badge, (x + 66, mid + 4))
        size = 36
        while size > 22 and draw.textlength(p["nick"], font=nick_font(size)) > 340:
            size -= 2
        text(draw, (x + 100, mid - 14), p["nick"], nick_font(size), TXT, "lm")
        if p["partner"]:
            partner = f"{p['partner'][0]} ({p['partner'][1]})"
        else:
            partner = "solo"
        sub = f"premade {p['premade']:.0f}%  ·  {partner}"
        text(draw, (x + 100, mid + 22), sub, fit_text(draw, sub, "Medium", 19, 350, 14), MUTED, "lm")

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
                (("kd", p["kd"], f"{p['kd']:.2f}"), ("adr", p["adr"], f"{p['adr']:.0f}"),
                 ("kpr", p["kpr"], f"{p['kpr']:.2f}")), columns[3:5] + columns[8:9]):
            _, color = grade(position_for(metric, value))
            text(draw, (cx, mid), shown, font("Bold", 30), color, "mm")
        for (rate, count), (_, cx, _) in zip(((p["entry_wr"], p["entry_count"]), (p["clutch_wr"], p["clutch_count"])),
                                              columns[5:7]):
            if count:
                text(draw, (cx, mid - 12), f"{rate:.0f}%", font("Medium", 26), TXT, "mm")
                text(draw, (cx, mid + 22), f"z {count}", font("Medium", 19), MUTED, "mm")
            else:
                text(draw, (cx, mid), "—", font("Medium", 26), MUTED, "mm")
        # kills: total in the week + average per match
        kx = columns[7][1]
        text(draw, (kx, mid - 12), str(p["total_kills"]), font("Bold", 30), TXT, "mm")
        text(draw, (kx, mid + 22), f"{p['avg_kills']:.1f} / mecz", font("Medium", 19), MUTED, "mm")
    return y + height


def sad_face(size, color):
    """A big sad face with a tear, drawn at 4x for smooth edges."""
    k = 4
    n = size * k
    face = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(face)
    w = int(n * 0.045)

    def P(x, y):
        return (x * n, y * n)

    d.ellipse((P(.04, .04), P(.96, .96)), fill=mix(PANEL, color, 0.16) + (255,), outline=color + (255,), width=w)
    # eyes and droopy brows
    for cx, sign in ((.34, -1), (.66, 1)):  # brows rise towards the middle: sad, not angry
        d.ellipse((P(cx - .055, .38), P(cx + .055, .5)), fill=color + (255,))
        d.line((P(cx - .11, .3 - .045 * sign), P(cx + .11, .3 + .045 * sign)), fill=color + (255,), width=w,
               joint="curve")
    d.arc((P(.27, .64), P(.73, .98)), 200, 340, fill=color + (255,), width=w)
    # tear under the left eye
    tear = (120, 190, 255, 255)
    d.polygon([P(.3, .52), P(.265, .63), P(.335, .63)], fill=tear)
    d.ellipse((P(.262, .595), P(.338, .675)), fill=tear)
    return face.resize((size, size), Image.LANCZOS)


def render_empty_week(data):
    """The weekly card for a week nobody played: a sad, rainy, empty scoreboard."""
    from faceit.level_card import glow, hex_grid, noise, particles

    width, height = WIDE_W, 760
    sad = (93, 156, 236)
    img = Image.new("RGBA", (width, height), BG + (255,))
    img.alpha_composite(glow((width, height), (1290, 380), 520, sad, 0.35))
    hex_grid(img, (255, 255, 255), 10)
    draw = ImageDraw.Draw(img)

    # ghost of an empty scoreboard behind the face
    tx, tw = LEFT_W, width - LEFT_W - 28
    draw.rounded_rectangle((tx, 28, tx + tw, height - 28), 14, fill=PANEL)
    draw.rounded_rectangle((tx, 28, tx + tw, 34), 3, fill=CT_COL)
    text(draw, (tx + 100, 68), "GRACZ", font("SemiBold", 19), MUTED, "lm")
    for label, off in (("ELO", 500), ("GRY", 580), ("W / L", 658), ("K/D", 740), ("ADR", 822), ("KPR", 905), ("KILLE", 1005)):
        text(draw, (tx + off, 68), label, font("SemiBold", 19), MUTED, "mm")
    for i in range(7):
        top = 92 + i * 92
        if top + 92 > height - 40:
            break
        if i % 2:
            draw.rectangle((tx, top, tx + tw, top + 92), fill=PANEL2)
        mid = top + 46
        draw.ellipse((tx + 22, mid - 30, tx + 82, mid + 30), outline=TRACK, width=3)
        draw.rounded_rectangle((tx + 100, mid - 10, tx + 100 + 180 + (i * 53) % 120, mid + 10), 10, fill=TRACK)
        for off in (600, 710, 810, 920, 1020):
            text(draw, (tx + off, mid), "—", font("Medium", 28), TRACK, "mm")
    # rain over the empty table, then the face
    particles(img, (tx + 20, 40, tx + tw - 20, height - 40), sad, up=False, count=90, seed=11)
    face_size = 330
    fx, fy = tx + tw // 2 - face_size // 2, height // 2 - face_size // 2 - 10
    img.alpha_composite(glow((width, height), (fx + face_size // 2, fy + face_size // 2), 300, sad, 0.45))
    img.alpha_composite(sad_face(face_size, sad), (fx, fy))
    draw = ImageDraw.Draw(img)
    pill_w = 420
    px = tx + tw // 2 - pill_w // 2
    py = fy + face_size + 22
    draw.rounded_rectangle((px, py, px + pill_w, py + 52), 26, fill=PANEL2 + (255,), outline=sad + (255,), width=2)
    text(draw, (px + pill_w // 2, py + 26), "0 meczów  ·  0 killi  ·  0 ELO", font("Bold", 24), TXT, "mm")

    # left column: the usual header and a short message
    left_w = LEFT_W - 56
    rgb = img.convert("RGB")
    draw = ImageDraw.Draw(rgb)
    y = draw_header(rgb, draw, data, 28, 28, left_w) + 40
    text(draw, (28, y + 30), "CISZA NA", nick_font(58), TXT, "lm")
    text(draw, (28, y + 92), "SERWERACH", nick_font(58), CT_COL, "lm")
    y += 150
    for line in ("W tym tygodniu nikt z ekipy", "nie zagrał ani jednego meczu."):
        text(draw, (28, y), line, font("Medium", 26), MUTED, "lm")
        y += 38
    y += 30
    chips = [("Wymówki", "∞"), ("Tęsknota", "100%"), ("Nagrody", "0")]
    cx = 28
    for label, value in chips:
        cw = int(draw.textlength(label, font=font("Medium", 22)) + draw.textlength(value, font=font("Bold", 26)) + 44)
        draw.rounded_rectangle((cx, y, cx + cw, y + 50), 10, fill=PANEL)
        text(draw, (cx + 16, y + 25), label, font("Medium", 22), MUTED, "lm")
        text(draw, (cx + cw - 16, y + 25), value, font("Bold", 26), TXT, "rm")
        cx += cw + 12
    text(draw, (28, height - 40), "Zagrajcie coś, to w przyszłym tygodniu będą nagrody.", font("Medium", 20), GREY,
         "lm")
    noise_img = rgb.convert("RGBA")
    noise(noise_img, 6)
    return to_png(noise_img.convert("RGB"))


def render_weekly(data):
    """Returns PNG bytes; see collect_weekly_data in faceit/tygodniowka.py for the data shape."""
    players = data["players"]
    if not players:
        return render_empty_week(data)
    with ThreadPoolExecutor(max_workers=6) as pool:
        images = list(pool.map(lambda p: circle_avatar(fetch_image(p["avatar"]), 64) if p.get("avatar") else None,
                               players))
    avatars = {p["nick"]: image for p, image in zip(players, images)}

    from faceit.level_card import glow, hex_grid, noise, particles

    # the height is known only after drawing: measure first on a scratch canvas
    scratch = Image.new("RGB", (WIDE_W, 2400), BG)
    sd = ImageDraw.Draw(scratch)
    left_w = LEFT_W - 56
    y0 = draw_header(scratch, sd, data, 28, 28, left_w) + 16
    bottom = max(draw_awards(scratch, sd, data["awards"], 28, y0, left_w),
                 draw_players(scratch, sd, players, avatars, LEFT_W, 28, WIDE_W - LEFT_W - 28)) + 28

    # same atmosphere as the empty week: glows, hex grid, sparks rising in the gaps
    size = (WIDE_W, bottom)
    bg = Image.new("RGBA", size, BG + (255,))
    bg.alpha_composite(glow(size, (260, 120), 560, ORANGE, 0.22))
    bg.alpha_composite(glow(size, (1290, bottom // 2), 760, CT_COL, 0.2))
    hex_grid(bg, (255, 255, 255), 10)
    particles(bg, (20, 40, WIDE_W - 20, bottom - 20), ORANGE, up=True, count=70, seed=5)
    img = bg.convert("RGB")
    draw = ImageDraw.Draw(img)
    draw_header(img, draw, data, 28, 28, left_w)
    draw_awards(img, draw, data["awards"], 28, y0, left_w)
    draw_players(img, draw, players, avatars, LEFT_W, 28, WIDE_W - LEFT_W - 28)
    out = img.convert("RGBA")
    noise(out, 6)
    return to_png(out.convert("RGB"))
