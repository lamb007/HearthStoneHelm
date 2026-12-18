import json
import shutil
import subprocess
import unittest
from pathlib import Path


class WildPoolTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
    def test_alternating_imported_matches_and_live_snapshots(self):
        project = Path(__file__).resolve().parents[1] / "hearthpilot/exp"
        decks = json.loads((project / "standard-decks-v3722.json").read_bytes())
        output = subprocess.check_output([
            "dotnet", "run", "--project", project, "-c", "Release", "--",
            "wild-pools-verify", decks["防战"],
        ])
        self.assertIn(b"Wild pools OK", output)
