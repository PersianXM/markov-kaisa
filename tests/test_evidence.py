"""Unit tests for depth baselines, tie handling, gem replication, and the backtest."""

import unittest

from markov.engine.aggregation import depth_baseline
from markov.engine.backtest import previous_patches, run_backtest
from markov.engine.evidence import choose_core, core_contenders, local_check
from markov.engine.gem_hunter import rank_gem_cores, score_gem_path
from markov.engine.grid import HYPER_GRID, compute_hyper_grid, select_hyperparams
from markov.engine.math_utils import hierarchical_tilde, score, unknown_utility
from markov.engine.stagewise import joint_finish, list_late_items, rank_paths
from markov.engine.validation import (
    SCORE_VERSION,
    last_selected_core,
    validate_against_previous,
)

CFG = {
    "tier": "silver",
    "region": "euw",
    "pool_region": "all",
    "champion": "kaisa",
    "alpha_rank": 800,
    "lambda_risk": 0.55,
    "n_min_item1": 10,
    "n_min_item2": 10,
    "n_min_core": 100,
    "n_min_item4": 50,
    "n_min_item5": 50,
    "n_min_item6": 50,
    "n_min_boots": 50,
    "min_pick_share_core": 0.0,
}


def sets(depth3: dict[str, tuple[float, float]]) -> dict:
    """Builds a Lolalytics-shaped payload whose only rows are exact 3-item paths."""
    return {"itemSet3": [[path, n, w] for path, (n, w) in depth3.items()]}


def ranked(agg: dict, alpha: float = 800, lam: float = 0.55) -> list:
    base = depth_baseline(agg)
    return rank_paths(agg, base, base, alpha, 100, lam)


class TestDepthBaseline(unittest.TestCase):
    def test_pooled_winrate_and_prefix_filter(self):
        agg = {"1_2": (100.0, 60.0), "1_3": (300.0, 120.0), "9_9": (100.0, 10.0)}
        self.assertAlmostEqual(depth_baseline(agg), 190.0 / 500.0)
        self.assertAlmostEqual(depth_baseline(agg, "1"), 180.0 / 400.0)
        self.assertIsNone(depth_baseline({}))
        self.assertEqual(depth_baseline({}, fallback=0.5), 0.5)

    def test_average_path_has_no_advantage(self):
        # A path exactly at its depth's winrate must score below zero (risk only),
        # however far that depth sits above the champion's overall winrate.
        s = score(5300.0, 10000.0, 0.53, 0.53, 800.0, 100.0)
        self.assertAlmostEqual(s["delta"], 0.0, places=9)
        self.assertLess(s["U"], 0.0)


class TestUnknownUtility(unittest.TestCase):
    def test_unmeasured_choice_is_penalised(self):
        self.assertLess(unknown_utility(0.5, 800.0, 0.55), 0.0)

    def test_fallback_slot_does_not_beat_measured_slot(self):
        # Two 4th items after the core. Item 40 has measured follow-ups that sit
        # slightly below their siblings; item 41 has no 5th-item data at all.
        # Missing data used to count as U = 0 and win. It must not.
        items = {3006: "Berserker's Greaves"}
        core = "1_2_3"
        rank = {
            "itemSet5": [
                [f"{core}_40_50", 3000.0, 1560.0],
                [f"{core}_40_51", 3000.0, 1530.0],
            ],
            "itemSet4": [[f"{core}_41", 6000.0, 3090.0]],
            "itemBootSet3": [["1_3006_2", 5000.0, 2500.0]],
        }
        done = joint_finish(items, rank, {}, core, "1_2", 0.5, 0.5, 800.0, 0.55, CFG)
        self.assertEqual(done["item4"]["id"], "40")
        self.assertFalse(done["item5"].get("fallback"))


