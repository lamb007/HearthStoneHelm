"""Compare paired Wild cross duels and plan independent regression checks."""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations, product
import json
import math
from pathlib import Path
from statistics import stdev
import subprocess

from wild_balanced import DECKS_SHA, INITIAL_SHA, RANGES
from wild_checkpoint import VOCAB_SHA256
from wild_decks import encode
from wild_duel import BUILD, ROOT, eval_autostone, reconcile, sha256, write
from wild_holdout import FIRST, MINIMUM, history
from wild_profiles import validate_profile

# SHA-256 of the pre-training selection, including codes, canonical identities and exclusions.
SEAL = "9bebf613f5565201d82e7784bcc717770ef5f6ee075bf2140c677d7900ff3c89"


def read(path):
    return json.loads(path.read_bytes())


def verify(args):
    if not args.verified or not args.training:
        raise ValueError("Supply the final --verified holdout and --training manifest")
    seal = read(args.verified / "manifest.json")
    if len(seal["accepted"]) < MINIMUM or seal["shortfall"] != 0:
        raise ValueError(f"Expected at least {MINIMUM} independent holdout decks")
    if (sha256(args.main / "decks.json") != DECKS_SHA or seal["opponents_sha256"] != DECKS_SHA
            or seal["baseline_sha256"] != INITIAL_SHA or seal["weights_verified"] is not True
            or seal.pop("sealed_manifest_sha256") != SEAL):
        raise ValueError("Wrong opponent pool, model or holdout seal")
    first, second = read(FIRST), read(args.training)
    models = {record["version"]: record["candidate_sha256"] for record in (first, second)}
    if (len(models) != 2 or len({INITIAL_SHA, *models.values()}) != 3
            or args.version not in models or models != seal["models"]
            or second["training"]["seeds"] != [seed for batch in RANGES for seed in batch]
            or second["training"]["shards"][0]["decks_sha256"] != DECKS_SHA):
        raise ValueError("Models differ from final holdout verification")
    # Undo exactly the two additions made by wild_holdout.py in final verification.
    seal["models"].pop(second["version"])
    held = {k: v["code"] for k, v in seal["accepted"].items()}
    if (hashlib.sha256(encode(seal)).hexdigest() != SEAL or read(args.verified / "decks.json") != held
            or sha256(args.verified / "decks.json") != seal["decks_sha256"]):
        raise ValueError("Changed sealed decks or identities")
    pool = set(read(args.main / "decks.json").values())
    for record in (first, second):
        if not history(record) <= pool:
            raise ValueError("Training history extends beyond the screened opponent pool")
    record = first if args.version == first["version"] else second
    identity = duel_identity(record)
    used = [range(seed, seed+1) for seed in first["training"]["seeds"]]
    used.extend(range(seed, seed+1) for batch in RANGES for seed in batch)
    return held, identity, used


def duel_identity(record):
    return dict(candidate=record["version"], candidate_sha256=record["candidate_sha256"],
                baseline="wild-init-v1", baseline_sha256=INITIAL_SHA, profile="advisor",
                candidate_training_seeds=record["training"]["seeds"], baseline_training_seeds=[],
                card_build=BUILD, match_mode="wild", engine="black-empire", worker_exit=0,
                hearthpilot="f41724321d590a845d2ec5fd2947a273582f3d6f",
                patch_sha256=sha256(ROOT / "patches/wild.patch"),
                candidate_vocab_sha256=VOCAB_SHA256, baseline_vocab_sha256=VOCAB_SHA256)


def reserve(first, seeds, used):
    if (type(first) is not int or type(seeds) is not int or first < 0
            or not 0 < seeds < 2**29 or first + seeds > 2**31):
        raise ValueError("Invalid seed range")
    batch = range(first, first+seeds)
    if any(max(batch.start, other.start) < min(batch.stop, other.stop) for other in used):
        raise ValueError("Seed overlap between experiments")
    used.append(batch)


