"""Draw the shared Wild development duels and verify the independent evaluation plan."""
import argparse
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
BALANCED = ROOT / "docs/wild-balanced"
DECKS = ROOT / "docs/wild-exit/evaluation/decks.json"


def draw(decks):
    """First six rounds of the circle method after a fixed random draw."""
    order = list(decks)
    Random(91).shuffle(order)
    pairs = []
    for _ in range(6):
        pairs.extend([order[i], order[-i-1]] for i in range(12))
        order.insert(1, order.pop())
    return pairs


def read(path):
    return json.loads(path.read_bytes())


def pools(verified):
    manifest = verified / "manifest.json"
    if sha256(manifest.read_bytes()).hexdigest() != "8ca380a997bbfae9ff6b1f2a63fd544b054e324240ed8dcbef7ff473d2c3b106":
        raise ValueError(f"Different holdout verification in {manifest}")
    record = read(manifest)
    for path, key in ((DECKS, "opponents"), (verified / "decks.json", "decks")):
        if sha256(path.read_bytes()).hexdigest() != record[key + "_sha256"]:
            raise ValueError(f"Expected verified {key} in {path}")
    decks = read(DECKS)
    held = read(verified / "decks.json")
    return {"main": (decks, list(combinations(decks, 2))),
            "holdout": (decks | held, list(product(held, decks)))}


def prepare(out, inputs):
    from wild_decks import encode

    out.mkdir(parents=True)
    for name, (decks, pairs) in inputs.items():
        folder = out / name
        folder.mkdir()
        (folder / "decks.json").write_bytes(encode(decks))
        (folder / "pairs.json").write_bytes(encode(pairs))
        (folder / "archetypes.json").write_bytes(encode({k: k for k in decks}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--draw", type=Path)
    mode.add_argument("--prepare", type=Path)
    parser.add_argument("--verified", type=Path, default=BALANCED / "verified")
    args = parser.parse_args()
    if args.draw:
        pairs = draw(read(DECKS))
        args.draw.write_text(json.dumps(pairs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    else:
        try:
            prepare(args.prepare, pools(args.verified))
        except (ValueError, OSError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
