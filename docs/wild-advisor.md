# 狂野只读提示设计

## Windows 使用入口

按[引擎准备步骤](upstreams.md)应用补丁并重新编译。主控台选择狂野只读模式，导入并选定套牌，再[导入和启用狂野模型](wild-models.md)。首次使用默认标准模式。游戏中的天梯切换、排队和操作由玩家完成。选择标准模式可以回到原有流程。

[当前扫描](wild-scan/current.md)中，6,506 个可构筑版本有 3,558 个标记已实现（54.7%）。[24 套目标](wild24/71.md)均可原码导入。全部样本通过 24/25，霍格宇宙战仍缺 [6 种主牌](wild-scan/current-gaps.csv)，三条备牌记录均属于奇利亚斯，未配置乐队经理备牌。历史对照见[首轮扫描](wild-scan/report.md)与[海盗战基线](wild-scan/baseline.md)。

训练者可依次查看[训练套牌采集](wild-collection.md)、[自博弈](wild-selfplay.md)、[通用与专项训练](wild-training.md)、[配对评测](wild-evaluation.md)和[模型交付](wild-models.md)。另见[本次 GPU 训练记录](wild-run/README.md)。

## 玩家流程

Windows 玩家在 HearthPilot 中选择狂野模式，手动导入套牌代码。狂野套牌库支持命名、查看、修改、删除、复制代码和选定当前套牌。切换模式应保留标准模式原有功能。

玩家自行进入对局。浮窗提供起手换牌、出牌顺序、攻击目标、发现与抉择、斩杀路线和局面胜率评估。近似推演时标明受影响卡牌与评估局限。

## 导入诊断

手动导入和训练牌表批量采集均记录未实现卡牌。清单包含卡名、Card ID、DBF ID、所属套牌、出现次数及实现状态。导入规则见[狂野只读提示决策](adr/0001-wild-advisor.md)，训练与部署见[模型训练决策](adr/0002-wild-model-training.md)。

## 卡牌数据核查

