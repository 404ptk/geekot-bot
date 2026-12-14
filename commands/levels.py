"""Account levels: XP for chat messages and countable voice time (the same activity /ranking counts),
rank tiers by level, a level-up card on the ranks channel, /level and /toplvl.

XP is stored separately from txt/server_stats.json, so resetting /ranking does not take levels away."""
import asyncio
import io
import json
import logging
import random
import threading
import time
from pathlib import Path
from typing import Optional

import discord
from discord import app_commands
from discord.ext import tasks
from PIL import Image

LEVELS_FILE = Path("txt/levels.json")
STATS_FILE = Path("txt/server_stats.json")
META_KEY = "_meta"

MESSAGE_XP = (17, 27)          # random per message
MESSAGE_COOLDOWN = 60          # seconds: at most one rewarded message per minute (anti-spam)
VOICE_XP_PER_MINUTE = 10       # same rules as /ranking: unmuted, at least 2 active people
TOP_N = 10
ANNOUNCE_EVERY = 5             # below ANNOUNCE_ALL_FROM: level-up card only at LVL 5, 10, 15, 20
ANNOUNCE_ALL_FROM = 25         # from this level on every level gets a card (one level takes ~7 h+ of voice)

# Ranks by level, no Discord roles for now (display only).
TIERS = [
    {"name": "Nowicjusz", "min_level": 0, "color": (150, 158, 172)},
    {"name": "Bywalec", "min_level": 5, "color": (70, 190, 110)},
    {"name": "Stały gość", "min_level": 10, "color": (88, 166, 255)},
    {"name": "Weteran", "min_level": 20, "color": (163, 113, 247)},
    {"name": "Elita", "min_level": 30, "color": (255, 85, 0)},
    {"name": "Legenda", "min_level": 50, "color": (255, 200, 87)},
]

_lock = threading.Lock()
_pending_levelups: list[tuple[int, int, int]] = []   # (user_id, old_level, new_level)
_last_message_xp: dict[int, float] = {}
CLIENT_REF: Optional[discord.Client] = None
GUILD_ID: Optional[int] = None


# --- curve ---------------------------------------------------------------------------------------------------
def xp_for_next(level: int) -> int:
    """XP needed to go from `level` to `level + 1`."""
    return 5 * level * level + 50 * level + 100


def level_from_xp(xp: float) -> tuple[int, int, int]:
    """(level, xp into the current level, xp needed for the next one)."""
    level, rest = 0, int(xp)
    while rest >= xp_for_next(level):
        rest -= xp_for_next(level)
        level += 1
    return level, rest, xp_for_next(level)


def tier_for(level: int) -> dict:
    return [t for t in TIERS if level >= t["min_level"]][-1]


def next_tier(level: int) -> Optional[dict]:
    return next((t for t in TIERS if t["min_level"] > level), None)


# --- storage -------------------------------------------------------------------------------------------------
def _seed_from_ranking() -> dict:
    """First run: start everyone from what /ranking has counted so far."""
    try:
        stats = json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    data = {}
    for uid, value in stats.items():
        if uid.startswith("_") or not isinstance(value, dict):
            continue
        msg_xp = int(value.get("messages", 0)) * MESSAGE_XP[0]
        voice_xp = value.get("voice_time", 0) / 60 * VOICE_XP_PER_MINUTE
        if msg_xp or voice_xp:
            data[uid] = {"xp": msg_xp + voice_xp, "msg_xp": msg_xp, "voice_xp": voice_xp}
    return data


def load_levels() -> dict:
    try:
        document = json.loads(LEVELS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        document = _seed_from_ranking()
        document[META_KEY] = {"seeded_at": time.time()}
        _save(document)
    except ValueError:
        logging.error("levels.json is corrupt, starting empty in memory")
        document = {}
    return document


def _save(document: dict) -> None:
    LEVELS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LEVELS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(document, indent=2), encoding="utf-8")
    tmp.replace(LEVELS_FILE)


def users(document: dict) -> dict:
    return {uid: v for uid, v in document.items() if uid != META_KEY}


def _add_xp(user_id: int, amount: float, field: str) -> Optional[tuple[int, int]]:
    if amount <= 0:
        return None
    with _lock:
        document = load_levels()
        entry = document.setdefault(str(user_id), {"xp": 0, "msg_xp": 0, "voice_xp": 0})
        old_level = level_from_xp(entry["xp"])[0]
        entry["xp"] += amount
        entry[field] = entry.get(field, 0) + amount
        new_level = level_from_xp(entry["xp"])[0]
        _save(document)
    if new_level > old_level:
        _pending_levelups.append((user_id, old_level, new_level))
        return old_level, new_level
    return None


