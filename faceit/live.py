from bot_health import monitor, failure as health_failure, skip as health_skip
import io
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Dict, List, Optional, Tuple

import discord
import requests
from discord.ext import tasks
from PIL import Image, ImageDraw, ImageFont

from faceit.common import format_faceit_form
from config.conf_faceit_live_settings import load_config, DEFAULT_CHANNEL_ID


# Live z grafiką (ten sam kanał co stary embed; odświeżanie co 5 min)
FACEIT_LIVE_IMAGE_STATE_FILE = "txt/discordfaceit_live_image.json"
FACEIT_LIVE_IMAGE_CHANNEL_ID = DEFAULT_CHANNEL_ID
AVATAR_CACHE_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "images", "faceit_avatars")
)
AVATAR_CACHE_META_FILE = "txt/faceit_avatar_cache.json"

CLIENT_REF = None
_live_image_lock = None

FC_LVL_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "images", "fc-lvl"))
FACEIT_LOGO_PATH = os.path.join(FC_LVL_DIR, "faceitlogo.webp")
EMOJI_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "images", "emoji"))
FIRE_EMOJI_PATH = os.path.join(EMOJI_DIR, "fire.png")
CRY_EMOJI_PATH = os.path.join(EMOJI_DIR, "cry.png")
DEFAULT_AVATAR_URL = "https://www.faceit.com/static/img/avatar.png"

# Faceit-inspired dark palette
COLOR_BG = (22, 22, 24, 255)
COLOR_PANEL = (30, 30, 34, 255)
COLOR_ROW = (38, 38, 44, 255)
COLOR_ROW_ALT = (34, 34, 40, 255)
COLOR_TEXT = (240, 240, 242, 255)
COLOR_MUTED = (140, 140, 150, 255)
COLOR_LABEL = (170, 170, 180, 255)
COLOR_ORANGE = (255, 85, 0, 255)
COLOR_WIN = (57, 211, 83, 255)
COLOR_LOSS = (240, 80, 80, 255)
COLOR_NEUTRAL = (90, 90, 98, 255)
COLOR_GOLD = (255, 200, 87, 255)
COLOR_SILVER = (192, 202, 216, 255)
COLOR_BRONZE = (205, 127, 50, 255)




