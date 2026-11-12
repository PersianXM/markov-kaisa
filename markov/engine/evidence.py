"""Evidence tiers: which cores are really separable, and does the local region agree."""

from __future__ import annotations

from markov.engine.aggregation import actually_built, depth_baseline
from markov.engine.math_utils import prob_better, std_error


def core_contenders(
    rows: list[tuple[str, dict]],
    confidence: float = 0.90,
) -> list[dict]:
    """Annotates ranked cores with the probability that the top core is truly better.

    ``rows`` is the U-sorted output of ``rank_paths``. A core is ``tied`` with the
    top one while P(top better) stays below ``confidence``: the data cannot tell
    them apart, so switching between them is a coin flip, not an improvement.
    """
    if not rows:
        return []
    _top_path, top = rows[0]
    out: list[dict] = []
    for path, s in rows:
        p_top = 0.5 if s is top else prob_better(top["delta"], top["sd"], s["delta"], s["sd"])
        out.append(
            {
                "path": path,
                "wr": s["wr"],
                "n": s["n"],
                "advantage": s["delta"],
                "U": s["U"],
                "p_top_better": p_top,
                "tied": p_top < confidence,
            }
        )
    return out


def choose_core(
    rows: list[tuple[str, dict]],
    previous_core: str | None,
    confidence: float = 0.90,
) -> tuple[str, dict, list[dict], str]:
    """Picks the default core: max U, unless the previous default is still tied with it.

    Returns (path, score, tier, reason). Keeping a tied previous core stops the
    default from flipping run to run on noise.
    """
    tier = core_contenders(rows, confidence)
    by_path = dict(rows)
    top_path = rows[0][0]
    if previous_core and previous_core != top_path:
        prev = next((row for row in tier if row["path"] == previous_core), None)
        if prev and prev["tied"]:
            return previous_core, by_path[previous_core], tier, "kept_previous_tied"
    reason = "top_u"
    if previous_core and previous_core != top_path:
        reason = "switched_clear_evidence"
    return top_path, by_path[top_path], tier, reason


def local_check(local_sets: dict | None, core: str, pooled: dict) -> dict | None:
    """Compares the chosen core's pooled advantage with the local region's own sample.

    The local region is a thin slice of the pooled sample, so it is only used to
    flag a contradiction: is the pooled advantage inside the local 95% interval?
    """
    if not local_sets:
        return None
    agg = actually_built(local_sets, 3)
    base = depth_baseline(agg)
    row = agg.get(core)
    if base is None or not row or row[0] <= 0:
        return {"status": "no_local_data", "n": 0}
    games, wins = row
    wr = wins / games
    advantage = wr - base
    half = 1.96 * std_error(wr, games)
    pooled_adv = pooled["wr"] - pooled["base"]
    return {
        "status": "consistent" if abs(advantage - pooled_adv) <= half else "differs",
        "n": games,
        "wr": wr,
        "base": base,
        "advantage": advantage,
        "ci95": half,
        "pooled_advantage": pooled_adv,
    }
