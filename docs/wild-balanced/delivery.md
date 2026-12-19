# wild-exit-v2 离线试用与回滚

**建议维持现用版本。** 本批对冻结基准 wild-init-v1 取得 1,093 胜、1,115 负、0 平，模拟对战胜率 49.50%，配对 95% 区间 47.96%–51.05%。[两版均未达到推荐线](README.md)，未执行留出评测、退步复验或直接交手。本批仅供手动试用。

## 在 Windows 客户端核对版本

1. 从可信来源取得 `wild-exit-v2.hsm`（73,174,037 字节）。仓库不含权重。用 PowerShell 执行 `Get-FileHash .\wild-exit-v2.hsm -Algorithm SHA256`，与表中首行比对。不一致时暂停导入并核实来源。
2. 关闭只读提示，切到狂野模式，在「狂野模型 → 版本与回滚」点「导入模型包」。导入后原选择不变。核对通用模型 wild-exit-v2、包编号 `#160c2bd5`、卡牌构建 260747、训练 4,416 局。展开「训练信息与校验值」和「查看评测报告」，核对摘要及两版主测结论。包编号取自包内清单 SHA-256 的前八位。
3. 想试用时点「启用此版本」，选定通过校验的个人套牌，再开启只读 AI 提示。首次启动需要加载服务，建议在排队前开启。换牌与出牌由玩家操作。
4. 想恢复时关闭提示，点「回滚至上一版本」。若上一版为专项模型，先选匹配的套牌。首次使用没有上一版本时，可从列表另选可用版本。旧包缺失或损坏时，可[重新导入修复](../wild-models.md)。

| 核对对象 | SHA-256 |
|---|---|
| 本次交付的 `wild-exit-v2.hsm` | `2b404f5a2445eda2d2fb6a43a9d7cc2c78164a754fa86209ac27aff83901b8b1` |
| 包内 `model.pt` 与正式 `candidate.pt` | `d382c67fd1301f2633a7f1a75d4e7b8c2f6b18f4c0e12b05f0ba0f8f5df25cf8` |
| 狂野词表（19,923 项） | `8cb1c77b3021dafbbdc43a90022a7a9a8529e6e0a668eb0948b8fb319d97ac28` |
| [训练清单](training.json) | `25b5d191b4a675de4c550553dd2a726de2931816260405b89a29500c662dd68c` |
| [主测报告](evaluation/v2/main/report.json) | `db832d7a8a0b5adac2bb079f6199a37d85bd22b389fd652e54d71023c4db8486` |
| [正式判定](decision/decision.json) | `95e24eed48395920800078140fd730c5849826bf00684be02e5ce0764b78a7b4` |
| [本批版本报告](decision/v2.json) | `96a50399c8a1573817cc498ffd2dce594ee97fe49ee490ae31be7f30a1ab1185` |

新版包补充了两版主测的平均决策耗时和异常率，沿用相同权重及判定。主测耗时受 96 路并发负载影响，桌面提示延迟另见下表。

