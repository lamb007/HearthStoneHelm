"""Fine-tune a standard or Wild AutoStone model on Wild self-play."""
import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import torch
from torch.nn import functional as F

from env_bootstrap import DEFAULT_CHECKPOINT_SHA256
from wild_scan import BUILD, ROOT, catalog, wild
from wild_checkpoint import load_wild
from hslegend.adapters.hearthpilot.diagnostics import diagnose

sys.path.insert(0, str(ROOT / "hearthpilot/exp"))
import train_autostone as auto

# In-turn positions get less weight per row in long games, as in upstream BC.
WEIGHTS = SimpleNamespace(in_turn_vf_weight=1, turn0_weight=1)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def standard_model(path, device):
    if sha256(path) != DEFAULT_CHECKPOINT_SHA256:
        raise ValueError("Expected the official r12a-eotv3-mild-18k standard checkpoint (SHA-256 mismatch)")
    model, vocab = auto.load_checkpoint(path, device)
    cards = catalog().values()
    # Include generated tokens and components from every Wild expansion, even
    # those never observed in the training set. New card deltas are trainable.
    sets = {c["set"] for c in cards if wild(c)}
    ids = {c["id"] for c in cards if c.get("set") in sets}
    zeros = [0.] * model.config.sem_dim
    return auto.expand_model_vocab(model, vocab, dict.fromkeys(ids - vocab.keys(), zeros))


def read_games(path, offsets=None):
    with path.open("rb") as stream:
        for i, line in enumerate(stream, 1):
            if not line.strip():
                continue
            game = json.loads(line)
            if game.get("MatchMode") != "wild" or game.get("CardBuild") != BUILD:
                raise ValueError(f"{path}:{i} expected wild self-play, card build {BUILD}")
            if (game["Winner"] not in (0, 1, 2) or not game["Steps"]
                    or not game["PrimaryCode"] or not game["OpponentCode"]):
                raise ValueError(f"{path}:{i} incomplete game")
            for step in game["Steps"]:
                if step["ChosenIdx"] not in range(len(step["Actions"])):
                    raise ValueError(f"{path}:{i} invalid ChosenIdx")
            for key in ("Steps", "EotSamples", "Turn0Samples"):
                for sample in game.get(key, []):
                    state = sample["State"]
                    if len(state.get("Dense128", [])) != 128 or any(
                            len(t["Attrs"]) != 44 for t in state["Tokens"]):
                        raise ValueError(f"{path}:{i} expected Dense128 and 44 token attributes")
            if offsets is not None:
                offsets.append(stream.tell() - len(line))
            yield game


def specialist_seats(game, code):
    primary = game["Seat"]
    if primary not in (1, 2):
        raise ValueError("Invalid primary seat")
    seats = set()
    if game["PrimaryCode"] == code:
        seats.add(primary)
    if game["OpponentCode"] == code:
        seats.add(3 - primary)
    return seats


def for_training(game, code):
    if not code:
        return game
    seats = specialist_seats(game, code)
    # Preserve both event histories so EventCursor still describes the full game.
    return dict(game, **{key: [s for s in game.get(key, []) if s["Seat"] in seats]
                         for key in ("Steps", "EotSamples", "Turn0Samples")})


def index_games(path, code):
    """Validate before training. Retain only file offsets and a single probe game."""
    offsets = []
    sample = None
    decks = set()
    steps = 0
    for game in read_games(path, offsets):
        selected = for_training(game, code)
        if not selected["Steps"]:
            offsets.pop()
            continue
        sample = sample or game
        decks.update((game["PrimaryCode"], game["OpponentCode"]))
        steps += len(selected["Steps"])
    if not sample:
        raise ValueError("Specialist deck code has no matching training steps" if code else "Empty training data")
    return offsets, sample, sorted(decks), steps


def read_batch(stream, offsets, code):
    for offset in offsets:
        stream.seek(offset)
        yield for_training(json.loads(stream.readline()), code)


def fit(model, vocab, offsets, args, stream):
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0)
    rng = random.Random(args.seed)
    model.train()
    for epoch in range(args.epochs):
        rng.shuffle(offsets)
        losses = []
        for i, batch in enumerate(auto.batches(offsets, args.batch_games), 1):
            group = list(read_batch(stream, batch, args.specialist))
            inputs, targets = auto.trajectory_batch(group, vocab, args.device, WEIGHTS, config=model.config)
            output = model.forward_game_trajectory(*inputs)
            vf = F.binary_cross_entropy_with_logits(output["value_logit"], targets["outcome"], reduction="none")
            loss = auto.weighted_mean(vf, targets["weights"])
            rows = targets["policy_rows"]
            if len(rows):
                loss = loss + F.cross_entropy(output["policy_logits"][rows], targets["chosen"])
            if not torch.isfinite(loss):
                raise ValueError("Non-finite loss")
            losses.append(auto.optimize(model, optimizer, loss))
            if i % 100 == 0:
                print(f"epoch {epoch + 1}: {i * args.batch_games}/{len(offsets)} games", file=sys.stderr, flush=True)
    return sum(losses) / len(losses)


