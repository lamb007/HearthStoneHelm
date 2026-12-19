import shutil
import subprocess
import unittest

from scripts import wild_scan


@unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
class WildDeckOrderTests(unittest.TestCase):
    def test_finley_and_sphere(self):
        # Paladin with Sir Finley, Sphere of Sapience and fourteen neutral pairs.
        subprocess.run(["dotnet", "run", "--project", wild_scan.ROOT / "hearthpilot/exp",
                        "-c", "Release", "--", "wild-order-verify",
                        "AAEBAZ8FAuWwBI/OAw7zDPUM2grZClr5CqECnglD7gTTAqAF1AW0AgAA"], check=True)

    def test_dragon_nest_before_sphere(self):
        subprocess.run(["dotnet", "run", "--project", wild_scan.ROOT / "hearthpilot/exp",
                        "-c", "Release", "--", "wild-druid-copy-verify"], check=True)
