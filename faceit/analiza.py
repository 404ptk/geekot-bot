"""/ciekawostki: one image card per player with the most interesting facts from their CS2 history."""
import asyncio
import io
import logging
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

import discord
import requests
from discord import app_commands

from faceit import card_cache
from faceit.maps import MapsError, fetch_player, stat_number

logger = logging.getLogger(__name__)
WARSAW = ZoneInfo("Europe/Warsaw")
API = "https://open.faceit.com/data/v4"
HISTORY = 500   # default and maximum: matches with teams / score / time
STATS = 300     # cap on matches with personal stats (the stats endpoint stops at offset 200)
MATCH_CHOICES = (50, 100, 200, 500)
FACTS = 6
EXTRA_STATS = {"deaths": "Deaths", "assists": "Assists", "mvps": "MVPs", "triples": "Triple Kills"}
DAYS = ["poniedziałki", "wtorki", "środy", "czwartki", "piątki", "soboty", "niedziele"]

GREEN, RED, ORANGE, BLUE, YELLOW, PURPLE = (70, 190, 110), (229, 72, 77), (255, 85, 0), (93, 156, 236), \
    (230, 180, 60), (170, 120, 240)


@dataclass
class Match:
    start: float
    end: float
    win: bool
    own: int | None
    opp: int | None
    mates: list
    opponents: list
    map: str | None = None
    kills: float | None = None
    adr: float | None = None
    hs: float | None = None
    half: float | None = None
    quads: float = 0
    aces: float = 0
    session_index: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def date(self):
        return datetime.fromtimestamp(self.start, WARSAW)


def _pages(player_id, path, count, params=None):
    import faceit_utils as fu

    items = []
    for offset in range(0, count, 100):
        try:
            response = requests.get(f"{API}/players/{player_id}/{path}", timeout=20,
                                    headers={"Authorization": f"Bearer {fu.FACEIT_API_KEY}"},
                                    params=dict(params or {}, limit=100, offset=offset))
        except requests.RequestException:
            break
        if response.status_code != 200:
            break
        page = response.json().get("items") or []
        items.extend(page)
        if len(page) < 100:
            break
    return items


def parse_matches(player_id, history, stats):
    """Finished 5v5 CS2 matches, oldest first, joined with personal stats where available."""
    by_id = {s.get("stats", {}).get("Match Id"): s.get("stats", {}) for s in stats}
    matches = []
    for item in history:
        try:
            if item.get("status") != "finished" or item.get("game_mode") not in (None, "", "5v5"):
                continue
            teams = item["teams"]
            side = next((k for k, t in teams.items()
                         if any(p.get("player_id") == player_id for p in t.get("players", []))), None)
            if side is None or item["results"].get("winner") not in teams:
                continue
            score = item["results"].get("score") or {}
            other = next(k for k in teams if k != side)
            values = by_id.get(item["match_id"], {})
            half = stat_number(values, "First Half Score")
            hs = stat_number(values, "Headshots %")
            matches.append(Match(
                start=float(item["started_at"]), end=float(item["finished_at"]),
                win=item["results"]["winner"] == side,
                own=int(score[side]) if str(score.get(side, "")).isdigit() else None,
                opp=int(score[other]) if str(score.get(other, "")).isdigit() else None,
                mates=[p.get("nickname") for p in teams[side].get("players", [])
                       if p.get("player_id") != player_id and p.get("nickname")],
                opponents=[p.get("nickname") for p in teams[other].get("players", []) if p.get("nickname")],
                map=str(values.get("Map") or "").replace("de_", "").capitalize() or None,
                kills=stat_number(values, "Kills"), adr=stat_number(values, "ADR"),
                hs=hs if hs is not None and hs <= 100 else None,
                half=half if half is not None and half <= 12 else None,
                quads=stat_number(values, "Quadro Kills") or 0, aces=stat_number(values, "Penta Kills") or 0,
                extra={key: stat_number(values, name) for key, name in EXTRA_STATS.items()},
            ))
        except (KeyError, TypeError, ValueError, StopIteration):
            continue
    matches.sort(key=lambda m: m.start)
    # position inside a gaming session (a break of more than 90 minutes starts a new one)
    previous = None
    for match in matches:
        new = previous is None or (match.start - previous.end) > 90 * 60
        match.session_index = 1 if new else previous.session_index + 1
        previous = match
    return matches


