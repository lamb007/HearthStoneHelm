"""Native cross-deck evaluation via the published CLIs."""
import base64
import hashlib
import os
import sys
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import wild_scan

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "hearthpilot/exp"
pytestmark = pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10")


@pytest.fixture
def decks(tmp_path):
    source = wild_scan.read_decks(wild_scan.SAMPLES)
    path = tmp_path / "decks.json"
    path.write_text(json.dumps({name: source[name] for name in ("海盗战", "暗牧")}), encoding="utf-8")
    return path


def test_native_duel_can_plan_paired_seats_without_models(tmp_path, decks):
    path = tmp_path / "schedule.jsonl"
    subprocess.run(["dotnet", "run", "-c", "Release", "--", "autostone-duel",
                    "match_mode=wild", f"decks={decks}", "first=42", "seeds=2",
                    "schedule_only=1", f"out={path}"], check=True, cwd=EXP)
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    assert [(r["Seed"], r["Seat"], r["Primary"], r["Opponent"]) for r in rows] == [
        (42, 1, "海盗战", "暗牧"), (42, 2, "海盗战", "暗牧"),
        (43, 1, "暗牧", "海盗战"), (43, 2, "暗牧", "海盗战"),
    ]


CANDIDATE = os.getenv("HELM_WILD_CANDIDATE")
BASELINE = os.getenv("HELM_WILD_BASELINE")
requires_models = pytest.mark.skipif(not (CANDIDATE and BASELINE), reason="set HELM_WILD_CANDIDATE and HELM_WILD_BASELINE")


def duel(decks, out, *options):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_duel.py", "--decks", decks,
                           "--first", "42", "--out", out, *options], capture_output=True,
                          encoding="utf-8", timeout=240,
                          env={**os.environ, "PYTHONUTF8": "1", "OMP_NUM_THREADS": "2"})


@requires_models
def test_cpu_duel_swaps_seats_and_keeps_both_models(tmp_path, decks):
    def hashes():
        return [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in (CANDIDATE, BASELINE)]
    expected = hashes()
    out = tmp_path / "run"
    result = duel(decks, out, "--candidate", CANDIDATE, "--baseline", BASELINE, "--seeds", "1", "--workers", "2")
    assert result.returncode == 0, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert hashes() == expected == [report["candidate_sha256"], report["baseline_sha256"]]
    assert report["complete"] and report["native"]["valid"] == 2 and report["native"]["paired_seeds"] == 1
    assert report["native"]["avgDecisionMs"] > 0
    assert report["native"] == json.loads((out / "games.jsonl.summary.json").read_bytes())
    assert report["search"]["search_mode"] == "beam_ev" and report["search"]["lethal_ms"] == 0
    assert report["match_mode"] == "wild" and report["card_build"] == "260747"
    rows = [json.loads(line) for line in (out / "games.jsonl").read_bytes().splitlines()]
    assert sorted((r["Seed"], r["Seat"], r["Primary"], r["Opponent"]) for r in rows) == [
        (42, 1, "海盗战", "暗牧"), (42, 2, "海盗战", "暗牧"),
    ]


