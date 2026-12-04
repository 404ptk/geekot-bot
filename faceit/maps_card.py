"""Renders the /maps card: map tiles with Faceit map art, in the /faceit and /last style."""
import math
import re
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw, ImageOps

from faceit.last_card import (
    BG, GREEN, GREY, LEFT_W, MUTED, ORANGE, PANEL, PANEL2, RED, ROOT, TRACK, TXT, WIDE_W, YELLOW,
    fetch_image, font, nick_font, text, to_png,
)
from faceit.profile_card import draw_profile_panel, mix

MAP_DIR = ROOT / "images/maps"
TILE_H = 172
GAP = 18
MIN_MATCHES = 10


def map_image(name, url):
    """Map art, downloaded once from the Faceit CDN and kept on disk."""
    path = MAP_DIR / f"{re.sub(r'[^a-z0-9]+', '_', name.lower())}.jpg"
    if path.exists():
        return Image.open(path).convert("RGB")
    image = fetch_image(url) if url else None
    if image is None:
        return None
    image = image.convert("RGB")
    try:
        MAP_DIR.mkdir(parents=True, exist_ok=True)
        image.save(path, "JPEG", quality=90)
    except OSError:
        pass
    return image


def winrate_color(item, min_matches=MIN_MATCHES):
    if item["winrate"] is None or item["matches"] < min_matches:
        return MUTED
    return GREEN if item["winrate"] >= 55 else RED if item["winrate"] < 45 else YELLOW