def wr(matches):
    return 100 * sum(m.win for m in matches) / len(matches) if matches else None


def plural_games(n):
    if n == 1:
        return "1 mecz"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} mecze"
    return f"{n} meczów"


def _map(match):
    """'Mirage · ' or nothing: matches past the stats window have no map."""
    return f"{match.map} · " if match.map else ""


def fact(key, icon, title, value, sub, color, score):
    return {"key": key, "icon": icon, "title": title, "value": value, "sub": sub, "color": color, "score": score}


def streak_facts(matches):
    best = {True: (0, None, None), False: (0, None, None)}
    run, start = 0, None
    for i, match in enumerate(matches):
        if i and match.win == matches[i - 1].win:
            run += 1
        else:
            run, start = 1, match
        if run > best[match.win][0]:
            best[match.win] = (run, start, match)
    out = []
    length, first, last = best[True]
    if length >= 5:
        out.append(fact("win_streak", "crown", "NAJDŁUŻSZA SERIA WYGRANYCH", f"{length} z rzędu",
                        f"{first.date:%d.%m.%Y} – {last.date:%d.%m.%Y}", GREEN, length / 4))
    length, first, last = best[False]
    if length >= 5:
        out.append(fact("loss_streak", "trend_down", "NAJDŁUŻSZA SERIA PORAŻEK", f"{length} z rzędu",
                        f"{first.date:%d.%m.%Y} – {last.date:%d.%m.%Y}", RED, length / 4))
    return out


def time_facts(matches):
    out = []
    buckets = {"rano": [], "popołudniu": [], "wieczorem": [], "w nocy": []}
    for m in matches:
        hour = m.date.hour
        key = "rano" if 6 <= hour < 12 else "popołudniu" if hour < 18 else "wieczorem" if 18 <= hour < 23 else "w nocy"
        buckets[key].append(m)
    rated = [(k, wr(v), len(v)) for k, v in buckets.items() if len(v) >= 15]
    if len(rated) >= 2:
        best, worst = max(rated, key=lambda r: r[1]), min(rated, key=lambda r: r[1])
        diff = best[1] - worst[1]
        if diff >= 6:
            out.append(fact("hour", "hourglass", "NAJLEPIEJ GRA", f"{best[0]} · {best[1]:.0f}%",
                            f"{worst[0]} tylko {worst[1]:.0f}% ({plural_games(worst[2])})", BLUE, diff / 6))
    days = [[] for _ in range(7)]
    for m in matches:
        days[m.date.weekday()].append(m)
    rated = [(i, wr(d), len(d)) for i, d in enumerate(days) if len(d) >= 12]
    if len(rated) >= 3:
        best = max(rated, key=lambda r: r[1])
        worst = min(rated, key=lambda r: r[1])
        if best[1] - worst[1] >= 10:
            out.append(fact("weekday", "crown", "SZCZĘŚLIWY DZIEŃ", f"{DAYS[best[0]]} · {best[1]:.0f}%",
                            f"najgorzej {DAYS[worst[0]]}: {worst[1]:.0f}%", YELLOW, (best[1] - worst[1]) / 8))
    hours = sum(max(0, m.end - m.start) for m in matches) / 3600
    if hours >= 5:
        avg = 60 * hours / len(matches)
        out.append(fact("hours", "hourglass", "CZAS NA SERWERZE", f"{hours:.0f} h",
                        f"{len(matches)} meczów · średnio {avg:.0f} min na mecz", PURPLE, 1.0 + hours / 400))
    return out


