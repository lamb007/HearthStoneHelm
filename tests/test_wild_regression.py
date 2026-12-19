"""Small hand-scored cross duels through the public regression CLI."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TRAINING = {"A": "a", "B": "b"}
HOLDOUT = {"C": "c"}


def put(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def score(folder, first, decks, pairs, winners):
    folder.mkdir()
    put(folder / "decks.json", decks)
    put(folder / "pairs.json", pairs)
    put(folder / "archetypes.json", {k: "Aggro" for k in decks})
    plan, games = [], []
    for i, group in enumerate(winners):
        pair = pairs[i % len(pairs)]
        for (own, seat), winner in zip(product((0, 1), (1, 2)), group, strict=True):
            match = dict(Seed=first+i, Seat=seat, Ownership=own, Primary=pair[own], Opponent=pair[1-own])
            plan.append(json.dumps(match))
            games.append(json.dumps(dict(match, Winner=winner)))
    (folder / "schedule.jsonl").write_text("\n".join(plan))
    (folder / "games.jsonl").write_text("\n".join(reversed(games)))
    hashes = {p.stem + "_sha256": sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    put(folder / "report.json", dict(first=first, seeds=len(winners), cross=True, complete=True,
                                     planned=len(plan), anomalies=[], **hashes))


def run(root, *extra, success=True):
    put(root / "example.json", HOLDOUT)
    out = root / "out"
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_regression.py",
                             "--main", root / "main", "--holdout", root / "holdout",
                             "--example", root / "example.json", "--version", "sample",
                             "--recheck-first", "5000", "--rounds", "1", "--out", out, *extra],
                            capture_output=True, text=True, timeout=90)
    if success:
        assert result.returncode == 0, result.stderr
        return json.loads((out / "report.json").read_bytes())
    assert result.returncode == 2 and not out.exists(), result.stderr
    return result.stderr


def setup(root, main, holdout=("1200", "2100")):
    score(root / "main", 100, TRAINING, [["A", "B"]], [list(map(int, v)) for v in main])
    score(root / "holdout", 2000, TRAINING | HOLDOUT, list(product(HOLDOUT, TRAINING)),
          [list(map(int, v)) for v in holdout])


def test_compare_same_deck_and_seat_and_only_count_own_holdout(tmp_path):
    setup(tmp_path, ["1201"])
    report = run(tmp_path)
    assert report["formal"] is False
    a, b = report["decks"].values()
    assert a["candidate"]["wins"] == 2 and a["baseline"]["wins"] == 1
    assert a["baseline"]["draws"] == 1 and a["delta_pp"] == 50
    assert a["S1"]["both_win"] == 1 and a["S2"]["candidate_only"] == 1
    assert b["candidate"]["draws"] == 1 and b["delta_pp"] == 0
    assert report["archetypes"]["Aggro"]["delta_pp"] == 25
    held = report["holdout"]
    assert held["candidate"]["games"] == held["baseline"]["games"] == 4
    assert held["candidate"]["wins"] == 2 and held["baseline"]["draws"] == 4
    assert held["delta_pp"] == 50
    assert report["status"] == "passed" and report["triggers"] == []


def test_minus_five_points_inclusive_and_preserve_triggered_pairs(tmp_path):
    setup(tmp_path, ["0001"] + ["0000"] * 9, ["0001"] + ["0000"] * 9)
    result = run(tmp_path, "--rounds", "3")
    assert result["triggers"] == ["A", "holdout"]
    assert result["status"] == "pending" and not result["complete"]
    assert result["plan"] == {"first": 5000, "seeds": 9, "rounds": 3}
    assert json.loads((tmp_path / "out/pairs.json").read_bytes()) == [["A", "B"], ["C", "A"], ["C", "B"]]
    just_short = tmp_path / "short"
    just_short.mkdir()
    setup(just_short, ["0001"] + ["0000"] * 10)
    result = run(just_short)
    assert -5 < result["decks"]["A"]["delta_pp"] < -4
    assert result["triggers"] == [] and result["status"] == "passed" and result["complete"]


def test_recheck_holm_uses_one_paired_difference_per_seed(tmp_path):
    setup(tmp_path, ["2121"], ["2121", "2121"])
    # A loses both seats against a winning baseline five times, then draws twice.
    # B alternates between trailing by one and tying. C wins 20 of 24 against draws.
    pairs = [("A", "B"), ("C", "A"), ("C", "B")]
    winners = []
    for i in range(6):
        winners.append([2 if i % 2 else 0, 0, 2, 1] if i < 5 else [2, 0, 0, 0])
        winners.extend([[1, 2, 0, 0] if i < 5 else [0] * 4] * 2)
    score(tmp_path / "check", 5000, TRAINING | HOLDOUT, pairs, winners)
    report = run(tmp_path, "--recheck", tmp_path / "check", "--rounds", "6")
    assert report["status"] == "regression" and report["complete"]
    a, b, c = (report["rechecks"][key] for key in ("A", "B", "holdout"))
    assert a["status"] == "regression" and a["candidate"]["games"] == 12
    assert a["differences"] == [-1] * 5 + [0]
    # t(5) = -5. The smallest one-sided p-value is multiplied by three.
    assert round(a["p"], 6) == 0.002052 and round(a["p_holm"], 6) == 0.006157
    assert b["status"] == "inconclusive" and b["p"] < 0.05 < b["p_holm"]
    assert c["status"] == "cleared" and c["lower_pp"] > -5


def test_reject_reuse_of_main_seed_in_recheck(tmp_path):
    setup(tmp_path, ["2121"])
    assert "overlap" in run(tmp_path, "--recheck-first", "100", success=False)


def test_require_the_whole_planned_recheck(tmp_path):
    setup(tmp_path, ["2121"])
    score(tmp_path / "check", 5000, TRAINING | HOLDOUT, [("A", "B")], [[1, 2, 1, 2]])
    assert "plan" in run(tmp_path, "--rounds", "2", "--recheck", tmp_path / "check", success=False)


def test_cannot_relabel_wrong_pool_or_drop_an_opponent(tmp_path):
    setup(tmp_path, ["0000"])
    put(tmp_path / "holdout/decks.json", TRAINING | {"C": "a"})
    assert "decks" in run(tmp_path, success=False)
    partial = tmp_path / "partial"
    partial.mkdir()
    setup(partial, ["0000"], ["1200"])
    assert "plan" in run(partial, success=False)


def test_even_complete_report_needs_matching_evidence(tmp_path):
    setup(tmp_path, ["0000"])
    games = tmp_path / "main/games.jsonl"
    games.write_text(games.read_text().replace('"Winner": 0', '"Winner": 1'))
    assert "games" in run(tmp_path, success=False)


def test_small_fixture_cannot_become_formal_by_claiming_weight_checks(tmp_path):
    training = ROOT / "fixtures/wild-exit/training.json"
    pool = ROOT / "fixtures/wild-exit/evaluation/decks.json"
    manifest = tmp_path / "manifest.json"
    put(manifest, {"accepted": {"new": {"code": "fake"}}, "shortfall": 0, "weights_verified": True})
    result = subprocess.run([sys.executable, ROOT / "scripts/wild_regression.py",
                             "--main", pool.parent, "--holdout", tmp_path, "--verified", tmp_path,
                             "--training", training, "--version", "wild-exit-v1", "--recheck-first", "5000",
                             "--rounds", "1", "--out", tmp_path / "out"], capture_output=True, text=True)
    assert result.returncode == 2 and "12 independent" in result.stderr


def test_recount_and_reject_invented_native_summary(tmp_path):
    setup(tmp_path, ["1201"])
    path = tmp_path / "main/report.json"
    put(path, dict(json.loads(path.read_bytes()), native={"wins": 4, "seconds": 1.0}))
    assert "native" in run(tmp_path, success=False)


def test_example_cannot_combine_different_model_identities(tmp_path):
    setup(tmp_path, ["1201"])
    for index, name in enumerate(("main", "holdout")):
        folder = tmp_path / name
        path = folder / "report.json"
        report = json.loads(path.read_bytes())
        hashes = dict(CandidateSha256=str(index) * 64, BaselineSha256="b" * 64,
                      DecksSha256=report["decks_sha256"])
        games = folder / "games.jsonl"
        games.write_text("\n".join(json.dumps(json.loads(line) | hashes) for line in games.read_text().splitlines()))
        put(path, dict(report, candidate_sha256=hashes["CandidateSha256"], baseline_sha256=hashes["BaselineSha256"],
                       games_sha256=sha256(games.read_bytes()).hexdigest()))
    assert "identity" in run(tmp_path, success=False)


def test_one_replayed_seed_does_not_clear_a_decline_even_if_it_wins(tmp_path):
    setup(tmp_path, ["2121"])
    score(tmp_path / "check", 5000, TRAINING | HOLDOUT, [("A", "B")], [[1, 2, 1, 2]])
    result = run(tmp_path, "--recheck", tmp_path / "check")
    assert result["complete"] and result["status"] == "pending"
    assert all(v["status"] == "inconclusive" and v["method"] == "hoeffding"
               for v in result["rechecks"].values())
    assert result["recheck_sha256"] == sha256((tmp_path / "check/report.json").read_bytes()).hexdigest()
    assert result["main_sha256"] == sha256((tmp_path / "main/report.json").read_bytes()).hexdigest()
    assert result["example_sha256"] == sha256((tmp_path / "example.json").read_bytes()).hexdigest()


def test_cannot_rename_a_recorded_candidate(tmp_path):
    setup(tmp_path, ["0000"])
    report = tmp_path / "main/report.json"
    put(report, dict(json.loads(report.read_bytes()), candidate="different model"))
    assert "version" in run(tmp_path, success=False)
