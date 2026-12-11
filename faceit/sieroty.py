import asyncio
import io
import json
import logging
import math
import re
from pathlib import Path
import os
from collections import Counter
from datetime import datetime
from urllib.parse import quote

import discord
from discord import app_commands

SIEROTY_FILE = "txt/sieroty.json"
SIEROTY_RANKING_FILE = "txt/sieroty_ranking.json"
SIEROTY_WSTYDU_IMAGE_FILE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "images", "ranking", "sciana_wstydu.png"
)


def load_sieroty():
    if os.path.exists(SIEROTY_FILE):
        try:
            with open(SIEROTY_FILE, "r", encoding="utf-8") as file:
                return json.load(file)
        except (json.JSONDecodeError, ValueError):
            return []
    return []


def save_sieroty(data):
    save_json(SIEROTY_FILE, data)


def get_sieroty_entry_key(entry):
    return f"{entry.get('match_id')}_{entry.get('nick')}_{entry.get('date')}"


def get_sieroty_lobby_link(entry, ranking_lookup=None):
    if ranking_lookup:
        ranking_entry = ranking_lookup.get(get_sieroty_entry_key(entry))
        if ranking_entry:
            lobby_link = str(ranking_entry.get("lobby_link", "")).strip()
            if lobby_link:
                return lobby_link

            match_id = str(ranking_entry.get("match_id", "")).strip()
            if match_id and match_id.lower() != "manual":
                return f"https://www.faceit.com/en/cs2/room/{match_id}/scoreboard"

    lobby_link = str(entry.get("lobby_link", "")).strip()
    if lobby_link:
        return lobby_link

    match_id = str(entry.get("match_id", "")).strip()
    if match_id and match_id.lower() != "manual":
        return f"https://www.faceit.com/en/cs2/room/{match_id}/scoreboard"

    return ""


def get_sieroty_kd_value(entry):
    kd_value = str(entry.get("kd", "")).strip()
    if kd_value and kd_value.upper() != "N/A":
        return kd_value

    kda_value = str(entry.get("kda", "")).strip()
    parts = kda_value.split("/")
    if len(parts) >= 2:
        try:
            kills = float(parts[0])
            deaths = float(parts[1])
            if deaths > 0:
                return f"{kills / deaths:.2f}"
            return f"{kills:.2f}"
        except ValueError:
            pass

    return "N/A"


def get_sieroty_numeric_value(value):
    try:
        number = float(str(value).strip().replace(",", "."))
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def load_sieroty_ranking():
    if os.path.exists(SIEROTY_RANKING_FILE):
        try:
            with open(SIEROTY_RANKING_FILE, "r", encoding="utf-8") as file:
                return json.load(file)
        except Exception:
            pass
    return []


def save_sieroty_ranking(data):
    save_json(SIEROTY_RANKING_FILE, data)

