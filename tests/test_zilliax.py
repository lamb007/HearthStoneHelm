import base64
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import wild_scan
from web_runtime import wild_decks
from hslegend.adapters.hearthpilot.diagnostics import diagnose


def paladin(modules=(104949, 104951, 110446), band=(90, 476, 847), owner=102983, fmt=1):
    # Two legendary owners and fourteen pairs of neutral minions.
    pairs = [1651, 1653, 1370, 1369, 41, 1401, 289, 1182, 67, 622, 339, 672, 724, 308]
    values = [0, 1, fmt, 1, 671, 2, 90749, 102983, len(pairs), *pairs, 0,
              1, len(band) + len(modules)]
    for source, slots in [(owner, modules), (90749, band)]:
        for dbf in slots:
            values.extend((dbf, source))
    buf = bytearray()
    for n in [*values, 0, 0]:
        while n >= 128:
            buf.append(n & 127 | 128)
            n >>= 7
        buf.append(n)
    return base64.b64encode(buf).decode()


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class ZilliaxTests(unittest.TestCase):
    def test_select_and_copy(self):
        codes = dict(twin=paladin(), haywire=paladin((110446, 104951, 104945)),
                     pylon=paladin((104947, 104950, 110446)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "library.json"
            copied = {}
            for name, row in diagnose(codes)["decks"].items():
                self.assertTrue(row["ok"], row)
                saved = wild_decks.update(path, dict(action="save", name=name), row)["decks"][-1]
                wild_decks.update(path, dict(action="select", id=saved["id"]), None)
                copied[name] = wild_decks.selected_deck(path)["code"]
            self.assertEqual(copied, codes)
            exported = {name: f"### {name}\n# 狂野模式\n{code}\n#" for name, code in copied.items()}
            for name, row in diagnose(exported)["decks"].items():
                self.assertTrue(row["ok"], row)
                self.assertEqual(row["code"], codes[name])

    def test_controlled_games_and_live_snapshot(self):
        subprocess.run(["dotnet", "run", "--project", wild_scan.ROOT / "hearthpilot/exp",
                        "-c", "Release", "--", "wild-zilliax-verify"], check=True)

    def test_require_distinct_modules_cosmetic_and_separate_band(self):
        decks = diagnose({
            "no_skin": paladin((104949, 104951, 104945)),
            "duplicate": paladin((104949, 104949, 110446)),
            "ordinary": paladin((104949, 104951, 712)),
            "short": paladin((104949, 110446)),
            "long": paladin((104949, 104951, 104945, 110446)),
            "wrong_owner": paladin(owner=1651),
            "empty_band": paladin(band=()),
            "short_band": paladin(band=(90, 476)),
            "long_band": paladin(band=(90, 476, 847, 712)),
            "swap": paladin((104949, 104951, 847), (90, 476, 110446)),
            "standard": paladin(fmt=2),
        })["decks"]
        for name, row in decks.items():
            with self.subTest(name=name):
                self.assertEqual(row["reason"], "invalid_deck", row)
                self.assertFalse(row["missing"])
                if name.endswith("_band"):
                    self.assertIn("ETC_080", row["error"])
                    self.assertIn("3", row["error"])
