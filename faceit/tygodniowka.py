from concurrent.futures import ThreadPoolExecutor
import asyncio
import io
import json
import logging
import os
from datetime import datetime, timedelta

import discord
from config.conf_faceit_live_settings import load_config
from config.conf_faceit_weekly_settings import load_config as load_weekly_config

logger = logging.getLogger(__name__)

FACEIT_WEEKLY_STATS_FILE = "txt/faceit_weekly_stats.json"
# If the bot runs in a different timezone than desired, adjust weekly summary
WEEKLY_SEND_OFFSET_HOURS = 2


def load_weekly_stats():
    if os.path.exists(FACEIT_WEEKLY_STATS_FILE):
        try:
            with open(FACEIT_WEEKLY_STATS_FILE, "r") as file:
                return json.load(file)
        except Exception:
            pass
    return {}


def save_weekly_stats(data):
    with open(FACEIT_WEEKLY_STATS_FILE, "w") as file:
        json.dump(data, file, indent=4)


def get_matches_in_period(player_id, start_ts, end_ts):
    """
    Fetches matches for a player and filters them by timestamp.
    start_ts and end_ts are in seconds.
    """
    import faceit_utils as fu

    page_size = 100  # Faceit API max per request
    max_pages = 5
    offset = 0
    filtered_matches = []

    for _ in range(max_pages):
        matches = fu.get_faceit_player_matches(player_id, limit=page_size, offset=offset)
        if not matches:
            break

        reached_before_period = False
        for match in matches:
            match_stats = match.get("stats", {})
            finished_at_ms = match_stats.get("Match Finished At")
            if not finished_at_ms:
                continue

            finished_at_sec = int(finished_at_ms) / 1000.0
            if start_ts <= finished_at_sec <= end_ts:
                filtered_matches.append(match)
            elif finished_at_sec < start_ts:
                reached_before_period = True
                break

        if reached_before_period or len(matches) < page_size:
            break
        offset += page_size

    return filtered_matches


def calculate_weekly_metrics(matches, player_nickname=None):
    if not matches:
        return None

    count = len(matches)
    wins = 0
    total_kills = 0
    total_rounds = 0
    total_deaths = 0
    total_adr = 0.0
    total_clutch_count = 0
    total_clutch_wins = 0
    total_entry_count = 0
    total_entry_wins = 0

    from faceit_utils import get_faceit_match_details

    def _get_match_id_from_obj(m):
        if not isinstance(m, dict):
            return None

        # direct priority checks
        for key in ("match_id", "matchId", "matchID", "Match Id", "Match ID", "match id"):
            if key in m and m.get(key):
                return str(m.get(key))

        # normalized key lookup
        for key, value in m.items():
            normalized = str(key).lower().replace("_", "").replace("-", "").replace(" ", "")
            if normalized == "matchid" and value:
                return str(value)

        if m.get("id"):
            return str(m.get("id"))
        return None

    for match in matches:
        stats = match.get("stats", {})
        total_kills += int(stats.get("Kills", 0))
        try:
            total_rounds += int(stats.get("Rounds") or sum(int(x) for x in str(stats.get("Score", "")).split("/")))
        except ValueError:
            pass
        total_deaths += int(stats.get("Deaths", 0))
        total_adr += float(stats.get("ADR", 0))
        if stats.get("Result") == "1":
            wins += 1
        # Prefer detailed per-player clutch/entry from match details (same as /faceit command)
        match_id = _get_match_id_from_obj(stats) or _get_match_id_from_obj(match) or _get_match_id_from_obj(match.get("match", {}))
        if match_id and player_nickname:
            try:
                details = get_faceit_match_details(match_id)
            except Exception:
                details = None
            if details:
                # find player in match details
                found = False
                for team_name, team_data in details.get("teams", {}).items():
                    for pl in team_data.get("players", []):
                        if pl.get("nickname") == player_nickname:
                            clutch = pl.get("clutch", {"count": 0, "wins": 0})
                            entry = pl.get("entry", {"count": 0, "wins": 0})
                            total_clutch_count += int(clutch.get("count", 0))
                            total_clutch_wins += int(clutch.get("wins", 0))
                            total_entry_count += int(entry.get("count", 0))
                            total_entry_wins += int(entry.get("wins", 0))
                            found = True
                            break
                    if found:
                        break
                if found:
                    continue

        # fallback: try to extract basic values directly from stats if details unavailable
        try:
            c1 = int(stats.get("1v1Count", 0))
        except Exception:
            c1 = 0
        try:
            c2 = int(stats.get("1v2Count", 0))
        except Exception:
            c2 = 0
        try:
            cw1 = int(stats.get("1v1Wins", 0))
        except Exception:
            cw1 = 0
        try:
            cw2 = int(stats.get("1v2Wins", 0))
        except Exception:
            cw2 = 0
        clutch_count = c1 + c2
        clutch_wins = cw1 + cw2
        total_clutch_count += clutch_count
        total_clutch_wins += clutch_wins

        try:
            entry_cnt = int(stats.get("Entry Count", stats.get("EntryCount", 0)))
        except Exception:
            entry_cnt = 0
        try:
            entry_w = int(stats.get("Entry Wins", stats.get("EntryWins", 0)))
        except Exception:
            entry_w = 0
        total_entry_count += entry_cnt
        total_entry_wins += entry_w

    losses = count - wins
    avg_kills = total_kills / count
    kpr = total_kills / total_rounds if total_rounds else avg_kills / 24
    avg_adr = total_adr / count
    kd = total_kills / total_deaths if total_deaths > 0 else float(total_kills)
    winratio = (wins / count) * 100

    clutch_wr = (total_clutch_wins / total_clutch_count * 100) if total_clutch_count > 0 else 0
    entry_wr = (total_entry_wins / total_entry_count * 100) if total_entry_count > 0 else 0

    return {
        "count": count,
        "wins": wins,
        "losses": losses,
        "total_kills": total_kills,
        "avg_kills": avg_kills,
        "kpr": kpr,
        "avg_adr": avg_adr,
        "kd": kd,
        "winratio": winratio,
        "clutch_count": total_clutch_count,
        "clutch_wins": total_clutch_wins,
        "clutch_wr": clutch_wr,
        "entry_count": total_entry_count,
        "entry_wins": total_entry_wins,
        "entry_wr": entry_wr,
    }


