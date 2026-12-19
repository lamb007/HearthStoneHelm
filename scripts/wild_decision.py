"""Compare Wild models and write an offline release decision."""
import argparse
import hashlib
from itertools import combinations
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arriver"))
from card_data import BUILD
from web_runtime.wild_models import decision_bytes
from wild_checkpoint import VOCAB_SHA256


def duel_row(label, match, profile="advisor"):
    low, high = match["ci95"]
    games, wins = match["games"], match["wins"]
    draws = match["draws"]
    if (match.get("profile", profile) != profile or games <= 0 or games % 4
            or any(type(x) is not int or x < 0 for x in (games, wins, draws))
            or wins + draws > games or not 0 <= low <= wins / games <= high <= 1):
        raise ValueError(f"Invalid four-game {profile} result")
    return (f"{label} · {wins}/{games} 胜（{wins/games:.2%}，含 {draws} 平），"
            f"{games // 4} 组四局交叉对战，配对 95% 区间 {low:.2%} 至 {high:.2%}。")


def timing_row(name, match):
    def ms(value):
        return f"{value:.2f} 毫秒" if value is not None else "无决策记录"

    return (f"{name} 主评测 · 并发对战平均决策耗时为候选 {ms(match['avgDecisionMs'])}、"
            f"基准 {ms(match['opponentAvgDecisionMs'])}，不代表桌面提示延迟。异常率 {match['error_rate']:.2%}。")


def comparison(label, stats):
    n = stats["games"]
    wins, other = stats["wins"], stats["baseline_wins"]
    if type(n) is not int or n <= 0 or any(type(x) is not int or not 0 <= x <= n for x in (wins, other)):
        raise ValueError("Invalid paired deck totals")
    return f"{label} · {wins}/{n} 胜（{wins/n:.2%}），基准 {other}/{n} 胜（{other/n:.2%}）。"


CHECK = {"regression": "确认明显退步", "cleared": "已排除明显退步", "inconclusive": "证据不足，待确认"}


def main_grade(main):
    improved = main["complete"] is True and main["ci95"][0] > .5
    return improved, main["wins"] * 100 >= main["games"] * 53


def decide(evidence, formal, desktop):
    grades, rows = {}, []
    if not formal:
        rows.append("预设示例，仅演示判定规则，不能作为换版依据。")
    rows.append("桌面主评测对战 wild-init-v1。区间下限须高于 50%，胜率至少 53% 且通过检查才达标。")
    if desktop:
        rows.append("本轮取消两版 Beam EV 复测。判定采用原始胜局数和未舍入的配对区间。")
    for name, result in evidence["versions"].items():
        main = result["main"]
        main_row = duel_row(f"{name} 主评测", main)
        if formal:
            rows.append(timing_row(name, main))
        improved, meets_rate = main_grade(main)
        outcome = "已证明提升" if improved else "优势尚不确定"
        if desktop and ("beam_ev" in result or main["complete"] is not True):
            raise ValueError(f"{name}: expected a complete desktop main test and no Beam EV")
        if desktop and not (improved and meets_rate):
            if result.keys() & {"holdout", "holdout_decks", "triggers", "rechecks", "status", "complete"}:
                raise ValueError(f"{name}: unexpected review below the main thresholds")
            result.update(status="skipped", complete=False)
            grades[name] = dict(improved=improved, eligible=False)
            if not meets_rate:
                outcome += "，未达到 53% 推荐线"
            rows.append(main_row + outcome + "。")
            rows.append(f"{name} 未执行留出评测和退步复验，无法判断泛化能力，不推荐。")
            continue
        checks = result["rechecks"]
        reviewed = result["complete"] is True and set(result["triggers"]) == checks.keys()
        if desktop and not reviewed:
            raise ValueError(f"{name}: missing required rechecks")
        passed = (reviewed and result["status"] == "passed"
                  and all(c["status"] == "cleared" for c in checks.values()))
        complete = main["complete"] is True and (desktop or result["beam_ev"]["complete"] is True)
        eligible = improved and meets_rate and passed and complete
        if not complete:
            outcome += "，主评测或复测不完整"
        if not meets_rate:
            outcome += "，未达到 53% 推荐线"
        if not passed:
            outcome += "，局部退步检查未通过"
        rows.append(main_row + outcome + "。")
        if not desktop:
            rows.append(duel_row(f"{name} Beam EV 复测", result["beam_ev"], "beam_ev"))
        rows.append(comparison(f"{name} 执掌留出套牌", result["holdout"]))
        if not result["triggers"]:
            rows.append(f"{name} 未触发退步复验。")
        for key in result["triggers"]:
            label = f"{name} 复验 · {'留出整体' if key == 'holdout' else key}"
            if key in checks:
                rows.append(comparison(label, checks[key]) + CHECK[checks[key]["status"]] + "。")
            else:
                rows.append(f"{label} 待确认。")
        grades[name] = dict(improved=improved, eligible=eligible)
    qualified = [k for k, grade in grades.items() if grade["eligible"]]
    direct = evidence.get("direct")
    if len(qualified) == 2:
        first, second = qualified
        if not direct or direct["complete"] is not True:
            action, recommended = "need_direct", None
            rows.append("两版均达标，需完成独立直接对战才能判断是否换版。")
        else:
            replace = direct["ci95"][0] > .5
            action, recommended = "recommend", second if replace else first
            rows.append(duel_row(f"直接对战 · {second} 对 {first}", direct))
            rows.append(f"直接对战区间下限高于 50%，推荐换用 {second}。" if replace
                        else f"未证明新版本有优势，保留 {first}。")
    elif direct is not None:
        raise ValueError("Only two eligible versions can play a direct match")
    elif qualified:
        action, recommended = "recommend", qualified[0]
        rows.append(f"仅 {recommended} 达标，推荐该版，无需直接对战。")
    else:
        action, recommended = "keep", None
        rows.append("两版均未达标，维持现用版本，无需直接对战。")
    rows.append("模拟对战胜率不能直接推算天梯胜率。导入后需手动选择版本。")
    decision = dict(formal=formal, grades=grades, recommended=recommended, action=action, rows=rows,
                    baseline="wild-init-v1", baseline_sha256=evidence.get("baseline_sha256"),
                    vocab_sha256=VOCAB_SHA256, versions=evidence["versions"], direct=direct)
    if desktop:
        decision["scope"] = "desktop"
    return decision


