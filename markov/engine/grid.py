"""Hyperparameter grid evaluation and holdout consensus."""

from __future__ import annotations

from collections import Counter

from markov.engine.aggregation import actually_built, apply_share_floor
from markov.engine.stagewise import rank_paths

HYPER_GRID = (
    (400.0, 0.30),
    (400.0, 0.55),
    (800.0, 0.55),
    (800.0, 0.80),
    (1600.0, 0.55),
    (1600.0, 0.80),
)


def compute_hyper_grid(
    silver: dict,
    p0: float,
    p_avg: float,
    cfg: dict,
    total_n: float | None = None,
    evidence=None,
) -> dict:
    """Evaluates the top core across a grid of (alpha, lambda) hyperparameters.

    With ``total_n`` the same pick-share floor as the pipeline is applied, so the
    grid ranks exactly the cores the pipeline can choose from.
    """
    cores = actually_built(silver, 3)
    out = {}
    for alpha, lam in HYPER_GRID:
        rows = rank_paths(cores, p0, p_avg, alpha, cfg["n_min_core"], lam, evidence)
        if total_n:
            rows = apply_share_floor(
                rows, total_n, float(cfg.get("min_pick_share_core", 0.01))
            )
        if not rows:
            continue
        path, s = rows[0]
        out[f"{alpha:g}_{lam:g}"] = {
            "alpha": alpha,
            "lambda": lam,
            "core": path,
            "U": s["U"],
            "n": s["n"],
            "tilde": s["tilde"],
        }
    return out


def consensus_hyperparams(
    grid: dict,
    default_a: float,
    default_l: float,
) -> tuple[float, float, dict]:
    """Selects hyperparameters by modal-core consensus across the grid."""
    if not grid:
        return default_a, default_l, {
            "status": "default",
            "alpha": default_a,
            "lambda": default_l,
            "reason": "Empty α/λ grid.",
        }
    votes: Counter[str] = Counter()
    for spec in grid.values():
        core = spec.get("core")
        if core:
            votes[core] += 1
    if not votes:
        return default_a, default_l, {
            "status": "default",
            "alpha": default_a,
            "lambda": default_l,
        }
    modal = votes.most_common(1)[0][0]
    best = None
    best_dist = None
    for spec in grid.values():
        if spec.get("core") != modal:
            continue
        dist = abs(float(spec["alpha"]) - default_a) + abs(float(spec["lambda"]) - default_l)
        if best is None or dist < best_dist:
            best = spec
            best_dist = dist
    assert best is not None
    return float(best["alpha"]), float(best["lambda"]), {
        "status": "grid_consensus",
        "alpha": float(best["alpha"]),
        "lambda": float(best["lambda"]),
        "core": modal,
        "votes": votes[modal],
        "cells": len(grid),
        "reason": "Same-day modal core across the α/λ grid.",
    }


def select_hyperparams(
    history: list[dict],
    today: str,
    silver: dict,
    p0: float,
    p_avg: float,
    cfg: dict,
    grid: dict,
) -> tuple[float, float, dict]:
    """Returns the configured alpha and lambda; the grid is a sensitivity report only.

    The former "holdout" picked the grid cell whose core had the highest U today.
    U always rises as alpha and lambda fall, so that comparison simply selected the
    weakest penalty every time. Hyperparameters are a choice of how cautious to be,
    not something U can rank, so they stay fixed and the grid only reports how many
    cells agree on the top core.
    """
    alpha = float(cfg.get("alpha_rank", 800))
    lam = float(cfg.get("lambda_risk", 0.55))
    votes: Counter[str] = Counter(
        spec["core"] for spec in grid.values() if spec.get("core")
    )
    own = grid.get(f"{alpha:g}_{lam:g}") or {}
    core = own.get("core") or (votes.most_common(1)[0][0] if votes else None)
    return alpha, lam, {
        "status": "fixed",
        "alpha": alpha,
        "lambda": lam,
        "core": core,
        "votes": votes.get(core, 0) if core else 0,
        "cells": len(grid),
        "reason": "Configured values; grid cells that agree on the top core are counted.",
    }
