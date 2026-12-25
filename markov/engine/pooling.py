"""Pooling the scored sample over neighbouring ranks.

A build's advantage barely moves between adjacent ranks (the between-rank spread
of a core's advantage is 0 to 0.5 winrate points), while one rank alone is thin.
Summing the neighbours' games cut the error in predicting the next patch's
single-rank advantages by about 30% for cores and 20% for fourth items in the
Kai'Sa backtest (patches 16.17 to 16.22). Plain sums are used: re-centring each
rank on a common baseline or precision-weighting changed the result by <1%.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable

# Polite ceiling for simultaneous Lolalytics requests.
FETCH_WORKERS = 4

RANK_LADDER = (
    "iron",
    "bronze",
    "silver",
    "gold",
    "platinum",
    "emerald",
    "diamond",
    "master",
    "grandmaster",
    "challenger",
)

# Aggregate filters and the lowest single rank each one contains.
PLUS_TIERS = (
    ("platinum_plus", "platinum"),
    ("emerald_plus", "emerald"),
    ("diamond_plus", "diamond"),
    ("master_plus", "master"),
)


def pool_tiers_for(tier: str, span: int = 1, exclude: Iterable[str] = ()) -> list[str]:
    """Returns the ranks to pool: the chosen one first, then neighbours within ``span``.

    Aggregate filters (``platinum_plus``, ``all``, ...) are already pooled and are
    returned alone. ``exclude`` keeps a rank out of the pool, e.g. the rank that
    serves as the late-item prior.
    """
    name = (tier or "").lower()
    if name not in RANK_LADDER or span <= 0:
        return [name]
    idx = RANK_LADDER.index(name)
    skip = {str(t).lower() for t in exclude} - {name}
    out = [name]
    for step in range(1, span + 1):
        for j in (idx - step, idx + step):
            if 0 <= j < len(RANK_LADDER) and RANK_LADDER[j] not in skip:
                out.append(RANK_LADDER[j])
    return out


def shares_games(tiers: Iterable[str], other: str) -> bool:
    """True when the ``other`` filter would count games the pooled ranks already hold."""
    floors = dict(PLUS_TIERS)
    name = (other or "").lower()

    def ranks_of(tier: str) -> set[str]:
        if tier == "all":
            return set(RANK_LADDER)
        if tier in floors:
            return set(RANK_LADDER[RANK_LADDER.index(floors[tier]) :])
        return {tier}

    return any(ranks_of(tier) & ranks_of(name) for tier in tiers)


def drop_unsold(itemsets: dict, item_details: dict[str, dict]) -> dict:
    """Removes every build holding an item the shop no longer sells."""

    def sold(path: str) -> bool:
        return all(
            (item_details.get(iid, {}).get("gold") or {}).get("purchasable")
            for iid in str(path).split("_")
        )

    if not item_details:
        return itemsets
    return {
        key: [row for row in rows if sold(row[0])] if isinstance(rows, list) else rows
        for key, rows in itemsets.items()
    }


def merge_itemsets(samples: Iterable[dict]) -> dict:
    """Sums games and wins per path across Lolalytics item-set payloads."""
    merged: dict[str, dict[str, list[float]]] = {}
    for sample in samples:
        for key, rows in (sample or {}).items():
            if not isinstance(rows, list):
                continue
            bucket = merged.setdefault(key, {})
            for row in rows:
                cell = bucket.setdefault(str(row[0]), [0.0, 0.0])
                cell[0] += float(row[1])
                cell[1] += float(row[2])
    return {
        key: [[path, games, wins] for path, (games, wins) in bucket.items()]
        for key, bucket in merged.items()
    }


def fetch_pooled(
    cfg: dict,
    fetch: Callable[[dict, str, str], dict],
    tiers: list[str],
    region: str,
) -> tuple[dict, dict, list[str]]:
    """Fetches every pooled rank. Returns (merged, own-rank sample, ranks actually used).

    The chosen rank (``tiers[0]``) must load; a neighbour that fails is skipped.
    """
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        jobs = [pool.submit(fetch, cfg, tier, region) for tier in tiers]
    own = jobs[0].result()
    samples = [own]
    used = [tiers[0]]
    for tier, job in zip(tiers[1:], jobs[1:]):
        try:
            samples.append(job.result())
            used.append(tier)
        except Exception as exc:  # noqa: BLE001 - a missing neighbour only thins the pool
            print(f"  {tier.title()} unavailable ({exc}); pooling without it.")
    return (merge_itemsets(samples) if len(samples) > 1 else own), own, used


def fetch_earlier(
    cfg: dict,
    fetch: Callable[[dict, str, str], dict],
    tiers: list[str],
    region: str,
    patches: list[str],
) -> list[tuple[str, dict]]:
    """Pools the same ranks on earlier patches. Returns (patch, merged sample) in the given order.

    A patch where the chosen rank is missing is left out: carrying less evidence only
    makes the scores more cautious.
    """
    with ThreadPoolExecutor(FETCH_WORKERS) as pool:
        jobs = {
            patch: [pool.submit(fetch, {**cfg, "patch": patch}, tier, region) for tier in tiers]
            for patch in patches
        }
    out: list[tuple[str, dict]] = []
    for patch, row in jobs.items():
        if row[0].exception():
            print(f"  patch {patch} unavailable ({row[0].exception()}); carrying evidence without it.")
            continue
        out.append((patch, merge_itemsets(job.result() for job in row if not job.exception())))
    return out


def disjoint_plus_tier(tiers: Iterable[str], configured: str) -> tuple[str, bool]:
    """Picks a replication sample that shares no games with the pooled ranks.

    Returns (tier, independent). The configured tier is kept when it is already
    disjoint; otherwise the lowest ``*_plus`` filter above the pool is used. When
    the pool reaches the top of the ladder nothing is disjoint and the configured
    tier is returned with ``independent`` False.
    """
    ranks = [t for t in tiers if t in RANK_LADDER]
    if not ranks:
        return configured, False
    top = max(RANK_LADDER.index(t) for t in ranks)
    floors = dict(PLUS_TIERS)

    def is_disjoint(name: str) -> bool:
        if name in floors:
            return RANK_LADDER.index(floors[name]) > top
        if name in RANK_LADDER:
            return name not in ranks
        return False

    if is_disjoint(configured):
        return configured, True
    for name, _floor in PLUS_TIERS:
        if is_disjoint(name):
            return name, True
    return configured, False
