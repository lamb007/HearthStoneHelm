"""Prepare the original 24 Wild decks for native rollout and paired duels."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import wild_scan, wild_verify
from hslegend.adapters.hearthpilot.diagnostics import scan, scan_session, summarize


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def prepare(samples, out):
    pilot = wild_scan.ROOT / "hearthpilot"
    revision = subprocess.check_output(["git", "-C", pilot, "rev-parse", "HEAD"], text=True).strip()
    if revision != "f41724321d590a845d2ec5fd2947a273582f3d6f":
        raise ValueError(f"需要 HearthPilot f417243，当前为 {revision}")

    support, rows, engine = scan([], samples)
    report = summarize(wild_scan.catalog(), support, rows, engine)
    errors = wild_verify.acceptance_errors(report, samples)
    if errors:
        raise ValueError("\n".join(errors))

    control = wild_scan.CONTROL
    decks = {name: code for name, code in samples.items() if name != control}
    for index, (actual, expected) in enumerate(zip(decks, wild_verify.TARGETS, strict=True), start=1):
        if actual != expected:
            raise ValueError(f"套牌顺序不符，第 {index} 套应为{expected}，实际为{actual}")
    if len({rows[name]["Identity"] for name in decks}) != 24:
        raise ValueError("目标构筑重复")
    contents = {}
    for name, code in decks.items():
        row = rows[name]
        cards = row["Contents"]
        if row["Code"] != code or cards["match_mode"] != "wild":
            raise ValueError(f"{name} 未保留原码或狂野对局模式")
        contents[name] = {"class": cards["hero_class"], "format": row["Format"],
                          "hero_dbf_id": row["Hero"], "main": cards["main"], "side": cards["side"]}
    if len({row["class"] for row in contents.values()}) != 9:
        raise ValueError("目标职业数不符")

    excluded = report["decks"][control]
    side = rows[control]["Contents"]["side"]
    excluded["band_manager_cards"] = sum(c["qty"] for c in side if c["owner"] == 90749)
    payload = encode(decks)
    manifest = dict(build=report["build"], engine=engine, match_mode="wild", hearthpilot=revision,
                    patch_sha256=hashlib.sha256((wild_scan.ROOT / "patches/wild.patch").read_bytes()).hexdigest(),
                    decks_sha256=hashlib.sha256(payload).hexdigest(), decks=contents,
                    excluded={control: excluded})

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        path = Path(tmp) / "decks.json"
        path.write_bytes(payload)
        reread = json.loads(path.read_bytes())
        _, imported, meta = scan([], reread)
        if (meta != engine or list(reread.items()) != list(decks.items())
                or any(imported[name] != rows[name] for name in decks)):
            raise ValueError("重读时原码、顺序或导入结果发生变化")
        summary = path.with_name("manifest.json")
        summary.write_bytes(encode(manifest))
        summary.replace(out / summary.name)
        path.replace(out / path.name)
    print(f"{out / 'decks.json'}  {manifest['decks_sha256']}")
    print(f"24 套，9 个职业。排除{control}，{excluded['error']}，乐队经理备牌 {excluded['band_manager_cards']}/3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--samples", type=Path, default=wild_scan.SAMPLES)
    args = parser.parse_args()
    try:
        samples = wild_scan.read_decks(args.samples)
        with scan_session():
            prepare(samples, args.out)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
