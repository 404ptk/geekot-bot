import asyncio
import discord
from discord import app_commands
from discord.ext import tasks
import json
import os
import time
import logging
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Dict, Iterable, List, Optional, Tuple
import io
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from config.conf_permissions_settings import require_moderator_command

STATS_FILE = "txt/server_stats.json"
RANKING_METADATA_KEY = "_ranking_metadata"
DEFAULT_RANKING_RESET_AT = datetime(2026, 8, 30, tzinfo=ZoneInfo("Europe/Warsaw")).timestamp()
IGNORED_CHANNEL_ID = 710042604720488520
VOICE_EXEMPT_USER_ID = 391289282125365248
VOICE_EXEMPT_PAIR_USER_ID = 1309165290868965507
active_voice_sessions = {}
RANKING_TOP_N = 5
RANKING_AVATAR_SIZE = 128
RANKING_AVATAR_REFRESH_DELAY_SECONDS = 2.0
RANKING_AVATAR_CACHE_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "images", "ranking_avatars")
)
RANKING_AVATAR_CACHE_META_FILE = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "txt", "ranking_avatar_cache.json")
)
_stats_lock = threading.Lock()
_avatar_cache_locks: Dict[str, asyncio.Lock] = {}
CLIENT_REF: Optional[discord.Client] = None
GUILD_ID: Optional[int] = None

# Discord embed background (#2b2d31) — spójnie z /aktywnosc
COLOR_BAR_TRACK = (58, 61, 68, 255)
COLOR_MUTED = (130, 136, 144, 255)

def is_voice_active(state: Optional[discord.VoiceState]) -> bool:
    """Checks if the user's voice time should be counted."""
    if state is None or state.channel is None:
        return False
    if state.afk:
        return False
    # Check for both self and server mute/deaf
    if state.self_mute or state.self_deaf or state.mute or state.deaf:
        return False
    return True


def active_humans_in_channel(channel) -> int:
    """Liczba ludzi na kanale bez mute/deafen/AFK (boty nie liczą się)."""
    if channel is None:
        return 0
    return sum(
        1
        for member in channel.members
        if not member.bot and is_voice_active(member.voice)
    )


def is_exempt_voice_pair(channel, user_id: int) -> bool:
    """Czas obu użytkowników nie liczy się, gdy na kanale są tylko VOICE_EXEMPT_USER_ID i VOICE_EXEMPT_PAIR_USER_ID."""
    if channel is None or user_id not in (VOICE_EXEMPT_USER_ID, VOICE_EXEMPT_PAIR_USER_ID):
        return False
    human_ids = {member.id for member in channel.members if not member.bot}
    return human_ids == {VOICE_EXEMPT_USER_ID, VOICE_EXEMPT_PAIR_USER_ID}


def is_voice_countable(state: Optional[discord.VoiceState], user_id: Optional[int] = None) -> bool:
    """Czas VC tylko gdy odmutowany i jest ≥2 odmutowanych ludzi na kanale."""
    if not is_voice_active(state):
        return False
    if active_humans_in_channel(state.channel) < 2:
        return False
    if user_id is not None and is_exempt_voice_pair(state.channel, user_id):
        return False
    return True


def iter_affected_voice_members(before: discord.VoiceState, after: discord.VoiceState):
    seen_channels = set()
    for channel in (before.channel, after.channel):
        if channel is None or channel.id in seen_channels:
            continue
        seen_channels.add(channel.id)
        for member in channel.members:
            if not member.bot:
                yield member


def get_member_in_voice(guild: discord.Guild, user_id: int) -> Optional[discord.Member]:
    channels = list(guild.voice_channels) + list(getattr(guild, "stage_channels", []))
    for channel in channels:
        for member in channel.members:
            if member.id == user_id and not member.bot:
                return member
    return None


def reconcile_voice_sessions(guild: Optional[discord.Guild], now: float, stats: Optional[dict] = None) -> bool:
    """Flush stale sessions for users who are no longer in countable voice."""
    changed = False

    for user_id in list(active_voice_sessions.keys()):
        if guild is None:
            if flush_voice_session(user_id, now, stats) > 0:
                changed = True
            continue

        member = get_member_in_voice(guild, user_id)
        if member is None or not is_voice_countable(member.voice, user_id):
            if flush_voice_session(user_id, now, stats) > 0:
                changed = True

    return changed


