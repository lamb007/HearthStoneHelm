"""Seal independent Wild lists from an archived collection before model evaluation."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.wild_collect import BUILD, ROOT, simulate
from scripts.wild_decks import encode
from scripts.wild_scan import catalog
from wild_checkpoint import VOCAB_SHA256, load_wild
from wild_train import sha256 as file_sha
from wild_balanced import DECKS_SHA, INITIAL_SHA, RANGES, schedule
from wild_rollout import shard_seeds
from hslegend.adapters.hearthpilot.diagnostics import scan, summarize

OPPONENTS = ROOT / "fixtures/wild-exit/evaluation/decks.json"
MINIMUM = 12
PRIOR = ROOT / "fixtures/wild-run/holdout.json"
FIRST = ROOT / "fixtures/wild-exit/training.json"


def history(record):
    """Reconstruct both sides of every update and validation game from the shard plan."""
    train = record["training"]
    if (record["match_mode"] != "wild" or record["card_build"] != BUILD or train["method"] != "exit"
            or train["source_version"] != "wild-init-v1" or train["source_sha256"] != INITIAL_SHA
            or record["vocab_sha256"] != VOCAB_SHA256):
        raise ValueError("Expected Wild ExIt training from wild-init-v1")
    decks = train["shards"][0]["decks"]
    raw = encode(decks)
    ranges = []
    for part in train["shards"]:
        batch = shard_seeds(part)
        if (not part["complete"] or part["errors"] or part["model_sha256"] != INITIAL_SHA
                or part["games"] != len(batch) * 8 or part["search"]["group_k"] != 4
                or list(part["decks"].items()) != list(decks.items())
                or part["decks_sha256"] != sha256(raw).hexdigest()):
            raise ValueError("Incomplete training shard or wrong deck pool")
        ranges.append(batch)
    seeds = [s for batch in ranges for s in batch]
    if sorted(seeds) != train["seeds"] or len(seeds) != len(set(seeds)):
        raise ValueError("Missing or duplicate training seeds")

    updates, validation = Counter(), Counter()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "decks.json"
        path.write_bytes(raw)
        for game in schedule(path, sorted(ranges, key=lambda batch: batch.start)):
            counts = updates if game["Seed"] % 10 else validation
            counts.update((game["Primary"], game["Opponent"]))
    if (updates != train["appearances"] or validation != train.get("val_appearances", {})
            or sum(updates.values()) != train["games"] * 2
            or sum(validation.values()) != train["val_games"] * 2
            or [code for name, code in decks.items() if name in updates] != train["decks"]):
        raise ValueError("Incomplete two-sided training history")
    return {decks[name] for name in updates.keys() | validation.keys()}


def main_identity(row):
    """Validate WildScan's CLASS/card,.../owner:card,... before ignoring sideboards."""
    hero, main, side = row["Identity"].split("/")
    cards = main.split(",")
    extras = side.split(",") if side else []
    if (not hero or hero != row["Contents"]["hero_class"] or cards != sorted(cards)
            or any(not card or ":" in card for card in cards) or extras != sorted(extras)):
        raise ValueError("Invalid canonical deck identity")
    for entry in extras:
        owner, card = entry.split(":")
        if owner not in cards or not card:
            raise ValueError("Invalid canonical sideboard identity")
    return hero, tuple(cards)


def screen(entries, fixed, used):
    prior = json.loads(PRIOR.read_bytes()).values()
    codes = [*sorted(used), *prior, *(e["code"] for e in entries)]
    support, rows, engine = scan([], {code: code for code in codes})
    diagnostics = summarize(catalog(), support, rows, engine)["decks"]
    trained = set()
    for code in used:
        if not diagnostics[code]["ok"] or not rows[code]["Identity"]:
            raise ValueError("Unverifiable training deck")
        trained.add(rows[code]["Identity"])
    mains = {code: main_identity(row) for code, row in rows.items() if row["Identity"]}
    trained_mains = {mains[code] for code in used}
    evaluated = {rows[code]["Identity"] for code in prior}
    if None in evaluated:
        raise ValueError("Unverifiable prior holdout")
    training_cards = {name: Counter(mains[code][1]) for name, code in fixed.items()}

    def similarity(code):
        if code not in mains:
            return 1, 0, ""
        cards = Counter(mains[code][1])
        count, nearest = max(((cards & other).total(), name) for name, other in training_cards.items())
        return count / cards.total(), count, nearest

    overlap = {code: similarity(code) for code in rows}
    ranked = sorted(enumerate(entries), key=lambda pair: overlap[pair[1]["code"]][0])
    accepted, excluded, seen, styles = {}, [], {}, set()
    for index, entry in ranked:
        name, code = entry["name"], entry["code"]
        style = name.split(" #", 1)[0]
        result, row = diagnostics[code], rows[code]
        identity = row["Identity"]
        reason, detail = result["reason"], result["error"]
        if reason:
            if result["missing"]:
                detail = [c["dbf_id"] for c in result["missing"]]
        elif row["Code"] != code or not identity:
            reason, detail = "invalid_code", "Original code required"
        elif identity in trained:
            reason, detail = "training", identity
        elif mains[code] in trained_mains:
            reason, detail = "same_main", identity
        elif identity in evaluated:
            # The sealed manifest stores the original label, independent of the fixture location.
            reason, detail = "prior_evaluation", "docs/wild-run/holdout.json"
        elif identity in seen:
            reason, detail = "duplicate", seen[identity]
        elif style in styles:
            reason, detail = "same_archetype", style
        elif len(accepted) == MINIMUM:
            reason, detail = "quota", MINIMUM
        elif name in fixed:
            raise ValueError(f"Name collision: {name}")
        else:
            seen[identity] = name
            mirror, error = simulate(name, code, 4000)
            if error:
                reason, detail = "simulation_failed", error
            else:
                styles.add(style)
                accepted[name] = dict(code=code, source=entry["source"], identity=identity, archetype=style,
                                      hero=row["Hero"], mirror=mirror, shared_main=overlap[code][1],
                                      nearest=overlap[code][2])
                continue
        excluded.append(dict(index=index, name=name, reason=reason, detail=detail))
    return dict(card_build=BUILD, engine=engine, match_mode="wild", accepted=accepted,
                excluded=excluded, shortfall=max(0, MINIMUM - len(accepted)))


