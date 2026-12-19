"""Exercise the release decision through its CLI, using preset outcomes."""
import json
from pathlib import Path
import shutil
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


def decide(root, first, second, direct=None, *, desktop=False, success=True):
    source = root / "preset.json"
    source.write_text(json.dumps(dict(versions={"first": first, "second": second}, direct=direct)))
    out = root / "out"
    options = ["--scope", "desktop"] if desktop else []
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py",
                             "--example", source, "--out", out, *options], capture_output=True, text=True, timeout=30)
    if not success:
        assert result.returncode == 2 and not out.exists() and "Traceback" not in result.stderr
        return result.stderr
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
                             "--training", ROOT / "fixtures/wild-exit/training.json", "--out", out],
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


def test_desktop_scope_skips_review_without_rounding_either_threshold(tmp_path):
    first = dict(main=duel(530, .5), candidate_sha256="a" * 64)
    second = dict(main=dict(duel(52999, .500001), games=100000), candidate_sha256="b" * 64)
    decide(tmp_path, first, second, success=False)  # Missing phases never select a different scope.
    report = decide(tmp_path, first, second, desktop=True)
    assert report["scope"] == "desktop" and report["action"] == "keep"
    assert report["recommended"] is None
    assert report["grades"]["first"] == dict(improved=False, eligible=False)
    assert report["grades"]["second"] == dict(improved=True, eligible=False)
    rows = "\n".join(report["rows"])
    assert "Beam EV" in rows and "取消" in rows
    assert "未舍入" in rows and "未达到 53%" in rows
    for i, (name, evidence) in enumerate(report["versions"].items(), 1):
        assert evidence["status"] == "skipped" and evidence["complete"] is False
        assert f"{name} 未执行留出" in rows and "退步复验" in rows and "泛化" in rows
        assert json.loads((tmp_path / f"out/v{i}.json").read_bytes())["decision"] == report


def reviewed():
    result = version(530, .500001)
    del result["beam_ev"]
    return result


def test_desktop_scope_requires_exactly_the_triggered_phases(tmp_path):
    skipped = dict(main=duel(520, .5))
    cases = [
        version(530, .501),
        dict(main=dict(skipped["main"], complete=False)),
        dict(skipped, holdout=reviewed()["holdout"]),
        dict(main=reviewed()["main"]),
        dict(reviewed(), status="pending", triggers=["A"], complete=False),
    ]
    for invalid in cases:
        decide(tmp_path, skipped, invalid, desktop=True, success=False)
    decide(tmp_path, skipped, reviewed(), duel(520, .501), desktop=True, success=False)
    report = decide(tmp_path, skipped, reviewed(), desktop=True)
    assert report["recommended"] == "second" and "未触发退步复验" in "\n".join(report["rows"])


@pytest.mark.parametrize("status", ["regression", "inconclusive"])
def test_desktop_scope_does_not_waive_regression_checks(tmp_path, status):
    review = dict(reviewed(), triggers=["A"], status="pending" if status == "inconclusive" else status,
                  rechecks={"A": dict(status=status, games=100, wins=40, baseline_wins=60)})
    report = decide(tmp_path, review, reviewed(), desktop=True)
    assert report["recommended"] == "second" and "40/100" in "\n".join(report["rows"])


@pytest.mark.parametrize("direct,action,target", [
    (None, "need_direct", None), (duel(520, .5), "recommend", "first"),
    (duel(520, .500001), "recommend", "second"),
])
def test_desktop_scope_preserves_independent_direct_match(tmp_path, direct, action, target):
    report = decide(tmp_path, reviewed(), reviewed(), direct, desktop=True)
    assert report["action"] == action and report["recommended"] == target


BALANCED = ROOT / "fixtures/wild-balanced"


def desktop_cli(root, v1, v2, training=BALANCED / "training.json"):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_decision.py", "--scope", "desktop",
                           "--training", training, "--verified", BALANCED / "verified",
                           "--v1", v1, "--v2", v2, "--out", root / "out"],
                          capture_output=True, text=True, timeout=180)


def test_desktop_rejects_voided_games_and_mixed_scopes(tmp_path):
    invalid = BALANCED / "evaluation/void-1/results"
    mixed = desktop_cli(tmp_path, invalid / "v1", invalid / "v2")
    assert mixed.returncode == 2 and "beam_ev" in mixed.stderr
    incomplete = desktop_cli(tmp_path, BALANCED / "evaluation/void-2/results/v1", invalid / "v2")
    assert incomplete.returncode == 2 and "incomplete duel" in incomplete.stderr
    shutil.copytree(invalid / "v1/main", tmp_path / "main")
    reused = desktop_cli(tmp_path, tmp_path, invalid / "v2")
    assert reused.returncode == 2 and "reused archived game" in reused.stderr
    assert not (tmp_path / "out").exists()


def test_desktop_pins_training_manifest_even_before_review(tmp_path):
    path = tmp_path / "training.json"
    training = json.loads((BALANCED / "training.json").read_bytes())
    training["training"]["games"] -= 1
    path.write_text(json.dumps(training))
    result = desktop_cli(tmp_path, tmp_path / "v1", tmp_path / "v2", path)
    assert result.returncode == 2 and "training.json" in result.stderr
    assert not (tmp_path / "out").exists()


@pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")
def test_desktop_version_reports_include_concurrent_timing_and_errors(tmp_path):
    evaluation = BALANCED / "evaluation"
    result = desktop_cli(tmp_path, evaluation / "v1", evaluation / "v2")
    assert result.returncode == 0, result.stderr
    decision = json.loads((tmp_path / "out/decision.json").read_bytes())
    assert decision["action"] == "keep"
    for version in ("v1", "v2"):
        report = json.loads((tmp_path / f"out/{version}.json").read_bytes())
        assert report["decision"] == decision
        original = json.loads((evaluation / version / "main/report.json").read_bytes())
        main = decision["versions"][report["candidate"]]["main"]
        assert main["error_rate"] == original["error_rate"] == 0
        assert main["avgDecisionMs"] == original["native"]["avgDecisionMs"]
        assert main["opponentAvgDecisionMs"] == original["native"]["opponentAvgDecisionMs"]
        timing, = [row for row in decision["rows"] if report["candidate"] in row and "并发" in row]
        assert f'候选 {main["avgDecisionMs"]:.2f} 毫秒' in timing
        assert f'基准 {main["opponentAvgDecisionMs"]:.2f} 毫秒' in timing
        assert "异常率 0.00%" in timing and "不代表桌面提示延迟" in timing
