"""Train a Wild general checkpoint with HearthPilot's native offline ExIt CLI."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import time

import torch

from wild_init import inspect_pair, load_initial
from wild_native import build_worker
from wild_train import BUILD, auto, load_wild, probe, sha256
from wild_rollout import SEARCH, verified_games
from hslegend.adapters.hearthpilot.diagnostics import validate_training_decks


def check_shard(folder, report):
    path = folder / f"rollout-{report['first']}.jsonl"
    if report.get("shard") != path.name or auto.offline_rollout_shards(folder) != [path]:
        raise ValueError(f"{folder}: expected exactly one offline shard {path.name}")
    if not path.stat().st_size:
        raise ValueError(f"{path}: empty shard")
    if report.get("shard_sha256") != sha256(path):
        raise ValueError(f"{path}: shard_sha256 mismatch")
    return path


def check_manifest(folder, source):
    manifest = folder / "manifest.json"
    report = json.loads(manifest.read_bytes())
    games = report["seeds"] * 2 * SEARCH["group_k"]
    if games <= 0:
        raise ValueError(f"{manifest}: empty seed range")
    expected = dict(match_mode="wild", card_build=BUILD, engine="black-empire",
                    model_version=source["version"], model_sha256=source["initial_sha256"],
                    vocab_sha256=source["vocab_sha256"], search=SEARCH,
                    planned=games, games=games, complete=True, errors=0)
    for key, value in expected.items():
        if report.get(key) != value:
            raise ValueError(f"{manifest}: expected {key}={value}")
    if report.get("lethal_k", 64) != 64:
        raise ValueError(f"{manifest}: expected lethal_k=64")
    return report


def training_data(args, source):
    sample = None
    shards = []
    seeds = set()
    decks = {}
    appearances, val_appearances = Counter(), Counter()
    steps = val_steps = searched = fallbacks = 0
    worker = build_worker()
    for folder in args.offline_dirs:
        report = check_manifest(folder, source)
        path = check_shard(folder, report)
        if shards and (list(report["decks"].items()) != list(decks.items())
                       or report["decks_sha256"] != shards[0]["decks_sha256"]):
            raise ValueError(f"{folder}: ordered decks or decks_sha256 differ across shards")
        decks = report["decks"]
        if not shards:
            validate_training_decks(decks.values())
        batch = range(report["first"], report["first"] + report["seeds"])
        if overlap := seeds.intersection(batch):
            raise ValueError(f"{folder}: repeated seed {min(overlap)}")
        seeds.update(batch)
        before = steps + val_steps
        for game, searches, skipped in verified_games(path, report, worker):
            players = [game["Primary"], game["Opponent"]]
            if game["Seed"] % 10:
                sample = sample or game
                appearances.update(players)
                steps += len(game["Steps"])
                searched += searches
                fallbacks += skipped
            else:
                val_steps += len(game["Steps"])
                val_appearances.update(players)
        if report["steps"] != steps + val_steps - before:
            raise ValueError(f"{path}: step count differs from manifest")
        shards.append(report)

    train, val = auto.index_offline_games([(folder, None) for folder in args.offline_dirs])
    if not train:
        raise ValueError("No training games with Seed % 10 != 0")
    if len(train) + len(val) != sum(shard["games"] for shard in shards):
        raise ValueError("Native offline index differs from the verified game count")
    training = dict(method="exit", source_version=source["version"], source_sha256=source["initial_sha256"],
                    seeds=sorted(seeds), games=len(train), val_games=len(val), steps=steps, val_steps=val_steps,
                    search_policy_steps=searched, shards=shards, appearances=dict(appearances),
                    decks=[code for name, code in decks.items() if appearances[name]])
    if fallbacks:
        training["fallback_steps"] = fallbacks
    if val:
        training["val_appearances"] = dict(val_appearances)
    return sample, training


def train(args):
    start = time.monotonic()
    source = inspect_pair(args.init.parent)
    if args.init.name != "initial.pt" or json.loads((args.init.parent / "manifest.json").read_bytes()) != source:
        raise ValueError("Expected initial.pt from a verified wild_init.py pair")
    if not args.version.strip() or args.version == source["version"]:
        raise ValueError("Choose a new nonempty version")
    sample, training = training_data(args, source)
    args.out.mkdir(parents=True)
    native = args.out / "native"
    options = ["--iterations", "1", "--update-epochs", str(args.epochs), "--device", args.device,
               "--batch-games", str(args.batch_games), "--seed", str(args.seed), "--lr", str(args.lr),
               "--mask-eot-dead-features", "--eot-mask-version", "3"]
    if args.device == "cuda":
        options.append("--bf16")
    command = [sys.executable, auto.__file__, "exit", "--init", args.init, "--offline-dirs",
               *args.offline_dirs, "--out", native, *options]
    subprocess.run(command, check=True, stdout=sys.stderr)
    for folder, report in zip(args.offline_dirs, training["shards"], strict=True):
        check_shard(folder, report)
    metrics = [json.loads(line) for line in (native / "exit-log.jsonl").read_bytes().splitlines()]
    if len(metrics) != args.epochs or any(
            m["train_games"] != training["games"] or m["val_games"] != training["val_games"]
            or m["search_policy_steps"] != training["search_policy_steps"] or not m["search_policy_steps"]
            for m in metrics):
        raise ValueError("Native ExIt counts differ from verified games or search targets")
    final = native / "final.pt"
    training.update(device=args.device, seed=args.seed, lr=args.lr, epochs=args.epochs, batch_games=args.batch_games,
                    options=options, metrics=metrics, loss=metrics[-1]["pg_loss"], final_sha256=sha256(final))
    info = dict(schema=1, match_mode="wild", card_build=BUILD, kind="general", version=args.version,
                vocab_sha256=source["vocab_sha256"], training=training)
    data = torch.load(final, weights_only=True, map_location="cpu")
    initial = load_initial(args.init)
    if not any(not torch.equal(t, initial["state_dict"][k]) for k, t in data["state_dict"].items()):
        raise ValueError("Native ExIt did not update weights")
    candidate = args.out / "candidate.pt"
    pending = candidate.with_suffix(".partial")
    torch.save(dict(data, wild=info), pending)
    load_wild(pending)
    prediction = probe(pending, sample)
    if inspect_pair(args.init.parent) != source:
        raise ValueError("Initial weights or frozen baseline changed during training")
    pending.rename(candidate)
    report = dict(**info, source=source, candidate_sha256=sha256(candidate), probe=prediction,
                  seconds=time.monotonic() - start)
    (args.out / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", type=Path, required=True, help="initial.pt from wild_init.py")
    parser.add_argument("--offline-dirs", type=Path, nargs="+", required=True, help="wild_rollout.py directories")
    parser.add_argument("--out", type=Path, required=True, help="New directory")
    parser.add_argument("--version", required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch-games", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--lr", type=float, default=1e-5)
    args = parser.parse_args()
    if min(args.epochs, args.batch_games) < 1 or not 0 < args.lr < math.inf:
        parser.error("Use positive epochs, batch size and learning rate")
    try:
        print(json.dumps(train(args), ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, IndexError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
