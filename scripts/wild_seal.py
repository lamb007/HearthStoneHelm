"""Draw the shared Wild development duels and verify the independent evaluation plan."""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations, product
import json
from math import ceil, isclose
import os
from pathlib import Path
from random import Random
import re
from statistics import mean, stdev, variance
import subprocess
from tempfile import TemporaryDirectory

PLAN_SHA = "983ed55638793b52aefe9a55b572a6ecd97104a63711f913c9d1408579c89d02"
AMENDMENT_SHAS = (
    "9f58ee83cd24b140865b07c4f898b19a915c35443cbfcbfa02acc1a052c99513",
    "e91e194a2451b7d6684f71d2a798284bfdb3ce236a6850b3becd6d4604063e08",
    "fd18b3b6d53f7c45b2c8470ce8ceb5cce8ff4ac79a8b77b19946abac7b0275e1",
)
ROOT = Path(__file__).resolve().parents[1]
LOOKAHEAD_SHA = "5cfc26c8f1be8cd0173803e6d09ff76d42b325188c48fd4d798cea22bfb24f05"
BALANCED = ROOT / "fixtures/wild-balanced"
FIRST = ROOT / "fixtures/wild-exit/training.json"
SECOND = BALANCED / "training.json"
DECKS = ROOT / "fixtures/wild-exit/evaluation/decks.json"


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


def schedule(first, pairs, rounds):
    """Native schedule_only byte representation for the two frozen deck lists."""
    from wild_native import cross_schedule

    lines = []
    for row in cross_schedule(first, pairs, rounds):
        line = json.dumps(row, separators=(",", ":"))
        lines.append(re.sub(r"\\u([0-9a-f]{4})", lambda m: "\\u" + m[1].upper(), line))
    return ("\n".join(lines) + "\n").encode()


def prepare(out, inputs, phases):
    from wild_decks import encode

    out.mkdir(parents=True)
    for name, spec in phases.items():
        decks, pairs = inputs[spec["pool"]]
        folder = out / name
        folder.mkdir()
        (folder / "schedule.jsonl").write_bytes(schedule(spec["first"], pairs, spec["rounds"]))
        (folder / "decks.json").write_bytes(encode(decks))
        (folder / "pairs.json").write_bytes(encode(pairs))
        (folder / "archetypes.json").write_bytes(encode({k: k for k in decks}))


