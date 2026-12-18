# 狂野换版判断与离线导入

在桌面「版本与回滚」中选择可信来源的 `.hsm`。导入只会增加可查看的版本。先读主评测、复测、留出和复验，再决定是否手动启用。启用后可回滚到上一版。模拟对战不能预测玩家的天梯胜率，本次实验也无法分离对阵覆盖和更新量的影响。

## 如何读结果

两版分别与训练前冻结的 wild-init-v1 交手。桌面主评测以全部有效局为分母，平局不算胜，按每组四局计算配对 95% 区间。下限严格高于 50% 才证明有训练收益。还要观察胜率至少 53%、报告齐全并通过逐套和留出检查才达标。55% 是争取目标。Beam EV 只供对照。

- 两版都未达标时，维持现用版本。仅一版达标时，仅推荐该版。
- 两版都达标时，用预先封存的独立种子做一次桌面配置直接对战。本批对首批的配对区间下限高于 50% 才换用本批，否则保留首批。这里无需达到 53%。
- 留出胜率分别按每个模型自己持有留出牌的局数计算。训练构筑或留出整体下降至少 5 个百分点时，单列独立复验。确认明显退步或仍待确认都会阻止该版达标。复验局数只用于相应的局部检查。

## 正式输入

每版各建一个目录 `V1DIR`、`V2DIR`，按下表放置原始结果或相应的目录链接。保留原始文件名与内容，包括逐局记录和排程。`TRAINING` 是本批训练清单，`VERIFIED` 是两版权重齐备后生成的[留出集核验目录](holdout/README.md)。

| 子目录 | 要求 |
|---|---|
| `main/` | [四局交叉对战](../wild-evaluation.md)桌面主评测，`--cross --profile advisor` |
| `beam_ev/` | `--cross --profile beam_ev` 独立复测 |
| `holdout/` | `--cross --profile advisor` 留出对战 |
| `regression/` | [逐套检查](regression.md)最终分析的 `report.json`。未触发时用首次分析 |
| `recheck/` | 触发并执行复验时提供原始复验对战目录，其他情况省略 |

主评测、Beam EV 和直接对战都按原顺序 24 套牌、276 对整轮运行。主评测、Beam EV、留出分别在两版间共用同一排程，三项之间分开。两版各自的完整复验预留段和条件直接对战也必须独立。发布前需另按封存计划核对各项起点、局数、归属、开发和历史种子隔离。以下离线命令会重算逐局结果、复核身份与配置、检查训练和本次各项评测的种子交集。需要项目 Python 环境和已应用补丁的 .NET 引擎，无需 GPU 或权重。

```bash
compare=(python scripts/wild_decision.py --v1 "$V1DIR" --v2 "$V2DIR"
         --training "$TRAINING" --verified "$VERIFIED")
"${compare[@]}" --out runs/decision
```

退出 2 表示输入有误。缺局、异常、身份不符、混用配置或原始记录与报告不一致时，不发布判断。退出 0 表示已完成判定。查看 `decision.json` 中的 `grades`（`improved`、`eligible`）、`action` 和 `recommended`。尚无复验记录的触发项会保持待确认。`keep` 表示维持现用版本，`recommend` 表示有明确建议。仅当 `action=need_direct` 时，按封存计划运行本批对首批的独立对战，用新输出目录复算。

```bash
python scripts/wild_duel.py --cross --profile advisor --candidate "$V2" --baseline "$V1" \
  --decks "$V1DIR/main/decks.json" --first "$FIRST" --seeds "$COUNT" \
  --workers "$WORKERS" --timeout "$TIMEOUT" --device cuda --out "$DIRECT"
"${compare[@]}" --direct "$DIRECT" --out runs/final
```

## 导出与核验

将 `OUT` 指向最终判定目录。即使未达标也可保留对应版本和报告。两份报告分别绑定各自版本、权重和词表，内含同一份换版判断及原始报告、训练清单等文件的 SHA-256。用 `sha256sum "$OUT/decision.json"` 核对 `decision_sha256`。校验值用于发现错配，不能认证来源。展开报告中的 `decision.versions`，可在各版的 `decks` 与 `holdout_decks` 查看逐套胜局、基准胜局、分母和胜率差（百分点）。

```bash
python scripts/wild_export.py --model "$V2" --report "$OUT/v2.json" --out runs/v2.hsm
HELM_WILD_PT="$V2" HELM_WILD_REPORT="$OUT/v2.json" HELM_WILD_HSM=runs/v2.hsm \
  python -m pytest -q tests/test_wild_export.py
```

首批可改用 `V1` 和 `v1.json`。旧两局报告仍可直接传给 `wild_export.py`。桌面端导入时检查权重、版本、词表和随附判断的一致性。完整的逐局复算在上面的独立命令中进行。

用 `python -m pytest -q tests/test_wild_decision.py` 复验门槛。见该文件中的 `--example` 预设输入，`versions` 按首批、本批顺序列出，`direct` 是本批对首批。提供 `candidate_sha256` 时也可演示打包。示例固定标为 `formal=false`，仅用于检查判定与显示，不得作为正式推荐。
