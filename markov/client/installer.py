"""League of Legends item set installer and index synchronizer."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path


def league_client_running() -> bool:
    """Checks if the League client process (LeagueClient.exe) is currently running."""
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq LeagueClient.exe"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        return "LeagueClient.exe" in (result.stdout or "")
    except Exception:
        return False


# Index files already backed up by this run. One run writes several sets; only the
# state from before the first write is worth keeping.
_BACKED_UP: set[Path] = set()


def write_atomic(path: Path, text: str) -> None:
    """Writes through a temporary file, so an interrupted run cannot truncate the original."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def read_index(index_path: Path) -> dict:
    """Reads the client's ItemSets.json, which also holds the player's own item sets.

    An unreadable file is never treated as empty: writing over it would erase every
    set the player made. The caller gets an error and the file stays as it is.
    """
    if not index_path.exists():
        return {"accountId": 0, "itemSets": [], "timestamp": 0}
    raw = index_path.read_bytes()
    if not raw.strip():
        return {"accountId": 0, "itemSets": [], "timestamp": 0}
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("itemSets") or [], list):
            raise ValueError("unexpected structure")
    except ValueError as exc:
        raise RuntimeError(
            f"{index_path} could not be read ({exc}). It was left untouched so your own "
            "item sets are not lost. Open and close League to let it rewrite the file, then run again."
        ) from exc
    return data


def write_index(index_path: Path, data: dict) -> None:
    """Stamps and writes the index, keeping one backup of how this run found it."""
    if index_path.exists() and index_path not in _BACKED_UP:
        index_path.with_suffix(".json.bak").write_bytes(index_path.read_bytes())
    _BACKED_UP.add(index_path)
    data["timestamp"] = int(datetime.now(timezone.utc).timestamp() * 1000)
    write_atomic(index_path, json.dumps(data, separators=(",", ":"), ensure_ascii=False))


def upsert_client_index(cfg: dict, itemset: dict) -> Path:
    """Inserts or updates an item set in the client's ItemSets.json index."""
    index_path = Path(cfg["itemsets_index"])
    data = read_index(index_path)
    sets = list(data.get("itemSets") or [])
    replaced = False
    for i, existing in enumerate(sets):
        if existing.get("uid") == itemset["uid"] or existing.get("title") == itemset["title"]:
            sets[i] = itemset
            replaced = True
            break
    if not replaced:
        sets.append(itemset)

    data["itemSets"] = sets
    write_index(index_path, data)
    return index_path


def write_json(path: Path, payload: dict) -> None:
    """Writes a dictionary as formatted JSON to a file path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def prune_stale_recommended(cfg: dict, itemset: dict, keep_name: str | None = None) -> list[Path]:
    """Removes old item set files matching the current set's UID or title in the champion directory."""
    dest_dir = Path(cfg["itemset_dir"])
    keep = {Path(cfg["itemset_filename"]).name, "RIOT_ItemSet_GemHunter_1.json", "RIOT_ItemSet_GemHunter_2.json"}
    if keep_name:
        keep.add(Path(keep_name).name)
    uid = itemset.get("uid")
    title = itemset.get("title")
    removed: list[Path] = []
    if not dest_dir.is_dir():
        return removed
    for path in dest_dir.glob("*.json"):
        if path.name in keep:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("uid") == uid or data.get("title") == title:
            path.unlink()
            removed.append(path)
    return removed


def install_itemset(
    cfg: dict,
    itemset: dict,
    filename: str | None = None,
) -> tuple[Path, Path]:
    """Writes an item set file to champion recommended folder and upserts client index."""
    dest_dir = Path(cfg["itemset_dir"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (filename or cfg["itemset_filename"])
    write_atomic(dest, json.dumps(itemset, separators=(",", ":"), ensure_ascii=False))
    stale = prune_stale_recommended(cfg, itemset, keep_name=dest.name)
    for path in stale:
        print(f"Removed leftover item set: {path}")
    index_path = upsert_client_index(cfg, itemset)
    return dest, index_path


def drop_itemsets(cfg: dict, uids: set[str]) -> None:
    """Removes item sets by UID from both the index and champion recommended folder."""
    if not uids:
        return
    index_path = Path(cfg["itemsets_index"])
    if index_path.exists():
        data = read_index(index_path)
        before = list(data.get("itemSets") or [])
        kept = [row for row in before if row.get("uid") not in uids]
        if len(kept) != len(before):
            data["itemSets"] = kept
            write_index(index_path, data)

    dest_dir = Path(cfg["itemset_dir"])
    if not dest_dir.is_dir():
        return
    for path in dest_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("uid") in uids:
            path.unlink()
            print(f"Removed leftover item set: {path}")