按 Card ID 对比 [HearthstoneJSON 260747 简体中文全量数据](https://api.hearthstonejson.com/v1/260747/zhCN/cards.json) 与核查时的 `arriver/cards.json`，两者各有 36,803 条记录，唯一字段差异为奥术封印（`BE_EVENT_106`）的费用，前者为 5，后者为 4。现已将客户端随附的 `arriver/cards.json` 更新到 260747，奥术封印费用为 5。

[卡牌字段](https://hearthstonejson.com/docs/cards.html)可用于定位卡牌、展示效果和识别机制。雷诺·杰克逊（`LOE_011`，DBF ID 2883）的机制标签为战吼，触发条件和治疗效果写在文本中。确认模拟器支持时仍需检查效果实现。

## 首个开发里程碑：扫描狂野卡牌支持率

客户端、训练和模拟器以构建版本 `260747` 为首版基准。本地缓存完整卡牌库，显式升级版本，避免运行时随 `latest` 变化。

1. 按该版本的狂野构筑范围统计卡牌，分别报告总体、各职业和各扩展包的支持率。全量资料还包含衍生物等记录，不能直接用作分母。
2. 在模拟器加载效果定义并完成重印卡映射后，检查每张卡的实现状态。区分资料缺失、引擎未收录和效果未实现，附上可查到的效果描述。引擎标记已实现只代表通过实现状态检查，效果正确性仍需行为测试验证。
3. 首批样本采用玩家提供的若干套主流狂野套牌代码。收到代码后逐套检查主牌和备牌，报告样本数量、套牌可用率及失败原因。收到代码前可独立完成卡牌扫描，套牌可用率标为“待提供样本”。
4. 优先补齐玩家指定的个人套牌，其余按缺失卡牌在主流套牌中的出现频率排序。补齐后重新校验受影响的套牌。

首版复用 FasterStone 现有的关键词处理、附魔解析和卡牌效果定义。缺失效果沿用现有方式补充实现和行为测试。暂缓开发从卡牌描述生成效果代码的工具，待扫描后根据缺失数量和重复效果类型再评估。

## M1 扫描结果与复跑

[扫描报告](wild-scan/report.md)包含职业、扩展包、逐套主牌和备牌缺口。[缺失清单](wild-scan/missing.csv)列出完整卡牌标识、效果描述和受影响套牌。首轮使用 [25 套样本](kykz_info.md)，未指定个人优先套牌，按受影响套牌数量排序。

在仓库根目录使用 Python 3.12 和 .NET 10 SDK，确保已初始化 HearthPilot 子模块。扫描无需安装模型、PyTorch 或 GPU 驱动。

```sh
python scripts/wild_scan.py
python scripts/wild_scan.py --decks docs/kykz_info.md --priority 海盗战
python scripts/wild_scan.py --cards-only
python -m unittest discover -s tests -p test_wild_scan.py -v
```

默认输出至 `hearthpilot/data/wild/report/`，每次运行更新该目录的报告。扫描原始 25 套样本时，报告还会列出排除霍格宇宙战后的 24 套结果。用[全量复验命令](wild24/71.md)检查手动导入、选定、复制再导入和镜像对战。更新仓库快照时保留首轮的 `report.md` 和 `missing.csv`。输入文件每套牌以 `###` 和唯一名称开头，代码单独占一行。`--priority` 可重复指定。客户端与命令行默认共用 `arriver/cards.json`，正常使用无需联网。也可用 `--cards` 指定原扫描缓存 `hearthpilot/data/wild/260747/cards.json` 等同版文件。缺失时下载固定版本，损坏时停止校验。执行 `python scripts/wild_scan.py --refresh-cards` 可显式重新获取，SHA-256 匹配后才替换原文件。镜像地址可由 `HS_JSON_URL` 指定，同样需要通过校验。升级版本时在 `arriver/card_data.py` 同步更新 `BUILD`、`SHA256` 后再刷新并提交数据。

套牌导入按可收藏英雄外观（`HERO_SKINS` 中的 `HERO`）的 DBF ID 识别职业。推演使用同职业基础英雄，原始代码保留外观。升级卡牌库后，在仓库根目录运行 `python -m scripts.generate_hero_skins` 重新生成 `hearthpilot/exp/DeckHeroes.cs`，将更新纳入 HearthPilot 补丁。运行 `python -m unittest discover -s tests -p test_hero_skins.py -v` 验证所有外观、弃牌术与非法构筑。

`diagnostics.json` 记录当前输入的逐套结果与汇总清单。手动导入与训练筛选共用 `hslegend.adapters.hearthpilot.diagnostics.diagnose({名称: 代码})`，可一次检查多套。只接受 `decks[名称].ok` 为真的套牌。`reason` 区分代码损坏、英雄识别失败、卡牌缺口和构筑错误。`missing` 按 DBF ID 汇总，保留中文状态、效果与受影响套牌。英雄识别失败时仍保留可解码的缺口。完整卡池覆盖率见 Markdown 和 CSV。

扫描按可收藏记录估算构筑覆盖率。排除英雄外观、隐藏核心和经典模式专用版本，并按 [260747 CardDefs.xml](https://api.hearthstonejson.com/v1/260747/CardDefs.xml) 中的 `BANNED_IN_WILD` 排除禁牌。升级时需同时核对版本、校验和、集合范围和禁牌标记。套牌检查独立于这个分母，包含代码中引用的模块等附加记录。导入器可能在首个错误处终止，扫描器仍逐项检查可解码的主牌与备牌。修复缺卡后还要重跑导入校验，才能确认其他构筑规则是否通过。

M1 使用与 AutoStoneAdvisor 相同的 `black-empire` 环境及原有导入器。卡牌标记和导入结果均不能证明实战效果完整。M1 时的空卡池现已由[狂野随机卡池](wild-pools.md)替代。

## 引擎验证

首次运行前按[子模块说明](upstreams.md)执行 `python scripts/prepare_pilot.py`。用 `python -m unittest discover -s tests -p test_wild_pools.py` 验证固定种子的狂野候选和标准隔离。

可选的历史随机池回放还需要 HearthPilot 未随附的 [SoloStone 快照和校验文件](https://github.com/KeyStarr/SoloStone/tree/e027d42cf2ab836a10ed2e6e57f9eba0f5fdf082/tests/goldens/pools)。将文件名以 `29ea5929` 开头的 XML 及其 `.sha256` 放在 `hearthpilot/fasterstone/tests/goldens/pools/`，核对 XML 的 SHA-256 为 `f4b528f0ab868fd10125f925a1b29e96a9a53f5281f7b293ea4aedf3945ceebb`。在 `hearthpilot/fasterstone` 下运行 `dotnet run --project tests/engine-proof -c Release -- --match-random-pools-only`。