MONTHS_GENITIVE = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
                   "sierpnia", "września", "października", "listopada", "grudnia")


def format_day(date):
    """e.g. "16 listopada"."""
    return f"{date.day} {MONTHS_GENITIVE[date.month - 1]}"


def format_period(start, end):
    """e.g. "16–22 listopada" or "16 listopada – 4 grudnia" (no year)."""
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}–{end.day} {MONTHS_GENITIVE[end.month - 1]}"
    return f"{format_day(start)} – {format_day(end)}"


def elo_to_faceit_level(elo):
    if not isinstance(elo, int):
        return None

    if elo >= 2001:
        return 10
    if elo >= 1751:
        return 9
    if elo >= 1531:
        return 8
    if elo >= 1351:
        return 7
    if elo >= 1201:
        return 6
    if elo >= 1051:
        return 5
    if elo >= 901:
        return 4
    if elo >= 751:
        return 3
    if elo >= 501:
        return 2
    return 1


def _premade_stats(nick, matches, canonical_map):
    """Share of games played with other tracked players and the most frequent partner."""
    from faceit_utils import get_faceit_match_details

    premade_games = 0
    partners = {}
    for match in matches:
        match_id = match.get("stats", {}).get("Match Id")
        details = get_faceit_match_details(match_id) if match_id else None
        if not details:
            continue
        for team in details.get("teams", {}).values():
            names = [p.get("nickname") or "" for p in team.get("players", [])]
            if nick.lower() not in (n.lower() for n in names):
                continue
            found = [canonical_map[n.lower()] for n in names
                     if n.lower() in canonical_map and n.lower() != nick.lower()]
            if found:
                premade_games += 1
                for partner in found:
                    partners[partner] = partners.get(partner, 0) + 1
            break
    share = premade_games / len(matches) * 100 if matches else 0
    top = max(partners.items(), key=lambda item: item[1]) if partners else None
    return share, top


