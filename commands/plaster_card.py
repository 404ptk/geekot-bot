"""Renders the !infoplaster card: a surveillance-style report of how often the watched user comes online."""
import io
from datetime import date, datetime, timedelta

from PIL import Image, ImageDraw

from faceit.last_card import (
    GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, TRACK, TXT, WIDE_W, YELLOW,
    atmosphere, avatar_panel, finish, font, nick_font, text,
)
from faceit.profile_card import mix

ALARM = RED
DAYS_SHORT = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
DAYS_LONG = ["poniedziałki", "wtorki", "środy", "czwartki", "piątki", "soboty", "niedziele"]
MONTHS = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
          "października", "listopada", "grudnia"]


def connections_label(count):
    if count == 1:
        return "połączenie"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return "połączenia"
    return "połączeń"


def days_label(n):
    return "1 dzień" if n == 1 else f"{n} dni"


def pretty_date(day):
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def plaster_stats(history, today=None):
    """Numbers for the card from {"YYYY-MM-DD": connections}; days missing from the file count as 0."""
    today = today or date.today()
    counts = {}
    for key, value in history.items():
        try:
            counts[datetime.strptime(key, "%Y-%m-%d").date()] = int(value)
        except (TypeError, ValueError):
            continue
    week = [(today - timedelta(days=i), counts.get(today - timedelta(days=i), 0)) for i in range(6, -1, -1)]
    first = min(counts) if counts else today
    tracked_days = (today - first).days + 1
    total = sum(counts.values())
    record = max(((d, c) for d, c in counts.items() if c > 0), key=lambda item: (item[1], item[0]), default=None)

    weekday_sum, weekday_n = [0] * 7, [0] * 7
    day = first
    while day <= today:
        weekday_sum[day.weekday()] += counts.get(day, 0)
        weekday_n[day.weekday()] += 1
        day += timedelta(days=1)
    averages = [s / n if n else 0 for s, n in zip(weekday_sum, weekday_n)]
    top_weekday = max(range(7), key=lambda i: averages[i])

    # days in a row with at least one connection, ending today (or yesterday, if not online yet today)
    streak, day = 0, today if counts.get(today, 0) else today - timedelta(days=1)
    while counts.get(day, 0) > 0:
        streak += 1
        day -= timedelta(days=1)
    longest = run = 0
    day = first
    while day <= today:
        run = run + 1 if counts.get(day, 0) > 0 else 0
        longest = max(longest, run)
        day += timedelta(days=1)

    week_total = sum(c for _, c in week)
    previous_week = sum(counts.get(today - timedelta(days=i), 0) for i in range(7, 14))
    return {
        "today": counts.get(today, 0), "week": week, "week_total": week_total, "previous_week": previous_week,
        "total": total, "since": first, "tracked_days": tracked_days, "average": total / tracked_days,
        "record": record, "top_weekday": (top_weekday, averages[top_weekday]),
        "streak": streak, "longest_streak": longest,
    }


def threat_level(today, average):
    """A joke 'threat level' from today's connections against the long-term average."""
    if today == 0:
        return "SPOKÓJ", GREEN
    if today <= average:
        return "PODWYŻSZONY", YELLOW
    if today <= 2 * average:
        return "WYSOKI", ORANGE
    return "KRYTYCZNY", RED