def mental_facts(matches):
    out = []
    after_loss = [m for p, m in zip(matches, matches[1:]) if not p.win and m.start - p.end < 3600]
    after_win = [m for p, m in zip(matches, matches[1:]) if p.win and m.start - p.end < 3600]
    if len(after_loss) >= 20 and len(after_win) >= 20:
        diff = wr(after_win) - wr(after_loss)
        if abs(diff) >= 6:
            title = "TILT" if diff > 0 else "ODPORNY NA TILT"
            sub = (f"po wygranej {wr(after_win):.0f}%, po porażce {wr(after_loss):.0f}%")
            out.append(fact("tilt", "frown" if diff > 0 else "shield", title,
                            f"{wr(after_loss):.0f}% po porażce", sub, RED if diff > 0 else GREEN, abs(diff) / 6))
    early = [m for m in matches if m.session_index <= 2]
    late = [m for m in matches if m.session_index >= 5]
    if len(late) >= 15 and len(early) >= 15:
        diff = wr(early) - wr(late)
        if abs(diff) >= 6:
            tired = diff > 0
            out.append(fact("session", "trend_down" if tired else "bolt",
                            "ZMĘCZENIE" if tired else "ROZKRĘCA SIĘ",
                            f"{wr(late):.0f}% od 5. meczu",
                            f"w 1–2 meczu sesji: {wr(early):.0f}% · {plural_games(len(late))} w długich sesjach",
                            RED if tired else GREEN, abs(diff) / 6))
    longest = max_session = 0
    for m in matches:
        if m.session_index > longest:
            longest, max_session = m.session_index, m
    if longest >= 6:
        out.append(fact("marathon", "hourglass", "MARATON", f"{longest} meczów z rzędu",
                        f"najdłuższa sesja: {max_session.date:%d.%m.%Y}", ORANGE, longest / 5))
    return out


def match_facts(matches):
    out = []
    comebacks = [m for m in matches if m.win and m.half is not None and m.half <= 4]
    behind = [m for m in matches if m.half is not None and m.half <= 4]
    if comebacks:
        out.append(fact("comeback", "bolt", "COMEBACKI", f"{len(comebacks)}× z 4:8 lub gorzej",
                        f"wygrane mimo przegranej połowy · {100 * len(comebacks) / len(behind):.0f}% takich meczów",
                        GREEN, 0.8 + min(len(comebacks), 15) / 15))
    ot = [m for m in matches if m.own is not None and m.opp is not None and m.own + m.opp > 24]
    if len(ot) >= 4:
        out.append(fact("overtime", "shield", "DOGRYWKI", f"{len(ot)} · {wr(ot):.0f}% wygranych",
                        f"najdłuższa: {max(ot, key=lambda m: m.own + m.opp).own}:"
                        f"{max(ot, key=lambda m: m.own + m.opp).opp}", YELLOW, 0.8 + abs(wr(ot) - 50) / 15))
    close = [m for m in matches if m.own is not None and m.opp is not None and abs(m.own - m.opp) <= 2]
    if len(close) >= 10:
        rate = wr(close)
        out.append(fact("close", "crosshair", "NA STYKU", f"{rate:.0f}% wygranych",
                        f"{plural_games(len(close))} różnicą 1–2 rund", GREEN if rate >= 50 else RED,
                        abs(rate - 50) / 7))
    stat = [m for m in matches if m.kills is not None]
    if stat:
        top = max(stat, key=lambda m: m.kills)
        out.append(fact("kills", "crosshair", "REKORD KILLI", f"{top.kills:.0f} killi",
                        f"{_map(top)}{top.own}:{top.opp} · {top.date:%d.%m.%Y}", ORANGE,
                        1.0 + max(0, top.kills - 30) / 6))
        with_adr = [m for m in stat if m.adr is not None]
        if with_adr:
            top = max(with_adr, key=lambda m: m.adr)
            out.append(fact("adr", "bolt", "REKORD ADR", f"{top.adr:.0f} ADR",
                            f"{_map(top)}{top.kills:.0f} killi · {top.date:%d.%m.%Y}", ORANGE,
                            0.9 + max(0, top.adr - 130) / 30))
        aces, quads = sum(m.aces for m in stat), sum(m.quads for m in stat)
        if aces or quads >= 5:
            out.append(fact("aces", "crown", "ACE I 4K", f"{aces:.0f} ace · {quads:.0f}× 4k",
                            f"w ostatnich {plural_games(len(stat))}", YELLOW, 1.0 + aces * 0.6 + quads / 20))
    maps = Counter(m.map for m in stat if m.map)
    if maps:
        name, games = maps.most_common(1)[0]
        rate = wr([m for m in stat if m.map == name])
        out.append(fact("map", "entry", "ULUBIONA MAPA", f"{name} · {rate:.0f}%",
                        f"{plural_games(games)} · {100 * games / len(stat):.0f}% wszystkich gier", BLUE,
                        0.6 + games / len(stat)))
    return out


