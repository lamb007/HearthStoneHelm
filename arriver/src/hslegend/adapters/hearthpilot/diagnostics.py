"""Batch validation through the same importer used for real HearthPilot games."""
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from card_data import BUILD, DEFAULT_CARDS, catalog

PROJECT = Path(__file__).resolve().parents[5] / "tools/WildScan"
STATUS = {True: "已实现", False: "效果未实现", None: "引擎未收录"}
_scanner = ContextVar("wild_scan_dotnet", default=None)


def _build():
    dotnet = os.getenv("HEARTHPILOT_DOTNET") or "dotnet"
    # Windows packages refresh this build at startup. A source checkout
    # still needs to compile edits to the engine and importer.
    if (sys.platform == "win32" and (PROJECT.parents[1] / ".seed-meta.json").is_file()
            and (PROJECT / "bin/Release/net10.0/Experiment.dll").is_file()):
        return dotnet
    subprocess.run([dotnet, "build", PROJECT, "-c", "Release", "--nologo", "-v:q"],
                   check=True, stdout=sys.stderr)
    return dotnet


@contextmanager
def scan_session():
    """Build once for a verification run against an unchanged checkout."""
    token = _scanner.set(_build())
    try:
        yield
    finally:
        _scanner.reset(token)


def scan(ids, decks):
    dotnet = _scanner.get() or _build()
    data = json.dumps({"Ids": sorted(ids), "Codes": list(decks.values())}).encode()
    raw = subprocess.check_output([dotnet, PROJECT / "bin/Release/net10.0/Experiment.dll"], input=data)
    result = json.loads(raw)
    return ({int(k): v for k, v in result["cards"].items()},
            dict(zip(decks, result["decks"], strict=True)), result["Id"])


def gap(dbf_id, cards, support, names):
    card = cards.get(dbf_id, {})
    text = re.sub(r"<[^>]+>|\[x\]", "", card.get("text", "")).replace("\n", " ")
    return dict(dbf_id=dbf_id, card_id=card.get("id", ""), name=card.get("name", "未知"),
                text=text, status=STATUS[support[dbf_id]] if card else "资料缺失",
                decks=names, count=len(names), set=card.get("set", ""))


def summarize(cards, support, results, engine, priority=frozenset()):
    used = defaultdict(list)
    decks = {}
    for name, row in results.items():
        ids = set(row["Main"] + row["Side"] + row["Owners"])
        gaps = {i for i in ids if i not in cards or not support[i]}
        for i in gaps:
            used[i].append(name)
        error = (row["Error"] or "").removeprefix("scan: ")
        reason = "invalid_deck" if error else ""
        hero = re.search(r"unsupported hero DBF ID (\d+)", error)
        if error == "套牌代码无效":
            reason = "invalid_code"
        elif hero:
            dbf = int(hero[1])
            reason = "unknown_hero"
            error = f"无法识别英雄 {cards.get(dbf, {}).get('name', '未知')}（{dbf}）"
        elif "cards unavailable in this SoloStone engine" in error or (not error and gaps):
            reason = "missing_cards"
            error = "卡牌资料缺失或未实现"
        decks[name] = dict(ok=not error, reason=reason, error=error, code=row.get("Code", ""),
                           format=row.get("Format"), hero_dbf_id=row.get("Hero"),
                           main=row["Main"], side=row["Side"], owners=row["Owners"], missing=[])

    def rank(i):
        return (not priority.intersection(used[i]), -len(used[i]), i)

    missing = [gap(i, cards, support, used[i]) for i in sorted(used, key=rank)]
    for card in missing:
        for name in card["decks"]:
            decks[name]["missing"].append(card)
    return dict(build=BUILD, engine=engine, decks=decks, missing=missing)


def diagnose(decks: dict[str, str], *, cards_path=DEFAULT_CARDS) -> dict:
    """Validate one or more uniquely named decks, returning JSON-compatible diagnostics."""
    cards = catalog(cards_path)
    return summarize(cards, *scan([], decks))


def validate_training_decks(codes):
    """Reject unusable opponent lists before training or activating a Wild model."""
    report = diagnose({code: code for code in codes})
    for code, result in report["decks"].items():
        if not result["ok"]:
            raise ValueError(f"Invalid deck {code}: {result['error']}")
