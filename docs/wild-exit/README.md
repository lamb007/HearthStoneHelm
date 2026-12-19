# wild-exit-v1 狂野通用模型验收

**可以离线导入、手动启用和回滚。暂未证实模型变强。** 在全部 24 套训练套牌上，候选对训练前冻结的 wild-init-v1 取得 199 胜、201 负、0 平。400 局模拟对战胜率为 **49.75%**，200 组配对的 95% 区间为 **44.00%–55.50%**，覆盖 50%。现有证据无法确定提升或退化。玩家可以继续使用当前版本。独立留出套牌和真实天梯表现尚未验证。

后续已完成[均衡训练和桌面默认配置下的两版评测](../wild-balanced/README.md)，两版都未达到推荐线。首批原包仍附本页的 400 局报告。另见[原实验方案](improvement.md)和[本批手动试用说明](../wild-balanced/delivery.md)。

## 核对并选择版本

1. 从可信来源取得离线文件 `wild-exit-v1.hsm`（73,081,893 字节）。本轮未自动发布，仓库不含权重。用 PowerShell 执行 `Get-FileHash .\wild-exit-v1.hsm -Algorithm SHA256`，与下表首行核对。不一致时请先确认来源。
2. 在 Windows 客户端关闭只读提示，选择狂野模式，进入「狂野模型 → 版本与回滚」，点「导入模型包」。导入后仍保留当前选择。展开报告，确认版本为 wild-exit-v1、类型为通用、卡牌构建为 260747，评测对手和样本量与上文相符。
3. 若要试用，点「启用此版本」，选定已通过校验的个人套牌，再打开只读 AI 提示。换牌和出牌由玩家操作。
4. 若要恢复，关闭提示，点「回滚至上一版本」。若上一版本是专项模型，先选匹配的套牌。首次使用没有上一版本时，可以手动启用列表里的其他版本。损坏或不兼容的包会被拒绝，详见[模型修复和切换说明](../wild-models.md)。

| 核对对象 | SHA-256 |
|---|---|
| 本次交付的 `wild-exit-v1.hsm` | `ebab80a1168e6506c066787261165681f68468137a8316795d0b19371cc6a176` |
| 包内 `model.pt` 与正式 `candidate.pt` | `bded2451b29186f6230030ade1eb83d1d5d618b26ada37a102d82f29c8a01b09` |
| 19,923 项的狂野词表 | `8cb1c77b3021dafbbdc43a90022a7a9a8529e6e0a668eb0948b8fb319d97ac28` |
| 训练来源 wild-init-v1 与冻结基准 | `ca3829ec567d5f950278cafd29d837e7c7588f5a110d0fdf0c35044494f67ff2` |
| [原始评测报告](evaluation/report.json) | `1c541eabc084876d6f3596622293fc38d35f99c76c6ef5a296012dd8dd8ba30c` |

已将包内清单的模式、类型、版本、构建、词表摘要和完整训练记录与[正式训练清单](training.json)核对。包内评测与原始报告的 JSON 内容一致。报告的候选和基准摘要分别对应包内权重与训练来源。

## [#72](https://github.com/lamb007/HearthStoneHelm/issues/72) 验收记录

