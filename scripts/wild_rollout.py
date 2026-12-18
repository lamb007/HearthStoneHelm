"""Collect one native Gumbel self-play shard for offline Wild ExIt."""
import argparse
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

from wild_init import load_initial
from wild_eval import deck_map
from wild_native import build_worker, duel_schedule, server_options
from wild_train import BUILD, auto, read_games, sha256

SEARCH = dict(group_k=4, rollout_k=16, search_mode="gumbel", opp_model="self")


def shard_seeds(report):
    first, size, step = report["first"], report["seeds"], report.get("seed_step", 1)
    if (any(type(x) is not int for x in (first, size, step)) or size < 1 or step not in (1, 10)):
        raise ValueError("Invalid seed range or seed_step")
    return range(first, first + size * step, step)


def verified_games(path, report, worker):
    seeds = shard_seeds(report)
    with TemporaryDirectory() as folder:
        decks = Path(folder) / "decks.json"
        decks.write_text(json.dumps(report["decks"]), encoding="utf-8")
        _, plan = duel_schedule(worker, decks, seeds[0], seeds[-1] - seeds[0] + 1, Path(folder) / "schedule.jsonl")
    expected = {(seed, seat, group): match for (seed, seat), match in plan.items() if seed in seeds
                for group in range(SEARCH["group_k"])}
    for game in read_games(path):
        slot = game["Seed"], game["Seat"], game["GroupId"]
        if not all(type(i) is int for i in slot) or slot not in expected:
            raise ValueError(f"{path}: duplicate or unplanned seed/seat/group {slot}")
        match = expected.pop(slot)
        if game.get("ModelSha256") != report["model_sha256"]:
            raise ValueError(f"{slot}: collector checkpoint mismatch")
        for side in ("Primary", "Opponent"):
            if game[side] != match[side] or report["decks"][match[side]] != game[side + "Code"]:
                raise ValueError(f"{path}: {slot}: unexpected {side} deck, expected {match[side]}")
        searched = fallbacks = 0
        for i, step in enumerate(game["Steps"]):
            count = len(step["Actions"])
            if count == 1 and not {"SearchVisits", "SearchQ", "RootValueLogit"}.intersection(step):
                continue
            visits, scores = step.get("SearchVisits"), step.get("SearchQ")
            root = step.get("RootValueLogit")
            if (not isinstance(visits, list) or len(visits) != count
                    or not all(type(n) is int and n >= 0 for n in visits)
                    or not isinstance(scores, list) or len(scores) != count
                    or not all(type(x) in (float, int) and math.isfinite(x) for x in [*scores, root])):
                raise ValueError(f"{path}: {slot}, step {i}: invalid Gumbel search targets")
            if count > 1 and sum(visits):
                searched += 1
            elif count > 1:
                # Native Gumbel Finish(-1) may return no visits. ExIt then
                # uses the logged policy on winning seats only.
                logp = step.get("OldLogProb")
                if type(logp) not in (float, int) or not math.isfinite(logp):
                    raise ValueError(f"{path}: {slot}, step {i}: invalid Gumbel fallback")
                fallbacks += 1
        if not searched:
            raise ValueError(f"{path}: {slot}: no Gumbel search targets")
        yield game, searched, fallbacks
    if expected:
        raise ValueError(f"{path}: missing {len(expected)} games including seed/seat/group {min(expected)}")


def collect(args, *, seed_step=1):
    meta = load_initial(args.init)["wild"]
    model_sha = sha256(args.init)
    decks = deck_map(args.decks)
    args.out.mkdir(parents=True)
    shard = args.out / f"rollout-{args.first}.jsonl"
    pending = shard.with_suffix(".partial")
    server = server_options(args.device)
    planned = args.seeds * 2 * SEARCH["group_k"]
    report = dict(model_sha256=model_sha, model_version=meta["version"], vocab_sha256=meta["vocab_sha256"],
                  match_mode="wild", card_build=BUILD, engine="black-empire", decks=decks,
                  decks_sha256=sha256(args.decks), first=args.first, seeds=args.seeds, planned=planned,
                  search=SEARCH, lethal_k=64, seed_step=seed_step, workers=args.workers, device=args.device, bf16=server.bf16,
                  fast_sampling=server.fast_sampling, complete=False, games=0, errors=planned)
    start = time.monotonic()
    try:
        worker = build_worker()
        with auto.gpu_server(server, args.init) as port:
            command = auto.worker_command(
                worker, "autostone-rollout", model=f"gpu:127.0.0.1:{port}/0", model_sha256=model_sha,
                match_mode="wild", decks=args.decks.resolve(), first=args.first, seeds=args.seeds,
                seed_step=seed_step, lethal_k=64, mull_draws=4, workers=args.workers, out=pending.resolve(), **SEARCH)
            stats = auto.run_worker(command, timeout=args.timeout)
        report.update(stats)
        if stats["errors"] or stats["games"] != planned:
            raise ValueError(f"Expected {planned} games, got {stats['games']}")
        steps = sum(len(game["Steps"]) for game, _, _ in verified_games(pending, report, worker))
        if steps != report["steps"]:
            raise ValueError(f"{pending}: step count differs from worker output")
        report.update(shard=shard.name, shard_sha256=sha256(pending))
        pending.rename(shard)
        report.update(complete=True)
    except (ValueError, RuntimeError, subprocess.SubprocessError, OSError) as exc:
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
    try:
        print(json.dumps(collect(args), ensure_ascii=False))
    except (ValueError, RuntimeError, subprocess.SubprocessError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
