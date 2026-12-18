"""Exercise training through the offline CLI with actual Wild self-play."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from env_bootstrap import DEFAULT_CHECKPOINT_FILENAME, DEFAULT_CHECKPOINT_SHA256

ROOT = Path(__file__).resolve().parents[1]
STANDARD = Path(os.getenv("HELM_STANDARD_PT", ROOT / "hearthpilot/checkpoints" / DEFAULT_CHECKPOINT_FILENAME))


def train(*options):
    return subprocess.run([sys.executable, ROOT / "scripts/wild_train.py", *options],
                          capture_output=True, encoding="utf-8", timeout=120,
                          env={**os.environ, "PYTHONUTF8": "1", "OMP_NUM_THREADS": "2"})


@pytest.fixture(scope="module")
def cpu_run(tmp_path_factory):
    if not STANDARD.exists() or not shutil.which("dotnet"):
        pytest.skip("requires official standard checkpoint and .NET 10 SDK")
    tmp_path = tmp_path_factory.mktemp("wild")

    exp = ROOT / "hearthpilot/exp"
    subprocess.run(["dotnet", "build", exp, "-c", "Release"], check=True)
    decks = json.loads((exp / "standard-decks-v3722.json").read_bytes())

    def play(*names):
        path = tmp_path / f"{names[0]}.jsonl"
        deck_file = path.with_suffix(".json")
        deck_file.write_text(json.dumps({name: decks[name] for name in names}), encoding="utf-8")
        subprocess.run(["dotnet", exp / "bin/Release/net10.0/Experiment.dll", "wild-selfplay",
                        f"decks={deck_file}", "first=42", "seeds=1", f"out={path}"], check=True)
        return path

    games, probe = play("恩佐斯骑", "主厨德"), play("防战")
    out = tmp_path / "wild.pt"
    result = train("--init", STANDARD, "--games", games, "--out", out,
                   "--version", "cpu-v1", "--probe", probe)
    assert result.returncode == 0, result.stderr
    return decks, games, probe, out, result


def test_cpu_training_reloads_and_recommends_a_legal_move_for_an_unseen_deck(cpu_run):
    import torch

    decks, _, probe, out, result = cpu_run
    step = json.loads(probe.read_bytes().splitlines()[0])["Steps"]
    prediction = json.loads(result.stdout)["probe"]
    actions = step[prediction["step"]]["Actions"]
    assert len(actions) > 1
    assert prediction["choice"] in range(len(actions))
    assert 0 <= prediction["win_probability"] <= 1
    assert hashlib.sha256(STANDARD.read_bytes()).hexdigest() == DEFAULT_CHECKPOINT_SHA256
    standard = torch.load(STANDARD, weights_only=True, map_location="cpu")
    trained = torch.load(out, weights_only=True, map_location="cpu")
    assert set(trained["wild"]["training"]["decks"]) == {decks["恩佐斯骑"], decks["主厨德"]}
    assert trained["vocab"].items() >= standard["vocab"].items()
    assert trained["vocab"]["AV_100"] > len(standard["vocab"])
    semantics = standard["state_dict"]["sem_emb"]
    assert torch.equal(semantics, trained["state_dict"]["sem_emb"][:len(semantics)])
    assert not torch.equal(standard["state_dict"]["card_delta.weight"],
                           trained["state_dict"]["card_delta.weight"][:len(semantics)])


def test_refuses_overwriting_standard_or_using_wrong_build(tmp_path):
    standard = tmp_path / "standard.pt"
    standard.write_bytes(b"existing weights")
    games = tmp_path / "games.jsonl"
    games.write_text('{"MatchMode":"wild","CardBuild":"old"}', encoding="utf-8")
    options = ["--init", standard, "--games", games, "--version", "v1", "--out"]
    result = train(*options, standard)
    assert result.returncode == 2 and "already exists" in result.stderr
    assert standard.read_bytes() == b"existing weights"
    target = tmp_path / "wild.pt"
    result = train(*options, target)
    assert result.returncode == 2 and "260747" in result.stderr
    assert not target.exists()


def test_refuses_damaged_standard_model_before_training(tmp_path):
    bad = tmp_path / "bad.pt"
    bad.write_bytes(b"damaged")
    games = tmp_path / "games.jsonl"
    games.write_text('{"MatchMode":"wild","CardBuild":"260747","Winner":1,"Steps":'
                     '[{"ChosenIdx":0,"Actions":[{}],"State":{"Tokens":[],"Dense128":'
                     + json.dumps([0] * 128) + '}}],"PrimaryCode":"a","OpponentCode":"b"}')
    target = tmp_path / "wild.pt"
    result = train("--init", bad, "--games", games, "--version", "v1", "--out", target)
    assert result.returncode == 2 and "SHA-256" in result.stderr
    assert not target.exists()


def test_rejects_incompatible_feature_width_before_training(tmp_path):
    games = tmp_path / "games.jsonl"
    games.write_text('{"MatchMode":"wild","CardBuild":"260747","Winner":1,"Steps":'
                     '[{"ChosenIdx":0,"Actions":[{}],"State":{"Dense128":[1]}}],'
                     '"PrimaryCode":"a","OpponentCode":"b"}')
    target = tmp_path / "wild.pt"
    result = train("--init", STANDARD, "--games", games, "--version", "v1", "--out", target)
    assert result.returncode == 2 and "Dense128" in result.stderr
    assert not target.exists()


def test_incremental_training_updates_weights_and_keeps_all_seen_decks(cpu_run, tmp_path):
    import torch

    decks, _, new_games, base, _ = cpu_run
    before = hashlib.sha256(base.read_bytes()).hexdigest()
    new = tmp_path / "cpu-v2.pt"
    result = train("--resume", base, "--games", new_games, "--out", new, "--version", "cpu-v2")
    assert result.returncode == 0, result.stderr
    model = torch.load(new, weights_only=True, map_location="cpu")
    meta = model["wild"]
    assert meta["version"] == "cpu-v2" and meta["kind"] == "general"
    training = meta["training"]
    assert training["source_version"] == "cpu-v1"
    assert training["source_sha256"] == before == hashlib.sha256(base.read_bytes()).hexdigest()
    assert training["games"] == 2 and training["batch_decks"] == [decks["防战"]]
    assert set(training["decks"]) == {decks["恩佐斯骑"], decks["主厨德"], decks["防战"]}
    assert 0 <= json.loads(result.stdout)["probe"]["win_probability"] <= 1
    source = torch.load(base, weights_only=True, map_location="cpu")
    assert not torch.equal(source["state_dict"]["card_delta.weight"], model["state_dict"]["card_delta.weight"])


def test_specialist_learns_only_target_seats_within_mixed_games(cpu_run, tmp_path):
    import torch

    decks, games, unrelated, base, _ = cpu_run
    target = decks["主厨德"]
    mixed = tmp_path / "mixed.jsonl"
    mixed.write_bytes(unrelated.read_bytes() + games.read_bytes())
    new = tmp_path / "special.pt"
    before = hashlib.sha256(base.read_bytes()).hexdigest()
    result = train("--resume", base, "--games", mixed, "--specialist", target,
                   "--out", new, "--version", "druid-v1")
    assert result.returncode == 0, result.stderr
    model = torch.load(new, weights_only=True, map_location="cpu")
    meta = model["wild"]
    assert meta["kind"] == "specialist" and meta["deck_code"] == target
    training = meta["training"]
    assert training["source_version"] == "cpu-v1"
    assert training["source_sha256"] == before == hashlib.sha256(base.read_bytes()).hexdigest()
    assert training["games"] == 2 and decks["防战"] not in training["decks"]
    first, second = map(json.loads, games.read_bytes().splitlines())
    assert first["OpponentCode"] == second["OpponentCode"] == target
    assert first["Seat"] == 1 and second["Seat"] == 2
    assert training["steps"] == (sum(s["Seat"] == 2 for s in first["Steps"])
                                 + sum(s["Seat"] == 1 for s in second["Steps"]))
    prediction = json.loads(result.stdout)["probe"]
    step = first["Steps"][prediction["step"]]
    assert step["Seat"] == 2 and prediction["choice"] in range(len(step["Actions"]))


def test_refuses_invalid_code_even_when_it_matches_the_training_data(cpu_run, tmp_path):
    _, games, _, base, _ = cpu_run
    game = json.loads(games.read_bytes().splitlines()[0])
    game["PrimaryCode"] = "not-a-deck"
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps(game), encoding="utf-8")
    new = tmp_path / "bad.pt"
    before = hashlib.sha256(base.read_bytes()).hexdigest()
    result = train("--resume", base, "--games", bad, "--specialist", "not-a-deck",
                   "--out", new, "--version", "v2")
    assert result.returncode == 2 and "Invalid deck" in result.stderr
    assert not new.exists()
    assert hashlib.sha256(base.read_bytes()).hexdigest() == before


def test_rejects_standard_or_incompatible_wild_as_resume_source(cpu_run, tmp_path):
    import torch

    _, games, _, base, _ = cpu_run
    model = torch.load(base, weights_only=True, map_location="cpu")
    model["wild"]["card_build"] = "old"
    bad = tmp_path / "old.pt"
    torch.save(model, bad)
    new = tmp_path / "new.pt"
    for source in (STANDARD, bad):
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        result = train("--resume", source, "--games", games, "--out", new, "--version", "v2")
        assert result.returncode == 2 and "260747" in result.stderr
        assert not new.exists()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_initial_training_rejects_malformed_deck_codes(cpu_run, tmp_path):
    _, _, probe, _, _ = cpu_run
    game = json.loads(probe.read_bytes().splitlines()[0])
    game["PrimaryCode"] = "broken"
    games = tmp_path / "broken.jsonl"
    games.write_text(json.dumps(game))
    target = tmp_path / "wild.pt"
    result = train("--init", STANDARD, "--games", games, "--out", target, "--version", "broken")
    assert result.returncode == 2 and "Invalid deck broken" in result.stderr
    assert not target.exists()


def test_card_only_transfer_keeps_the_pretrained_decision_network(cpu_run, tmp_path):
    import torch

    _, _, _, trained, _ = cpu_run
    target = tmp_path / "card-only.pt"
    args = [sys.executable, ROOT / "scripts/wild_card_transfer.py", "--init", STANDARD,
            "--trained", trained, "--version", "card-only", "--out", target]
    subprocess.run(args, check=True, timeout=120)
    result = torch.load(target, weights_only=True, map_location="cpu")
    source = torch.load(trained, weights_only=True, map_location="cpu")
    original = torch.load(STANDARD, weights_only=True, map_location="cpu")
    assert result["vocab"] == source["vocab"]
    assert result["wild"]["version"] == "card-only"
    assert result["wild"]["training"]["decks"] == source["wild"]["training"]["decks"]
    for name, tensor in result["state_dict"].items():
        if name == "card_delta.weight":
            assert torch.equal(tensor, source["state_dict"][name])
        else:
            reference = original["state_dict"][name]
            assert torch.equal(tensor[:len(reference)] if tensor.ndim else tensor, reference)
    digest = hashlib.sha256(target.read_bytes()).digest()
    assert subprocess.run(args, timeout=120).returncode != 0
    assert hashlib.sha256(target.read_bytes()).digest() == digest
