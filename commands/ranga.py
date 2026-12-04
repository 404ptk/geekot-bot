"""/ranga: everyone on the server with the chosen role, as mentions in an embed."""
import discord
from discord import app_commands

MAX_DESCRIPTION = 1900   # per embed
MESSAGE_BUDGET = 5800    # Discord: all embeds of one message together at most 6000 characters


def member_line(member: discord.Member) -> str:
    return f"{member.mention} · {discord.utils.escape_markdown(member.display_name)}"


def build_embeds(role: discord.Role, members) -> list[discord.Embed]:
    """Mentions split into as many embeds as needed (Discord limits a description to 4096 characters)."""
    color = role.colour if role.colour.value else discord.Color.blurple()
    members = sorted(members, key=lambda m: (m.bot, m.display_name.casefold()))
    title = f"Ranga {role.name} · {len(members)} {'osoba' if len(members) == 1 else 'osób' if not 2 <= len(members) % 10 <= 4 or 12 <= len(members) % 100 <= 14 else 'osoby'}"
    if not members:
        return [discord.Embed(title=title, description="Nikt nie ma tej rangi.", color=color)]
    pages, current = [], ""
    for member in members:
        line = member_line(member)
        if len(current) + len(line) + 1 > MAX_DESCRIPTION:
            pages.append(current)
            current = ""
        current += line + "\n"
    pages.append(current)
    return [discord.Embed(title=title if index == 0 else None, description=page, color=color)
            for index, page in enumerate(pages)]


def group_messages(embeds):
    """Embeds grouped into messages that respect Discord's per-message limits (10 embeds, 6000 characters)."""
    messages, current, size = [], [], 0
    for embed in embeds:
        length = len(embed)
        if current and (size + length > MESSAGE_BUDGET or len(current) == 10):
            messages.append(current)
            current, size = [], 0
        current.append(embed)
        size += length
    if current:
        messages.append(current)
    return messages


async def setup_ranga_commands(client, tree, guild_id):
    guild = discord.Object(id=guild_id)

    @tree.command(name="ranga", description="Wypisuje wszystkie osoby z wybraną rangą", guild=guild)
    @app_commands.describe(ranga="Ranga z serwera")
    @app_commands.guild_only()
    async def ranga(interaction: discord.Interaction, ranga: discord.Role):
        # Role list comes from Discord's own picker (no loading on our side);
        # the members are read fresh from the bot's member cache on every call.
        messages = group_messages(build_embeds(ranga, ranga.members))
        quiet = discord.AllowedMentions.none()  # clickable mentions, but nobody gets pinged
        await interaction.response.send_message(embeds=messages[0], allowed_mentions=quiet)
        for embeds in messages[1:]:
            await interaction.followup.send(embeds=embeds, allowed_mentions=quiet)
