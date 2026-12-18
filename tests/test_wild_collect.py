import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIRATE = "AAEBAQcEkbwC69YHstgHq+AHDfsP6bADpLYDvuIElaoFtNEF/KgGrcUGpuAHp+AHqOAHqeAH++AHAAA="


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class WildCollectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def collect(self, *args, expected=0):
        proc = subprocess.run([sys.executable, ROOT / "scripts/wild_collect.py", "--out", self.out, *args],
                              capture_output=True, encoding="utf-8", timeout=180)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return (json.loads((self.out / "train.json").read_bytes()),
                json.loads((self.out / "report.json").read_bytes()))

    def test_only_simulated_decks_exported_and_all_import_gaps_reported(self):
        batch = self.out / "sample.md"
        batch.write_text("### 缺牌\nAAEBAf+s4gQC+bUDkgQAAAEC+bUD/qziBP2s4gT+rOIEAAA=\n"
                         f"### 同套\n{PIRATE}\n### 损坏\ninvalid", encoding="utf-8")
        decks, report = self.collect("--deck", "海盗战", PIRATE, "--batch", batch)
        self.assertEqual(decks, {"海盗战": PIRATE})
        self.assertEqual(report["accepted"], ["海盗战"])
        mirror = report["decks"]["海盗战"]["mirror"]
        self.assertCountEqual([(game["seed"], game["seat"]) for game in mirror], [(42, 1), (42, 2)])
        self.assertTrue(all(game["turns"] > 0 for game in mirror))
        self.assertEqual(report["decks"]["海盗战"]["sources"], [
            {"name": "海盗战", "source": "manual"}, {"name": "同套", "source": str(batch)}])
        self.assertEqual(report["rejected"]["损坏"], "invalid_code")
        self.assertEqual(report["rejected"]["缺牌"], "unknown_hero")
        self.assertEqual({m["dbf_id"] for m in report["missing"]}, {530, 56057, 9999997, 9999998})

    def test_partial_public_source_preserves_success_and_reports_unavailable_detail(self):
        index = ROOT / "tests/fixtures/wild/index.html"
        decks, report = self.collect("--public", index, expected=1)
        name = "Pirate Warrior – Wild"
        self.assertEqual(decks, {name: PIRATE})
        self.assertEqual(report["decks"][name]["sources"],
                         [{"name": name, "source": index.with_name("deck.html").as_uri()}])
        self.assertEqual(list(report["source_errors"]), [index.with_name("missing.html").as_uri()])

    def test_incomplete_games_do_not_enter_training(self):
        decks, report = self.collect("--deck", "海盗战", PIRATE, "--max-steps", "1")
        self.assertEqual(decks, {})
        self.assertEqual(report["rejected"], {"海盗战": "simulation_failed"})
        self.assertIn("max_steps", report["decks"]["海盗战"]["error"])

    def test_filter_json_batch_even_if_another_source_fails(self):
        batch = self.out / "batch.json"
        batch.write_text(json.dumps({"排除": PIRATE, "保留": "broken"}), encoding="utf-8")
        broken = self.out / "bad.json"
        broken.write_text("[]", encoding="utf-8")
        decks, report = self.collect("--batch", batch, "--batch", broken, "--only", "保留", expected=1)
        self.assertEqual(decks, {})
        self.assertEqual(report["rejected"], {"保留": "invalid_code"})
        self.assertNotIn("排除", report["decks"])
        self.assertIn(str(broken), report["source_errors"])
