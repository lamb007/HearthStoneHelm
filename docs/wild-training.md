# 狂野通用模型与专项模型训练

在仓库根目录应用 HearthPilot 补丁，按项目安装说明准备 .NET 10、Python 3.12、PyTorch、NumPy 和官方标准权重。训练读取固定版本 260747 的 `arriver/cards.json`，首次缺失时会下载并校验。离线运行前请备好该文件。

## 初始化原生 ExIt 训练的狂野通用模型

从官方 r12a 扩展词表，先固定训练前的基准。输出目录请放在仓库和客户端模型目录之外，文件系统须支持硬链接。

```sh
python scripts/wild_init.py --init hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt --version wild-init-v1 --seed 42 --out ../wild-run/start
python scripts/wild_init.py --verify ../wild-run/start
```

命令核对官方权重和构建 260747 的卡牌库，沿用下文的词表扩展方式。保留标准模型的所有原始索引和参数。初始模型尚未训练，元数据标记为 `wild.stage=initial`，不能作为已训练模型导入客户端。

- `initial.pt` 供原生自博弈和离线 ExIt 读取。候选权重另存到新目录。
- `baseline.pt` 是与初始文件逐字节相同的独立副本，仅供对战评测。
- `manifest.json` 记录版本、来源文件名、构建、种子、词表大小以及来源、词表和两份模型的 SHA-256。建议在训练前后运行 `--verify`，复查词表、权重及清单是否一致。

任一输出文件已存在时，初始化命令会退出并保留原文件。运行 `python -m pytest tests/test_wild_init.py` 可复验原始权重保留情况和两份模型的 CPU 推理。测试使用同一段狂野战士日志，分别启动只读提示服务并比较第三回合的合法建议。官方标准模型放在其他位置时请用 `HELM_STANDARD_PT` 指定。

## 原生离线 ExIt

[首轮 GPU 训练记录](wild-exit/training.md)列出全部 24 套牌的实际参训情况、候选模型校验值、资源消耗和复跑命令。查看[正式模型验收和回滚说明](wild-exit/README.md)可核对交付包、400 局评测结果与已知限制。

先按[模型搜索自博弈](wild-selfplay.md)采集种子 42 的海盗战与暗牧分片。保留初始化目录中的冻结副本和清单。用同一份初始权重训练，输出到新目录。

```sh
python scripts/wild_exit.py --init ../wild-run/start/initial.pt --offline-dirs ../wild-run/rollout-42 --out ../wild-run/exit-cpu --version wild-exit-cpu-v1 --device cpu --batch-games 1 --epochs 1 --lr 1e-5 --seed 42
python scripts/wild_init.py --verify ../wild-run/start
```

`--offline-dirs` 可接多个目录，每个目录保留采集时的一份清单和一个原生分片。各批次使用同一份有序牌表和互不重叠的种子。命令核对模型、词表、分片摘要、构建、对局模式，用原码导入器复验套牌，再按原生 `autostone-duel schedule_only=1` 排程逐局核对种子、座次、分组和双方的套牌名称与原码。多选决策必须保留完整搜索目标，旧启发式轨迹不适用。请勿在训练期间改写输入。

命令调用上游 `train_autostone.py exit --offline-dirs`，启用第 3 版回合结束特征掩码。参数 `--epochs` 对应上游 `--update-epochs`，`--seed` 控制训练随机性。用 `--device cuda` 可在支持 BF16 的 NVIDIA 设备训练。按完整对局组批，长对局显存需求更高。种子能被 10 整除的对局用于验证，至少需要一个用于更新权重的种子。

- `native/` 保留原生逐轮权重、`best.pt`、`final.pt` 与 `exit-log.jsonl`。脚本逐轮核对训练、验证局数及搜索样本数。
- `candidate.pt` 保留 `final.pt` 的全部参数，增加狂野模型元数据。脚本确认权重已更新，再用 CPU 重载，取首个训练对局的第一个多选决策检查合法建议。
- `manifest.json` 记录来源和候选校验值、耗时、推理结果与训练记录。`training.shards` 保存各批次的原始清单，`seeds` 包含训练与验证种子。`appearances` 统计训练双方出场次数，有验证局时另列 `val_appearances`，`decks` 只列实际训练的原码。`steps` 包含单选动作，`search_policy_steps` 只统计每轮用于策略更新的搜索目标。若原生搜索无法展开，返回完整搜索记录但访问次数为零，另计入 `fallback_steps`。上游只对胜方的这类动作使用记录的策略。兼容字段 `loss` 取末轮 `pg_loss`，所有原生指标见 `metrics`。

本机 CPU 小样本训练了 8 局、369 个步骤，原生日志确认 314 个搜索目标，验证集为 0 局。重载后在首局第 0 步建议第 1 号动作，均从零计数。这批数据只验证训练流程。复验时请使用实际采集的分片，各次采样的动作数量可能不同。

