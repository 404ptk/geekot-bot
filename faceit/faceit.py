"""/faceit: player profile (ELO, ranking, form, last matches) as an image card."""
import asyncio
import io
import logging
import time
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import discord
from discord import app_commands

from faceit import card_cache
from faceit.last_card import player_metrics
from faceit.profile_card import render_profile
from faceit.rankings import get_player_ranking

logger = logging.getLogger(__name__)

HISTORY = 20
TABLE_ROWS = 10


class ProfileError(Exception):
    pass


def _int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _when(finished_ms):
    if not finished_ms:
        return ""
    days = int((time.time() - _float(finished_ms) / 1000) // 86400)
    if days <= 0:
        return "dziś"
    if days == 1:
        return "wczoraj"
    return f"{days} dni temu"


def _score(stats, won):
    parts = [_int(x, None) for x in str(stats.get("Score", "")).replace(":", "/").split("/")]
    if len(parts) != 2 or None in parts:
        return None
    mine = _int(stats.get("Final Score"), None)
    if mine not in parts:
        mine = max(parts) if won else min(parts)
    return f"{mine}:{sum(parts) - mine}"


def _player_details(fu, match_id, nickname):
    details = fu.get_faceit_match_details(match_id)
    if not details:
        return None
    for team in details.get("teams", {}).values():
        for player in team.get("players", []):
            if player.get("nickname") == nickname:
                return player
    return None


def fetch_player(nickname):
    """Blocking: the player and their last HISTORY matches (the cheap part, also used for the cache key)."""
    import faceit_utils as fu

    player_data = fu.get_faceit_player_data(nickname)
    if not player_data:
        raise ProfileError(f"Nie znaleziono gracza o nicku **{nickname}** na Faceit.")
    matches = fu.get_faceit_player_matches(player_data["player_id"], limit=HISTORY)
    if not matches:
        raise ProfileError(f"Nie udało się pobrać meczów gracza **{player_data['nickname']}**.")
    return player_data, matches


def collect_profile_data(nickname, player_data=None, matches=None):
    """Blocking: gathers everything the profile card needs from the Faceit API."""
    import faceit_utils as fu

    if player_data is None or matches is None:
        player_data, matches = fetch_player(nickname)
    nick = player_data["nickname"]
    player_id = player_data["player_id"]
    cs2 = player_data.get("games", {}).get("cs2", {})
    elo = cs2.get("faceit_elo", 0)
    region = cs2.get("region", "")
    country = str(player_data.get("country") or "").upper()

    stats_list = [m.get("stats", {}) for m in matches]

    with ThreadPoolExecutor(max_workers=5) as pool:
        details = list(pool.map(lambda s: _player_details(fu, s.get("Match Id"), nick) if s.get("Match Id") else None,
                                stats_list))
        rank_region = pool.submit(get_player_ranking, player_id, region, fu.FACEIT_API_KEY) if region else None
        rank_country = (pool.submit(get_player_ranking, player_id, region, fu.FACEIT_API_KEY, country)
                        if region and len(country) == 2 and country.isalpha() else None)
        rank_region = rank_region.result() if rank_region else None
        rank_country = rank_country.result() if rank_country else None
    # a lookup can fail under load (timeout / rate limit): retry the missing ones once, one by one
    for i, stats in enumerate(stats_list):
        if details[i] is None and stats.get("Match Id"):
            details[i] = _player_details(fu, stats["Match Id"], nick)

    elo_today = None
    daily = fu.load_daily_stats()
    if daily.get("date") == datetime.now().strftime("%Y-%m-%d"):
        start = daily.get("stats", {}).get(nick)
        if isinstance(start, int) and isinstance(elo, int):
            elo_today = elo - start

    totals = {"kills": 0, "deaths": 0, "assists": 0, "rounds": 0, "headshots": 0, "damage": 0.0,
              "multikills": {"2k": 0, "3k": 0, "4k": 0, "5k": 0}, "entry_count": 0, "entry_wins": 0}
    clutch = [0, 0]
    flash = [0, 0]
    utility = mvps = 0
    rows = []
    results = []
    for stats, extra in zip(stats_list, details):
        won = {"1": True, "0": False}.get(stats.get("Result"))
        results.append(won)
        kills, deaths, assists = _int(stats.get("Kills")), _int(stats.get("Deaths")), _int(stats.get("Assists"))
        rounds = _int(stats.get("Rounds")) or sum(_int(x) for x in str(stats.get("Score", "")).split("/")) or 1
        adr = _float(stats.get("ADR"))
        mk = {"2k": _int(stats.get("Double Kills")), "3k": _int(stats.get("Triple Kills")),
              "4k": _int(stats.get("Quadro Kills")), "5k": _int(stats.get("Penta Kills"))}
        entry = (extra or {}).get("entry", {})
        match_stats = {"kills": kills, "deaths": deaths, "assists": assists, "rounds": rounds, "adr": adr,
                       "multikills": mk, "entry_count": entry.get("count", 0), "entry_wins": entry.get("wins", 0),
                       "hs": _int(stats.get("Headshots %"))}
        match_rating = player_metrics(match_stats)[0]

        totals["kills"] += kills
        totals["deaths"] += deaths
        totals["assists"] += assists
        totals["rounds"] += rounds
        totals["headshots"] += _int(stats.get("Headshots"))
        totals["damage"] += adr * rounds
        for key in mk:
            totals["multikills"][key] += mk[key]
        totals["entry_count"] += entry.get("count", 0)
        totals["entry_wins"] += entry.get("wins", 0)
        mvps += _int(stats.get("MVPs"))
        if extra:
            clutch[0] += extra.get("clutch", {}).get("wins", 0)
            clutch[1] += extra.get("clutch", {}).get("count", 0)
            flash[0] += extra.get("flash", {}).get("successes", 0)
            flash[1] += extra.get("flash", {}).get("count", 0)
            utility += extra.get("utility_dmg", 0)

        if len(rows) < TABLE_ROWS:
            rows.append({"won": won, "map": stats.get("Map", "?").replace("de_", ""), "score": _score(stats, won),
                         "kills": kills, "deaths": deaths, "assists": assists, "adr": adr,
                         "hs": _int(stats.get("Headshots %")), "rating": match_rating,
                         "when": _when(stats.get("Match Finished At"))})

    games = len(stats_list)
    rounds_total = max(1, totals["rounds"])
    totals["adr"] = totals["damage"] / rounds_total
    totals["hs"] = round(100 * totals["headshots"] / totals["kills"]) if totals["kills"] else 0
    extra_chips = [
        ("Kille / mecz", f"{totals['kills'] / games:.1f}"),
        ("Clutche", f"{clutch[0]}/{clutch[1]}"),
        ("Flashe", f"{flash[0]}/{flash[1]}"),
        ("Utility / mecz", f"{utility / games:.0f}"),
        ("MVP / mecz", f"{mvps / games:.1f}"),
    ]
    return {
        "player": {"nickname": nick, "avatar": player_data.get("avatar"), "elo": elo,
                   "level": cs2.get("skill_level", 0), "country": country.lower(), "region": region,
                   "elo_today": elo_today, "rank_region": rank_region, "rank_country": rank_country},
        "totals": totals,
        "summary": {"games": games, "results": results},
        "matches": rows,
        "extra": extra_chips,
        "counts": {"clutch": clutch, "flash": flash, "utility": utility, "mvps": mvps},
    }


def build_profile(nickname):
    """PNG of the profile card; reused from the disk cache until a new match, ELO change or a new day."""
    player_data, matches = fetch_player(nickname)
    nick = player_data["nickname"]
    elo = player_data.get("games", {}).get("cs2", {}).get("faceit_elo")
    latest = matches[0].get("stats", {}).get("Match Id")
    key = f"profile:{player_data['player_id']}:{latest}:{elo}:{datetime.now():%Y-%m-%d}"
    png = card_cache.get(key)
    if png is None:
        png = render_profile(collect_profile_data(nick, player_data, matches))
        card_cache.put(key, png)
    return png, nick


def register_faceit_command(tree, guild, faceit_nick_autocomplete):
    @tree.command(
        name="faceit",
        description="Pokazuje statystyki gracza Faceit (ELO, LVL, ostatnie mecze)",
        guild=guild,
    )
    @app_commands.describe(nick="Nick gracza Faceit")
    @app_commands.autocomplete(nick=faceit_nick_autocomplete)
    async def faceit(interaction: discord.Interaction, nick: str):
        await interaction.response.defer()
        try:
            png, nickname = await asyncio.to_thread(build_profile, nick)
        except ProfileError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("faceit profile failed for %s", nick)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Profil", emoji="👤",
                                        url=f"https://www.faceit.com/pl/players/{quote(nickname, safe='')}"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="faceit.png"), view=view)
