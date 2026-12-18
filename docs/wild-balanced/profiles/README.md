# 四局交叉对战的同权重核查

两个槽位都加载首批 `wild-exit-v1`，在 CPU 上按[同一排程](schedule.jsonl)对战。保留候选和基准的身份，另跑一遍交换它们的模型槽位。每个目录名末尾的数字是候选槽位。候选在种子 8300087 分别持暗牧、海盗战，在 8300088 分别持奇迹德、恩佐斯贼。每套牌各打一次先手和后手。

## 结果

| 配置与候选槽位 | 有效局 / 计划局 | 候选胜负平 | 先手胜局 | 后手胜局 | 平均决策毫秒（候选 / 基准） | 对战秒数 |
|---|---:|---:|---:|---:|---:|---:|
| [桌面 0](advisor-0/report.json) | 8 / 8 | 4 / 4 / 0 | 2 / 4 | 2 / 4 | 1179 / 1141 | 196.34 |
| [桌面 1](advisor-1/report.json) | 8 / 8 | 4 / 4 / 0 | 2 / 4 | 2 / 4 | 1195 / 1136 | 197.78 |
| [Beam EV 0](beam_ev-0/report.json) | 8 / 8 | 4 / 4 / 0 | 2 / 4 | 2 / 4 | 958 / 965 | 197.07 |
| [Beam EV 1](beam_ev-1/report.json) | 8 / 8 | 4 / 4 / 0 | 2 / 4 | 2 / 4 | 963 / 970 | 198.11 |

四次运行都完成两组，无超时和异常。逐局比较同一配置的两次运行，交换槽位后胜者、回合数和双方决策次数均一致。两组对阵中，持暗牧或奇迹德的一方全负，持海盗战或恩佐斯贼的一方全胜。只交换先后手会让结果偏向持第二套牌的一方。交换构筑后，两种配置下的候选模拟对战胜率均为 50%。

只用了两个种子，调换槽位重复执行同一排程，不能当成新样本。这次没有发现胜负随槽位变化，仍不足以排除其他对阵、设备或并发负载下的偏差，也无法据此判断训练收益。四次运行并发执行，耗时受 CPU 竞争影响。桌面配置含 15 毫秒斩杀检查，换设备重跑时逐局结果可能不同。

## 复算

从仓库根目录运行以下命令。使用原来的 [24 套原码](../../wild-exit/evaluation/decks.json)和[两组对阵](pairs.json)，不需要权重或 GPU。四份报告的 `native.seconds` 是实跑进程耗时，复算时该字段为空。

```sh
set -e
D=docs/wild-balanced/profiles
for profile in advisor beam_ev; do
  for slot in 0 1; do
    swap=
    if [ "$slot" = 1 ]; then swap=--swap-slots; fi
    R=$D/$profile-$slot
    O=runs/check-$profile-$slot
    python scripts/wild_duel.py --cross --profile "$profile" $swap \
      --decks docs/wild-exit/evaluation/decks.json --pairs "$D/pairs.json" \
      --first 8300087 --seeds 2 --analyze-only "$R/games.jsonl" --out "$O"
    cmp "$D/schedule.jsonl" "$O/schedule.jsonl"
    python - "$R/report.json" "$O/report.json" <<'PY'
import json, pathlib, sys
run, replay = [json.loads(pathlib.Path(p).read_bytes()) for p in sys.argv[1:]]
assert run["complete"] and run["worker_exit"] == 0
run["native"]["seconds"] = None
for key in ("profile", "candidate_slot", "baseline_slot", "search", "baseline_search",
            "decks_sha256", "schedule_sha256", "games_sha256", "candidate_sha256", "baseline_sha256",
            "native", "losses", "decks", "archetypes", "error_rate", "anomalies", "complete"):
    assert run[key] == replay[key], key
PY
  done
done
```

实跑使用 `--candidate "$V1" --baseline "$V1" --device cpu --workers 4` 替换 `--analyze-only "$R/games.jsonl"`，其中 `V1` 指向首批权重，输出改用新目录。核对相同配置下交换槽位的两份逐局记录时，以 `(Seed, Seat, Ownership)` 对齐。同一份记录内把 `(Seed, Seat, Ownership)` 与 `(Seed, 3-Seat, 1-Ownership)` 对照，座次上的套牌相同，双方模型身份互换。
