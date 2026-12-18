import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class PirateWarriorTests(unittest.TestCase):
    def test_original_and_exported_pirate_lists_survive_library_roundtrip_and_mirrors(self):
        with tempfile.TemporaryDirectory() as output:
            subprocess.run([sys.executable, wild_scan.ROOT / "scripts/wild_verify.py",
                            "海盗战", "--out", output], check=True)
            data = json.loads((Path(output) / "diagnostics.json").read_bytes())
            checks = json.loads((Path(output) / "verification.json").read_bytes())
        self.assertEqual((data["build"], data["engine"]), ("260747", "black-empire"))
        pirate = data["decks"]["海盗战"]
        self.assertEqual((pirate["format"], pirate["hero_dbf_id"]), (1, 7))
        self.assertEqual((pirate["side"], pirate["owners"]), ([], []))
        self.assertCountEqual(pirate["main"], [
            40465, 125803, 126002, 127019, 2043, 55401, 56100, 78142, 87317,
            92340, 103548, 107181, 127014, 127015, 127016, 127017, 127099,
        ])
        self.assertEqual(checks["海盗战"]["library"], ["原码", "导出文本", "复制再导入"])
        self.assertCountEqual([game["seat"] for game in checks["海盗战"]["mirror"]], [1, 2])

    def test_card_interactions_and_wild_mirror(self):
        project = wild_scan.ROOT / "hearthpilot/exp"
        code = wild_scan.read_decks(wild_scan.ROOT / "docs/kykz_info.md")["海盗战"]
        run = ["dotnet", "run", "--project", project, "-c", "Release"]
        subprocess.run([*run, "--", "pirate-warrior-verify"], check=True)
        with tempfile.TemporaryDirectory() as output:
            subprocess.run([*run, "--no-build", "--", "1", "1", output,
                            "--match-mode", "wild", "--deck", code], check=True)
            report = json.loads((Path(output) / "report.json").read_bytes())
        self.assertEqual(report["MatchMode"], "Wild")
        self.assertEqual(report["RejectedDecks"], [])
        self.assertEqual(len(report["ImportedDecks"][0]["Main"]), 30)
        self.assertEqual({game["Seat"] for game in report["DuelGames"]}, {1, 2})
        self.assertTrue(all(game["Turns"] > 0 for game in report["DuelGames"]))
