"""Verify hero recognition through HearthPilot's production validate-decks CLI."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from arriver.card_data import catalog

EXP = Path(__file__).resolve().parents[1] / "hearthpilot" / "exp"
STANDARD = json.loads((EXP / "standard-decks-v3722.json").read_bytes())


def with_hero(code, hero_id):
    # Replace just the hero varint after the four-byte deckstring header.
    raw = base64.b64decode(code)
    end = 4
    while raw[end] >= 128:
        end += 1
    encoded = bytearray()
    while hero_id >= 128:
        encoded.append(128 | (hero_id & 127))
        hero_id >>= 7
    encoded.append(hero_id)
    return base64.b64encode(raw[:4] + encoded + raw[end + 1:]).decode()


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class HeroSkinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(["dotnet", "build", EXP, "-c", "Release", "--nologo", "-v:q"], check=True)

    def validate(self, codes):
        rows = [dict(rank=i, arch="test", title="", date="", code=c) for i, c in enumerate(codes)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "decks.json"
            path.write_text(json.dumps(rows), encoding="utf-8")
            output = subprocess.check_output([
                "dotnet", EXP / "bin/Release/net10.0/Experiment.dll", "validate-decks", path
            ])
        return json.loads(output)

    def test_all_collectible_portraits_import_their_class_deck_unchanged(self):
        samples = self.validate(STANDARD.values())
        decks = {d["heroClass"]: d for d in samples if d["ok"]}
        portraits = [c for c in catalog().values() if c["set"] == "HERO_SKINS"
                     and c["type"] == "HERO" and c.get("collectible")]
        codes = [with_hero(decks[p["cardClass"]]["code"], p["dbfId"]) for p in portraits]
        for portrait, code, row in zip(portraits, codes, self.validate(codes), strict=True):
            with self.subTest(hero=portrait["dbfId"]):
                self.assertTrue(row["ok"], row)
                self.assertEqual(row["code"], code)
                self.assertEqual(row["heroClass"], portrait["cardClass"])
                self.assertEqual(row["cards"], decks[portrait["cardClass"]]["cards"])

    def test_wild_discard_warlock_checks_the_same_cards_for_jaraxxus_and_guldan(self):
        skin = "AAEBAebJBgjOB4+CA/TGBfGhBvahBpXKBqWtB8ayBwu1uQPV0QPQ4QOYkgWrkgXXlweEmQekrQfWvgfZvgfPvwcA"
        jaraxxus, guldan = self.validate([skin, with_hero(skin, 893)])
        self.assertEqual(jaraxxus["code"], skin)
        self.assertEqual(jaraxxus["ok"], guldan["ok"])
        self.assertEqual(jaraxxus.get("error"), guldan.get("error"))
        if not jaraxxus["ok"]:
            self.assertNotIn("unsupported hero", jaraxxus["error"])

    def test_skin_does_not_exempt_class_or_deck_size(self):
        wrong_class, short, unknown = self.validate([
            with_hero(STANDARD["防战"], 107750),
            "AAEBAebJBgHXlwcAAA==",
            with_hero(STANDARD["动物园术"], 9999999),
        ])
        self.assertIn("invalid cards for WARLOCK", wrong_class["error"])
        self.assertIn("30", short["error"])
        self.assertIn("unsupported hero DBF ID 9999999", unknown["error"])
