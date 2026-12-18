"""Exercise the preregistration CLI through the actual advisor duel inputs."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "scripts/wild_seal.py")]
DECKS = ROOT / "docs/wild-exit/evaluation/decks.json"


def test_pilot_draw_balances_training_decks_without_mirrors(tmp_path):
    pairs = tmp_path / "pairs.json"
    subprocess.run([*CLI, "--draw", pairs], check=True)
    draw = json.loads(pairs.read_bytes())
    assert len(draw) == len({frozenset(pair) for pair in draw}) == 72
    assert all(a != b for a, b in draw)
    assert Counter(n for pair in draw for n in pair) == dict.fromkeys(json.loads(DECKS.read_bytes()), 6)


def test_fixed_pools_keep_holdout_separate_and_cross_every_opponent(tmp_path):
    out = tmp_path / "inputs"
    subprocess.run([*CLI, "--prepare", out], check=True)
    main = json.loads(DECKS.read_bytes())
    held = json.loads((ROOT / "docs/wild-balanced/holdout/decks.json").read_bytes())
    assert (out / "main/decks.json").read_bytes() == DECKS.read_bytes()
    assert len(json.loads((out / "main/pairs.json").read_bytes())) == 276
    assert json.loads((out / "holdout/decks.json").read_bytes()) == main | held
    assert json.loads((out / "holdout/pairs.json").read_bytes()) == [[a, b] for a in held for b in main]


def test_prepare_rejects_an_unrelated_model_in_the_final_verification(tmp_path):
    import shutil

    copied = tmp_path / "verified"
    shutil.copytree(ROOT / "docs/wild-balanced/verified", copied)
    manifest = copied / "manifest.json"
    record = json.loads(manifest.read_bytes())
    record["models"]["wild-exit-v2"] = "0" * 64
    manifest.write_text(json.dumps(record))
    out = tmp_path / "inputs"
    result = subprocess.run([*CLI, "--verified", copied, "--prepare", out], capture_output=True, text=True)
    assert result.returncode == 2 and "manifest.json" in result.stderr and not out.exists()
