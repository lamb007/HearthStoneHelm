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


@pytest.mark.skipif(not STANDARD.exists() or not shutil.which("dotnet"),
                    reason="requires official standard checkpoint and .NET 10 SDK")
def test_cpu_training_reloads_and_recommends_a_legal_move_for_an_unseen_deck(tmp_path):
    import torch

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
