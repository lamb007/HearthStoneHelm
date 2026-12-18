"""Public run directory and CLI for the balanced Wild ExIt experiment."""
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")


def run_cli(action, run, *args, error=None):
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_balanced.py", action, "--run", run, *args],
                            capture_output=True, encoding="utf-8", timeout=1200)
    if error is not None:
        assert result.returncode == 2 and error in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr


@pytest.fixture(scope="module")
def decks(tmp_path_factory):
    folder = tmp_path_factory.mktemp("decks")
    subprocess.run([sys.executable, ROOT / "scripts/wild_decks.py", "--out", folder], check=True)
    return folder / "decks.json"


def test_native_schedule_covers_every_ordered_pair_after_validation_split(decks, tmp_path):
    run = tmp_path / "run"
    run_cli("plan", run, "--decks", decks, "--shard-seeds", "56")
    plan = json.loads((run / "plan.json").read_bytes())
    assert len(plan["shards"]) == 11
    rows = [json.loads(line) for line in (run / "schedule.jsonl").read_bytes().splitlines()]
    seeds = list(range(8200000, 8200552)) + list(range(8200552, 8201103, 10))
    assert len(rows) == 4864
    assert [(r["Seed"], r["Seat"], r["GroupId"]) for r in rows] == list(
        itertools.product(seeds, (1, 2), range(4)))
    train = [r for r in rows if r["Seed"] % 10]
    val = [r for r in rows if not r["Seed"] % 10]
    assert len(train) == 4416 and len(val) == 448
    names = set(json.loads(decks.read_bytes()))
    assert Counter((r["Primary"], r["Opponent"]) for r in train) == {
        pair: 8 for pair in itertools.permutations(names, 2)}
    assert len({r["Primary"] for r in val}) == 12
    assert {r[k] for k in ("Primary", "Opponent") for r in val} == names


@pytest.fixture(scope="module")
def smoke(decks, tmp_path_factory):
    if not os.getenv("HELM_WILD_INITIAL"):
        pytest.skip("set HELM_WILD_INITIAL to wild-init-v1/initial.pt")
    run = tmp_path_factory.mktemp("smoke") / "run"
    run_cli("plan", run, "--decks", decks, "--smoke")
    args = ["--init", os.environ["HELM_WILD_INITIAL"], "--device", "cpu", "--workers", "8"]
    run_cli("sample", run, *args, "--limit", "1")
    first = run / "shards/8194480/manifest.json"
    unchanged = first.read_bytes()
    run_cli("sample", run, *args, "--timeout", "1", error="timed out")
    run_cli("sample", run, *args)
    return run, unchanged


def test_resume_only_retries_failed_batch_and_collects_strided_seeds(smoke):
    run, unchanged = smoke
    assert (run / "shards/8194480/manifest.json").read_bytes() == unchanged
    assert len(list((run / "failed").glob("*/manifest.json"))) == 1
    second = run / "shards/8195112"
    report = json.loads((second / "manifest.json").read_bytes())
    assert report["complete"] and report["games"] == 16
    with (second / report["shard"]).open("rb") as stream:
        assert Counter(json.loads(line)["Seed"] for line in stream) == {8195112: 8, 8195122: 8}


def test_retried_run_trains_once_on_both_sides_and_reloads_legal_decision(smoke, tmp_path):
    run, _ = smoke
    out = tmp_path / "candidate"
    run_cli("train", run, "--init", os.environ["HELM_WILD_INITIAL"], "--device", "cpu",
            "--version", "balanced-smoke", "--out", out)
    report = json.loads((out / "manifest.json").read_bytes())
    training = report["training"]
    assert training["seeds"] == [8194480, 8195112, 8195122]
    assert training["games"] == 16 and training["val_games"] == 8
    assert len(training["shards"]) == 2
    assert training["appearances"] == {"暗牧": 8, "海盗战": 8, "幻术贼": 8, "宇宙吼萨": 8}
    assert training["val_appearances"] == {"铺场瞎": 8, "海盗战": 8}
    assert [epoch["optimizer_steps"] for epoch in training["metrics"]] == [4]
    with (run / "shards/8195112/rollout-8195112.jsonl").open("rb") as stream:
        first = json.loads(stream.readline())
    probe = report["probe"]
    assert probe["choice"] in range(len(first["Steps"][probe["step"]]["Actions"]))


def test_training_rejects_missing_or_unplanned_shards_before_starting_experiment(decks, tmp_path):
    if not os.getenv("HELM_WILD_INITIAL"):
        pytest.skip("set HELM_WILD_INITIAL to wild-init-v1/initial.pt")
    run, out = tmp_path / "run", tmp_path / "candidate"
    run_cli("plan", run, "--decks", decks)
    args = ["--init", os.environ["HELM_WILD_INITIAL"], "--device", "cuda", "--version", "candidate", "--out", out]
    run_cli("train", run, *args, error="missing shard 8200000")
    (run / "shards/duplicate").mkdir(parents=True)
    run_cli("train", run, *args, error="unexpected shard duplicate")
    assert not out.exists()