def require_digest(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Amendment differs from sealed evidence: {path}")


def check_amendments(path):
    # The first amendment recorded one interrupted duel inline.
    require_digest(path, AMENDMENT_SHAS[0])
    first = read(path)
    if first["plan_sha256"] != PLAN_SHA:
        raise ValueError("Plan differs from amendment")
    interrupted = first["interrupted"]
    archive = path.parent / "evaluation/interrupted" / interrupted["version"] / interrupted["phase"]
    for name, digest in interrupted["files"].items():
        require_digest(archive / name, digest)
    report = read(archive / "report.json")
    if (report["complete"] or report["worker_exit"] != interrupted["worker_exit"] or
            report["patch_sha256"] != first["original_patch_sha256"]):
        raise ValueError("Expected the incomplete original duel")

    # Each subsequent correction binds the preceding seal and the worker's checksums.
    archives = [archive]
    patch = first["scoring_patch_sha256"]
    for number, digest in enumerate(AMENDMENT_SHAS[1:], 2):
        correction = path.with_name(f"amendment-{number}.json")
        require_digest(correction, digest)
        record = read(correction)
        voided = record["invalidated"]
        if record["previous_amendment_sha256"] != AMENDMENT_SHAS[number - 2] or voided["eligible"] is not False:
            raise ValueError(f"Invalid amendment chain at {correction}")
        directory = path.parent / voided["archive"]
        sums = directory / "sums"
        require_digest(sums, voided["sums_sha256"])
        for line in sums.read_text(encoding="utf-8").splitlines():
            checksum, name = line.split("  ", 1)
            file = directory / name
            require_digest(file, checksum)
            if file.name == "report.json" and read(file)["patch_sha256"] != patch:
                raise ValueError(f"Unexpected archived engine in {file}")
            # A stopped worker can leave raw games without ever writing a report.
            if file.name == "games.jsonl":
                archives.append(file.parent)
        patch = record["scoring_patch_sha256"]
    require_digest(ROOT / "patches/wild.patch", patch)
    return first["original_patch_sha256"], archives


def reject_reuse(folder, archive):
    # The old rows lack a patch ID. Catch accidental reuse even after JSON reformatting.
    if not read(folder / "report.json")["complete"]:
        return  # compare() will reject an incomplete run.

    def key(row):
        return row["Seed"], row["Seat"], row["Ownership"]

    with (archive / "games.jsonl").open("rb") as prior:
        original = {key(row): row for row in map(json.loads, prior)}
    with (folder / "games.jsonl").open("rb") as current:
        for row in map(json.loads, current):
            if original.get(key(row)) == row:
                raise ValueError(f"{folder}: reused archived game {key(row)} from {archive}")


def check_engine(pilot):
    # Allow reproduction of the archived reports from a newer checkout without
    # changing the sealed patch hash required of every historical duel.
    git = ["git", "-C", str(pilot)]
    if subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip() != "f41724321d590a845d2ec5fd2947a273582f3d6f":
        raise ValueError("HearthPilot must be at f417243")
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / "index"))
        subprocess.run([*git, "read-tree", "HEAD"], check=True, env=env)
        subprocess.run([*git, "apply", "--cached", "--whitespace=nowarn", ROOT / "patches/wild.patch"],
                       check=True, env=env)
        if (pilot / "exp/AdvisorLookahead.cs").exists():
            overlay = ROOT / "patches/lookahead.patch"
            require_digest(overlay, LOOKAHEAD_SHA)
            subprocess.run([*git, "apply", "--cached", "--whitespace=nowarn", overlay],
                           check=True, env=env)
        subprocess.run([*git, "update-index", "-q", "--refresh"], check=True, env=env)
        if (subprocess.run([*git, "diff-files", "--quiet"], env=env).returncode or
                subprocess.check_output([*git, "ls-files", "--others", "--exclude-standard"], env=env)):
            raise ValueError("HearthPilot differs from f417243 with wild.patch applied")


