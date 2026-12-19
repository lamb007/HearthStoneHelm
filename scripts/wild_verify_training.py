"""Recount the published wild-exit-v2 games with only the Python standard library."""
from collections import Counter
import csv
import hashlib
from itertools import permutations, product
import json
from pathlib import Path


def verify():
    folder = Path(__file__).resolve().parents[1] / "fixtures/wild-balanced"
    manifest = (folder / "training.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == "25b5d191b4a675de4c550553dd2a726de2931816260405b89a29500c662dd68c"
    training = json.loads(manifest)["training"]
    games = folder / "training-games.csv"
    assert hashlib.sha256(games.read_bytes()).hexdigest() == "860c076cabff032d5b08206ccf1e68724d594726d7d0ecfdb22f9a4fd2ad1c39"
    with games.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in row.keys() - {"Primary", "Opponent"}:
            row[key] = int(row[key])
        targets = row["PrimaryTargets"] + row["OpponentTargets"]
        assert 0 < targets <= row["Steps"] - row["Fallbacks"]

    rows.sort(key=lambda r: (r["Seed"], r["Seat"], r["GroupId"]))
    seeds = [*range(8200000, 8200552), *range(8200552, 8201103, 10)]
    assert training["seeds"] == seeds
    slots = [(r["Seed"], r["Seat"], r["GroupId"]) for r in rows]
    assert slots == list(product(seeds, (1, 2), range(4)))
    # Reconstruct the original schedule.jsonl byte for byte from actual games.
    schedule = hashlib.sha256()
    for row in rows:
        fields = {k: row[k] for k in ("Seed", "Seat", "Primary", "Opponent", "GroupId")}
        schedule.update((json.dumps(fields, ensure_ascii=False) + "\n").encode())
    assert schedule.hexdigest() == "7523c2ce0c5d701575204a087cad9cde75b9f6209f6a034b4849c0a1ea8756ae"

    train = [r for r in rows if r["Seed"] % 10]
    val = [r for r in rows if not r["Seed"] % 10]
    assert len(train) == training["games"] == 4416 and len(val) == training["val_games"] == 448
    decks = training["shards"][0]["decks"]
    assert Counter((r["Primary"], r["Opponent"]) for r in train) == {
        pair: 8 for pair in permutations(decks, 2)}
    appearances = Counter(r[side] for r in train for side in ("Primary", "Opponent"))
    assert appearances == training["appearances"] == dict.fromkeys(decks, 368)
    assert len({r["Primary"] for r in val}) == 12
    val_counts = Counter(r[side] for r in val for side in ("Primary", "Opponent"))
    assert val_counts == training["val_appearances"] and set(val_counts) == set(decks)
    assert sum(r["Steps"] for r in train) == training["steps"]
    assert sum(r["Steps"] for r in val) == training["val_steps"]
    assert sum(r["Fallbacks"] for r in train) == training["fallback_steps"]
    targets = Counter()
    for row in train:
        for side in ("Primary", "Opponent"):
            targets[row[side]] += row[side + "Targets"]
    metric, = training["metrics"]
    assert targets.total() == training["search_policy_steps"] == metric["search_policy_steps"]
    assert metric["optimizer_steps"] == 1104
    print("套牌,更新出场,搜索目标,验证出场")
    for deck in decks:
        print(deck, appearances[deck], targets[deck], val_counts[deck], sep=",")
    print(f"核对通过，共 {len(rows)} 局，{targets.total()} 个训练搜索目标。")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable verification.")
    verify()
