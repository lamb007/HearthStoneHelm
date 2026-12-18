import base64
import shutil
import subprocess
import unittest

from scripts import wild_scan
from hslegend.adapters.hearthpilot.diagnostics import diagnose


def paladin(band=(90, 476, 847), owner=90749):
    # E.T.C. and Beatrix with fourteen pairs of neutral minions.
    pairs = [1651, 1653, 1370, 1369, 41, 1401, 289, 1182, 67, 622, 339, 672, 724, 308]
    values = [0, 1, 1, 1, 671, 2, 90749, 126621, len(pairs), *pairs, 0,
              1, len(band) + 1, 126618, 126621]
    for dbf in band:
        values.extend([dbf, owner])
    buf = bytearray()
    for n in [*values, 0, 0]:
        while n >= 128:
            buf.append(n & 127 | 128)
            n >>= 7
        buf.append(n)
    return base64.b64encode(buf).decode()


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class BandManagerTests(unittest.TestCase):
    def test_import_with_two_sideboard_owners(self):
        row = diagnose({"control": paladin()})["decks"]["control"]
        self.assertTrue(row["ok"], row)

    def test_discover_in_simulation_and_live_snapshot(self):
        subprocess.run(["dotnet", "run", "--project", wild_scan.ROOT / "hearthpilot/exp",
                        "-c", "Release", "--", "band-manager-verify", paladin(),
                        paladin((712, 1140, 242))], check=True)

    def test_reject_invalid_selections(self):
        rows = diagnose({
            "few": paladin((90, 476)), "many": paladin((90, 476, 847, 712)),
            "owner": paladin(owner=1651), "class": paladin((90, 476, 315)),
            "copies": paladin((90, 476, 1651)), "missing": paladin((90, 476, 530)),
        })["decks"]
        for name, detail in (("few", "3"), ("many", "3"), ("owner", "CS2_117"),
                             ("class", "CS2_029"), ("copies", "copy")):
            with self.subTest(name=name):
                self.assertEqual(rows[name]["reason"], "invalid_deck")
                self.assertIn(detail, rows[name]["error"])
        self.assertEqual([gap["card_id"] for gap in rows["missing"]["missing"]], ["NEW1_016"])
