"""Run or analyze native AutoStone paired Wild duels with two models."""
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import time
from itertools import combinations
from pathlib import Path

from wild_profiles import BEAM_EV, PROFILES, game_profile, profile_fields, validate_profile
from wild_scan import BUILD, ROOT, scan
from wild_checkpoint import VOCAB_SHA256, load_wild
from wild_train import sha256
from wild_init import load_initial
from wild_native import EXP, build_worker, duel_schedule, server_options
from train_autostone import gpu_server
import eval_autostone


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def valid_metrics(row):
    counts = ("Steps", "OpponentSteps", "PlanReuseHits", "PlanReuseMisses", "LethalHits", "LethalBoostHits", "Turns",
              "TurnsSeat1", "TurnsSeat2", "MissedFreeDamageSeat1", "MissedFreeDamageSeat2", "TimedTurns")
    if any(type(row.get(key, 0)) is not int or not 0 <= row.get(key, 0) < 2**31 for key in counts):
        return False
    for average, peak, count in (("AvgDecisionMs", "MaxDecisionMs", "Steps"),
                                 ("AvgTurnMs", "MaxTurnMs", "TimedTurns"),
                                 ("OpponentAvgDecisionMs", "OpponentMaxDecisionMs", "OpponentSteps")):
        avg, maximum = row.get(average), row.get(peak)
        for value in (avg, maximum):
            if value is not None and (type(value) not in (int, float) or not 0 <= value < 2**63):
                return False
        if "Profile" in row and count in ("Steps", "OpponentSteps") and row.get(count) and avg is None:
            return False
        if avg is not None and (not row.get(count) or maximum is not None and maximum < avg):
            return False
    return True


def check_identities(rows, report):
    # Offline replay can also consume hand-scored examples without hashes.
    # Never infer a winner between conflicting model identities by file order.
    models = set()
    for key, row in rows.items():
        if isinstance(row, str):
            continue
        hashes = row.get("CandidateSha256"), row.get("BaselineSha256")
        if hashes == (None, None) and "DecksSha256" not in row:
            models.add(hashes)
        elif row.get("DecksSha256") != report["decks_sha256"]:
            rows[key] = "wrong_decks"
        elif not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in hashes):
            rows[key] = "wrong_models"
        else:
            models.add(hashes)
    if "candidate_sha256" in report:
        models.add((report["candidate_sha256"], report["baseline_sha256"]))
    if len(models) > 1:
        for key, row in rows.items():
            if not isinstance(row, str):
                rows[key] = "wrong_models"
    elif models and (None, None) not in models:
        report["candidate_sha256"], report["baseline_sha256"] = models.pop()


def reconcile(path, plan, report, *, timed_out):
    """Require exactly one result per planned seed, seat and deck ownership."""
    rows = {}
    anomalies = []
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key = row["Seed"], row["Seat"]
                if "Ownership" in row:
                    key += (row["Ownership"],)
                if any(type(n) is not int for n in key):
                    raise ValueError("invalid seed/seat/ownership")
            except (ValueError, KeyError, TypeError) as exc:
                anomalies.append(dict(kind="malformed", line=line_no, error=str(exc)))
                continue
            if key not in plan:
                position = {k: row[k] for k in ("Seed", "Seat", "Ownership") if k in row}
                anomalies.append(dict(kind="unexpected", line=line_no, **position))
            elif key in rows:
                rows[key] = "duplicate"
            elif any(row.get(field) != plan[key][field] for field in ("Primary", "Opponent")):
                rows[key] = "wrong_decks"
            elif row.get("Error") or type(row.get("Winner")) is not int or row["Winner"] not in (0, 1, 2):
                rows[key] = "timeout" if "timeout" in str(row.get("Error")).lower() else "error"
            elif not valid_metrics(row):
                rows[key] = "malformed"
            else:
                rows[key] = row
    if report.get("cross"):
        check_identities(rows, report)
        profiles = {k: game_profile(row) for k, row in rows.items() if isinstance(row, dict)}
        # Legacy hand-scored examples lack profile evidence. Never label them as advisor runs.
        if "profile" not in report and any(profiles.values()):
            report.update(profile_fields("advisor"))
        if "profile" in report:
            for key, fields in profiles.items():
                try:
                    validate_profile(fields, report["profile"], report["candidate_slot"] == 1)
                except ValueError:
                    rows[key] = "wrong_profile"
    for key, match in plan.items():
        value = rows.get(key, "timeout" if timed_out else "missing")
        if isinstance(value, str):
            anomalies.append(dict(kind=value, **match))
            rows[key] = dict(**match, Winner=-1, Error=value)
    return rows, anomalies


