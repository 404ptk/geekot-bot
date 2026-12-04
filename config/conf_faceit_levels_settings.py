"""Persistent settings of the FACEIT level-change announcements."""
import json
from pathlib import Path

CONFIG_FILE = Path('txt/faceit_levels_config.json')
DEFAULT_CONFIG = {'enabled': True, 'level_up': True, 'level_down': True, 'channel_id': 1301248598108798996}


def load_config():
    if not CONFIG_FILE.exists():
        return dict(DEFAULT_CONFIG)
    with CONFIG_FILE.open(encoding='utf-8') as file:
        return {**DEFAULT_CONFIG, **json.load(file)}


def update_config(**changes):
    config = load_config()
    config.update(changes)
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_FILE.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as file:
        json.dump(config, file, ensure_ascii=False, indent=4)
    temporary.replace(CONFIG_FILE)
