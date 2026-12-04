"""Persistent settings of /cytat (card style)."""
import json
from pathlib import Path

CONFIG_FILE = Path('txt/quotes_config.json')
STYLES = {'klasyk': 'Klasyk', 'plakat': 'Plakat'}
DEFAULT_CONFIG = {'style': 'klasyk'}


def load_config():
    if not CONFIG_FILE.exists():
        return dict(DEFAULT_CONFIG)
    with CONFIG_FILE.open(encoding='utf-8') as file:
        config = {**DEFAULT_CONFIG, **json.load(file)}
    if config['style'] not in STYLES:
        config['style'] = DEFAULT_CONFIG['style']
    return config


def update_config(**changes):
    config = load_config()
    config.update(changes)
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_FILE.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as file:
        json.dump(config, file, ensure_ascii=False, indent=4)
    temporary.replace(CONFIG_FILE)
