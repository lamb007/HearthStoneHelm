"""Exercise the release decision through its CLI, using preset outcomes."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def duel(wins, low):
    return dict(wins=wins, games=1000, draws=5, ci95=[low, 0.61], complete=True)


def version(wins, low):
    return dict(main=duel(wins, low), beam_ev=duel(600, 0.58),
                holdout=dict(games=576, wins=291, baseline_wins=285),
                triggers=[], rechecks={}, status="passed", complete=True)


def decide(root, first, second, direct=None):
    source = root / "preset.json"
    source.write_text(json.dumps(dict(versions={"first": first, "second": second}, direct=direct)))
    out = root / "out"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py",
                             "--example", source, "--out", out], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads((out / "decision.json").read_bytes())


def test_paired_interval_strict_and_observed_rate_inclusive(tmp_path):
    report = decide(tmp_path, version(540, 0.50), version(530, 0.501))
    assert report["formal"] is False
    assert not report["grades"]["first"]["improved"]
    assert report["grades"]["second"]["eligible"]
    assert report["recommended"] == "second"


def test_improvement_short_of_target_cannot_be_rescued_by_beam(tmp_path):
    report = decide(tmp_path, version(529, 0.501), version(505, 0.47))
    assert report["grades"]["first"]["improved"] and not report["grades"]["first"]["eligible"]
    assert report["recommended"] is None and report["action"] == "keep"
    assert "53%" in "\n".join(report["rows"])


@pytest.mark.parametrize("direct,action,target", [
    (None, "need_direct", None),
    (duel(520, .50), "recommend", "first"),
    (duel(520, .501), "recommend", "second"),
    (dict(duel(550, .51), complete=False), "need_direct", None),
])
def test_two_eligible_versions_require_independent_head_to_head(tmp_path, direct, action, target):
    report = decide(tmp_path, version(560, .52), version(590, .54), direct)
    assert report["action"] == action and report["recommended"] == target
    rows = "\n".join(report["rows"])
    assert "直接对战" in rows
    if direct and direct["complete"]:
        assert "second 对 first" in rows and "520/1000" in rows


@pytest.mark.parametrize("status,check", [
    ("regression", "regression"), ("pending", "inconclusive"), ("pending", None), ("passed", "cleared")
])
def test_local_declines_must_be_cleared_before_recommending(tmp_path, status, check):
    first = dict(version(580, .51), triggers=["A"], status=status, complete=bool(check))
    if check:
        first["rechecks"]["A"] = dict(status=check, games=100, wins=60 if check == "cleared" else 40, baseline_wins=60)
    report = decide(tmp_path, first, version(490, .43))
    assert report["recommended"] == ("first" if check == "cleared" else None)
    rows = "\n".join(report["rows"])
    assert "first" in rows and "留出" in rows and "291/576" in rows
    assert "Beam EV" in rows and "600/1000" in rows
    assert "复验" in rows and "A" in rows
    if check and check != "cleared":
        assert "40/100" in rows and "60/100" in rows


@pytest.mark.parametrize("field", ["main", "beam_ev"])
def test_incomplete_outcomes_do_not_qualify(tmp_path, field):
    second = version(570, .51)
    second[field]["complete"] = False
    report = decide(tmp_path, version(510, .50), second)
    assert report["recommended"] is None
    assert not report["grades"]["second"]["eligible"]
    assert "不完整" in "\n".join(report["rows"])


@pytest.mark.parametrize("formal", [False, True])
def test_claimed_pass_without_verified_raw_records_cannot_be_released(tmp_path, formal):
    (tmp_path / "regression").mkdir()
    (tmp_path / "regression/report.json").write_text(json.dumps(
        dict(formal=formal, status="passed", complete=True, plan=dict(first=1, rounds=1))))
    out = tmp_path / "out"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py",
                             "--v1", tmp_path, "--v2", tmp_path, "--verified", tmp_path,
                             "--training", ROOT / "docs/wild-exit/training.json", "--out", out],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and not out.exists()
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("invalid", [dict(games=0), dict(ci95=[.75, .8]), dict(profile="beam_ev")])
def test_example_refuses_impossible_or_wrong_profile_main_summary(tmp_path, invalid):
    first = version(555, .52)
    first["main"].update(invalid)
    source = tmp_path / "preset.json"
    source.write_text(json.dumps(dict(versions={"first": first, "second": version(490, .43)})))
    out = tmp_path / "out"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py", "--example", source,
                             "--out", out], capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and not out.exists()
