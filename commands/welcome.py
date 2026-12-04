"""Join / leave announcements as image cards (replacing MEE6)."""
import asyncio
import io
import logging

import discord

from config import conf_welcome_settings as welcome_config

logger = logging.getLogger(__name__)


async def _read(asset):
    if asset is None:
        return None
    try:
        return await asset.replace(size=512).read()
    except (discord.HTTPException, discord.NotFound, ValueError):
        return None


async def build_member_card(member: discord.Member, joining: bool) -> bytes:
    from commands.welcome_card import render_member_card

    guild = member.guild
    avatar, icon = await asyncio.gather(_read(member.display_avatar), _read(guild.icon))
    return await asyncio.to_thread(
        render_member_card, joining=joining, name=member.display_name, avatar=avatar,
        guild_name=guild.name, guild_icon=icon, member_count=guild.member_count,
        created_at=member.created_at, joined_at=member.joined_at)


async def announce_member(member: discord.Member, joining: bool):
    """Called from on_member_join / on_member_remove."""
    config = welcome_config.load_config()
    if not config['channel_id'] or not config['join' if joining else 'leave'] or member.bot:
        return
    channel = member.guild.get_channel(config['channel_id'])
    if channel is None:
        return
    try:
        png = await build_member_card(member, joining)
        content = member.mention if joining else None
        await channel.send(content=content, file=discord.File(io.BytesIO(png), filename="witaj.png" if joining
                                                              else "zegnaj.png"),
                           allowed_mentions=discord.AllowedMentions(users=True))
    except Exception:
        logger.exception("member card failed for %s", member)


def join_role(guild, config=None):
    """The role given on join (configured id, otherwise the default name), or None."""
    config = config or welcome_config.load_config()
    if config['role_id']:
        return guild.get_role(config['role_id'])
    return discord.utils.get(guild.roles, name=welcome_config.DEFAULT_ROLE_NAME)


async def give_join_role(member: discord.Member):
    """Called from on_member_join, independent of the join card."""
    config = welcome_config.load_config()
    if not config['auto_role'] or member.bot:
        return
    role = join_role(member.guild, config)
    if role is None or role in member.roles:
        return
    try:
        await member.add_roles(role, reason='Domyślna ranga po dołączeniu')
    except discord.HTTPException:
        logger.exception("could not give %s to %s", role, member)
