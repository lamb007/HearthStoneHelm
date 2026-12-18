"""Rescan the 25 original Wild samples and verify manual import and mirror games."""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import wild_collect, wild_scan
from web_runtime import wild_decks


def diagnostics(row):
    # Usage counts and ranking depend on other samples in a batch.
    missing = {card["dbf_id"]: {k: v for k, v in card.items() if k not in ("count", "decks")}
               for card in row["missing"]}
    return dict(row, missing=missing)


def check_library(name, code, row, path):
    saved = []
    exported = f"### {name}\r\n# 模式：狂野模式\r\n#\r\n{code}\r\n#\r\n# 将这副套牌复制到剪贴板。"
    for label, text in [("原码", code), ("导出文本", exported), ("复制再导入", None)]:
        if text is None:
            text = wild_decks.selected_deck(path)["code"]
        body = dict(action="save", name=name + label, code=text)
        manual = wild_decks.validate(body)
        if diagnostics(manual) != diagnostics(row):
            raise ValueError(f"{label}手动导入与批量诊断不一致")
        if not manual["ok"]:
            break
        deck = wild_decks.update(path, body, manual)["decks"][-1]
        wild_decks.update(path, dict(action="select", id=deck["id"]), None)
        selected = wild_decks.selected_deck(path)
        # Exact code equality covers every quantity, portrait, module and owner pair.
        if not selected or (selected["name"], selected["format"], selected["code"]) != (
                body["name"], row["format"], code):
            raise ValueError(f"{label}选定后套牌发生变化")
        saved.append(label)
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="指定必须通过的套牌，始终回归海盗战。省略时复验全部样本")
    parser.add_argument("--out", type=Path, default=wild_scan.ROOT / "hearthpilot/data/wild/report")
    args = parser.parse_args()
    samples = wild_scan.read_decks(wild_scan.SAMPLES)
    if len(samples) != 25 or wild_scan.CONTROL not in samples:
        parser.error("预期包含霍格宇宙战的 25 套原始样本")
    required = {"海盗战", *args.names}
    if required - samples.keys():
        parser.error(f"样本中无此套牌 {required - samples.keys()}")
    cards = wild_scan.catalog()
    pool = {i for i, card in cards.items() if wild_scan.wild(card)}
    data = wild_scan.report(args.out, cards, pool, *wild_scan.scan(pool, samples), set())
    print(*wild_scan.coverage_lines(data["decks"], pool), sep="\n", flush=True)
    subprocess.run([wild_collect.DOTNET, "build", wild_collect.EXP, "-c", "Release", "--nologo", "-v:q"],
                   check=True, stdout=sys.stderr)
    checks = {}
    failed = False
    for name, row in data["decks"].items():
        if args.names and name not in required:
            continue
        check = checks[name] = dict(imported=row["ok"], library=[], mirror=[], errors=[])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                check["library"] = check_library(name, samples[name], row, Path(tmp) / "library.json")
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            check["errors"].append(str(exc))
        if row["ok"]:
            games, error = wild_collect.simulate(name, samples[name], 4000)
            check["mirror"] = games
            if error:
                check["errors"].append(error)
        elif name in required:
            check["errors"].append(row["error"])
        if check["errors"]:
            failed = True
        print(name, row["error"] or "通过", check, flush=True)
        wild_collect.write(args.out / "verification.json", checks)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
