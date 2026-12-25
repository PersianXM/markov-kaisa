"""Riot Data Dragon API client and metadata manager."""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any

from markov.config import DDRAGON_TIMEOUT, LOL_TIMEOUT, UA
from markov.data.cache import cache_is_fresh, read_cache, write_cache

_ITEMS_CACHE: dict[int, str] | None = None
_ITEM_DETAILS_CACHE: dict[str, dict] | None = None
_CHAMPIONS_CACHE: dict[int, str] | None = None


def http_bytes(url: str, timeout: int = LOL_TIMEOUT, referer: str | None = None) -> bytes:
    """Fetches raw bytes from a URL with retry logic."""
    if "ddragon.leagueoflegends.com" in url:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json,text/html,*/*",
        }
    else:
        headers = dict(UA)
        headers["Referer"] = referer or "https://lolalytics.com/"
    req = urllib.request.Request(url, headers=headers)
    last_err = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last_err = exc
            time.sleep(0.5)
    raise last_err or RuntimeError(f"Failed to fetch {url}")


def http_json(url: str, timeout: int = LOL_TIMEOUT, referer: str | None = None) -> Any:
    """Fetches and parses JSON from a URL."""
    return json.loads(http_bytes(url, timeout=timeout, referer=referer).decode("utf-8", "ignore"))


def http_text(url: str, timeout: int = LOL_TIMEOUT, referer: str | None = None) -> str:
    """Fetches text from a URL."""
    return http_bytes(url, timeout=timeout, referer=referer).decode("utf-8", "ignore")


def ddragon_patch() -> str:
    """Returns the current live patch version from Data Dragon."""
    versions = http_json(
        "https://ddragon.leagueoflegends.com/api/versions.json",
        timeout=DDRAGON_TIMEOUT,
    )
    return ".".join(str(versions[0]).split(".")[:2])


def load_patches() -> list[str]:
    """Every League patch, newest first, across seasons (16.1 follows 15.24).

    The last patch number of a season differs from year to year, so it is read from
    Riot's version list. Returns [] when neither the list nor a cached copy is available.
    """
    name = "cache_patches.json"
    cached = read_cache(name)
    if cached and cache_is_fresh(name, 1.0):
        return cached
    try:
        versions = http_json(
            "https://ddragon.leagueoflegends.com/api/versions.json", timeout=DDRAGON_TIMEOUT
        )
        patches = list(dict.fromkeys(".".join(str(v).split(".")[:2]) for v in versions))
        patches = [p for p in patches if p.replace(".", "", 1).isdigit()]
        write_cache(name, patches)
        return patches
    except Exception:
        return cached or []


def load_item_details(refresh: bool = False) -> dict[str, dict]:
    """Loads detailed DDragon item database with stats, gold, and component trees.

    ``refresh`` skips the week-long cache, for when a new patch may have removed items.
    """
    global _ITEM_DETAILS_CACHE
    if _ITEM_DETAILS_CACHE is not None and not refresh:
        return _ITEM_DETAILS_CACHE

    # New items ship with patches, so a cache older than a week is refetched; the
    # stale copy is only a fallback when Data Dragon cannot be reached.
    cached = read_cache("cache_item_details.json")
    if (
        cached
        and isinstance(cached, dict)
        and not refresh
        and cache_is_fresh("cache_item_details.json")
    ):
        _ITEM_DETAILS_CACHE = cached
        return _ITEM_DETAILS_CACHE

    try:
        versions = http_json(
            "https://ddragon.leagueoflegends.com/api/versions.json",
            timeout=10,
        )
        for ver in versions[:3]:
            try:
                data = http_json(
                    f"https://ddragon.leagueoflegends.com/cdn/{ver}/data/en_US/item.json",
                    timeout=20,
                )["data"]
                details = {}
                for k, v in data.items():
                    details[str(k)] = {
                        "name": v.get("name", str(k)),
                        "gold": v.get("gold", {}),
                        "stats": v.get("stats", {}),
                        "from": v.get("from", []),
                        "into": v.get("into", []),
                        "tags": v.get("tags", []),
                    }
                _ITEM_DETAILS_CACHE = details
                write_cache("cache_item_details.json", details)
                return _ITEM_DETAILS_CACHE
            except Exception:
                continue
    except Exception:
        pass
    if cached and isinstance(cached, dict):
        _ITEM_DETAILS_CACHE = cached
        return _ITEM_DETAILS_CACHE
    return {}


def load_items() -> dict[int, str]:
    """Loads DDragon item ID-to-name mapping with disk cache."""
    global _ITEMS_CACHE
    if _ITEMS_CACHE is not None:
        return _ITEMS_CACHE

    cached = read_cache("cache_items.json")
    if cached and isinstance(cached, dict) and cache_is_fresh("cache_items.json"):
        _ITEMS_CACHE = {int(k): str(v) for k, v in cached.items()}
        return _ITEMS_CACHE

    details = load_item_details()
    if details:
        _ITEMS_CACHE = {int(k): v["name"] for k, v in details.items() if k.isdigit()}
        write_cache("cache_items.json", _ITEMS_CACHE)
        return _ITEMS_CACHE

    if cached and isinstance(cached, dict):
        _ITEMS_CACHE = {int(k): str(v) for k, v in cached.items()}
        return _ITEMS_CACHE
    return {}


def load_champions() -> dict[int, str]:
    """Loads DDragon champion ID-to-name mapping with disk cache."""
    global _CHAMPIONS_CACHE
    if _CHAMPIONS_CACHE is not None:
        return _CHAMPIONS_CACHE

    cached = read_cache("cache_champions.json")
    if cached and isinstance(cached, dict) and cache_is_fresh("cache_champions.json"):
        _CHAMPIONS_CACHE = {int(k): str(v) for k, v in cached.items()}
        return _CHAMPIONS_CACHE

    try:
        versions = http_json(
            "https://ddragon.leagueoflegends.com/api/versions.json",
            timeout=10,
        )
        for ver in versions[:3]:
            try:
                data = http_json(
                    f"https://ddragon.leagueoflegends.com/cdn/{ver}/data/en_US/champion.json",
                    timeout=20,
                )["data"]
                _CHAMPIONS_CACHE = {int(v["key"]): v["name"] for v in data.values()}
                write_cache("cache_champions.json", _CHAMPIONS_CACHE)
                return _CHAMPIONS_CACHE
            except Exception:
                continue
    except Exception:
        pass
    if cached and isinstance(cached, dict):
        _CHAMPIONS_CACHE = {int(k): str(v) for k, v in cached.items()}
        return _CHAMPIONS_CACHE
    return {145: "Kai'Sa", 18: "Tristana"}


def load_champion_classes() -> dict[int, list[str]]:
    """Loads Riot's class tags (Mage, Tank, Marksman, ...) per champion ID, cached for a week.

    Returns an empty dict when neither Data Dragon nor a cached copy is available.
    """
    name = "cache_champion_classes.json"
    cached = read_cache(name)
    if not (cached and cache_is_fresh(name)):
        try:
            version = http_json(
                "https://ddragon.leagueoflegends.com/api/versions.json", timeout=DDRAGON_TIMEOUT
            )[0]
            data = http_json(
                f"https://ddragon.leagueoflegends.com/cdn/{version}/data/en_US/champion.json",
                timeout=20,
            )["data"]
            cached = {str(row["key"]): row.get("tags") or [] for row in data.values()}
            write_cache(name, cached)
        except Exception:
            pass
    return {int(k): list(v) for k, v in (cached or {}).items()}


def item_name(items: dict[int, str], item_id: str | int) -> str:
    """Resolves an item ID to its display name."""
    try:
        return items.get(int(item_id), str(item_id))
    except ValueError:
        return str(item_id)


def path_name(items: dict[int, str], path: str) -> str:
    """Converts an underscore-separated item path to display names."""
    return " -> ".join(item_name(items, p) for p in path.split("_"))


# Several boots do not have "boots" in their name (Plated Steelcaps, Swiftmarch, ...).
BOOT_IDS = frozenset(
    {
        "1001", "2422", "3005", "3006", "3008", "3009", "3010", "3013", "3020", "3047",
        "3111", "3117", "3158", "3168", "3170", "3171", "3172", "3173", "3174", "3175", "3176",
    }
)


def is_boots(items: dict[int, str], item_id: str | int) -> bool:
    """Checks whether an item ID corresponds to boots."""
    if str(item_id) in BOOT_IDS:
        return True
    name = item_name(items, item_id).lower()
    return any(key in name for key in ("boot", "greaves", "treads", "gluttonous", "shoes"))
