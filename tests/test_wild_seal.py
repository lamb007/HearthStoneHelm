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
