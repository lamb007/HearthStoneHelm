"""Offline ExIt CLI, using a real shard from wild_rollout.py."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def inputs():
    initial = os.getenv("HELM_WILD_INITIAL")
    shard = os.getenv("HELM_WILD_ROLLOUT")
    if not initial or not shard or not shutil.which("dotnet"):
        pytest.skip("requires .NET, HELM_WILD_INITIAL and HELM_WILD_ROLLOUT (seed 42)")
    return Path(initial), Path(shard)


@pytest.fixture
def shard_copy(inputs, tmp_path):
    initial, original = inputs
    folder = shutil.copytree(original, tmp_path / "rollout")
    return initial, folder, json.loads((folder / "manifest.json").read_bytes())


def train(initial, out, *dirs):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_exit.py", "--init", initial,
                           "--offline-dirs", *dirs, "--out", out, "--version", "exit-smoke"],
                          capture_output=True, encoding="utf-8", timeout=300)


def test_cpu_exit_updates_weights_and_reloads_a_legal_decision(inputs, tmp_path):
    import torch
    from wild_init import load_initial
    from wild_train import load_wild, sha256

    initial, shard = inputs
    baseline = initial.with_name("baseline.pt")
    before = sha256(initial)
    out = tmp_path / "train"
    result = train(initial, out, shard)
    assert result.returncode == 0, result.stderr
    manifest = json.loads((out / "manifest.json").read_bytes())
    candidate = out / "candidate.pt"
    assert sha256(initial) == sha256(baseline) == before
    assert manifest["candidate_sha256"] == sha256(candidate)
    model = load_wild(candidate)
    source = load_initial(initial)
    assert model["vocab"] == source["vocab"]
    assert not torch.equal(model["state_dict"]["card_delta.weight"], source["state_dict"]["card_delta.weight"])
    final = torch.load(out / "native/final.pt", weights_only=True, map_location="cpu")
    assert all(torch.equal(t, final["state_dict"][k]) for k, t in model["state_dict"].items())
    training = model["wild"]["training"]
    assert training == manifest["training"]
    assert training["source_sha256"] == before
    assert training["seeds"] == [42]
    assert training["games"] == 8 and training["val_games"] == 0
    assert training["epochs"] == 1
    assert training["metrics"] == [json.loads((out / "native/exit-log.jsonl").read_bytes())]
    assert training["metrics"][0]["search_policy_steps"] > 0
    assert training["metrics"][0]["optimizer_steps"] == 8
    games = shard / "rollout-42.jsonl"
    assert training["shards"][0]["shard_sha256"] == sha256(games)
    with games.open("rb") as stream:
        game = json.loads(stream.readline())
    assert set(training["decks"]) == {game["PrimaryCode"], game["OpponentCode"]}
    prediction = manifest["probe"]
    actions = game["Steps"][prediction["step"]]["Actions"]
    assert len(actions) > 1 and prediction["choice"] in range(len(actions))
    assert 0 <= prediction["win_probability"] <= 1


@pytest.mark.parametrize(("fault", "message"), [
    ("partial", "Gumbel"),
    ("legacy", "Gumbel"),
    ("empty", "empty shard"),
    ("illegal", "Invalid deck"),
    ("mode", "expected wild"),
    ("build", "260747"),
    ("seat", "seed/seat/group"),
    ("swapped", "unexpected Primary deck"),
    ("model", "collector checkpoint mismatch"),
    ("duplicate", "duplicate or unplanned"),
    ("missing", "missing 1 games"),
])
def test_refuses_broken_data_even_when_the_file_hash_matches(shard_copy, tmp_path, fault, message):
    from wild_train import sha256

    initial, folder, report = shard_copy
    path = folder / report["shard"]
    lines = path.read_bytes().splitlines()
    game = json.loads(lines[0])
    if fault == "partial":
        searched = [s for s in game["Steps"] if "SearchQ" in s]
        del searched[-1]["SearchQ"]
    if fault == "legacy":
        for step in game["Steps"]:
            for key in ("SearchQ", "SearchVisits", "RootValueLogit"):
                step.pop(key, None)
    if fault == "mode":
        game["MatchMode"] = "standard"
    if fault == "build":
        game["CardBuild"] = "old"
    if fault == "seat":
        game["Seat"] = 3
    if fault == "model":
        game["ModelSha256"] = "wrong"
    if fault == "duplicate":
        lines[-1] = lines[0]
    if fault == "missing":
        lines.pop()
    if fault == "swapped":
        for suffix in ("", "Code"):
            a, b = "Primary" + suffix, "Opponent" + suffix
            game[a], game[b] = game[b], game[a]
    lines[0] = json.dumps(game).encode()
    if fault == "illegal":
        code = game["OpponentCode"]
        report["decks"][game["Opponent"]] = "bogus"
        lines = [json.dumps(json.loads(line)).replace(code, "bogus").encode() for line in lines]
    path.write_bytes(b"\n".join(lines) + b"\n" if fault != "empty" else b"")
    report["shard_sha256"] = sha256(path)
    (folder / "manifest.json").write_text(json.dumps(report))
    out = tmp_path / "train"
    result = train(initial, out, folder)
    assert result.returncode == 2 and message in result.stderr, result.stderr
    assert not out.exists()


@pytest.mark.parametrize(("key", "value"), [
    ("vocab_sha256", "other"),
    ("model_sha256", "other"),
    ("card_build", "old"),
    ("match_mode", "standard"),
    ("shard_sha256", "wrong"),
])
def test_refuses_incompatible_rollout_manifest(shard_copy, tmp_path, key, value):
    initial, folder, report = shard_copy
    report[key] = value
    (folder / "manifest.json").write_text(json.dumps(report))
    out = tmp_path / "train"
    result = train(initial, out, folder)
    assert result.returncode == 2 and key in result.stderr
    assert not out.exists()


def test_no_unlisted_shards_or_double_counted_seeds(inputs, tmp_path):
    initial, original = inputs
    out = tmp_path / "train"
    dup = train(initial, out, original, original)
    assert dup.returncode == 2 and "repeated seed 42" in dup.stderr
    folder = tmp_path / "extra"
    shutil.copytree(original, folder)
    (folder / "sibling-legacy.jsonl").touch()
    extra = train(initial, out, folder)
    assert extra.returncode == 2 and "one offline shard" in extra.stderr
    assert not out.exists()


def test_native_validation_split_across_multiple_directories(inputs, tmp_path):
    from wild_train import sha256

    # Only exercise the native split here. This duplicate fixture is not an evaluation.
    initial, original = inputs
    folder = tmp_path / "validation"
    folder.mkdir()
    report = json.loads((original / "manifest.json").read_bytes())
    val = folder / "rollout-50.jsonl"
    with (original / report["shard"]).open("rb") as src, val.open("w") as dst:
        for line in src:
            dst.write(json.dumps(dict(json.loads(line), Seed=50)) + "\n")
    report.update(first=50, shard=val.name, shard_sha256=sha256(val))
    (folder / "manifest.json").write_text(json.dumps(report))
    out = tmp_path / "train"
    result = train(initial, out, folder)
    assert result.returncode == 2 and "No training games" in result.stderr
    result = train(initial, out, folder, original)
    assert result.returncode == 0, result.stderr
    training = json.loads((out / "manifest.json").read_bytes())["training"]
    assert training["games"] == training["val_games"] == 8
    assert training["steps"] == training["val_steps"] == report["steps"]
    assert training["seeds"] == [42, 50]
    assert len(training["shards"]) == 2
    assert training["appearances"] == training["val_appearances"] == {"暗牧": 8, "海盗战": 8}


def test_counts_native_gumbel_fallback_separately(shard_copy, tmp_path):
    from wild_train import sha256

    initial, folder, report = shard_copy
    path = folder / report["shard"]
    games = [json.loads(line) for line in path.read_bytes().splitlines()]
    searched = [s for game in games for s in game["Steps"] if sum(s.get("SearchVisits", []))]
    # Finish(-1) in AutoStoneSearch returns full arrays without a single visit.
    step = searched[0]
    step.update(SearchVisits=[0] * len(step["Actions"]), OldLogProb=-0.5)
    path.write_text("".join(json.dumps(g) + "\n" for g in games))
    report["shard_sha256"] = sha256(path)
    (folder / "manifest.json").write_text(json.dumps(report))
    out = tmp_path / "train"
    result = train(initial, out, folder)
    assert result.returncode == 0, result.stderr
    training = json.loads((out / "manifest.json").read_bytes())["training"]
    assert training["fallback_steps"] >= 1
    assert training["metrics"][0]["search_policy_steps"] == len(searched) - 1
