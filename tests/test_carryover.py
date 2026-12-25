"""Unit tests for evidence carried over from earlier patches and the higher rank."""

import unittest

from markov.engine.carryover import CarriedEvidence
from markov.engine.math_utils import score_path
from markov.engine.pooling import fetch_earlier, shares_games
from markov.engine.stagewise import rank_paths


def sample(good_wr: float, games: float = 40000.0) -> dict:
    """Two equally popular cores; ``g_o_d`` wins ``good_wr``, the other 50%."""
    return {"itemSet3": [["g_o_d", games, games * good_wr], ["b_a_d", games, games * 0.5]]}


class TestCarriedEvidence(unittest.TestCase):
    def test_without_past_it_is_plain_shrinkage(self):
        agg = {"g_o_d": (500.0, 280.0), "b_a_d": (500.0, 250.0)}
        plain = score_path(agg, "g_o_d", 0.53, 0.53, 800.0, 100, 0.55)
        carried = score_path(agg, "g_o_d", 0.53, 0.53, 800.0, 100, 0.55, CarriedEvidence())
        self.assertAlmostEqual(plain["U"], carried["U"])

    def test_past_patches_move_the_centre_and_add_weight(self):
        evidence = CarriedEvidence([sample(0.54), sample(0.54)])
        centre, strength = evidence.path_prior("g_o_d", 0.52, 800.0)
        self.assertGreater(centre, 0.53)  # measured advantage is +2 points
        self.assertLess(centre, 0.54)
        self.assertGreater(strength, 800.0)

    def test_drift_caps_how_much_the_past_is_worth(self):
        evidence = CarriedEvidence([sample(0.54, 1e9)] * 6, drift=0.006)
        _centre, strength = evidence.path_prior("g_o_d", 0.52, 800.0)
        self.assertLess(strength, 0.25 / 0.006**2 * 1.01)

    def test_a_reworked_item_drops_the_past(self):
        evidence = CarriedEvidence([sample(0.56)] * 3)
        base = 0.50
        kept, _ = evidence.path_prior("g_o_d", base, 800.0, (20000.0, 20000.0 * 0.525))
        self.assertGreater(kept, base + 0.015)
        dropped, strength = evidence.path_prior("g_o_d", base, 800.0, (20000.0, 20000.0 * 0.45))
        self.assertAlmostEqual(dropped, base)
        self.assertAlmostEqual(strength, 800.0)

    def test_unknown_path_falls_back_to_no_advantage(self):
        centre, strength = CarriedEvidence([sample(0.56)]).path_prior("n_e_w", 0.5, 800.0)
        self.assertAlmostEqual(centre, 0.5)
        self.assertAlmostEqual(strength, 800.0)

    def test_early_patch_noise_no_longer_decides_the_ranking(self):
        # 300 lucky games for the worse core on a fresh patch.
        fresh = {"g_o_d": (300.0, 150.0), "b_a_d": (300.0, 168.0)}
        evidence = CarriedEvidence([sample(0.54)] * 3)
        alone = rank_paths(fresh, 0.53, 0.53, 800.0, 100)
        carried = rank_paths(fresh, 0.53, 0.53, 800.0, 100, evidence=evidence)
        self.assertEqual(alone[0][0], "b_a_d")
        self.assertEqual(carried[0][0], "g_o_d")

    def test_higher_rank_counts_as_one_noisy_measurement(self):
        centre, strength = CarriedEvidence(higher_rank=sample(0.56, 1e9)).path_prior(
            "g_o_d", 0.5, 800.0
        )
        self.assertTrue(0.51 < centre < 0.53)
        self.assertLess(strength, 800.0 + 0.25 / 0.01**2 * 1.01)


class TestPoolingHelpers(unittest.TestCase):
    def test_overlapping_filters_are_detected(self):
        self.assertFalse(shares_games(["silver", "bronze", "gold"], "emerald"))
        self.assertTrue(shares_games(["platinum_plus"], "diamond"))
        self.assertTrue(shares_games(["all"], "all"))
        self.assertTrue(shares_games(["silver"], "all"))
        self.assertFalse(shares_games(["silver"], "emerald_plus"))

    def test_missing_patch_and_neighbour_are_skipped(self):
        def fetch(cfg, tier, region):
            if cfg["patch"] == "1.1" or tier == "gold":
                raise RuntimeError("no data")
            return sample(0.5, 100.0)

        out = fetch_earlier({}, fetch, ["silver", "gold"], "all", ["1.1", "1.2"])
        self.assertEqual([patch for patch, _ in out], ["1.2"])


if __name__ == "__main__":
    unittest.main()
