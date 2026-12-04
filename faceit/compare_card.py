"""Renders the /porownaj card: two players side by side, in the /faceit and /last style."""
from PIL import Image, ImageDraw

from faceit.last_card import (
    BG, CT_COL, GREEN, GREY, MUTED, ORANGE, PANEL, PANEL2, RED, TRACK, TXT, YELLOW,
    draw_rating, font, nick_font, player_metrics, text, to_png,
)
from faceit.profile_card import draw_profile_panel, mix

W = 1920
SIDE_W = 500
ROW_H = 64
BAR_MAX = 200
COLORS = (ORANGE, CT_COL)


def metrics(profile):
    """(label, value or None, formatted) rows; for every row a higher value is better."""
    t = profile["totals"]
    rounds = max(1, t["rounds"])
    games = profile["summary"]["games"] or 1
    wins = sum(1 for r in profile["summary"]["results"] if r is True)
    rating = player_metrics(t)[0]
    kd = t["kills"] / t["deaths"] if t["deaths"] else float(t["kills"])
    kpr = t["kills"] / rounds
    impact = 2.13 * kpr + 0.42 * t["assists"] / rounds - 0.41
    survival = max(0, rounds - t["deaths"]) / rounds
    multikill = sum(t["multikills"].values()) / rounds
    entry = t["entry_wins"] / t["entry_count"] if t["entry_count"] else None
    clutch_won, clutch_all = profile.get("counts", {}).get("clutch", (0, 0))
    clutch = clutch_won / clutch_all if clutch_all else None

    def pct(value, digits=0):
        return f"{100 * value:.{digits}f}%" if value is not None else "—"

    return [
        ("RATING ≈2.0", rating, f"{rating:.2f}"),
        ("K/D", kd, f"{kd:.2f}"),
        ("ADR", t["adr"], f"{t['adr']:.1f}"),
        ("KPR", kpr, f"{kpr:.2f}"),
        ("IMPACT", impact, f"{impact:.2f}"),
        ("HS %", t["hs"] / 100, f"{t['hs']}%"),
        ("ENTRY %", entry, pct(entry)),
        ("SURVIVAL", survival, pct(survival)),
        ("MULTI-KILL", multikill, pct(multikill, 1)),
        ("CLUTCH %", clutch, pct(clutch)),
        ("WINRATE", wins / games, pct(wins / games)),
    ]


