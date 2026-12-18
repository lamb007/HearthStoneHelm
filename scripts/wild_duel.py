"""Run or analyze native AutoStone paired Wild duels with two models."""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from wild_scan import BUILD, ROOT
from wild_checkpoint import load_wild
from wild_train import sha256
from train_autostone import gpu_server
import eval_autostone

EXP = ROOT / "hearthpilot/exp"
# Keep both slots on the upstream README's beam_ev settings.
SEARCH = dict(search_mode="beam_ev", lethal_ms=0, plan_reuse=1, beam_w=8, beam_boost_w=12,
              beam_branch=4, beam_top_k=8, ev_worlds=12, mull_draws=16)


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def reconcile(path, plan, *, timed_out):
    """Only the one scheduled match for a seat can supply its score."""
    rows = {}
    anomalies = []
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key = row["Seed"], row["Seat"]
                if any(type(n) is not int for n in key):
                    raise ValueError("invalid seed/seat")
            except (ValueError, KeyError, TypeError) as exc:
                anomalies.append(dict(kind="malformed", line=line_no, error=str(exc)))
                continue
            if key not in plan:
                anomalies.append(dict(kind="unexpected", line=line_no, Seed=key[0], Seat=key[1]))
            elif key in rows:
                rows[key] = "duplicate"
            elif any(row.get(field) != plan[key][field] for field in ("Primary", "Opponent")):
                rows[key] = "wrong_decks"
            elif row.get("Error") or type(row.get("Winner")) is not int or row["Winner"] not in (0, 1, 2):
                rows[key] = "timeout" if "timeout" in str(row.get("Error")).lower() else "error"
            else:
                rows[key] = row
    for key, match in plan.items():
        value = rows.get(key, "timeout" if timed_out else "missing")
        if isinstance(value, str):
            anomalies.append(dict(kind=value, **match))
            rows[key] = dict(**match, Winner=-1, Error=value)
    return rows, anomalies


def deck_results(rows, decks):
    def stats(group, opponent):
        # Native duel timings measure only the candidate's decisions.
        if opponent:
            group = {(seed, 3-seat): dict(row, Seat=3-seat) for (seed, seat), row in group.items()}
        summary = eval_autostone.summarize(group)
        fields = ["games", "valid", "errors", "wins", "draws", "winrate"]
        if not opponent:
            fields.append("avgDecisionMs")
        return {k: summary[k] for k in fields}

    return {name: dict(code=code,
                       candidate=stats({k: r for k, r in rows.items() if r["Primary"] == name}, False),
                       baseline=stats({k: r for k, r in rows.items() if r["Opponent"] == name}, True))
            for name, code in decks.items()}


def play(args, command, games, report):
    candidate = load_wild(args.candidate)["wild"]
    baseline = load_wild(args.baseline)["wild"]
    report.update(candidate=candidate["version"], baseline=baseline["version"],
                  candidate_sha256=sha256(args.candidate), baseline_sha256=sha256(args.baseline),
                  device=args.device, workers=args.workers, search=SEARCH)
    server = SimpleNamespace(port=0, device=args.device, bf16=False, compile=False)
    with gpu_server(server, args.candidate, args.baseline) as port:
        start = time.perf_counter()
        games.touch()
        try:
            run = subprocess.run([*command, f"model=gpu:127.0.0.1:{port}/0", f"opp_model=gpu:127.0.0.1:{port}/1",
                                  f"out={games}"], cwd=EXP, stdout=sys.stderr, timeout=args.timeout)
            report["worker_exit"] = run.returncode
        except subprocess.TimeoutExpired:
            report.update(worker_exit=None, timeout_seconds=args.timeout)
        return time.perf_counter() - start


def evaluate(args):
    decks = json.loads(args.decks.read_bytes())
    report = dict(card_build=BUILD, match_mode="wild", engine="black-empire", first=args.first,
                  seeds=args.seeds, decks_sha256=sha256(args.decks), training_ranges=args.training_range)
    out = args.out.resolve()
    out.mkdir(parents=True)
    dotnet = os.getenv("HEARTHPILOT_DOTNET") or "dotnet"
    subprocess.run([dotnet, "build", EXP, "-c", "Release", "--nologo", "-v:q"],
                   stdout=sys.stderr, check=True)
    games, schedule = out / "games.jsonl", out / "schedule.jsonl"
    command = [dotnet, EXP / "bin/Release/net10.0/Experiment.dll", "autostone-duel",
               "match_mode=wild", f"decks={args.decks.resolve()}", f"first={args.first}", f"seeds={args.seeds}",
               f"workers={args.workers}", *(f"{key}={value}" for key, value in SEARCH.items())]
    subprocess.run([*command, "schedule_only=1", f"out={schedule}"], cwd=EXP, check=True)
    plan = eval_autostone.read_results(schedule)
    if len(plan) != args.seeds * 2:
        raise ValueError("Incomplete native schedule")
    if args.analyze_only:
        shutil.copyfile(args.analyze_only, games)
        seconds = None
    else:
        seconds = play(args, command, games, report)
    rows, anomalies = reconcile(games, plan, timed_out="timeout_seconds" in report)
    native = eval_autostone.summarize(rows, seconds=seconds)
    report.update(native=native, losses=native["valid"] - native["wins"] - native["draws"],
                  complete=not anomalies and report.get("worker_exit", 0) == 0,
                  anomalies=anomalies, decks=deck_results(rows, decks))
    write(out / "games.jsonl.summary.json", native)
    write(out / "report.json", report)
    eval_autostone.print_summary(native)
    return int(not report["complete"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", type=Path)
    mode.add_argument("--analyze-only", type=Path)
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
    if bool(args.candidate) != bool(args.baseline):
        parser.error("Use --candidate with --baseline, or --analyze-only")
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
