import base64
import shutil
import subprocess
import unittest

from scripts import wild_scan
from hslegend.adapters.hearthpilot.diagnostics import diagnose


def paladin(main_size=40, prince=True):
    # Beatrix (126621) with a single Scarlet Bruiser (126618) in the sideboard.
    singles = [114544, 123109, 126621] + ([79767] if prince else [])
    pairs = [69705, 121150, 123106, 123622, 125660, 126617, 120011, 123112, 123139,
             120644, 127319, 123114, 90, 1369, 87317, 55401, 103548, 107181, 216]
    count, extra = divmod(main_size - len(singles), 2)
    if extra:
        singles.append(pairs[count])
    raw = bytearray()
    for value in [0, 1, 1, 1, 671, len(singles), *singles, count, *pairs[:count],
                  0, 1, 1, 126618, 126621, 0, 0]:
        while value >= 128:
            raw.append(128 | (value & 127))
            value >>= 7
        raw.append(value)
    return base64.b64encode(raw).decode()


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class RenathalTests(unittest.TestCase):
    def test_only_main_deck_counts_toward_the_prince_limit(self):
        rows = diagnose({"valid": paladin(), "short": paladin(39), "long": paladin(41),
                         "ordinary": paladin(31, False)})["decks"]
        self.assertTrue(rows["valid"]["ok"], rows["valid"])
        for name, limit in (("short", 40), ("long", 40), ("ordinary", 30)):
            with self.subTest(name=name):
                self.assertFalse(rows[name]["ok"])
                self.assertIn(f"{limit}-card limit", rows[name]["error"])

    def test_prince_is_resolved_in_all_eight_baseline_decks(self):
        samples = wild_scan.read_decks(wild_scan.ROOT / "docs/kykz_info.md")
        rows = diagnose(samples)["decks"]
        affected = [row for row in rows.values() if 79767 in row["main"]]
        self.assertEqual(len(affected), 8)
        for row in affected:
            self.assertNotIn(79767, {gap["dbf_id"] for gap in row["missing"]})
            if row["missing"]:
                self.assertFalse(row["ok"])

    def test_opening_health_in_both_seats(self):
        subprocess.run(["dotnet", "run", "--project", wild_scan.ROOT / "hearthpilot/exp",
                        "-c", "Release", "--", "renathal-verify", paladin(), paladin(30, False)],
                       check=True)
