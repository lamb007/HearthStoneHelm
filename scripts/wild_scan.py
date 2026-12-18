"""Report Wild card coverage and actual HearthPilot import results, without a model."""
import argparse
import csv
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "tools/WildScan"
BUILD = "260747"
URL = f"https://api.hearthstonejson.com/v1/{BUILD}/zhCN/cards.json"
SHA256 = "71623ae5469a21917bec06dbbc5acdfbaf09f6f52a33bfd1bc790deb06909e9c"
# BANNED_IN_WILD in /v1/260747/CardDefs.xml (not exposed by cards.json).
BANNED = {"JAIL_509", "BOT_558_puzzle"}
STATUS = {True: "已实现", False: "效果未实现", None: "引擎未收录"}


def catalog(path):
    if path.exists():
        data = path.read_bytes()
    else:
        with urlopen(URL, timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"卡牌库校验失败，请核对 {BUILD} 数据源或缓存 {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return {c["dbfId"]: c for c in json.loads(data)}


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


def scan(ids, decks):
    subprocess.run(["dotnet", "build", PROJECT, "-c", "Release", "--nologo", "-v:q"], check=True)
    data = json.dumps({"Ids": sorted(ids), "Codes": list(decks.values())}).encode()
    raw = subprocess.check_output(["dotnet", PROJECT / "bin/Release/net10.0/Experiment.dll"], input=data)
    result = json.loads(raw)
    return ({int(k): v for k, v in result["cards"].items()},
            dict(zip(decks, result["decks"], strict=True)), result["Id"])


def groups(cards, ids, key):
    buckets = defaultdict(list)
    for i in ids:
        c = cards[i]
        labels = c.get("classes") if key == "cardClass" else None
        for label in labels or [c[key]]:
            buckets[label].append(i)
    return sorted(buckets.items())


def report(out, cards, pool, support, results, meta, priority):
    out.mkdir(exist_ok=True, parents=True)
    used = defaultdict(list)
    passed = sum(not row["Error"] for row in results.values())
    lines = [f"# 狂野支持率扫描 · {BUILD}", "",
             f"引擎环境 `{meta}`。以 DBF ID 统计可收藏记录，排除 HERO_SKINS、CORE_HIDDEN、VANILLA 和该版本狂野禁牌。"
             "不同印刷版本分别统计。多职业卡计入各适用职业，总计只算一次。", "",
             "已实现表示引擎标记通过，未验证效果正确性。套牌可用率按实际导入结果统计，每套牌中的同一张牌只计一次。", ""]
    if results:
        lines.append(f"套牌可用率 **{passed}/{len(results)}（{passed/len(results):.1%}）**。")
    else:
        lines.append("套牌可用率待提供样本。")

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
    for name, row in results.items():
        main = set(row["Main"] + row["Owners"])
        side = set(row["Side"])
        for i in main | side:
            used[i].append(name)
        error = row["Error"] or "通过"
        if "cards unavailable in this SoloStone engine" in error:
            error = "卡牌缺失或未实现"
        else:
            error = error.removeprefix("scan: ").replace("|", "&#124;")
            hero = re.search(r"unsupported hero DBF ID (\d+)", error)
            if hero:
                dbf = int(hero[1])
                error = f"无法识别英雄 {cards.get(dbf, {}).get('name', '')}（{dbf}）"
        lines.append(f"|{name.replace('|', '&#124;')}|{sum(not support[i] for i in main)}|"
                     f"{sum(not support[i] for i in side)}|{error}|")
        for label, ids in [("主牌", main), ("备牌", side)]:
            gaps = [f"{cards.get(i, {}).get('name', '未知')}（{i}）"
                    for i in sorted(ids) if not support[i]]
            if gaps:
                details.append(f"- **{name} · {label}** " + "、".join(gaps))

    def rank(i):
        return (not priority.intersection(used.get(i, [])), -len(used.get(i, [])), i)

    missing = sorted((i for i in pool | used.keys() if not support[i] or i not in cards), key=rank)
    hits = [i for i in missing if i in used]
    lines.extend(["", f"## 样本缺口（共 {len(hits)} 种，列出前 20 种）", "",
                  f"其中引擎未收录 {sum(support[i] is None for i in hits)} 种，"
                  f"效果未实现 {sum(support[i] is False for i in hits)} 种。"
                  f"包含 {len(set(hits) - pool)} 种构筑卡池之外的记录（如模块），这些记录不计入总体支持率。", "",
                  "指定套牌优先，其次按受影响套牌数降序，再按 DBF ID 升序。"
                  "完整列表见 [missing.csv](missing.csv)。", "",
                  "|卡牌|Card ID|DBF ID|状态|套牌数|", "|---|---|---:|---|---:|"])
    with (out / "missing.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["卡牌", "Card ID", "DBF ID", "状态", "套牌数", "所属套牌", "扩展包", "效果"])
        for i in missing:
            c = cards.get(i, {})
            status = STATUS[support[i]] if c else "资料缺失"
            names = used.get(i, [])
            fields = [c.get("name", "未知"), c.get("id", ""), i, status, len(names)]
            text = re.sub(r"<[^>]+>|\[x\]", "", c.get("text", "")).replace("\n", " ")
            writer.writerow([*fields, "、".join(names), c.get("set", ""), text])
            if i in hits[:20]:
                lines.append("|" + "|".join(map(str, fields)) + "|")
    table("扩展包", groups(cards, pool, "set"))
    if details:
        lines.extend(["", "## 逐套缺口（括号内为 DBF ID）", "", *details])
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, default=ROOT / f"hearthpilot/data/wild/{BUILD}/cards.json")
    parser.add_argument("--decks", type=Path, default=ROOT / "docs/kykz_info.md")
    parser.add_argument("--cards-only", action="store_true")
    parser.add_argument("--priority", action="append", default=[], help="优先套牌名称，可重复指定")
    parser.add_argument("--out", type=Path, default=ROOT / "hearthpilot/data/wild/report")
    args = parser.parse_args()
    decks = {} if args.cards_only else read_decks(args.decks)
    if set(args.priority) - decks.keys():
        parser.error("优先套牌名称必须出现在输入文件中")
    cards = catalog(args.cards)
    pool = {i for i, c in cards.items() if wild(c)}
    report(args.out, cards, pool, *scan(pool, decks), set(args.priority))
    print(args.out / "report.md")


if __name__ == "__main__":
    main()