def people_facts(matches):
    out = []
    mates = Counter(n for m in matches for n in m.mates)
    if mates:
        nick, games = mates.most_common(1)[0]
        if games >= 10:
            rate = wr([m for m in matches if nick in m.mates])
            out.append(fact("mate", "shield", "NAJCZĘSTSZY KOMPAN", nick,
                            f"{plural_games(games)} razem · {rate:.0f}% wygranych", BLUE, 0.9 + min(games, 150) / 150))
    opponents = Counter(n for m in matches for n in m.opponents)
    if opponents:
        nick, games = opponents.most_common(1)[0]
        if games >= 3:
            won = sum(m.win for m in matches if nick in m.opponents)
            out.append(fact("nemesis", "frown", "STAŁY RYWAL", nick,
                            f"{plural_games(games)} przeciwko · bilans {won}:{games - won}",
                            RED if won < games - won else GREEN, 0.7 + games / 4))
    return out


def extra_facts(matches):
    """More variety: margins, throws, form, maps by winrate, support, MVPs and odd hours."""
    out = []
    scored = [m for m in matches if m.own is not None and m.opp is not None]
    wins = [m for m in scored if m.win]
    losses = [m for m in scored if not m.win]
    if wins:
        top = max(wins, key=lambda m: m.own - m.opp)
        if top.own - top.opp >= 9:
            out.append(fact("stomp", "crown", "DEMOLKA", f"{top.own}:{top.opp}",
                            f"{_map(top)}{top.date:%d.%m.%Y}", GREEN, 0.7 + (top.own - top.opp) / 13))
    if losses:
        top = max(losses, key=lambda m: m.opp - m.own)
        if top.opp - top.own >= 9:
            out.append(fact("beaten", "frown", "NAJWIĘKSZE LANIE", f"{top.own}:{top.opp}",
                            f"{_map(top)}{top.date:%d.%m.%Y}", RED, 0.7 + (top.opp - top.own) / 13))

    ahead = [m for m in matches if m.half is not None and m.half >= 8]
    thrown = [m for m in ahead if not m.win]
    if len(ahead) >= 10 and thrown:
        rate = 100 * len(thrown) / len(ahead)
        out.append(fact("throw", "trend_down", "ODDANE PROWADZENIE", f"{len(thrown)}× mimo 8:4+",
                        f"{rate:.0f}% meczów z dobrą pierwszą połową", RED if rate >= 15 else YELLOW,
                        0.6 + rate / 12))

    if len(matches) >= 60:
        recent, before = matches[-30:], matches[:-30]
        diff = wr(recent) - wr(before)
        if abs(diff) >= 8:
            up = diff > 0
            out.append(fact("form", "bolt" if up else "trend_down", "FORMA W GÓRĘ" if up else "FORMA W DÓŁ",
                            f"{wr(recent):.0f}% w ostatnich 30",
                            f"wcześniej {wr(before):.0f}% ({plural_games(len(before))})",
                            GREEN if up else RED, abs(diff) / 7))

    by_map = {}
    for m in matches:
        if m.map:
            by_map.setdefault(m.map, []).append(m)
    rated = [(name, wr(ms), len(ms)) for name, ms in by_map.items() if len(ms) >= 10]
    if len(rated) >= 2:
        best, worst = max(rated, key=lambda r: r[1]), min(rated, key=lambda r: r[1])
        if best[1] - worst[1] >= 12:
            out.append(fact("best_map", "entry", "NAJLEPSZA MAPA", f"{best[0]} · {best[1]:.0f}%",
                            plural_games(best[2]), GREEN, (best[1] - 50) / 8))
            out.append(fact("worst_map", "frown", "ZMORA", f"{worst[0]} · {worst[1]:.0f}%",
                            f"{plural_games(worst[2])} · lepiej banować", RED, (50 - worst[1]) / 8))

    def total(key):
        values = [m.extra.get(key) for m in matches if m.extra.get(key) is not None]
        return sum(values), len(values)

    assists, n = total("assists")
    if n >= 20:
        per = assists / n
        top = max((m for m in matches if m.extra.get("assists") is not None), key=lambda m: m.extra["assists"])
        if per >= 5 or top.extra["assists"] >= 12:
            out.append(fact("support", "shield", "SUPPORT", f"{per:.1f} asysty na mecz",
                            f"rekord: {top.extra['assists']:.0f} asyst · {top.date:%d.%m.%Y}", BLUE,
                            0.6 + per / 5 + top.extra["assists"] / 25))
    mvps, n = total("mvps")
    if n >= 20 and mvps:
        per = mvps / n
        out.append(fact("mvp", "crown", "MVP RUND", f"{mvps:.0f} gwiazdek", f"średnio {per:.1f} na mecz", YELLOW,
                        0.5 + per / 3))

    stat = [m for m in matches if m.kills is not None and m.hs is not None and m.kills >= 15]
    if len(stat) >= 20:
        avg = sum(m.hs for m in stat) / len(stat)
        top = max(stat, key=lambda m: m.hs)
        out.append(fact("hs", "crosshair", "HEADSHOTY", f"{avg:.0f}% średnio",
                        f"rekord {top.hs:.0f}% przy {top.kills:.0f} killach · {top.date:%d.%m.%Y}",
                        ORANGE, 0.6 + abs(avg - 48) / 10 + (top.hs - 70) / 30))
    low = [m for m in matches if m.kills is not None and m.own is not None and m.opp is not None]
    if low:
        worst = min(low, key=lambda m: m.kills)
        if worst.kills <= 6:
            out.append(fact("ghost", "frown", "MECZ DUCH", f"{worst.kills:.0f} killi",
                            f"{_map(worst)}{worst.own}:{worst.opp} · {worst.date:%d.%m.%Y}", PURPLE,
                            0.6 + (6 - worst.kills) / 4))

    night = [m for m in matches if m.date.hour < 5]
    if len(night) >= 10:
        out.append(fact("night", "hourglass", "NOCNY MARK", f"{plural_games(len(night))} po północy",
                        f"{wr(night):.0f}% wygranych · ogólnie {wr(matches):.0f}%", PURPLE,
                        0.6 + min(len(night), 60) / 60 + abs(wr(night) - wr(matches)) / 15))
    weekend = [m for m in matches if m.date.weekday() >= 5]
    weekday = [m for m in matches if m.date.weekday() < 5]
    if len(weekend) >= 15 and len(weekday) >= 15 and abs(wr(weekend) - wr(weekday)) >= 7:
        better = wr(weekend) > wr(weekday)
        out.append(fact("weekend", "crown" if better else "frown", "WEEKENDOWY GRACZ" if better else "WEEKEND NIE SŁUŻY",
                        f"{wr(weekend):.0f}% w weekend", f"w tygodniu {wr(weekday):.0f}%", GREEN if better else RED,
                        abs(wr(weekend) - wr(weekday)) / 7))
    per_day = Counter(m.date.date() for m in matches)
    day, count = per_day.most_common(1)[0]
    if count >= 8:
        day_matches = [m for m in matches if m.date.date() == day]
        won = sum(m.win for m in day_matches)
        out.append(fact("grind", "hourglass", "NAJDŁUŻSZY DZIEŃ", plural_games(count),
                        f"{day:%d.%m.%Y} · bilans {won}:{count - won}", ORANGE, 0.6 + count / 10))

    mates = Counter(n for m in matches for n in m.mates)
    duo = [(nick, wr([m for m in matches if nick in m.mates]), games) for nick, games in mates.items() if games >= 8]
    if len(duo) >= 2:
        best, worst = max(duo, key=lambda r: r[1]), min(duo, key=lambda r: r[1])
        if best[1] >= 58:
            out.append(fact("lucky_mate", "crown", "SZCZĘŚLIWY KOMPAN", best[0],
                            f"{best[1]:.0f}% wygranych · {plural_games(best[2])} razem", GREEN, (best[1] - 50) / 7))
        if worst[1] <= 42:
            out.append(fact("unlucky_mate", "frown", "PECHOWY KOMPAN", worst[0],
                            f"tylko {worst[1]:.0f}% wygranych · {plural_games(worst[2])} razem", RED,
                            (50 - worst[1]) / 7))
    return out