def credit_voice_time(stats: dict, user_id: int, duration: float, timestamp: Optional[float] = None) -> dict:
    if duration <= 1:
        return stats

    user_id_str = str(user_id)
    if user_id_str not in stats:
        stats[user_id_str] = {"messages": 0, "voice_time": 0}

    stats[user_id_str]["voice_time"] = stats[user_id_str].get("voice_time", 0) + duration
    stats[user_id_str]["last_voice_activity"] = timestamp if timestamp is not None else time.time()
    return stats


def flush_voice_session(user_id: int, now: float, stats: Optional[dict] = None) -> float:
    start_time = active_voice_sessions.pop(user_id, None)
    if start_time is None:
        return 0.0

    duration = now - start_time
    if stats is None:
        with _stats_lock:
            loaded = load_stats()
            loaded = credit_voice_time(loaded, user_id, duration, now)
            save_stats(loaded)
        return max(duration, 0.0) if duration > 1 else 0.0

    credit_voice_time(stats, user_id, duration, now)
    return max(duration, 0.0) if duration > 1 else 0.0


def apply_voice_session(member: discord.Member, now: float) -> None:
    user_id = member.id
    should_count = is_voice_countable(member.voice, member.id)

    if should_count:
        if user_id not in active_voice_sessions:
            active_voice_sessions[user_id] = now
        return

    flush_voice_session(user_id, now)

