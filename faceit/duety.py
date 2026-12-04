"""/duety: who a Faceit player wins (and loses) with among the tracked players, as an image card."""
import asyncio
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import quote

import discord
from discord import app_commands

from faceit import card_cache
from faceit.maps import MapsError, fetch_player, get_history, stat_number

logger = logging.getLogger(__name__)
DEFAULT_GAMES = 100
MIN_GAMES = 5  # shared games needed for the best / worst duo badge


def _match_stats(match):
    stats = match.get("stats", {})
    if not stats.get("Match Id") or stats.get("Result") not in ("0", "1"):
        return None
    return stats


def _kd(kills, deaths):
    return kills / deaths if deaths else float(kills)


def duo_stats(history, partner_histories):
    """Per partner: games in the same team (same match, same result), wins, both players' K/D, recent form.

    history: the player's matches, newest first; partner_histories: nickname -> that partner's matches.
    Also returns solo (no tracked teammate) and premade totals."""
    partner_index = {}
    for nick, matches in partner_histories.items():
        partner_index[nick] = {s["Match Id"]: s for s in map(_match_stats, matches) if s}

    duos = {}
    solo = {"games": 0, "wins": 0}
    premade = {"games": 0, "wins": 0}
    for match in history:
        stats = _match_stats(match)
        if not stats:
            continue
        won = stats["Result"] == "1"
        mates = []
        for nick, index in partner_index.items():
            other = index.get(stats["Match Id"])
            if other is not None and other["Result"] == stats["Result"]:
                mates.append((nick, other))
        bucket = premade if mates else solo
        bucket["games"] += 1
        bucket["wins"] += won
        for nick, other in mates:
            duo = duos.setdefault(nick, {"nick": nick, "games": 0, "wins": 0, "kills": 0, "deaths": 0,
                                         "adr": 0.0, "p_kills": 0, "p_deaths": 0, "recent": []})
            duo["games"] += 1
            duo["wins"] += won
            duo["kills"] += int(stat_number(stats, "Kills") or 0)
            duo["deaths"] += int(stat_number(stats, "Deaths") or 0)
            duo["adr"] += stat_number(stats, "ADR") or 0
            duo["p_kills"] += int(stat_number(other, "Kills") or 0)
            duo["p_deaths"] += int(stat_number(other, "Deaths") or 0)
            duo["recent"].append(won)

    result = []
    for duo in duos.values():
        games = duo["games"]
        result.append({
            "nick": duo["nick"], "games": games, "wins": duo["wins"],
            "winrate": 100 * duo["wins"] / games,
            "kd": _kd(duo["kills"], duo["deaths"]), "partner_kd": _kd(duo["p_kills"], duo["p_deaths"]),
            "adr": duo["adr"] / games, "recent": duo["recent"],
        })
    result.sort(key=lambda d: (d["games"], d["winrate"]), reverse=True)
    eligible = [d for d in result if d["games"] >= MIN_GAMES]
    if len(eligible) >= 2:
        max(eligible, key=lambda d: (d["winrate"], d["games"]))["badge"] = "best"
        min(eligible, key=lambda d: (d["winrate"], -d["games"]))["badge"] = "worst"
    return result, solo, premade


def collect_duo_data(nickname, games=DEFAULT_GAMES, player=None):
    """Blocking: the player's last `games` matches against the histories of every other tracked player."""
    from config.conf_faceit_live_settings import load_config

    player = player or fetch_player(nickname)
    others = [n for n in load_config()["players"] if n.lower() != player["nickname"].lower()]

    def partner(nick):
        try:
            data = fetch_player(nick)
        except MapsError:
            return None
        return data, get_history(data["player_id"], games)

    with ThreadPoolExecutor(max_workers=8) as pool:
        own = pool.submit(get_history, player["player_id"], games)
        partners = list(pool.map(partner, others))
        history = own.result()
    if not history:
        raise MapsError("Brak rozegranych meczów CS2 dla tego gracza.")

    profiles = {}
    histories = {}
    for result in partners:
        if result is None:
            continue
        data, matches = result
        cs2 = data.get("games", {}).get("cs2", {})
        profiles[data["nickname"]] = {"avatar": data.get("avatar"), "level": cs2.get("skill_level", 0),
                                      "elo": cs2.get("faceit_elo", 0)}
        histories[data["nickname"]] = matches
    duos, solo, premade = duo_stats(history, histories)
    for duo in duos:
        duo.update(profiles.get(duo["nick"], {}))

    cs2 = player.get("games", {}).get("cs2", {})
    return {
        "player": {"nickname": player["nickname"], "avatar": player.get("avatar"),
                   "elo": cs2.get("faceit_elo", 0), "level": cs2.get("skill_level", 0),
                   "country": str(player.get("country") or "").lower()},
        "duos": duos, "solo": solo, "premade": premade,
        "games": len(history), "min_games": MIN_GAMES,
    }


def build_duo(nickname, games=DEFAULT_GAMES):
    """PNG of the duo card; reused from the disk cache until a new match, ELO change or a new day."""
    import faceit_utils as fu
    from faceit.duety_card import render_duo

    player = fetch_player(nickname)
    latest = (fu.get_faceit_player_matches(player["player_id"], limit=1) or [{}])[0].get("stats", {}).get("Match Id")
    elo = player.get("games", {}).get("cs2", {}).get("faceit_elo")
    key = f"duety:{player['player_id']}:{latest}:{elo}:{games}:{datetime.now():%Y-%m-%d}"
    png = card_cache.get(key)
    if png is None:
        png = render_duo(collect_duo_data(nickname, games, player))
        card_cache.put(key, png)
    return png, player["nickname"]


def register_duety_command(tree, guild, faceit_nick_autocomplete):
    @tree.command(name="duety", description="Z kim z ekipy gracz Faceit wygrywa, a z kim przegrywa", guild=guild)
    @app_commands.describe(nick="Nick gracza Faceit", gry="Ile ostatnich gier sprawdzić (20–300, domyślnie 100)")
    @app_commands.autocomplete(nick=faceit_nick_autocomplete)
    async def duety(interaction: discord.Interaction, nick: str,
                    gry: app_commands.Range[int, 20, 300] = DEFAULT_GAMES):
        await interaction.response.defer()
        try:
            png, nickname = await asyncio.to_thread(build_duo, nick, gry)
        except MapsError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("duo card failed for %s", nick)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Profil", emoji="👤",
                                        url=f"https://www.faceit.com/pl/players/{quote(nickname, safe='')}"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="duety.png"), view=view)
