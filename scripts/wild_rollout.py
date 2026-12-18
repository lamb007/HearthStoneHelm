"""Collect one native Gumbel self-play shard for offline Wild ExIt."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from wild_init import load_initial
from wild_eval import deck_map
from wild_train import BUILD, ROOT, auto, read_games, sha256

SEARCH = dict(group_k=4, rollout_k=16, search_mode="gumbel", opp_model="self")


def verify_games(path, report):
    expected = {(seed, seat, group)
                for seed in range(report["first"], report["first"] + report["seeds"])
                for seat in (1, 2) for group in range(SEARCH["group_k"])}
    for game in read_games(path):
        slot = game["Seed"], game["Seat"], game["GroupId"]
        if slot not in expected:
            raise ValueError(f"{path}: duplicate or unplanned seed/seat/group {slot}")
        expected.remove(slot)
        if game.get("ModelSha256") != report["model_sha256"]:
            raise ValueError(f"{slot}: collector checkpoint mismatch")
        for side in ("Primary", "Opponent"):
            if report["decks"].get(game[side]) != game[side + "Code"]:
                raise ValueError(f"{slot}: unexpected {side} deck")
        if not any(sum(step.get("SearchVisits", [])) and "SearchQ" in step and "RootValueLogit" in step
                   for step in game["Steps"]):
            raise ValueError(f"{slot}: no Gumbel search targets")
    if expected:
        raise ValueError(f"{path}: missing {len(expected)} games including seed/seat/group {min(expected)}")


def collect(args):
    meta = load_initial(args.init)["wild"]
    model_sha = sha256(args.init)
    decks = deck_map(args.decks)
    args.out.mkdir(parents=True)
    shard = args.out / f"rollout-{args.first}.jsonl"
    pending = shard.with_suffix(".partial")
    planned = args.seeds * 2 * SEARCH["group_k"]
    report = dict(model_sha256=model_sha, model_version=meta["version"], vocab_sha256=meta["vocab_sha256"],
                  match_mode="wild", card_build=BUILD, engine="black-empire", decks=decks,
                  decks_sha256=sha256(args.decks), first=args.first, seeds=args.seeds, planned=planned,
                  search=SEARCH, lethal_k=64, workers=args.workers, device=args.device, bf16=args.bf16,
                  fast_sampling=args.fast_sampling, complete=False, games=0, errors=planned)
    start = time.monotonic()
    try:
        with auto.gpu_server(args, args.init) as port:
            command = auto.worker_command(
                args, "autostone-rollout", model=f"gpu:127.0.0.1:{port}/0", model_sha256=model_sha,
                match_mode="wild", decks=args.decks.resolve(), first=args.first, seeds=args.seeds,
                workers=args.workers, out=pending.resolve(), **SEARCH)
            stats = auto.run_worker(command, timeout=args.timeout)
        report.update(stats)
        if stats["errors"] or stats["games"] != planned:
            raise ValueError(f"Expected {planned} games, got {stats['games']}")
        verify_games(pending, report)
        report.update(shard=shard.name, shard_sha256=sha256(pending))
        pending.rename(shard)
        report.update(complete=True)
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
        if isinstance(exc, subprocess.TimeoutExpired) and pending.exists():
            # AutoWrite flushes each complete JSON line, a killed process can leave a partial tail.
            with pending.open("rb") as stream:
                report["games"] = sum(line.endswith(b"\n") for line in stream)
            report["errors"] = planned - report["games"]
        report["error"] = str(exc)
        raise
    finally:
        report["seconds"] = time.monotonic() - start
        (args.out / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", type=Path, required=True)
    parser.add_argument("--decks", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New directory")
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--seeds", type=int, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=3600, help="Worker timeout in seconds")
    args = parser.parse_args()
    if min(args.seeds, args.workers, args.timeout) < 1:
        parser.error("--seeds, --workers and --timeout must be positive")
    args.worker = ROOT / "hearthpilot/exp/bin/Release/net10.0/Experiment.dll"
    args.dotnet = "dotnet"
    args.port = 0
    args.compile = False
    args.bf16 = args.fast_sampling = args.device == "cuda"
    try:
        print(json.dumps(collect(args), ensure_ascii=False))
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