def check_weights(args, records):
    if not args.baseline:
        return
    if file_sha(args.baseline) != INITIAL_SHA:
        raise ValueError("Frozen baseline SHA-256 mismatch")
    load_wild(args.baseline, initial=True)
    for path, record in zip([args.v1, args.v2], records):
        if file_sha(path) != record["candidate_sha256"]:
            raise ValueError(f"{path}: SHA-256 mismatch")
        metadata = load_wild(path)["wild"]
        if any(record[key] != value for key, value in metadata.items()):
            raise ValueError(f"{path}: training manifest differs from checkpoint")
    if args.v2:
        train = records[1]["training"]
        if (train["seeds"] != [s for batch in RANGES for s in batch]
                or train["shards"][0]["decks_sha256"] != DECKS_SHA
                or records[1]["version"] == records[0]["version"]):
            raise ValueError("Expected the balanced Wild training run")


def check_seal(folder, report, decks, first):
    original = json.loads((folder / "manifest.json").read_bytes())
    expected = report | {"models": {first["version"]: first["candidate_sha256"]}}
    if original != expected or (folder / "decks.json").read_bytes() != decks:
        raise ValueError("Final recheck differs from the sealed holdout")
    report["sealed_manifest_sha256"] = file_sha(folder / "manifest.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--training", type=Path, help="Additional Wild ExIt training manifest")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--v1", type=Path)
    parser.add_argument("--v2", type=Path)
    parser.add_argument("--sealed", type=Path, help="Original holdout folder for final recheck")
    args = parser.parse_args()
    if bool(args.baseline) != bool(args.v1):
        parser.error("Supply --baseline and --v1 together")
    if args.sealed or args.v2 or (args.training and args.baseline):
        if not all((args.baseline, args.v1, args.v2, args.sealed, args.training)):
            parser.error("Final recheck needs --sealed --training --baseline --v1 --v2")
    try:
        raw = args.sources.read_bytes()
        entries = json.loads(raw)
        if not isinstance(entries, list) or not all(
                isinstance(e, dict) and all(isinstance(e.get(k), str) and e[k].strip()
                                            for k in ("name", "code", "source")) for e in entries):
            raise ValueError("Expected entries with name, code and source")
        opponents = OPPONENTS.read_bytes()
        if sha256(opponents).hexdigest() != DECKS_SHA:
            raise ValueError("Changed training and opponent pool")
        fixed = json.loads(opponents)
        used = set(fixed.values())
        records = [json.loads(FIRST.read_bytes())]
        if args.training:
            records.append(json.loads(args.training.read_bytes()))
        check_weights(args, records)
        for record in records:
            used.update(history(record))
        report = screen(entries, fixed, used)
        report["models"] = {r["version"]: r["candidate_sha256"] for r in records}
        decks = encode({k: v["code"] for k, v in report["accepted"].items()})
        report.update(sources_sha256=sha256(raw).hexdigest(), opponents_sha256=sha256(opponents).hexdigest(),
                      decks_sha256=sha256(decks).hexdigest())
        report.update(baseline_sha256=INITIAL_SHA, weights_verified=bool(args.baseline))
        if args.sealed:
            check_seal(args.sealed, report, decks, records[0])
        args.out.mkdir(parents=True)
        (args.out / "manifest.json").write_bytes(encode(report))
        if report["shortfall"]:
            print(f"Missing {report['shortfall']} of {MINIMUM} independent decks", file=sys.stderr)
            return 1
        (args.out / "decks.json").write_bytes(decks)
        print(report["decks_sha256"])
    except (OSError, ValueError, AttributeError, TypeError, IndexError, KeyError, subprocess.SubprocessError) as exc:
        parser.error(f"Cannot verify training or holdout: {exc}")


if __name__ == "__main__":
    sys.exit(main())
