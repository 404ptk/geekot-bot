"""Join / leave cards (replacing MEE6): member avatar, server icon, Polish text."""
import io
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from faceit.last_card import BG, GREY, MUTED, PANEL, PANEL2, TXT, finish, font, nick_font, text
from faceit.profile_card import mix

W, H = 1600, 600
JOIN = (60, 210, 150)
LEAVE = (229, 72, 77)


def _image(data):
    if not data:
        return None
    try:
        return Image.open(io.BytesIO(data)).convert("RGBA")
    except OSError:
        return None


def ago(then, now=None):
    """'3 lata', '5 miesięcy', '12 dni' — rough Polish duration since `then`."""
    now = now or datetime.now(timezone.utc)
    days = max(0, (now - then).days)

    def form(n, one, few, many):
        if n == 1:
            return f"1 {one}"
        return f"{n} {few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many}"

    if days >= 365:
        return form(days // 365, "rok", "lata", "lat")
    if days >= 30:
        return form(days // 30, "miesiąc", "miesiące", "miesięcy")
    if days >= 1:
        return form(days, "dzień", "dni", "dni")
    return "mniej niż dzień"


def circle(image, size, grey=False):
    image = ImageOps.fit(image.convert("RGB"), (size, size), Image.LANCZOS)
    if grey:
        image = ImageOps.grayscale(image).convert("RGB")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(image, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out


def initials(name, size, color):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, size - 1, size - 1), fill=mix(PANEL, color, 0.35))
    d.text((size / 2, size / 2), (name[:1] or "?").upper(), font=nick_font(int(size * 0.5)), fill=TXT, anchor="mm")
    return img


def backdrop(icon, accent, joining):
    """Server icon blown up and blurred on the right, fading into the background; hex grid and particles."""
    from faceit.level_card import glow, hex_grid, particles

    img = Image.new("RGBA", (W, H), BG + (255,))
    if icon is not None:
        art = ImageOps.fit(icon.convert("RGB"), (W, W), Image.LANCZOS).filter(ImageFilter.GaussianBlur(28))
        art = art.crop((0, (W - H) // 2, W, (W - H) // 2 + H))
        mask = Image.new("L", (W, H))
        md = ImageDraw.Draw(mask)
        for x in range(W):
            t = max(0.0, (x - W * 0.25) / (W * 0.75))
            md.line((x, 0, x, H), fill=int(110 * t ** 1.3))
        img.paste(art, (0, 0), mask)
    img.alpha_composite(glow((W, H), (300, H // 2), 420, accent, 0.4))
    hex_grid(img, (255, 255, 255), 9)
    particles(img, (20, 20, W - 20, H - 20), accent, up=joining, count=70, seed=17 if joining else 18)
    return img


def render_member_card(*, joining, name, avatar=None, guild_name="", guild_icon=None, member_count=None,
                       created_at=None, joined_at=None, now=None):
    """PNG bytes of the join (joining=True) or leave card. Avatars / icon are raw image bytes."""
    accent = JOIN if joining else LEAVE
    icon = _image(guild_icon)
    img = backdrop(icon, accent, joining)
    draw = ImageDraw.Draw(img)

    # huge outlined word in the background
    ghost = "WITAJ" if joining else "ŻEGNAJ"
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((W - 30, H + 40), ghost, font=nick_font(260), fill=(0, 0, 0, 0), anchor="rs",
                               stroke_width=3, stroke_fill=accent + (40,))
    img.alpha_composite(layer)

    # avatar with a glowing ring, server icon badge
    size = 330
    ax, ay = 140, (H - size) // 2
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((ax - 18, ay - 18, ax + size + 18, ay + size + 18), outline=accent + (255,), width=10)
    img.alpha_composite(ring.filter(ImageFilter.GaussianBlur(14)))
    draw.ellipse((ax - 12, ay - 12, ax + size + 12, ay + size + 12), outline=accent, width=6)
    face = _image(avatar)
    face = circle(face, size, grey=not joining) if face is not None else initials(name, size, accent)
    img.alpha_composite(face, (ax, ay))
    if icon is not None:
        bs = 104
        bx, by = ax + size - bs + 14, ay + size - bs + 14
        draw.ellipse((bx - 7, by - 7, bx + bs + 7, by + bs + 7), fill=BG)
        img.alpha_composite(circle(icon, bs), (bx, by))

    # text column
    tx = ax + size + 90
    kicker = "NOWY NA POKŁADZIE" if joining else "OPUSZCZA SERWER"
    kw = draw.textlength(kicker, font=font("Bold", 24)) + 40
    draw.rounded_rectangle((tx, 118, tx + kw, 160), 21, fill=mix(PANEL, accent, 0.3), outline=accent, width=2)
    text(draw, (tx + kw / 2, 139), kicker, font("Bold", 24), accent, "mm")

    max_w = W - tx - 70
    size_n = 96
    while size_n > 44 and draw.textlength(name, font=nick_font(size_n)) > max_w:
        size_n -= 4
    text(draw, (tx + 4, 268), name, nick_font(size_n), (0, 0, 0), "ls")
    text(draw, (tx, 264), name, nick_font(size_n), TXT, "ls")

    if joining:
        line = f"Witaj na serwerze {guild_name}!" if guild_name else "Witaj na serwerze!"
    else:
        line = f"Opuszcza serwer {guild_name}. Do zobaczenia!" if guild_name else "Do zobaczenia!"
    lf = font("SemiBold", 32)
    while lf.size > 20 and draw.textlength(line, font=lf) > max_w:
        lf = font("SemiBold", lf.size - 2)
    text(draw, (tx, 322), line, lf, (200, 206, 216), "lm")

    chips = []
    if member_count:
        chips.append((f"#{member_count}" if joining else f"{member_count}",
                      "członek serwera" if joining else "członków zostało"))
    if joining and created_at:
        chips.append((ago(created_at, now), "konto na Discordzie"))
    if not joining and joined_at:
        chips.append((ago(joined_at, now), "na serwerze"))
    cx = tx
    for value, label in chips:
        vw = draw.textlength(value, font=font("Bold", 30))
        lw = draw.textlength(label, font=font("Medium", 22))
        cw = int(vw + lw + 52)
        draw.rounded_rectangle((cx, 390, cx + cw, 448), 14, fill=PANEL2)
        draw.rounded_rectangle((cx, 390, cx + 5, 448), 2, fill=accent)
        text(draw, (cx + 22, 419), value, font("Bold", 30), TXT, "lm")
        text(draw, (cx + 22 + vw + 12, 420), label, font("Medium", 22), MUTED, "lm")
        cx += cw + 14

    stamp = (now or datetime.now()).strftime("%d.%m.%Y %H:%M")
    text(draw, (W - 40, H - 34), stamp, font("Medium", 19), GREY, "rm")
    draw.rectangle((0, 0, W, 6), fill=accent)
    return finish(img.convert("RGB"))