def save(out, decision):
    data = decision_bytes(decision)
    out.mkdir(parents=True)
    (out / "decision.json").write_bytes(data)
    for index, (name, result) in enumerate(decision["versions"].items(), 1):
        if "candidate_sha256" not in result:
            continue
        report = dict(card_build=BUILD, match_mode="wild", cross=True, candidate=name,
                      candidate_sha256=result["candidate_sha256"], candidate_vocab_sha256=VOCAB_SHA256,
                      baseline=decision["baseline"], baseline_sha256=decision["baseline_sha256"],
                      baseline_vocab_sha256=VOCAB_SHA256, decision=decision,
                      decision_sha256=hashlib.sha256(data).hexdigest())
        (out / f"v{index}.json").write_bytes(decision_bytes(report))


def summary(folder):
    from wild_regression import read, sha256

    path = folder / "report.json"
    report = read(path)
    n = report["native"]
    return dict(games=n["valid"], wins=n["wins"], draws=n["draws"], ci95=n["seed_wr_ci95"],
                avgDecisionMs=n["avgDecisionMs"], opponentAvgDecisionMs=n["opponentAvgDecisionMs"],
                error_rate=report["error_rate"],
                complete=report["complete"], profile=report["profile"], report_sha256=sha256(path),
                candidate=report["candidate"], baseline=report["baseline"], first=report["first"],
                seeds=report["seeds"], schedule_sha256=report["schedule_sha256"])


def compact(stats):
    result = {k: stats[k] for k in ("status", "delta_pp", "p_holm", "lower_pp") if k in stats}
    return dict(result, games=stats["candidate"]["games"], wins=stats["candidate"]["wins"],
                baseline_wins=stats["baseline"]["wins"])


def regression_evidence(args, root, model):
    from wild_regression import analyze, read, sha256

    regression = root / "regression/report.json"
    report = read(regression)
    if report["formal"] is not True:
        raise ValueError(f"{root}: expected a formal regression report")
    plan = report["plan"]
    check = root / "recheck"
    inputs = argparse.Namespace(version=model["version"], training=args.training, verified=args.verified,
                                main=root / "main", holdout=root / "holdout", example=None,
                                recheck=check if check.exists() else None, recheck_first=plan["first"],
                                rounds=plan["rounds"])
    rebuilt, *_ = analyze(inputs)
    if rebuilt != report:
        raise ValueError(f"{root}: regression report differs from raw results")
    return plan, dict(
        holdout=compact(report["holdout"]), rechecks={k: compact(v) for k, v in report["rechecks"].items()},
        decks={k: compact(v) for k, v in report["decks"].items()},
        holdout_decks={k: compact(v) for k, v in report["holdout_decks"].items()},
        triggers=report["triggers"], status=report["status"], complete=report["complete"],
        regression_sha256=sha256(regression), holdout_sha256=report["holdout_sha256"],
        recheck_sha256=report["recheck_sha256"], verified_sha256=report["verified_sha256"])


