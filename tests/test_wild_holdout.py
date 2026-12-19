"""End-to-end checks using archived, non-experimental lists."""
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
TRAINING = ROOT / "fixtures/wild-exit/training.json"
SEEN = json.loads((ROOT / "fixtures/wild-exit/evaluation/decks.json").read_bytes())
VARIANTS = json.loads((ROOT / "fixtures/wild-run/wpool.json").read_bytes())
OTHER = json.loads((ROOT / "fixtures/wild-run/holdout.json").read_bytes())
pytestmark = pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10")


def seal(tmp_path, decks, *options):
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps([{"name": name, "code": code, "source": "local fixture"}
                                   for name, code in decks.items()]))
    return subprocess.run([sys.executable, ROOT / "scripts/wild_holdout.py", "--sources", sources,
                           "--out", tmp_path / "sealed", *options], capture_output=True,
                          encoding="utf-8", timeout=180)


def skin(code):
    raw = base64.b64decode(code)
    assert raw[4] == 7  # Replace Garrosh with Warrior portrait 2828.
    return base64.b64encode(raw[:4] + bytes([140, 22]) + raw[5:]).decode()


def test_duplicates_and_cosmetic_variants_cannot_fill_holdout(tmp_path):
    pirate = VARIANTS["改构海盗战"]
    result = seal(tmp_path, {"训练异码": skin(SEEN["海盗战"]), "新牌": pirate,
                             "重复": pirate, "换肤": skin(pirate), "坏码": "invalid"})
    assert result.returncode == 1, result.stderr
    folder = tmp_path / "sealed"
    report = json.loads((folder / "manifest.json").read_bytes())
    assert report["shortfall"] == 11
    assert report["accepted"]["新牌"]["mirror"][1]["seat"] == 2
    assert {row["name"]: row["reason"] for row in report["excluded"]} == {
        "训练异码": "training", "重复": "duplicate", "换肤": "duplicate", "坏码": "invalid_code"}
    assert not (folder / "decks.json").exists()


def test_exclude_opponent_only_and_require_both_appearances(tmp_path):
    # At seed 42 with two lists, the first is always Primary, the second always Opponent.
    import hashlib

    extra = json.loads(TRAINING.read_bytes())
    training = extra["training"]
    decks = {"primary": SEEN["暗牧"], "opponent": OTHER["公开海盗战"]}
    raw = (json.dumps(decks, ensure_ascii=False, indent=2) + "\n").encode()
    shard = training["shards"][0]
    shard.update(decks=decks, decks_sha256=hashlib.sha256(raw).hexdigest(),
                 first=42, seeds=1, games=8, planned=8)
    training.update(shards=[shard], seeds=[42], games=8, val_games=0, val_appearances={},
                    appearances={"primary": 8, "opponent": 8}, decks=list(decks.values()))
    extra["version"] = "fixture"
    extra["candidate_sha256"] = "0" * 64
    path = tmp_path / "training.json"
    path.write_text(json.dumps(extra))
    candidates = {"renamed": skin(decks["opponent"])}
    run = seal(tmp_path, candidates, "--training", path)
    assert run.returncode == 1, run.stderr
    report = json.loads((tmp_path / "sealed/manifest.json").read_bytes())
    assert report["excluded"][0]["reason"] == "training"
    assert report["shortfall"] == 12
    training["appearances"].pop("opponent")
    training["decks"].pop()
    path.write_text(json.dumps(extra))
    bad = tmp_path / "incomplete"
    bad.mkdir()
    run = seal(bad, candidates, "--training", path)
    assert run.returncode == 2 and "training" in run.stderr
    assert not (bad / "sealed").exists()


def test_fresh_archetypes_take_priority_over_prior_evaluation_and_variants(tmp_path):
    run = seal(tmp_path, {"Old #1": OTHER["公开海盗战"], "Warrior #1": VARIANTS["改构海盗战"],
                          "Warrior #2": VARIANTS["改构龙战"]})
    assert run.returncode == 1, run.stderr
    report = json.loads((tmp_path / "sealed/manifest.json").read_bytes())
    # The second variant shares six main cards at most with a training deck, the first seven.
    assert list(report["accepted"]) == ["Warrior #2"]
    assert report["accepted"]["Warrior #2"]["shared_main"] == 6
    assert {row["name"]: row["reason"] for row in report["excluded"]} == {
        "Old #1": "prior_evaluation", "Warrior #1": "same_archetype"}


def test_final_recheck_rejects_missing_model_or_wrong_checkpoint(tmp_path):
    run = seal(tmp_path, {}, "--sealed", tmp_path)
    assert run.returncode == 2 and "--v2" in run.stderr
    wrong = tmp_path / "wrong.pt"
    wrong.write_bytes(b"not a Wild checkpoint")
    run = seal(tmp_path, {}, "--baseline", wrong, "--v1", wrong)
    assert run.returncode == 2 and "SHA-256" in run.stderr
    assert not (tmp_path / "sealed").exists()


def test_training_list_with_two_alternate_printings_is_still_seen(tmp_path):
    # The two Shadowbombers of 暗牧 are GVG_009 here and WON_062 in the training deck.
    code = "AAEBAa0GAtfOA7v3Aw6hBJEPurYD9PEDo/cDrfcD3aQFhY4GxKgG1cEG5OoG4foH5PoH/IkIAAA="
    run = seal(tmp_path, {"reprint": code})
    assert run.returncode == 1, run.stderr
    report = json.loads((tmp_path / "sealed/manifest.json").read_bytes())
    assert report["shortfall"] == 12
    assert report["excluded"][0]["reason"] == "training"


def test_sideboard_only_variant_is_reported_separately_from_exact_overlap(tmp_path):
    # Identical main deck to 宇宙瞎, with two different E.T.C. cards.
    code = ("AAEBAea5Ax78owPyyQP51QP36AOHiwTHsgSl4gTG4gT9xAWt6QXI+AXh+AXcggaFjgaPkAbQngbtnwa/sAb2wAbe"
            "/wa2lweKqgeSqgeTqgeD2geq+ge+gQj0gQjziQj7iQgAAAED8skD/cQFvoEI/cQF9IEI/cQFAAA=")
    run = seal(tmp_path, {"sideboard": code})
    assert run.returncode == 1, run.stderr
    report = json.loads((tmp_path / "sealed/manifest.json").read_bytes())
    assert report["excluded"][0]["reason"] == "same_main"
