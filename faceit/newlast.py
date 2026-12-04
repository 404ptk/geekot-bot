"""/newlast: test version of /last that sends the match as an image card."""
import asyncio
import io
import logging

import discord
import requests
from discord import app_commands

from config.conf_faceit_live_settings import load_config
from faceit.last import format_match_datetime
from faceit.last_card import render_card, render_card_wide

logger = logging.getLogger(__name__)


class CardError(Exception):
    pass


def _int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def collect_card_data(nickname):
    """Blocking: gathers everything the card needs from the Faceit API."""
    import faceit_utils as fu

    player_data = fu.get_faceit_player_data(nickname)
    if not player_data:
        raise CardError(f"Nie znaleziono gracza o nicku **{nickname}** na Faceit.")
    nick = player_data["nickname"]
    cs2 = player_data.get("games", {}).get("cs2", {})
    elo = cs2.get("faceit_elo", 0)

    matches = fu.get_faceit_player_matches(player_data["player_id"])
    if not matches:
        raise CardError(f"Nie udało się pobrać meczów gracza **{nick}**.")
    last_stats = matches[0].get("stats", {})
    match_id = last_stats.get("Match Id")
    details = fu.get_faceit_match_details(match_id) if match_id else None
    if not details:
        raise CardError("Nie udało się pobrać szczegółów meczu.")

    general = {}
    response = requests.get(f"https://open.faceit.com/data/v4/matches/{match_id}",
                            headers={"Authorization": f"Bearer {fu.FACEIT_API_KEY}"}, timeout=10)
    if response.status_code == 200:
        general = response.json()
    factions = {}
    for key in ("faction1", "faction2"):
        faction = general.get("teams", {}).get(key, {})
        if faction.get("faction_id"):
            factions[faction["faction_id"]] = faction

    roster = fu.get_faceit_match_roster(match_id)
    premade = {name.casefold() for name in load_config()["players"]}

    team_ids = list(details["teams"])
    my_team = next((tid for tid in team_ids
                    if any(p["nickname"] == nick for p in details["teams"][tid]["players"])), None)
    if my_team is None:
        raise CardError(f"Nie znaleziono gracza **{nick}** w statystykach meczu.")
    enemy_team = next((tid for tid in team_ids if tid != my_team), None)

    teams = []
    target = None
    for tid in (my_team, enemy_team):
        if tid is None:
            continue
        rows = []
        for p in details["teams"][tid]["players"]:
            entry = roster.get(p["nickname"], {})
            rows.append({
                "nickname": p["nickname"], "kills": p["kills"], "deaths": p["deaths"],
                "assists": p["assists"], "hs": p["headshots"], "adr": _float(p.get("adr")),
                "level": entry.get("level", 0), "country": entry.get("country", ""),
                "is_target": p["nickname"] == nick,
                "is_premade": p["nickname"].casefold() in premade,
            })
            if p["nickname"] == nick:
                target = p
        rows.sort(key=lambda row: row["adr"], reverse=True)
        teams.append({"name": factions.get(tid, {}).get("name") or "Drużyna", "players": rows})

    # score from the player's perspective
    parts = [_int(x, None) for x in str(last_stats.get("Score", "")).replace(":", "/").split("/")]
    won = {"1": True, "0": False}.get(last_stats.get("Result"))
    score, rounds = None, 0
    if len(parts) == 2 and None not in parts:
        rounds = sum(parts)
        mine = _int(last_stats.get("Final Score"), None)
        if mine not in parts:
            mine = max(parts) if won else min(parts)
        score = f"{mine}:{rounds - mine}"
    half = _int(last_stats.get("First Half Score"), None)

    date = (format_match_datetime(general.get("started_at"))
            or format_match_datetime(general.get("finished_at"))
            or format_match_datetime(last_stats.get("Match Finished At")))
    mine_rating = factions.get(my_team, {}).get("stats", {}).get("rating")
    enemy_rating = factions.get(enemy_team, {}).get("stats", {}).get("rating")
    mmr = None
    if mine_rating and enemy_rating:
        mmr = {"team": mine_rating, "enemy": enemy_rating, "player": elo}

    mk = target.get("multikills", {})
    entry = target.get("entry", {})
    clutch = target.get("clutch", {})
    flash = target.get("flash", {})
    extra = [(f"Multi-kill {n}x", str(mk.get(f"{n}k", 0))) for n in range(2, 6) if mk.get(f"{n}k", 0)]
    extra += [
        ("Entry", f"{entry.get('wins', 0)}/{entry.get('count', 0)}"),
        ("Clutche", f"{clutch.get('wins', 0)}/{clutch.get('count', 0)}"),
        ("Flashe", f"{flash.get('successes', 0)}/{flash.get('count', 0)}"),
        ("Utility DMG", str(target.get("utility_dmg", 0))),
        ("K/R", str(target.get("kr_ratio", "0"))),
        ("MVP", str(target.get("mvps", 0))),
    ]
    extra += [(label, str(target.get(key, 0))) for label, key in
              (("Zeus", "zeus_kills"), ("Noże", "knife_kills")) if target.get(key, 0)]

    card = {
        "player": {"nickname": nick, "avatar": player_data.get("avatar"), "elo": elo,
                   "level": cs2.get("skill_level", 0), "country": player_data.get("country", "")},
        "stats": {"kills": target["kills"], "deaths": target["deaths"], "adr": _float(target.get("adr")),
                  "rounds": rounds or 1, "assists": target["assists"], "multikills": mk,
                  "entry_count": entry.get("count", 0), "entry_wins": entry.get("wins", 0),
                  "utility_dmg": target.get("utility_dmg", 0), "hs": target.get("headshots", 0)},
        "match": {"map": details.get("map", "?").replace("de_", ""), "won": won, "score": score,
                  "half": f"{half}:{12 - half}" if half is not None else None,
                  "date": date.replace(" - ", " · ") if date else None, "mmr": mmr},
        "teams": teams,
        "extra": extra,
    }
    return card, match_id


def build_card(nickname, wide=True):
    card, match_id = collect_card_data(nickname)
    return (render_card_wide(card) if wide else render_card(card)), match_id


def register_newlast_command(tree, guild, faceit_nick_autocomplete):
    @tree.command(name="newlast", description="(test) Ostatni mecz gracza Faceit jako grafika", guild=guild)
    @app_commands.describe(nick="Nick gracza Faceit", uklad="Układ grafiki (domyślnie poziomy)")
    @app_commands.choices(uklad=[app_commands.Choice(name="poziomy", value="poziomy"),
                                 app_commands.Choice(name="pionowy", value="pionowy")])
    @app_commands.autocomplete(nick=faceit_nick_autocomplete)
    async def newlast(interaction: discord.Interaction, nick: str, uklad: str = "poziomy"):
        await interaction.response.defer()
        try:
            png, match_id = await asyncio.to_thread(build_card, nick, uklad != "pionowy")
        except CardError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("newlast failed for %s", nick)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Lobby", emoji="🔗",
                                        url=f"https://www.faceit.com/en/cs2/room/{match_id}/scoreboard"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="last.png"), view=view)
