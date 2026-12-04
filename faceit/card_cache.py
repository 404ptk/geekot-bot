"""Disk cache for rendered Faceit cards, so the same image is not built twice.

A key describes everything that changes the picture (player, latest match, ELO, day),
so a cached file is only reused while it is still correct. Old files are pruned on write.
"""
import hashlib
import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "cards"
MAX_AGE_SECONDS = 2 * 24 * 60 * 60
# Bump after changing how the cards look, so images rendered by the old code are not served again.
VERSION = 17


def _path(key):
    return CACHE_DIR / f"{hashlib.sha1(f'v{VERSION}:{key}'.encode()).hexdigest()}.png"


def get(key):
    path = _path(key)
    try:
        return path.read_bytes()
    except OSError:
        return None


def put(key, data):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        temporary = _path(key).with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(_path(key))
        cutoff = time.time() - MAX_AGE_SECONDS
        for old in CACHE_DIR.glob("*.png"):
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not write card cache", exc_info=True)
