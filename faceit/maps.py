"""/maps: CS2 map statistics of a Faceit player as an image card."""
import asyncio
import io
import logging
import math
from datetime import datetime
from urllib.parse import quote

import discord
import requests
from discord import app_commands

from faceit import card_cache
from faceit.maps_card import render_maps

logger = logging.getLogger(__name__)
RECENT = 100  # matches scanned for the recent form on every map


class MapsError(Exception):
    pass


def stat_number(stats, key):
    try:
        number = float(stats[key])
        return number if math.isfinite(number) and number >= 0 else None
    except (KeyError, TypeError, ValueError):
        return None


def parse_map_stats(payload):
    """Lifetime 5v5 stats per map, most played first."""
    maps = []
    for segment in payload.get("segments", []):
        if segment.get("type") != "Map" or segment.get("mode") != "5v5":
            continue
        stats = segment.get("stats") or {}
        matches = stat_number(stats, "Matches")
        if matches is None or matches < 1:
            continue
        wins = stat_number(stats, "Wins")
        winrate = stat_number(stats, "Win Rate %")
        if winrate is None and wins is not None:
            winrate = wins / matches * 100
        if wins is None and winrate is not None:
            wins = round(matches * winrate / 100)
        entry = stat_number(stats, "Entry Success Rate")
        maps.append({
            "name": segment.get("label") or "Nieznana mapa",
            "image": segment.get("img_regular") or segment.get("img_small"),
            "matches": int(matches),
            "wins": int(wins or 0),
            "winrate": winrate,
            "kd": stat_number(stats, "Average K/D Ratio"),
            "adr": stat_number(stats, "ADR"),
            "hs": stat_number(stats, "Average Headshots %"),
            "entry": entry * 100 if entry is not None and entry <= 1 else entry,
            "recent": [],
        })
    maps.sort(key=lambda item: item["matches"], reverse=True)
    return maps


def add_recent_form(maps, history):
    """Results on every map from the last matches, newest first."""
    by_name = {m["name"].lower(): m for m in maps}
    for match in history:
        stats = match.get("stats", {})
        name = str(stats.get("Map", "")).replace("de_", "").lower()
        target = by_name.get(name)
        if target is not None and stats.get("Result") in ("0", "1"):
            target["recent"].append(stats["Result"] == "1")


def maps_from_history(history, art):
    """Per-map stats from the player's match history only (the /maps N mode); art: map name -> image URL."""
    by_name = {}
    for match in history:
        stats = match.get("stats", {})
        if stats.get("Result") not in ("0", "1"):
            continue
        name = str(stats.get("Map", "")).replace("de_", "").capitalize() or "Nieznana mapa"
        item = by_name.setdefault(name.lower(), {
            "name": art.get(name.lower(), (name, None))[0], "image": art.get(name.lower(), (name, None))[1],
            "matches": 0, "wins": 0, "kills": 0, "deaths": 0, "damage": 0.0, "rounds": 0, "hs_sum": 0.0,
            "recent": []})
        rounds = int(stat_number(stats, "Rounds") or 0) or sum(
            int(x) for x in str(stats.get("Score", "0/0")).split("/") if x.strip().isdigit()) or 1
        won = stats["Result"] == "1"
        item["matches"] += 1
        item["wins"] += won
        item["kills"] += int(stat_number(stats, "Kills") or 0)
        item["deaths"] += int(stat_number(stats, "Deaths") or 0)
        item["damage"] += (stat_number(stats, "ADR") or 0) * rounds
        item["rounds"] += rounds
        item["hs_sum"] += stat_number(stats, "Headshots %") or 0
        item["recent"].append(won)
    maps = []
    for item in by_name.values():
        games = item["matches"]
        maps.append({
            "name": item["name"], "image": item["image"], "matches": games, "wins": item["wins"],
            "winrate": 100 * item["wins"] / games,
            "kd": item["kills"] / item["deaths"] if item["deaths"] else float(item["kills"]),
            "adr": item["damage"] / max(1, item["rounds"]),
            "hs": item["hs_sum"] / games,
            "entry": None, "kills_per_match": item["kills"] / games,
            "recent": item["recent"],
        })
    maps.sort(key=lambda m: m["matches"], reverse=True)
    return maps


