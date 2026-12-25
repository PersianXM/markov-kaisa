"""Empirical Bayes statistical formulas and path scoring.

Every score is an *advantage over a baseline*. Callers pass the pooled winrate of
the competing paths at the same decision point (see ``depth_baseline``) as both
``p0`` (shrinkage target) and ``p_avg`` (reference), so U reads as "percentage
points better than the alternatives, after shrinkage and a risk penalty".
"""

from __future__ import annotations

import math


def shrink(wins: float, games: float, p0: float, alpha: float) -> float:
    """Computes empirical Bayes shrinkage estimate of winrate.

    Formula: (wins + alpha * p0) / (games + alpha)
    """
    return (wins + alpha * p0) / (games + alpha)


def ci95(p: float, n: float) -> float:
    """Computes 95% confidence interval half-width for a proportion.

    Formula: 1.96 * sqrt(p * (1 - p) / n)
    """
    return 1.96 * math.sqrt(max(p * (1.0 - p), 1e-9) / max(n, 1.0))


def std_error(p: float, n: float) -> float:
    """Standard error of a proportion."""
    return math.sqrt(max(p * (1.0 - p), 1e-9) / max(n, 1.0))


def normal_cdf(z: float) -> float:
    """Standard normal cumulative distribution function."""
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def prob_better(mean_a: float, sd_a: float, mean_b: float, sd_b: float) -> float:
    """Probability that A's true value exceeds B's, under a normal approximation."""
    spread = math.sqrt(sd_a * sd_a + sd_b * sd_b)
    if spread <= 0:
        return 1.0 if mean_a > mean_b else 0.5 if mean_a == mean_b else 0.0
    return normal_cdf((mean_a - mean_b) / spread)


def prob_above(wins: float, games: float, base: float) -> float:
    """Probability that a path's true winrate is above ``base`` (raw, unshrunk z-test)."""
    if games <= 0:
        return 0.5
    wr = wins / games
    return normal_cdf((wr - base) / std_error(wr, games))


def unknown_utility(base: float, alpha: float, lam: float = 0.55) -> float:
    """U of a choice with no usable sample: zero advantage, maximum uncertainty.

    This is the same formula as ``score`` at n = 0. An unmeasured fallback must
    never outrank a measured option merely because it has no data.
    """
    return -lam * ci95(base, alpha)


def score(
    wins: float,
    games: float,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min: float,
    lam: float = 0.55,
) -> dict | None:
    """Scores an item path computing shrunk WR, delta, CI, and utility U.

    Formula: U = delta - lam * CI
    """
    if games <= 0:
        return None
    wr = wins / games
    tilde = shrink(wins, games, p0, alpha)
    delta = tilde - p_avg
    risk = ci95(tilde, games + alpha)
    return {
        "wr": wr,
        "tilde": tilde,
        "delta": delta,
        "ci": risk,
        "sd": std_error(tilde, games + alpha),
        "base": p_avg,
        "U": None if games < n_min else delta - lam * risk,
        "n": games,
        "reject": games < n_min,
    }


def compact_score(s: dict | None) -> dict | None:
    """Extracts a compact subset of score fields for serialization."""
    if not s:
        return None
    return {
        "wr": s.get("wr"),
        "tilde": s.get("tilde"),
        "delta": s.get("delta"),
        "base": s.get("base"),
        "U": s.get("U"),
        "n": s.get("n"),
        "reject": s.get("reject", False),
    }


def lookup(agg: dict, key: str) -> tuple[float, float] | None:
    """Looks up a path key in an aggregated dict, returning (games, wins) or None."""
    if key not in agg:
        return None
    return agg[key]


def score_path(
    agg: dict,
    path: str,
    p0: float,
    p_avg: float,
    alpha: float,
    n_min: float,
    lam: float = 0.55,
    evidence=None,
    prefix: str | None = None,
) -> dict | None:
    """Looks up and scores a specific path in an aggregated dict.

    With ``evidence`` (a ``CarriedEvidence``) the path is shrunk toward what earlier
    patches and the higher rank measured instead of toward ``p0``.
    """
    found = lookup(agg, path)
    if not found:
        return None
    games, wins = found
    if evidence is not None:
        p0, alpha = evidence.path_prior(path, p_avg, alpha, found, prefix)
    return score(wins, games, p0, p_avg, alpha, n_min, lam)


def hierarchical_tilde(
    silver: tuple[float, float] | None,
    prior: tuple[float, float] | None,
    p0: float,
    alpha: float,
    prior_base: float | None = None,
) -> float | None:
    """Shrinks rank data toward what a thicker prior sample says about the same path.

    ``p0`` is the rank baseline for this decision point. When ``prior_base`` (the
    prior sample's own baseline) is given, only the prior's *advantage* over its
    baseline is transferred. Higher ranks win more with every build, so copying
    their raw winrate would inflate whichever path has the least rank data.
    """
    if silver is None and prior is None:
        return None

    def prior_center() -> float | None:
        if prior is None or prior[0] <= 0:
            return None
        games_p, wins_p = prior
        if prior_base is None:
            return wins_p / games_p
        return p0 + (shrink(wins_p, games_p, prior_base, alpha) - prior_base)

    center = prior_center()
    if silver is None:
        return center
    games_s, wins_s = silver
    if center is None:
        return shrink(wins_s, games_s, p0, alpha)
    local_alpha = 400.0 if games_s >= 800 else 800.0 if games_s >= 200 else 1200.0
    local_alpha = max(local_alpha, alpha)
    return (wins_s + local_alpha * center) / (games_s + local_alpha)


def late_utility(tilde: float, games: float, p_avg: float, alpha: float, lam: float = 0.55) -> float:
    """Computes utility U for a late item given its hierarchical tilde estimate."""
    return (tilde - p_avg) - lam * ci95(tilde, games + alpha)
