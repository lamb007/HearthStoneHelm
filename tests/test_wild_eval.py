"""Wild evaluation through the offline CLI, using real CPU models and duels."""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = os.getenv("HELM_WILD_CANDIDATE")
BASELINE = os.getenv("HELM_WILD_BASELINE")
FIXED = json.loads((ROOT / "hearthpilot/exp/standard-decks-v3722.json").read_bytes())["防战"]
# One pair replaced in the original list.
HOLDOUT = "AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJj7EHjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA="


def evaluate(directory, holdout, *options):
    fixed, unseen, report = [directory / name for name in ("fixed.json", "unseen.json", "report.json")]
    fixed.write_text(json.dumps({"防战": FIXED}))
    unseen.write_text(json.dumps({"变体": holdout}))
    run = subprocess.run([sys.executable, ROOT / "scripts/wild_eval.py",
                          "--candidate", CANDIDATE, "--baseline", BASELINE,
                          "--fixed", fixed, "--holdout", unseen, "--out", report,
                          "--first", "42", "--seeds", "1", *options],
                         capture_output=True, encoding="utf-8", timeout=180,
                         env={**os.environ, "PYTHONUTF8": "1", "OMP_NUM_THREADS": "2"})
    return run, report


requires_models = pytest.mark.skipif(not (CANDIDATE and BASELINE and shutil.which("dotnet")),
                                     reason="set HELM_WILD_CANDIDATE and HELM_WILD_BASELINE and install .NET 10")


@requires_models
@pytest.mark.parametrize("source", [CANDIDATE, BASELINE])
def test_holdout_rejects_renamed_training_deck_with_different_encoding(tmp_path, source):
    import torch

    code = torch.load(source, weights_only=True, map_location="cpu")["wild"]["training"]["decks"][0]
    raw = bytearray(base64.b64decode(code))
    if raw[2] == 2:
        raw[2] = 1
    else:
        raw.append(0)  # Same Wild deck with a trailing zero.
    run, report = evaluate(tmp_path, base64.b64encode(raw).decode())
    assert run.returncode == 2 and "holdout" in run.stderr and "training" in run.stderr
    assert not report.exists()


@requires_models
def test_compare_paired_cpu_models_without_replacing_them(tmp_path):
    before = [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (CANDIDATE, BASELINE)]
    run, path = evaluate(tmp_path, HOLDOUT, "--workers", "2")
    assert run.returncode == 0, run.stderr
    report = json.loads(path.read_bytes())
    assert before == [report["candidate_sha256"], report["baseline_sha256"]]
    assert before == [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (CANDIDATE, BASELINE)]
    assert report["workers"] == 2
    assert report["candidate"] and report["baseline"]
    assert report["overall"]["games"] == 4 and report["overall"]["pairs"] == 2
    assert report["holdout"]["completed"] == report["fixed"]["completed"] == 2
    assert report["decks"]["变体"]["group"] == "holdout"
    assert report["decks"]["防战"]["group"] == "fixed"
    for deck in report["decks"].values():
        assert [(g["Seed"], g["Seat"]) for g in deck["results"]] == [(42, 1), (42, 2)]
        assert deck["candidate_win_rate"] + deck["baseline_win_rate"] + deck["draws"] / 2 == 1
        assert deck["error_rate"] == 0
    for role in ("candidate", "baseline"):
        assert report["inference"][role]["1"]["mean_ms"] > 0


@requires_models
def test_timeout_preserves_unfinished_games_and_excludes_them_from_win_rates(tmp_path):
    run, path = evaluate(tmp_path, HOLDOUT, "--timeout", "0.001")
    assert run.returncode == 1, run.stderr
    report = json.loads(path.read_bytes())
    stats = report["overall"]
    assert stats["games"] == stats["unfinished"] == 4
    assert stats["error_rate"] == 1 and stats["scored"] == 0
    assert stats["candidate_win_rate"] is stats["baseline_win_rate"] is None
    for deck in report["decks"].values():
        assert all(g["Winner"] == -1 and "timeout" in g["Error"] for g in deck["results"])
