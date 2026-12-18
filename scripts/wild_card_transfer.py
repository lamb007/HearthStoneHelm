"""Evaluate learned Wild card offsets without replacing the pretrained decision network."""
import argparse
from pathlib import Path
import subprocess
import tempfile

import torch

from wild_train import auto, load_wild, sha256, standard_model, validate_training_decks


def transfer(args):
    if args.out.exists():
        raise ValueError(f"Output already exists: {args.out}")
    trained = load_wild(args.trained)
    source = trained["wild"]
    if source["kind"] != "general" or not args.version.strip() or args.version == source["version"]:
        raise ValueError("Use a general Wild model and a distinct nonempty output version")
    model, vocab = standard_model(args.init, "cpu")
    if trained["vocab"] != vocab:
        raise ValueError("Card IDs must have identical embedding indices")
    validate_training_decks(source["training"]["decks"])
    with torch.no_grad():
        model.card_delta.weight.copy_(trained["state_dict"]["card_delta.weight"])

    # The loss describes the source run. Only the card-specific offsets transfer.
    training = dict(source["training"], transfer="card_delta.weight",
                    source_version=source["version"], source_sha256=sha256(args.trained),
                    backbone_sha256=sha256(args.init))
    info = dict(source, version=args.version, training=training)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as folder:
        path = Path(folder) / "model.pt"
        auto.save_checkpoint(path, model, vocab, wild=info)
        load_wild(path)
        args.out.hardlink_to(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", type=Path, required=True, help="Official Standard checkpoint")
    parser.add_argument("--trained", type=Path, required=True, help="Wild general checkpoint")
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    try:
        transfer(parser.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
