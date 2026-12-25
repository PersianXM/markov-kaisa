"""Configuration and League environment resolution."""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
OUTPUT_DIR = ROOT / "output"
HISTORY_DIR = ROOT / "history"
HISTORY_PATH = HISTORY_DIR / "daily.jsonl"
BLACKLIST_PATH = HISTORY_DIR / "blacklist.json"

DDRAGON_TIMEOUT = 10
LOL_TIMEOUT = 12
UA = {
    "User-Agent": "MarkovLeague/2.0",
    "Origin": "https://lolalytics.com",
    "Accept": "application/json,text/html,*/*",
}

def _marksman(name: str, champion_id: int, folder: str) -> dict:
    """Champion metadata. ``folder`` is the Data Dragon key; Lolalytics uses it in lower case."""
    return {
        "slug": folder.lower(),
        "name": name,
        "id": champion_id,
        "folder": folder,
        "title": f"Markov {name}",
        "lane": "bottom",
        "evolution_type": "kaisa" if folder == "Kaisa" else None,
    }


# Kai'Sa and Tristana first, the rest alphabetically: this is the launcher's menu order.
SUPPORTED_CHAMPIONS: dict[str, dict] = {
    row["slug"]: row
    for row in (
        _marksman("Kai'Sa", 145, "Kaisa"),
        _marksman("Tristana", 18, "Tristana"),
        _marksman("Aphelios", 523, "Aphelios"),
        _marksman("Ashe", 22, "Ashe"),
        _marksman("Caitlyn", 51, "Caitlyn"),
        _marksman("Corki", 42, "Corki"),
        _marksman("Draven", 119, "Draven"),
        _marksman("Ezreal", 81, "Ezreal"),
        _marksman("Jhin", 202, "Jhin"),
        _marksman("Jinx", 222, "Jinx"),
        _marksman("Kalista", 429, "Kalista"),
        _marksman("Kog'Maw", 96, "KogMaw"),
        _marksman("Lucian", 236, "Lucian"),
        _marksman("Miss Fortune", 21, "MissFortune"),
        _marksman("Samira", 360, "Samira"),
        _marksman("Senna", 235, "Senna"),
        _marksman("Sivir", 15, "Sivir"),
        _marksman("Smolder", 901, "Smolder"),
        _marksman("Twitch", 29, "Twitch"),
        _marksman("Varus", 110, "Varus"),
        _marksman("Vayne", 67, "Vayne"),
        _marksman("Xayah", 498, "Xayah"),
        _marksman("Yunara", 804, "Yunara"),
        _marksman("Zeri", 221, "Zeri"),
    )
}

CHAMPION_ALIASES: dict[str, str] = {
    **{slug: slug for slug in SUPPORTED_CHAMPIONS},
    "kais": "kaisa",
    "tristina": "tristana",
    "trist": "tristana",
    "mf": "missfortune",
    "kog": "kogmaw",
    "cait": "caitlyn",
    "ez": "ezreal",
}


def normalize_champion(name: str | None) -> str:
    """Normalizes a champion name input to a canonical slug.

    An unknown name is an error: quietly building for another champion would
    install the wrong item set.
    """
    if not name:
        return "kaisa"
    cleaned = re.sub(r"[^a-z0-9]", "", str(name).strip().lower())
    if cleaned in CHAMPION_ALIASES:
        return CHAMPION_ALIASES[cleaned]
    close = difflib.get_close_matches(cleaned, SUPPORTED_CHAMPIONS, n=1)
    hint = f" Did you mean {close[0]}?" if close else ""
    raise ValueError(
        f"Unsupported champion '{name}'.{hint} Supported: {', '.join(SUPPORTED_CHAMPIONS)}"
    )


def detect_league_root(configured_path: Optional[str] = None) -> Path:
    """Auto-detects the League of Legends install root directory on Windows."""
    # 1. Check if configured path is valid
    if configured_path:
        p = Path(configured_path)
        if p.exists() and (p / "Config").exists():
            return p
        if p.exists() and (p / "LeagueClient.exe").exists():
            return p

    # 2. Check Windows Registry
    try:
        import winreg

        subkeys = (
            r"SOFTWARE\Riot Games, Inc\League of Legends",
            r"SOFTWARE\WOW6432Node\Riot Games, Inc\League of Legends",
            r"SOFTWARE\Riot Games\League of Legends",
            r"SOFTWARE\WOW6432Node\Riot Games\League of Legends",
        )
        for hkey in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for subkey in subkeys:
                try:
                    with winreg.OpenKey(hkey, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "Location")
                        if val:
                            cand = Path(val)
                            if cand.exists() and (cand / "Config").exists():
                                return cand
                except OSError:
                    continue
    except Exception:
        pass

    # 3. Check common drive roots
    for drive in "CGDEFHIJKLMNOPQRSTUVWXYZ":
        cand = Path(f"{drive}:/Riot Games/League of Legends")
        if cand.exists() and (cand / "LeagueClient.exe").exists():
            return cand
        cand_alt = Path(f"{drive}:/Program Files/Riot Games/League of Legends")
        if cand_alt.exists() and (cand_alt / "LeagueClient.exe").exists():
            return cand_alt

    # Fallback to configured or typical default
    return Path(configured_path or r"C:\Riot Games\League of Legends")


def apply_champion(cfg: dict, champ_input: str | None = None) -> dict:
    """Applies champion metadata to the configuration dictionary."""
    slug = normalize_champion(champ_input or cfg.get("champion") or "kaisa")
    meta = SUPPORTED_CHAMPIONS[slug]
    cfg["champion"] = meta["slug"]
    cfg["champion_name"] = meta["name"]
    cfg["champion_id"] = meta["id"]
    cfg["build_title"] = meta["title"]
    cfg["evolution_type"] = meta.get("evolution_type")
    if "lane" not in cfg or not cfg["lane"]:
        cfg["lane"] = meta["lane"]

    league_root = detect_league_root(cfg.get("league_root"))
    cfg["league_root"] = str(league_root)
    cfg["itemset_dir"] = str(league_root / "Config" / "Champions" / meta["folder"] / "Recommended")
    cfg["itemsets_index"] = str(league_root / "Config" / "ItemSets.json")
    return cfg


def load_config() -> dict:
    """Loads config.json from disk and applies auto-detection."""
    if CONFIG_PATH.exists():
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    else:
        cfg = {}
    return apply_champion(cfg)
