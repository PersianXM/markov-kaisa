"""From Lolalytics-shaped payloads to the exact item set the player gets."""

import contextlib
import io
import unittest
from unittest import mock

from markov.client.itemset import make_itemset
from markov.data.lolalytics import clean_itemsets
from markov.engine import pipeline
from markov.engine.backtest import previous_patches
from markov.engine.carryover import build_evidence
from markov.engine.gem_hunter import rank_gem_cores
from markov.engine.pooling import drop_unsold
from markov.engine.stagewise import joint_finish, live_matchup_branches
from markov.engine.validation import update_blacklist

PATCHES = ["17.2", "17.1", "16.24", "16.23", "16.22", "16.21"]
GOOD, BAD = "3087_3124_3115", "6672_3124_3302"
NAMES = {
    "3087": "Statikk Shiv", "3124": "Guinsoo's Rageblade", "3115": "Nashor's Tooth",
    "6672": "Kraken Slayer", "3302": "Terminus", "3006": "Berserker's Greaves",
    "3020": "Sorcerer's Shoes", "3089": "Rabadon's Deathcap", "3157": "Zhonya's Hourglass",
    "4645": "Shadowflame", "3102": "Banshee's Veil", "1055": "Doran's Blade",
    "1056": "Doran's Ring", "2003": "Health Potion",
}  # fmt: skip
DETAILS = {
    iid: {"name": name, "gold": {"purchasable": True, "total": 3000}, "stats": {}, "from": []}
    for iid, name in NAMES.items()
}
PAGE = "9000,45.00,1055,2003 9000,55.00,1056,2003"


def payload(scale: float = 1.0, good: float = 0.56, bad: float = 0.50) -> dict:
    """The shape of a real response: GOOD wins more, BAD is played more."""

    def row(path, games, wr):
        games = round(games * scale)
        return [path, games, round(games * wr)]

    return {
        "itemSet3": [row(GOOD, 8000, good), row(BAD, 40000, bad)],
        "itemSet5": [
            row(f"{GOOD}_3089_3157", 9000, good + 0.03),
            row(f"{GOOD}_3157_3089", 6000, good - 0.01),
            row(f"{GOOD}_3089_4645", 5000, good + 0.01),
            row(f"{GOOD}_3157_4645", 4000, good - 0.03),
            row(f"{GOOD}_4645_3102", 3000, good - 0.01),
            row(f"{GOOD}_3089_3102", 2500, good - 0.05),
            row(f"{GOOD}_3157_3102", 2000, good - 0.05),
            row(f"{BAD}_3089_3157", 20000, bad),
        ],
        "itemBootSet3": [
            row("3087_3020_3124", 6000, good + 0.02),
            row("3087_3006_3124", 6000, good - 0.02),
        ],
    }


def decide(samples: dict[str, dict], live: str = "17.2", history: list | None = None) -> dict:
    """Runs the real pipeline with only the network and the disk replaced."""

    def fetch(cfg, tier, region):
        return payload() if tier == "emerald" else samples[cfg["patch"]]

    cfg = {
        "champion": "kaisa", "champion_name": "Kai'Sa", "champion_id": 145, "lane": "bottom",
        "tier": "silver", "region": "euw", "pool_region": "all", "prior_tier": "emerald",
        "prior_region": "all", "fallback_prior_region": "all", "build_title": "Markov Kai'Sa",
        "patch": live, "n_min_item1": 100, "n_min_item2": 100, "n_min_core": 100,
        "n_min_item4": 100, "n_min_item5": 100, "n_min_item6": 100, "n_min_start": 100,
    }  # fmt: skip
    stubs = {
        "fetch_itemsets": fetch, "fetch_past_itemsets": fetch, "load_patches": lambda: PATCHES,
        "fetch_champion_page": lambda cfg: PAGE, "fetch_counters": lambda cfg: {},
        "load_champions": lambda: {}, "load_champion_classes": lambda: {},
        "load_item_details": lambda refresh=False: DETAILS,
        "load_history": lambda: history or [], "active_blacklist": lambda *a: set(),
        "fetch_baseline": lambda cfg, html: (0.5, 0.5),
    }  # fmt: skip
    with contextlib.ExitStack() as stack:
        for name, stub in stubs.items():
            stack.enter_context(mock.patch.object(pipeline, name, stub))
        stack.enter_context(
            mock.patch("markov.engine.gem_hunter.fetch_gem_prior", lambda c, f: (f, "x", "all"))
        )
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        decision = pipeline.build_decision(cfg, {int(k): v for k, v in NAMES.items()}, DETAILS)[0]
    decision["cfg"] = cfg
    return decision


