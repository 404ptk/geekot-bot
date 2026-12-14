"""Renders the /last match card image with Pillow."""
import io
import logging
from pathlib import Path

import requests
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "images/font/inter"
LEVEL_DIR = ROOT / "images/fc-lvl"
FLAG_DIR = ROOT / "images/flags"
FLAG_URL = "https://flagcdn.com/w80/{code}.png"

ROW_H = 58
TEAM_H = 70 + 46 + ROW_H * 5

BG = (16, 18, 23)
PANEL = (24, 27, 34)
PANEL2 = (30, 34, 42)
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


def nick_font(size):
    """Nicknames, team and map names: Chakra Petch Bold (squared, esports-like; OFL, images/font/chakra)."""
    key = ("nick", size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(ROOT / "images/font/chakra/ChakraPetch-Bold.ttf"), size)
    return _fonts[key]


def fit_nick(draw, value, size, max_width, min_size=28):
    while size > min_size and draw.textlength(value, font=nick_font(size)) > max_width:
        size -= 2
    return nick_font(size)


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


# Faceit's own level colours
LEVEL_COLORS = {1: (238, 238, 238), 2: (28, 227, 0), 3: (28, 227, 0), 4: (255, 192, 0), 5: (255, 192, 0),
                6: (255, 192, 0), 7: (255, 192, 0), 8: (255, 102, 0), 9: (255, 102, 0), 10: (254, 31, 0)}


def corner_level_glow(img, level, box, radius=360, strength=0.65):
    """Soft light in the level's colour spreading from the top-left corner of box (x0, y0, x1, y1)."""
    color = LEVEL_COLORS.get(level)
    if color is None:
        return
    x0, y0, x1, y1 = box
    w, h = min(radius, x1 - x0), min(radius, y1 - y0)
    small = 64  # draw the falloff small and scale it up: smooth and cheap
    mask = Image.new("L", (small, small))
    pixels = mask.load()
    for yy in range(small):
        for xx in range(small):
            d = ((xx / small) ** 2 + (yy / small) ** 2) ** 0.5
            pixels[xx, yy] = int(255 * strength * max(0.0, 1 - d) ** 2.2)
    mask = mask.resize((w, h), Image.BICUBIC)
    img.paste(Image.new(img.mode, (w, h), color if img.mode == "RGB" else color + (255,)), (x0, y0), mask)


