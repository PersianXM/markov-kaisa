"""Evidence carried into the current patch from earlier patches and a higher rank.

Every patch used to start from zero: a path was shrunk toward "no advantage" even
when the previous four patches had measured it on 100k games. Here each path's true
advantage is tracked by a one-dimensional Kalman filter:

* before any data the advantage is N(0, s0^2), with s0^2 = b(1-b) / alpha, which is
  exactly the shrinkage ``alpha`` has always meant;
* each earlier patch is a noisy measurement of it;
* between patches it drifts by ``drift`` (and decays toward 0 accordingly);
* a new season changes more than a patch does, so that step drifts by ``season_drift``;
* the higher-rank sample is one more measurement, with ``rank_gap`` of extra noise
  because higher ranks play the build differently.

The filter's mean and variance are handed back as a shrinkage target and an
equivalent ``alpha``, so ``score`` and everything built on it stay unchanged.
"""

from __future__ import annotations

from typing import Callable, Iterable

from markov.engine.aggregation import actually_built, depth_baseline

Tally = Callable[[dict], dict[str, tuple[float, float]]]


class CarriedEvidence:
    """Turns earlier-patch and higher-rank samples into per-path priors."""

    def __init__(
        self,
        earlier: Iterable[dict] = (),
        higher_rank: dict | None = None,
        drift: float = 0.006,
        rank_gap: float = 0.01,
        break_z: float = 3.5,
        season_steps: Iterable[int] = (),
        season_drift: float = 0.012,
    ) -> None:
        """``earlier`` holds the pooled samples of past patches, oldest first.

        ``season_steps`` lists the positions in ``earlier`` after which a season ended.
        """
        self.earlier = list(earlier)
        self.season_steps = set(season_steps)
        self.season_drift = season_drift
        self.higher_rank = higher_rank or None
        self.drift = drift
        self.rank_gap = rank_gap
        self.break_z = break_z
        self._advantages: dict[tuple, dict[str, tuple[float, float]]] = {}
        self._built: dict[tuple, dict[str, tuple[float, float]]] = {}

    def _measured(self, index: int, name: tuple, tally: Tally) -> dict[str, tuple[float, float]]:
        """Advantage over the group's own baseline, and games, for each option of a decision.

        ``index`` is a position in ``earlier``; -1 is the higher-rank sample.
        """
        key = (index, name)
        if key not in self._advantages:
            sample = self.higher_rank if index < 0 else self.earlier[index]
            rows = tally(sample or {})
            base = depth_baseline(rows)
            self._advantages[key] = (
                {}
                if base is None
                else {k: (w / n - base, n) for k, (n, w) in rows.items() if n > 0}
            )
        return self._advantages[key]

    def prior(
        self,
        name: tuple,
        tally: Tally,
        option: str,
        base: float,
        alpha: float,
        observed: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
        """Returns (shrinkage target, equivalent alpha) for one option of a decision.

        ``name`` identifies the decision and ``tally`` extracts its competing options
        from a sample. ``observed`` is this patch's (games, wins): when it flatly
        contradicts the carried value (an item was reworked), the past is dropped.
        """
        unit = max(base * (1.0 - base), 1e-9)
        ignorance = unit / max(alpha, 1.0)
        mean, var = 0.0, ignorance

        def measure(row: tuple[float, float] | None, extra: float = 0.0) -> None:
            nonlocal mean, var
            if not row:
                return
            gain = var / (var + unit / row[1] + extra)
            mean += gain * (row[0] - mean)
            var *= 1.0 - gain

        for index in range(len(self.earlier)):
            measure(self._measured(index, name, tally).get(option))
            step = self.season_drift if index in self.season_steps else self.drift
            keep = max(0.0, 1.0 - step**2 / ignorance)
            mean *= keep**0.5
            var = keep * var + (1.0 - keep) * ignorance

        if observed and observed[0] > 0:
            games, wins = observed
            surprise = wins / games - base - mean
            if surprise**2 > self.break_z**2 * (var + unit / games):
                mean, var = 0.0, ignorance

        if self.higher_rank:
            measure(self._measured(-1, name, tally).get(option), self.rank_gap**2)

        return min(max(base + mean, 0.01), 0.99), unit / var

    def path_prior(
        self,
        path: str,
        base: float,
        alpha: float,
        observed: tuple[float, float] | None = None,
        prefix: str | None = None,
    ) -> tuple[float, float]:
        """Prior for an ordered path, against all paths of its depth or a prefix's extensions."""
        depth = path.count("_") + 1

        def tally(sample: dict) -> dict[str, tuple[float, float]]:
            key = (id(sample), depth)
            if key not in self._built:
                self._built[key] = actually_built(sample, depth)
            rows = self._built[key]
            if not prefix:
                return rows
            return {k: v for k, v in rows.items() if k.startswith(prefix + "_")}

        return self.prior(("path", depth, prefix), tally, path, base, alpha, observed)


def build_evidence(
    cfg: dict,
    earlier: Iterable[tuple[str, dict]],
    higher_rank: dict | None,
    patch: str,
) -> CarriedEvidence:
    """Creates the evidence object with the noise levels from config.json.

    ``earlier`` holds (patch, pooled sample), oldest first; ``patch`` is the scored one.
    """
    rows = [(label, sample) for label, sample in earlier if sample]
    seasons = [label.split(".")[0] for label, _sample in rows] + [str(patch).split(".")[0]]
    return CarriedEvidence(
        [sample for _label, sample in rows],
        higher_rank,
        drift=float(cfg.get("carry_drift", 0.006)),
        rank_gap=float(cfg.get("carry_rank_gap", 0.01)),
        season_steps=[i for i in range(len(rows)) if seasons[i] != seasons[i + 1]],
        season_drift=float(cfg.get("carry_season_drift", 0.012)),
    )