def load_faceit_live_image_state():
    if os.path.exists(FACEIT_LIVE_IMAGE_STATE_FILE):
        try:
            with open(FACEIT_LIVE_IMAGE_STATE_FILE, "r", encoding="utf-8") as file:
                data = json.load(file)
                if isinstance(data, dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_faceit_live_image_state(data):
    os.makedirs(os.path.dirname(FACEIT_LIVE_IMAGE_STATE_FILE) or ".", exist_ok=True)
    with open(FACEIT_LIVE_IMAGE_STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _avatar_cache_key(tracked_nickname: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in (tracked_nickname or "unknown"))


def _avatar_cache_path(tracked_nickname: str) -> str:
    return os.path.join(AVATAR_CACHE_DIR, f"{_avatar_cache_key(tracked_nickname)}.png")


def load_avatar_cache_meta() -> dict:
    if os.path.exists(AVATAR_CACHE_META_FILE):
        try:
            with open(AVATAR_CACHE_META_FILE, "r", encoding="utf-8") as file:
                data = json.load(file)
                if isinstance(data, dict):
                    return data
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_avatar_cache_meta(data: dict) -> None:
    os.makedirs(os.path.dirname(AVATAR_CACHE_META_FILE) or ".", exist_ok=True)
    with open(AVATAR_CACHE_META_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)


def _download_avatar_to_cache(tracked_nickname: str, url: Optional[str]) -> bool:
    """Pobiera avatar i zapisuje lokalnie (kwadratowy PNG). Zwraca True przy sukcesie."""
    os.makedirs(AVATAR_CACHE_DIR, exist_ok=True)
    path = _avatar_cache_path(tracked_nickname)
    if not url:
        return False
    try:
        resp = requests.get(url, timeout=8)
        if resp.status_code != 200:
            return False
        raw = Image.open(io.BytesIO(resp.content)).convert("RGBA")
        raw.save(path, format="PNG")
        return True
    except Exception:
        return False


def refresh_avatar_cache_if_needed(player_stats: List[dict], *, force: bool = False) -> None:
    """Odświeża avatary raz dziennie (pierwszy tick po zmianie daty / force)."""
    meta = load_avatar_cache_meta()
    today = _today_str()
    if not force and meta.get("date") == today:
        # upewnij się, że pliki istnieją — brakujące dociągamy bez resetu dnia
        missing = [
            p for p in player_stats
            if not os.path.isfile(_avatar_cache_path(p.get("tracked_nickname") or p.get("nickname") or ""))
        ]
        if not missing:
            return
        for player in missing:
            key = player.get("tracked_nickname") or player.get("nickname") or "unknown"
            _download_avatar_to_cache(key, player.get("avatar"))
        return

    for player in player_stats:
        key = player.get("tracked_nickname") or player.get("nickname") or "unknown"
        _download_avatar_to_cache(key, player.get("avatar"))

    save_avatar_cache_meta({"date": today, "updated_at": datetime.now().isoformat(timespec="seconds")})


def collect_discordfaceit_player_stats():
    import faceit_utils as fu

    player_stats = []

    for nickname in load_config()["players"]:
        player_data = fu.get_faceit_player_data(nickname)
        if not player_data:
            health_failure("Nie udało się pobrać profilu jednego z graczy Faceit.")
        if player_data:
            player_level = player_data.get("games", {}).get("cs2", {}).get("skill_level", 0)
            player_elo = player_data.get("games", {}).get("cs2", {}).get("faceit_elo", 0)
            pid = player_data.get("player_id")
            avatar = player_data.get("avatar") or DEFAULT_AVATAR_URL

            last_matches_str = "N/A"
            outcomes: List[str] = []
            streak_emoji = ""
            if pid:
                matches = fu.get_faceit_player_matches(pid, limit=5)
                if matches is None:
                    health_failure("Nie udało się pobrać historii meczów Faceit.")
                if matches:
                    for match in matches:
                        result = match.get("stats", {}).get("Result")
                        if result == "1":
                            outcomes.append("W")
                        elif result == "0":
                            outcomes.append("L")
                        else:
                            outcomes.append("?")
                    last_matches_str = "/".join(outcomes)

                    if len(outcomes) >= 3:
                        if outcomes[:3] == ["W", "W", "W"]:
                            streak_emoji = " 🔥"
                        elif outcomes[:3] == ["L", "L", "L"]:
                            streak_emoji = " 😭"

            player_stats.append(
                {
                    "tracked_nickname": nickname,
                    "nickname": player_data.get("nickname") or nickname,
                    "level": player_level if isinstance(player_level, int) else 0,
                    "elo": player_elo if isinstance(player_elo, int) else 0,
                    "avatar": avatar,
                    "outcomes": outcomes,
                    "last_matches_raw": last_matches_str,
                    "last_matches": format_faceit_form(outcomes) if outcomes else "⚪",
                    "streak_emoji": streak_emoji,
                }
            )

    player_stats.sort(key=lambda x: (x["elo"], x["level"]), reverse=True)
    return player_stats




def _load_font(size: int, *, weight: str = "regular") -> ImageFont.ImageFont:
    base = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "images", "font"))
    weight = weight.lower()
    inter_map = {
        "bold": "Inter-Bold.ttf",
        "semibold": "Inter-SemiBold.ttf",
        "medium": "Inter-Medium.ttf",
        "regular": "Inter-Regular.ttf",
    }
    preferred = [
        os.path.join(base, "inter", inter_map.get(weight, "Inter-Regular.ttf")),
        os.path.join(base, "inter", "Inter-Medium.ttf"),
        os.path.join(base, "inter", "Inter-Regular.ttf"),
        os.path.join(base, "roboto", "Roboto-Medium.ttf"),
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in preferred:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> Tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _draw_rounded_rect(draw: ImageDraw.ImageDraw, box, radius: int, fill=None, outline=None, width: int = 1):
    try:
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    except Exception:
        draw.rectangle(box, fill=fill, outline=outline, width=width)


def _circle_crop(img: Image.Image, size: int) -> Image.Image:
    img = img.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0))
    out.putalpha(mask)
    return out


def _fetch_avatar(url: Optional[str], size: int) -> Image.Image:
    fallback = Image.new("RGBA", (size, size), (58, 58, 66, 255))
    ImageDraw.Draw(fallback).ellipse((0, 0, size - 1, size - 1), fill=(70, 70, 78, 255))
    if not url:
        return _circle_crop(fallback, size)
    try:
        resp = requests.get(url, timeout=6)
        if resp.status_code != 200:
            return _circle_crop(fallback, size)
        raw = Image.open(io.BytesIO(resp.content))
        return _circle_crop(raw, size)
    except Exception:
        return _circle_crop(fallback, size)