def load_stats_document():
    if not os.path.exists(STATS_FILE):
        return {}
    try:
        with open(STATS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logging.error(f"Failed to load stats: {e}")
        return {}

def load_stats():
    document = load_stats_document()
    return {uid: value for uid, value in document.items() if uid != RANKING_METADATA_KEY}


def load_ranking_reset_at():
    metadata = load_stats_document().get(RANKING_METADATA_KEY, {})
    timestamp = metadata.get("last_reset_at") if isinstance(metadata, dict) else None
    return timestamp if isinstance(timestamp, (int, float)) else DEFAULT_RANKING_RESET_AT


def save_stats(stats, *, last_reset_at=None):
    try:
        document = dict(stats)
        document[RANKING_METADATA_KEY] = {
            "last_reset_at": load_ranking_reset_at() if last_reset_at is None else last_reset_at}
        path = Path(STATS_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(document, indent=4), encoding="utf-8")
        temporary.replace(path)
        return True
    except Exception as e:
        logging.error(f"Failed to save stats: {e}")
        return False


def ranking_reset_label(timestamp=None):
    timestamp = load_ranking_reset_at() if timestamp is None else timestamp
    date = datetime.fromtimestamp(timestamp, ZoneInfo("Europe/Warsaw")).strftime("%d.%m.%Y")
    return f"Ostatni reset rankingu: {date}"


def reset_discord_ranking(guild, now):
    with _stats_lock:
        if not save_stats({}, last_reset_at=now):
            return False
        active_voice_sessions.clear()
        if guild:
            channels = list(guild.voice_channels) + list(getattr(guild, "stage_channels", []))
            for channel in channels:
                for member in channel.members:
                    if not member.bot and is_voice_countable(member.voice, member.id):
                        active_voice_sessions[member.id] = now
        return True

def update_message_count(user_id, timestamp=None):
    with _stats_lock:
        stats = load_stats()
        user_id_str = str(user_id)
        if user_id_str not in stats:
            stats[user_id_str] = {"messages": 0, "voice_time": 0}
        stats[user_id_str]["messages"] = stats[user_id_str].get("messages", 0) + 1
        stats[user_id_str]["last_message_activity"] = timestamp if timestamp is not None else time.time()
        save_stats(stats)

def format_duration(seconds):
    td = timedelta(seconds=int(seconds))
    days = td.days
    hours, remainder = divmod(td.seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    
    return " ".join(parts) if parts else "0m"


def _resolve_display_name(guild: Optional[discord.Guild], uid_str: str) -> str:
    if guild is None:
        return f"User {uid_str[-4:]}"
    member = guild.get_member(int(uid_str))
    return member.display_name if member else f"User {uid_str[-4:]}"


def _avatar_cache_path(uid_str: str) -> str:
    safe_uid = "".join(char for char in str(uid_str) if char.isdigit()) or "unknown"
    return os.path.join(RANKING_AVATAR_CACHE_DIR, f"{safe_uid}.png")


def _load_avatar_cache_meta() -> dict:
    try:
        with open(RANKING_AVATAR_CACHE_META_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def _save_avatar_cache_meta(data: dict) -> None:
    os.makedirs(os.path.dirname(RANKING_AVATAR_CACHE_META_FILE), exist_ok=True)
    with open(RANKING_AVATAR_CACHE_META_FILE, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=4)


def _save_avatar_bytes(uid_str: str, raw_bytes: bytes) -> None:
    os.makedirs(RANKING_AVATAR_CACHE_DIR, exist_ok=True)
    cache_path = _avatar_cache_path(uid_str)
    temporary_path = f"{cache_path}.tmp"
    with Image.open(io.BytesIO(raw_bytes)) as raw:
        avatar = raw.convert("RGBA").resize(
            (RANKING_AVATAR_SIZE, RANKING_AVATAR_SIZE),
            Image.Resampling.LANCZOS,
        )
        avatar.save(temporary_path, format="PNG")
    os.replace(temporary_path, cache_path)


async def _cache_member_avatar(member: discord.Member, *, force: bool = False) -> bool:
    uid_str = str(member.id)
    cache_path = _avatar_cache_path(uid_str)
    lock = _avatar_cache_locks.setdefault(uid_str, asyncio.Lock())

    async with lock:
        if not force and os.path.isfile(cache_path):
            return False
        try:
            asset = member.display_avatar.with_size(RANKING_AVATAR_SIZE).with_format("png")
            raw_bytes = await asset.read()
            await asyncio.to_thread(_save_avatar_bytes, uid_str, raw_bytes)
            return True
        except Exception as exc:
            logging.warning(f"Nie udało się zapisać avatara użytkownika {uid_str}: {exc}")
            return False


async def ensure_ranking_avatar_cache(
    guild: Optional[discord.Guild],
    user_ids: Iterable[str],
    *,
    force: bool = False,
    delay_seconds: float = 0.0,
) -> int:
    """Dociąga brakujące avatary lub odświeża wskazanych użytkowników."""
    if guild is None:
        return 0

    refreshed = 0
    unique_ids = list(dict.fromkeys(str(uid) for uid in user_ids))
    for uid_str in unique_ids:
        try:
            member = guild.get_member(int(uid_str))
        except (TypeError, ValueError):
            member = None
        if member is None:
            continue

        should_download = force or not os.path.isfile(_avatar_cache_path(uid_str))
        if not should_download:
            continue
        if await _cache_member_avatar(member, force=force):
            refreshed += 1
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)

    return refreshed


def _circle_crop(image: Image.Image, size: int) -> Image.Image:
    avatar = image.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    avatar.putalpha(mask)
    return avatar


def _get_cached_avatar(uid_str: str, size: int) -> Image.Image:
    try:
        with Image.open(_avatar_cache_path(uid_str)) as cached:
            return _circle_crop(cached, size)
    except (FileNotFoundError, OSError):
        placeholder = Image.new("RGBA", (size, size), COLOR_BAR_TRACK)
        draw = ImageDraw.Draw(placeholder)
        head_r = max(2, size // 7)
        center_x = size // 2
        draw.ellipse(
            (center_x - head_r, size // 5, center_x + head_r, size // 5 + 2 * head_r),
            fill=COLOR_MUTED,
        )
        draw.ellipse(
            (size // 4, size // 2, size - size // 4, size),
            fill=COLOR_MUTED,
        )
        return _circle_crop(placeholder, size)


def _find_user_rank(data: List[Tuple[str, float]], user_id: str) -> Optional[Tuple[int, float]]:
    for idx, (uid, value) in enumerate(data, 1):
        if uid == user_id:
            return idx, value
    return None


def format_activity_timestamp(timestamp) -> str:
    if timestamp is None:
        return "Brak danych"
    try:
        return datetime.fromtimestamp(float(timestamp), ZoneInfo("Europe/Warsaw")).strftime("%d.%m.%Y · %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return "Brak danych"


def _gap_text(data, rank, value, fmt):
    """How far the user is from the next place up (or how far ahead of #2 when leading)."""
    if not rank:
        return "brak aktywności od resetu"
    place = rank[0]
    if place == 1:
        second = data[1][1] if len(data) > 1 else 0
        return f"lider · przewaga {fmt(value - second)}" if second else "lider rankingu"
    ahead = data[place - 2][1]
    return f"do #{place - 1} brakuje {fmt(max(0, ahead - value))}"


def build_user_ranking_image(
    member: discord.Member,
    voice_data: List[Tuple[str, float]],
    msg_data: List[Tuple[str, int]],
    user_stat: dict,
    now: float,
    voice_active: bool,
    avatar_bytes: Optional[bytes] = None,
    last_reset_at: Optional[float] = None,
) -> io.BytesIO:
    """Personal activity card (see commands/ranking_card.py)."""
    from commands.ranking_card import MSG, VOICE, render_user

    uid = str(member.id)
    avatar = None
    for source in (lambda: io.BytesIO(avatar_bytes) if avatar_bytes else None, lambda: _avatar_cache_path(uid)):
        try:
            src = source()
            if src is not None:
                avatar = Image.open(src).convert("RGB")
                break
        except (OSError, ValueError):
            continue
    messages = lambda v: f"{int(v):,}".replace(",", " ")
    tiles = []
    for label, accent, data, fallback, fmt, last_label, last_value in (
        ("KANAŁ GŁOSOWY", VOICE, voice_data, user_stat.get("voice_time", 0), format_duration,
         "Ostatnia aktywność głosowa",
         "Teraz na głosowym" if voice_active else format_activity_timestamp(user_stat.get("last_voice_activity"))),
        ("WIADOMOŚCI", MSG, msg_data, user_stat.get("messages", 0), messages, "Ostatnia wiadomość",
         format_activity_timestamp(user_stat.get("last_message_activity"))),
    ):
        rank = _find_user_rank(data, uid)
        value = rank[1] if rank else fallback
        leader = data[0][1] if data else 0
        tiles.append({"label": label, "accent": accent, "value": fmt(value), "rank": rank[0] if rank else None,
                      "total": len(data), "share": value / leader if leader else 0,
                      "gap_text": _gap_text(data, rank, value, fmt),
                      "last_label": last_label, "last_value": last_value})
    png = render_user(name=member.display_name, role_color=member.colour.to_rgb() if member.colour.value else None,
                      avatar=avatar, tiles=tiles, stamp=f"stan na {format_activity_timestamp(now)}",
                      reset_label=ranking_reset_label(last_reset_at), live=voice_active)
    return io.BytesIO(png)


def build_ranking_image(
    voice_data: List[Tuple[str, float]],
    msg_data: List[Tuple[str, int]],
    guild: Optional[discord.Guild],
    current_user_id: str,
    last_reset_at: Optional[float] = None,
) -> io.BytesIO:
    """Server activity ranking: podium + places 4-5 for voice and messages (see commands/ranking_card.py)."""
    from commands.ranking_card import MSG, VOICE, render_ranking

    columns = []
    for title, accent, data, fmt, unit in (
        ("KANAŁ GŁOSOWY", VOICE, voice_data, format_duration, "łącznie"),
        ("WIADOMOŚCI", MSG, msg_data, lambda v: f"{int(v):,}".replace(",", " "), "łącznie"),
    ):
        top = data[:RANKING_TOP_N]
        uids = {uid for uid, _ in top} | {current_user_id}
        rank = _find_user_rank(data, current_user_id)
        columns.append({
            "title": title, "accent": accent, "data": top, "format": fmt,
            "names": {uid: _resolve_display_name(guild, uid) for uid in uids},
            "avatars": {uid: _get_cached_avatar(uid, 256) for uid in uids},
            "self": current_user_id,
            "self_rank": rank if rank and rank[0] > RANKING_TOP_N else None,
            "total": f"{len(data)} osób · {unit} {fmt(sum(v for _, v in data))}" if data else None,
        })
    png = render_ranking(columns, ranking_reset_label(last_reset_at),
                         f"stan na {format_activity_timestamp(time.time())}")
    return io.BytesIO(png)


@tasks.loop(minutes=1)
async def refresh_ranking_avatars_at_midnight():
    """Raz dziennie odświeża avatary z rankingu, rozkładając żądania w czasie."""
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    meta = _load_avatar_cache_meta()
    last_refresh = meta.get("last_full_refresh")

    if last_refresh == today:
        return
    # Pierwsze uruchomienie w dzień korzysta z leniwego cache i czeka z pełnym
    # przebiegiem do północy. Po restarcie nadrabiamy pominięte odświeżenie.
    if last_refresh is None and now.hour != 0:
        return

    guild = CLIENT_REF.get_guild(GUILD_ID) if CLIENT_REF and GUILD_ID else None
    if guild is None:
        return

    user_ids = list(load_stats().keys())
    if not user_ids:
        return

    refreshed = await ensure_ranking_avatar_cache(
        guild,
        user_ids,
        force=True,
        delay_seconds=RANKING_AVATAR_REFRESH_DELAY_SECONDS,
    )
    _save_avatar_cache_meta(
        {
            "last_full_refresh": today,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "refreshed_avatars": refreshed,
        }
    )
    logging.info(f"Odświeżono nocny cache avatarów rankingu: {refreshed}/{len(user_ids)}")

@tasks.loop(minutes=2)
async def commit_voice_stats():
    if not active_voice_sessions:
        return

    now = time.time()
    guild = CLIENT_REF.get_guild(GUILD_ID) if CLIENT_REF and GUILD_ID else None

    with _stats_lock:
        stats = load_stats()
        changed = reconcile_voice_sessions(guild, now, stats)

        for user_id, start_time in list(active_voice_sessions.items()):
            member = get_member_in_voice(guild, user_id) if guild else None
            if member is None or not is_voice_countable(member.voice, user_id):
                if flush_voice_session(user_id, now, stats) > 0:
                    changed = True
                continue

            duration = now - start_time
            if duration > 1:
                credit_voice_time(stats, user_id, duration, now)
                active_voice_sessions[user_id] = now
                changed = True

        if changed:
            save_stats(stats)

async def setup_fun_commands(client: discord.Client, tree: app_commands.CommandTree, guild_id: int):
    global CLIENT_REF, GUILD_ID
    CLIENT_REF = client
    GUILD_ID = guild_id
    guild_obj = discord.Object(id=guild_id)

    # --- Listeners ---
    async def listener_on_message(message: discord.Message):
        if message.author.bot or message.guild is None or message.guild.id != guild_id:
            return
        if message.channel.id == IGNORED_CHANNEL_ID:
            return
        
        # Ignorowanie komend (zaczynających się od / lub ! s)
        if message.content.startswith(('!', '/')):
            return

        update_message_count(message.author.id, message.created_at.timestamp())

    async def listener_on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if member.bot or member.guild is None or member.guild.id != guild_id:
            return

        now = time.time()
        apply_voice_session(member, now)

        seen_ids = {member.id}
        for affected in iter_affected_voice_members(before, after):
            if affected.id in seen_ids:
                continue
            seen_ids.add(affected.id)
            apply_voice_session(affected, now)

    # Rejestracja listenerów
    client.add_listener(listener_on_message, 'on_message')
    client.add_listener(listener_on_voice_state_update, 'on_voice_state_update')
    
    # Uruchomienie zadania w tle do zapisywania statystyk
    if not commit_voice_stats.is_running():
        commit_voice_stats.start()
    if not refresh_ranking_avatars_at_midnight.is_running():
        refresh_ranking_avatars_at_midnight.start()

    # Przeskanowanie obecnych użytkowników na głosowych przy starcie bota (resecie modułu)
    # Wymaga obiektu gildii, pobieramy go z clienta
    guild = client.get_guild(guild_id)
    if guild:
        now = time.time()
        voice_channels = list(guild.voice_channels) + list(getattr(guild, "stage_channels", []))
        for vc in voice_channels:
            for member in vc.members:
                if not member.bot:
                    apply_voice_session(member, now)

    # --- Komendy ---
    @tree.command(name="resetdiscordranking", description="Resetuje ranking aktywności głosowej i wiadomości", guild=guild_obj)
    async def resetdiscordranking(interaction: discord.Interaction):
        if not await require_moderator_command(interaction, "resetdiscordranking"):
            return
        await interaction.response.defer(ephemeral=True)
        now = time.time()
        guild = interaction.guild or client.get_guild(guild_id)
        if not reset_discord_ranking(guild, now):
            await interaction.followup.send("Nie udało się zapisać resetu rankingu. Spróbuj ponownie.", ephemeral=True)
            return
        await interaction.followup.send(
            f"Ranking głosowy i wiadomości został wyzerowany. {ranking_reset_label(now)}.", ephemeral=True)

    @resetdiscordranking.error
    async def resetdiscordranking_error(interaction: discord.Interaction, error):
        logging.error("Ranking reset failed", exc_info=(type(error), error, error.__traceback__))
        if interaction.response.is_done():
            await interaction.followup.send("Nie udało się zresetować rankingu.", ephemeral=True)
        else:
            await interaction.response.send_message("Nie udało się zresetować rankingu.", ephemeral=True)

    @tree.command(name="ranking", description="Wyświetla ranking aktywności serwera", guild=guild_obj)
    @app_commands.describe(nick="Użytkownik, którego kartę aktywności chcesz zobaczyć (opcjonalnie)")
    async def ranking(interaction: discord.Interaction, nick: Optional[discord.Member] = None):
        await interaction.response.defer()

        if nick is not None and nick.bot:
            await interaction.followup.send("Boty nie są śledzone.", ephemeral=True)
            return

        now = time.time()
        guild = interaction.guild or client.get_guild(guild_id)

        with _stats_lock:
            stats = load_stats()
            if reconcile_voice_sessions(guild, now, stats):
                save_stats(stats)
            last_reset_at = load_ranking_reset_at()

        all_user_ids = set(stats.keys())
        for uid in active_voice_sessions.keys():
            all_user_ids.add(str(uid))

        if not all_user_ids and nick is None:
            await interaction.followup.send("Brak danych w rankingu.", ephemeral=True)
            return

        voice_data = []
        msg_data = []
        for uid_str in all_user_ids:
            user_stat = stats.get(uid_str, {})
            v_time = user_stat.get("voice_time", 0)
            m_count = user_stat.get("messages", 0)

            uid_int = int(uid_str)
            if uid_int in active_voice_sessions:
                v_time += max(0, now - active_voice_sessions[uid_int])

            if v_time > 0:
                voice_data.append((uid_str, v_time))
            if m_count > 0:
                msg_data.append((uid_str, m_count))

        voice_data.sort(key=lambda x: (-x[1], int(x[0])))
        msg_data.sort(key=lambda x: (-x[1], int(x[0])))

        if not voice_data and not msg_data and nick is None:
            await interaction.followup.send("Brak danych w rankingu.", ephemeral=True)
            return

        try:
            if nick is not None:
                avatar_bytes = None
                try:
                    avatar_bytes = await asyncio.wait_for(nick.display_avatar.with_size(512).read(), timeout=10)
                except (discord.HTTPException, asyncio.TimeoutError):
                    logging.warning("Could not download profile ranking avatar for %s", nick.id)
                buffer = await asyncio.to_thread(
                    build_user_ranking_image, nick, voice_data, msg_data,
                    stats.get(str(nick.id), {}), now,
                    nick.id in active_voice_sessions, avatar_bytes, last_reset_at,
                )
                await interaction.followup.send(
                    file=discord.File(fp=buffer, filename=f"ranking_{nick.id}.png"))
                return
            visible_user_ids = [uid for uid, _ in voice_data[:RANKING_TOP_N]]
            visible_user_ids.extend(uid for uid, _ in msg_data[:RANKING_TOP_N])
            visible_user_ids.append(str(interaction.user.id))
            await ensure_ranking_avatar_cache(guild, visible_user_ids)

            buffer = await asyncio.to_thread(
                build_ranking_image,
                voice_data,
                msg_data,
                guild,
                str(interaction.user.id),
                last_reset_at,
            )
            file = discord.File(fp=buffer, filename="ranking.png")
            await interaction.followup.send(file=file)
        except discord.NotFound:
            logging.warning("Ranking interaction expired before the reply could be sent.")
        except Exception as exc:
            logging.error(f"Failed to generate ranking image: {exc}")
            try:
                await interaction.followup.send(
                    f"Nie udało się wygenerować rankingu: {exc}",
                    ephemeral=True,
                )
            except discord.NotFound:
                logging.warning("Ranking interaction expired before the reply could be sent.")
    
    @tree.command(name="avatar", description="Wyświetla avatar użytkownika", guild=guild_obj)
    @app_commands.describe(user="Użytkownik, którego avatar chcesz zobaczyć (opcjonalnie)")
    async def avatar(interaction: discord.Interaction, user: discord.Member = None):
        target = user or interaction.user
        embed = discord.Embed(title=f"Avatar {target.display_name}", color=discord.Color.pink())
        if target.avatar:
            embed.set_image(url=target.avatar.url)
        else:
            embed.description = "Ten użytkownik nie ma avatara."
        await interaction.response.send_message(embed=embed)