def collect_weekly_players(start_ts, end_ts, snapshot_elos):
    """Blocking: weekly metrics of every tracked player who played in the period."""
    import faceit_utils as fu

    nicknames = load_config()["players"]
    canonical_map = {n.lower(): n for n in nicknames}

    def fetch(nickname):
        player_data = fu.get_faceit_player_data(nickname)
        if not player_data or not player_data.get("player_id"):
            return None
        return player_data, get_matches_in_period(player_data["player_id"], start_ts, end_ts)

    # profiles and match lists of all players at once (match details are already cached on disk)
    with ThreadPoolExecutor(max_workers=8) as pool:
        fetched = list(pool.map(fetch, nicknames))

    players = []
    for nickname, result in zip(nicknames, fetched):
        if result is None:
            continue
        player_data, matches = result
        metrics = calculate_weekly_metrics(matches, player_nickname=nickname)
        if not metrics:
            continue
        cs2 = player_data.get("games", {}).get("cs2", {})
        elo = cs2.get("faceit_elo") if isinstance(cs2.get("faceit_elo"), int) else None
        start_elo = snapshot_elos.get(nickname) if isinstance(snapshot_elos.get(nickname), int) else None
        premade, partner = _premade_stats(nickname, matches, canonical_map)
        players.append({
            "nick": nickname, "avatar": player_data.get("avatar"),
            "level": elo_to_faceit_level(elo) or cs2.get("skill_level"),
            "elo": elo, "elo_diff": elo - start_elo if elo is not None and start_elo is not None else None,
            "games": metrics["count"], "wins": metrics["wins"], "losses": metrics["losses"],
            "kd": metrics["kd"], "adr": metrics["avg_adr"], "avg_kills": metrics["avg_kills"], "kpr": metrics["kpr"], "total_kills": metrics["total_kills"],
            "entry_wr": metrics["entry_wr"], "entry_count": metrics["entry_count"],
            "clutch_wr": metrics["clutch_wr"], "clutch_count": metrics["clutch_count"],
            "premade": premade, "partner": partner,
        })
    players.sort(key=lambda p: p["games"], reverse=True)
    return players


def weekly_awards(players):
    """(label, nick, value, colour, icon name) for the awards column; same rules as the old text summary."""
    from faceit.last_card import CT_COL, GREEN, ORANGE, RED, YELLOW

    if not players:
        return []

    def score(p):
        # kills per round, not per match: long matches shouldn't inflate the score (x250 ~ old x10 scale)
        return p["kd"] * 100 + p["adr"] + p["kpr"] * 250

    goat, troll = max(players, key=score), min(players, key=score)
    awards = [
        ("GOAT", goat["nick"], f"{goat['kd']:.2f} K/D", GREEN, "crown"),
        ("TROLL", troll["nick"], f"{troll['kd']:.2f} K/D", RED, "frown"),
    ]
    busiest = max(players, key=lambda p: p["games"])
    awards.append(("BEZROBOTNY", busiest["nick"], f"{busiest['games']} gier", YELLOW, "hourglass"))
    losers = [p for p in players if p["elo_diff"] is not None and p["elo_diff"] < 0]
    if losers:
        syzyf = min(losers, key=lambda p: p["elo_diff"])
        awards.append(("SYZYF", syzyf["nick"], f"{syzyf['elo_diff']} ELO", RED, "trend_down"))
    best_adr = max(players, key=lambda p: p["adr"])
    awards.append(("NAJLEPSZY ADR", best_adr["nick"], f"{best_adr['adr']:.1f}", ORANGE, "bolt"))
    killer = max(players, key=lambda p: p["avg_kills"])
    awards.append(("NAJWIĘCEJ KILLI / MECZ", killer["nick"], f"{killer['avg_kills']:.1f}", ORANGE, "crosshair"))
    entry = [p for p in players if p["entry_count"]]
    if entry:
        best = max(entry, key=lambda p: p["entry_wr"] * p["entry_count"])
        awards.append(("ENTRY FRAGGER", best["nick"], f"{best['entry_wr']:.0f}% z {best['entry_count']}", CT_COL, "entry"))
    clutch = [p for p in players if p["clutch_count"]]
    if clutch:
        best = max(clutch, key=lambda p: p["clutch_wr"] * p["clutch_count"])
        awards.append(("CLUTCHER", best["nick"], f"{best['clutch_wr']:.0f}% z {best['clutch_count']}", CT_COL, "shield"))
    return awards


def apply_award_streaks(awards, previous_streaks):
    """Adds how many periods in a row each winner has held the award.

    Returns (awards with a streak element, streaks to save for the next summary).
    """
    previous_streaks = previous_streaks or {}
    result, streaks = [], {}
    for label, nick, value, color, icon in awards:
        last = previous_streaks.get(label) or {}
        streak = last.get("streak", 0) + 1 if last.get("nick") == nick else 1
        streaks[label] = {"nick": nick, "streak": streak}
        result.append((label, nick, value, color, icon, streak))
    return result, streaks


