"""Quote cards for /cytat: a saved message with the author's avatar, in a few styles."""
import io

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from faceit.last_card import BG, MUTED, TXT, finish, font, nick_font, text
from faceit.profile_card import mix

W = 1600


def _avatar(data, size, grey=False):
    image = None
    if data:
        try:
            image = Image.open(io.BytesIO(data)).convert("RGB")
        except OSError:
            image = None
    if image is None:
        image = Image.new("RGB", (size, size), (70, 74, 86))
    image = ImageOps.fit(image, (size, size), Image.LANCZOS)
    if grey:
        image = ImageOps.grayscale(image).convert("RGB")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(image, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out


def wrap(draw, value, fnt, max_width):
    """Word wrap measured in pixels; very long words are broken by characters."""
    lines = []
    for paragraph in value.splitlines() or [""]:
        line = ""
        for word in paragraph.split(" "):
            candidate = f"{line} {word}".strip()
            if draw.textlength(candidate, font=fnt) <= max_width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while draw.textlength(word, font=fnt) > max_width:
                cut = len(word)
                while cut > 1 and draw.textlength(word[:cut], font=fnt) > max_width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def fit_quote(draw, value, max_width, max_height, make, sizes=(64, 56, 50, 44, 38, 34, 30)):
    for size in sizes:
        fnt = make(size)
        lines = wrap(draw, value, fnt, max_width)
        line_h = int(size * 1.32)
        if len(lines) * line_h <= max_height:
            return fnt, lines, line_h
    fnt = make(sizes[-1])
    line_h = int(sizes[-1] * 1.32)
    lines = wrap(draw, value, fnt, max_width)[: max_height // line_h]
    lines[-1] = lines[-1].rstrip(" .,") + "…"
    return fnt, lines, line_h


def _accent(color):
    return color if color and sum(color) > 60 else (255, 85, 0)


# --- style 1: "klasyk" — big quotation mark, text on the left, avatar and signature below ---------------
def render_classic(q):
    from faceit.level_card import glow, hex_grid

    accent = _accent(q.get("color"))
    h = 640
    img = Image.new("RGBA", (W, h), BG + (255,))
    img.alpha_composite(glow((W, h), (220, 120), 520, accent, 0.28))
    hex_grid(img, (255, 255, 255), 8)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, W, 6), fill=accent)
    text(draw, (70, 250), "„", nick_font(420), mix(BG, accent, 0.55), "ls")
    fnt, lines, lh = fit_quote(draw, q["text"], W - 300, 330, nick_font)
    y = 110 + (330 - len(lines) * lh) // 2
    for line in lines:
        text(draw, (203, y + 3), line, fnt, (0, 0, 0), "la")
        text(draw, (200, y), line, fnt, TXT, "la")
        y += lh
    draw.line((200, 480, W - 100, 480), fill=mix(BG, accent, 0.5), width=2)
    img.alpha_composite(_avatar(q.get("avatar"), 96), (200, 506))
    text(draw, (320, 538), q["author"], nick_font(40), TXT, "lm")
    text(draw, (320, 580), q["meta"], font("Medium", 22), MUTED, "lm")
    text(draw, (W - 100, 556), f"cytat #{q['id']}", font("Bold", 26), accent, "rm")
    return finish(img.convert("RGB"))


# --- style 3: "plakat" — avatar blown up in the background, huge centred quote, motivational-poster vibe --
def render_poster(q):
    h = 760
    base = _avatar(q.get("avatar"), 900, grey=True)
    img = Image.new("RGBA", (W, h), (10, 11, 14, 255))
    bg = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    bg.paste(base, ((W - 900) // 2, (h - 900) // 2), base)
    bg = bg.filter(ImageFilter.GaussianBlur(10))
    bg.putalpha(bg.getchannel("A").point(lambda a: int(a * 0.32)))
    img.alpha_composite(bg)
    draw = ImageDraw.Draw(img)
    frame = 34
    draw.rectangle((frame, frame, W - frame, h - frame), outline=(225, 225, 225), width=3)
    fnt, lines, lh = fit_quote(draw, f"„{q['text']}”", W - 360, 380, lambda s: font("SemiBold", s),
                               sizes=(70, 62, 54, 48, 42, 36, 32))
    y = 120 + (380 - len(lines) * lh) // 2
    for line in lines:
        text(draw, (W // 2 + 3, y + 3), line, fnt, (0, 0, 0), "ma")
        text(draw, (W // 2, y), line, fnt, (245, 245, 245), "ma")
        y += lh
    text(draw, (W // 2, h - 190), "— " + q["author"].upper() + " —", nick_font(46), (245, 245, 245), "mm")
    text(draw, (W // 2, h - 136), q["meta"], font("Medium", 22), (170, 170, 170), "mm")
    text(draw, (W // 2, h - 70), f"cytat #{q['id']}", font("Medium", 18), (120, 120, 120), "mm")
    return finish(img.convert("RGB"))


STYLES = {"klasyk": render_classic, "plakat": render_poster}


def render_quote(q, style="klasyk"):
    return STYLES.get(style, render_classic)(q)