def tile_background(art, size, accent):
    """Map art filling the tile, faded into the panel colour from the left so the text stays readable."""
    width, height = size
    if art is None:
        base = Image.new("RGB", size, PANEL)
    else:
        base = ImageOps.fit(art, size, Image.LANCZOS, centering=(0.5, 0.45))
    shade = Image.new("RGB", size, PANEL)
    mask = Image.new("L", size)
    md = ImageDraw.Draw(mask)
    for x in range(width):
        # dark on both sides (text), the map art shows through mostly in the middle
        t = x / width
        visible = math.sin(math.pi * min(1.0, t * 1.15)) ** 1.4
        md.line((x, 0, x, height), fill=int(255 * (0.96 - 0.4 * visible)))
    tile = Image.composite(shade, base, mask)
    # a faint wash of the winrate colour from the left edge
    wash = Image.new("RGB", size, accent)
    wmask = Image.new("L", size)
    wd = ImageDraw.Draw(wmask)
    for x in range(width // 2):
        wd.line((x, 0, x, height), fill=int(34 * (1 - x / (width / 2)) ** 2))
    return Image.composite(wash, tile, wmask)


def draw_tile(img, draw, item, art, x, y, width, min_matches=MIN_MATCHES):
    color = winrate_color(item, min_matches)
    tile = tile_background(art, (width, TILE_H), color)
    mask = Image.new("L", (width, TILE_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, TILE_H - 1), 14, fill=255)
    img.paste(tile, (x, y), mask)
    draw.rounded_rectangle((x, y, x + 6, y + TILE_H), 3, fill=color)

    name = item["name"]
    text(draw, (x + 27, y + 53), name, nick_font(42), (0, 0, 0), "ls")
    text(draw, (x + 24, y + 50), name, nick_font(42), TXT, "ls")
    name_w = draw.textlength(name, font=nick_font(42))
    badge = item.get("badge")
    if badge:
        label, bcolor = ("NAJLEPSZA", GREEN) if badge == "best" else ("NAJGORSZA", RED)
        bw = draw.textlength(label, font=font("Bold", 16)) + 24
        bx = x + 24 + name_w + 14
        draw.rounded_rectangle((bx, y + 22, bx + bw, y + 50), 14, fill=mix(PANEL, bcolor, 0.3), outline=bcolor)
        text(draw, (bx + bw / 2, y + 36), label, font("Bold", 16), bcolor, "mm")
    losses = item["matches"] - item["wins"]
    sub = f"{item['matches']} gier  ·  {item['wins']}W  {losses}L"
    if item["matches"] < min_matches:
        sub += "  ·  mało gier"
    text(draw, (x + 24, y + 80), sub, font("Medium", 20), (190, 196, 206), "lm")

    # winrate on the right with a thin bar under it
    wr = "—" if item["winrate"] is None else f"{item['winrate']:.0f}%"
    text(draw, (x + width - 24, y + 50), wr, font("Bold", 52), color, "rs")
    text(draw, (x + width - 24, y + 72), "WINRATE", font("SemiBold", 15), MUTED, "rm")

    # stat row
    stats = [("K/D", "—" if item["kd"] is None else f"{item['kd']:.2f}",
              None if item["kd"] is None else (GREEN if item["kd"] >= 1.1 else RED if item["kd"] < 0.9 else TXT)),
             ("ADR", "—" if item["adr"] is None else f"{item['adr']:.0f}", TXT),
             ("HS%", "—" if item["hs"] is None else f"{item['hs']:.0f}%", TXT),
             ("KILLE", f"{item['kills_per_match']:.1f}", TXT) if "kills_per_match" in item else
             ("ENTRY", "—" if item["entry"] is None else f"{item['entry']:.0f}%", TXT)]
    sx = x + 24
    for label, value, vcolor in stats:
        text(draw, (sx, y + 118), label, font("SemiBold", 15), MUTED, "lm")
        text(draw, (sx, y + 146), value, font("Bold", 26), vcolor or MUTED, "lm")
        sx += 92

    # recent form on this map (newest left)
    recent = item["recent"][:5]
    box, gap = 26, 6
    rx = x + width - 24 - 5 * box - 4 * gap
    text(draw, (x + width - 24, y + 118), "ostatnio" if recent else "brak w ostatnich",
         font("SemiBold", 15), MUTED, "rm")
    for i in range(5):
        bx = rx + i * (box + gap)
        by = y + 133
        if i < len(recent):
            fill = GREEN if recent[i] else RED
            draw.rounded_rectangle((bx, by, bx + box, by + box), 6, fill=fill)
            text(draw, (bx + box / 2, by + box / 2), "W" if recent[i] else "L", font("Bold", 14), TXT, "mm")
        else:
            draw.rounded_rectangle((bx, by, bx + box, by + box), 6, outline=TRACK, width=2)


def draw_summary(draw, data, x, y, width):
    maps = data["maps"]
    total = sum(m["matches"] for m in maps)
    wins = sum(m["wins"] for m in maps)
    rate = 100 * wins / total if total else 0
    title = f"OSTATNIE {data['last']} GIER" if data.get("last") else "WSZYSTKIE MAPY"
    text(draw, (x, y), title, font("Bold", 20), MUTED, "lm")
    y += 50
    text(draw, (x, y), f"{total}", font("Bold", 54), TXT, "lm")
    tw = draw.textlength(f"{total}", font=font("Bold", 54))
    text(draw, (x + tw + 12, y + 8), "gier", font("SemiBold", 22), MUTED, "lm")
    rcolor = GREEN if rate >= 55 else RED if rate < 45 else YELLOW
    text(draw, (x + width, y), f"{rate:.0f}%", font("Bold", 54), rcolor, "rm")
    rw = draw.textlength(f"{rate:.0f}%", font=font("Bold", 54))
    text(draw, (x + width - rw - 12, y + 8), "winrate", font("SemiBold", 22), MUTED, "rm")

    # share of games per map
    y += 64
    text(draw, (x, y), "NAJCZĘŚCIEJ GRANE", font("Bold", 20), MUTED, "lm")
    y += 36
    top = maps[:6]
    biggest = top[0]["matches"] if top else 1
    for m in top:
        share = m["matches"] / total if total else 0
        text(draw, (x, y + 14), m["name"], font("SemiBold", 22), TXT, "lm")
        bx0, bx1 = x + 150, x + width - 70
        draw.rounded_rectangle((bx0, y + 8, bx1, y + 20), 6, fill=TRACK)
        draw.rounded_rectangle((bx0, y + 8, bx0 + max(12, int((bx1 - bx0) * m["matches"] / biggest)), y + 20), 6,
                               fill=mix(PANEL, ORANGE, 0.85))
        text(draw, (x + width, y + 14), f"{100 * share:.0f}%", font("Bold", 22), TXT, "rm")
        y += 46
    return y


def render_maps(data):
    """Returns PNG bytes; see collect_maps_data in faceit/maps.py for the data shape."""
    maps = data["maps"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        arts = list(pool.map(lambda m: map_image(m["name"], m.get("image")), maps))

    rows = (len(maps) + 1) // 2
    height = max(28 + rows * (TILE_H + GAP) - GAP + 28, 1000)
    img = Image.new("RGB", (WIDE_W, height), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, WIDE_W, 6), fill=ORANGE)

    draw.rectangle((0, 6, LEFT_W, height), fill=PANEL)
    draw_profile_panel(img, draw, data["player"], 0, 6, (LEFT_W, 420))
    draw.rectangle((0, 426, LEFT_W, 432), fill=ORANGE)
    draw_summary(draw, data, 40, 476, LEFT_W - 80)
    min_matches = data.get("min_matches", MIN_MATCHES)
    if data.get("last"):
        note = f"tylko ostatnie {data['last']} gier  ·  najlepsza / najgorsza od {min_matches} gier"
    else:
        note = f"cała historia  ·  forma z ostatnich {data['recent']}  ·  najlepsza / najgorsza od {min_matches} gier"
    text(draw, (LEFT_W // 2, height - 30), note, font("Medium", 17), GREY, "mm")

    rx = LEFT_W + 28
    tile_w = (WIDE_W - rx - 28 - GAP) // 2
    for i, (item, art) in enumerate(zip(maps, arts)):
        tx = rx + (i % 2) * (tile_w + GAP)
        ty = 28 + (i // 2) * (TILE_H + GAP)
        draw_tile(img, draw, item, art, tx, ty, tile_w, min_matches)
    return to_png(img)
