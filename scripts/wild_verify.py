"""Rescan the 25 original Wild samples and verify manual import and mirror games."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import wild_collect, wild_scan
from hslegend.adapters.hearthpilot.diagnostics import scan_session
from web_runtime import wild_decks

TARGETS = (
    "暗牧", "克苏恩牧", "脏牧", "宇宙脏牧", "奥丁战", "海盗战", "百甲战", "宇宙战",
    "恩佐斯贼", "奇迹贼", "幻术贼", "猪术", "40宇宙术", "弃牌术", "复制机械骑", "圣契骑",
    "铺场瞎", "宇宙瞎", "奇迹德", "龙德", "40冠军德", "40宇宙德", "宇宙吼萨", "无限火球",
)


# Sorted name/code pairs from docs/kykz_info.md at 0ae7319.
SAMPLE_SHA256 = "5ca35aa0c0cb61d4ce14dd3fd5d4b679bc54fd759e71b56094e8859ad0371bec"


def acceptance_errors(data, samples):
    """Audit batch imports independently of any mirror or library failures."""
    rows = data["decks"]
    changed = rows.keys() ^ {*TARGETS, wild_scan.CONTROL}
    errors = [f"原始样本名单不符 {sorted(changed)}"] if changed else []
    for name, row in rows.items():
        if name in TARGETS and (not row["ok"] or row["missing"]):
            reason = row.get("reason") or "未通过导入或仍有缺口"
            gaps = "、".join(str(card["dbf_id"]) for card in row["missing"])
            errors.append(f"{name} {reason} {row.get('error', '')} {gaps}".rstrip())
    canonical = json.dumps(samples, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(canonical).hexdigest() != SAMPLE_SHA256:
        errors.append("套牌名称与原码的对应关系不符（基线 0ae7319）")
    if (data["build"], data["engine"]) != ("260747", "black-empire"):
        errors.append("需要构建 260747 和 black-empire 环境")
    if wild_scan.CONTROL not in rows:
        return errors
    control = rows[wild_scan.CONTROL]
    missing = control["reason"] == "missing_cards" and control["missing"]
    band = (control["reason"] == "invalid_deck" and not control["missing"]
            and control["error"] == "ETC_080 requires 3 sideboard cards.")
    if control["ok"] or not (missing or band):
        errors.append("霍格宇宙战应因缺卡或乐队经理备牌不足被拒绝")
    known = {55414, 56504, 91511, 98565, 106390, 108967}
    extra = {card["dbf_id"] for card in control["missing"]} - known
    if extra:
        errors.append(f"霍格宇宙战新增缺口 {sorted(extra)}")
    return errors


def diagnostics(row):
    # Usage counts and ranking depend on other samples in a batch.
    missing = {card["dbf_id"]: {k: v for k, v in card.items() if k not in ("count", "decks")}
               for card in row["missing"]}
    return dict(row, missing=missing)


def check_library(name, code, row, path, round_trip):
    saved = []
    exported = f"### {name}\r\n# 模式：狂野模式\r\n#\r\n{code}\r\n#\r\n# 将这副套牌复制到剪贴板。"
    for label, text in [("原码", code), ("导出文本", exported), ("复制再导入", None)]:
        if text is None:
            text = wild_decks.selected_deck(path)["code"]
        body = dict(action="save", name=name + label, code=text)
        manual = wild_decks.validate(body)
        if diagnostics(manual) != diagnostics(row):
            raise ValueError(f"{label}手动导入与批量诊断不一致")
        if not manual["ok"] or not round_trip:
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
    parser.add_argument("--strict", action="store_true", help="要求固定的 24 套全部通过导入且零缺口")
    args = parser.parse_args()
    if args.strict and args.names:
        parser.error("--strict 必须复验全部样本，不能指定套牌")
    samples = wild_scan.read_decks(wild_scan.SAMPLES)
    if len(samples) != 25 or wild_scan.CONTROL not in samples:
        parser.error("预期包含霍格宇宙战的 25 套原始样本")
    required = {"海盗战", *args.names}
    if required - samples.keys():
        parser.error(f"样本中无此套牌 {required - samples.keys()}")
    with scan_session():
        return verify(args, samples, required)


def verify(args, samples, required):
    cards = wild_scan.catalog()
    pool = {i for i, card in cards.items() if wild_scan.wild(card)}
    data = wild_scan.report(args.out, cards, pool, *wild_scan.scan(pool, samples), set())
    print(*wild_scan.coverage_lines(data["decks"], pool), sep="\n", flush=True)
    subprocess.run([wild_collect.DOTNET, "build", wild_collect.EXP, "-c", "Release", "--nologo", "-v:q"],
                   check=True, stdout=sys.stderr)
    checks = {}
    errors = acceptance_errors(data, samples) if args.strict else []
    for error in errors:
        print(error, file=sys.stderr)
    failed = bool(errors)
    for name, row in data["decks"].items():
        round_trip = not args.names or name in required
        check = checks[name] = dict(imported=row["ok"], library=[], mirror=[], errors=[])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                check["library"] = check_library(name, samples[name], row, Path(tmp) / "library.json", round_trip)
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            check["errors"].append(str(exc))
        if row["ok"] and round_trip:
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
