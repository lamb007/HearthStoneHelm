# 在 Windows 使用狂野只读 AI 提示

## 开始对局

1. 按[Windows 安装与编译指南](build-windows.md)准备完整的 HearthPilot 运行环境。首次使用默认进入标准模式。
2. 关闭提示，选择 **HearthPilot → 狂野（只读）**。在「狂野套牌」中粘贴套牌代码并选中当前构筑。标准格式的套牌也能用于狂野对局。
3. [导入并启用狂野模型](wild-models.md)。专项模型需要对应的完整原码。切换套牌前先关闭提示。
4. 核对游戏日志路径，开启提示。自行切换游戏模式、排队、换牌和出牌。浮窗会给出换牌、出牌顺序、攻击目标、发现和斩杀建议。

## 能看到对局阶段，收不到推荐

对局阶段由日志监测器读取。生成建议还需要 HearthPilot 推理引擎。开启 **AI 提示** 后星舵会自动加载引擎，无需单独启动服务。

1. 若旧版显示 **.NET Worker 缺失** 或找不到 `Experiment.dll`，完全退出星舵，再打开 Windows 版 `1.3.0-rc.3` 或更新版本。默认工作目录会自动补齐引擎文件，保留原有套牌和狂野模型。
2. 若首页仍显示 **HearthPilot 推理引擎** 未就绪，先关闭 AI 提示，点警告右侧的 **环境配置**，或打开 **定时与系统 → 环境配置**。按缺项点击 **安装 HearthPilot 环境**。回到主界面后重新开启提示。标准权重与狂野模型分开检查。
3. 若已看到推荐，游戏内却没有浮窗，请切回炉石前台。若一直显示等待读取对局，请核对 **定时与系统** 里的日志目录，确认最新对局文件夹中的 `Power.log` 正在更新。

## 英雄皮肤与技能

从 `1.3.0-rc.4` 起，狂野只读提示会对照卡牌库，把双方皮肤中职业、原始费用、名称和效果文本都与基础技能相同的技能映射到引擎支持的基础技能。实际费用、能否使用和目标仍按当局日志判断。例如换用麦格尼皮肤后，仍可建议使用「全副武装！」，也能显示随从召唤成功后的追加攻击。升级技能和效果有差异的技能保留原始编号。

## 排查导入失败

主牌或备牌有未实现的卡牌时，检查清单中的卡名、Card ID、DBF ID 和状态。套牌能导入也可能在对局中遇到未实现的随机卡牌，此时请留意浮窗中的近似推演提示。详见[导入规则与推演边界](adr/0001-wild-advisor.md)。

## 检查卡牌与套牌支持情况

客户端、训练工具和模拟器使用构建版本 `260747`。升级卡牌库时，请同时核对[卡牌数据](https://api.hearthstonejson.com/v1/260747/zhCN/cards.json)、本地 `arriver/cards.json` 与模拟器的效果定义。卡牌文本和机制标签只能辅助定位效果，具体交互还需要行为测试。

在仓库根目录[准备 HearthPilot](upstreams.md)，使用 Python 3.12 和 .NET 10 SDK 运行以下命令。扫描无需模型或 GPU。

```sh
python scripts/wild_scan.py
python scripts/wild_scan.py --decks docs/kykz_info.md --priority 海盗战
python scripts/wild_scan.py --cards-only
python -m unittest discover -s tests -p test_wild_scan.py -v
```

默认输出至 `hearthpilot/data/wild/report/`。要检查[样本套牌](kykz_info.md)的原码导入、复制再导入及镜像对战，请执行 `python scripts/wild_verify.py --strict`。只检查指定套牌时可用 `python scripts/wild_verify.py 海盗战`。

套牌导入按可收藏英雄外观（`HERO_SKINS` 中的 `HERO`）的 DBF ID 识别职业。推演使用同职业基础英雄，原始代码保留外观。升级卡牌库后，在仓库根目录运行 `python -m scripts.generate_hero_skins` 重新生成 `hearthpilot/exp/DeckHeroes.cs`，将更新纳入 HearthPilot 补丁。运行 `python -m unittest discover -s tests -p test_hero_skins.py -v` 验证所有外观、弃牌术与非法构筑。

`diagnostics.json` 记录当前输入的逐套结果与汇总清单。手动导入与训练筛选共用 `hslegend.adapters.hearthpilot.diagnostics.diagnose({名称: 代码})`，可一次检查多套。只接受 `decks[名称].ok` 为真的套牌。`reason` 区分代码损坏、英雄识别失败、卡牌缺口和构筑错误。`missing` 按 DBF ID 汇总，保留中文状态、效果与受影响套牌。英雄识别失败时仍保留可解码的缺口。完整卡池覆盖率见 Markdown 和 CSV。

扫描按可收藏记录估算构筑覆盖率。排除英雄外观、隐藏核心和经典模式专用版本，并按 [260747 CardDefs.xml](https://api.hearthstonejson.com/v1/260747/CardDefs.xml) 中的 `BANNED_IN_WILD` 排除禁牌。升级时需同时核对版本、校验和、集合范围和禁牌标记。套牌检查独立于这个分母，包含代码中引用的模块等附加记录。导入器可能在首个错误处终止，扫描器仍逐项检查可解码的主牌与备牌。修复缺卡后还要重跑导入校验，才能确认其他构筑规则是否通过。

检查[随机卡池](wild-pools.md)及卡牌交互时，可运行 `python -m pytest tests/test_wild_pools.py tests/test_wild_deck_order.py`。

## 模型工具

如需自行准备模型，依次参考[套牌采集](wild-collection.md)、[自博弈](wild-selfplay.md)、[通用与专项训练](wild-training.md)、[配对评测](wild-evaluation.md)和[离线交付](wild-models.md)。