@torch.inference_mode()
def probe(path, game, deck_code=None):
    model, vocab = auto.load_checkpoint(path, "cpu")
    inputs, targets = auto.trajectory_batch([game], vocab, "cpu", WEIGHTS, config=model.config)
    output = model.eval().forward_game_trajectory(*inputs)
    seats = specialist_seats(game, deck_code) if deck_code else {1, 2}
    step = next((i for i in targets["policy_rows"].tolist() if game["Steps"][i]["Seat"] in seats), None)
    if step is None:
        raise ValueError("No multi-action decision in probe game")
    logits = output["policy_logits"][step, :len(game["Steps"][step]["Actions"])]
    value = output["value_logit"][step]
    if not torch.isfinite(logits).all() or not torch.isfinite(value):
        raise ValueError("Non-finite prediction after reload")
    return dict(step=step, choice=int(logits.argmax()), win_probability=float(value.sigmoid()))


def train(args):
    if args.out.exists():
        raise ValueError(f"Output already exists: {args.out}")
    offsets, sample, decks, steps = index_games(args.games, args.specialist)
    if args.probe:
        sample = next(read_games(args.probe), None)
    if not sample:
        raise ValueError("Empty probe data")
    torch.manual_seed(args.seed)
    training = dict(decks=decks, source_sha256=sha256(args.resume or args.init), games_sha256=sha256(args.games))
    if args.resume:
        source = load_wild(args.resume)["wild"]
        if source["kind"] != "general":
            raise ValueError("Expected a Wild general model")
        if source["version"] == args.version:
            raise ValueError("Choose a new version")
        report = diagnose({code: code for code in decks})
        for code, result in report["decks"].items():
            if not result["ok"]:
                raise ValueError(f"Invalid deck {code}: {result['error']}")
        training.update(source_version=source["version"], batch_decks=decks,
                        decks=sorted(set(source["training"]["decks"]).union(decks)))
        model, vocab = auto.load_checkpoint(args.resume, args.device)
    else:
        model, vocab = standard_model(args.init, args.device)
    with args.games.open("rb") as stream:
        loss = fit(model, vocab, offsets, args, stream)
    if sha256(args.games) != training["games_sha256"]:
        raise ValueError("Training data changed during training")
    training.update(games=len(offsets), steps=steps,
                    device=args.device, epochs=args.epochs, batch_games=args.batch_games,
                    seed=args.seed, lr=args.lr, loss=loss)
    info = dict(schema=1, match_mode="wild", card_build=BUILD, version=args.version,
                kind="general", training=training)
    if args.specialist:
        info.update(kind="specialist", deck_code=args.specialist)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
        path = Path(directory) / "model.pt"
        auto.save_checkpoint(path, model.cpu(), vocab, wild=info)
        load_wild(path)
        prediction = probe(path, sample, None if args.probe else args.specialist)
        args.out.hardlink_to(path)  # Publish only after reload, atomically and without replacing files.
    return dict(**info, vocab_size=len(vocab), probe=prediction)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--init", type=Path, help="Official standard checkpoint")
    source.add_argument("--resume", type=Path, help="Continue from a Wild general checkpoint")
    parser.add_argument("--specialist", metavar="CODE", help="Train only seats playing this exact deck code")
    parser.add_argument("--games", type=Path, required=True, help="wild-selfplay JSONL")
    parser.add_argument("--probe", type=Path, help="Check inference on the first game of a separate JSONL")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch-games", type=int, default=1)
    parser.add_argument("--lr", type=float, default=1e-5)
    args = parser.parse_args()
    if args.specialist is not None and (not args.resume or not args.specialist.strip()):
        parser.error("--specialist requires --resume and a deck code")
    if args.epochs < 1 or args.batch_games < 1 or not (0 < args.lr < math.inf) or not args.version.strip():
        parser.error("Use positive epochs, batch-games, and learning rate and a nonempty version")
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("Available devices: cpu. CUDA requires an NVIDIA GPU, driver and CUDA-enabled PyTorch")
    try:
        print(json.dumps(train(args), allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, IndexError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