def level_summary() -> tuple[int, int]:
    """(people with XP, highest level)."""
    document = load_levels()
    xps = [v.get("xp", 0) for v in users(document).values() if v.get("xp", 0) > 0]
    return len(xps), max((level_from_xp(x)[0] for x in xps), default=0)


def reset_levels(now: Optional[float] = None) -> bool:
    """Everyone back to 0 XP / LVL 0. Does not re-seed from /ranking."""
    with _lock:
        try:
            _save({META_KEY: {"reset_at": now or time.time()}})
        except OSError:
            logging.exception("Levels: reset failed")
            return False
        _pending_levelups.clear()
        _last_message_xp.clear()
    return True


def add_message_xp(user_id: int, timestamp: Optional[float] = None) -> None:
    now = timestamp or time.time()
    if now - _last_message_xp.get(user_id, 0) < MESSAGE_COOLDOWN:
        return
    _last_message_xp[user_id] = now
    _add_xp(user_id, random.randint(*MESSAGE_XP), "msg_xp")


def add_voice_xp(user_id: int, seconds: float) -> None:
    """Called whenever /ranking credits voice time, so the same counting rules apply."""
    _add_xp(user_id, seconds / 60 * VOICE_XP_PER_MINUTE, "voice_xp")


def leaderboard(document: dict) -> list[tuple[str, float]]:
    return sorted(((uid, v.get("xp", 0)) for uid, v in users(document).items() if v.get("xp", 0) > 0),
                  key=lambda x: (-x[1], int(x[0])))


# --- images --------------------------------------------------------------------------------------------------
def _open_avatar(raw: Optional[bytes]):
    if not raw:
        return None
    try:
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except OSError:
        return None


def _stamp() -> str:
    """Small print on the /level and /toplvl cards: levels reset together with /ranking."""
    from commands.fun import ranking_reset_label
    return ranking_reset_label()


def build_levelup_image(name: str, avatar_raw: Optional[bytes], old_level: int, new_level: int, xp: float) -> io.BytesIO:
    from commands.levels_card import render_levelup

    level, into, needed = level_from_xp(xp)
    avatar = _open_avatar(avatar_raw)
    tier = tier_for(level)
    crossed = tier_for(old_level)["name"] != tier["name"]
    png = render_levelup(name=name, avatar=avatar, old_level=old_level,
                         level=level, tier=tier, new_tier=tier if crossed else None, xp_into=into, xp_needed=needed)
    return io.BytesIO(png)


def build_profile_image(member: discord.Member, avatar_raw: Optional[bytes], document: dict) -> io.BytesIO:
    from commands.levels_card import render_profile, short
    from commands.ranking_card import MSG, VOICE

    entry = document.get(str(member.id), {})
    xp = entry.get("xp", 0)
    level, into, needed = level_from_xp(xp)
    board = leaderboard(document)
    rank = next((i for i, (uid, _) in enumerate(board, 1) if uid == str(member.id)), None)
    voice_minutes = entry.get("voice_xp", 0) / VOICE_XP_PER_MINUTE
    sources = [
        ("Wiadomości", f"{short(entry.get('msg_xp', 0))} XP", MSG),
        ("Kanały głosowe", f"{short(entry.get('voice_xp', 0))} XP", VOICE),
        ("Czas na głosowych", f"{int(voice_minutes // 60)}h {int(voice_minutes % 60)}m", (120, 126, 140)),
    ]
    png = render_profile(name=member.display_name,
                         role_color=member.colour.to_rgb() if member.colour.value else None,
                         avatar=_open_avatar(avatar_raw), level=level, tier=tier_for(level),
                         next_tier=next_tier(level), xp_total=xp, xp_into=into, xp_needed=needed,
                         rank=rank, total=len(board), sources=sources, tiers=TIERS, stamp=_stamp())
    return io.BytesIO(png)


def build_leaderboard_image(guild, document: dict, self_id: str) -> io.BytesIO:
    from commands.fun import _get_cached_avatar, _resolve_display_name
    from commands.levels_card import render_leaderboard

    board = leaderboard(document)

    def row(place, uid, xp):
        level, into, needed = level_from_xp(xp)
        return {"place": place, "name": _resolve_display_name(guild, uid), "avatar": _get_cached_avatar(uid, 256),
                "level": level, "tier": tier_for(level), "xp_total": xp, "share": into / needed,
                "is_self": uid == self_id}

    rows = [row(i, uid, xp) for i, (uid, xp) in enumerate(board[:TOP_N], 1)]
    self_row = next((row(i, uid, xp) for i, (uid, xp) in enumerate(board, 1) if uid == self_id and i > TOP_N), None)
    return io.BytesIO(render_leaderboard(rows, self_row, _stamp()))