def test_offline_summary_counts_all_valid_games_but_pairs_only_complete_seeds(tmp_path, decks):
    def game(seed, seat, winner, **fields):
        primary, opponent = ("暗牧", "海盗战") if seed % 2 else ("海盗战", "暗牧")
        row = dict(Seed=seed, Seat=seat, Primary=primary, Opponent=opponent, Winner=winner,
                   Steps=10, AvgDecisionMs=2)
        return json.dumps(row | fields)

    source = tmp_path / "games.jsonl"
    source.write_text("\n".join([
        game(42, 1, 1), game(42, 2, 0), game(43, 1, 2), game(43, 2, 2),
        game(44, 1, 2),  # Missing second seat
        game(45, 1, 1), game(45, 1, 2), game(45, 2, -1, Error="timeout"),
        game(46, 1, -1, Error="invalid task"), game(46, 2, 2, Primary="暗牧", Opponent="海盗战"),
        game(47, 1, 1), '{"Seed":',
    ]), encoding="utf-8")
    out = tmp_path / "analysis"
    result = duel(decks, out, "--analyze-only", source, "--seeds", "5")
    assert result.returncode == 1, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert not report["complete"]
    assert {a["kind"] for a in report["anomalies"]} == {
        "missing", "duplicate", "timeout", "error", "wrong_decks", "unexpected", "malformed",
    }
    native = report["native"]
    assert (native["games"], native["valid"], native["errors"]) == (10, 5, 5)
    assert report["error_rate"] == 0.5
    assert (native["wins"], report["losses"], native["draws"], native["winrate"]) == (2, 2, 1, 0.4)
    assert native["S1"]["winrate"] == 1/3 and native["S2"]["winrate"] == 0.5
    assert native["paired_seeds"] == 2 and native["mean_seed_wr"] == 0.5
    assert native["seed_wr_ci95"] == [0.5, 0.5] and native["wilson_ci95"] == pytest.approx([0.11762, 0.76928], abs=1e-5)
    pirate = report["decks"]["海盗战"]
    assert pirate["candidate"]["valid"] == 3 and pirate["candidate"]["winrate"] == 1/3
    assert pirate["baseline"]["valid"] == 2 and pirate["baseline"]["winrate"] == 0.5


@requires_models
def test_worker_timeout_retains_schedule_and_does_not_score_missing_games(tmp_path, decks):
    out = tmp_path / "run"
    result = duel(decks, out, "--candidate", CANDIDATE, "--baseline", BASELINE, "--seeds", "1", "--timeout", "0.001")
    assert result.returncode == 1, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert not report["complete"] and report["native"]["winrate"] is None
    assert report["native"]["valid"] == report["native"]["paired_seeds"] == 0
    assert [a["kind"] for a in report["anomalies"]] == ["timeout", "timeout"]
    assert (out / "games.jsonl").read_bytes() == b""


def test_evaluation_rejects_partial_training_range_overlap(tmp_path, decks):
    out = tmp_path / "run"
    result = duel(decks, out, "--analyze-only", tmp_path / "games.jsonl", "--seeds", "2",
                  "--training-range", "4", "30", "--training-range", "43", "2")
    assert result.returncode == 2 and "overlap" in result.stderr and "43" in result.stderr
    assert not out.exists()


@requires_models
def test_evaluation_excludes_known_training_seeds_from_checkpoint(tmp_path, decks):
    import torch

    data = torch.load(CANDIDATE, map_location="cpu", weights_only=True)
    data["wild"]["training"]["seeds"] = [20, 43]
    candidate = tmp_path / "candidate.pt"
    torch.save(data, candidate)
    out = tmp_path / "run"
    result = duel(decks, out, "--candidate", candidate, "--baseline", BASELINE, "--seeds", "2", "--timeout", "0.001")
    assert result.returncode == 2 and "overlap" in result.stderr and "43" in result.stderr
    assert not out.exists()


def test_rejects_mirror_disguised_as_different_deck_codes(tmp_path, decks):
    code = json.loads(decks.read_bytes())["海盗战"]
    alias = base64.b64encode(base64.b64decode(code) + b"\x00").decode()
    decks.write_text(json.dumps({"海盗战": code, "alias": alias}), encoding="utf-8")
    out = tmp_path / "run"
    result = duel(decks, out, "--analyze-only", tmp_path / "games.jsonl", "--seeds", "1")
    assert result.returncode == 2 and "alias" in result.stderr and "duplicate" in result.stderr
    assert not out.exists()


def test_malformed_native_metrics_do_not_discard_other_valid_results(tmp_path, decks):
    source = tmp_path / "games.jsonl"
    match = dict(Seed=42, Primary="海盗战", Opponent="暗牧", Winner=1)
    source.write_text(json.dumps(dict(match, Seat=1, AvgDecisionMs="oops")) + "\n" +
                      json.dumps(dict(match, Seat=2)), encoding="utf-8")
    out = tmp_path / "run"
    result = duel(decks, out, "--analyze-only", source, "--seeds", "1")
    assert result.returncode == 1 and (out / "report.json").exists(), result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert report["native"]["valid"] == 1 and report["anomalies"][0]["kind"] == "malformed"