def draw_side(img, draw, profile, x, width, color):
    """Player column: photo panel with nick / ELO / rankings, rating gauge and recent form."""
    draw.rectangle((x, 6, x + width, img.height), fill=PANEL)
    draw_profile_panel(img, draw, profile["player"], x, 6, (width, 420))
    draw.rectangle((x, 420, x + width, 426), fill=color)
    rating = player_metrics(profile["totals"])[0]
    y = draw_rating(draw, x + width // 2, 446, rating, [])
    text(draw, (x + width // 2, y - 6), f"średnio z {profile['summary']['games']} gier", font("Medium", 17),
         MUTED, "ma")

    results = profile["summary"]["results"][:10]
    wins = sum(1 for r in profile["summary"]["results"] if r is True)
    games = len(profile["summary"]["results"])
    y += 54
    text(draw, (x + 30, y), "FORMA", font("Bold", 20), MUTED, "lm")
    text(draw, (x + width - 30, y), f"{wins}W · {games - wins}L", font("Bold", 22), TXT, "rm")
    box, gap = 38, 7
    sx = x + (width - (10 * box + 9 * gap)) // 2
    y += 28
    for i, result in enumerate(results):
        bx = sx + i * (box + gap)
        fill = GREEN if result is True else RED if result is False else GREY
        draw.rounded_rectangle((bx, y, bx + box, y + box), 8, fill=fill)
        text(draw, (bx + box // 2, y + box // 2), "W" if result is True else "L" if result is False else "?",
             font("Bold", 18), TXT, "mm")
    text(draw, (sx, y + box + 12), "najnowszy", font("Medium", 16), MUTED, "la")
    text(draw, (sx + 10 * box + 9 * gap, y + box + 12), "starszy", font("Medium", 16), MUTED, "ra")

    # extra averages as a 2x2 grid of tiles
    tiles = [item for item in profile.get("extra", []) if item[0] != "Clutche"][:4]
    tile_w, tile_h, gap = (width - 60 - 14) // 2, 92, 14
    y += box + 56
    for i, (label, value) in enumerate(tiles):
        tx = x + 30 + (i % 2) * (tile_w + gap)
        ty = y + (i // 2) * (tile_h + gap)
        draw.rounded_rectangle((tx, ty, tx + tile_w, ty + tile_h), 12, fill=PANEL2)
        text(draw, (tx + 18, ty + 30), label.upper(), font("SemiBold", 17), MUTED, "lm")
        text(draw, (tx + 18, ty + 64), value, font("Bold", 32), TXT, "lm")


def draw_rows(draw, rows_a, rows_b, cx, y):
    """Butterfly bars: player A grows to the left, player B to the right; the better side is coloured."""
    score = [0, 0]
    for i, ((label, a, a_txt), (_, b, b_txt)) in enumerate(zip(rows_a, rows_b)):
        top = y + i * ROW_H
        mid = top + ROW_H // 2
        if i % 2:
            draw.rectangle((cx - 432, top, cx + 432, top + ROW_H), fill=PANEL2)
        winner = None
        if a is not None and b is not None and a_txt != b_txt:  # equal as shown = a draw
            winner = 0 if a > b else 1
            score[winner] += 1
        elif a is not None and b is None:
            winner = 0
            score[0] += 1
        elif b is not None and a is None:
            winner = 1
            score[1] += 1
        base = PANEL2 if i % 2 else PANEL
        if winner is not None:
            # the winning half of the row fades into the winner's colour, with an edge accent
            # gradient: no tint next to the label, strongest at the outer edge
            sign = -1 if winner == 0 else 1
            start, span = 40, 432 - 40
            for k in range(span + 1):
                t = (k / span) ** 1.6 * 0.2
                xk = cx + sign * (start + k)
                draw.line((xk, top, xk, top + ROW_H - 1), fill=mix(base, COLORS[winner], t))
            edge = cx + sign * 432
            draw.rectangle((min(edge, edge - sign * 4), top, max(edge, edge - sign * 4), top + ROW_H),
                           fill=COLORS[winner])
        text(draw, (cx, mid), label, font("Bold", 19), TXT if winner is not None else MUTED, "mm")
        if winner is not None:  # small arrow next to the label, pointing at the winner
            lw = draw.textlength(label, font=font("Bold", 19)) / 2
            ax = cx + (-1 if winner == 0 else 1) * (lw + 14)
            d = -1 if winner == 0 else 1
            draw.polygon([(ax + d * 8, mid), (ax - d * 2, mid - 7), (ax - d * 2, mid + 7)], fill=COLORS[winner])
        top_value = max(abs(a or 0), abs(b or 0)) or 1
        for side, value, value_txt in ((0, a, a_txt), (1, b, b_txt)):
            sign = -1 if side == 0 else 1
            inner = cx + sign * 100
            color = COLORS[side]
            best = winner == side
            lost = winner is not None and not best
            half = 7 if best else 4
            draw.rounded_rectangle((min(inner, inner + sign * BAR_MAX), mid - 4, max(inner, inner + sign * BAR_MAX),
                                    mid + 4), 4, fill=TRACK)
            if value is not None:
                length = max(10, int(BAR_MAX * max(0, value) / top_value))
                fill = color if best else (88, 94, 108) if lost else mix(PANEL, color, 0.6)
                draw.rounded_rectangle((min(inner, inner + sign * length), mid - half,
                                        max(inner, inner + sign * length), mid + half), half, fill=fill)
            outer = inner + sign * (BAR_MAX + 16)
            value_color = color if best else (105, 112, 126) if lost else TXT
            text(draw, (outer, mid), value_txt, font("Bold" if best else "Medium", 34 if best else 26),
                 value_color, "rm" if side == 0 else "lm")
    return y + ROW_H * len(rows_a), score


def draw_shared(draw, data, x, y, width):
    """Games the two played in the same team: win rate, form and both players' numbers in those games."""
    together = data["together"]
    height = 250 if together else 130
    draw.rounded_rectangle((x, y, x + width, y + height), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + width, y + 6), 3, fill=GREEN)
    text(draw, (x + 24, y + 38), "RAZEM W DRUŻYNIE", font("Bold", 21), MUTED, "lm")
    if not together:
        text(draw, (x + width // 2, y + 86), f"brak wspólnych gier w ostatnich {data['history']} meczach",
             font("Medium", 24), MUTED, "mm")
        return y + height

    games, wins, rate = together["games"], together["wins"], together["winrate"]
    rcolor = GREEN if rate >= 55 else RED if rate < 45 else YELLOW
    text(draw, (x + 24, y + 96), f"{rate:.0f}%", font("Bold", 58), rcolor, "lm")
    rw = draw.textlength(f"{rate:.0f}%", font=font("Bold", 58))
    text(draw, (x + 24 + rw + 16, y + 84), f"{wins}W · {games - wins}L", font("Bold", 26), TXT, "lm")
    text(draw, (x + 24 + rw + 16, y + 114), f"{games} wspólnych gier", font("Medium", 19), MUTED, "lm")

    # form of the shared games, newest first
    recent = together["recent"][:10]
    box, gap = 26, 5
    rx = x + width - 24 - len(recent) * box - (len(recent) - 1) * gap
    text(draw, (x + width - 24, y + 38), "forma razem", font("SemiBold", 17), MUTED, "rm")
    for i, won in enumerate(recent):
        bx = rx + i * (box + gap)
        draw.rounded_rectangle((bx, y + 82, bx + box, y + 82 + box), 6, fill=GREEN if won else RED)
        text(draw, (bx + box / 2, y + 82 + box / 2), "W" if won else "L", font("Bold", 14), TXT, "mm")

    # both players in those games
    a, b = together["a"], together["b"]
    cols = [("GRALI RAZEM", f"{a['share']:.0f}%", f"{b['share']:.0f}%"),
            ("WINRATE BEZ SIEBIE", "—" if a["apart_winrate"] is None else f"{a['apart_winrate']:.0f}%",
             "—" if b["apart_winrate"] is None else f"{b['apart_winrate']:.0f}%"),
            ("K/D RAZEM", f"{a['kd']:.2f}", f"{b['kd']:.2f}"),
            ("ADR RAZEM", f"{a['adr']:.0f}", f"{b['adr']:.0f}")]
    top = y + 140
    draw.line((x + 24, top, x + width - 24, top), fill=TRACK, width=2)
    col_w = (width - 48) / len(cols)
    for i, (label, va, vb) in enumerate(cols):
        cx = x + 24 + col_w * i + col_w / 2
        text(draw, (cx, top + 28), label, font("SemiBold", 16), MUTED, "mm")
        text(draw, (cx - 10, top + 72), va, font("Bold", 30), ORANGE, "rm")
        text(draw, (cx, top + 72), "·", font("Bold", 26), MUTED, "mm")
        text(draw, (cx + 10, top + 72), vb, font("Bold", 30), CT_COL, "lm")
    return y + height


def render_compare(data):
    """Returns PNG bytes; see collect_compare_data in faceit/porownaj.py for the data shape."""
    img = Image.new("RGB", (W, 1500), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W, 6), fill=ORANGE)
    draw_side(img, draw, data["a"], 0, SIDE_W, COLORS[0])
    draw_side(img, draw, data["b"], W - SIDE_W, SIDE_W, COLORS[1])

    cx = W // 2
    center_x, center_w = SIDE_W + 28, W - 2 * SIDE_W - 56
    rows_a, rows_b = metrics(data["a"]), metrics(data["b"])

    # header: title, period and the category score
    draw.rounded_rectangle((center_x, 28, center_x + center_w, 178), 14, fill=PANEL)
    title_font = nick_font(44)
    text(draw, (cx, 72), "PORÓWNANIE", title_font, TXT, "mm")
    text(draw, (cx, 108), f"ostatnie {data['history']} meczów",
         font("Medium", 20), MUTED, "mm")

    table_top = 200
    draw.rounded_rectangle((center_x, table_top, center_x + center_w, table_top + 20 + ROW_H * len(rows_a) + 10), 14,
                           fill=PANEL)
    rows_bottom, score = draw_rows(draw, rows_a, rows_b, cx, table_top + 20)
    text(draw, (cx - 30, 148), str(score[0]), font("Bold", 40), ORANGE, "rm")
    text(draw, (cx, 146), ":", font("Bold", 34), MUTED, "mm")
    text(draw, (cx + 30, 148), str(score[1]), font("Bold", 40), CT_COL, "lm")
    text(draw, (center_x + 24, 148), "wygrane kategorie", font("Medium", 18), MUTED, "lm")
    leader = 0 if score[0] > score[1] else 1 if score[1] > score[0] else None
    if leader is not None:
        name = data["ab"[leader]]["player"]["nickname"]
        text(draw, (center_x + center_w - 24, 148), f"lepszy: {name}", font("SemiBold", 18), COLORS[leader], "rm")

    bottom = draw_shared(draw, data, center_x, rows_bottom + 30, center_w)
    height = max(bottom + 28, 1000)
    return to_png(img.crop((0, 0, W, height)))
