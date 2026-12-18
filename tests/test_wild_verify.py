import os
import shutil
import unittest
from unittest.mock import patch

from scripts import wild_scan, wild_verify
from hslegend.adapters.hearthpilot import diagnostics
from web_runtime import wild_decks


class WildVerificationTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("dotnet"), "requires .NET 10 SDK")
    def test_one_build_still_checks_each_manual_submission_against_the_importer(self):
        pirate = wild_scan.read_decks(wild_scan.SAMPLES)["海盗战"]
        with patch.dict(os.environ):
            with diagnostics.scan_session():
                # A session keeps its built scanner, but never a previous result.
                os.environ["HEARTHPILOT_DOTNET"] = "not-installed-dotnet"
                for code, reason in [(pirate, ""), ("invalid", "invalid_code"), (pirate, "")]:
                    row = wild_decks.validate(dict(name="海盗战", code=code))
                    self.assertEqual(row["reason"], reason)
                    self.assertEqual(row["ok"], not reason)
            with self.assertRaises(FileNotFoundError):
                wild_decks.validate(dict(name="海盗战", code=pirate))

    def test_final_scan_requires_every_named_target_even_when_pirate_passes(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        rows = {name: dict(ok=True, missing=[]) for name in samples}
        rows["霍格宇宙战"] = dict(ok=False, reason="missing_cards", missing=[dict(dbf_id=55414)])
        data = dict(build="260747", engine="black-empire", decks=rows)
        self.assertFalse(wild_verify.acceptance_errors(data, samples))
        rows["圣契骑"]["ok"] = False
        self.assertIn("圣契骑", " ".join(wild_verify.acceptance_errors(data, samples)))
        rows["替换"] = rows.pop("圣契骑")
        rows["替换"]["ok"] = True
        self.assertIn("圣契骑", " ".join(wild_verify.acceptance_errors(data, samples)))

    def test_rejects_new_gaps_or_wrong_pinned_environment(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        rows = {name: dict(ok=True, missing=[]) for name in samples}
        data = dict(build="260747", engine="black-empire", decks=rows)
        rows["霍格宇宙战"] = dict(ok=False, reason="missing_cards", missing=[dict(dbf_id=530)])
        self.assertIn("530", " ".join(wild_verify.acceptance_errors(data, samples)))
        rows["霍格宇宙战"]["missing"] = []
        rows["霍格宇宙战"]["ok"] = True
        self.assertIn("霍格宇宙战", " ".join(wild_verify.acceptance_errors(data, samples)))
        rows["霍格宇宙战"]["ok"] = False
        rows["霍格宇宙战"]["missing"] = [dict(dbf_id=55414)]
        rows["宇宙瞎"]["missing"] = [dict(dbf_id=55414)]
        self.assertIn("宇宙瞎", " ".join(wild_verify.acceptance_errors(data, samples)))
        rows["宇宙瞎"]["missing"] = []
        for change in [dict(build="260746"), dict(engine="wrong")]:
            self.assertTrue(wild_verify.acceptance_errors(dict(data, **change), samples))

    def test_strict_requires_original_name_to_code_mapping_and_control_rejection(self):
        samples = wild_scan.read_decks(wild_scan.SAMPLES)
        rows = {name: dict(ok=True, missing=[]) for name in samples}
        control = rows[wild_scan.CONTROL] = dict(ok=False, reason="missing_cards", missing=[dict(dbf_id=55414)])
        data = dict(build="260747", engine="black-empire", decks=rows)
        self.assertFalse(wild_verify.acceptance_errors(data, samples))
        duplicate = dict.fromkeys(wild_verify.TARGETS, samples["海盗战"])
        self.assertTrue(wild_verify.acceptance_errors(data, samples | duplicate))
        self.assertTrue(wild_verify.acceptance_errors(data, samples | {wild_scan.CONTROL: "invalid"}))
        control.update(reason="invalid_code", missing=[])
        self.assertTrue(wild_verify.acceptance_errors(data, samples))
        control.update(reason="invalid_deck", error="ETC_080 requires 3 sideboard cards.")
        self.assertFalse(wild_verify.acceptance_errors(data, samples))