# --- discord -------------------------------------------------------------------------------------------------
async def _read_avatar(member) -> Optional[bytes]:
    try:
        return await asyncio.wait_for(member.display_avatar.with_size(512).read(), timeout=10)
    except (discord.HTTPException, asyncio.TimeoutError):
        return None


@tasks.loop(seconds=15)
async def announce_levelups():
    if not _pending_levelups or CLIENT_REF is None:
        return
    from config import conf_levels_settings as levels_settings

    settings = levels_settings.load_config()
    channel = CLIENT_REF.get_channel(settings['channel_id'])
    guild = CLIENT_REF.get_guild(GUILD_ID) if GUILD_ID else None
    # one card per person even if several levels came at once
    merged: dict[int, tuple[int, int]] = {}
    while _pending_levelups:
        uid, old, new = _pending_levelups.pop(0)
        merged[uid] = (min(old, merged.get(uid, (old, new))[0]), new)
    if not settings['enabled']:
        return  # announcements off: drop the queue, levels themselves keep counting
    if channel is None or guild is None:
        logging.warning("Levels: ranks channel %s not found", settings['channel_id'])
        return
    document = load_levels()
    for uid, (old, new) in merged.items():
        # low levels come fast: announce them only every ANNOUNCE_EVERY levels (rank thresholds are multiples
        # of it), from ANNOUNCE_ALL_FROM on every level
        if new < ANNOUNCE_ALL_FROM and new // ANNOUNCE_EVERY == old // ANNOUNCE_EVERY:
            continue
        member = guild.get_member(uid)
        if member is None or member.bot:
            continue
        try:
            xp = document.get(str(uid), {}).get("xp", 0)
            buffer = await asyncio.to_thread(build_levelup_image, member.display_name, await _read_avatar(member),
                                             old, new, xp)
            tier = tier_for(new)
            crossed = tier_for(old)["name"] != tier["name"]
            line = (f"{member.mention} wbija **LVL {new}** i dostaje rangę **{tier['name']}**!" if crossed
                    else f"{member.mention} wbija **LVL {new}**!")
            await channel.send(line, file=discord.File(buffer, filename=f"levelup_{uid}.png"),
                               allowed_mentions=discord.AllowedMentions(users=True))
        except Exception:
            logging.exception("Levels: level-up announcement failed for %s", uid)


async def setup_levels_commands(client: discord.Client, tree: app_commands.CommandTree, guild_id: int):
    global CLIENT_REF, GUILD_ID
    CLIENT_REF, GUILD_ID = client, guild_id
    guild_obj = discord.Object(id=guild_id)
    await asyncio.to_thread(load_levels)  # seeds txt/levels.json from /ranking on the first run
    if not announce_levelups.is_running():
        announce_levelups.start()

    @tree.command(name="level", description="Pokazuje poziom konta i rangę", guild=guild_obj)
    @app_commands.describe(nick="Użytkownik (opcjonalnie)")
    async def level_cmd(interaction: discord.Interaction, nick: Optional[discord.Member] = None):
        member = nick or interaction.user
        if member.bot:
            await interaction.response.send_message("Boty nie zbierają XP.", ephemeral=True)
            return
        await interaction.response.defer()
        document = await asyncio.to_thread(load_levels)
        buffer = await asyncio.to_thread(build_profile_image, member, await _read_avatar(member), document)
        await interaction.followup.send(file=discord.File(buffer, filename=f"level_{member.id}.png"))

    @tree.command(name="toplvl", description="Ranking poziomów kont na serwerze", guild=guild_obj)
    async def toplvl_cmd(interaction: discord.Interaction):
        await interaction.response.defer()
        from commands.fun import ensure_ranking_avatar_cache

        document = await asyncio.to_thread(load_levels)
        board = leaderboard(document)
        if not board:
            await interaction.followup.send("Nikt jeszcze nie ma XP.", ephemeral=True)
            return
        guild = interaction.guild or client.get_guild(guild_id)
        ids = [uid for uid, _ in board[:TOP_N]] + [str(interaction.user.id)]
        await ensure_ranking_avatar_cache(guild, ids)
        buffer = await asyncio.to_thread(build_leaderboard_image, guild, document, str(interaction.user.id))
        await interaction.followup.send(file=discord.File(buffer, filename="toplvl.png"))