class TestInstalledSet(unittest.TestCase):
    def test_the_player_gets_the_best_supported_build_in_buying_order(self):
        decision = decide({patch: payload() for patch in PATCHES})
        blocks = {
            block["type"]: [item["id"] for item in block["items"]]
            for block in make_itemset(decision["cfg"], decision)["blocks"]
        }
        self.assertEqual(
            blocks["Buy order (default)"],
            ["3087", "3020", "3124", "3115", "3089", "3157", "4645"],
        )
        self.assertEqual(blocks["Starting"], ["1056", "2003"])


class TestLateItemsHoldSteady(unittest.TestCase):
    """GOOD_3089_3157 scores best; what happens depends on what was installed before."""

    BEST = ["3089", "3157", "4645"]

    def late(self, finish, core=GOOD, tier="silver", extra=()):
        one, two, three = core.split("_")
        entry = {
            "date": "2026-12-24", "champion": "kaisa", "tier": tier,
            "selection": {"core": core, "buy_order": [one, "3020", two, three, *finish]},
        }  # fmt: skip
        samples = {patch: payload() for patch in PATCHES}
        for sample in samples.values():
            sample["itemSet5"] += [list(row) for row in extra]
        decision = decide(samples, history=[entry])
        self.assertEqual(decision["core"]["path"], GOOD)
        return [row["id"] for row in decision["buy_order"][4:]], decision["context"]["finish_choice"]

    # As good as the best finish within noise, on fewer games.
    TIED = [f"{GOOD}_4645_3089", 700, 413]

    def test_a_tied_finish_is_kept(self):
        late, why = self.late(["4645", "3089", "3157"], extra=[self.TIED])
        self.assertEqual(late[:2], ["4645", "3089"])
        self.assertEqual(why["items45"], "kept_previous_tied")

    def test_without_that_history_the_best_finish_wins(self):
        for change in ({"core": BAD}, {"tier": "gold"}):
            with self.subTest(change):
                late, why = self.late(["4645", "3089", "3157"], extra=[self.TIED], **change)
                self.assertEqual((late, why["items45"]), (self.BEST, "top_u"))

    def test_a_clearly_worse_finish_is_replaced(self):
        late, why = self.late(["3157", "4645", "3089"])
        self.assertEqual(late, self.BEST)
        self.assertEqual(why["items45"], "switched_clear_evidence")

    def test_items_nobody_builds_any_more_are_replaced(self):
        late, _why = self.late(["9998", "9999", "9997"])
        self.assertEqual(late, self.BEST)


class TestSeasonBoundary(unittest.TestCase):
    def test_patches_continue_into_the_previous_season(self):
        self.assertEqual(previous_patches("17.1", 3, PATCHES), ["16.24", "16.23", "16.22"])
        self.assertEqual(previous_patches("17.2", 2, PATCHES), ["17.1", "16.24"])
        # Riot's list may lag behind Lolalytics on patch day.
        self.assertEqual(previous_patches("17.3", 1, PATCHES), ["17.2"])

    def test_first_hours_of_a_season_score_the_last_patch(self):
        samples = {patch: payload() for patch in PATCHES}
        samples["17.1"] = payload(0.001, good=0.30, bad=0.70)
        decision = decide(samples, live="17.1")
        self.assertEqual(decision["context"]["patch"], "16.24")
        self.assertEqual(decision["core"]["path"], GOOD)

    def test_a_thin_first_patch_is_corrected_by_last_season(self):
        samples = {patch: payload() for patch in PATCHES}
        samples["17.1"] = payload(0.02, good=0.49, bad=0.52)
        decision = decide(samples, live="17.1")
        self.assertEqual(decision["context"]["patch"], "17.1")
        self.assertEqual(decision["context"]["carried"]["patches"][-1], "16.24")
        self.assertEqual(decision["core"]["path"], GOOD)

    def test_last_season_counts_for_less_than_last_patch(self):
        def strength(label):
            evidence = build_evidence({}, [(label, payload())], None, "17.2")
            return evidence.path_prior(GOOD, 0.52, 800.0)[1]

        self.assertLess(strength("16.24"), strength("17.1"))

    def test_builds_with_removed_items_are_dropped(self):
        details = {**DETAILS, "3115": {"gold": {"purchasable": False}}}
        left = drop_unsold(payload(), details)
        self.assertEqual([row[0] for row in left["itemSet3"]], [BAD])


