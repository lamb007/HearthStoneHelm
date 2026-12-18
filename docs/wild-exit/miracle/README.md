# 奇迹德对恩佐斯贼，种子 7800066

[任务 #83](https://github.com/lamb007/HearthStoneHelm/issues/83) 复跑了[首轮评测](../evaluation.md)中奇迹德 34 负里的两局。**两局都看到了可打脸却直接结束回合的计划，未确认漏斩杀或影响比较的规则错误。** 保留奇迹德和原搜索、训练参数。以下发现仅适用于本次 Beam EV 复跑，无法解释其余 32 局或推断桌面 Gumbel 搜索的表现。

## 历史与复跑

两局均由 wild-exit-v1 用奇迹德，冻结的 wild-init-v1 用恩佐斯贼。表中依次为结果、全局回合数、奇迹德决策数和奇迹德伤害遗漏标记数。

| 奇迹德座次 | [#80 GPU 原记录](../evaluation/games.jsonl) | [CPU 复跑](games.jsonl) |
|---|---|---|
| 先手 | 负，20，28，2 | 负，18，28，1 |
| 后手 | 负，15，15，3 | 负，15，15，3 |

原记录仅有汇总。先手局轨迹已变，后手局汇总相同也无法证明轨迹相同。原生 `MissedFreeDamageSeatN` 按实际座次统计，主动结束回合前无敌方奥秘时，模拟部分单次攻击或英雄技能，检查是否能在其他条件基本不变时降低对方有效生命。每回合最多计一次，无法覆盖连招。以下 T 指全局回合，奇迹德先手时为奇数，后手时为偶数。

## 从合法动作到结算

[逐回合证据](turns.jsonl.gz)包含双方换牌后 33 个回合的 143 个动作。奇迹德先手局 11 次搜索、17 次计划复用，后手局 8 次搜索、7 次复用。4 个有剩余打脸机会的回合都复用了结束回合动作。下表列出选中这一步的最近一次搜索。EV 是模型打分，不能直接解读为实测胜率。

| 座次和回合 | 实际动作与剩余机会 | 完整候选数 | 选定序列 EV |
|---|---|---:|---:|
| 先手 T3 | 光子炮台打脸，29 → 26，1/1 树苗仍能打脸 | 42 | 0.759522 |
| 后手 T4 | 变形，护甲 0 → 1，英雄仍能打脸 | 66 | 0.420645 |
| 后手 T8 第 3 步 | 清场后重新搜索，变形，护甲 1 → 2，英雄仍能打脸 | 58 | 0.310335 |
| 后手 T14 | 变形，护甲 0 → 1，英雄仍能打脸 | 82 | 0.001306 |

四次结束前的合法动作里都能找到对应的 1 点攻击。以上各次搜索中，以选定首步开头的完整候选均只有“首步 → 结束”，没有“首步 → 攻击 → 结束”。这能定位到终选前，现有日志不能区分后续动作从未尝试、分支被裁剪或推演未完成。先手 T3 单独用树苗攻击再结束的序列排第 3（0.740769），它不包含炮台。先手 T7、T11、T13、T15 均实际完成变形后打脸。T17 对面有机械保险箱嘲讽，只剩攻击随从的机会。

### 搜索、排序与规则的证据

- **合法但没作为首步展开。** 后手 T8 开始有 14 个合法动作，月光射线打脸（实体 61 → 4）不在 8 个搜索起点内。实际对天灾幻术师用月光射线和活体根须，4/4 先变 4/2 再死亡，剩 2 费。清场后重搜，不能把第一条计划当作整回合实际操作。没有证据说明当时打脸更优。
- **已经展开但排在后面。** 后手 T6 有 3 费，空场下虚灵改装师后接顺水漂流给它加法伤再结束，终选第 3（0.400659）。首选只下改装师就结束（0.412271）。先对英雄施放月光射线再下改装师、顺水漂流，初评第 9（0.388935），没进终选。直接依次打出改装师、顺水漂流、月光射线的短序列不在 87 条完整候选中。按牌面花费 1+1+1，友方获得 1 点法伤后射线可打 2×2，尚不足以击杀 30 血对手。该局没有实际执行这条短序列。
- **法伤与减费。** 先手 T5 月光射线无加成打 2，T15 改装师打敌方天灾幻术师，4/4 变 4/3 且该随从法伤 +1，己方法伤仍为 0。随后花 2 费对己方改装师用光子炮台并将其消灭。先手 T3、T15 手牌中都有建造水晶塔，均未先用它减费。后手 T12 顺水漂流冻结敌方 12/12，未增加己方法伤。两局均未实际打出生命缚誓者的礼物。另跑[奇迹德专项回归](../../wild24/52.md)确认水晶塔使炮台 2 → 0、礼物只给当前手牌法术减费、两点法伤使射线打 6、维斯塔第三个己方回合开始重放窗口内法术。[恩佐斯贼专项回归](../../wild24/39.md)也通过。
- **斩杀证据有限。** 原生复盘未找到奇迹德漏斩杀。先手 T11、13、15、17 的回合初检查各达到 4,000 节点，返回 `Incomplete`，其余奇迹德回合为 `Skipped`。回合末检查受上界预筛及 1,500 节点限制。两局末回合都有对手场攻斩杀，先手 T17 结束时有效生命 21，对手六次攻击共 22。后手 T14 结束时有效生命 12，下一回合被 12/12 一击击杀。防守搜索分别检查 340、2,500 个节点，没找到规避路线，无法排除更早回合有更好的打法。

## 离线复核

```sh
D=docs/wild-exit/miracle
python "$D/check.py"
gzip -dc "$D/turns.jsonl.gz" | sha256sum
```

解压后 SHA-256 为 `c8cb28fb8095372319c16dee3d16fcfca272b2328b26007fa6124f446c115dc6`。按 `Seat` 和 `Turn` 取行，`ActorSeat` 是该回合行动方。每步 `Decisions` 和 `Actions` 按序对应。

- `Legal`、`Move`、`Path` 使用原生动作编码，依次为类型、来源实体、目标实体、抉择、位置和选择列表。`Before/After` 按行动方记录动作前后状态，`Hand` 为实体、卡牌 ID、费用，`Board` 为座次、实体、卡牌 ID、攻防、法伤。结束回合的 `After` 已包含换回合结算。
- `Beam.Roots` 是搜索起点，`Completed` 是去重后交给初评的序列，可按 `P0` 降序查初评排名。`Finalists` 按 `EV` 降序查看终选排名，`Worlds` 为取平均的世界数。`Winner` 是排序前数组的零起始下标。确定斩杀直接记录获胜路径。`Reused` 为真时沿用原计划，未做新搜索。

## 复跑

使用独立的 `1d69822` 检出目录，按[首轮说明](../evaluation.md)准备子模块、依赖及权重。先从本版复制整个 `miracle` 目录到该检出目录以外的绝对路径 `D`。在旧检出目录根运行，`R` 为新的输出目录，`V1` 与 `FROZEN` 分别指向正式候选和冻结副本。

本次核对 [#80 报告](../evaluation/report.json)中的 HearthPilot `f417243`、`black-empire` 狂野规则、构建 260747、基础补丁与 24 套原码顺序以及两份权重 SHA-256 均一致。双方采用同一组 #80 Beam EV 参数，额外指定原生 `turn_log`。使用 Python 3.12.16、PyTorch 2.16.0+cpu、.NET SDK 10.0.405、FP32、2 个工作线程，关闭快速采样。原评测用 CUDA BF16、64 个工作线程和快速采样，数值及调度差异可能改变结果。

```sh
(
set -eu
python scripts/prepare_pilot.py
sha256sum patches/wild.patch docs/wild-exit/evaluation/decks.json "$V1" "$FROZEN"
export OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 DOTNET_PROCESSOR_COUNT=4
run_duel() {
    PYTHONPATH=scripts python - "$1" --decks docs/wild-exit/evaluation/decks.json \
        --candidate "$V1" --baseline "$FROZEN" --first 7800066 --seeds 1 \
        --device cpu --workers 2 --out "$1" <<'PY'
import sys
from pathlib import Path
import wild_duel

out = Path(sys.argv.pop(1)).resolve()
wild_duel.SEARCH.update(turn_log=str(out / "turns.jsonl"))
sys.exit(wild_duel.main())
PY
}
run_duel "$R/stock"
git -C hearthpilot apply "$D/diagnostic.patch"
trap 'git -C hearthpilot apply --reverse "$D/diagnostic.patch"' EXIT
run_duel "$R/detail"
python "$D/check.py" "$R/detail" "$R/stock/turns.jsonl"
dotnet run --project hearthpilot/exp -c Release -- wild-miracle-druid-verify
dotnet run --project hearthpilot/exp -c Release -- wild-nzoth-verify
)
```

[诊断补丁](diagnostic.patch)仅用于这次复盘，叠加在 #72 基础补丁上。它从局面副本读取属性，旁录 Beam EV 已计算的结果，不给搜索传入会禁用计划复用的采集回调。按座次和回合排序，去掉新增 `Decisions` 后，本次两份 CPU 日志的全部原生字段相同。诊断耗时不纳入正式评测。
