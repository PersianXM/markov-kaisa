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
from markov.engine.carryover import build_evidence
from markov.engine.math_utils import normal_cdf, std_error
from markov.engine.pooling import fetch_earlier, fetch_pooled, pool_tiers_for, shares_games
from markov.engine.stagewise import rank_paths


def patch_key(patch: str) -> tuple[int, int]:
    """Sortable (season, number) of a patch. Raises ValueError when it is not one."""
    major, minor = str(patch).split(".")[:2]
    return int(major), int(minor)


def previous_patches(patch: str, count: int, known: list[str] | None = None) -> list[str]:
    """Lists up to ``count`` patches before ``patch``, newest first.

    ``known`` is Riot's patch list (``load_patches``) and carries the search into the
    previous season. Without it only the same season can be counted back.
    """
    try:
        major, minor = patch_key(patch)
    except ValueError:
        return []
    if known:
        older = sorted((p for p in known if patch_key(p) < (major, minor)), key=patch_key)
        return older[::-1][: max(count, 0)]
    return [f"{major}.{m}" for m in range(minor - 1, max(minor - 1 - count, 0), -1)]


def pick_cores(sets: dict, cfg: dict, evidence=None) -> dict | None:
    """Chooses the model core, the core this patch alone suggests, and the most-played core."""
    agg = actually_built(sets, 3)
    base = depth_baseline(agg)
    if base is None:
        return None
    total_n = champion_sample_n(sets)
    scaled, _ = scale_sample_floors(cfg, total_n)

    def best(carried) -> str | None:
        rows = apply_share_floor(
            rank_paths(
                agg,
                base,
                base,
                float(cfg.get("alpha_rank", 800)),
                scaled["n_min_core"],
                float(cfg.get("lambda_risk", 0.55)),
                carried,
            ),
            total_n,
            float(cfg.get("min_pick_share_core", 0.01)),
        )
        return rows[0][0] if rows else None

    model = best(evidence)
    if model is None:
        return None
    popular = max(agg.items(), key=lambda row: row[1][0])[0]
    return {"model": model, "single": best(None), "popular": popular}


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


def _baselines(now: dict, later: dict, by_prefix: bool) -> dict:
    """Pooled winrate per decision (whole depth, or per prefix) in both samples."""
    sums: dict = {}
    for side, agg in enumerate((now, later)):
        for path, (games, wins) in agg.items():
            cell = sums.setdefault(path.rsplit("_", 1)[0] if by_prefix else None, [[0.0, 0.0], [0.0, 0.0]])
            cell[side][0] += games
            cell[side][1] += wins
    return {
        key: tuple(w / n if n > 0 else None for n, w in cell) for key, cell in sums.items()
    }


def prediction_error(train: dict, test: dict, cfg: dict, evidence, min_games: float = 200) -> dict:
    """Squared error of predicted path advantages on the next patch, noise removed.

    Compares three forecasts for every 3-, 4- and 5-item path: the carried estimate,
    the same shrinkage without carried evidence, and "no path differs". Values are
    in squared winrate points, weighted by games; sampling noise of the test patch
    is subtracted, so 0 is a perfect forecast.
    """
    alpha = float(cfg.get("alpha_rank", 800))
    totals = {"carried": 0.0, "single": 0.0, "zero": 0.0}
    weight = 0.0
    for depth in (3, 4, 5):
        now, later = actually_built(train, depth), actually_built(test, depth)
        bases = _baselines(now, later, by_prefix=depth > 3)
        totals_later: dict = {}
        for path, (games, _wins) in later.items():
            group = path.rsplit("_", 1)[0] if depth > 3 else None
            totals_later[group] = totals_later.get(group, 0.0) + games
        for path, (games, wins) in later.items():
            prefix = None if depth == 3 else path.rsplit("_", 1)[0]
            base, test_base = bases.get(prefix, (None, None))
            seen = now.get(path)
            if games < min_games or base is None or test_base is None or not seen:
                continue
            truth = wins / games - test_base
            # The test baseline contains this path, which cancels part of its noise.
            share = games / totals_later[prefix]
            noise = std_error(wins / games, games) ** 2 * (1.0 - share)
            centre, strength = evidence.path_prior(path, base, alpha, seen, prefix)
            guesses = {
                "carried": (seen[1] + strength * centre) / (seen[0] + strength) - base,
                "single": (seen[1] + alpha * base) / (seen[0] + alpha) - base,
                "zero": 0.0,
            }
            for name, guess in guesses.items():
                totals[name] += games * ((guess - truth) ** 2 - noise)
            weight += games
    return {**totals, "weight": weight}


