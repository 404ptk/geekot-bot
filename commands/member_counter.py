"""Keeps the number of server members in a channel name, e.g. "Liczba: 76" (replacing the ServerStats bot)."""
import logging

import discord
from discord.ext import tasks

from config import conf_counter_settings as counter_config

logger = logging.getLogger(__name__)
_client = None


def member_count(guild: discord.Guild, bots: bool) -> int:
    if bots or not guild.chunked:
        return guild.member_count or len(guild.members)
    return sum(1 for member in guild.members if not member.bot)


def channel_name(prefix: str, count: int) -> str:
    return f"{prefix}{count}"[:100]


async def update_counter(client=None):
    """Renames the configured channel when the count changed. Returns (ok, message) for the panel."""
    client = client or _client
    config = counter_config.load_config()
    if not config['enabled'] or not config['channel_id'] or client is None:
        return False, 'Licznik jest wyłączony albo nie wybrano kanału.'
    channel = client.get_channel(config['channel_id'])
    if channel is None:
        return False, 'Nie znaleziono wybranego kanału.'
    name = channel_name(config['prefix'], member_count(channel.guild, config['bots']))
    if channel.name == name:
        return True, f'Nazwa jest aktualna: **{name}**'
    try:
        await channel.edit(name=name, reason='Licznik członków serwera')
    except discord.Forbidden:
        return False, 'Bot nie ma uprawnienia „Zarządzanie kanałami” dla tego kanału.'
    except discord.HTTPException as error:
        # Discord allows only 2 renames of a channel per 10 minutes; the next loop run will retry
        logger.warning("member counter rename failed: %s", error)
        return False, 'Discord chwilowo blokuje zmianę nazwy (limit 2 zmiany na 10 min). Spróbuję przy kolejnym odświeżeniu.'
    return True, f'Zmieniono nazwę na **{name}**'


@tasks.loop(minutes=10)
async def counter_loop():
    try:
        await update_counter()
    except Exception:
        logger.exception("member counter update failed")


async def setup_member_counter(client):
    global _client
    _client = client
    if not counter_loop.is_running():
        counter_loop.start()
