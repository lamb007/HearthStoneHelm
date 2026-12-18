import base64
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan as ws, wild_verify
from hslegend.adapters.hearthpilot.diagnostics import diagnose


class WildScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    @unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
    def test_bundled_client_catalog_works_offline(self):
        subprocess.run([sys.executable, ws.ROOT / "scripts/wild_scan.py",
                        "--cards", ws.ROOT / "arriver/cards.json",
                        "--out", self.root], check=True)
        self.assertIn("260747", (self.root / "report.md").read_text(encoding="utf-8"))
        data = json.loads((self.root / "diagnostics.json").read_bytes())
        samples = ws.read_decks(ws.ROOT / "docs/kykz_info.md")
        self.assertEqual(len(data["decks"]), 25)
        self.assertEqual(wild_verify.acceptance_errors(data, samples), [])
        bands = [row for row in data["decks"].values() if 90749 in row["main"]]
        self.assertEqual(len(bands), 11)
        for row in bands:
            self.assertNotIn("ETC_080", {gap["card_id"] for gap in row["missing"]})
        self.assertEqual(data, diagnose(samples))
        for row in data["decks"].values():
            if row["missing"]:
                self.assertFalse(row["ok"])

    @unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
    def test_diagnostics_keep_all_gaps_after_hero_error(self):
        # Hero 9999999. Main 56057, 530. Side 56057, 9999997. Both owned by 9999998.
        code = "AAEBAf+s4gQC+bUDkgQAAAEC+bUD/qziBP2s4gT+rOIEAAA="
        decks = self.root / "decks.md"
        decks.write_text(f"### 甲\n{code}\n### 乙\n{code}\n### 坏码\ninvalid", encoding="utf-8")
        subprocess.run([sys.executable, ws.ROOT / "scripts/wild_scan.py",
                        "--decks", decks, "--out", self.root], check=True)
        data = json.loads((self.root / "diagnostics.json").read_bytes())
        self.assertEqual(data["decks"]["坏码"]["reason"], "invalid_code")
        row = data["decks"]["甲"]
        self.assertFalse(row["ok"])
        self.assertEqual(row["reason"], "unknown_hero")
        self.assertIn("9999999", row["error"])
        self.assertEqual(row["missing"], data["missing"])
        self.assertEqual({m["dbf_id"]: m["status"] for m in data["missing"]},
                         {530: "效果未实现", 56057: "引擎未收录", 9999997: "资料缺失", 9999998: "资料缺失"})
        self.assertEqual(len(row["missing"]), 4)
        card = row["missing"][0]
        self.assertEqual((card["name"], card["card_id"], card["decks"], card["count"]),
                         ("船长的鹦鹉", "NEW1_016", ["甲", "乙"], 2))
        self.assertIn("海盗", card["text"])

    def test_refresh_rejects_unverified_mirror_and_preserves_cache(self):
        path = self.root / "cards.json"
        shutil.copyfile(ws.ROOT / "arriver/cards.json", path)
        bad = self.root / "unverified.json"
        bad.write_bytes(b"[]")
        result = subprocess.run([sys.executable, ws.ROOT / "scripts/wild_scan.py", "--cards", path,
                                 "--refresh-cards", "--cards-only", "--out", self.root],
                                env=dict(os.environ, HS_JSON_URL=bad.as_uri(), PYTHONUTF8="1"),
                                capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("260747", result.stderr.decode("utf-8"))
        self.assertEqual(path.read_bytes(), (ws.ROOT / "arriver/cards.json").read_bytes())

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

    def test_fixed_cohort_only_excludes_hoggar_even_after_other_rejections(self):
        cards = {i: dict(id=str(i), name=str(i), set="LOE", cardClass="PRIEST")
                 for i in range(1, 5)}
        good = dict(Main=[1], Side=[], Owners=[], Error=None)
        rows = dict.fromkeys(ws.read_decks(ws.ROOT / "docs/kykz_info.md"), good)
        rows["暗牧"] = dict(good, Main=[], Error="套牌代码无效")
        rows["奥丁战"] = dict(good, Error="illegal deck")
        rows["脏牧"] = dict(Main=[2, 2], Side=[2, 3], Owners=[1], Error="rejected")
        rows["宇宙战"] = dict(Main=[1], Side=[3], Owners=[2], Error="rejected")
        rows["霍格宇宙战"] = dict(Main=[2, 4], Side=[], Owners=[], Error="rejected")
        ws.report(self.root, cards, {1, 2, 4}, {1: True, 2: None, 3: None, 4: False},
                  rows, "test", set())
        md = (self.root / "report.md").read_text(encoding="utf-8")
        self.assertIn("|全部样本|20/25|80.0%|3|1|", md)
        self.assertIn("|目标套牌|20/24|83.3%|2|1|", md)
        self.assertIn("|总体|3|1|1|1|33.3%|", md)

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
        self.assertEqual(len(decks), 52)
        # Same cards in both formats exercise the production importer's two branches.
        code = bytearray(base64.b64decode(decks["防战"]))
        code[2] = 1
        decks["wild"] = base64.b64encode(code).decode()
        decks["bad"] = "invalid"
        decks["粘贴"] = "### 防战\n# 牌表\n" + decks["防战"]
        decks["禁牌"] = "AAEBAf0GBq3ZB9CeBsODB9vgB6D2B+35BwzTngbXlweEmQeirQekrQeorQf2wQeB9geK9geN9gfp+Qfr+QcAAA=="
        decks["备牌"] = "AAEBAf0GAf3EBQAAAQGt2Qf9xAUAAA=="
        decks["谜题版"] = "AAEBAa0GAeWjBgAA"
        results = diagnose(decks)["decks"]
        self.assertEqual(results["粘贴"]["code"], decks["防战"])
        self.assertEqual(results["wild"]["format"], 1)
        self.assertEqual(results["防战"]["format"], 2)
        self.assertEqual(results.pop("bad")["reason"], "invalid_code")
        self.assertIn("BOT_558_puzzle", results.pop("谜题版")["error"])
        for name in ("克苏恩术", "兆示术", "禁牌", "备牌"):
            rejected = results.pop(name)
            self.assertFalse(rejected["ok"])
            self.assertIn("JAIL_509", rejected["error"])
        self.assertEqual({k: v["error"] for k, v in results.items() if not v["ok"]}, {})
