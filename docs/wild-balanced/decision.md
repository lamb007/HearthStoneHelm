# 狂野换版判断与离线导入

在桌面「版本与回滚」中选择可信来源的 `.hsm`。导入只会增加可查看的版本。先读主评测、留出和退步复验的执行情况，再决定是否手动启用。启用后可回滚到上一版。模拟对战不能预测玩家的天梯胜率，本次实验也无法分离对阵覆盖和更新量的影响。

## 如何读结果

两版分别与训练前冻结的 wild-init-v1 交手。桌面主评测以全部有效局为分母，平局不算胜，按每组四局计算配对 95% 区间。下限严格高于 50% 才证明有训练收益。还要观察胜率至少 53%、报告齐全并通过逐套和留出检查才达标。55% 是争取目标。

- 两版都未达标时，维持现用版本。仅一版达标时，仅推荐该版。
- 两版都达标时，用预先封存的独立种子做一次桌面配置直接对战。本批对首批的配对区间下限高于 50% 才换用本批，否则保留首批。这里无需达到 53%。
- 留出胜率分别按每个模型自己持有留出牌的局数计算。训练构筑或留出整体下降至少 5 个百分点时，单列独立复验。确认明显退步或仍待确认都会阻止该版达标。复验局数只用于相应的局部检查。

在客户端展开评测报告，可以查看两版主评测的异常率和双方平均决策耗时。版本报告的 `main` 保留原报告的 `avgDecisionMs`（候选）、`opponentAvgDecisionMs`（基准）和 `error_rate`（异常局数占计划局数的比例）。平均耗时按决策次数加权，受并发负载影响。桌面提示延迟见[单独回放](delivery.md#只读提示实测)。

## 本轮评测范围

[公开修订](https://github.com/lamb007/HearthStoneHelm/issues/82#issuecomment-7861625468)在第三次修订引擎开始计分前取消了两版 Beam EV 复测，留出评测与退步复验改为按各自主评测成绩触发。[原封存计划](plan.md)、[机器可读排程](plan.json)和[第三次引擎修订](amendment-3.json)仍可核对。未使用的种子保留，作废对战仅供追溯。

两版都要在 `7bca948` 对应的修正引擎上各完成 552 组四局交叉对战，每版 2,208 局。可先用 `python scripts/wild_seal.py --check v1 main "$V1DIR/main"` 核验首批，本批改用 `v2` 和 `V2DIR`。对通过核验的 `main/report.json`，用 `native.seed_wr_ci95[0] > 0.5` 且 `100 × native.wins ≥ 53 × native.valid` 判断是否继续，不按显示百分比取舍。

| 子目录 | 本轮 `--scope desktop` 的要求 |
|---|---|
| `main/` | 两版都提供[桌面主评测](../wild-evaluation.md)原始目录，含排程和逐局记录 |
| `beam_ev/` | 本轮取消，两版都不得提供 |
| `holdout/` | 达到主评测推荐线才提供。12 套留出对 24 套固定对手 |
| `regression/` | 与留出同时提供[逐套检查](regression.md)最终的 `report.json`，未触发复验时用首次分析 |
| `recheck/` | 触发退步复验时必须提供完整原始对战目录，其他情况省略 |

未达到主评测推荐线的版本只提供 `main/`。该版的 `main.complete=true` 表示主评测完整，外层 `status=skipped`、`complete=false` 表示未执行留出评测和退步复验。保留主评测与逐套数据，无法据此判断泛化能力，不推荐该版。进入复核的版本须完成全部触发项。复验后仍然证据不足时，报告会标明待确认。

## 离线复算

将 `V1DIR`、`V2DIR` 分别指向两版结果目录，允许用目录链接。保留原始文件名和字节。按[子模块说明](../upstreams.md)准备补丁和项目 Python、.NET 环境。以下命令核对封存计划、各次引擎修订与作废记录，重建双方训练记录，按逐局数据复算各项成绩。无需 GPU 或模型文件。

```bash
B=docs/wild-balanced
compare=(python scripts/wild_decision.py --scope desktop --v1 "$V1DIR" --v2 "$V2DIR"
         --training "$B/training.json" --verified "$B/verified")
"${compare[@]}" --out runs/decision
```

退出 2 表示输入有误。缺局、身份不符、混用配置、缺少必需阶段或原始记录与报告不一致时不发布判断。退出 0 时查看 `decision.json` 中的 `grades`（`improved`、`eligible`）、`action` 和 `recommended`。`keep` 表示维持现用版本，`recommend` 表示有明确建议。仅当 `action=need_direct` 时，按封存计划运行本批对首批的独立对战，用新输出目录复算。实际对战需要两版权重和 GPU。

```bash
python scripts/wild_duel.py --cross --profile advisor --candidate "$V2" --baseline "$V1" \
  --decks "$V1DIR/main/decks.json" --first 9500000 --seeds 552 \
  --workers "$WORKERS" --timeout "$TIMEOUT" --device cuda --out "$DIRECT"
"${compare[@]}" --direct "$DIRECT" --out runs/final
```

旧流程仍可省略 `--scope` 或使用 `--scope full`。两版都必须提供主评测、独立 Beam EV 复测、留出和逐套检查。旧流程允许尚未提交触发项复验时标记待确认，排程仍需另行核对。缺少材料不会自动切换评测范围。

## 导出与核验

将 `OUT` 指向最终判定目录。即使未达标也可保留对应版本和报告。两份报告分别绑定各自版本、权重和词表，内含同一份换版判断及原始报告、训练清单等文件的 SHA-256。用 `sha256sum "$OUT/decision.json"` 核对 `decision_sha256`。校验值用于发现错配，不能认证来源。展开报告中的 `decision.versions`，各版的 `decks` 列出主评测逐套胜局、基准胜局和分母。完成复核的版本还列出胜率差（百分点）与 `holdout_decks`。

```bash
python scripts/wild_export.py --model "$V2" --report "$OUT/v2.json" --out runs/v2.hsm
HELM_WILD_PT="$V2" HELM_WILD_REPORT="$OUT/v2.json" HELM_WILD_HSM=runs/v2.hsm \
  python -m pytest -q tests/test_wild_export.py
```

首批可改用 `V1` 和 `v1.json`。旧两局报告仍可直接传给 `wild_export.py`。桌面端导入时检查权重、版本、词表和随附判断的一致性。完整的逐局复算在上面的独立命令中进行。

用 `python -m pytest -q tests/test_wild_decision.py` 复验门槛。见该文件中的 `--example` 预设输入，`versions` 按首批、本批顺序列出，`direct` 是本批对首批。使用 `--scope desktop --example` 时，两版都省略 `beam_ev`，未达主评测推荐线的版本只需 `main`。提供 `candidate_sha256` 时也可演示打包。示例固定标为 `formal=false`，仅用于检查判定与显示，不得作为正式推荐。
