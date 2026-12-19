# 逐套胜率差与复验条件

**首批（v1）和本批（v2）均未执行留出评测和退步复验。** 按[计分前修订的范围](https://github.com/lamb007/HearthStoneHelm/issues/82#issuecomment-7861625468)，主测完整、配对 95% 区间下限严格高于 50% 且观察胜率至少 53% 才进入复核。两版[桌面主测](evaluation/README.md)均完整，但区间都覆盖 50%，胜率也都低于 53%。两版均不推荐。

[封存的 12 套留出套牌](verified/manifest.json)已按[首批](../wild-exit/training.json)和[本批](training.json)训练记录核对，双方都未用过这些构筑。本轮没有留出胜率或留出整体差值，无法判断泛化能力。预留种子未使用，也未进行 Holm 校正。

## 比同套基准低至少 5 个百分点的观察项

[全部 24 套](evaluation/README.md#按套牌和流派)中，首批有 2 套、本批有 6 套达到这一差距。下表只描述主测，不能确认这些套牌退步，也不能据此认定其余套牌通过复验。

| 版本 | 训练套牌 | 候选胜局 / 局数（胜率） | wild-init-v1 胜局 / 局数（胜率） | 候选减基准（百分点） |
|---|---|---:|---:|---:|
| v1 | 无限火球 | 34/92（36.96%） | 45/92（48.91%） | -11.96 |
| v1 | 恩佐斯贼 | 30/92（32.61%） | 37/92（40.22%） | -7.61 |
| v2 | 宇宙脏牧 | 47/92（51.09%） | 57/92（61.96%） | -10.87 |
| v2 | 铺场瞎 | 24/92（26.09%） | 34/92（36.96%） | -10.87 |
| v2 | 40冠军德 | 19/92（20.65%） | 27/92（29.35%） | -8.70 |
| v2 | 脏牧 | 35/92（38.04%） | 40/92（43.48%） | -5.43 |
| v2 | 宇宙战 | 54/92（58.70%） | 59/92（64.13%） | -5.43 |
| v2 | 猪术 | 18/92（19.57%） | 23/92（25.00%） | -5.43 |

每版单独配对。候选和基准各持该套牌面对 23 套对手，每个对手有 2 个种子，各打一次先手、一次后手。核对[逐局记录](../wild-evaluation.md)时，候选持牌局的 `(Seed, Seat, Ownership)` 对应基准持同套牌、同座次的 `(Seed, 3-Seat, 1-Ownership)`，两局的 `Primary` 和 `Opponent` 互换。差值按胜局数计算后再舍入，例如无限火球为 `100 × (34 − 45) / 92 ≈ −11.96` 个百分点。

## 离线复算

按[上游说明](../upstreams.md)准备补丁和项目 Python、.NET 环境。在仓库根目录运行[换版判定](decision.md#离线复算)，命令会核验两版封存、训练记录及逐局数据，无需权重或 GPU。输出目录须为新目录。

```sh
B=docs/wild-balanced
python scripts/wild_decision.py --scope desktop \
  --v1 "$B/evaluation/v1" --v2 "$B/evaluation/v2" \
  --training "$B/training.json" --verified "$B/verified" --out runs/screening
```

退出码为 0 后，查看 `runs/screening/decision.json` 的 `versions`。两版均有 `main.complete=true` 和 `status=skipped`。在各自的 `decks` 中筛选 `100 × (wins − baseline_wins) ≤ −5 × games`，即可复原上表。