class TestHierarchicalPrior(unittest.TestCase):
    def test_only_the_prior_advantage_is_transferred(self):
        # Higher ranks win more with every build. A path that is merely average
        # there (56% vs a 56% baseline) must not lift the estimate in this rank.
        tilde = hierarchical_tilde((500.0, 255.0), (5000.0, 2800.0), 0.51, 800.0, 0.56)
        self.assertAlmostEqual(tilde, 0.51, places=6)
        raw = hierarchical_tilde((500.0, 255.0), (5000.0, 2800.0), 0.51, 800.0)
        self.assertGreater(raw, 0.53)

    def test_late_items_scored_against_siblings(self):
        rank = {"c_a": (4000.0, 2200.0), "c_b": (4000.0, 2000.0)}
        rows = list_late_items(rank, {}, "c", 0.40, 0.40, 800.0, 50.0, set(), 0.55, 5)
        self.assertEqual([row["id"] for row in rows], ["a", "b"])
        self.assertAlmostEqual(rows[0]["base"], 0.525)
        self.assertGreater(rows[0]["U"], 0.0)
        self.assertLess(rows[1]["U"], 0.0)


class TestCoreChoice(unittest.TestCase):
    def setUp(self):
        self.agg = {
            "a_b_c": (50000.0, 25800.0),  # 51.6%
            "a_b_d": (34000.0, 17408.0),  # 51.2%
            "x_b_d": (13600.0, 7250.0),  # 53.3%: clearly ahead
            "x_y_z": (3000.0, 1500.0),
        }

    def test_clear_leader_is_not_tied_with_the_rest(self):
        tier = core_contenders(ranked(self.agg), 0.90)
        self.assertEqual(tier[0]["path"], "x_b_d")
        self.assertTrue(tier[0]["tied"])
        self.assertFalse(any(row["tied"] for row in tier[1:]))

    def test_switches_when_previous_default_is_clearly_behind(self):
        path, _score, _tier, reason = choose_core(ranked(self.agg), "a_b_c", 0.90)
        self.assertEqual(path, "x_b_d")
        self.assertEqual(reason, "switched_clear_evidence")

    def test_keeps_previous_default_when_tied(self):
        agg = {"a_b_c": (9000.0, 4545.0), "a_b_d": (9000.0, 4590.0), "q_q_q": (9000.0, 4300.0)}
        rows = ranked(agg)
        self.assertEqual(rows[0][0], "a_b_d")
        path, _score, tier, reason = choose_core(rows, "a_b_c", 0.90)
        self.assertEqual(path, "a_b_c")
        self.assertEqual(reason, "kept_previous_tied")
        self.assertFalse(next(row for row in tier if row["path"] == "q_q_q")["tied"])

    def test_local_check_flags_contradiction(self):
        pooled = {"wr": 0.533, "base": 0.513}
        agree = sets({"x_b_d": (3400.0, 1774.0), "o_o_o": (30000.0, 15100.0)})
        self.assertEqual(local_check(agree, "x_b_d", pooled)["status"], "consistent")
        clash = sets({"x_b_d": (3400.0, 1500.0), "o_o_o": (30000.0, 15300.0)})
        self.assertEqual(local_check(clash, "x_b_d", pooled)["status"], "differs")
        self.assertIsNone(local_check(None, "x_b_d", pooled))


class TestHyperparameters(unittest.TestCase):
    def test_configured_values_are_never_replaced_by_the_weakest_penalty(self):
        agg = {"a_b_c": (5000.0, 2600.0), "a_b_d": (900.0, 500.0), "o_o_o": (20000.0, 10000.0)}
        base = depth_baseline(agg)
        payload = sets(agg)
        grid = compute_hyper_grid(payload, base, base, CFG)
        self.assertEqual(len(grid), len(HYPER_GRID))
        history = [{"date": "2000-01-01", "tier": "silver", "champion": "kaisa", "grid": grid}]
        alpha, lam, hyper = select_hyperparams(history, "2000-01-02", payload, base, base, CFG, grid)
        self.assertEqual((alpha, lam), (800.0, 0.55))
        self.assertEqual(hyper["status"], "fixed")