- **输入和 CPU 验证**　按[原码复验](../wild24/71.md)保留 9 个职业的 24 套牌及原顺序，排除缺卡且备牌不完整的霍格宇宙战。固定 HearthPilot `f417243`、构建 260747、black-empire。由官方 r12a 扩展词表，训练前独立冻结基准。[CPU 小样本](../wild-training.md)完成原生 Gumbel 采样、8 局离线 ExIt 更新和重载推理。已覆盖错误模式、构建、牌表、空分片、缺搜索记录及标准与狂野卡池隔离。
- **GPU 训练**　单卡 RTX 3080 Ti 12 GiB、Xeon Silver 4214R、12 核配额。采样 336 局，其中 304 局用于更新、32 局验证。全部 24 套分别以双方身份参训，共 22,984 个搜索策略目标。训练前后标准权重、初始模型与冻结副本各自的摘要不变。见[训练参数与复跑命令](training.md)、[逐套覆盖](training-coverage.csv)。
- **配对评测**　新种子 7800000–7800199，双方保留各自构筑并交换先后手。先手 96/200，后手 103/200。400 局全部有效，200 组全部完整，缺局、重复、超时和异常均为零。两个分母分别为全部有效局和完整配对数，配对平均胜率也为 49.75%。[评测记录](evaluation.md)提供逐局结果、分套牌统计、原生摘要和无需权重的离线复核命令。训练含预检及试跑耗时 896.712 秒，评测 866.508 秒，共用 **0.4898 / 24 GPU 小时**。
- **离线交付**　在 Linux 上使用临时配置和模型库测试 Windows 客户端接口。导入前选中海盗战专项模型 pirate-v1，导入后能查看报告，选择不变。手动启用后，新进程保留版本，能回滚到 pirate-v1。损坏包、不兼容词表、错误构建、候选名或权重摘要错配均被拒绝，原选择保留。未在 Windows 真机验证窗口交互。
- **只读 AI 提示**　用本次交付包和真实推理服务，先选自组战，再换成克苏恩德。两套牌均为标准格式，按狂野对局规则回放已有 `Power.log`。两次都显示 wild-exit-v1，均有换牌、第 3 回合出牌、第 7 回合和发现提示。自组战提示两次攻击对方英雄斩杀，克苏恩德第 3 回合建议打出 3 号位滑行者巨怪。切回标准后原有防战选择保留。回放只验证提示行为，不计入胜率。
- **回归**　交付前集成版本 `4c914a9` 使用 CPU 样本跑项目测试，170 项通过，818 个子测试通过，跳过 1 项 macOS Vision.framework。标准默认采样与双模型对战各完成 2 局。上游 `test_train_autostone.py` 和 `test_autostone_smoke.py --m2-unit-only` 通过。本次使用正式包分两次复验下列 41 项测试，全部通过，包括标准权重加载和标准克苏恩德回放。前端 10 项测试及构建通过。

另有一项上游标准训练回归结果随环境变化。在 Linux、Python 3.12、PyTorch 2.16.0+cpu 上，原有 `0160d64` 与集成版本的 `test_cpu_rollout_training_and_rpc` 均在 delta-ft 阶段失败，验证损失由约 1.067172 升至 1.067305。正式主机用 PyTorch 2.5.1+cu124 禁用 GPU 后，同一测试通过。原因未确定，保留原断言。复核可在 Release 构建后进入 `hearthpilot/exp` 运行 `CUDA_VISIBLE_DEVICES=-1 python -m unittest test_stage3_stage4.Stage3Stage4Tests.test_cpu_rollout_training_and_rpc`。

## 复验交付

按[训练说明](../wild-training.md)准备环境和一个可用的专项模型。以下命令在仓库根目录使用本次正式候选权重。重新训练的候选应使用对应的新评测报告。重新导出可能改变 ZIP 时间戳，从而改变整包摘要。设置 `HELM_WILD_HSM` 后，测试会对比重新导出的两个包内文件，并用指定的交付包运行导入和回放。

```sh
D=../wild-exit
export HELM_WILD_PT="$D/run79/final/candidate.pt"
export HELM_WILD_REPORT=docs/wild-exit/evaluation/report.json
export HELM_SPECIALIST_PT=../previous/pirate-v1.pt
export HELM_WILD_HSM="$D/wild-exit-v1.hsm"
# 已收到本次交付包时，直接核对并测试该文件，跳过导出命令。
python scripts/wild_export.py --model "$HELM_WILD_PT" --report "$HELM_WILD_REPORT" --out "$HELM_WILD_HSM"
sha256sum "$HELM_WILD_HSM" "$HELM_WILD_PT" "$HELM_WILD_REPORT"
python -m pytest -qrs tests/test_wild_export.py tests/test_wild_init.py tests/test_advisor_mode.py tests/test_match_advisor.py tests/test_macos_port_and_pilot.py::test_real_mps_offline_power_log_replay
(cd frontend && pnpm install --frozen-lockfile && node --test tests/*.mjs && pnpm build)
```
