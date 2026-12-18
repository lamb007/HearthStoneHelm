"""Plan, collect and train the fixed 24-deck Wild ExIt experiment."""
import argparse
import hashlib
from collections import Counter
from itertools import permutations
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from wild_exit import check_manifest, check_shard, train as train_exit
from wild_init import verify_pair
from wild_rollout import collect, verified_games
from wild_native import build_worker, duel_schedule
from wild_train import sha256

DECKS_SHA = "ef1ec37735a12072bf1124824ff55a172a676b6e253f645f298b62d5108d044b"
INITIAL_SHA = "ca3829ec567d5f950278cafd29d837e7c7588f5a110d0fdf0c35044494f67ff2"
SMOKE = (range(8194480, 8194481), range(8195112, 8195123, 10))
RANGES = (range(8200000, 8200552), range(8200552, 8201103, 10))


def shards(ranges, size):
    for seeds in ranges:
        for i in range(0, len(seeds), size):
            batch = seeds[i:i + size]
            yield dict(first=batch.start, seeds=len(batch), seed_step=batch.step)


def schedule(decks, ranges):
    first = ranges[0][0]
    with TemporaryDirectory() as folder:
        _, native = duel_schedule(build_worker(), decks, first, ranges[-1][-1] - first + 1,
                                  Path(folder) / "native.jsonl")
    for seeds in ranges:
        for seed in seeds:
            for seat in (1, 2):
                match = native[seed, seat]
                for group in range(4):
                    yield dict(**match, GroupId=group)


def make_plan(decks, shard_size, smoke):
    if sha256(decks) != DECKS_SHA:
        raise ValueError("Expected the original ordered decks.json from wild_decks.py")
    names = json.loads(decks.read_bytes())
    ranges = SMOKE if smoke else RANGES
    rows = list(schedule(decks, ranges))
    train = [row for row in rows if row["Seed"] % 10]
    val = [row for row in rows if not row["Seed"] % 10]
    pairs = Counter((row["Primary"], row["Opponent"]) for row in train)
    if not smoke and (
        pairs != {pair: 8 for pair in permutations(names, 2)} or len(val) != 448
        or len({row["Primary"] for row in val}) != 12
        or {row[side] for row in val for side in ("Primary", "Opponent")} != set(names)
    ):
        raise ValueError("Native schedule does not cover the balanced training and validation sets")
    contents = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode()
    report = dict(decks_sha256=DECKS_SHA, schedule_sha256=hashlib.sha256(contents).hexdigest(),
                  shard_seeds=shard_size, smoke=smoke, shards=list(shards(ranges, shard_size)),
                  games=len(train), val_games=len(val), directed_pairs=len(pairs),
                  combinations=len({frozenset(pair) for pair in pairs}),
                  primary=Counter(row["Primary"] for row in train),
                  opponent=Counter(row["Opponent"] for row in train))
    return report, contents


def plan(args):
    report, contents = make_plan(args.decks, args.shard_seeds, args.smoke)
    args.run.mkdir(parents=True)
    shutil.copyfile(args.decks, args.run / "decks.json")
    (args.run / "schedule.jsonl").write_bytes(contents)
    (args.run / "plan.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def inputs(args):
    saved = json.loads((args.run / "plan.json").read_bytes())
    decks = args.run / "decks.json"
    expected, contents = make_plan(decks, positive(saved["shard_seeds"]), saved["smoke"])
    if saved != expected or (args.run / "schedule.jsonl").read_bytes() != contents:
        raise ValueError("Run differs from native plan")
    if saved["smoke"] != (args.device == "cpu"):
        raise ValueError("Use --device cpu for --smoke and --device cuda for the full experiment")
    source = verify_pair(args.init.parent)
    if args.init.name != "initial.pt" or source["initial_sha256"] != INITIAL_SHA:
        raise ValueError("Expected the original wild-init-v1 initial.pt")
    jobs = {args.run / "shards" / str(row["first"]): row for row in expected["shards"]}
    return decks, source, jobs


def check_batch(folder, batch, decks, source, device):
    report = check_manifest(folder, source)
    expected = dict(**batch, decks_sha256=DECKS_SHA, device=device, bf16=device == "cuda",
                    fast_sampling=device == "cuda", lethal_k=64, mull_draws=4)
    if not isinstance(report.get("decks"), dict) or list(report["decks"].items()) != list(json.loads(decks.read_bytes()).items()):
        raise ValueError(f"{folder}: wrong ordered decks")
    for key, value in expected.items():
        if report.get(key) != value:
            raise ValueError(f"{folder}: expected {key}={value}")
    return report


def sample(args):
    decks, source, jobs = inputs(args)
    worker = build_worker()
    collected = 0
    for folder, batch in jobs.items():
        if folder.exists():
            try:
                report = check_batch(folder, batch, decks, source, args.device)
                path = check_shard(folder, report)
                steps = sum(len(game["Steps"]) for game, _, _ in verified_games(path, report, worker))
                if steps != report["steps"]:
                    raise ValueError(f"{path}: step count differs from manifest")
                continue
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"Retry {folder}: {exc}", file=sys.stderr)
                failed = args.run / "failed" / f"{folder.name}-{time.time_ns()}"
                failed.parent.mkdir(exist_ok=True)
                folder.rename(failed)
        print(f"Collect {folder}", file=sys.stderr)
        report = collect(SimpleNamespace(init=args.init, decks=decks, device=args.device, out=folder,
                                         workers=args.workers, timeout=args.timeout, first=batch["first"],
                                         seeds=batch["seeds"]), seed_step=batch["seed_step"])
        print(f"{report['games']} games in {report['seconds']:.2f}s", file=sys.stderr)
        collected += 1
        if collected == args.limit:
            break
    return dict(collected=collected, planned=len(jobs))


def train(args):
    decks, source, jobs = inputs(args)
    if extra := set((args.run / "shards").glob("*")) - jobs.keys():
        raise ValueError(f"unexpected shard {min(extra).name}")
    for folder, batch in jobs.items():
        if not folder.is_dir():
            raise ValueError(f"missing shard {folder.name}")
        check_batch(folder, batch, decks, source, args.device)
    return train_exit(SimpleNamespace(init=args.init, version=args.version, device=args.device, out=args.out,
                                      offline_dirs=list(jobs), batch_games=4, epochs=1, seed=42, lr=1e-5))


def positive(value):
    if int(value) <= 0:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    prepare = actions.add_parser("plan")
    prepare.add_argument("--run", required=True, type=Path)
    prepare.add_argument("--decks", required=True, type=Path)
    prepare.add_argument("--shard-seeds", type=positive, default=56)
    prepare.add_argument("--smoke", action="store_true", help="Separate 24-game CPU plan")
    prepare.set_defaults(action=plan)
    gather = actions.add_parser("sample")
    fit = actions.add_parser("train")
    for action in (gather, fit):
        action.add_argument("--run", required=True, type=Path)
        action.add_argument("--init", required=True, type=Path)
        action.add_argument("--device", choices=("cpu", "cuda"), required=True)
    fit.add_argument("--version", required=True)
    fit.add_argument("--out", required=True, type=Path)
    fit.set_defaults(action=train)
    gather.add_argument("--workers", type=positive, default=4)
    gather.add_argument("--timeout", type=positive, default=3600)
    gather.add_argument("--limit", type=positive, help="Stop after collecting N new shards")
    gather.set_defaults(action=sample)
    args = parser.parse_args()
    try:
        print(json.dumps(args.action(args), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, argparse.ArgumentTypeError,
            subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
