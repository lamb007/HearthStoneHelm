# 狂野桌面评测的开发试跑与封存计划

[机器可读计划](plan.json)用于复核终测前固定的模型、配置、排程和样本量。开发局只估计组间波动，不参与终测、推荐或换版。训练期间没有使用留出套牌，也没有拿它们做开发对战。

> [首次终测中断](evaluation/interrupted/README.md)、[整轮作废](evaluation/void-1/README.md)和[因选择冲突终止](evaluation/void-2/README.md)的记录均已隔离。[第一次](amendment.json)、[第二次](amendment-2.json)和[第三次](amendment-3.json)修订仅变更正式计分的引擎补丁摘要。下列命令按开发时的补丁核对原计划，依次验证每份修订及作废证据，再用最新修订核对正式对战。

> [实际执行结果](evaluation/README.md)按计分前公布的[范围修订](decision.md#本轮评测范围)只运行了两版桌面主评测。下文保留最初预定的各阶段及种子范围。

## 输入

- 沿用 [24 套原码](../wild-exit/evaluation/decks.json)和顺序，卡牌构建 260747、black-empire 狂野规则，HearthPilot f417243 加 [wild.patch](../../patches/wild.patch)。[首批](../wild-exit/training.json)和[本批](training.json)分别对冻结的 wild-init-v1，模型版本、权重和词表 SHA-256 见计划。
- 对照三个实际权重文件，核对两版候选内的狂野训练记录，按分片复原更新、验证中双方用过的构筑，并重新做[留出筛选](holdout/README.md)。[复验清单](verified/manifest.json)保留原封存摘要，12 套均通过。对手固定为原 24 套。
- 每个种子四局，按对阵表的顺序循环。候选先持第一套打两个座次，再持第二套打两个座次。对照方总持另一套。各套名称标明流派，按原名逐项汇总。双方分别使用槽位 0 和 1，同一对战双方的预算相同。两种配置各自的参数见计划的 `profiles` 和[评测说明](../wild-evaluation.md)。

## 开发试跑

以 91 为抽签种子，打乱 24 套后按循环赛轮转法取前六轮。每套遇到 6 个不同对手。两版共用 9,100,000 至 9,100,071 的 72 个种子，分别打 288 局。每组以候选胜局数除以四计分，平局计入分母。计划的 `development` 按种子升序给出两版得分、同组本批减首批的差值，以及均值、样本方差和样本标准差。每一组都要完整，缺局、重复、超时、持牌错配和异常结果均阻止封存。

| 对冻结基准 | 胜 / 负 / 平 | 模拟对战胜率 | 按组 95% 区间 | 组方差 | 组标准差 | 对战秒数 |
|---|---|---:|---:|---:|---:|---:|
| [首批](pilot/v1/report.json) | 142 / 146 / 0 | 49.31% | 45.56%–53.06% | 0.026360 | 0.162356 | 671.33 |
| [本批](pilot/v2/report.json) | 153 / 135 / 0 | 53.13% | 48.69%–57.56% | 0.036862 | 0.191994 | 680.26 |

[首批逐局记录](pilot/v1/games.jsonl)与[本批逐局记录](pilot/v2/games.jsonl)各有 72 个完整组，异常均为 0。两版同组胜率差平均为 +3.82 个百分点，样本方差 0.045176，标准差 0.212545。这是两版分别对冻结基准的差值，并没有让两版直接交手。两版的开发区间都覆盖 50%。在同一张 NVIDIA GeForce RTX 3080 Ti 上顺序运行，CUDA BF16、并发参数 `--workers 96`，包含启动和校验共 1,402 秒，约 0.39 单卡小时。候选模型每次决策平均耗时分别为 1,912.16 和 1,974.15 毫秒，并发负载与桌面单次提示不同。

## 预定对战

双侧显著性水平 5%，功效 80%，欲检出 3 个百分点的优势。取两版组得分样本标准差中较大的一个为 s，用 `((1.96 + 0.84) × s / 0.03)²` 估算组数，先向上取整，再取能覆盖该组数的整轮。该估算检验是否超过 50%，不保证观察胜率达到 53%。开发样本有限，实际功效取决于终测波动。固定样本量后不根据中途胜率加局。

取本批的 s = 0.1919942597440035，估算为 321.1072 组，向上取 322 组。每轮 276 组，采用 **两轮 552 组，每版 2,208 局**。每版各持每套牌打 92 局。完整计划 SHA-256 为 `983ed55638793b52aefe9a55b572a6ecd97104a63711f913c9d1408579c89d02`，复算工具也固定此值。

| 用途 | 首个种子 | 对战范围 |
|---|---:|---|
| 桌面主评测 | 9,200,000 | 两版分别对冻结基准，共用两轮 552 组排程 |
| Beam EV 复测 | 9,300,000 | 两版分别对冻结基准，固定一整轮 276 组，独立报告 |
| 留出评测 | 9,400,000 | 两版分别对冻结基准，12 × 24 共 288 组。仅计候选执掌留出构筑的 576 局 |
| 有条件的直接对战 | 9,500,000 | 仅当两版均达标，本批对首批，轮数同主评测 |
| 首批退步复验 | 9,600,000 | 预留 2,256 组，按触发项使用前缀 |
| 本批退步复验 | 9,700,000 | 同上，独立预留 |

除 Beam EV 外都使用桌面默认 `advisor`。训练与验证、历史评测、开发和上述各阶段隔离。对阵表顺序和每局归属由封存计划重建。主评测、复测和直接对战均按原顺序取全部无序组合。留出按留出名称顺序依次遍历固定对手池。比较两版时共用同一阶段的排程。

按[退步复验规则](regression.md)，逐套和留出整体相对冻结基准下降至少 5 个百分点时触发。按原顺序筛出涉及触发套牌的无序组合，各组合只取一次。留出整体触发时再附上全部留出对阵。筛选后固定四轮，每套触发的训练构筑有 92 个复验种子，留出整体触发时有 1,152 个复验种子。逐套样本量是单轮的四倍，但多项校正后仍可能无法排除 5 个百分点的下降。证据不足时暂缓推荐，复验不追加轮次。两版均通过时才按[推荐规则](decision.md)直接对战。

## 离线核对

按[子模块说明](../upstreams.md)准备上游和补丁，使用项目 Python 环境。无需 GPU 或模型文件。复核先检查补丁实际应用结果，再从两版开发原始结果重算统计量、计划和摘要。检查复验时，[退步分析工具](regression.md)还会调用 .NET 复原训练排程。

```sh
python scripts/wild_seal.py --verify
python scripts/wild_seal.py --prepare runs/inputs
python scripts/wild_seal.py --create runs/rebuilt.json
cmp runs/rebuilt.json docs/wild-balanced/plan.json
```

`--prepare` 仅在新目录生成各阶段的 `decks.json`、`pairs.json`、`archetypes.json` 和 `schedule.jsonl`。用计划中 `phases` 的 `first`、`seeds`、`profile` 及这三份 JSON 作为原生对战输入。复验采用退步分析工具从 `rechecks` 预留区和实际触发项生成的排程。用下列命令比对原始对战目录，版本可选 `v1`、`v2`，阶段可选 `development`、`main`、`beam_ev`、`holdout`、`recheck` 和 `direct`。复验目录旁要有同一版本的 `main` 和 `holdout`。直接对战的触发资格另由推荐工具按完整证据判定。

```sh
python scripts/wild_seal.py --check v1 development docs/wild-balanced/pilot/v1
```

## 复现准备

以下步骤需要原始权重，输出目录需新建。第二版仅把候选和输出目录换成对应版本。存在并发、随机性和限时搜索，重跑对战的结果和耗时可能不同，离线核对以保留的原始记录为准。

```sh
B=docs/wild-balanced
python scripts/wild_holdout.py --sources "$B/holdout/sources.json" --sealed "$B/holdout" \
  --baseline "$BASELINE" --v1 "$V1" --v2 "$V2" --training "$B/training.json" --out runs/verified
python scripts/wild_seal.py --verify --verified runs/verified
python scripts/wild_seal.py --draw runs/pairs.json
python scripts/wild_duel.py --candidate "$V1" --baseline "$BASELINE" --cross --profile advisor \
  --device cuda --workers 96 --timeout 14400 --decks docs/wild-exit/evaluation/decks.json \
  --pairs runs/pairs.json --first 9100000 --seeds 72 --out runs/pilot/v1
```
