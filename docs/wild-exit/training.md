# 狂野通用模型 wild-exit-v1 的 GPU 训练记录

[任务 #79](https://github.com/lamb007/HearthStoneHelm/issues/79) 用同一初始模型完成 336 局 GPU 搜索自博弈，其中 304 局用于更新权重，32 局用于验证。24 套牌均提供了有效的搜索策略目标。模型强度由新种子的双模型配对评测判断。验证集的构筑也参与了训练。独立留出套牌表现尚未验证。

[原始训练清单](training.json)保留两份采样清单、24 套有序原码、全部种子、训练参数、原生逐轮指标与重载结果。[双方出场统计](training-coverage.csv)从两份实际轨迹重新计数。模型权重与大分片保存在仓库外。

## 用量和规模

使用一块 NVIDIA GeForce RTX 3080 Ti 12 GiB，驱动 570.124.04，CPU 为 Intel Xeon Silver 4214R，配额 12 核。环境为 Ubuntu 22.04.4、.NET SDK 10.0.405、Python 3.12.3、PyTorch 2.5.1+cu124、NumPy 2.0.2。

先用 A 分片测量采样和离线训练。采样达到 0.235 局/秒，训练达到 0.719 局/秒，训练计时包括首次构建 WildScan 的 16.63 秒。以此线性估算，增加 312 局并用全部 336 局跑一轮，连同试跑和推理服务预检，合计约 0.54 GPU 小时。首轮上限为 24 GPU 小时，预计仍有约 23.46 小时供 400 局评测使用。

第二段种子按原生排程挑选。剔除验证种子后，目标是 24 套牌都作为主套牌和对手出场，每套至少遇到两种对手。采用一个较大的分片，增加并发数，让原生推理服务有更多同时到达的请求可合批。只沿用 A 分片的对局，正式训练重新从 `initial.pt` 开始。

| 阶段 | 计划局数 | 实际局数 | 墙钟秒数 | 局/秒 |
|---|---:|---:|---:|---:|
| CUDA 推理服务预检 | — | — | 5 | — |
| 采样 A | 24 | 24 | 102.077 | 0.235 |
| 试训 A | 24 | 24 | 33.394 | 0.719 |
| 采样 B | 312 | 312 | 701.205 | 0.445 |
| 正式训练与验证 A+B | 336 | 336 | 55.036 | 6.105 |

包括试跑和预检在内共计 896.712 秒，折合 0.2491 GPU 小时。正式评测前剩余 23.7509 GPU 小时。按各命令从启动至退出计时，包括加载、构建、校验和保存。清单中的 `seconds` 从脚本内部计时，起点稍晚。试训和正式训练使用同一批 A 数据，对局总数只计算一次。

## 轨迹与更新

- A 的种子为 7900001–7900003，B 为 7901496–7901534。两个范围全部排除在配对评测之外。每个种子交换先后手，各座次 4 局，组号 0 至 3。原生 `autostone-rollout` 使用 `opp_model=self`、Gumbel 搜索、`rollout_k=16`、`lethal_k=64`、`mull_draws=4`，CUDA 启用 BF16 和快速采样。
- 用原牌表和种子范围运行 `autostone-duel schedule_only=1`，按种子、座次和组号独立复核实际轨迹。A 的 24/24 局和 B 的 312/312 局中，主套牌与对手的名称、原码均与排程及牌表一致。两个分片均无缺局、重复或对局异常，重新统计的训练出场数与清单一致。24 套牌各以主套牌身份出场 8–16 局，以对手身份出场 8–24 局，训练合计各 16–32 局，遇到 2–4 种对手。按动作座次归属，每套提供 375–1,609 个有访问记录的多选策略目标（CSV 的 `search_policy_steps`）。

  CSV 中的 `train_primary` 和 `train_opponent` 分别统计该构筑在两个角色的训练局数，均包含两种座次。`distinct_opponents` 合并两种角色后去重。`validation_total` 单列验证局出场数。
- 原生离线索引与两个分片逐局核对一致。训练集共 26,669 步，包括 22,984 个搜索策略目标、3,537 个单选动作和 148 个有完整记录但零访问的多选动作。后者按[原生回退规则](../wild-training.md)处理，未计入搜索策略目标。验证集共 2,136 步。仅 7901500、7901510、7901520、7901530 用于验证。原生 `train_autostone.py exit --offline-dirs` 使用 AutoStoneNet、AdamW、回合结束特征掩码 v3 和 BF16，学习率 0.00001，训练种子 42，每批 4 局，训练一轮。
- 原生逐轮日志确认训练 304 局、验证 32 局、搜索策略目标 22,984 个。策略损失 `pg_loss` 为 0.940294，价值损失 `vf_loss` 为 0.538125。验证集的回合结束 AUC 从 0.8679 升至 0.8704，策略 KL 从 0.03838 升至 0.03924。验证集只有 4 个种子，这两项指标都不能替代对战胜率。
- 候选取自原生 `native/final.pt`，增加狂野元数据。`native/` 同时留存 `epoch-0001.pt`、`best.pt` 和 `exit-log.jsonl`。用 CPU 重载后，在种子 7900002、主套牌先手、组号 3 的第 0 步从 3 个合法动作中选出下标 2，预测当前行动方胜率 50.48%（仅作推理检查）。

## 版本与 SHA-256

本轮使用集成提交 `fb704b5cf6ccb301d0475bb138046d94458ee2d6`、HearthPilot `f41724321d590a845d2ec5fd2947a273582f3d6f`、构建 260747、black-empire 和狂野对局模式。按[原码复验](../wild24/71.md)保留 9 个职业的 24 套构筑，排除缺卡且乐队经理备牌不完整的霍格宇宙战。

| 对象 | SHA-256 |
|---|---|
| 集成版本的 `patches/wild.patch` | `6e6c209e51e14a01359da9bae92ee1cf6a5ac5646b94100229bbe6a40f72fc09` |
| `decks.json` | `ef1ec37735a12072bf1124824ff55a172a676b6e253f645f298b62d5108d044b` |
| 官方 r12a eotv3-mild-18k | `8409979e1b591e2bf92ecdcc135c8001a41d40419eb18275805179e3caa4022a` |
| wild-init-v1 的 `initial.pt` 与独立冻结的 `baseline.pt` | `ca3829ec567d5f950278cafd29d837e7c7588f5a110d0fdf0c35044494f67ff2` |
| 19,923 项的狂野词表 | `8cb1c77b3021dafbbdc43a90022a7a9a8529e6e0a668eb0948b8fb319d97ac28` |
| 原生 `final.pt` | `999d360a9ae79d70a6a50f4b557ca8ed457b4ec3c78e044b8d941d9adea28ae0` |
| wild-exit-v1 的 `candidate.pt` | `bded2451b29186f6230030ade1eb83d1d5d618b26ada37a102d82f29c8a01b09` |

训练前后分别校验了官方标准权重、初始模型和冻结副本，三者各自的 SHA-256 均未改变。确认候选模型参数已有更新。两个轨迹文件的校验值见清单的 `training.shards[].shard_sha256`。

## 复跑

在上述提交的新工作区按[训练说明](../wild-training.md)准备依赖、子模块、官方权重与卡牌数据。从仓库根目录执行。先在 CPU 环境准备输入，本轮用 Python 3.12.16 和 PyTorch 2.16.0+cpu 复验生成结果。以下目录均放在仓库外。

```sh
python scripts/prepare_pilot.py
D=../wild-exit
python scripts/wild_decks.py --out "$D"
python scripts/wild_init.py --init hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt --version wild-init-v1 --seed 42 --out "$D/init"
python scripts/wild_init.py --verify "$D/init"
```

在 GPU 环境使用相同源码、卡牌数据、官方权重和上一步生成的目录。为各次运行指定新目录。以下命令显式写出训练默认值，保留两次采样的并发配置。

```sh
D=../wild-exit
R="$D/run79"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 DOTNET_PROCESSOR_COUNT=10
dotnet build hearthpilot/exp -c Release
sha256sum hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt "$D/decks.json" "$D/init/"*.pt
python scripts/wild_rollout.py --init "$D/init/initial.pt" --decks "$D/decks.json" --first 7900001 --seeds 3 --workers 24 --device cuda --out "$R/a" --timeout 1800
python scripts/wild_exit.py --init "$D/init/initial.pt" --offline-dirs "$R/a" --out "$R/pilot" --version wild-exit-pilot --device cuda --batch-games 4 --epochs 1 --seed 42 --lr 1e-5
export DOTNET_ThreadPool_ForceMinWorkerThreads=60
python scripts/wild_rollout.py --init "$D/init/initial.pt" --decks "$D/decks.json" --first 7901496 --seeds 39 --workers 96 --device cuda --out "$R/b" --timeout 7200
python scripts/wild_exit.py --init "$D/init/initial.pt" --offline-dirs "$R/a" "$R/b" --out "$R/final" --version wild-exit-v1 --device cuda --batch-games 4 --epochs 1 --seed 42 --lr 1e-5
python scripts/wild_init.py --verify "$D/init"
sha256sum hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt "$D/init/"*.pt "$R/"[ab]/rollout-*.jsonl "$R/final/native/final.pt" "$R/final/candidate.pt"
```

复验应核对对局模式、输入牌表顺序、座次及组号、训练与验证局数、各构筑出场和重载推理。并发完成顺序、GPU 数值和序列化环境可能改变轨迹、指标与文件摘要。上述摘要用于核实本次实际产物。
