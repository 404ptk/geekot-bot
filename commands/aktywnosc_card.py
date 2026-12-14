"""/aktywnosc card in the badge style of the level and ranking cards: the person, four stat tiles and a
calendar of the last 30 days with one hexagon per day, the greener the longer on voice."""
from datetime import timedelta

from PIL import Image, ImageDraw

from commands import levels_card as lc
from commands.ranking_card import fit_font
from faceit.last_card import GREY, MUTED, TXT, finish, font, nick_font, nick_text, text
from faceit.profile_card import mix

GREEN = (57, 211, 83)
WEEKDAYS = ["PN", "WT", "ŚR", "CZ", "PT", "SO", "ND"]
MONTHS = ["STY", "LUT", "MAR", "KWI", "MAJ", "CZE", "LIP", "SIE", "WRZ", "PAŹ", "LIS", "GRU"]


def _rgb(color):
    return tuple(color[:3])


def _place_badge(draw, cx, cy, rank, accent):
    """Server place for one stat as a small hexagon: gold/silver/bronze for the top 3."""
    r = 30
    if not rank:
        draw.polygon(lc.hexagon(cx, cy, r, rotation=0), fill=(34, 38, 46))
        text(draw, (cx, cy), "—", font("Bold", 18), GREY, "mm")
        return
    place = rank[0]
    color = lc.MEDALS.get(place, mix(lc.PANEL, accent, 0.55))
    draw.polygon(lc.hexagon(cx, cy, r, rotation=0), fill=lc.BG)
    draw.polygon(lc.hexagon(cx, cy, r * 0.88, rotation=0), fill=color)
    draw.polygon(lc.hexagon(cx, cy, r * 0.75, rotation=0), fill=mix(lc.BG, color, 0.25))
    label = f"#{place}"
    text(draw, (cx, cy), label, font("Bold", 20 if len(label) < 4 else 16), TXT, "mm")


def render_activity(*, name, role_color, avatar, stats, color_for_seconds, legend, etat_color, date_range,
                    format_duration, dni_label, ranks=None):
    """stats: result of compute_stats in commands/aktywnosc.py. legend: list of (label, color) for the scale.
    avatar: PIL image or None."""
    days = stats["days"]
    today = stats["today"]
    seconds = stats["seconds_by_day"]
    start = days[0]
    grid_start = start - timedelta(days=start.weekday())
    weeks = ((today + timedelta(days=6 - today.weekday())) - grid_start).days // 7 + 1

    cell_r, pitch_x, pitch_y = 42, 112, 92
    left_w = 600
    grid_w = 6 * pitch_x
    width = left_w + grid_w + 2 * cell_r + 150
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
    nf = fit_font(draw, name, nick_font, 46, left_w - 80, 22)
    nick_text(draw, (hx, 395), name, nf, role_color or TXT)
    text(draw, (24, height - 16), f"kanały głosowe  ·  {date_range}", font("Medium", 14), GREY, "ls")

    # left: 2x2 tiles; values are split into a big number and a small unit ("43" h "56" min)
    ranks = ranks or {}
    total = int(stats["total_seconds"])
    hours, minutes = total // 3600, total % 3600 // 60
    time_parts = ([(str(hours), True), ("h ", False)] if hours else []) + [(str(minutes), True), ("min", False)]
    tiles = [
        ("Aktywne dni", [(str(stats["active_count"]), True), (f"/ {len(days)}", False)], ranks.get("active_count")),
        ("Łącznie 30 dni", time_parts, ranks.get("total_seconds")),
        ("Aktualna seria", [(str(stats["current_streak"]), True), (f" {dni_label(stats['current_streak'])}", False)],
         ranks.get("current_streak")),
        ("Najdłuższa seria", [(str(stats["longest_streak"]), True), (f" {dni_label(stats['longest_streak'])}", False)],
         ranks.get("longest_streak")),
    ]
    gap, th = 14, 104
    tw = (left_w - 80 - gap) / 2
    # one label size for all four tiles, so the longest label decides
    label_font = min((fit_font(draw, t[0].upper(), lambda s: font("Bold", s), 15, tw - 44 - 62, 11)
                      for t in tiles), key=lambda f: f.size)
    for i, (label, parts, rank) in enumerate(tiles):
        x = 40 + (i % 2) * (tw + gap)
        ty = 460 + (i // 2) * (th + gap)
        draw.rounded_rectangle((x, ty, x + tw, ty + th), 14, fill=lc.PANEL)
        spaced = label.upper()
        text(draw, (x + 22, ty + 28), spaced, label_font, mix(lc.PANEL, accent, 0.75), "lm")
        big, small = font("Bold", 40), font("SemiBold", 18)
        cx, base = x + 22, ty + 80
        for value, is_big in parts:
            f = big if is_big else small
            value = value.strip()
            if not is_big:
                cx += 7
            draw.text((cx, base), value, font=f, fill=TXT if is_big else MUTED, anchor="ls")
            cx += draw.textlength(value, font=f) + (0 if is_big else 8)
        _place_badge(draw, x + tw - 40, ty + th / 2, rank, accent)

    # right: calendar, weekdays in columns, weeks in rows
    gx = left_w + 100 + cell_r
    draw.rounded_rectangle((left_w, 30, width - 30, height - 30), 18, fill=(20, 23, 29))
    for col, label in enumerate(WEEKDAYS):
        text(draw, (gx + col * pitch_x, cal_top), label, font("Bold", 16), MUTED, "mm")
    shown_month = None
    for week in range(weeks):
        row_days = [grid_start + timedelta(days=week * 7 + col) for col in range(7)]
        visible = [d for d in row_days if start <= d <= today]
        new_month = next((d for d in visible if d.month != shown_month), None)
        if new_month is not None:
            shown_month = new_month.month
            text(draw, (left_w + 54, cal_top + 34 + cell_r + week * pitch_y), MONTHS[new_month.month - 1],
                 font("Bold", 18), MUTED, "mm")
        for col in range(7):
            day = grid_start + timedelta(days=week * 7 + col)
            cx, cy = gx + col * pitch_x, cal_top + 34 + cell_r + week * pitch_y
            if not (start <= day <= today):
                draw.polygon(lc.hexagon(cx, cy, cell_r), fill=(28, 31, 38))
                continue
            value = seconds.get(day, 0.0)
            color = _rgb(color_for_seconds(value))
            if day == today:
                # today: a thin ring in the cell's own colour, lightly brightened
                draw.polygon(lc.hexagon(cx, cy, cell_r + 8), fill=mix(color, TXT, 0.25))
                draw.polygon(lc.hexagon(cx, cy, cell_r + 4), fill=lc.BG)
            draw.polygon(lc.hexagon(cx, cy, cell_r), fill=color)
            bright = sum(color) > 330
            # only the time spent; the day itself is read from the weekday column and the month label
            if value >= 60:
                # big number, small unit next to it, the pair centred in the hexagon
                hours = value / 3600
                number, unit = (f"{hours:.0f}", "h") if hours >= 1 else (f"{value // 60:.0f}", "min")
                nf, uf = font("SemiBold", 20), font("Medium", 12)
                nw, uw = draw.textlength(number, font=nf), draw.textlength(unit, font=uf)
                left = cx - (nw + 3 + uw) / 2
                fg = mix(color, lc.BG if bright else TXT, 0.62)
                draw.text((left, cy + 9), number, font=nf, fill=fg, anchor="ls")
                draw.text((left + nw + 3, cy + 9), unit, font=uf, fill=mix(color, fg, 0.7), anchor="ls")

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
