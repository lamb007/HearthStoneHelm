"""Exercise the preregistration CLI through the actual advisor duel inputs."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, str(ROOT / "scripts/wild_seal.py")]
DECKS = ROOT / "fixtures/wild-exit/evaluation/decks.json"


def test_pilot_draw_balances_training_decks_without_mirrors(tmp_path):
    pairs = tmp_path / "pairs.json"
    subprocess.run([*CLI, "--draw", pairs], check=True)
    draw = json.loads(pairs.read_bytes())
    assert len(draw) == len({frozenset(pair) for pair in draw}) == 72
    assert all(a != b for a, b in draw)
    assert Counter(n for pair in draw for n in pair) == dict.fromkeys(json.loads(DECKS.read_bytes()), 6)


def test_fixed_pools_keep_holdout_separate_and_cross_every_opponent(tmp_path):
    out = tmp_path / "inputs"
    subprocess.run([*CLI, "--prepare", out], check=True)
    main = json.loads(DECKS.read_bytes())
    held = json.loads((ROOT / "fixtures/wild-balanced/holdout/decks.json").read_bytes())
    assert (out / "main/decks.json").read_bytes() == DECKS.read_bytes()
    assert len(json.loads((out / "main/pairs.json").read_bytes())) == 276
    assert json.loads((out / "holdout/decks.json").read_bytes()) == main | held
    assert json.loads((out / "holdout/pairs.json").read_bytes()) == [[a, b] for a in held for b in main]


def test_prepare_rejects_an_unrelated_model_in_the_final_verification(tmp_path):
    copied = tmp_path / "verified"
    shutil.copytree(ROOT / "fixtures/wild-balanced/verified", copied)
    manifest = copied / "manifest.json"
    record = json.loads(manifest.read_bytes())
    record["models"]["wild-exit-v2"] = "0" * 64
    manifest.write_text(json.dumps(record))
    out = tmp_path / "inputs"
    result = subprocess.run([*CLI, "--verified", copied, "--prepare", out], capture_output=True, text=True)
    assert result.returncode == 2 and "manifest.json" in result.stderr and not out.exists()


def test_prepared_holdout_schedule_swaps_ownership_for_each_seat(tmp_path):
    out = tmp_path / "inputs"
    subprocess.run([*CLI, "--prepare", out], check=True)
    schedule = [json.loads(line) for line in (out / "holdout/schedule.jsonl").read_bytes().splitlines()]
    assert len(schedule) == 1152
    first = "Renathal Deios Druid #335 Legend – Unknown (Score: 12-6)"
    assert schedule[0] == dict(Seed=9400000, Seat=1, Ownership=0, Primary=first, Opponent="暗牧")
    assert schedule[3] == dict(Seed=9400000, Seat=2, Ownership=1, Primary="暗牧", Opponent=first)
    assert schedule[-1]["Seed"] == 9400287


def test_offline_builder_checks_the_applied_patch_before_writing_inputs(tmp_path):
    # Isolated checkout at the same upstream revision, missing the entire local patch.
    pilot = tmp_path / "pilot"
    subprocess.run(["git", "clone", "--no-checkout", "--quiet", ROOT / "hearthpilot", pilot], check=True)
    out = tmp_path / "inputs"
    run = subprocess.run([*CLI, "--prepare", out, "--pilot", pilot], capture_output=True, text=True)
    assert run.returncode == 2 and "applied" in run.stderr and not out.exists()


def test_same_weight_smoke_test_cannot_replace_either_development_match(tmp_path):
    out = tmp_path / "plan.json"
    small = ROOT / "fixtures/wild-balanced/profiles/advisor-0"
    result = subprocess.run([*CLI, "--create", out, "--v1", small, "--v2", small], capture_output=True, text=True)
    assert result.returncode == 2 and "mismatched duel identity" in result.stderr and not out.exists()


def test_development_cannot_replace_the_terminal_test(tmp_path):
    balanced = ROOT / "fixtures/wild-balanced"
    pilot = shutil.copytree(balanced / "pilot/v1", tmp_path / "pilot")
    subprocess.run([*CLI, "--check", "v1", "development", pilot], check=True)
    run = subprocess.run([*CLI, "--check", "v1", "main", pilot], capture_output=True, text=True)
    assert run.returncode == 2 and "mismatched duel identity" in run.stderr

    # Even changing the reported patch cannot turn the pilot into a terminal schedule.
    report = json.loads((pilot / "report.json").read_bytes())
    report["patch_sha256"] = sha256((ROOT / "patches/wild.patch").read_bytes()).hexdigest()
    (pilot / "report.json").write_text(json.dumps(report))
    run = subprocess.run([*CLI, "--check", "v1", "main", pilot], capture_output=True, text=True)
    assert run.returncode == 2 and "fixed plan" in run.stderr


def test_changed_plan_cannot_be_used_even_if_both_versions_share_it(tmp_path):
    for field in ("overlap", "incomplete", "search", "schedule"):
        plan = json.loads((ROOT / "fixtures/wild-balanced/plan.json").read_bytes())
        if field == "overlap":
            plan["rechecks"]["v1"]["first"] = plan["phases"]["main"]["first"]
        elif field == "incomplete":
            del plan["phases"]["direct"]
        elif field == "search":
            plan["profiles"]["advisor"]["ev_worlds"] = 4
        else:
            plan["phases"]["main"]["schedule_sha256"] = "0" * 64
        path = tmp_path / (field + ".json")
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        out = tmp_path / "inputs"
        run = subprocess.run([*CLI, "--plan", path, "--prepare", out], capture_output=True, text=True)
        assert run.returncode == 2 and "Plan differs" in run.stderr and not out.exists()


def test_cannot_reseal_an_edited_development_report(tmp_path):
    copied = tmp_path / "v1"
    shutil.copytree(ROOT / "fixtures/wild-balanced/pilot/v1", copied)
    report = copied / "report.json"
    report.write_bytes(report.read_bytes() + b"\n")
    out = tmp_path / "plan.json"
    run = subprocess.run([*CLI, "--v1", copied, "--create", out], capture_output=True, text=True)
    assert run.returncode == 2 and "sealed" in run.stderr and not out.exists()


def test_rebuild_from_complete_groups_rounds_up_to_two_rotations(tmp_path):
    path = tmp_path / "rebuilt.json"
    subprocess.run([*CLI, "--create", path], check=True)
    assert path.read_bytes() == (ROOT / "fixtures/wild-balanced/plan.json").read_bytes()
    result = json.loads(path.read_bytes())
    development = result["development"]
    assert sum(development["v1"]["scores"]) == 142 / 4
    assert sum(development["v2"]["scores"]) == 153 / 4
    assert sum(development["v2_minus_v1"]["differences"]) == 11 / 4
    assert result["power"]["required"] == 322
    assert result["phases"]["main"]["planned"] == 2208
    assert result["phases"]["direct"]["planned"] == 2208
    assert result["phases"]["beam_ev"]["planned"] == 1104


def test_cannot_restore_the_interrupted_engine_for_scoring(tmp_path):
    amended = tmp_path / "amendment.json"
    data = json.loads((ROOT / "fixtures/wild-balanced/amendment.json").read_bytes())
    data["scoring_patch_sha256"] = data["original_patch_sha256"]
    amended.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    run = subprocess.run([*CLI, "--verify", "--amendment", amended], capture_output=True, text=True)
    assert run.returncode == 2 and "Amendment differs" in run.stderr


def test_amendment_requires_the_unmodified_interrupted_evidence(tmp_path):
    root = ROOT / "fixtures/wild-balanced"
    archive = Path("evaluation/interrupted/v1/main")
    manifest = shutil.copy(root / "amendment.json", tmp_path)
    copied = shutil.copytree(root / archive, tmp_path / archive)
    run = subprocess.run([*CLI, "--check", "v1", "main", copied], capture_output=True, text=True)
    assert run.returncode == 2 and "incomplete duel" in run.stderr
    games = copied / "games.jsonl"
    games.write_bytes(games.read_bytes() + b"\n")
    out = tmp_path / "inputs"
    run = subprocess.run([*CLI, "--amendment", manifest, "--prepare", out], capture_output=True, text=True)
    assert run.returncode == 2 and "games.jsonl" in run.stderr and not out.exists()


def test_scoring_rejects_rows_reused_from_the_interrupted_run(tmp_path):
    root = ROOT / "fixtures/wild-balanced"
    folder = tmp_path / "main"
    folder.mkdir()
    report = json.loads((root / "pilot/v1/report.json").read_bytes())
    report["patch_sha256"] = sha256((ROOT / "patches/wild.patch").read_bytes()).hexdigest()
    (folder / "report.json").write_text(json.dumps(report))
    original = root / "evaluation/interrupted/v1/main/games.jsonl"
    row = json.loads(original.read_bytes().splitlines()[0])
    (folder / "games.jsonl").write_text(json.dumps(row, sort_keys=True) + "\n")
    run = subprocess.run([*CLI, "--check", "v1", "main", folder], capture_output=True, text=True)
    assert run.returncode == 2 and "reused archived game" in run.stderr


def test_complete_duels_from_a_voided_scoring_run_are_ineligible():
    archive = ROOT / "fixtures/wild-balanced/evaluation/void-1/results/v1"
    for phase in ("main", "beam_ev"):
        run = subprocess.run([*CLI, "--check", "v1", phase, archive / phase], capture_output=True, text=True)
        assert run.returncode == 2 and "reused" in run.stderr


def test_scoring_requires_the_entire_amendment_history(tmp_path):
    root = ROOT / "fixtures/wild-balanced"
    manifest = shutil.copy(root / "amendment.json", tmp_path)
    archive = Path("evaluation/interrupted")
    shutil.copytree(root / archive, tmp_path / archive)
    out = tmp_path / "inputs"
    cmd = [*CLI, "--amendment", manifest, "--prepare", out]
    missing = subprocess.run(cmd, capture_output=True, text=True)
    assert missing.returncode == 2 and "amendment-2.json" in missing.stderr and not out.exists()

    shutil.copy(root / "amendment-2.json", tmp_path)
    archive = Path("evaluation/void-1")
    copied = shutil.copytree(root / archive, tmp_path / archive)
    games = copied / "results/v2/beam_ev/games.jsonl"
    games.write_bytes(games.read_bytes() + b"\n")
    corrupt = subprocess.run(cmd, capture_output=True, text=True)
    assert corrupt.returncode == 2 and "games.jsonl" in corrupt.stderr and not out.exists()


def test_unfinished_duel_without_a_report_cannot_supply_even_one_scoring_row(tmp_path):
    archive = ROOT / "fixtures/wild-balanced/evaluation/void-2/results/v2/main"
    assert not (archive / "report.json").exists()
    rows = (archive / "games.jsonl").read_bytes().splitlines()
    assert len(rows) == 828
    (tmp_path / "report.json").write_text('{"complete":true}')
    (tmp_path / "games.jsonl").write_text(json.dumps(json.loads(rows[-1]), sort_keys=True) + "\n")
    run = subprocess.run([*CLI, "--check", "v2", "main", tmp_path], capture_output=True, text=True)
    assert run.returncode == 2 and "reused archived game" in run.stderr and "void-2" in run.stderr


def test_desktop_duels_match_the_same_sealed_schedule_and_native_reports():
    root = ROOT / "fixtures/wild-balanced/evaluation"
    for version in ("v1", "v2"):
        folder = root / version / "main"
        subprocess.run([*CLI, "--check", version, "main", folder], check=True)
        report = json.loads((folder / "report.json").read_bytes())
        assert json.loads((folder / "games.jsonl.summary.json").read_bytes()) == report["native"]
        assert (report["native"]["paired_seeds"], report["native"]["valid"]) == (552, 2208)
    assert (root / "v1/main/schedule.jsonl").read_bytes() == (root / "v2/main/schedule.jsonl").read_bytes()