def niche_facts(matches):
    """Odd, niche facts: carries that still lost, passengers, K=D games, breaks, holidays and so on."""
    out = []
    stat = [m for m in matches if m.kills is not None and m.extra.get("deaths") is not None]

    carried = [m for m in stat if not m.win and m.kills >= 25]
    if len(carried) >= 2:
        top = max(carried, key=lambda m: m.kills)
        out.append(fact("lone_wolf", "frown", "SAMOTNY WILK", f"{len(carried)}× 25+ killi i porażka",
                        f"rekord: {top.kills:.0f} killi · {top.own}:{top.opp} · {top.date:%d.%m.%Y}", RED,
                        0.6 + len(carried) / 6))
    passenger = [m for m in stat if m.win and m.kills <= 8]
    if len(passenger) >= 3:
        low = min(passenger, key=lambda m: m.kills)
        out.append(fact("passenger", "shield", "PASAŻER", f"{len(passenger)}× wygrana z ≤8 killami",
                        f"najmniej: {low.kills:.0f} killi · {_map(low)}{low.date:%d.%m.%Y}", PURPLE,
                        0.6 + len(passenger) / 8))
    if stat:
        top = max(stat, key=lambda m: m.extra["deaths"])
        if top.extra["deaths"] >= 25:
            out.append(fact("fodder", "frown", "MIĘSO ARMATNIE", f"{top.extra['deaths']:.0f} śmierci",
                            f"{_map(top)}{top.own}:{top.opp} · {top.date:%d.%m.%Y}", RED,
                            0.5 + (top.extra["deaths"] - 20) / 8))
    zen = [m for m in stat if m.kills == m.extra["deaths"] and m.kills >= 10]
    if len(zen) >= 5:
        out.append(fact("zen", "shield", "RÓWNOWAGA", f"{len(zen)}× tyle killi co śmierci",
                        f"{100 * len(zen) / len(stat):.0f}% meczów idealnie na zero", BLUE, 0.5 + len(zen) / 15))
    triples = [m.extra.get("triples") for m in stat if m.extra.get("triples") is not None]
    if len(triples) >= 20 and sum(triples) >= 10:
        out.append(fact("triples", "crosshair", "TRIPLE KILLE", f"{sum(triples):.0f}× 3k",
                        f"średnio {sum(triples) / len(triples):.1f} na mecz · rekord {max(triples):.0f} w jednym", ORANGE,
                        0.5 + sum(triples) / len(triples)))
    no_hs = [m for m in stat if m.hs is not None and m.hs == 0 and m.kills >= 10]
    if no_hs:
        top = max(no_hs, key=lambda m: m.kills)
        out.append(fact("no_hs", "crosshair", "ZERO GŁÓW", f"{top.kills:.0f} killi bez headshota",
                        f"{_map(top)}{top.date:%d.%m.%Y}", PURPLE, 1.2))

    scored = [m for m in matches if m.own is not None and m.opp is not None]
    bagels = [m for m in scored if m.win and m.opp <= 2]
    if len(bagels) >= 2:
        out.append(fact("bagel", "crown", "BEZ LITOŚCI", f"{len(bagels)}× 13:2 lub lepiej",
                        f"ostatnio {bagels[-1].own}:{bagels[-1].opp} · {bagels[-1].date:%d.%m.%Y}", GREEN,
                        0.6 + len(bagels) / 5))

    durations = [(m.end - m.start, m) for m in matches if 600 < m.end - m.start < 3 * 3600]
    if len(durations) >= 20:
        longest = max(durations, key=lambda d: d[0])
        if longest[0] >= 60 * 60:
            m = longest[1]
            out.append(fact("long_game", "hourglass", "NAJDŁUŻSZY MECZ", f"{longest[0] / 60:.0f} min",
                            f"{_map(m)}{m.own}:{m.opp} · {m.date:%d.%m.%Y}", PURPLE,
                            0.5 + (longest[0] / 60 - 55) / 20))

    gaps = [(b.start - a.end, a, b) for a, b in zip(matches, matches[1:])]
    if gaps:
        gap, before, after = max(gaps, key=lambda g: g[0])
        days = gap / 86400
        if days >= 14:
            out.append(fact("break", "hourglass", "NAJDŁUŻSZA PRZERWA", f"{days:.0f} dni",
                            f"{before.date:%d.%m.%Y} – {after.date:%d.%m.%Y} · powrót: "
                            f"{'wygrana' if after.win else 'porażka'}", BLUE, 0.5 + days / 60))
    played_days = sorted({m.date.date() for m in matches})
    best_run = run = 1
    run_end = played_days[0] if played_days else None
    for previous, day in zip(played_days, played_days[1:]):
        run = run + 1 if (day - previous).days == 1 else 1
        if run > best_run:
            best_run, run_end = run, day
    if best_run >= 5:
        out.append(fact("daily", "bolt", "DZIEŃ W DZIEŃ", f"{best_run} dni z rzędu",
                        f"seria do {run_end:%d.%m.%Y}", ORANGE, 0.5 + best_run / 8))

    first = [m for m in matches if m.session_index == 1]
    if len(first) >= 20 and abs(wr(first) - wr(matches)) >= 7:
        good = wr(first) > wr(matches)
        out.append(fact("warmup", "bolt" if good else "frown", "OD RAZU GOTOWY" if good else "POTRZEBUJE ROZGRZEWKI",
                        f"{wr(first):.0f}% w 1. meczu", f"ogólnie {wr(matches):.0f}%", GREEN if good else RED,
                        abs(wr(first) - wr(matches)) / 7))

    best_map_run, run, run_map, run_last = 1, 1, None, None
    for previous, m in zip(matches, matches[1:]):
        run = run + 1 if m.map and m.map == previous.map else 1
        if run > best_map_run:
            best_map_run, run_map, run_last = run, m.map, m
    if best_map_run >= 4:
        out.append(fact("map_loop", "entry", "DZIEŃ ŚWISTAKA", f"{best_map_run}× {run_map} z rzędu",
                        f"do {run_last.date:%d.%m.%Y}", YELLOW, 0.5 + best_map_run / 5))

    mates = {n for m in matches for n in m.mates}
    if len(mates) >= 30:
        once = sum(1 for n, c in Counter(n for m in matches for n in m.mates).items() if c == 1)
        out.append(fact("strangers", "shield", "NOWE TWARZE", f"{len(mates)} różnych kompanów",
                        f"{once} tylko na jeden mecz", BLUE, 0.4 + len(mates) / 400))

    holidays = {(12, 24): "Wigilię", (12, 25): "święta", (12, 26): "święta", (12, 31): "sylwestra",
                (1, 1): "Nowy Rok", (2, 14): "walentynki"}
    special = [m for m in matches if (m.date.month, m.date.day) in holidays]
    if special:
        names = sorted({holidays[(m.date.month, m.date.day)] for m in special})
        out.append(fact("holiday", "crown", "GRA W ŚWIĘTA", plural_games(len(special)),
                        "m.in. " + ", ".join(names[:2]), YELLOW, 0.8 + len(special) / 6))
    friday13 = [m for m in matches if m.date.day == 13 and m.date.weekday() == 4]
    if friday13:
        won = sum(m.win for m in friday13)
        out.append(fact("friday13", "frown", "PIĄTEK 13.", plural_games(len(friday13)),
                        f"bilans {won}:{len(friday13) - won}", PURPLE, 1.0))
    return out


