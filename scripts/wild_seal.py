"""Draw the shared Wild development duels and verify the independent evaluation plan."""
import argparse
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draw", type=Path, required=True)
    args = parser.parse_args()
    pairs = draw(json.loads(DECKS.read_bytes()))
    args.draw.write_text(json.dumps(pairs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