def _get_player_avatar(player: dict, size: int) -> Image.Image:
    """Avatar z dziennego cache; fallback: URL / placeholder."""
    key = player.get("tracked_nickname") or player.get("nickname") or ""
    path = _avatar_cache_path(key) if key else ""
    if path and os.path.isfile(path):
        try:
            return _circle_crop(Image.open(path), size)
        except Exception:
            pass
    return _fetch_avatar(player.get("avatar"), size)


def _load_level_icon(level: int, size: int) -> Image.Image:
    path = os.path.join(FC_LVL_DIR, f"{int(level)}.png") if 1 <= int(level) <= 10 else None
    if path and os.path.isfile(path):
        try:
            return Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        except Exception:
            pass
    placeholder = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(placeholder)
    draw.ellipse((1, 1, size - 2, size - 2), fill=(50, 50, 56, 255), outline=COLOR_MUTED)
    return placeholder


def _load_faceit_logo(size: int) -> Optional[Image.Image]:
    if not os.path.isfile(FACEIT_LOGO_PATH):
        return None
    try:
        return Image.open(FACEIT_LOGO_PATH).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    except Exception:
        return None


def _rank_color(place: int) -> tuple:
    if place == 1:
        return COLOR_GOLD
    if place == 2:
        return COLOR_SILVER
    if place == 3:
        return COLOR_BRONZE
    return COLOR_MUTED


def _format_delta(delta: int) -> Tuple[str, tuple]:
    if delta > 0:
        return f"+{delta}", COLOR_WIN
    if delta < 0:
        return str(delta), COLOR_LOSS
    return "0", COLOR_MUTED


def _form_dots_width(count: int, scale: int) -> int:
    r = 18 * scale
    gap = 10 * scale
    n = max(0, min(5, count))
    if n == 0:
        return 0
    return n * (2 * r) + (n - 1) * gap


def _draw_form_dots(draw: ImageDraw.ImageDraw, x: int, y: int, outcomes: List[str], scale: int) -> int:
    """Draw form dots; returns total width used."""
    r = 18 * scale
    gap = 10 * scale
    for i, outcome in enumerate(outcomes[:5]):
        cx = x + i * (2 * r + gap) + r
        if outcome == "W":
            fill = COLOR_WIN
        elif outcome == "L":
            fill = COLOR_LOSS
        else:
            fill = COLOR_NEUTRAL
        draw.ellipse((cx - r, y - r, cx + r, y + r), fill=fill)
    return _form_dots_width(len(outcomes[:5]), scale)


def _load_streak_icon(kind: str, size: int) -> Optional[Image.Image]:
    path = FIRE_EMOJI_PATH if kind == "win" else CRY_EMOJI_PATH
    if not os.path.isfile(path):
        return None
    try:
        return Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    except Exception:
        return None


LIVE_W = 1400
LIVE_ROW_H = 104
GOLD, SILVER, BRONZE = (255, 200, 87), (192, 202, 216), (205, 127, 50)


def _streak(outcomes: List[str]) -> Tuple[int, str]:
    """Length and kind ("W"/"L") of the current streak, newest match first."""
    if not outcomes or outcomes[0] not in ("W", "L"):
        return 0, ""
    count = 0
    for outcome in outcomes:
        if outcome != outcomes[0]:
            break
        count += 1
    return count, outcomes[0]


