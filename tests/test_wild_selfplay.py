import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

EXP = Path(__file__).resolve().parents[1] / "hearthpilot/exp"


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class WildSelfPlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["dotnet", "build", EXP, "-c", "Release"], check=True)
        cls.worker = EXP / "bin/Release/net10.0/Experiment.dll"
        cls.deck = json.loads((EXP / "standard-decks-v3722.json").read_bytes())["防战"]

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.decks = Path(folder.name) / "decks.json"
        self.output = Path(folder.name) / "games.jsonl"

    def play(self, decks, *args, seed=42):
        self.decks.write_text(json.dumps(decks), encoding="utf-8")
        return subprocess.run([
            "dotnet", self.worker, "wild-selfplay", f"decks={self.decks}",
            f"first={seed}", "seeds=1", f"out={self.output}", *args,
        ], capture_output=True, encoding="utf-8", timeout=60)

    def test_dark_wispers_buffs_the_chosen_minion_without_aborting_the_game(self):
        decks = json.loads((EXP / "standard-decks-v3722.json").read_bytes())
        pair = {name: decks[name] for name in ("麦琳瑟拉德", "任务牧")}
        result = self.play(pair, seed=103336)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["games"], 2)

    def test_cpu_mirror_produces_trainable_wild_games_from_a_standard_code(self):
        result = self.play({"mirror": self.deck})
        self.assertEqual(result.returncode, 0, result.stderr)
        sys.path.insert(0, str(EXP))
        self.addCleanup(sys.path.remove, str(EXP))
        from train_autostone import read_games, encode_trajectory

        games = list(read_games([self.output]))
        self.assertCountEqual([g["Seat"] for g in games], [1, 2])
        for game in games:
            self.assertEqual((game["MatchMode"], game["CardBuild"], game["Seed"]), ("wild", "260747", 42))
            self.assertEqual((game["PrimaryCode"], game["OpponentCode"]), (self.deck, self.deck))
            self.assertEqual({s["Seat"] for s in game["Steps"]}, {1, 2})
            for step in game["Steps"]:
                self.assertIn(step["ChosenIdx"], range(len(step["Actions"])))
            args = SimpleNamespace(in_turn_vf_weight=1, turn0_weight=1)
            _, rows = encode_trajectory(game, {}, args)
            self.assertGreater(len(rows), len(game["Steps"]))

    def test_bans_depend_on_the_match_mode_for_the_same_standard_codes(self):
        decks = json.loads((EXP / "standard-decks-v3722.json").read_bytes())
        raw = [dict(rank=i, arch=k, title=k, date="", code=v) for i, (k, v) in enumerate(decks.items())]
        self.decks.write_text(json.dumps(raw), encoding="utf-8")

        def rejected(*options):
            result = subprocess.check_output(["dotnet", self.worker, "validate-decks", self.decks, *options])
            return {row["arch"] for row in json.loads(result) if not row["ok"]}

        self.assertEqual(rejected(), set())
        self.assertEqual(rejected("match_mode=wild"), {"克苏恩术", "兆示术"})
        result = self.play({"术士": decks["克苏恩术"]})
        self.assertEqual(result.returncode, 2)
        self.assertIn("JAIL_509", result.stderr)
        self.assertFalse(self.output.exists())

    def test_invalid_deck_aborts_before_writing(self):
        result = self.play({"mirror": self.deck, "broken": "not-a-deck"})
        self.assertEqual(result.returncode, 2)
        self.assertIn("broken", result.stderr)
        self.assertFalse(self.output.exists())

    def test_action_limit_discards_incomplete_games_with_diagnostics(self):
        result = self.play({"mirror": self.deck}, "max_steps=1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("seed 42", result.stderr)
        self.assertIn("mirror", result.stderr)
        self.assertIn("max_steps", result.stderr)
        self.assertEqual(json.loads(result.stdout), {"games": 0, "errors": 2})
        self.assertEqual(self.output.read_bytes(), b"")

    def test_wild_storm_candidates_can_include_cards_without_text(self):
        decks = json.loads((EXP / "standard-decks-v3722.json").read_bytes())
        result = self.play({name: decks[name] for name in ("恩佐斯骑", "主厨德")})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"games": 2, "errors": 0})