def compare(folder, decks, pairs, identity, used, held=(), expected=None):
    report = read(folder / "report.json")
    if (report["cross"] is not True or report["complete"] is not True or report["anomalies"] != []
            or report.get("worker_exit", 0) != 0 or "timeout_seconds" in report):
        raise ValueError(f"{folder}: incomplete duel")
    if any(report.get(key) != value for key, value in identity.items()):
        raise ValueError(f"{folder}: mismatched duel identity")
    if identity["profile"]:
        validate_profile(report, identity["profile"])
    for filename in ("decks.json", "archetypes.json", "pairs.json", "games.jsonl", "schedule.jsonl"):
        if sha256(folder / filename) != report[Path(filename).stem + "_sha256"]:
            raise ValueError(f"{folder}: {filename} checksum mismatch")
    first, seeds = report["first"], report["seeds"]
    reserve(first, seeds, used)
    if (not pairs or seeds % len(pairs) or (expected and (first, seeds) != (expected["first"], expected["seeds"]))
            or report["planned"] != 4 * seeds or read(folder / "pairs.json") != [list(pair) for pair in pairs]):
        raise ValueError(f"{folder}: expected all pairs and seeds from the fixed plan")
    if list(read(folder / "decks.json").items()) != list(decks.items()):
        raise ValueError(f"{folder}: wrong decks or opponent pool")
    schedule = (folder / "schedule.jsonl").read_bytes().splitlines()
    if len(schedule) != seeds * 4:
        raise ValueError(f"{folder}: incomplete schedule")
    plan = {}
    for i in range(seeds):
        pair = pairs[i % len(pairs)]
        for own, seat in product((0, 1), (1, 2)):
            plan[first+i, seat, own] = dict(Seed=first+i, Seat=seat, Ownership=own,
                                           Primary=pair[own], Opponent=pair[1-own])
    if any(json.loads(line) != match for line, match in zip(schedule, plan.values(), strict=True)):
        raise ValueError(f"{folder}: schedule differs from plan")
    games, anomalies = reconcile(folder / "games.jsonl", plan, report, timed_out=False)
    if anomalies:
        raise ValueError(f"{folder}: {anomalies[0]}")
    if "worker_exit" in identity or "native" in report:
        native = eval_autostone.summarize(games, seconds=report["native"]["seconds"])
        # Python 3.12 changed floating-point summation. Allow rounding in weighted timings only.
        for field in ("avgDecisionMs", "opponentAvgDecisionMs", "avgTurnMs"):
            if native[field] is not None and math.isclose(report["native"][field], native[field], rel_tol=1e-12):
                native[field] = report["native"][field]
        if (report["native"] != native or report["losses"] != native["valid"] - native["wins"] - native["draws"]
                or report["error_rate"] != 0):
            raise ValueError(f"{folder}: native summary differs from games")
    scores = defaultdict(list)
    for seed in range(first, first + seeds):
        # The training side of a holdout match never enters a training recheck.
        for own in ((0,) if games[seed, 1, 0]["Primary"] in held else (0, 1)):
            # Compare the same physical seat, so the candidate switches seats.
            candidate = [games[seed, seat, own]["Winner"] for seat in (1, 2)]
            baseline = [games[seed, 3-seat, 1-own]["Winner"] for seat in (1, 2)]
            scores[games[seed, 1, own]["Primary"]].append((candidate, baseline, seed))
    return scores


def aggregate(scores, names):
    groups = [pair for name in names for pair in scores[name]]
    n = 2 * len(groups)

    def stats(side):
        wins = sum(winner == seat for pair in groups for seat, winner in enumerate(pair[side], 1))
        draws = sum(pair[side].count(0) for pair in groups)
        return dict(games=n, wins=wins, draws=draws, losses=n-wins-draws, winrate=wins/n)

    def paired(seat):
        i = seat - 1
        counts = Counter((c[i] == seat, b[i] == seat) for c, b, _ in groups)
        return dict(both_win=counts[True, True], candidate_only=counts[True, False],
                    baseline_only=counts[False, True], neither=counts[False, False])

    candidate, baseline = stats(0), stats(1)
    delta = candidate["wins"] - baseline["wins"]
    differences = [sum((x == seat) - (y == seat) for seat, (x, y) in enumerate(zip(c, b), 1)) / 2
                   for c, b, _ in groups]
    return dict(candidate=candidate, baseline=baseline, S1=paired(1), S2=paired(2), delta_pp=100 * delta / n,
                seeds=[seed for _, _, seed in groups], differences=differences)


def declined(stats):
    return 20 * (stats["baseline"]["wins"] - stats["candidate"]["wins"]) >= stats["candidate"]["games"]


