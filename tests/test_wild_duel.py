"""Native cross-deck evaluation via the published CLIs."""
import base64
import hashlib
import os
import sys
import json
import shutil
import socket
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


def test_default_duel_uses_standard_decks(tmp_path):
    from wild_native import auto, build_worker, server_options

    if not (path := os.getenv("HELM_STANDARD_PT")):
        pytest.skip("set HELM_STANDARD_PT to the official standard checkpoint")
    # 克苏恩术 contains JAIL_509, which is banned in Wild. Omit match_mode.
    catalog = json.loads((EXP / "standard-decks-v3722.json").read_bytes())
    pair = {name: catalog[name] for name in ("克苏恩术", "防战")}
    decks = tmp_path / "standard.json"
    decks.write_text(json.dumps(pair))
    out = tmp_path / "games.jsonl"
    worker = build_worker()
    with auto.gpu_server(server_options("cpu"), Path(path), Path(path)) as port:
        command = auto.worker_command(worker, "autostone-duel", decks=decks, first=42, seeds=1, workers=2,
                                      model=f"gpu:127.0.0.1:{port}/0", opp_model=f"gpu:127.0.0.1:{port}/1",
                                      out=out)
        stats = auto.run_worker(command, timeout=300)
    assert stats["valid"] == 2 and stats["errors"] == 0
    games = [json.loads(line) for line in out.read_bytes().splitlines()]
    assert sorted(game["Seat"] for game in games) == [1, 2]
    assert all({game["Primary"], game["Opponent"]} == pair.keys() for game in games)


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


@pytest.mark.parametrize("mode, cross", [("wild", True), ("wild", False), ("standard", False)])
def test_only_wild_cross_failures_log_stack_and_chosen_legal_indices(tmp_path, decks, mode, cross):
    output = tmp_path / "games.jsonl"
    if mode == "standard":
        decks = EXP / "standard-decks-v3722.json"
    args = [f"match_mode={mode}", f"decks={decks}", "workers=4", "first=42", "seeds=1",
            "opp_meta_spec=", "opp_tf=", f"out={output}"]
    if cross:
        pairs = tmp_path / "pairs.json"
        pairs.write_text('[["海盗战", "暗牧"]]', encoding="utf-8")
        args += [f"cross_pairs={pairs}", "model_sha256=candidate", "opp_model_sha256=baseline"]

    # The local v5 opponent can finish its mulligan before the candidate's first connection fails.
    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        model = f"gpu:127.0.0.1:{endpoint.getsockname()[1]}/0"
        result = subprocess.run(["dotnet", "run", "-c", "Release", "--", "autostone-duel",
                                 f"model={model}", *args], cwd=EXP, capture_output=True,
                                encoding="utf-8", timeout=120)
    assert result.returncode == 1, result.stderr
    stats = json.loads(result.stdout.splitlines()[-1])
    games = 4 if cross else 2
    assert stats["valid"] == 0 and stats["errors"] == stats["games"] == games
    rows = [json.loads(line) for line in output.read_bytes().splitlines()]
    errors = result.stderr.split("seed 42 seat ")[1:]
    assert len(rows) == len(errors) == games
    mulligans = []
    for block in errors:
        header, *details = block.splitlines()
        seat = int(header[0])
        assert header[1:].startswith(": SocketException: ")
        if cross:
            assert "System.Net.Sockets." in block
            ownership, indices = details[0].split(" legal_indices=")
            row, = (r for r in rows if r["Seat"] == seat and ownership == f'ownership={r["Ownership"]}')
            actions = json.loads(indices)
            mulligans.append(len(actions))
            assert all(i >= 0 for i in actions)
        else:
            assert not details
            row, = (r for r in rows if r["Seat"] == seat)
        assert header[3:] == row["Error"]
    if cross:
        assert sorted(mulligans) == [0, 0, 1, 1]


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
@pytest.mark.parametrize("seed, options", [(43, []), (50, ["--cross"])], ids=["training", "validation"])
def test_evaluation_excludes_known_training_seeds_from_checkpoint(tmp_path, decks, seed, options):
    import torch

    data = torch.load(CANDIDATE, map_location="cpu", weights_only=True)
    data["wild"]["training"]["seeds"] = [20, seed]
    candidate = tmp_path / "candidate.pt"
    torch.save(data, candidate)
    out = tmp_path / "run"
    result = duel(decks, out, "--candidate", candidate, "--baseline", BASELINE, "--seeds", "2",
                  "--first", str(seed - 1), "--timeout", "0.001", *options)
    assert result.returncode == 2 and "overlap" in result.stderr and str(seed) in result.stderr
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


