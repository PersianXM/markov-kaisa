"""Which items can share a build, learned from the builds people actually finish."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Iterable

from markov.engine.aggregation import max_set_depth

# Item groups the shop refuses to combine. Only a safety net for pairs too rare to
# show up in the data.
EXCLUSIVE_GROUPS = (
    frozenset({"3033", "3036", "3135", "3137", "3302", "6694"}),  # % penetration
    frozenset({"3053", "3156", "6673"}),  # Lifeline
)


class ItemCompatibility:
    """Flags pairs that almost never appear together although both are common.

    That covers items the shop makes mutually exclusive and combinations nobody
    builds, such as Infinity Edge with Rabadon's Deathcap.
    """

    def __init__(
        self,
        samples: Iterable[dict],
        min_expected: float = 40.0,
        min_ratio: float = 0.05,
    ) -> None:
        self.min_expected = min_expected
        self.min_ratio = min_ratio
        self.total = 0.0
        self.single: Counter[str] = Counter()
        self.pairs: Counter[tuple[str, str]] = Counter()
        for sample in samples:
            for row in (sample or {}).get(f"itemSet{max_set_depth(sample or {})}", []):
                games = float(row[1])
                ids = sorted(set(str(row[0]).split("_")))
                self.total += games
                for iid in ids:
                    self.single[iid] += games
                for pair in combinations(ids, 2):
                    self.pairs[pair] += games

    def compatible(self, a: str, b: str) -> bool:
        """False when the two items exclude each other."""
        if a == b:
            return False
        if any(a in group and b in group for group in EXCLUSIVE_GROUPS):
            return False
        if self.total <= 0:
            return True
        expected = self.single[a] * self.single[b] / self.total
        if expected < self.min_expected:
            return True
        return self.pairs[tuple(sorted((a, b)))] >= self.min_ratio * expected

    def fits(self, item: str, owned: Iterable[str]) -> bool:
        """True when ``item`` can join every item in ``owned``."""
        return all(self.compatible(item, other) for other in owned)