def build_faceit_live_image(player_stats: Optional[List[dict]] = None) -> io.BytesIO:
    """Render FACEIT LIVE ranking in the same style as /last, /faceit and the weekly summary."""
    import faceit_utils as fu
    from faceit.last_card import (BG, CT_COL, GREEN, GREY, MUTED, ORANGE, PANEL, PANEL2, RED, TXT,
                                  font, level_icon, nick_font, paste, text, to_png)
    from faceit.weekly_card import FACEIT_LOGO, draw_icon, mix

    if player_stats is None:
        player_stats = collect_discordfaceit_player_stats()
    refresh_avatar_cache_if_needed(player_stats)

    warsaw_now = datetime.now(ZoneInfo("Europe/Warsaw"))
    daily_stats = fu.load_daily_stats()
    daily_map: Dict[str, int] = {}
    if daily_stats.get("date") == datetime.now().strftime("%Y-%m-%d"):
        for key, value in (daily_stats.get("stats") or {}).items():
            daily_map[str(key).lower()] = int(value)

    rows = player_stats
    width, pad = LIVE_W, 28
    header_h = 118
    table_top = header_h + 24
    table_h = 64 + LIVE_ROW_H * max(1, len(rows)) + 10
    height = table_top + table_h + pad
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)

    # header: a full-width band at the very top (it is the header, not a panel under one)
    inner = width - 2 * pad
    band = Image.new("RGB", (width, header_h), PANEL)
    if FACEIT_LOGO.exists():
        logo = Image.open(FACEIT_LOGO).convert("RGBA").resize((220, 220), Image.LANCZOS)
        logo.putalpha(logo.getchannel("A").point(lambda v: int(v * 0.13)))
        band.paste(logo, (pad + 330, -46), logo)
    img.paste(band, (0, 0))
    draw.rectangle((0, 0, width, 6), fill=ORANGE)
    title_font = nick_font(48)
    text(draw, (pad + 24, 66), "FACEIT ", title_font, TXT, "ls")
    text(draw, (pad + 24 + draw.textlength("FACEIT ", font=title_font), 66), "LIVE", title_font, ORANGE, "ls")
    text(draw, (pad + 24, 94), f"{len(rows)} graczy  ·  ranking według ELO", font("Medium", 22), MUTED, "lm")
    right = pad + inner - 24
    text(draw, (right, 50), warsaw_now.strftime("%H:%M"), font("Bold", 40), TXT, "rm")
    text(draw, (right, 90), "odświeżanie co 5 min", font("Medium", 20), MUTED, "rm")
    time_w = draw.textlength(warsaw_now.strftime("%H:%M"), font=font("Bold", 40))
    dot_x = right - time_w - 22
    draw.ellipse((dot_x - 8, 42, dot_x + 8, 58), fill=RED)

    # table
    x, y, w = pad, table_top, inner
    draw.rounded_rectangle((x, y, x + w, y + table_h), 14, fill=PANEL)
    draw.rounded_rectangle((x, y, x + w, y + 6), 3, fill=CT_COL)
    col_rank, col_player, col_level, col_elo, col_today = x + 44, x + 88, x + 600, x + 750, x + 885
    box, gap = 44, 8
    form_x = x + 965
    form_w = 5 * box + 4 * gap
    col_streak = x + w - 24
    header_y = y + 40
    hfont = font("SemiBold", 19)
    text(draw, (col_rank, header_y), "#", hfont, MUTED, "mm")
    text(draw, (col_player + 96, header_y), "GRACZ", hfont, MUTED, "lm")
    for label, cx in (("LVL", col_level), ("ELO", col_elo), ("DZIŚ", col_today), ("FORMA", form_x + form_w // 2)):
        text(draw, (cx, header_y), label, hfont, MUTED, "mm")
    text(draw, (col_streak, header_y), "SERIA", hfont, MUTED, "rm")

    for i, player in enumerate(rows):
        top = y + 64 + i * LIVE_ROW_H
        mid = top + LIVE_ROW_H // 2
        if i % 2:
            draw.rectangle((x, top, x + w, top + LIVE_ROW_H), fill=PANEL2)
        place_color = {0: GOLD, 1: SILVER, 2: BRONZE}.get(i)
        if place_color:
            draw.rectangle((x, top, x + 4, top + LIVE_ROW_H), fill=mix(PANEL, place_color, 0.7))
        text(draw, (col_rank, mid), str(i + 1), font("Bold", 40), place_color or MUTED, "mm")

        paste(img, _get_player_avatar(player, 80), (col_player, mid - 40))
        nick = player.get("nickname") or "?"
        size = 48
        while size > 24 and draw.textlength(nick, font=nick_font(size)) > col_level - col_player - 140:
            size -= 2
        text(draw, (col_player + 96, mid), nick, nick_font(size), place_color or TXT, "lm")

        paste(img, level_icon(int(player.get("level") or 0), 84), (col_level - 42, mid - 42))
        text(draw, (col_elo, mid), str(player.get("elo") or 0), font("Bold", 46), TXT, "mm")

        start = daily_map.get(str(player.get("tracked_nickname") or "").lower())
        if start is None:
            start = daily_map.get(str(player.get("nickname") or "").lower())
        delta = (int(player["elo"]) - start) if start is not None and isinstance(player.get("elo"), int) else 0
        delta_color = GREEN if delta > 0 else RED if delta < 0 else MUTED
        text(draw, (col_today, mid), f"{delta:+d}" if delta else "±0", font("Bold", 40), delta_color, "mm")

        outcomes = (player.get("outcomes") or [])[:5]
        for j, outcome in enumerate(outcomes):
            bx = form_x + j * (box + gap)
            fill = GREEN if outcome == "W" else RED if outcome == "L" else GREY
            draw.rounded_rectangle((bx, mid - box // 2, bx + box, mid + box // 2), 8, fill=fill)
            text(draw, (bx + box // 2, mid), outcome if outcome in ("W", "L") else "?", font("Bold", 22), TXT, "mm")

        count, kind = _streak(outcomes)
        if count >= 3:
            color = GREEN if kind == "W" else RED
            label = f"{count}{kind}"
            lw = draw.textlength(label, font=font("Bold", 24))
            pill_w = int(lw) + 62
            draw.rounded_rectangle((col_streak - pill_w, mid - 22, col_streak, mid + 22), 22,
                                   fill=mix(PANEL, color, 0.22))
            icon = draw_icon("bolt" if kind == "W" else "trend_down", 26, color)
            paste(img, icon, (col_streak - pill_w + 12, mid - 13))
            text(draw, (col_streak - 16, mid), label, font("Bold", 24), color, "rm")
        else:
            text(draw, (col_streak - 20, mid), "—", font("Medium", 24), GREY, "rm")

    buffer = io.BytesIO(to_png(img))
    buffer.seek(0)
    return buffer


def _is_live_image_attachment(attachment) -> bool:
    name = (getattr(attachment, "filename", None) or "").lower()
    return name == "faceit_live.png" or name.endswith("faceit_live.png")


def _parse_message_id(raw) -> Optional[int]:
    if raw is None or raw == "":
        return None
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


async def _find_live_image_messages(channel, limit: int = 20) -> List[discord.Message]:
    """Zwraca wiadomości bota z grafiką live z ostatnich N wiadomości (najnowsze pierwsze)."""
    bot_user = getattr(CLIENT_REF, "user", None)
    if bot_user is None:
        return []

    found: List[discord.Message] = []
    try:
        async for msg in channel.history(limit=limit):
            if msg.author.id != bot_user.id:
                continue
            if any(_is_live_image_attachment(att) for att in msg.attachments):
                found.append(msg)
    except (discord.Forbidden, discord.HTTPException) as exc:
        print(f"Faceit live image: nie udało się przeskanować kanału {channel.id}: {exc}")
    return found


async def _resolve_live_image_message(channel, message_id: Optional[int]) -> Optional[discord.Message]:
    """Znajduje wiadomość do edycji: zapisane ID, potem skan ostatnich 20. Nie usuwa grafiki."""
    if message_id is not None:
        try:
            return await channel.fetch_message(message_id)
        except discord.NotFound:
            print(
                f"Faceit live image: brak wiadomości {message_id} (fetch) — "
                f"szukam faceit_live.png w ostatnich 20 na kanale {channel.id}."
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            print(f"Faceit live image: nie udało się pobrać wiadomości {message_id}: {exc}")
            return None

    found = await _find_live_image_messages(channel, limit=20)
    if not found:
        return None

    # Najnowsza = docelowa; starsze duplikaty sprzątamy (bez ruszania tej do edycji).
    newest = found[0]
    for old in found[1:]:
        try:
            await old.delete()
            print(f"Faceit live image: usunięto duplikat {old.id}")
        except (discord.Forbidden, discord.HTTPException, discord.NotFound):
            pass
    print(f"Faceit live image: używam istniejącej wiadomości {newest.id}")
    return newest


def _file_from_buffer(buffer: io.BytesIO) -> discord.File:
    raw = buffer.getvalue() if hasattr(buffer, "getvalue") else buffer.read()
    return discord.File(fp=io.BytesIO(raw), filename="faceit_live.png")


def _save_live_image_message(channel, message: discord.Message) -> None:
    # message_id jako string — snowflake > 2^53, bezpieczniej niż float/JSON number
    save_faceit_live_image_state(
        {"channel_id": channel.id, "message_id": str(message.id)}
    )


async def _edit_live_image(channel, buffer, message: discord.Message) -> discord.Message:
    await message.edit(attachments=[_file_from_buffer(buffer)])
    _save_live_image_message(channel, message)
    return message


async def _send_live_image(channel, buffer) -> discord.Message:
    message = await channel.send(file=_file_from_buffer(buffer))
    _save_live_image_message(channel, message)
    print(f"Faceit live image: utworzono wiadomość {message.id} na kanale {channel.id}")
    return message


async def _remove_previous_channel_message(state, current_channel_id):
    previous_channel_id = _parse_message_id(state.get("channel_id"))
    message_id = _parse_message_id(state.get("message_id"))
    if not previous_channel_id or previous_channel_id == current_channel_id or not message_id:
        return
    try:
        channel = CLIENT_REF.get_channel(previous_channel_id)
        if channel is None:
            channel = await CLIENT_REF.fetch_channel(previous_channel_id)
        message = await channel.fetch_message(message_id)
        if (message.author.id == CLIENT_REF.user.id
                and any(_is_live_image_attachment(attachment) for attachment in message.attachments)):
            await message.delete()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException) as exc:
        print(f"Faceit live image: nie udało się usunąć poprzedniej wiadomości: {exc}")


@monitor.task('faceit_live', 'Faceit LIVE', 5 * 60)
async def refresh_faceit_live_image_message():
    """Odświeża grafikę FACEIT LIVE — edycja jednej wiadomości co 5 min."""
    import asyncio

    global _live_image_lock
    if _live_image_lock is None:
        _live_image_lock = asyncio.Lock()

    async with _live_image_lock:
        if not CLIENT_REF or not CLIENT_REF.is_ready():
            health_skip("Oczekiwanie na połączenie z Discordem.")
            return

        config = load_config()
        channel_id = config["channel_id"]
        channel = CLIENT_REF.get_channel(channel_id)
        if channel is None:
            try:
                channel = await CLIENT_REF.fetch_channel(channel_id)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException) as exc:
                health_failure(exc)
                return

        if channel is None or not hasattr(channel, "send"):
            health_failure("Kanał Faceit LIVE jest niedostępny.")
            return

        try:
            player_stats = await asyncio.to_thread(collect_discordfaceit_player_stats)
        except Exception as exc:
            health_failure(exc)
            print(f"Faceit live image: błąd pobierania danych: {exc}")
            return

        try:
            from faceit.level_alerts import announce_level_changes
            await announce_level_changes(CLIENT_REF, player_stats)
        except Exception as exc:
            print(f"Faceit level alerts: {exc}")

        try:
            buffer = await asyncio.to_thread(build_faceit_live_image, player_stats)
        except Exception as exc:
            health_failure(exc)
            print(f"Faceit live image: błąd generowania grafiki: {exc}")
            return

        if load_config() != config:
            health_skip("Konfiguracja zmieniła się w trakcie generowania grafiki.")
            # Settings changed while the image was being generated; retry next cycle.
            return

        # Ponownie wczytaj stan po generowaniu (inny task mógł już zapisać message_id)
        state = load_faceit_live_image_state()
        message_id = (_parse_message_id(state.get("message_id"))
                      if str(state.get("channel_id")) == str(channel_id) else None)

        try:
            message = await _resolve_live_image_message(channel, message_id)
            if message is not None:
                await _edit_live_image(channel, buffer, message)
            else:
                print(
                    f"Faceit live image: brak grafiki w ostatnich 20 na kanale {channel.id} "
                    f"— wysyłam nową."
                )
                await _send_live_image(channel, buffer)
            await _remove_previous_channel_message(state, channel_id)
        except (discord.Forbidden, discord.HTTPException) as exc:
            health_failure(exc)
            print(f"Faceit live image: nie udało się zaktualizować wiadomości: {exc}")
        except Exception as exc:
            health_failure(exc)
            print(f"Faceit live image: nieoczekiwany błąd odświeżenia: {exc}")




@tasks.loop(minutes=5)
async def track_faceit_live_image():
    await refresh_faceit_live_image_message()


@track_faceit_live_image.before_loop
async def _before_faceit_live_image():
    if CLIENT_REF is not None:
        await CLIENT_REF.wait_until_ready()


async def start_faceit_live_tracking(client):
    global CLIENT_REF
    CLIENT_REF = client
    monitor.modules["faceit_live"].scheduled = lambda: track_faceit_live_image.next_iteration


    # Tylko pętla grafiki — odpala pierwsze odświeżenie sama.
    # Ręczne + start() powodowało race i dwa zdjęcia przy bootcie.
    if not track_faceit_live_image.is_running():
        track_faceit_live_image.start()