def draw_left(img, draw, avatar, name, stats, height):
    from faceit.level_card import corner_brackets

    img.paste(avatar_panel(avatar, name, (LEFT_W, 460)), (0, 6))
    # targeting overlay on the photo
    cx, cy = LEFT_W // 2, 225
    corner_brackets(draw, (cx - 135, cy - 135, cx + 135, cy + 135), ALARM, length=40, width=5)
    draw.line((cx - 22, cy, cx - 8, cy), fill=ALARM, width=3)
    draw.line((cx + 8, cy, cx + 22, cy), fill=ALARM, width=3)
    draw.line((cx, cy - 22, cx, cy - 8), fill=ALARM, width=3)
    draw.line((cx, cy + 8, cx, cy + 22), fill=ALARM, width=3)
    label = "OBIEKT POD OBSERWACJĄ"
    lw = draw.textlength(label, font=font("Bold", 20)) + 56
    draw.rounded_rectangle((24, 26, 24 + lw, 62), 18, fill=mix(PANEL, ALARM, 0.55), outline=ALARM, width=2)
    draw.ellipse((40, 38, 52, 50), fill=TXT)
    text(draw, (62, 44), label, font("Bold", 20), TXT, "lm")

    text(draw, (27, 423), name, nick_font(58), (0, 0, 0), "ls")
    text(draw, (24, 420), name, nick_font(58), TXT, "ls")
    draw.rectangle((0, 466, LEFT_W, 472), fill=ALARM)

    # today
    y = 520
    text(draw, (40, y), "DZIŚ", font("Bold", 22), MUTED, "lm")
    level, lcolor = threat_level(stats["today"], stats["average"])
    text(draw, (LEFT_W - 40, y), f"POZIOM ZAGROŻENIA: {level}", font("Bold", 20), lcolor, "rm")
    y += 74
    value = str(stats["today"])
    text(draw, (40, y), value, font("Bold", 110), ALARM if stats["today"] else GREEN, "lm")
    vw = draw.textlength(value, font=font("Bold", 110))
    text(draw, (40 + vw + 18, y + 22), connections_label(stats["today"]), font("SemiBold", 34), TXT, "lm")
    y += 90
    text(draw, (40, y), f"średnio {stats['average']:.1f} dziennie  ·  od {stats['since']:%d.%m.%Y}",
         font("Medium", 21), MUTED, "lm")

    # today against the all-time record
    record = stats["record"][1] if stats["record"] else 0
    if record:
        y += 62
        missing = record - stats["today"]
        label = "NOWY REKORD!" if missing < 0 else "WYRÓWNANY REKORD!" if missing == 0 else \
            f"do rekordu brakuje {missing}"
        text(draw, (40, y), "DZIŚ VS REKORD", font("Bold", 20), MUTED, "lm")
        text(draw, (LEFT_W - 40, y), label, font("Bold", 20), ALARM if missing <= 0 else TXT, "rm")
        y += 30
        draw.rounded_rectangle((40, y, LEFT_W - 40, y + 16), 8, fill=TRACK)
        share = min(1.0, stats["today"] / record)
        if share:
            draw.rounded_rectangle((40, y, 40 + max(16, int((LEFT_W - 80) * share)), y + 16), 8, fill=ALARM)
        y += 16
    return y


def draw_chart(draw, stats, x, y, width, height):
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=ALARM)
    text(draw, (x + 28, y + 44), "OSTATNIE 7 DNI", font("Bold", 22), MUTED, "lm")
    diff = stats["week_total"] - stats["previous_week"]
    trend = f"{stats['week_total']} {connections_label(stats['week_total'])}"
    text(draw, (x + width - 28, y + 44), trend, font("Bold", 26), TXT, "rm")
    if stats["previous_week"] or diff:
        tw = draw.textlength(trend, font=font("Bold", 26))
        sign = f"{diff:+d} vs poprzedni tydzień"
        text(draw, (x + width - 28 - tw - 16, y + 44), sign, font("SemiBold", 19),
             RED if diff > 0 else GREEN if diff < 0 else MUTED, "rm")

    week = stats["week"]
    peak = max([c for _, c in week] + [1])
    top, bottom = y + 130, y + height - 70
    room = 40  # space above the tallest bar for its number
    slot = (width - 56) / len(week)
    bar_w = int(slot * 0.56)
    for i, (day, count) in enumerate(week):
        cx = x + 28 + slot * i + slot / 2
        draw.rounded_rectangle((cx - bar_w / 2, top, cx + bar_w / 2, bottom), 10, fill=TRACK)
        if count:
            h = max(16, (bottom - top - room) * count / peak)
            is_peak = count == peak
            color = ALARM if is_peak else mix(PANEL, ALARM, 0.6)
            draw.rounded_rectangle((cx - bar_w / 2, bottom - h, cx + bar_w / 2, bottom), 10, fill=color)
            text(draw, (cx, bottom - h - 24), str(count), font("Bold", 30), TXT, "mm")
        else:
            text(draw, (cx, bottom - 24), "0", font("Bold", 26), GREY, "mm")
        is_today = i == len(week) - 1
        text(draw, (cx, bottom + 26), "DZIŚ" if is_today else DAYS_SHORT[day.weekday()],
             font("Bold", 21), ALARM if is_today else TXT, "mm")
        text(draw, (cx, bottom + 52), f"{day:%d.%m}", font("Medium", 17), MUTED, "mm")
    return y + height


