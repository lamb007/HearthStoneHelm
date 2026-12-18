# wild-exit-v1 的 400 局狂野配对评测

[任务 #80](https://github.com/lamb007/HearthStoneHelm/issues/80) 完成 200 组跨套牌对战。候选 wild-exit-v1 对训练前冻结的 wild-init-v1 取得 **199 胜、201 负、0 平**。模拟对战胜率为 **49.75%**，按种子配对的 95% 区间为 **44.00%–55.50%**。区间覆盖 50%。这次评测按计划完成，但数据不足以确认训练带来了提升或退化。

## 结果与完整性

| 候选座次 | 有效局 | 胜 | 负 | 平 | 胜率 | Wilson 95% 区间 |
|---|---:|---:|---:|---:|---:|---:|
| 先手 | 200 | 96 | 104 | 0 | 48.00% | 41.18%–54.90% |
| 后手 | 200 | 103 | 97 | 0 | 51.50% | 44.61%–58.33% |
| 全部 | 400 | 199 | 201 | 0 | 49.75% | 44.88%–54.63% |

- [计划](evaluation/schedule.jsonl)和[逐局结果](evaluation/games.jsonl)各 400 行。按种子和候选座次逐一核对，缺局、重复、超时、异常、构筑不符及计划外座次均为 0，工作进程正常退出。按计划局数计算，异常率为 0/400 = 0%。原始结果按完成顺序写入。候选获胜条件为 `Winner == Seat`，平局为 `Winner == 0`，计入有效局分母。
- 完整配对 200 组，其中候选获胜两局 68 组、一局 63 组、零局 69 组。按[原生摘要](evaluation/games.jsonl.summary.json)，每组胜局数除以 2 后取均值，配对胜率为 49.75%。所有组都完整，两种胜率数值相同。配对区间以种子为独立样本，按均值加减 1.96 倍标准误计算，用于判断训练收益。
- 本轮 24 套构筑都在[训练集](training-coverage.csv)中出现过。新种子只检验已见构筑的相对表现。独立留出套牌和真实天梯表现均未验证。

## 各套牌的实际出场与表现

同一行分别统计两个模型使用该构筑时的结果。每个模型使用一套构筑只打了 7–9 组，对手组合也不完全相同，不宜根据同行胜率差判断某套牌的训练收益。耗时为候选每次决策的加权平均毫秒数，原生对战仅记录候选计时。

| 构筑 | 候选局数 | 候选胜–负–平 | 候选胜率 | 基准局数 | 基准胜–负–平 | 基准胜率 | 候选毫秒/决策 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 暗牧 | 18 | 14–4–0 | 77.78% | 18 | 15–3–0 | 83.33% | 960.1 |
| 克苏恩牧 | 18 | 4–14–0 | 22.22% | 18 | 5–13–0 | 27.78% | 1779.6 |
| 脏牧 | 18 | 8–10–0 | 44.44% | 16 | 10–6–0 | 62.50% | 1156.4 |
| 宇宙脏牧 | 18 | 8–10–0 | 44.44% | 14 | 11–3–0 | 78.57% | 1205.5 |
| 奥丁战 | 18 | 7–11–0 | 38.89% | 18 | 5–13–0 | 27.78% | 1487.2 |
| 海盗战 | 18 | 15–3–0 | 83.33% | 16 | 13–3–0 | 81.25% | 519.2 |
| 百甲战 | 18 | 9–9–0 | 50.00% | 16 | 10–6–0 | 62.50% | 1543.0 |
| 宇宙战 | 18 | 9–9–0 | 50.00% | 16 | 9–7–0 | 56.25% | 1004.7 |
| 恩佐斯贼 | 16 | 9–7–0 | 56.25% | 18 | 9–9–0 | 50.00% | 1409.6 |
| 奇迹贼 | 16 | 6–10–0 | 37.50% | 18 | 6–12–0 | 33.33% | 1932.9 |
| 幻术贼 | 16 | 4–12–0 | 25.00% | 18 | 3–15–0 | 16.67% | 2382.8 |
| 猪术 | 16 | 3–13–0 | 18.75% | 16 | 4–12–0 | 25.00% | 1560.6 |
| 40宇宙术 | 16 | 11–5–0 | 68.75% | 14 | 9–5–0 | 64.29% | 1281.8 |
| 弃牌术 | 16 | 11–5–0 | 68.75% | 18 | 15–3–0 | 83.33% | 1357.5 |
| 复制机械骑 | 16 | 13–3–0 | 81.25% | 16 | 11–5–0 | 68.75% | 552.8 |
| 圣契骑 | 16 | 9–7–0 | 56.25% | 16 | 10–6–0 | 62.50% | 1051.0 |
| 铺场瞎 | 16 | 4–12–0 | 25.00% | 16 | 1–15–0 | 6.25% | 1277.8 |
| 宇宙瞎 | 16 | 12–4–0 | 75.00% | 16 | 9–7–0 | 56.25% | 1001.4 |
| 奇迹德 | 16 | 0–16–0 | 0.00% | 18 | 0–18–0 | 0.00% | 3059.0 |
| 龙德 | 16 | 10–6–0 | 62.50% | 16 | 10–6–0 | 62.50% | 1280.8 |
| 40冠军德 | 16 | 3–13–0 | 18.75% | 18 | 4–14–0 | 22.22% | 1127.3 |
| 40宇宙德 | 16 | 11–5–0 | 68.75% | 18 | 13–5–0 | 72.22% | 1301.5 |
| 宇宙吼萨 | 16 | 12–4–0 | 75.00% | 16 | 13–3–0 | 81.25% | 813.0 |
| 无限火球 | 16 | 7–9–0 | 43.75% | 16 | 6–10–0 | 37.50% | 1330.7 |

奇迹德在候选的 16 局和基准的 18 局中均未获胜。两边的逐局记录都有效，单凭这些结果无法确定原因。

## 耗时和 GPU 预算

使用与[训练](training.md)相同的一块 NVIDIA GeForce RTX 3080 Ti 12 GiB、12 核 CPU 配额、.NET SDK 10.0.405、Python 3.12.3 和 PyTorch 2.5.1+cu124。候选共作出 16,142 次决策，平均 1345.42 毫秒，最大 14866.44 毫秒。计时包含搜索及并发负载，不能直接推算桌面单局提示延迟。

[原生工作进程摘要](evaluation/worker.json)记录的对战时间为 846.778 秒，外部计时包含进程启动与退出，为 849.591 秒。评测命令从启动到退出共 866.508 秒（0.462 局/秒），包括校验、构建和加载。加上训练阶段的 896.712 秒，共 1763.220 秒，合计 **0.4898 GPU 小时**，24 小时预算剩余 23.5102 小时。

## 对阵与搜索设置

[训练记录](training.md)中的 wild-init-v1 从官方 r12a eotv3-mild-18k 扩展到 19,923 项狂野词表。训练前冻结的 `baseline.pt` 与 `initial.pt` 逐字节相同。候选 wild-exit-v1 用后者做了一轮离线 ExIt。[训练清单](training.json)中的候选及初始权重校验值分别对应[正式报告](evaluation/report.json)中的候选与基准。评测结束后复验，候选、基准、初始及官方标准权重的 SHA-256 均与训练记录一致。

- 正式评测使用集成版本 `74ca6e374dd90ffc2e56b34dad06d5d5b2e8dcc5` 对应的脚本和补丁，HearthPilot `f41724321d590a845d2ec5fd2947a273582f3d6f`，卡牌构建 260747，black-empire，狂野对局模式。
- 双方共用训练时的[有序原码](evaluation/decks.json)。种子 7800000 至 7800199 与两个训练分片的全部 42 个种子（含验证集）无交集。每个种子按原生排程选出两套不同构筑，两局中模型各自保留套牌，交换先后手。按模型区分套牌归属时共有 200 种对阵，不区分归属时有 164 种。
- 同一 CUDA 推理服务的槽位 0 加载候选，槽位 1 加载基准。原生 `autostone-duel` 显式指定双方，均使用 `search_mode=beam_ev lethal_ms=0 plan_reuse=1 beam_w=8 beam_boost_w=12 beam_branch=4 beam_top_k=8 ev_worlds=12 mull_draws=16`。使用 BF16、快速采样及 64 个并发工作线程。

## 校验与复跑

| 对象 | SHA-256 |
|---|---|
| `patches/wild.patch` | `6e6c209e51e14a01359da9bae92ee1cf6a5ac5646b94100229bbe6a40f72fc09` |
| wild-init-v1 的 `baseline.pt` | `ca3829ec567d5f950278cafd29d837e7c7588f5a110d0fdf0c35044494f67ff2` |
| wild-exit-v1 的 `candidate.pt` | `bded2451b29186f6230030ade1eb83d1d5d618b26ada37a102d82f29c8a01b09` |
| [`decks.json`](evaluation/decks.json) | `ef1ec37735a12072bf1124824ff55a172a676b6e253f645f298b62d5108d044b` |
| [`schedule.jsonl`](evaluation/schedule.jsonl) | `2efd6a51041f3c89f969957e8b1869b81bdec1f232d7cee36447cdabc7cc5c2a` |
| [`games.jsonl`](evaluation/games.jsonl) | `747af3704b37cec38f0d6767d0a16dcc4f7e48bbd95bf1e245ab123a5f9e09e4` |
| [`games.jsonl.summary.json`](evaluation/games.jsonl.summary.json) | `ddd04406c04f250ed54c48f3410ad3b33a8658516f54d7cb6408e7c809d5dad6` |
| [`worker.json`](evaluation/worker.json) | `4fabc0b2e5d4149ec46e77f521dd4e0e6eb849d6358df1f6656400992eddfc19` |
| [`report.json`](evaluation/report.json) | `1c541eabc084876d6f3596622293fc38d35f99c76c6ef5a296012dd8dd8ba30c` |

在仓库根目录按[训练说明](../wild-training.md)准备固定的子模块、补丁、依赖和卡牌数据。仅复核结果时，使用仓库内的牌表和逐局文件，无需权重或 GPU。以下各输出目录须为新目录。

```sh
E=docs/wild-exit/evaluation
R=../wild-exit/recheck
python scripts/wild_duel.py --analyze-only "$E/games.jsonl" --decks "$E/decks.json" \
  --first 7800000 --seeds 200 --training-range 7900001 3 --training-range 7901496 39 --out "$R"
python - "$E" "$R" <<'PY'
import json, sys
from pathlib import Path
original, replay = map(Path, sys.argv[1:])
def read(path):
    return json.loads(path.read_bytes())
assert (original / "schedule.jsonl").read_bytes() == (replay / "schedule.jsonl").read_bytes()
a, b = (read(folder / "report.json") for folder in (original, replay))
assert a["complete"] and b["complete"] and a["decks"] == b["decks"]
assert a["native"] == read(original / "games.jsonl.summary.json")
assert dict(a["native"], seconds=None) == b["native"]
PY
```

本机 CPU 复核的排程与原排程逐字节一致，分套牌统计与原生摘要的全部可重算字段一致。使用这两份正式权重运行 `tests/test_wild_duel.py` 的 8 项测试全部通过。离线分析无法重建对战进程耗时，复核时只把原生摘要的 `seconds` 置空。交付须使用原始 `report.json`，保留模型身份、校验值与实测耗时。

重新对战需备齐[训练产物](training.md)，先检查两份权重和牌表摘要。按下列命令运行，GPU 数值、并发调度与机器负载可能改变实际结果、完成顺序和耗时。

```sh
D=../wild-exit
E=docs/wild-exit/evaluation
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 DOTNET_PROCESSOR_COUNT=10
export DOTNET_ThreadPool_ForceMinWorkerThreads=40
sha256sum "$D/init/baseline.pt" "$D/run79/final/candidate.pt" "$E/decks.json"
timeout 83000 python -u scripts/wild_duel.py --decks "$E/decks.json" \
  --baseline "$D/init/baseline.pt" --candidate "$D/run79/final/candidate.pt" \
  --first 7800000 --seeds 200 --device cuda --workers 64 --out "$D/run80" --timeout 82000
```
