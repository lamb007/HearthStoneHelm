import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class WildTrainingDecksTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.command = [sys.executable, wild_scan.ROOT / "scripts/wild_decks.py", "--out", self.out]

    def test_native_deck_map_preserves_all_originals_in_order(self):
        subprocess.run(self.command, check=True)
        decks = (self.out / "decks.json").read_bytes()
        expected = wild_scan.read_decks(wild_scan.SAMPLES)
        del expected["霍格宇宙战"]
        self.assertEqual(list(json.loads(decks).items()), list(expected.items()))
        # Original #20 codes in #72 order, UTF-8 and LF on every platform.
        digest = "ef1ec37735a12072bf1124824ff55a172a676b6e253f645f298b62d5108d044b"
        self.assertEqual(hashlib.sha256(decks).hexdigest(), digest)
        report = json.loads((self.out / "manifest.json").read_bytes())
        self.assertEqual(report["decks_sha256"], digest)
        self.assertEqual(report["patch_sha256"],
                         hashlib.sha256((wild_scan.ROOT / "patches/wild.patch").read_bytes()).hexdigest())
        self.assertEqual((report["build"], report["engine"], report["match_mode"]),
                         ("260747", "black-empire", "wild"))
        rows = report["decks"]
        self.assertEqual(list(rows), list(expected))
        self.assertEqual(len({deck["class"] for deck in rows.values()}), 9)
        self.assertEqual(rows["弃牌术"]["hero_dbf_id"], 107750)
        self.assertEqual(sum(card["qty"] for card in rows["暗牧"]["main"]), 30)
        self.assertEqual(sum(card["qty"] for card in rows["脏牧"]["main"]), 20)
        self.assertEqual([(card["dbf_id"], card["owner"]) for card in rows["宇宙战"]["side"]],
                         [(75631, 90749), (101367, 90749), (102225, 90749),
                          (104949, 102983), (104951, 102983), (110446, 102983)])
        excluded = report["excluded"]["霍格宇宙战"]
        self.assertEqual(len(excluded["missing"]), 6)
        self.assertEqual(excluded["band_manager_cards"], 0)
        subprocess.run(self.command, check=True)
        self.assertEqual((self.out / "decks.json").read_bytes(), decks)
        self.assertEqual(json.loads((self.out / "manifest.json").read_bytes()), report)

    def reject(self, samples):
        path = self.out / "samples.md"
        path.write_text("".join(f"### {name}\n{code}\n" for name, code in samples.items()), encoding="utf-8")
        run = subprocess.run([*self.command, "--samples", path], capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertFalse((self.out / "decks.json").exists())
        return run.stderr

    def test_each_failed_import_reports_deck_and_cause_without_publishing_a_partial_pool(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        samples["暗牧"] = "invalid"
        samples["宇宙战"] = samples["霍格宇宙战"]
        samples["无限火球"] = "AAEBAa0GAeWjBgAA"  # BOT_558_puzzle
        error = self.reject(samples)
        self.assertRegex(error, "暗牧.*invalid_code")
        self.assertRegex(error, "宇宙战.*missing_cards.*55414")
        self.assertRegex(error, "无限火球.*invalid_deck.*BOT_558_puzzle")

    def test_missing_target_is_named_and_other_import_errors_are_still_visible(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        del samples["弃牌术"]
        samples["圣契骑"] = "invalid"
        error = self.reject(samples)
        self.assertIn("弃牌术", error)
        self.assertRegex(error, "圣契骑.*invalid_code")

    def test_reordering_targets_cannot_change_the_seed_schedule(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        samples["暗牧"] = samples.pop("暗牧")
        self.assertRegex(self.reject(samples), "顺序.*暗牧")
