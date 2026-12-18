"""Report Wild card coverage and actual HearthPilot import results, without a model."""
import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "arriver"), str(ROOT / "arriver/src")]

from card_data import BUILD, DEFAULT_CARDS, catalog
from hslegend.adapters.hearthpilot.diagnostics import gap, scan, summarize

SAMPLES = ROOT / "docs/kykz_info.md"
CONTROL = "霍格宇宙战"

_bans = ET.parse(ROOT / "hearthpilot/fasterstone/engine/SabberStoneCore/resources/Data/WildBans.xml")
if _bans.getroot().get("build") != BUILD:
    raise ValueError(f"Wild bans do not match card build {BUILD}")
BANNED_DBF = {int(card.attrib["dbfId"]) for card in _bans.findall("Card")}
BANNED = {card.attrib["cardId"] for card in _bans.findall("Card")}


def wild(card):
    return (card.get("collectible") and card["id"] not in BANNED
            and card["set"] not in {"HERO_SKINS", "CORE_HIDDEN", "VANILLA"})


def read_decks(path):
    # Keep malformed samples in the denominator instead of silently skipping them.
    sections = re.split(r"(?m)^###(?!#)", path.read_text(encoding="utf-8-sig"))[1:]
    decks = {}
    for section in sections:
        title, *lines = section.splitlines()
        name = title.strip()
        codes = [s.strip().strip("`") for s in lines if s.strip() and not s.lstrip().startswith("#")]
        if not name or name in decks or len(codes) > 1:
            raise ValueError(f"请为每套牌指定唯一名称和一行代码：{name}")
        decks[name] = codes[0] if codes else ""
    if not decks:
        raise ValueError("未找到 ### 套牌标题")
    return decks


def groups(cards, ids, key):
    buckets = defaultdict(list)
    for i in ids:
        c = cards[i]
        labels = c.get("classes") if key == "cardClass" else None
        for label in labels or [c[key]]:
            buckets[label].append(i)
    return sorted(buckets.items())


def coverage_lines(decks, pool):
    if not decks:
        return ["套牌可用率待提供样本。"]

    lines = ["|样本范围|导入通过|套牌可用率|缺口种数|其中构筑卡池外|",
             "|---|---:|---:|---:|---:|"]

    def add(label, names):
        passed = sum(decks[name]["ok"] for name in names)
        gaps = {gap["dbf_id"] for name in names for gap in decks[name]["missing"]}
        lines.append(f"|{label}|{passed}/{len(names)}|{passed / len(names):.1%}|{len(gaps)}|{len(gaps - pool)}|")

    add("全部样本", decks.keys())
    if len(decks) == 25 and CONTROL in decks and decks.keys() == read_decks(SAMPLES).keys():
        add("目标套牌", decks.keys() - {CONTROL})
        lines.extend(["", f"目标套牌只排除{CONTROL}。损坏代码和非法构筑均计入分母。"])
    return lines


def report(out, cards, pool, support, results, meta, priority):
    out.mkdir(exist_ok=True, parents=True)
    data = summarize(cards, support, results, meta, priority)
    (out / "diagnostics.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# 狂野支持率扫描 · {BUILD}", "",
             f"引擎环境 `{meta}`。以 DBF ID 统计可收藏记录，排除 HERO_SKINS、CORE_HIDDEN、VANILLA 和该版本狂野禁牌。"
             "不同印刷版本分别统计。多职业卡计入各适用职业，总计只算一次。", "",
             "已实现表示引擎标记通过，未验证效果正确性。套牌可用率按实际导入结果统计，每套牌中的同一张牌只计一次。", ""]
    lines.extend(coverage_lines(data["decks"], pool))

    def table(title, rows):
        lines.extend(["", f"## {title}", "", "|分类|总数|已实现|未收录|效果未实现|支持率|",
                      "|---|---:|---:|---:|---:|---:|"])
        for label, ids in rows:
            counts = [sum(support[i] is status for i in ids) for status in (True, None, False)]
            lines.append(f"|{label}|{len(ids)}|{counts[0]}|{counts[1]}|{counts[2]}|{counts[0]/len(ids):.1%}|")

    table("总体与职业", [("总体", pool), *groups(cards, pool, "cardClass")])
    lines.extend(["", "## 套牌校验", "", "缺口列统计不同 DBF ID 的数量。备牌归属卡随主牌检查。", "",
                  "|套牌|主牌缺口|备牌缺口|导入结果|", "|---|---:|---:|---|"])
    details = []
    for name, row in data["decks"].items():
        main = set(row["main"] + row["owners"])
        side = set(row["side"])
        gaps = {card["dbf_id"] for card in row["missing"]}
        error = (row["error"] or "通过").replace("|", "&#124;")
        lines.append(f"|{name.replace('|', '&#124;')}|{len(main & gaps)}|{len(side & gaps)}|{error}|")
        for label, ids in [("主牌", main), ("备牌", side)]:
            names = [f"{cards.get(i, {}).get('name', '未知')}（{i}）" for i in sorted(ids & gaps)]
            if names:
                details.append(f"- **{name} · {label}** " + "、".join(names))

    hits = {card["dbf_id"] for card in data["missing"]}
    missing = data["missing"] + [gap(i, cards, support, []) for i in sorted(pool - hits) if not support[i]]
    lines.extend(["", f"## 样本缺口（共 {len(hits)} 种，列出前 20 种）", "",
                  f"其中资料缺失 {sum(i not in cards for i in hits)} 种，"
                  f"引擎未收录 {sum(i in cards and support[i] is None for i in hits)} 种，"
                  f"效果未实现 {sum(i in cards and support[i] is False for i in hits)} 种。"
                  f"包含 {len(hits - pool)} 种构筑卡池之外的记录（如模块），这些记录不计入总体支持率。", "",
                  "指定套牌优先，其次按受影响套牌数降序，再按 DBF ID 升序。"
                  "完整列表见 [missing.csv](missing.csv)。", "",
                  "|卡牌|Card ID|DBF ID|状态|套牌数|", "|---|---|---:|---|---:|"])
    with (out / "missing.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["卡牌", "Card ID", "DBF ID", "状态", "套牌数", "所属套牌", "扩展包", "效果"])
        for index, card in enumerate(missing):
            fields = [card[key] for key in ("name", "card_id", "dbf_id", "status", "count")]
            writer.writerow([*fields, "、".join(card["decks"]), card["set"], card["text"]])
            if index < 20 and card["count"]:
                lines.append("|" + "|".join(map(str, fields)) + "|")
    table("扩展包", groups(cards, pool, "set"))
    if details:
        lines.extend(["", "## 逐套缺口（括号内为 DBF ID）", "", *details])
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, default=DEFAULT_CARDS)
    parser.add_argument("--refresh-cards", action="store_true", help=f"重新下载并校验 {BUILD} 简体中文资料")
    parser.add_argument("--decks", type=Path, default=SAMPLES)
    parser.add_argument("--cards-only", action="store_true")
    parser.add_argument("--priority", action="append", default=[], help="优先套牌名称，可重复指定")
    parser.add_argument("--out", type=Path, default=ROOT / "hearthpilot/data/wild/report")
    args = parser.parse_args()
    decks = {} if args.cards_only else read_decks(args.decks)
    if set(args.priority) - decks.keys():
        parser.error("优先套牌名称必须出现在输入文件中")
    try:
        cards = catalog(args.cards, refresh=args.refresh_cards)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    pool = {i for i, c in cards.items() if wild(c)}
    report(args.out, cards, pool, *scan(pool, decks), set(args.priority))
    print(args.out / "report.md")


if __name__ == "__main__":
    main()