def group_results(rows, names):
    def stats(group, opponent):
        if opponent:
            group = {(seed, 3 - seat, *rest): dict(row, Seat=3 - seat)
                     for (seed, seat, *rest), row in group.items()}
        summary = eval_autostone.summarize(group)
        fields = ["games", "valid", "errors", "wins", "draws", "winrate"]
        result = {k: summary[k] for k in fields}
        if not opponent:
            result["avgDecisionMs"] = summary["avgDecisionMs"]
        elif "opponentAvgDecisionMs" in summary:
            result["avgDecisionMs"] = summary["opponentAvgDecisionMs"]
        return result

    return dict(candidate=stats({k: r for k, r in rows.items() if r["Primary"] in names}, False),
                baseline=stats({k: r for k, r in rows.items() if r["Opponent"] in names}, True))


def models(args, report):
    for role in ("candidate", "baseline"):
        path = getattr(args, role)
        try:
            meta = load_wild(path)["wild"]
        except ValueError as trained_error:
            if role != "baseline":
                raise
            try:
                meta = load_initial(path)["wild"]
            except ValueError as initial_error:
                raise ValueError(f"{trained_error}. Frozen baseline: {initial_error}") from initial_error
        seeds = meta["training"].get("seeds") if "training" in meta else []
        if seeds is not None:
            if not isinstance(seeds, list) or not all(type(seed) is int for seed in seeds):
                raise ValueError(f"Invalid {role} training.seeds")
            for seed in seeds:
                if args.first <= seed < args.first + args.seeds:
                    raise ValueError(f"{role} training seed overlap at {seed}")
        report[role] = meta["version"]
        report[f"{role}_sha256"] = sha256(path)
        report[f"{role}_vocab_sha256"] = VOCAB_SHA256
        report[f"{role}_training_seeds"] = seeds
    report.update(device=args.device, workers=args.workers, search=BEAM_EV)


def play(args, command, games, report):
    if args.cross:
        command = [*command, f"model_sha256={report['candidate_sha256']}",
                   f"opp_model_sha256={report['baseline_sha256']}"]
    server = server_options(args.device)
    report.update(precision="bf16" if server.bf16 else "fp32", fast_sampling=server.fast_sampling)
    candidate_slot = int(args.swap_slots)
    weights = (args.baseline, args.candidate) if args.swap_slots else (args.candidate, args.baseline)
    with gpu_server(server, *weights) as port:
        start = time.perf_counter()
        games.touch()
        try:
            run = subprocess.run([*command, f"model=gpu:127.0.0.1:{port}/{candidate_slot}",
                                  f"opp_model=gpu:127.0.0.1:{port}/{1 - candidate_slot}",
                                  f"out={games}"], cwd=EXP, stdout=sys.stderr, timeout=args.timeout)
            report["worker_exit"] = run.returncode
        except subprocess.TimeoutExpired:
            report.update(worker_exit=None, timeout_seconds=args.timeout)
        return time.perf_counter() - start


def verified_decks(raw):
    def unique_names(items):
        decks = dict(items)
        if len(decks) != len(items):
            raise ValueError("Found duplicate deck names")
        return decks

    decks = json.loads(raw, object_pairs_hook=unique_names)
    if not isinstance(decks, dict) or len(decks) < 2 or not all(
            name.strip() and isinstance(code, str) and code.strip() for name, code in decks.items()):
        raise ValueError("Expected at least two Wild deck names and codes")
    _, rows, engine = scan([], decks)
    seen = set()
    for name, row in rows.items():
        if row["Error"] or row["Code"] != decks[name]:
            raise ValueError(f"{name}: {row['Error'] or 'expected a raw deck code'}")
        if row["Identity"] in seen:
            raise ValueError(f"{name}: duplicate deck")
        seen.add(row["Identity"])
    return decks, engine


