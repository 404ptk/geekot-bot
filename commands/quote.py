"""/cytat: save messages as quotes (📌 reaction or context menu) and post a random one as an image card."""
import asyncio
import io
import json
import logging
import random
from datetime import datetime
from pathlib import Path

import discord
from discord import app_commands

logger = logging.getLogger(__name__)
QUOTES_FILE = Path("txt/quotes.json")
PIN = "📌"
MAX_LENGTH = 400
MONTHS = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
          "października", "listopada", "grudnia"]
_lock = asyncio.Lock()


def load_quotes():
    if not QUOTES_FILE.exists():
        return []
    with QUOTES_FILE.open(encoding="utf-8") as file:
        return json.load(file)


def save_quotes(quotes):
    QUOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = QUOTES_FILE.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(quotes, file, ensure_ascii=False, indent=2)
    temporary.replace(QUOTES_FILE)


def check_message(message, quotes):
    """None if the message can be saved, otherwise the reason (Polish)."""
    if message.author.bot:
        return "Nie zapisuję wiadomości botów."
    if not message.content.strip():
        return "Ta wiadomość nie ma tekstu."
    if len(message.content) > MAX_LENGTH:
        return f"Za długa wiadomość (max {MAX_LENGTH} znaków)."
    existing = next((q for q in quotes if q["message_id"] == message.id), None)
    if existing:
        return f"Ta wiadomość jest już zapisana jako cytat #{existing['id']}."
    return None


def make_quote(message, saved_by, quotes):
    return {
        "id": max((q["id"] for q in quotes), default=0) + 1,
        "guild_id": message.guild.id if message.guild else None,
        "channel_id": message.channel.id,
        "channel": getattr(message.channel, "name", ""),
        "message_id": message.id,
        "author_id": message.author.id,
        "author": message.author.display_name,
        "text": message.clean_content.strip(),
        "created": message.created_at.isoformat(),
        "saved_by_id": saved_by.id,
        "saved_by": saved_by.display_name,
        "url": message.jump_url,
    }


async def save_message(message, saved_by):
    """(quote, None) when saved, (None, reason) otherwise."""
    async with _lock:
        quotes = load_quotes()
        reason = check_message(message, quotes)
        if reason:
            return None, reason
        quote = make_quote(message, saved_by, quotes)
        quotes.append(quote)
        save_quotes(quotes)
        return quote, None


def pick_quote(quotes, author_id=None, rng=random):
    pool = [q for q in quotes if author_id is None or q["author_id"] == author_id]
    return rng.choice(pool) if pool else None


def polish_date(value):
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


async def card_data(client, guild, quote):
    """The dict for commands.quote_card: current nick, avatar and role colour when the author is still here."""
    created = datetime.fromisoformat(quote["created"])
    member = guild.get_member(quote["author_id"]) if guild else None
    user = member
    if user is None:
        try:
            user = await client.fetch_user(quote["author_id"])
        except discord.HTTPException:
            user = None
    avatar = None
    if user is not None:
        try:
            avatar = await user.display_avatar.replace(size=256, format="png").read()
        except discord.HTTPException:
            avatar = None
    color = member.colour.to_rgb() if member is not None and member.colour.value else None
    meta = f"#{quote['channel']} · {polish_date(created)}" if quote.get("channel") else polish_date(created)
    return {"id": quote["id"], "text": quote["text"], "author": user.display_name if user else quote["author"],
            "meta": meta, "when": f"{created:%d.%m.%Y %H:%M}", "saved_by": quote["saved_by"],
            "avatar": avatar, "color": color}


def jump_view(quote):
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="Przejdź do wiadomości", url=quote["url"]))
    return view


async def setup_quote_commands(client, tree, guild_id):
    guild_obj = discord.Object(id=guild_id)

    @tree.command(name="cytat", description="Losowy zapisany cytat z serwera (opcjonalnie konkretnej osoby)",
                  guild=guild_obj)
    @app_commands.describe(osoba="Losuj tylko cytaty tej osoby")
    @app_commands.guild_only()
    async def cytat(interaction: discord.Interaction, osoba: discord.User | None = None):
        from commands.quote_card import render_quote
        from config.conf_quotes_settings import load_config

        quote = pick_quote(load_quotes(), osoba.id if osoba else None)
        if quote is None:
            who = f" od {osoba.display_name}" if osoba else ""
            await interaction.response.send_message(
                f"Brak zapisanych cytatów{who}. Zapisz wiadomość reakcją {PIN} albo PPM → Aplikacje → Zapisz cytat.",
                ephemeral=True)
            return
        await interaction.response.defer()
        try:
            data = await card_data(client, interaction.guild, quote)
            png = await asyncio.to_thread(render_quote, data, load_config()["style"])
        except Exception:
            logger.exception("quote card failed")
            await interaction.followup.send("Nie udało się wygenerować cytatu.")
            return
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename=f"cytat_{quote['id']}.png"),
                                        view=jump_view(quote))

    @tree.context_menu(name="Zapisz cytat", guild=guild_obj)
    async def save_context(interaction: discord.Interaction, message: discord.Message):
        quote, reason = await save_message(message, interaction.user)
        if reason:
            await interaction.response.send_message(reason, ephemeral=True)
            return
        await interaction.response.send_message(
            f"{PIN} Zapisano cytat **#{quote['id']}** ({quote['author']}).", allowed_mentions=discord.AllowedMentions.none())

    async def on_raw_reaction_add(payload: discord.RawReactionActionEvent):
        if str(payload.emoji) != PIN or payload.guild_id != guild_id or payload.user_id == client.user.id:
            return
        channel = client.get_channel(payload.channel_id)
        guild = client.get_guild(payload.guild_id)
        saver = guild.get_member(payload.user_id) if guild else None
        if channel is None or saver is None or saver.bot:
            return
        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            return
        quote, reason = await save_message(message, saver)
        if quote:
            await message.reply(f"{PIN} Zapisano cytat **#{quote['id']}** (zapisał(a) {saver.display_name}).",
                                mention_author=False, allowed_mentions=discord.AllowedMentions.none())

    client.add_listener(on_raw_reaction_add)
