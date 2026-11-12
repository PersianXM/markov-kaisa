"""Out-of-sample backtest: pick a core on patch N, measure it on patch N+1.

The live pipeline scores a build on the same games that suggested it, which always
flatters the pick. Here the choice is frozen on one patch and judged on the next,
against the plainest alternative there is: the most-played core.
"""

from __future__ import annotations

import math
from typing import Callable

from markov.engine.aggregation import (
    actually_built,
    apply_share_floor,
    champion_sample_n,
    depth_baseline,
    scale_sample_floors,
)
from markov.engine.math_utils import normal_cdf, std_error
from markov.engine.pooling import fetch_pooled, pool_tiers_for
from markov.engine.stagewise import rank_paths


def previous_patches(patch: str, count: int) -> list[str]:
    """Lists up to ``count`` patches before ``patch`` within the same season, newest first."""
    try:
        major, minor = (int(part) for part in str(patch).split(".")[:2])
    except ValueError:
        return []
    return [f"{major}.{m}" for m in range(minor - 1, max(minor - 1 - count, 0), -1)]


def pick_cores(sets: dict, cfg: dict) -> dict | None:
    """Chooses the model core (max U over depth-3 paths) and the most-played core."""
    agg = actually_built(sets, 3)
    base = depth_baseline(agg)
    if base is None:
        return None
    total_n = champion_sample_n(sets)
    scaled, _ = scale_sample_floors(cfg, total_n)
    rows = apply_share_floor(
        rank_paths(
            agg,
            base,
            base,
            float(cfg.get("alpha_rank", 800)),
            scaled["n_min_core"],
            float(cfg.get("lambda_risk", 0.55)),
        ),
        total_n,
        float(cfg.get("min_pick_share_core", 0.01)),
    )
    if not rows:
        return None
    popular = max(agg.items(), key=lambda row: row[1][0])[0]
    return {"model": rows[0][0], "popular": popular}


def evaluate_core(sets: dict, path: str) -> dict | None:
    """Raw advantage of a core over the depth-3 baseline of a sample."""
    agg = actually_built(sets, 3)
    base = depth_baseline(agg)
    row = agg.get(path)
    if base is None or not row or row[0] <= 0:
        return None
    games, wins = row
    wr = wins / games
    return {"n": games, "wr": wr, "base": base, "advantage": wr - base, "se": std_error(wr, games)}


def run_backtest(
    cfg: dict,
    fetch: Callable[[dict, str, str], dict],
    patches: list[str],
) -> dict:
    """Runs the patch-to-patch backtest over consecutive ``patches`` (oldest first).

    Picks are made on the pooled sample the pipeline scores (the chosen rank plus
    its neighbours) and judged on the chosen rank alone, one patch later.
    """
    tier = str(cfg["tier"])
    region = str(cfg.get("pool_region") or cfg["region"])
    tiers = pool_tiers_for(
        tier, int(cfg.get("pool_tier_span", 1)), exclude={str(cfg.get("prior_tier") or "")}
    )
    pooled: dict[str, dict] = {}
    own: dict[str, dict] = {}
    for patch in patches:
        try:
            pooled[patch], own[patch], _used = fetch_pooled(
                {**cfg, "patch": patch}, fetch, tiers, region
            )
        except Exception as exc:  # noqa: BLE001 - a missing patch just shortens the test
            print(f"  patch {patch}: no data ({exc})")

    pairs: list[dict] = []
    for train, test in zip(patches, patches[1:]):
        if train not in pooled or test not in own:
            continue
        picks = pick_cores(pooled[train], cfg)
        if not picks:
            continue
        model = evaluate_core(own[test], picks["model"])
        popular = evaluate_core(own[test], picks["popular"])
        if not model or not popular:
            continue
        same = picks["model"] == picks["popular"]
        diff = 0.0 if same else model["advantage"] - popular["advantage"]
        se = 0.0 if same else math.sqrt(model["se"] ** 2 + popular["se"] ** 2)
        pairs.append(
            {
                "train": train,
                "test": test,
                "model_core": picks["model"],
                "popular_core": picks["popular"],
                "same_pick": same,
                "model": model,
                "popular": popular,
                "edge": diff,
                "edge_se": se,
            }
        )

    informative = [row for row in pairs if not row["same_pick"] and row["edge_se"] > 0]
    summary: dict = {
        "pairs": len(pairs),
        "informative_pairs": len(informative),
        "edge": None,
        "edge_se": None,
        "p_model_better": None,
    }
    if informative:
        weights = [1.0 / row["edge_se"] ** 2 for row in informative]
        total = sum(weights)
        edge = sum(w * row["edge"] for w, row in zip(weights, informative)) / total
        se = math.sqrt(1.0 / total)
        summary.update({"edge": edge, "edge_se": se, "p_model_better": normal_cdf(edge / se)})
    return {
        "tier": tier,
        "pool_tiers": tiers,
        "region": region,
        "champion": cfg.get("champion"),
        "patches": patches,
        "pairs": pairs,
        "summary": summary,
        "note": (
            "Edge = out-of-sample advantage of the model's core minus the most-played "
            "core's, in winrate, measured in the chosen rank alone on the next patch. "
            "It removes same-sample optimism and winner's curse, "
            "not selection effects: who chooses a build still differs between builds."
        ),
    }