def get_history(player_id, count):
    """The last `count` matches, fetched in pages of 100 (the API maximum)."""
    import faceit_utils as fu

    history = []
    while len(history) < count:
        page = fu.get_faceit_player_matches(player_id, limit=min(100, count - len(history)), offset=len(history))
        if not page:
            break
        history.extend(page)
        if len(page) < 100:
            break
    return history[:count]


def mark_best_and_worst(maps, min_matches=10):
    """Best / worst map by winrate among maps with enough games."""
    eligible = [m for m in maps if m["matches"] >= min_matches and m["winrate"] is not None]
    if len(eligible) >= 2:
        max(eligible, key=lambda m: (m["winrate"], m["matches"]))["badge"] = "best"
        min(eligible, key=lambda m: (m["winrate"], -m["matches"]))["badge"] = "worst"


def fetch_player(nickname):
    import faceit_utils as fu

    player = fu.get_faceit_player_data(nickname)
    if not player:
        raise MapsError(f"Nie znaleziono gracza o nicku **{nickname}** na Faceit.")
    return player


def collect_maps_data(nickname, last=None, player=None):
    """Blocking: player and map stats; lifetime by default, or only from the last `last` matches."""
    import faceit_utils as fu

    player = player or fetch_player(nickname)
    try:
        response = requests.get(f"https://open.faceit.com/data/v4/players/{player['player_id']}/stats/cs2",
                                headers={"Authorization": f"Bearer {fu.FACEIT_API_KEY}"}, timeout=15)
    except requests.RequestException:
        raise MapsError("Nie udało się pobrać statystyk Faceit. Spróbuj ponownie za chwilę.")
    if response.status_code == 404:
        raise MapsError("Brak statystyk map CS2 dla tego gracza.")
    if response.status_code != 200:
        raise MapsError("Nie udało się pobrać statystyk Faceit. Spróbuj ponownie za chwilę.")
    lifetime = parse_map_stats(response.json())
    history = get_history(player["player_id"], max(RECENT, last or 0))
    if last:
        art = {m["name"].lower(): (m["name"], m["image"]) for m in lifetime}
        maps = maps_from_history(history[:last], art)
        min_matches = max(3, last // 20)
    else:
        maps = lifetime
        add_recent_form(maps, history[:RECENT])
        min_matches = 10
    if not maps:
        raise MapsError("Brak rozegranych map CS2 w trybie 5v5.")
    mark_best_and_worst(maps, min_matches)
    cs2 = player.get("games", {}).get("cs2", {})
    return {
        "player": {"nickname": player["nickname"], "avatar": player.get("avatar"),
                   "elo": cs2.get("faceit_elo", 0), "level": cs2.get("skill_level", 0),
                   "country": str(player.get("country") or "").lower()},
        "maps": maps,
        "recent": RECENT,
        "last": min(last, len(history)) if last else None,
        "min_matches": min_matches,
    }


def build_maps(nickname, last=None):
    """PNG of the map card; reused from the disk cache until a new match, ELO change or a new day."""
    import faceit_utils as fu

    player = fetch_player(nickname)
    latest = (fu.get_faceit_player_matches(player["player_id"], limit=1) or [{}])[0].get("stats", {}).get("Match Id")
    elo = player.get("games", {}).get("cs2", {}).get("faceit_elo")
    key = f"maps:{player['player_id']}:{latest}:{elo}:{last}:{datetime.now():%Y-%m-%d}"
    png = card_cache.get(key)
    if png is None:
        png = render_maps(collect_maps_data(nickname, last, player))
        card_cache.put(key, png)
    return png, player["nickname"]


def register_maps_command(tree, guild, faceit_nick_autocomplete):
    @tree.command(name="maps", description="Pokazuje statystyki map CS2 gracza Faceit", guild=guild)
    @app_commands.describe(nick="Nick gracza Faceit",
                           gry="Tylko ostatnie N gier (10–300); bez tego: statystyki z całej historii")
    @app_commands.autocomplete(nick=faceit_nick_autocomplete)
    async def maps(interaction: discord.Interaction, nick: str, gry: app_commands.Range[int, 10, 300] = None):
        await interaction.response.defer()
        try:
            png, nickname = await asyncio.to_thread(build_maps, nick, gry)
        except MapsError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("maps card failed for %s", nick)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Profil", emoji="👤",
                                        url=f"https://www.faceit.com/pl/players/{quote(nickname, safe='')}"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="mapy.png"), view=view)
