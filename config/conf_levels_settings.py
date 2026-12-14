"""Persistent settings of the account level-up announcements (/level, /toplvl)."""
import json
from pathlib import Path

CONFIG_FILE = Path('txt/levels_config.json')
DEFAULT_CONFIG = {'enabled': True, 'channel_id': 1581951215103778866}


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
