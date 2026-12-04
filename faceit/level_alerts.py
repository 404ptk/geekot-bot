"""Announces FACEIT level changes of tracked players (checked together with the FACEIT LIVE refresh)."""
import asyncio
import io
import json
import logging
from pathlib import Path
from urllib.parse import quote

import discord

from config import conf_faceit_levels_settings as levels_config
from faceit.level_card import render_level_card

logger = logging.getLogger(__name__)
STATE_FILE = Path("txt/faceit_levels.json")


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=4), encoding="utf-8")
    temporary.replace(STATE_FILE)


def detect_level_changes(player_stats, state):
    """Returns (changes, new_state). A player seen for the first time is only remembered, never announced."""
    changes = []
    new_state = dict(state)
    for player in player_stats:
        level, elo = player.get("level"), player.get("elo")
        if not isinstance(level, int) or not 1 <= level <= 10 or not isinstance(elo, int) or not elo:
            continue  # missing data: keep the previous record
        key = str(player.get("tracked_nickname") or player.get("nickname")).lower()
        previous = state.get(key)
        if previous and previous.get("level") != level:
            changes.append({"nickname": player.get("nickname") or key, "avatar": player.get("avatar"),
                            "old_level": previous["level"], "new_level": level,
                            "old_elo": previous.get("elo") or elo, "new_elo": elo})
        new_state[key] = {"level": level, "elo": elo}
    return changes, new_state


def wanted(change, config):
    if not config["enabled"]:
        return False
    up = change["new_level"] > change["old_level"]
    return config["level_up"] if up else config["level_down"]


async def announce_level_changes(client, player_stats):
    """Compares levels with the saved ones and posts a card for every enabled change."""
    changes, state = detect_level_changes(player_stats, load_state())
    config = levels_config.load_config()
    # The state always moves on, so enabling the feature later does not post a backlog.
    save_state(state)
    changes = [c for c in changes if wanted(c, config)]
    if not changes:
        return
    channel = client.get_channel(config["channel_id"])
    if channel is None:
        try:
            channel = await client.fetch_channel(config["channel_id"])
        except discord.HTTPException:
            logger.warning("Level alerts: channel %s unavailable", config["channel_id"])
            return
    for change in changes:
        try:
            png = await asyncio.to_thread(render_level_card, change)
            view = discord.ui.View()
            view.add_item(discord.ui.Button(label="Profil", emoji="👤",
                                            url=f"https://www.faceit.com/pl/players/{quote(change['nickname'], safe='')}"))
            await channel.send(file=discord.File(io.BytesIO(png), filename="level.png"), view=view)
        except Exception:
            logger.exception("Level alerts: could not announce %s", change["nickname"])
