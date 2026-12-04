"""/porownaj: two Faceit players side by side as an image card (replaces the old /compare embed)."""
import asyncio
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import quote

import discord
from discord import app_commands

from faceit import card_cache
from faceit.compare_card import render_compare
from faceit.faceit import HISTORY, ProfileError, collect_profile_data, fetch_player

logger = logging.getLogger(__name__)
SHARED_HISTORY = HISTORY  # shared games come from the same last matches as the stats


def together_stats(history_a, history_b, name_a, name_b):
    """Games the two played in the same team within their last matches, seen from both sides.

    Returns None when they did not play together; otherwise games, wins, winrate, the form of those games,
    and per player: share of their own games played with the other, K/D and ADR together, winrate apart."""
    from faceit.duety import duo_stats

    duo_a = duo_stats(history_a, {name_b: history_b})[0]
    if not duo_a:
        return None
    duo_b = duo_stats(history_b, {name_a: history_a})[0][0]
    duo_a = duo_a[0]

    def side(history, duo):
        results = [m.get("stats", {}).get("Result") for m in history]
        played = sum(r in ("0", "1") for r in results)
        won = sum(r == "1" for r in results)
        apart = played - duo["games"]
        return {"share": 100 * duo["games"] / played if played else 0,
                "kd": duo["kd"], "adr": duo["adr"],
                "apart_winrate": 100 * (won - duo["wins"]) / apart if apart else None}

    return {"games": duo_a["games"], "wins": duo_a["wins"], "winrate": duo_a["winrate"], "recent": duo_a["recent"],
            "a": side(history_a, duo_a), "b": side(history_b, duo_b)}


def fetch_both(nick_a, nick_b):
    """Blocking: both players and their last matches (the cheap part, also used for the cache key)."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(fetch_player, (nick_a, nick_b)))


def collect_compare_data(nick_a, nick_b, fetched=None):
    """Blocking: both profiles (in parallel) plus their shared matches."""
    import faceit_utils as fu

    (data_a, matches_a), (data_b, matches_b) = fetched or fetch_both(nick_a, nick_b)
    if data_a["player_id"] == data_b["player_id"]:
        raise ProfileError("Nie możesz porównać tej samej osoby.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        profiles = pool.map(lambda args: collect_profile_data(*args),
                            ((data_a["nickname"], data_a, matches_a), (data_b["nickname"], data_b, matches_b)))
        histories = pool.map(lambda pid: fu.get_faceit_player_matches(pid, limit=SHARED_HISTORY) or [],
                             (data_a["player_id"], data_b["player_id"]))
        profile_a, profile_b = profiles
        history_a, history_b = histories
    together = together_stats(history_a, history_b, data_a["nickname"], data_b["nickname"])
    return {"a": profile_a, "b": profile_b, "together": together,
            "history": HISTORY, "shared_history": SHARED_HISTORY}


def build_compare(nick_a, nick_b):
    """PNG of the comparison; reused from the disk cache until either player plays, changes ELO or a new day."""
    fetched = fetch_both(nick_a, nick_b)
    (data_a, matches_a), (data_b, matches_b) = fetched
    if data_a["player_id"] == data_b["player_id"]:
        raise ProfileError("Nie możesz porównać tej samej osoby.")
    parts = []
    for data, matches in fetched:
        elo = data.get("games", {}).get("cs2", {}).get("faceit_elo")
        parts.append(f"{data['player_id']}:{matches[0].get('stats', {}).get('Match Id')}:{elo}")
    key = f"compare:{'|'.join(parts)}:{datetime.now():%Y-%m-%d}"
    png = card_cache.get(key)
    if png is None:
        png = render_compare(collect_compare_data(nick_a, nick_b, fetched))
        card_cache.put(key, png)
    return png, data_a["nickname"], data_b["nickname"]


def register_porownaj_command(tree, guild, faceit_nick_autocomplete):
    async def nick1_autocomplete(interaction: discord.Interaction, current: str):
        other = getattr(getattr(interaction, "namespace", None), "nick2", None)
        return [c for c in await faceit_nick_autocomplete(interaction, current) if c.value != other]

    async def nick2_autocomplete(interaction: discord.Interaction, current: str):
        other = getattr(getattr(interaction, "namespace", None), "nick1", None)
        return [c for c in await faceit_nick_autocomplete(interaction, current) if c.value != other]

    @tree.command(name="porownaj", description="Porównuje dwóch graczy Faceit (ostatnie 20 meczów i wspólne gry)",
                  guild=guild)
    @app_commands.describe(nick1="Pierwszy gracz", nick2="Drugi gracz")
    @app_commands.autocomplete(nick1=nick1_autocomplete, nick2=nick2_autocomplete)
    async def porownaj(interaction: discord.Interaction, nick1: str, nick2: str):
        if nick1.strip().lower() == nick2.strip().lower():
            await interaction.response.send_message(embed=discord.Embed(
                title="❌ Błąd", description="Nie możesz porównać tej samej osoby.", color=discord.Color.red()),
                ephemeral=True)
            return
        await interaction.response.defer()
        try:
            png, name_a, name_b = await asyncio.to_thread(build_compare, nick1, nick2)
        except ProfileError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("porownaj failed for %s vs %s", nick1, nick2)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        for name in (name_a, name_b):
            view.add_item(discord.ui.Button(label=name, emoji="👤",
                                            url=f"https://www.faceit.com/pl/players/{quote(name, safe='')}"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="porownaj.png"), view=view)