def run_backtest(
    cfg: dict,
    fetch: Callable[[dict, str, str], dict],
    patches: list[str],
    warmup: list[str] | None = None,
) -> dict:
    """Runs the patch-to-patch backtest over consecutive ``patches`` (oldest first).

    Picks are made on the pooled sample the pipeline scores (the chosen rank plus
    its neighbours) with evidence carried from the patches before it, and judged on
    the chosen rank alone, one patch later. ``warmup`` patches (oldest first) only
    supply carried evidence; no pick is made on them.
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

    warm = fetch_earlier(cfg, fetch, tiers, region, list(warmup or []))
    prior_tier = str(cfg.get("prior_tier") or "")
    use_prior = bool(prior_tier) and not shares_games(tiers, prior_tier)
    keep = int(cfg.get("carry_patches", 4))
    pairs: list[dict] = []
    errors = {"carried": 0.0, "single": 0.0, "zero": 0.0, "weight": 0.0}
    for index, (train, test) in enumerate(zip(patches, patches[1:])):
        if train not in pooled or test not in own:
            continue
        past = warm + [(p, pooled[p]) for p in patches[:index] if p in pooled]
        higher = None
        if use_prior:
            try:
                higher = fetch({**cfg, "patch": train}, prior_tier, str(cfg.get("prior_region") or region))
            except Exception as exc:  # noqa: BLE001 - only makes the pick more cautious
                print(f"  {prior_tier.title()} {train} unavailable ({exc})")
        evidence = build_evidence(cfg, past[-keep:] if keep > 0 else [], higher, train)
        for name, value in prediction_error(pooled[train], own[test], cfg, evidence).items():
            errors[name] += value
        picks = pick_cores(pooled[train], cfg, evidence)
        if not picks:
            continue
        scored = {name: evaluate_core(own[test], path) for name, path in picks.items() if path}
        if not scored.get("model") or not scored.get("popular"):
            continue
        pairs.append(
            {
                "train": train,
                "test": test,
                "model_core": picks["model"],
                "single_core": picks["single"],
                "popular_core": picks["popular"],
                "same_pick": picks["model"] == picks["popular"],
                "model": scored["model"],
                "single": scored.get("single"),
                "popular": scored["popular"],
                **_edge(picks, scored, "popular"),
                "vs_single": _edge(picks, scored, "single"),
            }
        )

    total = errors.pop("weight")
    return {
        "tier": tier,
        "pool_tiers": tiers,
        "region": region,
        "champion": cfg.get("champion"),
        "patches": patches,
        "warmup": [patch for patch, _sample in warm],
        "pairs": pairs,
        "summary": _pooled_edge(pairs),
        "summary_vs_single": _pooled_edge([row["vs_single"] for row in pairs]),
        "prediction_error": (
            {name: value / total * 1e4 for name, value in errors.items()} if total > 0 else None
        ),
        "note": (
            "Edge = out-of-sample advantage of the model's core minus the most-played "
            "core's, in winrate, measured in the chosen rank alone on the next patch. "
            "It removes same-sample optimism and winner's curse, "
            "not selection effects: who chooses a build still differs between builds."
        ),
    }


def _edge(picks: dict, scored: dict, rival: str) -> dict:
    """Advantage of the model's core over a rival pick on the test patch."""
    if picks["model"] == picks.get(rival) or not scored.get(rival):
        return {"edge": 0.0, "edge_se": 0.0}
    model, other = scored["model"], scored[rival]
    return {
        "edge": model["advantage"] - other["advantage"],
        "edge_se": math.sqrt(model["se"] ** 2 + other["se"] ** 2),
    }


def _pooled_edge(rows: list[dict]) -> dict:
    """Inverse-variance average of the edges from pairs where the two picks differ."""
    informative = [row for row in rows if row["edge_se"] > 0]
    summary: dict = {
        "pairs": len(rows),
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
    return summary
