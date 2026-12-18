# 狂野逐套比较、留出评测与退步复验

每版候选分别对战训练前的冻结基准。只读入[四局交叉对战](../wild-evaluation.md)的桌面默认配置，Beam EV 成绩另列。此检查只衡量指定模拟器、构筑和对手池下的局部下降，不能单独证明训练收益或推断天梯表现。

## 小样本自检

从仓库根目录执行 `python -m pytest -q tests/test_wild_regression.py`。测试通过命令行写入可手算的四局记录，全部使用非封存样例。也可把以下正式命令中的 `--verified … --training …` 换成 `--example example.json`。文件为样例留出牌的名称到原码映射，主评测可缩到两套。样例可用 `wild_duel.py --cross --analyze-only` 的目录，允许无权重摘要的手工计分。输出总是 `formal=false`，不能用于推荐。

按 `(Ownership, Seat)` 的 `(0,1)、(0,2)、(1,1)、(1,2)` 顺序，设 A 对 B 的胜方座次为 `1,2,0,1`，其中 0 是平局。候选用 A 两局全胜，基准用 A 先手胜、后手平，差值 +50 个百分点。双方用 B 都未获胜，差值 0。若归在同一流派，合计差值 +25 个百分点。

## 正式输入和预留种子

先用[留出集的最终核验命令](holdout/README.md)核实三份权重和两份训练清单。`VERIFIED` 指向该命令生成的新目录，`TRAINING` 指向本批 ExIt 训练清单。工具按初封清单 SHA-256 校验留出构筑、规范身份、对手池和排除记录，并用原生排程复算两版训练及验证的双方出场。离线复核需要项目 Python 环境与已应用补丁的 .NET 引擎，无需 GPU 或权重。

- `MAIN` 是本版 `wild_duel.py --cross --profile advisor` 终测完整目录，使用原顺序 24 套和默认对阵，每轮 276 组。
- `HOLD` 是独立留出评测的同类目录。牌表依次放 24 套训练原码和最终核验的留出原码，`--pairs` 按留出牌外循环、训练对手内循环排列，每轮 12 × 24 = 288 组。每方每轮执掌留出牌 576 局。
- 预先封存 `FIRST` 和正整数轮数 `ROUNDS`，每版各预留最多 `564 × ROUNDS` 个连续新种子。每个触发训练构筑对齐其余 23 套，按主评测组合顺序保留任一侧触发的组合。两侧都触发时共享该四局组。留出整体触发时再附加 288 组。只循环已选组合，不按成绩增减轮数。
- 工具检查本版主评测、留出、完整复验预留段与两版训练及验证种子互斥。跨版本预留段、开发、复测、直接对战等隔离与全部封存起点和样本量还要对照终测计划核验。保留各阶段的原始目录，包括所有 JSON 和 JSONL。复验应使用生成的牌表、对阵和流派文件。

以下为一次正式版本的命令。各路径和种子从封存计划提供，`RUN` 是本版新目录的路径，`MODEL` 和 `BASELINE` 分别指向该版候选与冻结权重。若无触发项，以 `plan/report.json` 为检查结论。

```bash
set -e
check=(python scripts/wild_regression.py --version "$VERSION" --main "$MAIN"
       --holdout "$HOLD" --verified "$VERIFIED" --training "$TRAINING"
       --recheck-first "$FIRST" --rounds "$ROUNDS")
"${check[@]}" --out "$RUN/plan"
count=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan"]["seeds"])' "$RUN/plan/report.json")
if [ "$count" -gt 0 ]; then
  python scripts/wild_duel.py --cross --profile advisor --device cuda \
    --candidate "$MODEL" --baseline "$BASELINE" --workers "$WORKERS" --timeout "$TIMEOUT" \
    --decks "$RUN/plan/decks.json" --pairs "$RUN/plan/pairs.json" \
    --archetypes "$RUN/plan/archetypes.json" --first "$FIRST" --seeds "$count" --out "$RUN/check"
  "${check[@]}" --recheck "$RUN/check" --out "$RUN/result"
fi
```

已有复验目录时只需重新运行最后一条分析命令并指定新的输出目录。工具检查文件摘要、模型身份、搜索预算、排程和完整性，按逐局记录复算原生统计。缺局、重复、错配或异常会退出 2，不能使用既往报告补缺。成功写出报告退出 0，仍需检查结论。

## 如何复算

`report.json` 包含 `decks`、`archetypes`、`holdout_decks` 和 `holdout`。每项按持牌方分别列胜负平，平局计入分母。把同种子同构筑同对手的候选座次 s 和交换归属后候选座次 3−s 的记录配在一起，比较双方轮流坐在 s 时的结果。`S1`、`S2` 列双方均胜、仅候选胜、仅基准胜和都未胜的配对数。两座次的胜局指标差取均值，得到每组的 `differences`，顺序与 `seeds` 对应。只在对应模型自己使用留出构筑时计入它的留出胜率。

`delta_pp` 等于候选胜率减基准胜率再乘 100。逐套训练构筑或留出整体满足 `20 × (基准胜局 − 候选胜局) ≥ 每方局数` 就进入 `triggers`，包含恰好下降 5 个百分点。流派和单套留出结果只作描述。初测和复验分开计算。

`rechecks` 只用独立复验数据。每版的 m 个触发项为一次校正的范围。设 n 个种子差值的均值为 d，样本标准差除以 √n 为 e。采用近似的单侧配对 t 检验，`p` 为自由度 n−1 的 t 分布在 d/e 处的累积分布值。将 p 升序排列，第 i 项的 `p_holm` 为截至该项所有 (m−j+1) × pⱼ 的最大值，上限 1。另用 Bonferroni 同时单侧 95% 下界 `lower_pp = 100 × (d − t[1−0.05/m, n−1] × e)` 判断能否排除明显下降。

种子差值在 [−1, 1]。仅一组或零样本方差时改用保守的 Hoeffding 界，`p = exp(−n × min(d,0)² / 2)`，下界为 `100 × (d − √(2 ln(m/0.05)/n))`，所有下界最低取 −100。推断以独立种子为前提，小样本的 t 近似和检验功效有限。

| 复验项 | 依据 | 整版处理 |
|---|---|---|
| `regression` | 仍下降至少 5 个百分点且 `p_holm ≤ 0.05` | 阻止推荐 |
| `cleared` | `lower_pp > −5`，已排除明显下降 | 该项通过 |
| `inconclusive` | 其他情况，未确认退步且不能排除明显下降 | 暂缓推荐 |

任一项确认退步，整版 `status=regression`。其余情况下，缺复验或仍有未决项为 `pending`，全部通过或未触发为 `passed`。`complete` 只表示所需对局齐全。只有 `formal=true`、`complete=true` 且 `status=passed` 才通过此项检查。