```sh
HELM_WILD_INITIAL=../wild-run/start/initial.pt HELM_WILD_ROLLOUT=../wild-run/rollout-42 python -m pytest tests/test_wild_exit.py tests/test_wild_train.py
python hearthpilot/exp/test_autostone_smoke.py --m2-unit-only
python -m pytest hearthpilot/exp/test_train_autostone.py hearthpilot/exp/test_stage3_stage4.py -k offline
```

## 24 套均衡自博弈与失败重试

[正式训练记录](wild-balanced/training.md)提供 wild-exit-v2 的逐局记录、清单摘要、四次中断与重采经过，以及无需权重的离线复核命令。

参考[首轮清单](wild-exit/training.md)核验官方权重、原有 `wild-init-v1` 初始与冻结文件、词表和首批候选。保留原文件，使用新目录。生成排程无需权重或 GPU。

```sh
D=../wild-run
R="$D/balanced"
python scripts/wild_decks.py --out "$D/inputs"
python scripts/wild_balanced.py plan --run "$R" --decks "$D/inputs/decks.json" --shard-seeds 56
```

`schedule.jsonl` 逐局列出原生排程的种子、主套牌座次、组号与双方名称，原码见同目录 `decks.json`。`plan.json` 记录分片边界、步长、摘要和训练出场数。前 552 个种子从 8200000 连续取到 8200551，后 56 个从 8200552 以步长 10 取到 8201102。两段分别分片，按上例共 11 片。每个种子打两个座次，每个座次采 4 组。原生训练器将种子能被 10 整除的 448 局用于验证。验证集的主套牌仅有 12 套，双方共 24 套，验证指标只用于监控训练。其余 4,416 局覆盖 552 种有向对阵，每种 8 局。

仅做 CPU 验证时，用另一个新目录执行 `plan` 并附加 `--smoke`。验证种子 8194480，更新种子 8195112、8195122，共 24 局。采集和训练时都指定 `--device cpu`。正式排程只接收 CUDA 分片。

```sh
INIT="$D/start/initial.pt"
python scripts/wild_balanced.py sample --run "$R" --init "$INIT" --device cuda --workers 96 --timeout 7200 --limit 1
python scripts/wild_balanced.py sample --run "$R" --init "$INIT" --device cuda --workers 96 --timeout 7200
```

`--limit 1` 只采一片新数据，可按吞吐量调整后续单片超时（秒）。在同一目录重跑 `sample` 时，会逐局复核已有分片，保留通过校验的文件。超时、缺局或损坏的分片移入 `failed/` 留存，再用相同种子重试。请勿同时对同一个目录运行多个采样或训练命令。

收齐后执行一次离线训练。命令会重新生成原生排程，拒绝清单不符、缺片、多片或轨迹与排程不符的输入，逐片检查沿用上文的离线 ExIt 流程。训练固定为一轮，每批 4 局，种子 42，学习率 1e-5。原生逐轮日志的 `optimizer_steps` 应为正式排程的 1,104 次，CPU 小样本为 4 次。

```sh
python scripts/wild_balanced.py train --run "$R" --init "$INIT" --device cuda --version wild-exit-v2 --out "$R/final"
python scripts/wild_init.py --verify "$D/start"
```

## 启发式自博弈训练的 CPU 验证

先按[狂野自博弈](wild-selfplay.md)生成训练和验证轨迹。下面的示例使用标准牌表参加狂野对局，保留防战用于推理检查。请使用新的输出文件。

```sh
python -c "import json,pathlib; d=json.loads(pathlib.Path('hearthpilot/exp/standard-decks-v3722.json').read_bytes()); pathlib.Path('train.json').write_text(json.dumps({k:d[k] for k in ('恩佐斯骑','主厨德')})); pathlib.Path('probe.json').write_text(json.dumps({'防战':d['防战']}))"
dotnet run --project hearthpilot/exp -c Release -- wild-selfplay decks=train.json first=42 seeds=1 out=runs/games.jsonl
dotnet run --project hearthpilot/exp -c Release -- wild-selfplay decks=probe.json first=42 seeds=1 out=runs/probe.jsonl
python scripts/wild_train.py --init hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt --games runs/games.jsonl --probe runs/probe.jsonl --device cpu --seed 42 --epochs 1 --batch-games 1 --lr 0.00001 --version cpu-v1 --out runs/cpu-v1.pt
```

训练器核对官方标准权重的 SHA-256、轨迹的对局模式、构建版本与特征宽度。旧词表和语义向量保持原顺序，按 Card ID 排序追加所有狂野可构筑扩展包的缺失记录，含衍生牌。总计从 11,084 条增加到 19,923 条。新增向量从零开始，模型依据双方选择的合法动作做行为克隆，按终局结果学习局面价值。训练集未出现的新卡没有单独学到的语义。