def smooth_badge(level, size, color, glow_strength=1.0, dim=1.0):
    """Level icon with an anti-aliased edge, a thin light rim and a soft coloured halo."""
    pad = int(size * 0.45)
    out = Image.new("RGBA", (size + 2 * pad, size + 2 * pad), (0, 0, 0, 0))
    src = Image.open(ROOT / f"images/fc-lvl/{level}.png").convert("RGBA") if 1 <= level <= 10 else None
    if src is None:
        return out
    big = size * 4
    src = src.resize((big, big), Image.LANCZOS)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((10, 10, big - 10, big - 10), fill=255)   # cut the hard pixel edge
    src.putalpha(ImageChops.multiply(src.getchannel("A"), mask))
    icon = src.resize((size, size), Image.LANCZOS)
    if dim < 1:
        icon.putalpha(icon.getchannel("A").point(lambda v: int(v * dim)))
    # halo: blurred silhouette in the level colour, two radii
    if glow_strength:
        sil = Image.new("RGBA", out.size, color + (0,))
        alpha = Image.new("L", out.size, 0)
        alpha.paste(icon.getchannel("A"), (pad, pad))
        for radius, k in ((size * 0.28, 0.9), (size * 0.09, 0.8)):
            blurred = alpha.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: int(min(255, v * k * glow_strength)))
            sil.putalpha(blurred)
            out.alpha_composite(sil)
    out.alpha_composite(icon, (pad, pad))
    # rim light, drawn at 4x
    rim = Image.new("RGBA", (out.width * 4, out.height * 4), (0, 0, 0, 0))
    r0 = pad * 4 + 6
    ImageDraw.Draw(rim).ellipse((r0, r0, rim.width - r0, rim.height - r0), outline=color + (int(150 * dim),),
                                width=max(4, size // 40))
    out.alpha_composite(rim.resize(out.size, Image.LANCZOS))
    return out




def paste_level_badge(img, level, xy, size, box):
    """Level icon for the photo panels: smooth edge, a light rim and a soft halo, clipped to the panel box."""
    color = LEVEL_COLORS.get(level)
    if color is None:
        paste(img, level_icon(level, size), xy)
        return
    badge = smooth_badge(level, size, color, glow_strength=0.75, dim=0.9)
    pad = (badge.width - size) // 2
    x, y = xy[0] - pad, xy[1] - pad
    x0, y0, x1, y1 = box
    left, top = max(0, x0 - x), max(0, y0 - y)
    right, bottom = min(badge.width, x1 - x), min(badge.height, y1 - y)
    badge = badge.crop((left, top, right, bottom))
    img.paste(badge, (x + left, y + top), badge)

def mix(base, color, amount):
    return tuple(int(b + (c - b) * amount) for b, c in zip(base, color))



def _hex_points(cx, cy, r, rotation=30):
    import math
    return [(cx + r * math.cos(math.radians(60 * i + rotation)), cy + r * math.sin(math.radians(60 * i + rotation)))
            for i in range(6)]


def result_chip(draw, box, fill):
    """W/L marker: a small flat hexagon in the box (x0, y0, x1, y1) instead of the old rounded square."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    draw.polygon(_hex_points(cx, cy, (y1 - y0) / 2 * 1.08), fill=fill)  # pointy top: narrower, keeps gaps


def level_hex(level, size):
    """Faceit level icon for table rows: the real Faceit level art (kept as a name for the callers)."""
    return level_icon(level, size)


def section_title(draw, xy, label, fnt, anchor="lm"):
    """Section heading in the badge style: a small orange diamond, then the label with wider letter spacing."""
    x, y = xy
    if anchor != "lm":  # top-anchored callers: move to the vertical middle of the text
        y += (fnt.getbbox("A")[3]) / 2
    d = fnt.size * 0.22
    draw.polygon([(x + d, y - d), (x + 2 * d, y), (x + d, y + d), (x, y)], fill=ORANGE)
    cx = x + 2 * d + fnt.size * 0.55
    for ch in label:
        text(draw, (cx, y), ch, fnt, MUTED, "lm")
        cx += draw.textlength(ch, font=fnt) + fnt.size * 0.14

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


# Thresholds (poor, good) for every metric; the standard (bar middle) lies halfway between them.
# Averages follow typical HLTV / Faceit level 8-10 values: rating and impact 1.00, KPR/DPR ~0.68,
# ADR ~75, survival ~32%, multi-kill rounds ~13%, entry success ~50%, K/D ~1.0.
THRESHOLDS = {
    "rating": (0.85, 1.15),
    "impact": (0.80, 1.20),
    "kpr": (0.56, 0.80),
    "dpr": (0.80, 0.56),
    "adr": (62, 88),
    "survival": (0.24, 0.40),
    "multikill": (0.07, 0.19),
    "entry": (0.35, 0.65),
    "kd": (0.85, 1.15),
}


def position_for(metric, value):
    poor, good = THRESHOLDS[metric]
    return bar_position(value, poor, good, higher_better=good > poor)


def estimate_kast(stats, rounds):
    """Faceit gives no per-round data, so KAST is estimated from match totals."""
    mk = stats.get("multikills", {})
    extra_kills = sum(mk.get(f"{n}k", 0) * (n - 1) for n in range(2, 6))
    kill_rounds = max(0, min(rounds, stats["kills"] - extra_kills))
    survived = max(0, rounds - stats["deaths"])
    died = rounds - survived
    # in rounds the player died, assume kills/assists spread evenly; ~10% of deaths get traded
    kill_share = kill_rounds / rounds
    assist_share = min(1.0, stats.get("assists", 0) / rounds)
    involved = 1 - (1 - kill_share) * (1 - assist_share) * 0.9
    return max(0.0, min(1.0, (survived + died * involved) / rounds))


def player_metrics(stats):
    rounds = max(1, stats["rounds"])
    kpr = stats["kills"] / rounds
    dpr = stats["deaths"] / rounds
    apr = stats.get("assists", 0) / rounds
    mk = stats.get("multikills", {})
    mk_share = sum(mk.values()) / rounds
    survival = max(0, rounds - stats["deaths"]) / rounds
    impact = 2.13 * kpr + 0.42 * apr - 0.41
    kast = estimate_kast(stats, rounds)
    # community reverse-engineered HLTV Rating 2.0 (KAST in percent)
    rating = (0.0073 * kast * 100 + 0.3591 * kpr - 0.5329 * dpr + 0.2372 * impact
              + 0.0032 * stats["adr"] + 0.1587)

    entry_count = stats.get("entry_count", 0)
    entry_rate = stats.get("entry_wins", 0) / entry_count if entry_count else None
    kd = stats["kills"] / stats["deaths"] if stats["deaths"] else float(stats["kills"])
    sides = [
        ("ENTRY %", f"{100 * entry_rate:.0f}%" if entry_rate is not None else "—",
         position_for("entry", entry_rate) if entry_rate is not None else None),
        ("K/D", f"{kd:.2f}", position_for("kd", kd)),
    ]
    bars = [
        ("IMPACT", f"{impact:.2f}", position_for("impact", impact)),
        ("DPR", f"{dpr:.2f}", position_for("dpr", dpr)),
        ("SURVIVAL", f"{100 * survival:.0f}%", position_for("survival", survival)),
        ("MULTI-KILL", f"{100 * mk_share:.1f}%", position_for("multikill", mk_share)),
        ("ADR", f"{stats['adr']:.1f}", position_for("adr", stats["adr"])),
        ("KPR", f"{kpr:.2f}", position_for("kpr", kpr)),
    ]
    return rating, sides, bars


def draw_player_panel(img, draw, player, x, y, size):
    from faceit.profile_card import draw_profile_panel  # local: profile_card imports this module
    draw_profile_panel(img, draw, player, x, y, size)


def draw_side_stat(draw, sx, cy, label, value, position, width=130):
    """Small centred stat next to the rating gauge: label, value, mini bar and grade."""
    word, color = grade(position) if position is not None else ("N/A", GREY)
    text(draw, (sx, cy - 104), label, font("SemiBold", 18), MUTED, "ma")
    text(draw, (sx, cy - 48), value, font("Bold", 44), color if position is not None else MUTED, "mm")
    left, by = sx - width // 2, cy - 12
    draw.rounded_rectangle((left, by, left + width, by + 8), 4, fill=TRACK)
    if position is not None:
        draw.rounded_rectangle((left, by, left + max(8, int(width * position)), by + 8), 4, fill=color)
    draw.line((sx, by - 3, sx, by + 11), fill=(200, 205, 215), width=2)
    text(draw, (sx, by + 18), word, font("SemiBold", 15), color, "ma")


def draw_rating(draw, cx, top, rating, sides, side_offset=210):
    r = 115
    cy = top + r + 25
    position = position_for("rating", rating)
    word, color = grade(position)
    draw.arc((cx - r, cy - r, cx + r, cy + r), 180, 360, fill=TRACK, width=12)
    draw.arc((cx - r, cy - r, cx + r, cy + r), 180, 180 + int(180 * position), fill=color, width=12)
    text(draw, (cx, cy - r + 28), word, font("SemiBold", 18), color, "ma")
    text(draw, (cx, cy - 2), f"{rating:.2f}", font("Bold", 66), TXT, "ms")
    text(draw, (cx, cy + 12), "RATING ≈2.0", font("SemiBold", 18), MUTED, "ma")
    for sign, (label, value, pos) in zip((-1, 1), sides):
        draw_side_stat(draw, cx + sign * side_offset, cy, label, value, pos)
    return cy + 40


def draw_bars(draw, bars, x, y, width, columns=3, gap=50, row_h=132):
    bw = (width - gap * (columns - 1)) // columns
    for i, (label, value, pos) in enumerate(bars):
        draw_stat_bar(draw, x + (i % columns) * (bw + gap), y + (i // columns) * row_h, bw, label, value, pos)
    return y + ((len(bars) + columns - 1) // columns) * row_h


def draw_mmr_panel(draw, mmr, x, y, width):
    """Team MMR comparison and how the player's ELO relates to his team's average."""
    if not mmr:
        return y
    cx = x + width // 2
    diff = mmr["team"] - mmr["enemy"]
    diff_color = GREEN if diff > 0 else RED if diff < 0 else MUTED
    section_title(draw, (x, y + 12), "MMR DRUŻYN", font("Bold", 20))
    text(draw, (cx, y + 12), f"{diff:+d}" if diff else "równo", font("Bold", 24), diff_color, "mm")
    y += 50
    text(draw, (cx - 34, y), str(mmr["team"]), font("Bold", 40), ORANGE, "rm")
    text(draw, (cx, y), "vs", font("SemiBold", 24), MUTED, "mm")
    text(draw, (cx + 34, y), str(mmr["enemy"]), font("Bold", 40), CT_COL, "lm")
    y += 38
    player_diff = mmr["player"] - mmr["team"]
    if player_diff > 0:
        arrow, label, color = "▼", f"Gra na MMR niższym o {player_diff} elo", GREEN
    elif player_diff < 0:
        arrow, label, color = "▲", f"Gra na MMR wyższym o {-player_diff} elo", RED
    else:
        arrow, label, color = "●", "Gra na średnim MMR drużyny", MUTED
    draw.rounded_rectangle((x, y, x + width, y + 50), 10, fill=PANEL2)
    text(draw, (x + 18, y + 25), arrow, font("Bold", 22), color, "lm")
    text(draw, (x + 50, y + 25), label, fit_text(draw, label, "SemiBold", 22, width - 70, 16), TXT, "lm")
    return y + 50


def draw_result_icon(draw, cx, cy, won, color, r=18):
    """Circle with a check mark (win), a cross (loss) or a question mark."""
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    if won is True:
        draw.line([(cx - 9, cy + 1), (cx - 3, cy + 8), (cx + 9, cy - 7)], fill=TXT, width=5, joint="curve")
    elif won is False:
        draw.line((cx - 7, cy - 7, cx + 7, cy + 7), fill=TXT, width=5)
        draw.line((cx - 7, cy + 7, cx + 7, cy - 7), fill=TXT, width=5)
    else:
        text(draw, (cx, cy), "?", font("Bold", 24), TXT, "mm")


def draw_match_strip(img, draw, match, x, y, width):
    from faceit.maps_card import map_image, tile_background  # local: maps_card imports this module

    result_color = GREEN if match["won"] is True else RED if match["won"] is False else MUTED
    # map art in the background, faded into the panel on both sides (same as the /maps tiles)
    art = map_image(match["map"], match.get("map_image"))
    strip = tile_background(art, (width, 76), result_color)
    mask = Image.new("L", (width, 76), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, 75), 12, fill=255)
    img.paste(strip, (x, y), mask)
    name = match["map"].capitalize()
    score = match.get("score") or "?"
    score_x = x + 296
    half_x = score_x + draw.textlength(score, font=font("Bold", 34)) + 14
    date_font = fit_text(draw, match["date"], "Medium", 28, width - 640, 18) if match.get("date") else None
    text(draw, (x + 35, y + 41), name, nick_font(40), (0, 0, 0), "lm")
    text(draw, (x + 32, y + 38), name, nick_font(40), TXT, "lm")
    draw_result_icon(draw, x + 266, y + 38, match["won"], result_color)

    def shadowed(xy, value, fnt, color, anchor):
        # same hard drop shadow as the map name, so the texts read on the map art
        text(draw, (xy[0] + 2, xy[1] + 2), value, fnt, (0, 0, 0), anchor)
        text(draw, xy, value, fnt, color, anchor)

    shadowed((score_x, y + 38), score, font("Bold", 34), result_color, "lm")
    if match.get("half"):
        shadowed((half_x, y + 38), f"|  ({match['half']})", font("SemiBold", 28), TXT, "lm")
    if date_font:
        shadowed((x + width - 24, y + 38), match["date"], date_font, TXT, "rm")
    return y + 76


def draw_team(img, draw, team, index, x, y, width):
    def cx(offset_from_right):
        return x + width - offset_from_right
    columns = [("K", cx(536), "ma"), ("D", cx(456), "ma"), ("A", cx(376), "ma"),
               ("K/D", cx(276), "ma"), ("ADR", cx(166), "ma"), ("HS%", cx(66), "ma")]
    team_color = ORANGE if index == 0 else CT_COL
    draw.rounded_rectangle((x, y, x + width, y + TEAM_H), 14, fill=PANEL)
    # glow of the team colour falling from the top line, clipped to the panel's rounded corners
    glow_h = 120
    glow = Image.new("RGB", (width, glow_h), PANEL)
    gd = ImageDraw.Draw(glow)
    for yy in range(glow_h):
        gd.line((0, yy, width, yy), fill=mix(PANEL, team_color, 0.22 * (1 - yy / glow_h) ** 2))
    mask = Image.new("L", (width, glow_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, glow_h + 20), 14, fill=255)
    img.paste(glow, (x, y), mask)
    name_size = 36
    while name_size > 24 and draw.textlength(team["name"], font=nick_font(name_size)) > width - 48:
        name_size -= 2
    text(draw, (x + 24, y + 40), team["name"], nick_font(name_size), TXT, "lm")
    text(draw, (x + 126, y + 84), "NICK", font("SemiBold", 20), MUTED)
    for label, col_x, anchor in columns:
        text(draw, (col_x, y + 84), label, font("SemiBold", 20), MUTED, anchor)
    for i, row in enumerate(team["players"][:5]):
        top = y + 116 + i * ROW_H
        mid = top + ROW_H // 2
        if row["is_target"]:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=(70, 42, 25))
        elif i % 2:
            draw.rectangle((x, top, x + width, top + ROW_H), fill=PANEL2)
        paste(img, level_hex(row["level"], 42), (x + 19, top + 8))
        row_flag = get_flag(row.get("country"))
        if row_flag is not None:
            row_flag = row_flag.resize((36, int(36 * row_flag.height / row_flag.width)), Image.LANCZOS)
            paste(img, row_flag, (x + 70, mid - row_flag.height // 2))
        premade = row["is_premade"] and not row["is_target"]
        nick_color = ORANGE if row["is_target"] else PREMADE if premade else TXT
        badge_w = 0
        if premade:  # one of our tracked players (not the one the card is about)
            badge_font = font("Bold", 15)
            badge_w = int(draw.textlength("PREMADE", font=badge_font)) + 20
        nick_font_ = fit_text(draw, row["nickname"], "SemiBold", 28, columns[0][1] - x - 170 - (badge_w + 12 if badge_w else 0))
        text(draw, (x + 126, mid), row["nickname"], nick_font_, nick_color, "lm")
        if premade:
            bx = x + 126 + int(draw.textlength(row["nickname"], font=nick_font_)) + 12
            draw.rounded_rectangle((bx, mid - 13, bx + badge_w, mid + 13), 13,
                                   fill=mix(PANEL2 if i % 2 else PANEL, PREMADE, 0.18), outline=PREMADE)
            text(draw, (bx + badge_w / 2, mid), "PREMADE", badge_font, PREMADE, "mm")
        kd = row["kills"] / row["deaths"] if row["deaths"] else float(row["kills"])
        values = [str(row["kills"]), str(row["deaths"]), str(row["assists"]),
                  f"{kd:.2f}", f"{row['adr']:.0f}", str(row["hs"])]
        for (label, col_x, _), value in zip(columns, values):
            color = TXT
            if label == "K/D":
                color = GREEN if kd >= 1.1 else RED if kd < 0.9 else TXT
            text(draw, (col_x, mid), value, font("Medium", 28), color, "mm")
    return y + TEAM_H


def draw_chips(draw, extra, x, y, width, title=True):
    if title:
        section_title(draw, (x + 8, y + 4), "STATYSTYKI MECZU", font("Bold", 24), "la")
        y += 46
    cx_, cy_ = x, y
    for label, value in extra:
        cw = int(draw.textlength(label, font=font("Medium", 22))
                 + draw.textlength(value, font=font("Bold", 26)) + 44)
        if cx_ + cw > x + width:
            cx_, cy_ = x, cy_ + 62
        draw.rounded_rectangle((cx_, cy_, cx_ + cw, cy_ + 50), 10, fill=PANEL)
        text(draw, (cx_ + 16, cy_ + 25), label, font("Medium", 22), MUTED, "lm")
        text(draw, (cx_ + cw - 16, cy_ + 25), value, font("Bold", 26), TXT, "rm")
        cx_ += cw + 12
    return cy_ + 50


def to_png(img):
    buffer = io.BytesIO()
    img.save(buffer, "PNG")  # optimize=True costs ~0.4 s for a 2% smaller file
    return buffer.getvalue()


WIDE_W = 1920
LEFT_W = 640


def atmosphere(size, accent, rising=True, seed=5):
    """Shared card background: soft accent glows, hex grid and drifting sparks (as on the weekly card)."""
    from faceit.level_card import glow, hex_grid, particles

    width, height = size
    bg = Image.new("RGBA", size, BG + (255,))
    bg.alpha_composite(glow(size, (LEFT_W + (width - LEFT_W) // 2, 0), 700, accent, 0.06))
    return bg.convert("RGB")


def finish(img, accent=None, hotspot=None):
    """Film grain over the finished card; with an accent the glow and hex grid also show through the panels
    of the right column, as if they were slightly translucent, plus an optional extra light at `hotspot`."""
    from faceit.level_card import glow, hex_grid, noise

    out = img.convert("RGBA")
    if False:  # the translucent hex-grid look is gone with the badge restyle
        size = out.size
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        layer.alpha_composite(glow(size, (LEFT_W + (size[0] - LEFT_W) // 2, size[1] // 2), 900, accent, 0.09))
        if hotspot is not None:
            layer.alpha_composite(glow(size, hotspot, 420, accent, 0.18))
        hex_grid(layer, (255, 255, 255), 7)
        layer.paste((0, 0, 0, 0), (0, 0, LEFT_W, size[1]))  # left column stays clean
        out.alpha_composite(layer)
    noise(out, 6)
    return to_png(out.convert("RGB"))


def render_card(data):
    """Horizontal (~16:10) card, which Discord previews much larger than a tall one.

    Returns PNG bytes; see collect_card_data in faceit/last.py for the data shape."""
    rating, sides, bars = player_metrics(data["stats"])
    won = data["match"].get("won")
    accent = GREEN if won is True else RED if won is False else CT_COL
    img = atmosphere((WIDE_W, 1400), accent, rising=won is not False)
    draw = ImageDraw.Draw(img)

    # left column: player, rating, bars
    draw.rectangle((0, 0, LEFT_W, 1400), fill=PANEL)
    draw_player_panel(img, draw, data["player"], 0, 0, (LEFT_W, 380))
    y = draw_rating(draw, LEFT_W // 2, 390, rating, sides, side_offset=218)
    left_bottom = draw_bars(draw, bars, 40, y + 20, LEFT_W - 80, columns=2, gap=60, row_h=128)
    left_bottom = draw_mmr_panel(draw, data["match"].get("mmr"), 40, left_bottom + 6, LEFT_W - 80) + 28

    # right column: match strip, teams, chips
    rx, rw = LEFT_W + 28, WIDE_W - LEFT_W - 56
    y = draw_match_strip(img, draw, data["match"], rx, 28, rw) + 20
    for index, team in enumerate(data["teams"]):
        y = draw_team(img, draw, team, index, rx, y, rw) + 20
    right_bottom = draw_chips(draw, data["extra"], rx, y, rw, title=False)

    height = max(left_bottom, right_bottom + 28)
    return finish(img.crop((0, 0, WIDE_W, height)), accent, (LEFT_W + 520, 66))