MENTIONS = discord.AllowedMentions.none()
logger = logging.getLogger(__name__)
FACEIT_RANKING_FILE = "txt/faceit_ranking.txt"
MATCH_ID_RE = re.compile(r"1-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
# Components V2: max 4000 znaków tekstu na wiadomość. Zostawiamy zapas na nagłówek/stopkę.
MAX_PAGE_TEXT = 3600
MONTHS = ("stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
          "lipca", "sierpnia", "września", "października", "listopada", "grudnia")


def save_json(filename, data):
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8")
    temporary.replace(path)


def adr_sort_key(entry):
    value = get_sieroty_numeric_value(entry.get("adr"))
    return value if value is not None else float("inf")


def load_tracked_players():
    try:
        with open(FACEIT_RANKING_FILE, "r", encoding="utf-8") as file:
            return [p["nickname"] for p in json.load(file) if p.get("nickname")]
    except Exception:
        return []


def build_entry(match_id, nick):
    """Pobiera statystyki gracza z meczu (wywoływać w wątku)."""
    import faceit_utils as fu

    details = fu.get_faceit_match_details(match_id)
    if not details:
        raise ValueError("Nie udało się pobrać statystyk meczu (zły link albo mecz jeszcze trwa).")
    stats = next((item for team in details.get("teams", {}).values()
                  for item in team.get("players", [])
                  if item.get("nickname", "").casefold() == nick.casefold()), None)
    if stats is None:
        raise ValueError(f"Gracza {nick} nie ma w tym meczu.")
    now = datetime.now()
    kills, deaths, assists = (int(stats.get(key, 0)) for key in ("kills", "deaths", "assists"))
    return {
        "nick": stats["nickname"], "date": f"{now.day} {MONTHS[now.month - 1]} {now.year}",
        "adr": f"{float(stats.get('adr', 0)):.1f}".rstrip("0").rstrip("."),
        "kda": f"{kills}/{deaths}/{assists}",
        "kd": f"{kills / deaths if deaths else kills:.2f}",
        "hs": str(stats.get("headshots", 0)), "match_id": match_id,
        "lobby_link": f"https://www.faceit.com/en/cs2/room/{match_id}/scoreboard",
    }


def fetch_latest_entry(nick):
    import faceit_utils as fu

    player = fu.get_faceit_player_data(nick)
    if not player:
        raise ValueError("Nie znaleziono gracza o podanym nicku.")
    matches = fu.get_faceit_player_matches(player["player_id"], limit=1)
    if not matches:
        raise ValueError("Ten gracz nie ma ostatnich meczów.")
    match_id = matches[0].get("match_id") or matches[0].get("stats", {}).get("Match Id")
    if not match_id:
        raise ValueError("Nie udało się pobrać ID ostatniego meczu.")
    return build_entry(match_id, player["nickname"])


def build_entry_text(rank, entry, widths, previous_positions, previous_lookup):
    key = get_sieroty_entry_key(entry)
    previous = previous_positions.get(key)
    change = "🆕" if previous is None else "⬆️" if previous > rank else "⬇️" if previous < rank else "➖"
    prefix = ("🥇", "🥈", "🥉")[rank] if rank < 3 else f"{rank + 1}."
    nick = str(entry.get("nick", "?"))
    profile = f"https://www.faceit.com/en/players/{quote(nick, safe='')}"
    adr_w, kda_w, kd_w = widths
    adr = str(entry.get("adr", "N/A"))
    kda = str(entry.get("kda", "N/A"))
    kd = get_sieroty_kd_value(entry)
    # Link do lobby nie jest wyświetlany (limit znaków), ale zostaje zapisany w sieroty.json.
    return (f"{prefix} [**{escaped(nick)}**]({profile}) ({entry.get('date', '?')}) {change}\n"
            f"`ADR: {adr:<{adr_w}} | K/D/A: {kda:<{kda_w}} | K/D: {kd:>{kd_w}}`")


def build_summary(data):
    nick, count = Counter(str(e.get("nick", "?")) for e in data).most_common(1)[0]
    lines = [f"-# 🤡 **Stały klient:** {nick} ({count}x)"]
    for label, getter, fmt in (("Najniższy ADR", lambda e: e.get("adr"), "g"),
                               ("Najniższe K/D", get_sieroty_kd_value, ".2f")):
        values = [(get_sieroty_numeric_value(getter(e)), e) for e in data]
        values = [(v, e) for v, e in values if v is not None]
        if values:
            lowest = min(v for v, _ in values)
            nicks = ", ".join(dict.fromkeys(str(e.get("nick", "?")) for v, e in values if v == lowest))
            text = f"{nicks} ({lowest:{fmt}})"
        else:
            text = "Brak danych"
        lines.append(f"-# 📉 **{label}:** {text}")
    latest = data[-1]
    lines.append(f"-# 🧱 **Ostatnia ścianka:** {latest.get('nick', '?')} - {latest.get('date', '?')}")
    return discord.utils.escape_mentions("\n".join(lines))


def build_pages(data, previous_positions, previous_lookup):
    """Zwraca listę stron (tekstów); podsumowanie zawsze na końcu ostatniej strony."""
    ranking = sorted(data, key=adr_sort_key)
    widths = (max((len(str(e.get("adr", "N/A"))) for e in ranking), default=1),
              max((len(str(e.get("kda", "N/A"))) for e in ranking), default=1),
              max((len(get_sieroty_kd_value(e)) for e in ranking), default=1))
    pages, current = [], ""
    for rank, entry in enumerate(ranking):
        text = build_entry_text(rank, entry, widths, previous_positions, previous_lookup)
        if current and len(current) + len(text) + 1 > MAX_PAGE_TEXT:
            pages.append(current)
            current = ""
        current = f"{current}\n{text}" if current else text
    summary = build_summary(data) if data else "Ścianka jest pusta. Wszyscy grają jak szefowie."
    if current and len(current) + len(summary) + 2 > MAX_PAGE_TEXT:
        pages.append(current)
        current = ""
    pages.append((current, summary))
    return ranking, pages


async def reply(interaction, text):
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True, allowed_mentions=MENTIONS)
    else:
        await interaction.response.send_message(text, ephemeral=True, allowed_mentions=MENTIONS)


async def run_fetch(interaction, func, *args):
    try:
        return await asyncio.wait_for(asyncio.to_thread(func, *args), timeout=30)
    except ValueError as exc:
        await reply(interaction, str(exc))
    except TimeoutError:
        await reply(interaction, "FACEIT nie odpowiedział na czas. Spróbuj ponownie.")
    return None


def escaped(value, limit=100):
    # Prefiks "x" sprawia, że "-" na początku nicku nie jest traktowany jak lista
    # i nie dostaje widocznego "\" (np. -Masny-, -mateuko).
    text = discord.utils.escape_mentions(str(value))
    return discord.utils.escape_markdown("x" + text)[1:][:limit]