class TestSwaps(unittest.TestCase):
    CFG = {"n_min_item4": 50, "n_min_item5": 50, "n_min_item6": 50, "n_min_boots": 50}

    def finish(self, extra: list) -> dict:
        rows = [["1_2_3_3036_10", 9000, 5400], ["1_2_3_10_11", 8000, 4400], *extra]
        return joint_finish({}, {"itemSet5": rows}, {}, "1_2_3", "1_2", 0.5, 0.5, 800, 0.55, self.CFG)

    def test_same_kind_of_item_is_not_offered_as_a_swap(self):
        out = self.finish([["1_2_3_3033_12", 900, 500]])
        self.assertEqual(out["item4"]["id"], "3036")
        self.assertNotIn("3033", [row["id"] for row in out["leftovers"]])
        branches, _ = live_matchup_branches({}, {}, {"3036"}, payload={}, pool=out["counter_pool"])
        self.assertNotIn("3033", [iid for branch in branches for iid in branch["ids"]])

    def test_a_clashing_swap_says_what_to_leave_out(self):
        details = {"3156": {"name": "Maw", "gold": {}}, "6673": {"name": "Shieldbow", "gold": {}}}
        branches, _ = live_matchup_branches(
            {}, {}, {"6673"}, payload={}, item_details=details, pool={"3156": ["6673"]}
        )
        ap = next(branch for branch in branches if branch["key"] == "vs_ap")
        self.assertEqual((ap["ids"], ap["title"]), (["3156"], "Vs AP (instead of Shieldbow)"))

    def test_clearly_losing_swaps_are_hidden(self):
        losing = [["1_2_3_10_3153", 4000, 1600]]
        self.assertNotIn("3153", self.finish(losing)["counter_pool"])
        with mock.patch.dict(self.CFG, {"swap_slack": 1.0}):
            self.assertIn("3153", self.finish(losing)["counter_pool"])


class TestSmallGuards(unittest.TestCase):
    def test_reordered_popular_items_are_not_a_gem(self):
        rows = [["a_b_c", 60000, 30000], ["b_a_c", 1500, 900], ["x_y_z", 1500, 900], ["q_r_s", 60000, 29000]]
        sample = {"itemSet3": rows}
        cfg = {"n_min_core": 100, "gem_count": 2}
        picked = rank_gem_cores(
            sample, sample, 0.5, 0.5, 200, 0.36, cfg, 0, {frozenset("qrs")}, "q"
        )
        self.assertEqual([row[0] for row in picked], ["x_y_z"])

    def test_malformed_rows_are_dropped(self):
        rows = [["a", 10, 5], None, ["b", 10, 11], ["c", None, 1], ["d"]]
        self.assertEqual(clean_itemsets({"itemSet1": rows}), {"itemSet1": [["a", 10, 5]]})

    def test_three_runs_on_one_day_are_not_three_faded_days(self):
        def run(day, verdict="faded"):
            return {
                "date": day, "tier": "silver", "champion": "kaisa", "selection": {"core": "a"},
                "validation": {"status": "compared", "core_verdict": verdict},
            }  # fmt: skip

        with mock.patch("markov.engine.validation.save_blacklist") as save, mock.patch(
            "markov.engine.validation.load_blacklist", return_value={"cores": []}
        ):
            self.assertIsNone(update_blacklist([run("2026-01-01")] * 3, "2026-01-01", "silver", {}))
            mixed = [run("2026-01-01", "stable"), run("2026-01-02", "stable"), run("2026-01-03")]
            self.assertIsNone(update_blacklist(mixed, "2026-01-03", "silver", {}))
            save.assert_not_called()
            days = [run(f"2026-01-0{d}") for d in (1, 2, 3)]
            self.assertIsNotNone(update_blacklist(days, "2026-01-03", "silver", {}))


if __name__ == "__main__":
    unittest.main()
