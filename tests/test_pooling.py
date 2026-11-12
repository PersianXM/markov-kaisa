"""Unit tests for pooling the scored sample over neighbouring ranks."""

import unittest

from markov.engine.aggregation import actually_built
from markov.engine.backtest import run_backtest
from markov.engine.pooling import (
    disjoint_plus_tier,
    fetch_pooled,
    merge_itemsets,
    pool_tiers_for,
)


class TestPoolTiers(unittest.TestCase):
    def test_chosen_rank_first_then_neighbours(self):
        self.assertEqual(pool_tiers_for("silver"), ["silver", "bronze", "gold"])
        self.assertEqual(pool_tiers_for("iron"), ["iron", "bronze"])
        self.assertEqual(pool_tiers_for("challenger"), ["challenger", "grandmaster"])
        self.assertEqual(
            pool_tiers_for("silver", 2), ["silver", "bronze", "gold", "iron", "platinum"]
        )

    def test_span_zero_and_aggregate_filters_stay_alone(self):
        self.assertEqual(pool_tiers_for("silver", 0), ["silver"])
        self.assertEqual(pool_tiers_for("platinum_plus"), ["platinum_plus"])
        self.assertEqual(pool_tiers_for("all"), ["all"])

    def test_prior_rank_is_kept_out_of_the_pool(self):
        self.assertEqual(pool_tiers_for("emerald", 1, exclude={"diamond"}), ["emerald", "platinum"])
        # excluding the chosen rank itself is ignored
        self.assertEqual(pool_tiers_for("gold", 1, exclude={"gold"}), ["gold", "silver", "platinum"])


class TestMerge(unittest.TestCase):
    def test_games_and_wins_are_summed_per_path(self):
        a = {"itemSet3": [["1_2_3", 100, 55], ["1_2_4", 10, 4]], "itemBootSet3": [["1_9_2", 5, 2]]}
        b = {"itemSet3": [["1_2_3", 300, 150]], "itemSet4": [["1_2_3_7", 40, 30]]}
        merged = merge_itemsets([a, b])
        agg3 = actually_built(merged, 3)
        self.assertEqual(agg3["1_2_3"], (440.0, 235.0))  # 100 + 300 + the deeper 40
        self.assertEqual(agg3["1_2_4"], (10.0, 4.0))
        self.assertEqual(actually_built(merged, 3, boot=True)["1_9_2"], (5.0, 2.0))

    def test_fetch_pooled_skips_a_missing_neighbour_but_needs_the_chosen_rank(self):
        data = {"silver": {"itemSet3": [["1_2_3", 100, 55]]}, "gold": {"itemSet3": [["1_2_3", 50, 20]]}}

        def fetch(cfg, tier, region):
            return data[tier]

        merged, own, used = fetch_pooled({}, fetch, ["silver", "bronze", "gold"], "all")
        self.assertEqual(used, ["silver", "gold"])
        self.assertIs(own, data["silver"])
        self.assertEqual(actually_built(merged, 3)["1_2_3"], (150.0, 75.0))
        with self.assertRaises(KeyError):
            fetch_pooled({}, fetch, ["iron", "bronze"], "all")


class TestReplicationSample(unittest.TestCase):
    def test_configured_sample_kept_when_already_disjoint(self):
        self.assertEqual(
            disjoint_plus_tier(["silver", "bronze", "gold"], "platinum_plus"),
            ("platinum_plus", True),
        )

    def test_moves_above_the_pool_when_it_would_overlap(self):
        self.assertEqual(
            disjoint_plus_tier(["gold", "silver", "platinum"], "platinum_plus"),
            ("emerald_plus", True),
        )
        self.assertEqual(
            disjoint_plus_tier(["emerald", "platinum"], "platinum_plus"), ("diamond_plus", True)
        )

    def test_reports_when_nothing_is_disjoint(self):
        self.assertEqual(
            disjoint_plus_tier(["master", "diamond", "grandmaster"], "platinum_plus"),
            ("platinum_plus", False),
        )
        self.assertEqual(disjoint_plus_tier(["all"], "platinum_plus"), ("platinum_plus", False))


class TestBacktestUsesPool(unittest.TestCase):
    def test_picks_on_the_pool_and_scores_on_the_chosen_rank_alone(self):
        cfg = {
            "tier": "silver", "region": "euw", "pool_region": "all", "champion": "kaisa",
            "alpha_rank": 800, "lambda_risk": 0.55, "n_min_core": 100, "min_pick_share_core": 0.0,
        }
        # Silver alone cannot see that b_e_s is ahead on patch 1; the neighbours can.
        silver_1 = {"itemSet3": [["p_o_p", 20000, 10200], ["b_e_s", 300, 150], ["o_o_o", 9000, 4500]]}
        gold_1 = {"itemSet3": [["p_o_p", 30000, 15300], ["b_e_s", 14000, 7700], ["o_o_o", 9000, 4500]]}
        silver_2 = {"itemSet3": [["p_o_p", 20000, 10200], ["b_e_s", 5000, 2700], ["o_o_o", 9000, 4500]]}
        data = {
            ("1.1", "silver"): silver_1, ("1.1", "gold"): gold_1,
            ("1.2", "silver"): silver_2, ("1.2", "gold"): gold_1,
        }
        result = run_backtest(cfg, lambda c, tier, region: data[(c["patch"], tier)], ["1.1", "1.2"])
        pair = result["pairs"][0]
        self.assertEqual(result["pool_tiers"], ["silver", "bronze", "gold"])
        self.assertEqual(pair["model_core"], "b_e_s")
        self.assertEqual(pair["model"]["n"], 5000.0)  # Silver alone on the next patch
        self.assertAlmostEqual(pair["model"]["wr"], 0.54)


if __name__ == "__main__":
    unittest.main()