def build_views(notice=""):
    previous = load_sieroty_ranking()
    previous_positions = {get_sieroty_entry_key(e): i for i, e in enumerate(previous)}
    previous_lookup = {get_sieroty_entry_key(e): e for e in previous}
    ranking, pages = build_pages(load_sieroty(), previous_positions, previous_lookup)
    save_sieroty_ranking(ranking)
    include_image = os.path.exists(SIEROTY_WSTYDU_IMAGE_FILE)
    views = []
    for index, page in enumerate(pages):
        children = []
        if index == 0 and include_image:
            children.append(discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://sciana_wstydu.png")))
        elif index == 0:
            children.append(discord.ui.TextDisplay("# Ściana Wstydu\nSortowane po najniższym ADR."))
        else:
            children.append(discord.ui.TextDisplay("## Ściana Wstydu — ciąg dalszy"))
        entries, summary = page if isinstance(page, tuple) else (page, None)
        if entries:
            children.append(discord.ui.TextDisplay(entries))
        if summary is not None:
            children.append(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))
            children.append(discord.ui.TextDisplay(summary))
            if notice:
                children.append(discord.ui.TextDisplay(notice))
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*children, accent_color=discord.Color.orange()))
        views.append(view)
    return views, include_image


BANNER_KEEP_RATIO = 0.56  # zostawiamy górne ~56% grafiki (napis), dół jest zbędny
_banner_cache = None


def cropped_banner():
    """Przycięta grafika w pamięci; oryginał na dysku zostaje nietknięty."""
    global _banner_cache
    if _banner_cache is None:
        from PIL import Image
        with Image.open(SIEROTY_WSTYDU_IMAGE_FILE) as image:
            width, height = image.size
            buffer = io.BytesIO()
            image.crop((0, 0, width, round(height * BANNER_KEEP_RATIO))).save(buffer, format="PNG", optimize=True)
        _banner_cache = buffer.getvalue()
    return _banner_cache


async def send_list(interaction, notice=""):
    views, include_image = build_views(notice)
    for index, view in enumerate(views):
        kwargs = {"view": view, "allowed_mentions": MENTIONS}
        if index == 0 and include_image:
            kwargs["file"] = discord.File(io.BytesIO(cropped_banner()), filename="sciana_wstydu.png")
        if index == 0 and not interaction.response.is_done():
            await interaction.response.send_message(**kwargs)
        else:
            await interaction.followup.send(**kwargs)


async def player_autocomplete(interaction, current):
    current = current.casefold()
    return [app_commands.Choice(name=p, value=p) for p in load_tracked_players()
            if current in p.casefold()][:25]


async def entry_autocomplete(interaction, current):
    current = current.casefold()
    choices = []
    for index, entry in reversed(list(enumerate(load_sieroty()))):
        name = f"{entry.get('nick', '?')} · ADR {entry.get('adr', '?')} · {entry.get('date', '?')}"[:100]
        if current in name.casefold():
            choices.append(app_commands.Choice(name=name, value=get_sieroty_entry_key(entry)[:100]))
    return choices[:25]


def register_scianka_command(tree, guild):
    @tree.command(name="scianka", description="Ściana wstydu: lista, dodawanie (nick / link do meczu) i usuwanie", guild=guild)
    @app_commands.describe(
        gracz="Dodaj gracza: sam nick = ostatni mecz, z linkiem = wskazany mecz",
        link="Link do meczu FACEIT (opcjonalnie, razem z graczem)",
        usun="Usuń wpis ze ścianki",
    )
    @app_commands.autocomplete(gracz=player_autocomplete, usun=entry_autocomplete)
    async def scianka(interaction: discord.Interaction, gracz: str = None, link: str = None, usun: str = None):
        notice = ""
        if usun:
            data = load_sieroty()
            index = next((i for i, e in enumerate(data) if get_sieroty_entry_key(e)[:100] == usun), None)
            if index is None:
                await reply(interaction, "Nie znaleziono takiego wpisu. Wybierz go z podpowiedzi.")
                return
            removed = data.pop(index)
            save_sieroty(data)
            notice = f"🗑️ Usunięto wpis gracza **{escaped(removed.get('nick', '?'))}**."
        elif link and not gracz:
            await reply(interaction, "Do linku podaj też gracza (`gracz`).")
            return
        elif gracz:
            if link:
                match = MATCH_ID_RE.search(link)
                if not match:
                    await reply(interaction, "Nie rozpoznano ID meczu w linku.")
                    return
                func, args = build_entry, (match.group(0).lower(), gracz.strip())
            else:
                func, args = fetch_latest_entry, (gracz.strip(),)
            await interaction.response.defer()
            entry = await run_fetch(interaction, func, *args)
            if not entry:
                return
            data = load_sieroty()
            if any(e.get("match_id") == entry["match_id"] and e.get("nick", "").casefold() == entry["nick"].casefold()
                   for e in data):
                await reply(interaction, "Ten mecz tego gracza już jest na ściance.")
                return
            data.append(entry)
            save_sieroty(data)
            notice = f"🤡 Dodano **{escaped(entry['nick'])}** (ADR {escaped(entry['adr'])})."
        await send_list(interaction, notice)