脚本在 CPU 重新加载并验证权重，取验证文件首局的第一个多选动作局面推理。省略 `--probe` 时取训练文件首局。输出 JSON 中的 `probe.step` 和 `probe.choice` 是从零起算的 Steps 和 Actions 下标，`win_probability` 是当前行动方的预测胜率。两局训练仅验证流程和合法动作，无法证明模型强度。运行 `python -m pytest tests/test_wild_train.py` 可复验。标准权重位于其他目录时，设置环境变量 `HELM_STANDARD_PT` 指向该文件。

输出沿用 AutoStone 的 `config`、`vocab`、`state_dict`，另有 `wild` 字段记录版本、兼容性、数据与来源文件摘要、训练牌表及参数。输出目录须支持硬链接，例如 NTFS。已有文件不会被替换。将训练结果保存在标准模型目录之外，避免标准模式自动检索到新权重。

## 手动增量训练和专项训练

`--resume` 指向已有狂野通用模型。每次运行继承权重与词表，重新创建优化器，只训练本次 `--games` 指定的数据。脚本检查模型结构、构建版本、词表与权重，再用 .NET 导入器复验这批对局中的套牌。请使用新的版本号和输出路径。

沿用上面的 CPU 示例，用另一组种子生成新数据。两个命令分别从 cpu-v1 生成通用模型与主厨德专项模型。将 `--specialist` 后面的值替换成你在自博弈文件中使用的完整套牌代码即可指定其他套牌。

```sh
dotnet run --project hearthpilot/exp -c Release -- wild-selfplay decks=train.json first=43 seeds=1 out=runs/more.jsonl
python scripts/wild_train.py --resume runs/cpu-v1.pt --games runs/more.jsonl --version cpu-v2 --out runs/cpu-v2.pt
python scripts/wild_train.py --resume runs/cpu-v1.pt --games runs/more.jsonl --specialist 'AAECAZICAt3YB6f3Bw71gQfXlwfIrgeqrwfWwAep2Af92QfK5wf87geF9gfl9gep+AeggQicgggAAA==' --version druid-v1 --out runs/druid-v1.pt
```

专项训练逐局按代码精确匹配先后手，仅学习使用该套牌一方的动作、回合结束和起手局面。镜像局学习双方，跳过无关对局。找不到匹配动作时退出。默认重新加载后检查首局匹配对局中该套牌的决策，`probe.step` 对应原始对局中的下标。另传 `--probe` 时依旧检查该文件首局。

新版本的 `wild.training` 包含直接来源的 `source_version` 和 `source_sha256`。本次训练的对局数、动作数和参赛套牌分别见 `games`、`steps`、`batch_decks`。评测留出套牌时应排除 `decks` 中所有套牌，其中包含上游狂野训练数据和专项训练中的对手。专项模型在 `wild.deck_code` 中单独标明适用套牌。

## NVIDIA CUDA

服务器需要 NVIDIA 显卡、匹配的驱动程序及启用 CUDA 的 PyTorch。在同一个 Python 环境检查设备，再运行训练。

```sh
python -c "import torch; print(torch.__version__, torch.version.cuda, [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])"
python scripts/wild_train.py --init hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt --games runs/games.jsonl --probe runs/probe.jsonl --device cuda --seed 42 --epochs 1 --batch-games 1 --lr 0.00001 --version cuda-v1 --out runs/cuda-v1.pt
```

没有可用 CUDA 设备时命令提示可用 CPU 及所需依赖并退出。此次验证环境仅有 CPU，未实测 GPU 训练。训练前逐局校验 JSONL 并记录文件偏移量，打乱顺序后按批读取，训练中不得改写数据文件。每个批次按整局组装张量，显存占用随最长对局和合法动作数量变化。

## 模型评测

按[狂野模型配对评测](wild-evaluation.md)使用固定集和独立留出集比较两个版本，保存 JSON 报告供导出时选用。

## 单独评测卡牌向量的变化

若完整微调后决策质量下降，可以在独立版本中只保留模型学到的卡牌向量偏移量（`card_delta.weight`）。命令会核对官方标准权重、狂野通用模型、扩展词表索引和训练牌表，恢复标准模型的共享网络并保留狂野卡牌偏移量。对照版本沿用来源模型的训练记录，记录中的 loss 只描述原训练过程。它的实际效果需[重新配对评测](wild-evaluation.md)，不得直接复用来源模型的评测报告。

```sh
python scripts/wild_card_transfer.py --init standard.pt --trained wild-260747-gpu-v1.pt --version wild-260747-cards-v2 --out wild-260747-cards-v2.pt
```