def build_weekly_image(start_ts, end_ts, snapshot_elos, period, previous_streaks=None):
    """Blocking: collects the period's data and renders it.

    Returns (PNG bytes, award streaks to save if this summary is the official one).
    """
    from faceit.weekly_card import render_weekly

    players = collect_weekly_players(start_ts, end_ts, snapshot_elos)
    awards, streaks = apply_award_streaks(weekly_awards(players), previous_streaks)
    return render_weekly({"period": period, "players": players, "awards": awards}), streaks


async def generate_weekly_summary(client, channel_id=None, guild=None, *, previous_weeks=0):
    """
    Image for the current calendar week plus up to two preceding weeks.
    ELO comparison uses the saved snapshot.
    """
    if type(previous_weeks) is not int or not 0 <= previous_weeks <= 2:
        raise ValueError("Liczba poprzednich tygodni musi wynosić 0, 1 lub 2.")
    weekly_stats = load_weekly_stats()
    if not weekly_stats:
        return None

    snapshot_elos = weekly_stats.get("stats", {})
    end_dt = datetime.now()
    start_dt = (end_dt - timedelta(days=end_dt.weekday(), weeks=previous_weeks)).replace(
        hour=0, minute=0, second=0, microsecond=0,
    )
    period = format_period(start_dt, end_dt)
    # a preview: streaks are shown as they would be after this summary, but not saved
    png, _ = await asyncio.to_thread(build_weekly_image, start_dt.timestamp(), end_dt.timestamp(), snapshot_elos,
                                     period, weekly_stats.get("award_streaks"))
    return png


async def run_weekly_summary_if_due(client, today=None):
    import faceit_utils as fu

    now = today or datetime.now()
    # Adjust current time by configured offset so we can trigger the summary
    # at a different server-local hour (e.g. server UTC, desired local midnight)
    adjusted = now + timedelta(hours=WEEKLY_SEND_OFFSET_HOURS)
    adjusted_date_str = adjusted.strftime("%Y-%m-%d")

    weekly_stats = load_weekly_stats()
    last_run_date = weekly_stats.get("last_run_date")
    config = load_weekly_config()
    interval_days = config['interval_weeks'] * 7

    # Run when the adjusted time falls on Monday (weekday==0) and we haven't
    # already run for that adjusted date.
    if adjusted.weekday() != 0 or last_run_date == adjusted_date_str:
        return

    previous_run = last_run_date or weekly_stats.get('date')
    if previous_run:
        try:
            last_sent = datetime.strptime(previous_run, '%Y-%m-%d').date()
        except ValueError:
            last_sent = None
        if last_sent is not None and (adjusted.date() - last_sent).days < interval_days:
            return

    channel = client.get_channel(config['channel_id'])
    if not channel:
        return

    last_snapshot_date_str = weekly_stats.get("date")
    try:
        start_dt = datetime.strptime(last_snapshot_date_str, "%Y-%m-%d") if last_snapshot_date_str else (adjusted - timedelta(days=interval_days))
    except ValueError:
        start_dt = adjusted - timedelta(days=interval_days)

    start_ts = start_dt.timestamp()
    # Use adjusted (shifted) time as the period end so the period matches the
    # user's local midnight boundary.
    end_ts = adjusted.timestamp()
    snapshot_elos = weekly_stats.get("stats", {})

    period = format_period(start_dt, adjusted)
    try:
        png, award_streaks = await asyncio.to_thread(build_weekly_image, start_ts, end_ts, snapshot_elos, period,
                                                     weekly_stats.get("award_streaks"))
        await channel.send(file=discord.File(io.BytesIO(png), filename="tygodniowka.png"))
    except Exception:
        logger.exception("Weekly summary failed")
        return

    new_snapshot = {}
    for nick in load_config()['players']:
        p_data = fu.get_faceit_player_data(nick)
        if p_data:
            elo = p_data.get("games", {}).get("cs2", {}).get("faceit_elo")
            if isinstance(elo, int):
                new_snapshot[nick] = elo

    weekly_stats["stats"] = new_snapshot
    weekly_stats["award_streaks"] = award_streaks
    # Save date corresponding to the adjusted (local) date boundary
    weekly_stats["date"] = adjusted_date_str
    weekly_stats["last_run_date"] = adjusted_date_str
    save_weekly_stats(weekly_stats)
