import base64
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan as ws


class WildScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_scope(self):
        card = dict(collectible=True, id="LOE_011", set="LOE")
        self.assertTrue(ws.wild(card))
        self.assertFalse(ws.wild(dict(card, collectible=False)))
        self.assertFalse(ws.wild(dict(card, id="JAIL_509")))
        for group in ("VANILLA", "CORE_HIDDEN", "HERO_SKINS"):
            self.assertFalse(ws.wild(dict(card, set=group)))

    def test_cache_rejects_wrong_build(self):
        path = self.root / "cards.json"
        path.write_bytes(b"[]")
        with self.assertRaises(ValueError):
            ws.catalog(path)

    def test_input_preserves_invalid_samples(self):
        path = self.root / "decks.md"
        path.write_text("# 标题\n###甲\nAAA\n### 乙\n", encoding="utf-8")
        self.assertEqual(ws.read_decks(path), {"甲": "AAA", "乙": ""})
        path.write_text("###甲\nAAA\n### 甲\nBBB", encoding="utf-8")
        with self.assertRaises(ValueError):
            ws.read_decks(path)

    def test_priorities_sideboards_and_unknowns(self):
        cards = {i: dict(id=str(i), name=str(i), set="LOE", cardClass="PRIEST")
                 for i in range(1, 4)}
        cards[2]["classes"] = ["MAGE", "PRIEST"]
        support = {1: None, 2: True, 3: False, 4: None}
        a = dict(Main=[1, 1], Side=[4], Owners=[1], Error="rejected")
        b = dict(Main=[2], Side=[3], Owners=[2], Error="rejected")
        ws.report(self.root, cards, set(cards), support, {"甲": a, "乙": a, "丙": b}, "test", {"丙"})
        with (self.root / "missing.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["状态"] for r in rows], ["效果未实现", "引擎未收录", "资料缺失"])
        self.assertEqual(rows[1]["套牌数"], "2")
        md = (self.root / "report.md").read_text(encoding="utf-8")
        self.assertIn("|总体|3|1|1|1|33.3%|", md)
        self.assertIn("|MAGE|1|1|0|0|100.0%|", md)
        self.assertIn("|甲|1|1|", md)

    @unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
    def test_engine_import(self):
        decks = json.loads((ws.ROOT / "hearthpilot/exp/standard-decks-v3722.json").read_bytes())
        # Same cards in both formats exercise the production importer's two branches.
        code = bytearray(base64.b64decode(decks["防战"]))
        code[2] = 1
        decks["wild"] = base64.b64encode(code).decode()
        decks["bad"] = "invalid"
        support, results, _ = ws.scan({2883, 53756, 71781}, decks)
        self.assertTrue(support[2883])
        self.assertFalse(support[53756])
        self.assertIsNone(support[71781])
        self.assertTrue(results.pop("bad")["Error"])
        self.assertEqual({k: v["Error"] for k, v in results.items() if v["Error"]}, {})
