# 狂野模型配对评测

[首轮 GPU 配对评测](wild-exit/evaluation.md)记录了 wild-exit-v1 对训练前冻结基准的 400 局排程、逐局结果与复验方法。

[均衡训练后的开发试跑与封存计划](wild-balanced/plan.md)给出两版模型共用的终测排程、独立种子和离线核对方法。两版均已完成主评测，各 552 组、2,208 局。见[换版建议与正式判定](wild-balanced/README.md)。

## 四局交叉对战

`--cross` 让每个种子固定两套不同构筑。候选模型先持第一套打先手和后手，再与基准模型交换构筑打两个座次。原生对战只交换交给双方的套牌，同一座次仍用原来的随机种子和搜索组号。按牌表顺序取所有不重复的两两组合，走完一轮再从首对开始。首批 24 套牌一轮有 276 组、1,104 局，每个模型各持每套牌打 46 局。

四局交叉对战默认用 `--profile advisor`。候选和基准都采用桌面默认的 Gumbel，常规推演 16 次、起始动作 8 个、疑似斩杀 64 次，采用 `world2max`、`delta`、`minmax`，价值混合系数为 0。斩杀检查限时 15 毫秒，启用计划复用，换牌采样 16 次。EV 重排前 4 项，先验权重 0.002，采样 12 个世界。

如需独立复测，使用 `--profile beam_ev`，沿用[首轮](wild-exit/evaluation.md)的参数。两种配置分别报告，判断训练收益只看桌面配置。本轮按[范围修订](wild-balanced/decision.md#本轮评测范围)取消两版 Beam EV 复测。旧两局模式仍采用 Beam EV。这些参数仅在评测进程内生效。

下例先排出完整一轮，再用其中第一组做 CPU 验证。输出目录必须各自新建。排程和离线复核只需要与对战相同的代码、牌表和依赖，无需权重或 GPU。

```sh
D=docs/wild-exit/evaluation/decks.json
python scripts/wild_duel.py --cross --profile advisor --schedule-only --decks "$D" --first 8350042 --seeds 276 --out runs/plan
python scripts/wild_duel.py --cross --profile advisor --candidate runs/candidate.pt --baseline runs/init/baseline.pt \
  --decks "$D" --first 8350042 --seeds 1 --workers 4 --out runs/cross
R=runs/cross
python scripts/wild_duel.py --cross --profile advisor --analyze-only "$R/games.jsonl" --decks "$R/decks.json" \
  --pairs "$R/pairs.json" --archetypes "$R/archetypes.json" --first 8350042 --seeds 1 --out runs/recount
```

- `--swap-slots` 同时调换权重的加载顺序和工作进程的访问槽位。候选仍是候选，使用槽位 1，基准使用槽位 0。复算时沿用原来的 `--profile` 和 `--swap-slots`。见[同权重 CPU 核查](wild-balanced/profiles/README.md)。
- `plan.json` 和 `report.json` 的 `profile`、`candidate_slot`、`baseline_slot`、`search` 和 `baseline_search` 分别指定配置名、双方槽位和搜索参数。原生工作进程把解析后的参数和实际槽位写入逐局记录。实跑与离线分析都会逐局核对，任何不符记为 `wrong_profile`，该局不计分，整份报告标记未完成。旧手工计分样例在未传 `--profile` 且全部记录均无配置字段时仍可复算，报告不标配置，不能支持推荐。
- `--pairs` 指定按顺序循环的对阵，可用来固定对手。文件内容如 `[["暗牧","海盗战"],["奇迹德","海盗战"]]`。每次运行从列表首对开始。分片执行时应按整轮切分，或给每片提供相应的对阵列表。
- `--archetypes` 接受 JSON 对象，每个套牌名称对应一个流派名。未传入时每个名称各列一项。报告的 `archetypes` 按实际持牌方汇总有效局数、胜负表现和决策耗时。
- `schedule.jsonl` 与 `games.jsonl` 以 `(Seed, Seat, Ownership)` 对齐。`Ownership` 为 0 时候选持第一套，为 1 时持第二套。`Primary` 始终是候选的实际构筑，`Opponent` 是基准的构筑。每局记录双方权重和牌表的 SHA-256，及双方各自的决策次数和平均耗时。带配置的原生对战中，任一方决策次数大于零却缺少对应平均耗时，该局记为 `malformed`，保留原始记录但不计分，报告标记未完成。报告还记录排程和结果文件摘要。复核时核对原始报告与复算报告的上述摘要，原始报告另保留版本、搜索参数、工作进程退出状态和耗时。
- 胜率按全部有效局计算，平局计入分母。`native.paired_seeds` 为完整四局的种子数。`seed_win_counts` 依次列出候选获胜 0 至 4 局的组数。仅对完整组以胜局数除以 4，按组均值加减 1.96 倍标准误得到 `seed_wr_ci95`，截在 0 至 1 之间。少于两组时区间为空。原始文件保留异常行，`complete=false` 的结果不能用于推荐。
- 权重元数据的种子包括训练和验证两部分。排程或离线分析时可重复传入 `--training-range` 排除已知范围。纯手工计分样例可以省略摘要，无法用来确认模型身份。混杂不同权重的文件无法确定应采用哪份模型，所有身份冲突的局均不计分。

## 原生两局跨套牌对战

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
