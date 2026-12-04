"""Persistent settings of the join / leave cards (replacing MEE6)."""
import json
from pathlib import Path

CONFIG_FILE = Path('txt/welcome_config.json')
# auto_role: give a role to everyone who joins; role_id None = look the role up by DEFAULT_ROLE_NAME
DEFAULT_ROLE_NAME = 'Cipeusz'
DEFAULT_CONFIG = {'join': True, 'leave': True, 'channel_id': 551503797067710506, 'auto_role': True, 'role_id': None}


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
