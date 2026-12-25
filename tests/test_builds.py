"""Unit tests for boots, item 6, item conflicts, counter swaps, and the first hours of a patch."""

import unittest
from unittest import mock

from markov.data.ddragon import is_boots
from markov.engine import pipeline
from markov.engine.backtest import run_backtest
from markov.engine.compat import ItemCompatibility
from markov.engine.evolution import get_adaptive_counter_items
from markov.engine.stagewise import champion_tags, joint_finish, list_boot_candidates
from markov.engine.validation import active_blacklist

CFG = {"n_min_item4": 50, "n_min_item5": 50, "n_min_item6": 50, "n_min_boots": 50}


class TestBoots(unittest.TestCase):
    def test_boots_without_boots_in_the_name(self):
        for boots in ("3047", "3170", "3171", "3174"):
            self.assertTrue(is_boots({}, boots))
        self.assertFalse(is_boots({3031: "Infinity Edge"}, "3031"))

    def test_purchase_orders_of_the_same_boots_are_summed(self):
        payload = {
            "itemBootSet3": [
                ["1_3006_2", 100, 40],  # only this order used to count
                ["1_2_3006", 900, 495],
                ["1_3047_2", 1000, 500],
            ]
        }
        rows = list_boot_candidates({}, payload, "1_2", 0.5, 0.5, 800, 0.55, 50)
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(by_id["3006"]["n"], 1000.0)
        self.assertAlmostEqual(by_id["3006"]["wr"], 0.535)
        self.assertEqual(rows[0]["id"], "3006")


class TestCompatibility(unittest.TestCase):
    def test_learned_and_fixed_conflicts(self):
        data = {
            "itemSet5": [
                ["1_2_3_4_8", 1000, 500],
                ["1_2_3_5_9", 1000, 500],
                ["1_2_3_4_9", 1000, 500],
            ]
        }
        compat = ItemCompatibility([data])
        self.assertFalse(compat.compatible("4", "5"))
        self.assertTrue(compat.compatible("4", "9"))
        self.assertTrue(compat.compatible("4", "unseen"))
        self.assertFalse(compat.compatible("3036", "3033"))

    def test_finish_never_combines_exclusive_items(self):
        # Mortal Reminder (3033) has the best presence, but Lord Dominik's is item 4.
        payload = {
            "itemBootSet3": [["1_2_3006", 5000, 2500]],
            "itemSet5": [
                ["1_2_3_3036_10", 6000, 3300],
                ["1_2_3_10_3036", 3000, 1650],
                ["1_2_3_3033_11", 900, 560],
                ["1_2_3_12_11", 2000, 980],
            ],
        }
        out = joint_finish({}, payload, {}, "1_2_3", "1_2", 0.5, 0.5, 800, 0.55, CFG)
        build = {out[slot]["id"] for slot in ("item4", "item5", "item6")}
        self.assertEqual(len(build), 3)
        self.assertFalse({"3036", "3033"} <= build)

    def test_empty_sample_still_gives_seven_different_items(self):
        out = joint_finish({}, {}, {}, "3157_3089_4645", "3157_3089", 0.5, 0.5, 800, 0.55, CFG)
        build = ["3157", "3089", "4645"] + [
            out[slot]["id"] for slot in ("boots", "item4", "item5", "item6")
        ]
        self.assertEqual(len(set(build)), 7)


class TestCounterSwaps(unittest.TestCase):
    def test_items_out_of_the_shop_are_dropped(self):
        details = {
            "3036": {"gold": {"purchasable": True}},
            "3033": {"gold": {"purchasable": False}},
        }
        self.assertEqual(get_adaptive_counter_items("ad_crit", set(), details)["vs_tanks"], ["3036"])

    def test_measured_items_decide_the_order(self):
        out = get_adaptive_counter_items("ad_crit", {"3036"}, {}, ["3302", "9999", "3036", "3153"])
        self.assertEqual(out["vs_tanks"], ["3302", "3153"])
        self.assertEqual(out["vs_ap"], [])

    def test_riot_class_beats_the_lane_guess(self):
        self.assertEqual(champion_tags(30, "jungle", {30: ["Mage"]}), {"ap_burst"})
        self.assertEqual(champion_tags(30, "middle"), {"ap_burst"})


class TestFreshPatch(unittest.TestCase):
    def load(self, games: dict) -> tuple[dict, tuple]:
        def fetch(cfg, tier, region):
            n = games[cfg["patch"]]
            return {"itemSet1": [["1", n, n / 2]]}

        cfg = {"patch": "16.5", "tier": "silver", "region": "euw", "champion": "kaisa"}
        with mock.patch.object(pipeline, "fetch_itemsets", fetch), mock.patch.object(
            pipeline, "load_patches", lambda: ["16.5", "16.4"]
        ):
            return cfg, pipeline._load_sample(cfg, ["silver", "gold"], "all")

    def test_previous_patch_is_scored_while_the_new_one_is_empty(self):
        cfg, out = self.load({"16.5": 40, "16.4": 50000})
        self.assertEqual(cfg["patch"], "16.4")
        self.assertEqual(out[2], ["silver", "gold"])

    def test_live_patch_is_used_once_it_has_games(self):
        cfg, _out = self.load({"16.5": 5000, "16.4": 50000})
        self.assertEqual(cfg["patch"], "16.5")

    def test_a_thin_rank_uses_the_larger_patch(self):
        self.assertEqual(self.load({"16.5": 900, "16.4": 1500})[0]["patch"], "16.4")
        self.assertEqual(self.load({"16.5": 1500, "16.4": 900})[0]["patch"], "16.5")

    def test_no_games_anywhere_is_an_error(self):
        with self.assertRaises(RuntimeError):
            self.load({"16.5": 0, "16.4": 0})


class TestBacktestReport(unittest.TestCase):
    def test_warmup_feeds_the_pick_and_errors_are_reported(self):
        def sets(good, bad, n=30000.0):
            return {"itemSet3": [["g_o_d", n, n * good], ["b_a_d", n, n * bad]]}

        data = {"1.1": sets(0.54, 0.5), "1.2": sets(0.50, 0.52, 400.0), "1.3": sets(0.54, 0.5)}
        cfg = {"tier": "silver", "region": "euw", "n_min_core": 100, "pool_tier_span": 0}
        fetch = lambda c, tier, region: data[c["patch"]]  # noqa: E731
        out = run_backtest(cfg, fetch, ["1.2", "1.3"], ["1.1"])
        pair = out["pairs"][0]
        self.assertEqual((pair["model_core"], pair["single_core"]), ("g_o_d", "b_a_d"))
        self.assertGreater(out["summary_vs_single"]["edge"], 0.03)
        err = out["prediction_error"]
        self.assertLess(err["carried"], err["single"])


class TestBlacklistScope(unittest.TestCase):
    def test_a_ban_stays_with_its_rank_and_champion(self):
        rows = {
            "cores": [
                {"core": "a", "until": "2099-01-01", "tier": "silver", "champion": "kaisa"},
                {"core": "old", "until": "2099-01-01"},
            ]
        }
        with mock.patch("markov.engine.validation.load_blacklist", return_value=rows):
            self.assertEqual(active_blacklist("2026-01-01", "silver", "kaisa"), {"a", "old"})
            self.assertEqual(active_blacklist("2026-01-01", "gold", "kaisa"), {"old"})


if __name__ == "__main__":
    unittest.main()
