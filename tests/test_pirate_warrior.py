import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class PirateWarriorTests(unittest.TestCase):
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
