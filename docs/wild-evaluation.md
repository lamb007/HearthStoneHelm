# 狂野模型配对评测

[首轮 GPU 配对评测](wild-exit/evaluation.md)记录了 wild-exit-v1 对训练前冻结基准的 400 局排程、逐局结果与复验方法。

## 原生跨套牌对战

用[训练牌表](wild-collection.md)生成有序原码，再用[训练说明](wild-training.md)准备候选与冻结基准。以下只做一组 CPU 验证，`--baseline` 也接受已训练的兼容狂野模型。

```sh
python scripts/wild_decks.py --out runs/pool
python scripts/wild_duel.py --candidate runs/candidate.pt --baseline runs/init/baseline.pt --decks runs/pool/decks.json --first 6800045 --seeds 1 --workers 2 --device cpu --out runs/paired
```

工具用导入器检查构筑，拒绝同构筑的不同名称或编码。按输入顺序把同一份牌表交给原生 `autostone-duel`。它先用 `schedule_only=1` 输出每个种子的两个预期座次，再连接同一推理服务的候选槽位 0 和基准槽位 1。两局中各模型保留套牌并交换先后手。双方都用狂野规则、`beam_ev` 和 `lethal_ms=0`，具体预算见报告的 `search`。

- `--first` 和 `--seeds` 指定起点和连续种子数。程序检查双方 `wild.training.seeds`，遇到重叠即拒绝。旧模型未记录对战种子时，报告相应字段为 `null`，可重复传入 `--training-range 起点 个数` 补充。优化器的 `seed` 无法证明对战种子独立。
- `--out` 必须是新目录。保留牌表 `decks.json`、原生计划 `schedule.jsonl`、实际结果 `games.jsonl`、原生摘要 `games.jsonl.summary.json` 和可随候选模型导出的 `report.json`。报告记录模型版本、权重与牌表 SHA-256、引擎提交和补丁摘要。全程无需切换桌面模型。
- `--timeout` 限制整批对战，默认 14400 秒。全部完成返回 0。缺局、重复、超时、双方构筑与排程不符、异常结果、计划外座次或工作进程异常时返回 1，报告 `complete=false`。输入、构建或服务启动失败返回 2。
- `anomalies` 列出异常。每个预期座次只有一条合法结果时才计分。缺失或重复的座次均作为一次未完成提交给原生分析器，原始结果文件保留全部行。要离线复核另一份原生逐局结果，可按下列命令重算。离线报告只用于统计，不声称能从逐局结果恢复模型身份。

```sh
python scripts/wild_duel.py --analyze-only runs/paired/games.jsonl --decks runs/paired/decks.json --first 6800045 --seeds 1 --out runs/recheck
```

`report.json` 的 `native` 为上游 `eval_autostone.summarize` 的完整输出。报告顶层的 `error_rate` 为异常局数除以计划局数（`native.errors / native.games`），计划外的记录不计入分子或分母。核对模拟对战胜率时请区分两个分母。

| 项目 | 统计口径 |
|---|---|
| `games`、`valid`、`errors` | 计划局数、有效局数、未完成计划局数 |
| `wins`、`draws`、报告顶层 `losses` | 候选胜、平、负 |
| `winrate`、`wilson_ci95` | 候选获胜局数除以全部有效局数，含平局，附 Wilson 95% 区间 |
| `S1`、`S2` | 候选先后手各自的有效局数、胜局、胜率和区间 |
| `paired_seeds`、`mean_seed_wr`、`seed_wr_ci95` | 仅两局均有效的种子。先算每组胜率再取均值，以种子为独立样本。少于两组时没有区间 |
| `avgDecisionMs`、`maxDecisionMs` | 候选决策平均和最大毫秒数，均值按决策次数加权 |
| 报告顶层 `decks` | 按原牌表顺序列出双方分别使用该套牌时的局数、有效局、胜局、平局和胜率，以及候选的平均决策耗时 |

小样本只检验流程。已见构筑的新种子对战无法验证留出套牌表现或真实天梯胜率。配对区间覆盖 50% 时，即使观察胜率高于 50%，优势仍不确定。

## 镜像对战与独立留出集

按[训练说明](wild-training.md)准备两个狂野模型。以下命令使用增量训练示例的通用模型与前一版本比较，固定集沿用训练时的两套牌，留出集使用换掉一对牌的防战。

```sh
python -c "import json,pathlib; pathlib.Path('holdout.json').write_text(json.dumps({'warrior': 'AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJj7EHjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA='}))"
python scripts/wild_eval.py --candidate runs/cpu-v2.pt --baseline runs/cpu-v1.pt --fixed train.json --holdout holdout.json --first 42 --seeds 1 --device cpu --out runs/eval.json
```

两个牌表文件都用 UTF-8 JSON 对象，名称对应完整套牌代码。固定集和留出集都至少有一套，名称与构筑不可重复。留出集还排除两个模型的 `training.decks`（含上游狂野训练和对手）及随附的 52 套标准预设。导入器按职业、主牌、备牌、数量和备牌归属比对，忽略顺序、套牌格式、名称和英雄外观。此检查依赖模型的训练记录，无法排除记录以外的预训练样本或相近构筑。

每套牌独立做镜像对局。双方使用同一构筑，对从 `--first` 开始的每个连续种子交换先后手。每套共打 `2 × seeds` 局。默认单线程，可用 `--workers 8` 并行对战。对局使用策略模型（`rollout_k=1`、`lethal_ms=0`），耗时受硬件与负载影响。每套限时默认 14400 秒，可用 `--timeout` 调整。

### 阅读镜像对战报告

- `overall`、`fixed`、`holdout` 与 `decks` 分别给出整体、固定集、留出集和逐套结果。每局保留种子、候选席位和胜者，未完成局标记为 `Winner=-1`，原因见 `Error`。
- `games` 是计划局数，`completed` 是完成局数。异常率为未完成局数除以计划局数。完整配对数为 `pairs`，计分局数 `scored` 为其两倍。双方各自的胜率为计分局中获胜局数除以计分局数。平局仍计入分母。没有完整配对时胜率为 `null`。
- `inference` 分模型列出服务端请求次数和最近最多一万次成功请求耗时的均值、P95（毫秒）。操作码 1 为单局面策略推理，2 为批量价值推理。包括服务端排队和编解码。
- 完成全部对局时退出码为 0。含未完成局时仍保留报告，退出码为 1。输入、构建或服务启动失败时为 2。已有报告不会被覆盖。

小样本仅用于验证流程。报告保留双方版本和 SHA-256，评测不会更改当前模型。导出候选模型时可传入 `--report runs/eval.json`。设置环境变量 `HELM_WILD_CANDIDATE`、`HELM_WILD_BASELINE` 指向上述两个模型文件后，运行 `python -m pytest tests/test_wild_eval.py` 可复验 CPU 对局、留出集检查和超时统计。