def evaluate(args):
    raw = args.decks.read_bytes()
    decks, engine = verified_decks(raw)
    revision = subprocess.check_output(["git", "-C", ROOT / "hearthpilot", "rev-parse", "HEAD"], text=True).strip()
    # A duel generated on the updated worker is ineligible for a historical seal.
    patch = (ROOT / "patches/wild.patch").read_bytes()
    if (ROOT / "hearthpilot/exp/AdvisorLookahead.cs").exists():
        patch += (ROOT / "patches/lookahead.patch").read_bytes()
    report = dict(card_build=BUILD, match_mode="wild", engine=engine, first=args.first,
                  seeds=args.seeds, training_ranges=args.training_range, hearthpilot=revision,
                  patch_sha256=hashlib.sha256(patch).hexdigest())
    if args.candidate:
        models(args, report)
    out = args.out.resolve()
    out.mkdir(parents=True)
    deck_path = out / "decks.json"
    deck_path.write_bytes(raw)
    report["decks_sha256"] = sha256(deck_path)
    games, schedule = out / "games.jsonl", out / "schedule.jsonl"
    options = dict(BEAM_EV)
    if args.cross:
        profile = args.profile or "advisor"
        search = PROFILES[profile]
        options = dict(search, profile=profile)
        if not args.analyze_only or args.profile or args.swap_slots:
            report.update(profile_fields(profile, args.swap_slots))
        pairs = json.loads(args.pairs.read_bytes()) if args.pairs else list(combinations(decks, 2))
        if not isinstance(pairs, list) or not pairs or not all(
                isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0] != pair[1]
                and all(isinstance(name, str) and name in decks for name in pair) for pair in pairs):
            raise ValueError("Expected a nonempty list of pairs of distinct deck names")
        labels = json.loads(args.archetypes.read_bytes()) if args.archetypes else {name: name for name in decks}
        if not isinstance(labels, dict) or labels.keys() != decks.keys() or not all(
                isinstance(label, str) and label.strip() for label in labels.values()):
            raise ValueError("Expected one archetype for each deck")
        write(out / "archetypes.json", labels)
        write(out / "pairs.json", pairs)
        options["cross_pairs"] = out / "pairs.json"
        report.update(cross=True, pairs_sha256=sha256(out / "pairs.json"),
                      archetypes_sha256=sha256(out / "archetypes.json"))
    command, plan = duel_schedule(build_worker(), deck_path, args.first, args.seeds, schedule,
                                  workers=args.workers, **options)
    report.update(schedule_sha256=sha256(schedule), planned=len(plan))
    if args.schedule_only:
        write(out / "plan.json", report)
        return 0
    if args.analyze_only:
        shutil.copyfile(args.analyze_only, games)
        seconds = None
    else:
        seconds = play(args, command, games, report)
    report["games_sha256"] = sha256(games)
    rows, anomalies = reconcile(games, plan, report, timed_out="timeout_seconds" in report)
    native = eval_autostone.summarize(rows, seconds=seconds)
    report.update(native=native, losses=native["valid"] - native["wins"] - native["draws"],
                  error_rate=native["errors"] / native["games"],
                  complete=not anomalies and report.get("worker_exit", 0) == 0,
                  anomalies=anomalies, decks={name: dict(code=code, **group_results(rows, {name}))
                                               for name, code in decks.items()})
    if args.cross:
        report["archetypes"] = {}
        for label in dict.fromkeys(labels.values()):
            names = [name for name in decks if labels[name] == label]
            report["archetypes"][label] = dict(decks=names, **group_results(rows, set(names)))
    write(out / "games.jsonl.summary.json", native)
    write(out / "report.json", report)
    eval_autostone.print_summary(native)
    return int(not report["complete"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", type=Path)
    mode.add_argument("--analyze-only", type=Path)
    mode.add_argument("--schedule-only", action="store_true")
    parser.add_argument("--cross", action="store_true", help="Swap decks as well as seats for four games per seed")
    parser.add_argument("--profile", choices=PROFILES, help="Fixed search budget for both slots in --cross mode")
    parser.add_argument("--swap-slots", action="store_true", help="Load the candidate in slot 1 and baseline in slot 0")
    parser.add_argument("--archetypes", type=Path, help="JSON map from each deck to its archetype in --cross mode")
    parser.add_argument("--pairs", type=Path, help="Cycle these JSON deck-name pairs in --cross mode")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--decks", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New results directory")
    parser.add_argument("--first", type=int, default=6800000)
    parser.add_argument("--seeds", type=int, required=True)
    parser.add_argument("--training-range", nargs=2, type=int, metavar=("FIRST", "COUNT"),
                        default=[], action="append", help="Exclude known training seeds (repeatable)")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--timeout", type=float, default=14400)
    args = parser.parse_args()
    if (args.pairs or args.archetypes or args.profile or args.swap_slots) and not args.cross:
        parser.error("--pairs, --archetypes, --profile and --swap-slots require --cross")
    if bool(args.candidate) != bool(args.baseline):
        parser.error("Use --candidate with --baseline, or --analyze-only")
    if args.cross and args.seeds >= 2**29:
        parser.error("Four games per seed must fit in Int32")
    if args.workers < 1 or not 0 < args.timeout < math.inf:
        parser.error("Expected positive workers and timeout")
    for first, count in [(args.first, args.seeds), *args.training_range]:
        if first < 0 or not 0 < count < 2**30 or first + count > 2**31:
            parser.error("Expected a nonempty seed range within nonnegative Int32")
    for first, count in args.training_range:
        if max(first, args.first) < min(first + count, args.first + args.seeds):
            parser.error(f"Training seed overlap at {max(first, args.first)}")
    try:
        return evaluate(args)
    except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