def draw_tiles(draw, stats, x, y, width):
    record = stats["record"]
    weekday, avg = stats["top_weekday"]
    tiles = [
        ("REKORD DNIA", f"{record[1]}×" if record else "—", pretty_date(record[0]) if record else "brak danych", ALARM),
        ("ŁĄCZNIE", str(stats["total"]), f"{stats['tracked_days']} dni obserwacji", ORANGE),
        ("SERIA", days_label(stats["streak"]), f"najdłuższa: {days_label(stats['longest_streak'])}", YELLOW),
        ("NAJGORZEJ W", DAYS_LONG[weekday], f"średnio {avg:.1f} połączeń", ALARM),
    ]
    gap = 18
    tw = (width - gap) // 2
    th = 150
    for i, (label, value, sub, color) in enumerate(tiles):
        tx = x + (i % 2) * (tw + gap)
        ty = y + (i // 2) * (th + gap)
        draw.rounded_rectangle((tx, ty, tx + tw, ty + th), 14, fill=PANEL)
        draw.rounded_rectangle((tx, ty, tx + 6, ty + th), 3, fill=color)
        draw.text((tx + 28, ty + 34), label, font=font("Bold", 22), fill=color, anchor="lm", stroke_width=1,
                  stroke_fill=color)
        text(draw, (tx + 31, ty + 85), value, nick_font(48), (0, 0, 0), "lm")
        text(draw, (tx + 28, ty + 82), value, nick_font(48), TXT, "lm")
        text(draw, (tx + 28, ty + 124), sub, font("Medium", 20), MUTED, "lm")
    return y + 2 * th + gap


def render_plaster(history, name, avatar_bytes=None, today=None):
    """PNG bytes of the report; history is the per-day connection counter kept by main.py."""
    from faceit.level_card import scanlines

    stats = plaster_stats(history, today)
    avatar = None
    if avatar_bytes:
        try:
            avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGB")
        except OSError:
            avatar = None

    height = 900
    img = atmosphere((WIDE_W, height), ALARM, rising=False, seed=31)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ALARM)
    draw.rectangle((0, 6, LEFT_W, height), fill=PANEL)
    draw_left(img, draw, avatar, name, stats, height)

    rx, rw = LEFT_W + 28, WIDE_W - LEFT_W - 56
    text(draw, (rx, 62), "RAPORT", nick_font(52), TXT, "lm")
    text(draw, (rx + draw.textlength("RAPORT ", font=nick_font(52)), 62), "ANTY-PLASTER", nick_font(52), ALARM, "lm")
    text(draw, (rx + rw, 62), f"stan na {datetime.now():%d.%m.%Y %H:%M}", font("Medium", 20), MUTED, "rm")
    bottom = draw_chart(draw, stats, rx, 110, rw, 420)
    draw_tiles(draw, stats, rx, bottom + 20, rw)

    out = img.convert("RGBA")
    scanlines(out, alpha=10)
    return finish(out.convert("RGB"), ALARM)
