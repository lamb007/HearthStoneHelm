"""Compare Wild checkpoints in paired mirror matches, with a separate holdout."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from wild_scan import BANNED_DBF, ROOT, scan
from wild_checkpoint import load_wild
from wild_train import sha256
from train_autostone import gpu_server
from autostone_gpu_server import control_rpc

EXP = ROOT / "hearthpilot/exp"


def deck_map(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data or not all(
            name.strip() and isinstance(code, str) and code.strip() for name, code in data.items()):
        raise ValueError(f"{path}: expected a nonempty JSON object mapping names to deck codes")
    return data


def schedule(args, candidate, baseline):
    fixed, holdout = deck_map(args.fixed), deck_map(args.holdout)
    if fixed.keys() & holdout.keys():
        raise ValueError("Use different names for fixed and holdout decks")
    # Conservatively exclude the bundled standard training pool as well.
    historical = set(deck_map(EXP / "standard-decks-v3722.json").values())
    training = set(candidate["training"]["decks"]).union(baseline["training"]["decks"])
    required = training.union(fixed.values(), holdout.values())
    codes = historical | required
    _, rows, _ = scan([], {code: code for code in codes})
    trained = set()
    for code, row in rows.items():
        if row["Error"]:
            if code not in required and BANNED_DBF.intersection(row["Main"] + row["Side"]):
                continue  # Standard-only controls are ineligible for a Wild holdout.
            raise ValueError(row["Error"])
        if code in training or code in historical:
            trained.add(row["Identity"])
    seen = set()
    for name, code in (fixed | holdout).items():
        key = rows[code]["Identity"]
        if name in holdout and key in trained:
            raise ValueError(f"holdout deck '{name}' overlaps training data")
        if key in seen:
            raise ValueError(f"Repeated evaluation deck: {name}")
        seen.add(key)
        yield name, rows[code]["Code"], "holdout" if name in holdout else "fixed"


def summarize(results):
    completed = [g for g in results if g["Winner"] in (0, 1, 2)]
    pairs = [pair for pair in zip(results[::2], results[1::2])
             if all(g["Winner"] in (0, 1, 2) for g in pair)]
    scored = [game for pair in pairs for game in pair]
    wins = sum(g["Winner"] == g["Seat"] for g in scored)
    draws = sum(g["Winner"] == 0 for g in scored)
    losses = len(scored) - wins - draws
    unfinished = len(results) - len(completed)
    return dict(games=len(results), completed=len(completed), pairs=len(pairs),
                unfinished=unfinished, error_rate=unfinished / len(results),
                scored=len(scored), draws=draws, candidate_wins=wins, baseline_wins=losses,
                candidate_win_rate=wins / len(scored) if scored else None,
                baseline_win_rate=losses / len(scored) if scored else None)


def duel(args, folder, name, code, candidate, baseline):
    decks, output = folder / "deck.json", folder / "duel.jsonl"
    decks.write_text(json.dumps({name: code}), encoding="utf-8")
    command = [args.dotnet, EXP / "bin/Release/net10.0/Experiment.dll", "autostone-duel",
               "match_mode=wild", f"decks={decks}", f"first={args.first}", f"seeds={args.seeds}",
               f"workers={args.workers}", "rollout_k=1", "lethal_ms=0", f"out={output}",
               f"model=gpu:127.0.0.1:{candidate}/0", f"opp_model=gpu:127.0.0.1:{baseline}/0"]
    try:
        run = subprocess.run(command, cwd=EXP, stdout=sys.stderr, timeout=args.timeout)
        missing = f"Missing result (worker exit {run.returncode})"
    except subprocess.TimeoutExpired:
        missing = f"Worker timeout after {args.timeout}s"

    # A failed or interrupted worker can still have completed part of the schedule.
    rows = {(seed, seat): dict(Seed=seed, Seat=seat, Winner=-1, Error=missing)
            for seed in range(args.first, args.first + args.seeds) for seat in (1, 2)}
    seen = set()
    if output.exists():
        with output.open(encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                if not line.endswith("\n"):  # Interrupted write
                    break
                row = json.loads(line)
                key = row["Seed"], row["Seat"]
                if (key not in rows or key in seen or row["Primary"] != name or row["Opponent"] != name
                        or row["Winner"] not in (-1, 0, 1, 2)):
                    raise ValueError(f"Unexpected duel result for {name} {key}")
                seen.add(key)
                rows[key] = row
    return list(rows.values())


def compare(args, candidate, baseline, decks):
    subprocess.run([args.dotnet, "build", EXP, "-c", "Release", "--nologo", "-v:q"],
                   stdout=sys.stderr, check=True)
    server = SimpleNamespace(port=0, device=args.device, bf16=False, compile=False)
    stats = {}
    with gpu_server(server, args.candidate) as new, gpu_server(server, args.baseline) as old:
        for name, code, group in decks:
            with TemporaryDirectory() as tmp:
                results = duel(args, Path(tmp), name, code, new, old)
            stats[name] = dict(group=group, code=code, results=results, **summarize(results))
        inference = dict(candidate=control_rpc(new, "stats"), baseline=control_rpc(old, "stats"))

    def aggregate(group=None):
        return summarize([g for deck in stats.values() if group in (None, deck["group"])
                          for g in deck["results"]])

    return dict(candidate=candidate["version"], baseline=baseline["version"],
                candidate_sha256=sha256(args.candidate), baseline_sha256=sha256(args.baseline),
                card_build=candidate["card_build"], match_mode="wild", device=args.device,
                first=args.first, seeds=args.seeds, workers=args.workers, decks=stats, inference=inference,
                overall=aggregate(), fixed=aggregate("fixed"), holdout=aggregate("holdout"),
                method="双方使用相同套牌，按种子交换先后手。仅完整配对计分，平局计入分母。"
                       "异常率为未完成局数除以计划局数。Seat 为候选席位，Winner 0 表示平局，-1 表示未完成。"
                       "推理耗时按服务端操作码统计，均值和 P95 取每类最近一万次成功请求，单位毫秒。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True, help="Wild .pt checkpoint")
    parser.add_argument("--baseline", type=Path, required=True, help="Reference Wild .pt checkpoint")
    parser.add_argument("--fixed", type=Path, required=True, help="JSON mapping deck names to codes")
    parser.add_argument("--holdout", type=Path, required=True, help="Separate JSON with unseen lists")
    parser.add_argument("--out", type=Path, required=True, help="New JSON report path")
    parser.add_argument("--first", default=6800000, type=int)
    parser.add_argument("--seeds", default=1, type=int)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent games per deck")
    parser.add_argument("--timeout", type=float, default=14400, help="Worker timeout per deck in seconds")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("Expected positive workers")
    if not 0 < args.timeout < float("inf"):
        parser.error("Expected a positive timeout")
    args.dotnet = os.getenv("HEARTHPILOT_DOTNET") or "dotnet"
    if args.out.exists():
        parser.error("Output already exists")
    if not (0 <= args.first and 0 < args.seeds <= 2**30 - 1 and args.first + args.seeds <= 2**31):
        parser.error("Expected a nonempty seed range within nonnegative Int32")

    try:
        candidate = load_wild(args.candidate)["wild"]
        baseline = load_wild(args.baseline)["wild"]
        decks = list(schedule(args, candidate, baseline))
        report = compare(args, candidate, baseline, decks)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2, ensure_ascii=False, allow_nan=False)
        print(json.dumps(report["overall"]))
        return int(report["overall"]["unfinished"] > 0)
    except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