def pick_facts(facts, seed, count=FACTS):
    """The most interesting facts, shuffled so the card changes from day to day,
    with at most 2 facts from one group so one kind (e.g. records) does not fill the card."""
    rng = random.Random(seed)
    ranked = sorted(facts, key=lambda f: min(f["score"], 2.0) * rng.uniform(0.4, 1.6), reverse=True)
    picked, per_group = [], Counter()
    for item in ranked:
        group = FACT_GROUPS.get(item["key"], item["key"])
        if per_group[group] >= 2:
            continue
        picked.append(item)
        per_group[group] += 1
        if len(picked) == count:
            return picked
    rest = [item for item in ranked if item not in picked]
    return picked + rest[:count - len(picked)]


FACT_GROUPS = {
    "kills": "record", "adr": "record", "aces": "record", "hs": "record", "ghost": "record", "stomp": "record",
    "beaten": "record",
    "hour": "time", "weekday": "time", "hours": "time", "night": "time", "weekend": "time", "grind": "time",
    "marathon": "time",
    "mate": "people", "nemesis": "people", "lucky_mate": "people", "unlucky_mate": "people",
    "map": "maps", "best_map": "maps", "worst_map": "maps",
    "tilt": "mental", "session": "mental", "form": "mental", "win_streak": "mental", "loss_streak": "mental",
    "comeback": "rounds", "overtime": "rounds", "close": "rounds", "throw": "rounds",
    "support": "skill", "mvp": "skill", "triples": "skill", "zen": "skill",
    "lone_wolf": "carry", "passenger": "carry", "fodder": "carry", "no_hs": "carry",
    "bagel": "rounds", "long_game": "rounds",
    "break": "calendar", "daily": "calendar", "holiday": "calendar", "friday13": "calendar", "warmup": "mental",
    "map_loop": "maps", "strangers": "people",
}


