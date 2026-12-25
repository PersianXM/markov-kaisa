"""Disk caching helpers."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from markov.config import OUTPUT_DIR


def read_cache(filename: str) -> Any | None:
    """Reads JSON from cache file if it exists."""
    path = OUTPUT_DIR / filename
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def cache_is_fresh(filename: str, max_age_days: float = 7.0) -> bool:
    """True when the cache file exists and was written within ``max_age_days``."""
    path = OUTPUT_DIR / filename
    if not path.exists():
        return False
    return (time.time() - path.stat().st_mtime) <= max_age_days * 86400.0


def write_cache(filename: str, data: Any, indent: int | None = 2) -> None:
    """Writes data to cache file."""
    path = OUTPUT_DIR / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