包内 `manifest.json` 的 `training` 与训练清单同名字段一致，`evaluation` 与本批版本报告内容一致。报告内的 `decision_sha256` 对应正式判定，`decision.versions.wild-exit-v2` 分别记录权重、训练清单及主测报告的摘要。已核对三个文件和词表，确认训练起点与评测基准相同。复算见[训练记录](training.md)和[从逐局结果复算判定](README.md#证据与复算)。

## 只读提示实测

在 Ubuntu 22.04.5、Core i9-13900H、Python 3.12.16、PyTorch 2.16.0+cpu、.NET SDK 10.0.405 上，使用 Windows 客户端接口、临时配置和真实 CPU 推理服务。两套牌均为标准格式，手动选择狂野对局模式和本次交付包。分段写入[自组战](../../tests/fixtures/wild_warrior.power.log)与[克苏恩德](../../tests/fixtures/standard_cthun_druid_match.power.log)的 Power.log 测试片段。

**日志来源与限制。** 克苏恩德片段随初版 `d111351` 入库，未找到原始对局或采集说明。自组战片段在 `042e679` 中由该样例改编，沿用相同时间线。两份片段不能作为两场独立的真实天梯记录。回放验证了真实推理服务能通过桌面接口对这些局面给出提示，尚未验证实际天梯日志中的完整对局还原、选项变化与提示延迟。

| 套牌 | 日志节点 | 提示与合法性核对 | 等待提示（毫秒） | 提示内计时（毫秒） |
|---|---|---|---:|---:|
| 自组战 | 起手 | 留 1、2，换 3，覆盖全部三个位置 | 9740 | 190 |
| 自组战 | 第 3 回合 | 打出 3 号位活体烈焰，手牌选项可用 | 1790 | 758 |
| 自组战 | 第 7 回合 | 两只 3 攻活体烈焰均可攻击对方英雄，6 点伤害足以斩杀剩余 5 点生命 | 211 | 34 |
| 自组战 | 发现 | 三选一，选 2 号位森金持盾卫士 | 317 | 79 |
| 自组战 | 分支选择 | 二选一，选 2 号位兽群领袖 | 318 | 45 |
| 克苏恩德 | 起手 | 留 2，换 1、3，无重复或越界 | 11088 | 290 |
| 克苏恩德 | 第 3 回合 | 打出 3 号位滑行者巨怪，手牌选项可用 | 1385 | 1150 |
| 克苏恩德 | 第 7 回合 | 发动克苏恩的仆从，对应第 4 个技能选项 | 1217 | 985 |
| 克苏恩德 | 发现 | 三选一，选 2 号位森金持盾卫士 | 325 | 108 |

表中记录新版包在其他验收任务并行时的一次回放。换牌从开启提示开始，含启动、校验与加载。其余从追加日志开始，直到桌面状态接口首次返回相应建议，每次查询间隔约 100 毫秒。右栏为提示文本所示的服务调用耗时。未测 Windows 真机的浮窗绘制或游戏交互。回放只核对当前选项、提示与延迟，不计入胜率，也不能验证整条未来路线。

补充评测报告前，同一权重单独回放得到相同的九条建议，两次启动到换牌分别用时 7364 和 7641 毫秒，后续提示等待 213–1425 毫秒。启动较慢，样本也少，不能推断一般机器的延迟分布。

克苏恩德片段中的卡名和构建 260747 的[卡牌库](../../arriver/cards.json)有差异。2 号位 `EDR_270` 在日志写作「野性成长」，提示显示「丰裕之角」。第 4 个技能 `BE_013t4` 写作「克苏恩的低语」，提示显示「克苏恩的仆从」。按 ID、位置和合法目标复核，两者均可选。保留原始测试片段。

## 切换、故障与标准回归

- 分别从[首批原包](../wild-exit/README.md)和已有专项模型 pirate-v1 开始。导入 v2 后仍选原版，手动启用 v2 后在新进程中仍选 v2，回滚恢复原版。切回标准后仍选防战。
- 损坏包、缺失权重、错误构建、词表不兼容、候选名或摘要错配、判定被修改均被拒绝，保留有效选择。回滚目标损坏或缺失时仍保留 v2，重新导入修复后可回滚。对方出现未知随从时标注近似推演，隐藏精确胜率，离场后恢复。
- 官方标准权重 r12a 摘要未变，CPU 重载通过。省略对局模式时，原生采样和双模型对战各成功 2 局，均无报错。标准克苏恩德回放完成换牌、两次出牌决策和发现。

## 复跑交付验收

在仓库根目录按[上游说明](../upstreams.md)准备补丁、项目 Python 环境及 .NET 10。安装官方标准权重，并按[训练说明](../wild-training.md)准备一个有效专项模型。下例将本批正式权重和收到的模型包放在同一目录。替换为实际路径。只有包时，可从已核对摘要的包中取出 `model.pt` 作为权重。

```sh
set -e
D=../delivery
export HELM_WILD_PT="$D/wild-exit-v2.pt"
export HELM_WILD_HSM="$D/wild-exit-v2.hsm"
export HELM_WILD_REPORT=docs/wild-balanced/decision/v2.json
export HELM_SPECIALIST_PT=runs/druid-v1.pt
export HELM_STANDARD_PT=hearthpilot/checkpoints/hearthpilot-r12a-eotv3-mild-18k.pt
export CUDA_VISIBLE_DEVICES=-1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
# 无图形桌面的 Linux 测试环境
export PYNPUT_BACKEND=dummy
sha256sum "$HELM_WILD_HSM" "$HELM_WILD_PT" "$HELM_WILD_REPORT" "$HELM_STANDARD_PT"
python -m pytest -qrs -s tests/test_wild_export.py::test_wild_advisor_replay
python -m pytest -qrs tests/test_wild_export.py -k 'not advisor_replay'
python -m pytest -qrs tests/test_wild_duel.py::test_default_duel_uses_standard_decks \
  tests/test_wild_rollout.py::test_default_rollout_reads_standard_decks \
  tests/test_wild_init.py tests/test_advisor_mode.py tests/test_match_advisor.py \
  tests/test_macos_port_and_pilot.py::test_real_mps_offline_power_log_replay
node --test frontend/tests/*.mjs
```

若只有正式权重，先用下列命令导出到新路径。ZIP 时间戳可能使重导出的整包摘要不同。测试会对比两个包内文件的字节，再用指定交付包进行导入与回放。加 `-s` 可查看每条提示与计时。另可按上面的客户端步骤，先启用首批原包再试用和回滚。

```sh
python scripts/wild_export.py --model "$HELM_WILD_PT" --report "$HELM_WILD_REPORT" --out "$HELM_WILD_HSM"
```