def collect_facts(matches):
    return streak_facts(matches) + time_facts(matches) + mental_facts(matches) + match_facts(matches) + \
        people_facts(matches) + extra_facts(matches) + niche_facts(matches)


def collect_analysis_data(nickname, player=None, seed=None, count=HISTORY):
    player = player or fetch_player(nickname)
    pid = player["player_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        history = pool.submit(_pages, pid, "history", count, {"game": "cs2"})
        stats = pool.submit(_pages, pid, "games/cs2/stats", min(count, STATS))
        history, stats = history.result()[:count], stats.result()[:count]
    matches = parse_matches(pid, history, stats)
    if len(matches) < 20:
        raise MapsError("Za mało rozegranych meczów CS2, żeby znaleźć coś ciekawego (min. 20).")
    facts = pick_facts(collect_facts(matches), seed if seed is not None else f"{pid}:{datetime.now():%Y-%m-%d}")
    cs2 = player.get("games", {}).get("cs2", {})
    return {
        "player": {"nickname": player["nickname"], "avatar": player.get("avatar"),
                   "elo": cs2.get("faceit_elo", 0), "level": cs2.get("skill_level", 0),
                   "country": str(player.get("country") or "").lower()},
        "facts": facts,
        "games": len(matches), "winrate": wr(matches),
        "since": matches[0].date,
    }


def build_analysis(nickname, count=HISTORY):
    """PNG of the facts card: the facts are computed once per player per day (new matches do not change them),
    only the profile panel (ELO, level, avatar) follows the player's current state."""
    import pickle

    from faceit.analiza_card import render_analysis

    player = fetch_player(nickname)
    day = f"{datetime.now():%Y-%m-%d}"
    cs2 = player.get("games", {}).get("cs2", {})
    png_key = f"analiza:{player['player_id']}:{day}:{count}:{cs2.get('faceit_elo')}:{cs2.get('skill_level')}"
    png = card_cache.get(png_key)
    if png is not None:
        return png, player["nickname"]

    data_key = f"analiza-data:{player['player_id']}:{day}:{count}"
    raw = card_cache.get(data_key)
    if raw is not None:
        data = pickle.loads(raw)  # written only by this function, to our own cache directory
    else:
        data = collect_analysis_data(nickname, player, count=count)
        card_cache.put(data_key, pickle.dumps(data))
    data["player"].update({"elo": cs2.get("faceit_elo", 0), "level": cs2.get("skill_level", 0),
                           "avatar": player.get("avatar")})
    png = render_analysis(data)
    card_cache.put(png_key, png)
    return png, player["nickname"]


def register_analysis_command(tree, guild, faceit_nick_autocomplete):
    @tree.command(name="ciekawostki", description="Ciekawostki z historii CS2 gracza Faceit", guild=guild)
    @app_commands.describe(nick="Nick gracza Faceit", mecze="Z ilu ostatnich meczów liczyć ciekawostki (domyślnie 500)")
    @app_commands.choices(mecze=[app_commands.Choice(name=f"{n} meczów", value=n) for n in MATCH_CHOICES])
    @app_commands.autocomplete(nick=faceit_nick_autocomplete)
    async def ciekawostki(interaction: discord.Interaction, nick: str, mecze: Optional[app_commands.Choice[int]] = None):
        await interaction.response.defer()
        try:
            png, nickname = await asyncio.to_thread(build_analysis, nick, mecze.value if mecze else HISTORY)
        except MapsError as error:
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description=str(error), color=discord.Color.red()))
            return
        except Exception:
            logger.exception("analysis card failed for %s", nick)
            await interaction.followup.send(embed=discord.Embed(
                title="❌ Błąd", description="Nie udało się wygenerować grafiki.", color=discord.Color.red()))
            return
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Profil", emoji="👤",
                                        url=f"https://www.faceit.com/pl/players/{quote(nickname, safe='')}"))
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="ciekawostki.png"), view=view)