def conclude(report):
    from scipy.stats import t

    checks = report["rechecks"]
    count = len(checks)
    for stats in checks.values():
        values = stats["differences"]
        n = len(values)
        mean = sum(values) / n
        se = stdev(values) / math.sqrt(n) if n > 1 else 0
        if se:
            p = float(t.cdf(mean / se, n-1))
            lower = mean - float(t.isf(0.05 / count, n-1)) * se
            method = "paired_t"
        else:
            # One group or zero variation cannot support a Student interval.
            p = math.exp(-n * min(mean, 0)**2 / 2)
            lower = mean - math.sqrt(2 * math.log(count / 0.05) / n)
            method = "hoeffding"
        stats.update(method=method, p=p, lower_pp=100 * max(-1, lower))

    adjusted = 0
    for index, stats in enumerate(sorted(checks.values(), key=lambda s: s["p"])):
        adjusted = max(adjusted, min(1, (count-index) * stats["p"]))
        stats["p_holm"] = adjusted
        if declined(stats) and adjusted <= 0.05:
            stats["status"] = "regression"
        elif stats["lower_pp"] > -5:
            stats["status"] = "cleared"
        else:
            stats["status"] = "inconclusive"
    outcomes = {s["status"] for s in checks.values()}
    report["status"] = ("regression" if "regression" in outcomes else
                        "pending" if "inconclusive" in outcomes else "passed")
    report["complete"] = True


def analyze(args):
    training = read(args.main / "decks.json")
    if args.example:
        if args.verified or args.training:
            raise ValueError("Examples cannot use formal verification")
        source = read(args.main / "report.json")
        if source.get("profile"):
            validate_profile(source, "advisor")
        if "candidate" in source and source["candidate"] != args.version:
            raise ValueError("Wrong candidate version")
        identity = {key: source.get(key) for key in ("candidate", "baseline", "candidate_sha256",
                                                      "baseline_sha256", "profile")}
        held, used = read(args.example), []
    else:
        held, identity, used = verify(args)
    labels = read(args.main / "archetypes.json")
    decks = training | held
    if (len(training) < 2 or not held or "holdout" in decks or training.keys() & held.keys()
            or len(set(decks.values())) != len(decks) or labels.keys() != training.keys()):
        raise ValueError("Invalid or overlapping decks")
    combinations_main = list(combinations(training, 2))
    combinations_held = list(product(held, training))
    main = compare(args.main, training, combinations_main, identity, used)
    holdout = compare(args.holdout, decks, combinations_held, identity, used, held)
    reserved = (len(combinations_main) + len(combinations_held)) * args.rounds
    reserve(args.recheck_first, reserved, used)
    report = dict(formal=not args.example, decks={k: aggregate(main, [k]) for k in training},
                  archetypes={label: aggregate(main, [k for k in training if labels[k] == label])
                              for label in dict.fromkeys(labels.values())},
                  holdout_decks={k: aggregate(holdout, [k]) for k in held},
                  holdout=aggregate(holdout, held))
    report.update(candidate=args.version, candidate_sha256=identity.get("candidate_sha256"),
                  baseline=identity["baseline"], baseline_sha256=identity["baseline_sha256"],
                  profile=identity["profile"], example_sha256=sha256(args.example) if args.example else None,
                  verified_sha256=sha256(args.verified / "manifest.json") if args.verified else None,
                  training_sha256=sha256(args.training) if args.training else None,
                  main_sha256=sha256(args.main / "report.json"),
                  holdout_sha256=sha256(args.holdout / "report.json"),
                  recheck_sha256=sha256(args.recheck / "report.json") if args.recheck else None)
    triggers = [k for k, stats in report["decks"].items() if declined(stats)]
    pairs = [p for p in combinations_main if any(name in triggers for name in p)]
    if declined(report["holdout"]):
        triggers.append("holdout")
        pairs.extend(combinations_held)
    plan = dict(first=args.recheck_first, seeds=len(pairs) * args.rounds, rounds=args.rounds)
    report.update(triggers=triggers, plan=plan, rechecks={}, complete=not triggers,
                  status="pending" if triggers else "passed")
    if args.recheck:
        checked = compare(args.recheck, decks, pairs, identity, [], held, expected=plan)
        report["rechecks"] = {k: aggregate(checked, held if k == "holdout" else [k]) for k in triggers}
        conclude(report)
    return report, training | held, pairs, labels | {k: k for k in held}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("example", "verified", "training"):
        parser.add_argument("--" + name, type=Path)
    for name in ("main", "holdout", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--recheck", type=Path)
    parser.add_argument("--recheck-first", type=int, required=True)
    parser.add_argument("--rounds", type=int, required=True)
    args = parser.parse_args()
    try:
        report, decks, pairs, labels = analyze(args)
        args.out.mkdir(parents=True)
        for name, value in (("decks", decks), ("pairs", pairs), ("archetypes", labels), ("report", report)):
            write(args.out / f"{name}.json", value)
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
