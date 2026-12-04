"""/discordfaceit: Faceit ranking of the tracked players as an image card."""
import asyncio
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import discord

from config.conf_faceit_live_settings import load_config

logger = logging.getLogger(__name__)
LEVEL_FLOORS = [0, 100, 501, 751, 901, 1051, 1201, 1351, 1531, 1751, 2001]  # ELO where level N starts


def next_level_gap(elo):
    """(next level, ELO missing) or None at level 10."""
    for level in range(2, 11):
        if elo < LEVEL_FLOORS[level]:
            return level, LEVEL_FLOORS[level] - elo
    return None


def collect_ranking():
    """Blocking: profiles and last 5 results of all tracked players (in parallel), compared with the previous
    call (position, ELO) and with today's start (daily ELO). Saves the state for the next call."""
    import faceit_utils as fu

    daily = fu.load_daily_stats()
    daily_start = daily.get("stats", {}) if daily.get("date") == datetime.now().strftime("%Y-%m-%d") else {}
    previous = fu.load_faceit_ranking() or []
    previous_pos = {p["nickname"]: i for i, p in enumerate(previous)}
    previous_elo = {p["nickname"]: p["elo"] for p in previous}

    def fetch(nickname):
        data = fu.get_faceit_player_data(nickname)
        if not data:
            return None
        cs2 = data.get("games", {}).get("cs2", {})
        matches = fu.get_faceit_player_matches(data["player_id"], limit=5) if data.get("player_id") else []
        form = [m.get("stats", {}).get("Result") == "1" for m in matches or []
                if m.get("stats", {}).get("Result") in ("0", "1")]
        elo = cs2.get("faceit_elo") if isinstance(cs2.get("faceit_elo"), int) else 0
        level = cs2.get("skill_level") if isinstance(cs2.get("skill_level"), int) else 0
        return {"nickname": nickname, "avatar": data.get("avatar"), "country": str(data.get("country") or "").lower(),
                "elo": elo, "level": level, "form": form}

    with ThreadPoolExecutor(max_workers=8) as pool:
        players = [p for p in pool.map(fetch, load_config()["players"]) if p]
    players.sort(key=lambda p: (p["elo"], p["level"]), reverse=True)

    for index, p in enumerate(players):
        nick = p["nickname"]
        p["moved"] = previous_pos[nick] - index if nick in previous_pos else None  # + up, - down
        p["elo_change"] = p["elo"] - previous_elo[nick] if nick in previous_elo else None
        start = daily_start.get(nick)
        p["today"] = p["elo"] - start if isinstance(start, int) else None
    fu.save_faceit_ranking([{"nickname": p["nickname"], "level": p["level"], "elo": p["elo"]} for p in players])
    return players


def build_discordfaceit():
    from faceit.discordfaceit_card import render_team_ranking

    players = collect_ranking()
    return render_team_ranking(players)


def register_discordfaceit_command(tree, guild):
    @tree.command(name="discordfaceit", description="Wyświetla ranking Faceit graczy z discorda", guild=guild)
    async def discordfaceit(interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            png = await asyncio.to_thread(build_discordfaceit)
        except Exception:
            logger.exception("discordfaceit card failed")
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować rankingu.", color=discord.Color.red()))
            return
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="ranking_faceit.png"))
