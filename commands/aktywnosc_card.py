"""/aktywnosc card in the badge style of the level and ranking cards: the person, four stat tiles and a
calendar of the last 30 days with one hexagon per day, the greener the longer on voice."""
from datetime import timedelta

from PIL import Image, ImageDraw

from commands import levels_card as lc
from commands.ranking_card import fit_font
from faceit.last_card import GREY, MUTED, TXT, finish, font, text
from faceit.profile_card import mix

GREEN = (57, 211, 83)
WEEKDAYS = ["PN", "WT", "ŚR", "CZ", "PT", "SO", "ND"]


def _rgb(color):
    return tuple(color[:3])


def render_activity(*, name, role_color, avatar, stats, color_for_seconds, legend, etat_color, date_range,
                    format_duration, dni_label):
    """stats: result of compute_stats in commands/aktywnosc.py. legend: list of (label, color) for the scale.
    avatar: PIL image or None."""
    days = stats["days"]
    today = stats["today"]
    seconds = stats["seconds_by_day"]
    start = days[0]
    grid_start = start - timedelta(days=start.weekday())
    weeks = ((today + timedelta(days=6 - today.weekday())) - grid_start).days // 7 + 1

    cell_r, pitch_x, pitch_y = 42, 112, 92
    left_w = 520
    grid_w = 6 * pitch_x
    width = left_w + grid_w + 2 * cell_r + 90
    cal_top = 70
    height = max(700, cal_top + 34 + (weeks - 1) * pitch_y + 2 * cell_r + 110)
    accent = GREEN if stats["active_count"] else (110, 118, 129)
    img = lc.glow(Image.new("RGB", (width, height), lc.BG), accent, (left_w // 2, 170), 280, 45)
    draw = ImageDraw.Draw(img)

    # left: the person
    hx, hy, hr = left_w // 2, 175, 96
    frame = role_color or accent
    draw.polygon(lc.hexagon(hx, hy, hr + 14), fill=mix(lc.BG, frame, 0.35))
    draw.polygon(lc.hexagon(hx, hy, hr + 7), fill=lc.BG)
    draw.polygon(lc.hexagon(hx, hy, hr), fill=frame)
    lc._hex_avatar(img, avatar, (hx, hy), hr - 10, frame, name)
    draw = ImageDraw.Draw(img)
    lc.rank_title(draw, hx, 330, "Aktywność", accent, size=24, wings=60)
    nf = fit_font(draw, name, lambda s: font("Bold", s), 44, left_w - 80, 22)
    text(draw, (hx, 382), name, nf, role_color or TXT, "mm")
    text(draw, (hx, 420), f"kanały głosowe  ·  {date_range}", font("Medium", 18), MUTED, "mm")

    # left: 2x2 tiles
    tiles = [
        ("AKTYWNE DNI", f"{stats['active_count']}/{len(days)}"),
        ("ŁĄCZNIE 30 DNI", format_duration(stats["total_seconds"])),
        ("AKTUALNA SERIA", f"{stats['current_streak']} {dni_label(stats['current_streak'])}"),
        ("NAJDŁUŻSZA SERIA", f"{stats['longest_streak']} {dni_label(stats['longest_streak'])}"),
    ]
    gap, th = 14, 100
    tw = (left_w - 80 - gap) / 2
    for i, (label, value) in enumerate(tiles):
        x = 40 + (i % 2) * (tw + gap)
        ty = 460 + (i // 2) * (th + gap)
        draw.rounded_rectangle((x, ty, x + tw, ty + th), 14, fill=lc.PANEL)
        text(draw, (x + tw / 2, ty + 30), label, font("Bold", 15), MUTED, "mm")
        vf = fit_font(draw, value, lambda s: font("Bold", s), 32, tw - 24, 16)
        text(draw, (x + tw / 2, ty + 68), value, vf, TXT, "mm")

    # right: calendar, weekdays in columns, weeks in rows
    gx = left_w + 40 + cell_r
    draw.rounded_rectangle((left_w, 30, width - 30, height - 30), 18, fill=(20, 23, 29))
    for col, label in enumerate(WEEKDAYS):
        text(draw, (gx + col * pitch_x, cal_top), label, font("Bold", 16), MUTED, "mm")
    for week in range(weeks):
        for col in range(7):
            day = grid_start + timedelta(days=week * 7 + col)
            cx, cy = gx + col * pitch_x, cal_top + 34 + cell_r + week * pitch_y
            if not (start <= day <= today):
                draw.polygon(lc.hexagon(cx, cy, cell_r), fill=(28, 31, 38))
                continue
            value = seconds.get(day, 0.0)
            color = _rgb(color_for_seconds(value))
            if day == today:
                draw.polygon(lc.hexagon(cx, cy, cell_r + 6), fill=TXT)
                draw.polygon(lc.hexagon(cx, cy, cell_r + 3), fill=lc.BG)
            draw.polygon(lc.hexagon(cx, cy, cell_r), fill=color)
            bright = sum(color) > 330
            text(draw, (cx, cy - 8), str(day.day), font("Bold", 21), lc.BG if bright else TXT, "mm")
            if value >= 60:
                hours = value / 3600
                short = f"{hours:.0f}h" if hours >= 1 else f"{value // 60:.0f}m"
                text(draw, (cx, cy + 15), short, font("SemiBold", 14), lc.BG if bright else (200, 206, 216), "mm")

    # legend
    ly = height - 66
    items = legend + [("8h+", _rgb(etat_color))]
    item_w = 74
    lx = left_w + (width - 30 - left_w - item_w * len(items)) / 2
    text(draw, (lx - 20, ly), "mniej", font("Medium", 16), GREY, "rm")
    for i, (label, color) in enumerate(items):
        cx = lx + i * item_w + item_w / 2
        draw.polygon(lc.hexagon(cx - 18, ly, 12), fill=_rgb(color))
        text(draw, (cx - 2, ly), label, font("Medium", 15), MUTED, "lm")
    text(draw, (lx + item_w * len(items) + 8, ly), "więcej", font("Medium", 16), GREY, "lm")
    return finish(img)
