"""Wild Gumbel self-play through the native worker and offline ExIt reader."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "hearthpilot/exp"
pytestmark = pytest.mark.skipif(not shutil.which("dotnet"), reason="requires .NET 10 SDK")


@pytest.fixture(scope="module")
def worker():
    subprocess.run(["dotnet", "build", EXP, "-c", "Release"], check=True)
    return EXP / "bin/Release/net10.0/Experiment.dll"


def test_wild_rollout_applies_wild_bans_before_contacting_model(worker, tmp_path):
    decks = tmp_path / "decks.json"
    codes = json.loads((EXP / "standard-decks-v3722.json").read_bytes())
    decks.write_text(json.dumps({"banned": codes["克苏恩术"]}))
    out = tmp_path / "rollout-1.jsonl"
    result = subprocess.run(["dotnet", worker, "autostone-rollout", "match_mode=wild",
                             f"decks={decks}", f"out={out}"], capture_output=True, encoding="utf-8")
    assert result.returncode != 0
    assert "JAIL_509" in result.stderr and "banned" in result.stderr
    assert not out.exists()


@pytest.mark.parametrize("mode", ["wild", "standard"])
def test_only_wild_rollout_adds_stack_traces_to_game_errors(worker, tmp_path, mode):
    from wild_scan import SAMPLES, read_decks

    decks = EXP / "standard-decks-v3722.json"
    if mode == "wild":
        decks = tmp_path / "decks.json"
        decks.write_text(json.dumps({"暗牧": read_decks(SAMPLES)["暗牧"]}))
    # Reserve a local port without listening, so each match fails at the model connection.
    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        model = f"gpu:127.0.0.1:{endpoint.getsockname()[1]}/0"
        result = subprocess.run(["dotnet", worker, "autostone-rollout", f"match_mode={mode}",
                                 f"decks={decks}", f"model={model}", "first=42", "workers=2",
                                 f"out={tmp_path / 'games.jsonl'}"], capture_output=True, encoding="utf-8",
                                timeout=60)
    assert result.returncode == 1, result.stderr
    stats = json.loads(result.stdout)
    assert stats["games"] == 0 and stats["errors"] == 2
    errors = result.stderr.split("seed 42 seat ")[1:]
    assert sorted(error[0] for error in errors) == ["1", "2"]
    for error in errors:
        assert error[1:].startswith(" group 0: SocketException: ")
        assert ("System.Net.Sockets." in error) == (mode == "wild")


@pytest.fixture
def initial():
    path = os.getenv("HELM_WILD_INITIAL")
    if not path:
        pytest.skip("set HELM_WILD_INITIAL to initial.pt from wild_init.py")
    return Path(path)


def test_cpu_gumbel_selfplay_is_readable_by_offline_exit(worker, initial, tmp_path):
    from wild_scan import SAMPLES, read_decks
    from wild_train import auto, sha256

    codes = read_decks(SAMPLES)
    decks = tmp_path / "decks.json"
    decks.write_text(json.dumps({k: codes[k] for k in ("海盗战", "暗牧")}))
    out = tmp_path / "rollouts"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_rollout.py", "--init", initial,
                             "--decks", decks, "--first", "42", "--workers", "4", "--seeds", "1",
                             "--device", "cpu", "--out", out], capture_output=True, encoding="utf-8",
                            timeout=900)
    assert result.returncode == 0, result.stderr
    report = json.loads((out / "manifest.json").read_bytes())
    assert report["planned"] == report["games"] == 8
    assert report["errors"] == 0 and report["complete"]
    assert report["shard_sha256"] == sha256(out / report["shard"])
    train, val = auto.index_offline_games([(out, None)])
    assert len(train) == 8 and not val
    games = auto.load_indexed_games(train)
    assert {(g["Seed"], g["Seat"], g["GroupId"]) for g in games} == {
        (42, seat, group) for seat in (1, 2) for group in range(4)}
    for g in games:
        assert (g["MatchMode"], g["CardBuild"], g["ModelSha256"]) == ("wild", "260747", sha256(initial))
        assert {g["Primary"], g["Opponent"]} == {"海盗战", "暗牧"}
        for key in ("Primary", "Opponent"):
            assert g[key + "Code"] == codes[g[key]]
        assert g["Winner"] in (0, 1, 2)
        assert {step["Seat"] for step in g["Steps"]} == {1, 2}
        assert all(step["ChosenIdx"] in range(len(step["Actions"])) for step in g["Steps"])
        searched = [step for step in g["Steps"] if sum(step.get("SearchVisits", []))]
        assert searched and all("RootValueLogit" in step for step in searched)
        assert all(len(s["Actions"]) == len(s["SearchQ"]) == len(s["SearchVisits"]) for s in searched)
        assert 16 in {sum(s["SearchVisits"]) for s in searched}


def test_default_rollout_reads_standard_decks(worker, tmp_path):
    from types import SimpleNamespace
    from wild_train import auto

    path = os.getenv("HELM_STANDARD_PT")
    if not path:
        pytest.skip("set HELM_STANDARD_PT to the official standard checkpoint")
    out = tmp_path / "rollout-standard.jsonl"
    args = SimpleNamespace(port=0, device="cpu", bf16=False, compile=False, worker=worker, dotnet="dotnet")
    with auto.gpu_server(args, Path(path)) as port:
        command = auto.worker_command(args, "autostone-rollout", model=f"gpu:127.0.0.1:{port}/0",
                                      first=42, seeds=1, decks=EXP / "standard-decks-v3722.json", out=out)
        stats = auto.run_worker(command, timeout=300)
    assert stats["games"] == 2 and stats["errors"] == 0
    train, val = auto.index_offline_games([(tmp_path, None)])
    assert len(train) == 2 and not val
    for game in auto.load_indexed_games(train):
        assert "MatchMode" not in game and "ModelSha256" not in game


def test_timed_out_rollout_is_never_an_offline_shard(worker, initial, tmp_path):
    from wild_scan import SAMPLES, read_decks
    from wild_train import auto

    decks = tmp_path / "decks.json"
    decks.write_text(json.dumps({"暗牧": read_decks(SAMPLES)["暗牧"]}))
    out = tmp_path / "failed"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_rollout.py", "--init", initial,
                             "--decks", decks, "--first", "42", "--seeds", "1", "--timeout", "1",
                             "--out", out], capture_output=True, encoding="utf-8", timeout=90)
    assert result.returncode != 0
    report = json.loads((out / "manifest.json").read_bytes())
    assert not report["complete"] and "timed out" in report["error"]
    assert report["errors"] + report["games"] == report["planned"] == 8
    assert not auto.offline_rollout_shards(out)