def test_cross_schedule_rotates_all_24_verified_decks_equally(tmp_path):
    from collections import Counter, defaultdict

    source = ROOT / "fixtures/wild-exit/evaluation/decks.json"
    out = tmp_path / "plan"
    result = duel(source, out, "--cross", "--schedule-only", "--seeds", "276")
    assert result.returncode == 0, result.stderr
    groups = defaultdict(list)
    counts = Counter()
    pairs = set()
    for line in (out / "schedule.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        a, b = row["Primary"], row["Opponent"]
        assert a != b
        groups[row["Seed"]].append((row["Ownership"], row["Seat"], a, b))
        counts[a] += 1
        pairs.add(frozenset((a, b)))
    assert set(groups) == set(range(42, 318))
    assert len(pairs) == 276
    assert counts == dict.fromkeys(json.loads(source.read_bytes()), 46)
    for games in groups.values():
        _, _, a, b = min(games)
        assert sorted(games) == [(0, 1, a, b), (0, 2, a, b), (1, 1, b, a), (1, 2, b, a)]


@requires_models
def test_cpu_cross_duel_uses_requested_pair_and_keeps_both_ownerships(tmp_path, decks):
    pairs = tmp_path / "pairs.json"
    pairs.write_text('[["暗牧", "海盗战"]]', encoding="utf-8")
    out = tmp_path / "run"
    result = duel(decks, out, "--candidate", CANDIDATE, "--baseline", BASELINE, "--workers", "4",
                  "--cross", "--profile", "advisor", "--seeds", "1", "--pairs", pairs)
    assert result.returncode == 0, result.stderr
    assert "legal_indices=" not in result.stderr
    rows = [json.loads(line) for line in (out / "games.jsonl").read_bytes().splitlines()]
    assert sorted((r["Seed"], r["Ownership"], r["Seat"], r["Primary"], r["Opponent"]) for r in rows) == [
        (42, 0, 1, "暗牧", "海盗战"), (42, 0, 2, "暗牧", "海盗战"),
        (42, 1, 1, "海盗战", "暗牧"), (42, 1, 2, "海盗战", "暗牧"),
    ]
    report = json.loads((out / "report.json").read_bytes())
    for role, path in (("candidate", CANDIDATE), ("baseline", BASELINE)):
        assert report[role + "_sha256"] == hashlib.sha256(Path(path).read_bytes()).hexdigest()
    assert report["complete"] and report["native"]["valid"] == 4 and report["native"]["paired_seeds"] == 1
    expected = dict(search_mode="gumbel", rollout_k=16, gumbel_m=8, lethal_k=64, q_agg="world2max",
                    eot_eval="delta", q_norm="minmax", delta_v_beta=0, lethal_ms=15, plan_reuse=1,
                    mull_draws=16, ev_rerank_top=4, ev_prior_lambda=0.002, ev_worlds=12)
    assert report["search"] == report["baseline_search"] == expected
    assert (report["profile"], report["candidate_slot"], report["baseline_slot"]) == ("advisor", 0, 1)
    for row in rows:
        assert (row["Profile"], row["CandidateSlot"], row["BaselineSlot"]) == ("advisor", 0, 1)
        assert row["CandidateSearch"] == row["BaselineSearch"] == expected
        assert row["AvgDecisionMs"] > 0 and row["Winner"] in (0, 1, 2)
        assert row["OpponentAvgDecisionMs"] > 0 and row["OpponentSteps"] > 0
        assert row["CandidateSha256"] == report["candidate_sha256"]
        assert row["BaselineSha256"] == report["baseline_sha256"]
        assert row["DecksSha256"] == report["decks_sha256"]


def test_cross_analysis_counts_draws_excludes_bad_results_and_pairs_only_complete_groups(tmp_path, decks):
    def game(seed, owner, seat, winner, **fields):
        primary, opponent = ("暗牧", "海盗战") if owner else ("海盗战", "暗牧")
        return dict(Seed=seed, Ownership=owner, Seat=seat, Primary=primary, Opponent=opponent,
                    Winner=winner, AvgDecisionMs=4, Steps=5) | fields

    rows = [
        game(42, 0, 1, 1), game(42, 0, 2, 0), game(42, 1, 1, 2), game(42, 1, 2, 2),
        game(43, 0, 1, 1), game(43, 0, 2, 2), game(43, 1, 1, 1), game(43, 1, 2, 1),
        game(44, 0, 1, 0), game(44, 0, 2, 1),
        game(45, 0, 1, 1), game(45, 0, 1, 2), game(45, 0, 2, -1, Error="timeout"),
        game(45, 1, 1, 1, Primary="海盗战", Opponent="暗牧"), game(45, 1, 2, 2, TimedTurns=1.5),
    ]
    source = tmp_path / "games.jsonl"
    source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    labels = tmp_path / "types.json"
    labels.write_text('{"海盗战":"快攻", "暗牧":"快攻"}', encoding="utf-8")
    out = tmp_path / "analysis"
    result = duel(decks, out, "--cross", "--seeds", "4", "--analyze-only", source, "--archetypes", labels)
    assert result.returncode == 1, result.stderr
    assert source.read_bytes() == (out / "games.jsonl").read_bytes()
    report = json.loads((out / "report.json").read_bytes())
    assert "profile" not in report and "search" not in report
    assert not report["complete"] and report["error_rate"] == 6 / 16
    assert sorted(a["kind"] for a in report["anomalies"]) == [
        "duplicate", "malformed", "missing", "missing", "timeout", "wrong_decks",
    ]
    native = report["native"]
    assert (native["games"], native["valid"], native["wins"], report["losses"], native["draws"]) == (16, 10, 5, 3, 2)
    assert native["winrate"] == 0.5 and native["avgDecisionMs"] == 4
    assert native["S1"]["wins"] == 3 and native["S2"]["wins"] == 2
    assert native["paired_seeds"] == 2 and native["mean_seed_wr"] == 0.625
    assert native["seed_wr_ci95"] == pytest.approx([0.3800045, 0.8699955])
    assert native["seed_win_counts"] == [0, 0, 1, 1, 0]
    assert report["decks"]["海盗战"]["candidate"]["winrate"] == 3/6
    assert report["decks"]["海盗战"]["baseline"]["winrate"] == 2/4
    assert report["archetypes"]["快攻"]["candidate"]["winrate"] == 5/10
    assert report["archetypes"]["快攻"]["baseline"]["winrate"] == 3/10


def test_cross_analysis_rejects_mixed_weights_without_scoring_the_wrong_model(tmp_path, decks):
    source = tmp_path / "games.jsonl"
    labels = ["海盗战", "暗牧"]
    games = [dict(Seed=42, Seat=seat, Ownership=i, Primary=labels[i], Opponent=labels[1-i], Winner=1,
                  Steps=2, AvgDecisionMs=3, OpponentSteps=3, OpponentAvgDecisionMs=5, CandidateSha256="a"*64,
                  BaselineSha256="b"*64, DecksSha256=hashlib.sha256(decks.read_bytes()).hexdigest())
             for i in range(2) for seat in (1, 2)]
    games[-1]["CandidateSha256"] = "c"*64
    source.write_text("\n".join(map(json.dumps, games)), encoding="utf-8")
    out = tmp_path / "analysis"
    result = duel(decks, out, "--cross", "--seeds", "1", "--analyze-only", source)
    assert result.returncode == 1, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert not report["complete"] and report["anomalies"][0]["kind"] == "wrong_models"
    assert report["native"]["paired_seeds"] == 0


def test_native_windows_schedule_preserves_archived_bytes(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from wild_native import duel_schedule

    original = ROOT / "fixtures/wild-exit/evaluation"
    expected = (original / "schedule.jsonl").read_bytes()
    output = tmp_path / "schedule.jsonl"

    def windows_worker(*args, **kwargs):
        output.write_bytes(expected.replace(b"\n", b"\r\n"))

    monkeypatch.setattr(subprocess, "run", windows_worker)
    worker = SimpleNamespace(dotnet="dotnet", worker=tmp_path / "Experiment.dll")
    _, plan = duel_schedule(worker, original / "decks.json", 7800000, 200, output)
    assert len(plan) == 400
    assert output.read_bytes() == expected


def test_offline_recheck_matches_first_wild_exit_evaluation(tmp_path):
    original = ROOT / "fixtures/wild-exit/evaluation"
    out = tmp_path / "analysis"
    result = duel(original / "decks.json", out, "--analyze-only", original / "games.jsonl",
                  "--first", "7800000", "--seeds", "200")
    assert result.returncode == 0, result.stderr
    archived = json.loads((original / "report.json").read_bytes())
    report = json.loads((out / "report.json").read_bytes())
    assert (original / "schedule.jsonl").read_bytes() == (out / "schedule.jsonl").read_bytes()
    assert report["complete"] and report["decks"] == archived["decks"]
    native = report["native"]
    assert native == dict(archived["native"], seconds=None)
    assert (native["valid"], native["wins"], native["paired_seeds"]) == (400, 199, 200)


@requires_models
def test_cpu_cross_beam_keeps_original_budget_when_swapping_same_weight_slots(tmp_path, decks):
    out = tmp_path / "beam"
    result = duel(decks, out, "--candidate", CANDIDATE, "--baseline", CANDIDATE, "--workers", "4",
                  "--cross", "--profile", "beam_ev", "--swap-slots", "--seeds", "1")
    assert result.returncode == 0, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert report["candidate_sha256"] == report["baseline_sha256"]
    assert (report["profile"], report["candidate_slot"], report["baseline_slot"]) == ("beam_ev", 1, 0)
    original = json.loads((ROOT / "fixtures/wild-exit/evaluation/report.json").read_bytes())
    assert report["search"] == report["baseline_search"] == dict(original["search"], ev_prior_lambda=0)
    rows = [json.loads(line) for line in (out / "games.jsonl").read_bytes().splitlines()]
    assert report["complete"] and len(rows) == 4
    for row in rows:
        assert (row["Profile"], row["CandidateSlot"], row["BaselineSlot"]) == ("beam_ev", 1, 0)
        assert row["CandidateSearch"] == row["BaselineSearch"] == report["search"]


def test_cross_replay_rejects_configuration_drift_per_game(tmp_path, decks):
    budget = dict(search_mode="gumbel", rollout_k=16, gumbel_m=8, lethal_k=64, q_agg="world2max",
                  eot_eval="delta", q_norm="minmax", delta_v_beta=0, lethal_ms=15, plan_reuse=1,
                  mull_draws=16, ev_rerank_top=4, ev_prior_lambda=0.002, ev_worlds=12)
    labels = ["海盗战", "暗牧"]
    games = [dict(Seed=seed, Seat=seat, Ownership=i, Primary=labels[i], Opponent=labels[1-i], Winner=1,
                  Profile="advisor", CandidateSlot=0, BaselineSlot=1, CandidateSearch=budget, BaselineSearch=budget)
             for seed in (42, 43) for i in range(2) for seat in (1, 2)]
    games[0]["BaselineSearch"] = dict(budget, ev_prior_lambda=0)
    games[1]["Profile"] = "beam_ev"
    games[2]["CandidateSearch"] = dict(budget, beam_w=8)
    games[3]["BaselineSlot"] = 0
    source = tmp_path / "games.jsonl"
    source.write_text("\n".join(map(json.dumps, games)), encoding="utf-8")
    out = tmp_path / "analysis"
    result = duel(decks, out, "--cross", "--profile", "advisor", "--seeds", "2", "--analyze-only", source)
    assert result.returncode == 1, result.stderr
    report = json.loads((out / "report.json").read_bytes())
    assert not report["complete"] and report["native"]["paired_seeds"] == 1
    assert report["native"]["valid"] == 4
    assert [a["kind"] for a in report["anomalies"]] == ["wrong_profile"] * 4


def test_duel_profiles_are_exclusive_to_cross_protocol(tmp_path, decks):
    out = tmp_path / "bad"
    result = duel(decks, out, "--schedule-only", "--profile", "advisor", "--swap-slots", "--seeds", "1")
    assert result.returncode == 2 and "--cross" in result.stderr
    assert not out.exists()


def test_profiled_cross_replay_requires_timing_for_each_active_side(tmp_path):
    main = ROOT / "fixtures/wild-balanced/evaluation/v2/main"
    with (main / "games.jsonl").open(encoding="utf-8") as stream:
        games = [game for game in map(json.loads, stream) if game["Seed"] == 9200000]
    assert games[0]["Steps"] > 0 and games[1]["OpponentSteps"] > 0
    del games[0]["AvgDecisionMs"]
    games[1]["OpponentAvgDecisionMs"] = None
    games[2].update(OpponentSteps=0, OpponentAvgDecisionMs=None)
    source = tmp_path / "games.jsonl"
    source.write_text("\n".join(map(json.dumps, games)), encoding="utf-8")
    out = tmp_path / "analysis"
    result = duel(main / "decks.json", out, "--cross", "--first", "9200000", "--seeds", "1",
                  "--pairs", main / "pairs.json", "--analyze-only", source)
    assert result.returncode == 1, result.stderr
    assert (out / "games.jsonl").read_bytes() == source.read_bytes()
    report = json.loads((out / "report.json").read_bytes())
    assert not report["complete"] and report["error_rate"] == 0.5
    assert report["native"]["valid"] == 2 and report["native"]["paired_seeds"] == 0
    assert [a["kind"] for a in report["anomalies"]] == ["malformed", "malformed"]