class TestGemReplication(unittest.TestCase):
    def setUp(self):
        self.rank = {
            "m_a_i": (60000.0, 30600.0),
            "g_r_1": (1200.0, 660.0),  # 55% here, 56% above: a gem
            "g_h_2": (800.0, 408.0),  # 51% here, 60% above: not this rank's gem
            "g_n_3": (400.0, 240.0),  # 60% here, average above: noise
        }
        self.prior = {
            "m_a_i": (300000.0, 159000.0),
            "g_r_1": (4000.0, 2240.0),
            "g_h_2": (4000.0, 2400.0),
            "g_n_3": (4000.0, 2120.0),
        }
        self.base_rank = depth_baseline(self.rank)
        self.base_prior = depth_baseline(self.prior)

    def gem(self, path):
        return score_gem_path(
            self.rank, self.prior, path, self.base_rank, self.base_prior, 200.0, 0.36, 120.0, 0.95
        )

    def test_gem_must_win_in_both_samples(self):
        self.assertIsNotNone(self.gem("g_r_1"))
        self.assertIsNone(self.gem("g_h_2"))
        self.assertIsNone(self.gem("g_n_3"))

    def test_reported_numbers_are_the_ranks_own(self):
        s = self.gem("g_r_1")
        self.assertAlmostEqual(s["wr"], 0.55)
        self.assertEqual(s["n"], 1200.0)

    def test_slots_are_not_padded_with_unproven_cores(self):
        cfg = {**CFG, "n_min_core": 120.0, "gem_count": 2, "gem_max_pick_share": 0.12}
        picked = rank_gem_cores(
            sets(self.rank), sets(self.prior), 0.5, 0.5, 200.0, 0.36, cfg, 0.0,
            {frozenset(["m", "a", "i"])}, "m",
        )
        self.assertEqual([row[0] for row in picked], ["g_r_1"])


class TestValidationVersion(unittest.TestCase):
    def test_old_scoring_snapshots_are_not_compared(self):
        payload = sets({"a_b_c": (5000.0, 2600.0)})
        previous = {"date": "2000-01-01", "selection": {"core": "a_b_c"}, "scores": {}}
        out = validate_against_previous(previous, payload, 0.5, 0.5, 800.0, CFG, {"core": "a_b_c"})
        self.assertEqual(out["status"], "waiting")
        previous["score_version"] = SCORE_VERSION
        out = validate_against_previous(previous, payload, 0.5, 0.5, 800.0, CFG, {"core": "a_b_c"})
        self.assertEqual(out["status"], "compared")

    def test_last_selected_core_respects_tier_and_champion(self):
        history = [
            {"tier": "silver", "champion": "kaisa", "selection": {"core": "a"}},
            {"tier": "gold", "champion": "kaisa", "selection": {"core": "b"}},
            {"tier": "silver", "champion": "tristana", "selection": {"core": "c"}},
        ]
        self.assertEqual(last_selected_core(history, "silver", "kaisa"), "a")
        self.assertIsNone(last_selected_core(history, "iron", "kaisa"))


class TestBacktest(unittest.TestCase):
    def test_previous_patches(self):
        self.assertEqual(previous_patches("16.22", 3), ["16.21", "16.20", "16.19"])
        self.assertEqual(previous_patches("16.2", 4), ["16.1"])
        self.assertEqual(previous_patches("weird", 2), [])

    def test_model_pick_is_scored_on_the_next_patch(self):
        train = sets({"p_o_p": (50000.0, 25500.0), "b_e_s": (14000.0, 7560.0), "o_o_o": (30000.0, 15000.0)})
        test = sets({"p_o_p": (50000.0, 25400.0), "b_e_s": (14000.0, 7490.0), "o_o_o": (30000.0, 15000.0)})
        data = {"16.1": train, "16.2": test}
        result = run_backtest(CFG, lambda cfg, tier, region: data[cfg["patch"]], ["16.1", "16.2"])
        self.assertEqual(len(result["pairs"]), 1)
        pair = result["pairs"][0]
        self.assertEqual((pair["model_core"], pair["popular_core"]), ("b_e_s", "p_o_p"))
        self.assertAlmostEqual(pair["model"]["wr"], 0.535)
        self.assertGreater(result["summary"]["edge"], 0.0)
        self.assertGreater(result["summary"]["p_model_better"], 0.95)

    def test_missing_patch_is_skipped(self):
        def fetch(cfg, tier, region):
            raise RuntimeError("no data")

        result = run_backtest(CFG, fetch, ["16.1", "16.2"])
        self.assertEqual(result["pairs"], [])
        self.assertIsNone(result["summary"]["edge"])


if __name__ == "__main__":
    unittest.main()
