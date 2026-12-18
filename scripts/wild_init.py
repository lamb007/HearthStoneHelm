"""Expand official r12a once for native Wild self-play and preserve its frozen baseline."""
import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import torch

from env_bootstrap import DEFAULT_CHECKPOINT_FILENAME, DEFAULT_CHECKPOINT_SHA256
from wild_train import BUILD, auto, sha256, standard_model
from wild_checkpoint import digest, load_wild


def load_initial(path):
    try:
        data = load_wild(path, initial=True)
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    meta = data["wild"]
    if (meta.get("source_version") != DEFAULT_CHECKPOINT_FILENAME
            or meta.get("source_sha256") != DEFAULT_CHECKPOINT_SHA256):
        raise ValueError(f"{path}: expected official r12a source and SHA-256")
    return data


def inspect_pair(folder):
    initial, baseline = folder / "initial.pt", folder / "baseline.pt"
    if initial.samefile(baseline):
        raise ValueError("Expected an independent copy for baseline.pt")
    model = load_initial(initial)
    load_initial(baseline)
    report = dict(**model["wild"], vocab_size=len(model["vocab"]),
                  initial_sha256=sha256(initial), baseline_sha256=sha256(baseline))
    if report["initial_sha256"] != report["baseline_sha256"]:
        raise ValueError("Frozen baseline.pt SHA-256 mismatch")
    return report


def verify_pair(folder):
    report = inspect_pair(folder)
    if report != json.loads((folder / "manifest.json").read_bytes()):
        raise ValueError("Model metadata or SHA-256 differs from manifest.json")
    return report


def initialize(source, version, out, seed):
    if not version.strip():
        raise ValueError("Expected a nonempty version")
    out.mkdir(parents=True, exist_ok=True)
    names = ("initial.pt", "baseline.pt", "manifest.json")
    for name in names:
        if (out / name).exists():
            raise ValueError(f"Output already exists: {out / name}")
    torch.manual_seed(seed)
    model, vocab = standard_model(source, "cpu")
    info = dict(schema=1, match_mode="wild", card_build=BUILD, version=version,
                kind="general", stage="initial", source_version=DEFAULT_CHECKPOINT_FILENAME,
                source_sha256=DEFAULT_CHECKPOINT_SHA256, seed=seed, vocab_sha256=digest(vocab))
    with TemporaryDirectory(dir=out) as folder:
        initial, baseline, manifest = (Path(folder) / name for name in names)
        auto.save_checkpoint(initial, model, vocab, wild=info)
        shutil.copyfile(initial, baseline)
        report = inspect_pair(Path(folder))
        manifest.write_text(json.dumps(report, indent=2), encoding="utf-8")
        for path in (initial, baseline, manifest):
            (out / path.name).hardlink_to(path)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--init", type=Path, help="Official standard checkpoint")
    action.add_argument("--verify", type=Path, help="Check an existing pair and its manifest")
    parser.add_argument("--version")
    parser.add_argument("--out", type=Path, help="Directory for a new model pair")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        if args.verify:
            report = verify_pair(args.verify)
        else:
            if not args.version or not args.out:
                parser.error("--init requires --version and --out")
            report = initialize(args.init, args.version, args.out, args.seed)
        print(json.dumps(report))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