def desktop_evidence(args):
    from wild_regression import FIRST, INITIAL_SHA, read, sha256, verify
    from wild_seal import BALANCED, SECOND

    if sha256(args.training) != sha256(SECOND):
        raise ValueError(f"{args.training}: expected the sealed training.json")

    def check(version, phase, folder):
        # Verify the original plan, engine amendments and raw games, including rejected runs.
        subprocess.run([sys.executable, Path(__file__).with_name("wild_seal.py"),
                        "--verified", args.verified, "--check", version, phase, folder],
                       check=True, stdout=subprocess.DEVNULL)

    versions = {}
    for version, root, training in (("v1", args.v1, FIRST), ("v2", args.v2, args.training)):
        if (root / "beam_ev").exists():
            raise ValueError(f"{root}: unexpected beam_ev in desktop inputs")
        check(version, "main", root / "main")
        model = read(training)
        main = summary(root / "main")
        result = dict(candidate_sha256=model["candidate_sha256"], training_sha256=sha256(training), main=main)
        versions[model["version"]] = result
        improved, meets_rate = main_grade(main)
        if not (improved and meets_rate):
            if any((root / phase).exists() for phase in ("holdout", "regression", "recheck")):
                raise ValueError(f"{root}: unexpected review below the main thresholds")
            decks = read(root / "main/report.json")["decks"]
            result["decks"] = {k: compact(v) for k, v in decks.items()}
            continue
        check(version, "holdout", root / "holdout")
        if (root / "recheck").exists():
            check(version, "recheck", root / "recheck")
        plan, review = regression_evidence(args, root, model)
        reserved = read(BALANCED / "plan.json")["rechecks"][version]
        if any(plan[k] != reserved[k] for k in ("first", "rounds")):
            raise ValueError(f"{root}: wrong recheck plan")
        result.update(review)
    if not any("holdout" in result for result in versions.values()):
        # Otherwise regression_evidence already reconstructs both training histories.
        verify(argparse.Namespace(main=args.v1 / "main", training=args.training, verified=args.verified,
                                  version=read(FIRST)["version"]))
    direct = None
    if args.direct:
        check("v2", "direct", args.direct)
        direct = summary(args.direct)
    return dict(versions=versions, direct=direct, baseline_sha256=INITIAL_SHA)


def formal_evidence(args):
    # Load the training and replay dependencies only for formal offline reconstruction.
    from wild_regression import (FIRST, INITIAL_SHA, compare, duel_identity,
                                 read, reserve, sha256)

    first, second = read(FIRST), read(args.training)
    versions, schedules = {}, {}
    used = [range(s, s + 1) for model in (first, second) for s in model["training"]["seeds"]]
    for root, model in ((args.v1, first), (args.v2, second)):
        plan, review = regression_evidence(args, root, model)
        decks = read(root / "main/decks.json")
        pairs = list(combinations(decks, 2))
        capacity = len(pairs) + len(decks) * len(review["holdout_decks"])
        reserve(plan["first"], capacity * plan["rounds"], used)
        beam = root / "beam_ev"
        compare(beam, decks, pairs, dict(duel_identity(model), profile="beam_ev"), [])
        for folder in (root / "main", root / "holdout", beam):
            duel = read(folder / "report.json")
            if folder.name not in schedules:
                reserve(duel["first"], duel["seeds"], used)
                schedules[folder.name] = duel["schedule_sha256"]
            elif duel["schedule_sha256"] != schedules[folder.name]:
                raise ValueError(f"{folder}: both versions must play the same schedule")
        versions[model["version"]] = dict(
            candidate_sha256=model["candidate_sha256"], main=summary(root / "main"), beam_ev=summary(beam),
            **review, training_sha256=sha256(FIRST if root == args.v1 else args.training))
    direct = None
    if args.direct:
        identity = dict(duel_identity(second), baseline=first["version"], baseline_sha256=first["candidate_sha256"],
                        baseline_training_seeds=first["training"]["seeds"])
        compare(args.direct, decks, pairs, identity, used)
        direct = summary(args.direct)
    return dict(versions=versions, direct=direct, baseline_sha256=INITIAL_SHA)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("example", "v1", "v2", "training", "verified", "direct"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scope", choices=("full", "desktop"), default="full",
                        help="Use desktop for the revised #82 evaluation with conditional holdout")
    args = parser.parse_args()
    try:
        if args.example:
            if any((args.v1, args.v2, args.training, args.verified, args.direct)):
                parser.error("Do not mix --example and formal inputs")
            evidence = json.loads(args.example.read_bytes())
        else:
            if not all((args.v1, args.v2, args.training, args.verified)):
                parser.error("Supply --v1 --v2 --training --verified or --example")
            evidence = desktop_evidence(args) if args.scope == "desktop" else formal_evidence(args)
        if len(evidence["versions"]) != 2:
            raise ValueError("Expected two distinct versions")
        decision = decide(evidence, formal=not args.example, desktop=args.scope == "desktop")
        save(args.out, decision)
        print("\n".join(decision["rows"]))
    except (ValueError, KeyError, AttributeError, IndexError, TypeError, ArithmeticError,
            OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
