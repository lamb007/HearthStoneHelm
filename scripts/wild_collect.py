"""Collect Wild training decks and gate each one on import and mirror self-play."""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "arriver"), str(ROOT / "arriver/src")]

from card_data import BUILD
from hslegend.adapters.hearthpilot.diagnostics import diagnose
from scripts.wild_scan import read_decks

EXP = ROOT / "hearthpilot/exp"
DOTNET = os.getenv("HEARTHPILOT_DOTNET") or "dotnet"
PUBLIC = "https://hearthstone-decks.net/wild-decks/"


def page(url):
    request = Request(url, headers={"User-Agent": "HearthStoneHelm/1 (+https://github.com/lamb007/HearthStoneHelm)"})
    with urlopen(request, timeout=15) as response:
        return response.read().decode("utf-8")


def public_decks(index, errors):
    if urlsplit(index).scheme != "https":
        index = Path(index).resolve().as_uri()
    try:
        titles = re.findall(r'<h3 class="elementor-post__title">\s*<a href="([^"]+)"[^>]*>([^<]+)</a>', page(index))
        if not titles:
            raise ValueError("未找到套牌链接")
    except (OSError, ValueError, HTTPException) as exc:
        errors[index] = str(exc)
        return
    for link, title in dict.fromkeys(titles):
        url = urljoin(index, html.unescape(link))
        try:
            if urlsplit(url)[:2] != urlsplit(index)[:2]:
                raise ValueError("忽略跨站链接")
            match = re.search(r'<input id="Code1"[^>]* value="([^"]*)"', page(url))
            if not match:
                raise ValueError("未找到套牌代码")
            yield html.unescape(title).strip(), html.unescape(match[1]), url
        except (OSError, ValueError, HTTPException) as exc:
            errors[url] = str(exc)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def simulate(name, code, max_steps):
    completed = []
    with tempfile.TemporaryDirectory() as tmp:
        decks = Path(tmp) / "decks.json"
        games = Path(tmp) / "games.jsonl"
        write(decks, {name: code})
        try:
            run = subprocess.run([
                DOTNET, EXP / "bin/Release/net10.0/Experiment.dll", "wild-selfplay",
                f"decks={decks}", "first=42", "seeds=1", f"max_steps={max_steps}", f"out={games}",
            ], capture_output=True, encoding="utf-8", timeout=120)
        except subprocess.TimeoutExpired:
            return completed, "模拟超时"
        try:
            if games.is_file():
                with games.open(encoding="utf-8-sig") as traces:
                    for line in traces:
                        game = json.loads(line)
                        if (game["MatchMode"] != "wild" or game["CardBuild"] != BUILD
                                or game["Seed"] != 42 or game["Turns"] <= 0
                                or game["PrimaryCode"] != code or game["OpponentCode"] != code):
                            return completed, "镜像对战记录与指定的套牌、模式、版本或种子不符"
                        completed.append(dict(seed=game["Seed"], seat=game["Seat"], turns=game["Turns"]))
            if (run.returncode or json.loads(run.stdout) != {"games": 2, "errors": 0}
                    or sorted(game["seat"] for game in completed) != [1, 2]):
                return completed, run.stderr.strip() or "未完成两局镜像对战"
        except (ValueError, TypeError, KeyError) as exc:
            return completed, f"镜像对战记录无效 {exc}"
        return completed, ""


def collect(entries, out, errors, max_steps):
    decks, by_code, sources = {}, {}, {}
    for name, code, source in entries:
        code = code.strip()
        origin = {"name": name, "source": source}
        if code not in by_code:
            label = name
            index = 1
            while label in decks:
                index += 1
                label = f"{name} ({index})"
            by_code[code] = label
            decks[label] = code
            sources[label] = []
        origins = sources[by_code[code]]
        if origin not in origins:
            origins.append(origin)

    report = diagnose(decks)
    rows = report["decks"]
    if any(row["ok"] for row in rows.values()):
        subprocess.run([DOTNET, "build", EXP, "-c", "Release", "--nologo", "-v:q"],
                       check=True, stdout=sys.stderr)
    accepted, rejected = {}, {}
    for name, row in rows.items():
        row["sources"] = sources[name]
        if row["ok"]:
            row["mirror"], error = simulate(name, row["code"], max_steps)
            if error:
                row.update(ok=False, reason="simulation_failed", error=error)
        if row["ok"]:
            accepted[name] = row["code"]
        else:
            rejected[name] = row["reason"]

    report.update(source_errors=errors, accepted=list(accepted), rejected=rejected)
    out.mkdir(parents=True, exist_ok=True)
    write(out / "report.json", report)
    write(out / "train.json", accepted)
    print(f"通过 {len(accepted)}，拒绝 {len(rejected)}，缺牌 {len(report['missing'])}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", action="append", nargs=2, metavar=("NAME", "CODE"), default=[])
    parser.add_argument("--batch", action="append", type=Path, default=[])
    parser.add_argument("--public", nargs="?", action="append", const=PUBLIC, default=[], metavar="INDEX")
    parser.add_argument("--only", action="append", default=[], metavar="NAME")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-steps", type=int, default=4000)
    args = parser.parse_args()
    if not 1 <= args.max_steps <= 4000:
        parser.error("--max-steps 须在 1 到 4000 之间")
    if any(not name.strip() for name, _ in args.deck):
        parser.error("请指定套牌名称")
    entries = [(name.strip(), code, "manual") for name, code in args.deck]
    errors = {}
    for path in args.batch:
        try:
            batch = json.loads(path.read_bytes()) if path.suffix.lower() == ".json" else read_decks(path)
            if not isinstance(batch, dict) or not batch or not all(
                    name.strip() and isinstance(code, str) for name, code in batch.items()):
                raise ValueError("请提供套牌名到代码的映射")
            entries.extend((name.strip(), code, str(path)) for name, code in batch.items())
        except (OSError, ValueError) as exc:
            errors[str(path)] = str(exc)
    for index in args.public:
        entries.extend(public_decks(index, errors))
    if args.only:
        entries = [entry for entry in entries if entry[0] in args.only]
        for name in set(args.only) - {entry[0] for entry in entries}:
            errors[f"--only {name}"] = "找不到该套牌"
    for source, error in errors.items():
        print(f"{source}: {error}", file=sys.stderr)
    if not entries and not errors:
        parser.error("请提供套牌来源")
    collect(entries, args.out, errors, args.max_steps)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
