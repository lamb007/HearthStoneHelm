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
    data = load_wild(path, initial=True)
    if data["wild"].get("source_sha256") != DEFAULT_CHECKPOINT_SHA256:
        raise ValueError("Expected official r12a source SHA-256")
    return data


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
        load_initial(initial)
        shutil.copyfile(initial, baseline)
        report = dict(**info, vocab_size=len(vocab), initial_sha256=sha256(initial),
                      baseline_sha256=sha256(baseline))
        if report["initial_sha256"] != report["baseline_sha256"]:
            raise ValueError("Frozen baseline SHA-256 mismatch")
        manifest.write_text(json.dumps(report, indent=2), encoding="utf-8")
        for path in (initial, baseline, manifest):
            (out / path.name).hardlink_to(path)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", type=Path, required=True, help="Official standard checkpoint")
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True, help="Directory for a new model pair")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        print(json.dumps(initialize(args.init, args.version, args.out, args.seed)))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