def check_breakdown(folder, decks):
    from wild_duel import group_results

    report = read(folder / "report.json")
    if read(folder / "archetypes.json") != {k: k for k in decks}:
        raise ValueError(f"{folder}: unexpected archetype labels")
    games = {}
    for line in (folder / "games.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        games[row["Seed"], row["Seat"], row["Ownership"]] = row
    if set(report["decks"]) != decks.keys() or set(report["archetypes"]) != decks.keys():
        raise ValueError(f"{folder}: incomplete deck or archetype report")
    for name, code in decks.items():
        stats = group_results(games, {name})
        for side, values in stats.items():
            # The order of completion and Python's summation may change the last digits.
            if values.get("avgDecisionMs") is not None:
                reported = report["decks"][name][side]["avgDecisionMs"]
                if isclose(values["avgDecisionMs"], reported, rel_tol=1e-12):
                    values["avgDecisionMs"] = reported
        if (report["decks"][name] != dict(code=code, **stats)
                or report["archetypes"][name] != dict(decks=[name], **stats)):
            raise ValueError(f"{folder}: incorrect deck or archetype report for {name}")


def check_duel(folder, model, decks, pairs, first, rounds, profile="advisor", baseline=None, *, pilot_patch=None):
    from wild_regression import compare, duel_identity

    identity = dict(duel_identity(model), device="cuda", precision="bf16", fast_sampling=True, profile=profile)
    if pilot_patch:
        identity["patch_sha256"] = pilot_patch
    if baseline:
        identity.update(baseline=baseline["version"], baseline_sha256=baseline["candidate_sha256"],
                        baseline_training_seeds=baseline["training"]["seeds"])
    expected = dict(first=first, seeds=len(pairs) * rounds)
    scores = compare(folder, decks, pairs, identity, [], expected=expected)
    if (folder / "schedule.jsonl").read_bytes() != schedule(first, pairs, rounds):
        raise ValueError(f"{folder}: wrong schedule bytes")
    check_breakdown(folder, decks)
    return scores


def statistics(scores):
    return dict(mean=mean(scores), variance=variance(scores), stdev=stdev(scores))


def development(args, models, decks, pilot_patch):
    first, pairs = 9100000, draw(decks)
    dev = dict(first=first, seeds=len(pairs), profile="advisor", planned=4 * len(pairs))
    scores = {}
    for name, model in models.items():
        folder = getattr(args, name)
        rows = check_duel(folder, model, decks, pairs, first, 1, pilot_patch=pilot_patch)
        wins = Counter()
        for groups in rows.values():
            for result, _, seed in groups:
                wins[seed] += sum(winner == seat for seat, winner in enumerate(result, 1))
        scores[name] = [wins[seed] / 4 for seed in range(first, first + len(pairs))]
        report = (folder / "report.json").read_bytes()
        dev[name] = dict(**statistics(scores[name]), scores=scores[name], report_sha256=sha256(report).hexdigest())
    differences = [b - a for a, b in zip(scores["v1"], scores["v2"], strict=True)]
    dev["v2_minus_v1"] = dict(**statistics(differences), differences=differences)
    return dev


def build_plan(args, inputs, models, pilot_patch):
    from wild_decks import encode
    from wild_profiles import PROFILES
    from wild_regression import reserve, duel_identity

    decks, pairs = inputs["main"]
    dev = development(args, models, decks, pilot_patch)
    sigma = max(dev[k]["stdev"] for k in models)
    required = ceil(((1.96 + .84) * sigma / .03) ** 2)
    rounds = max(1, ceil(required / len(pairs)))
    power = dict(alpha=.05, power=.8, effect=.03, stdev=sigma, required=required)
    # Reserve the union, including validation seeds and the earlier Beam EV experiment.
    used = [range(s, s + 1) for model in models.values() for s in model["training"]["seeds"]]
    used.extend([range(42, 43), range(7800000, 7800200), range(8194480, 8195123),
                 range(8300087, 8300095)])
    reserve(dev["first"], dev["seeds"], used)
    phases = {}
    for name, first, count in (("main", 9200000, rounds), ("beam_ev", 9300000, 1),
                               ("holdout", 9400000, 1), ("direct", 9500000, rounds)):
        pool = "holdout" if name == "holdout" else "main"
        deck_map, rotation = inputs[pool]
        seeds = len(rotation) * count
        reserve(first, seeds, used)
        phases[name] = dict(first=first, rounds=count, seeds=seeds, planned=4 * seeds,
                            candidates=["v2"] if name == "direct" else list(models),
                            baseline="v1" if name == "direct" else "init",
                            profile="beam_ev" if name == "beam_ev" else "advisor", pool=pool,
                            decks_sha256=sha256(encode(deck_map)).hexdigest(),
                            pairs_sha256=sha256(encode(rotation)).hexdigest(),
                            schedule_sha256=sha256(schedule(first, rotation, count)).hexdigest())
    rechecks = {}
    for name, first in (("v1", 9600000), ("v2", 9700000)):
        capacity = 4 * (len(pairs) + len(inputs["holdout"][1]))
        reserve(first, capacity, used)
        rechecks[name] = dict(first=first, rounds=4, reserved_seeds=capacity,
                              profile="advisor", baseline="init")
    identity = dict(duel_identity(models["v1"]), patch_sha256=pilot_patch)
    engine = {k: identity[k] for k in ("hearthpilot", "patch_sha256", "engine", "match_mode", "card_build")}
    files = [FIRST, SECOND, BALANCED / "training-games.csv", BALANCED / "holdout/manifest.json",
             BALANCED / "holdout/sources.json", BALANCED / "holdout/decks.json", DECKS]
    # The signed-off plan identifies inputs by their original names, independent of storage.
    checksums = {f"docs/{path.relative_to(ROOT / 'fixtures').as_posix()}": sha256(path.read_bytes()).hexdigest()
                 for path in files}
    verified = read(args.verified / "manifest.json")
    if {m["version"]: m["candidate_sha256"] for m in models.values()} != verified["models"]:
        raise ValueError("Training manifests differ from verified models")
    weights = {name: dict(version=m["version"], sha256=m["candidate_sha256"]) for name, m in models.items()}
    weights["init"] = dict(version=identity["baseline"], sha256=identity["baseline_sha256"])
    return dict(engine=engine, models=weights, vocab_sha256=identity["candidate_vocab_sha256"],
                device="cuda", precision="bf16", fast_sampling=True, profiles=PROFILES, inputs=checksums,
                verified_sha256=sha256((args.verified / "manifest.json").read_bytes()).hexdigest(),
                development=dev, power=power, phases=phases, rechecks=rechecks)


@dataclass(frozen=True)
class SealedEvaluation:
    plan: dict
    inputs: dict
    models: dict

    def check_phase(self, version, phase, folder):
        spec = self.plan["phases"].get(phase)
        if not spec or version not in spec["candidates"]:
            raise ValueError(f"Unexpected {phase} duel for {version}")
        decks, pairs = self.inputs[spec["pool"]]
        check_duel(folder, self.models[version], decks, pairs, spec["first"], spec["rounds"],
                   spec["profile"], self.models.get(spec["baseline"]))


def check_result(args, seal, archives):
    from wild_regression import analyze

    version, phase, path = args.check
    plan, models = seal.plan, seal.models
    folder = Path(path)
    if version not in models:
        raise ValueError("Expected v1 or v2")
    for archive in archives:
        if archive.parent.name != version:
            continue
        if archive.name == phase:
            reject_reuse(folder, archive)
        elif phase == "recheck" and archive.name in ("main", "holdout"):
            reject_reuse(folder.parent / archive.name, archive)
    if phase == "development":
        if sha256((folder / "report.json").read_bytes()).hexdigest() != plan["development"][version]["report_sha256"]:
            raise ValueError("Development result differs from the plan")
        decks = seal.inputs["main"][0]
        check_duel(folder, models[version], decks, draw(decks), plan["development"]["first"], 1,
                   pilot_patch=plan["engine"]["patch_sha256"])
    elif phase == "recheck":
        spec = plan["rechecks"][version]
        # Recompute the #89 triggers from the sealed main and holdout games.
        main, held = folder.parent / "main", folder.parent / "holdout"
        for prior, path in (("main", main), ("holdout", held)):
            seal.check_phase(version, prior, path)
        source = argparse.Namespace(version=models[version]["version"], training=SECOND, verified=args.verified,
                                    main=main, holdout=held, example=None, recheck=None,
                                    recheck_first=spec["first"], rounds=spec["rounds"])
        _, decks, pairs, _ = analyze(source)
        if not pairs:
            raise ValueError("No triggered rechecks")
        check_duel(folder, models[version], decks, pairs, spec["first"], spec["rounds"])
    else:
        seal.check_phase(version, phase, folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--draw", type=Path)
    mode.add_argument("--prepare", type=Path)
    mode.add_argument("--create", type=Path)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--check", nargs=3, metavar=("VERSION", "PHASE", "DIR"))
    parser.add_argument("--amendment", type=Path, default=BALANCED / "amendment.json")
    parser.add_argument("--plan", type=Path, default=BALANCED / "plan.json")
    for version in ("v1", "v2"):
        parser.add_argument("--" + version, type=Path, default=BALANCED / "pilot" / version)
    parser.add_argument("--verified", type=Path, default=BALANCED / "verified")
    parser.add_argument("--pilot", type=Path, default=ROOT / "hearthpilot")
    args = parser.parse_args()
    try:
        if args.draw:
            pairs = draw(read(DECKS))
            args.draw.write_text(json.dumps(pairs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            return
        from wild_decks import encode

        pilot_patch, archives = check_amendments(args.amendment)
        check_engine(args.pilot)
        inputs = pools(args.verified)
        models = {"v1": read(FIRST), "v2": read(SECOND)}
        plan = build_plan(args, inputs, models, pilot_patch)
        data = encode(plan)
        if sha256(data).hexdigest() != PLAN_SHA:
            raise ValueError("Development records or inputs differ from the sealed experiment")
        if args.create:
            with args.create.open("xb") as stream:
                stream.write(data)
        elif args.plan.read_bytes() != data:
            raise ValueError("Plan differs from development, frozen inputs or independent seed ranges")
        if args.check:
            check_result(args, SealedEvaluation(plan, inputs, models), archives)
        if args.prepare:
            prepare(args.prepare, inputs, plan["phases"])
        print(PLAN_SHA)
    except (ValueError, OSError, KeyError, TypeError, IndexError, AttributeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
