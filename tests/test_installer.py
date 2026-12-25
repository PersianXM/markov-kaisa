"""Unit tests for writing the client's ItemSets.json without losing the player's own sets."""

import json
import tempfile
import unittest
from pathlib import Path

from markov.client import installer


class TestInstaller(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.index = root / "Config" / "ItemSets.json"
        self.index.parent.mkdir()
        self.cfg = {
            "itemsets_index": str(self.index),
            "itemset_dir": str(root / "Recommended"),
            "itemset_filename": "RIOT_ItemSet_Markov.json",
        }
        self.mine = {"uid": "mine", "title": "My own set", "blocks": []}

    def write(self, text: str) -> None:
        self.index.write_text(text, encoding="utf-8")

    def sets(self, path: Path | None = None) -> list[str]:
        data = json.loads((path or self.index).read_text(encoding="utf-8"))
        return [row["uid"] for row in data["itemSets"]]

    def test_own_sets_and_account_survive(self):
        self.write(json.dumps({"accountId": 7, "itemSets": [self.mine], "timestamp": 1}))
        installer.install_itemset(self.cfg, {"uid": "m", "title": "Markov"})
        installer.install_itemset(self.cfg, {"uid": "m", "title": "Markov"})
        self.assertEqual(self.sets(), ["mine", "m"])
        self.assertEqual(json.loads(self.index.read_text(encoding="utf-8"))["accountId"], 7)

    def test_backup_is_the_state_before_the_run(self):
        self.write(json.dumps({"accountId": 7, "itemSets": [self.mine]}))
        installer.install_itemset(self.cfg, {"uid": "m", "title": "Markov"})
        installer.install_itemset(self.cfg, {"uid": "g", "title": "Gem"}, filename="gem.json")
        installer.drop_itemsets(self.cfg, {"g"})
        self.assertEqual(self.sets(self.index.with_suffix(".json.bak")), ["mine"])
        self.assertEqual(self.sets(), ["mine", "m"])

    def test_same_title_on_another_champion_is_kept(self):
        installer.upsert_client_index(self.cfg, {"uid": "kaisa", "title": "Gem Hunter 53%"})
        installer.upsert_client_index(self.cfg, {"uid": "jinx", "title": "Gem Hunter 53%"})
        self.assertEqual(self.sets(), ["kaisa", "jinx"])

    def test_unreadable_index_is_never_overwritten(self):
        broken = '{"accountId": 7, "itemSets": [{"uid": "mi'
        self.write(broken)
        with self.assertRaises(RuntimeError):
            installer.install_itemset(self.cfg, {"uid": "m", "title": "Markov"})
        self.assertEqual(self.index.read_text(encoding="utf-8"), broken)

    def test_byte_order_mark_is_accepted(self):
        self.index.write_bytes(b"\xef\xbb\xbf" + json.dumps({"itemSets": [self.mine]}).encode())
        installer.install_itemset(self.cfg, {"uid": "m", "title": "Markov"})
        self.assertEqual(self.sets(), ["mine", "m"])


if __name__ == "__main__":
    unittest.main()
