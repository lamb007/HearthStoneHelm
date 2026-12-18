# 狂野通用模型的留出套牌

本批用 12 套公开构筑检验新牌表上的模拟对战胜率。固定对手池为 [#73 的全部 24 套训练套牌](../../wild-exit/evaluation/decks.json)，每套留出套牌都与全部 24 个对手交手。每轮 288 组四局交叉对战，被评模型自己使用留出套牌的 576 局才计入其留出套牌胜率，平局也计入分母。禁止用这些牌表进行训练、开发选型或调参。

## 样本边界

2026-12-18 用 [wild_collect.py](../../../scripts/wild_collect.py) 的 `public_decks` 尝试采集 [Hearthstone-Decks.net 狂野榜单](https://hearthstone-decks.net/wild-decks/)第 1–8 页，成功读取前三页。另按以下次序归档恶魔猎手、萨满、战士、术士、猎人、牧师、圣骑士、德鲁伊、法师和潜行者的狂野分类首页。榜单会变动，[来源快照](sources.json) 保留每个条目的标题、原码和详情链接。[抓取失败清单](errors.json) 另列未读取的索引和详情页。

以下筛选只看来源、构筑与模拟可用性。页面标题中的战绩不参与筛选。

1. 以 `black-empire`、卡牌构建 260747 在狂野模式导入原码，检查主备牌、模块、所属主牌及禁牌。保留原码和原始卡号。比较构筑时用引擎的卡牌身份折叠重印版本，保留职业、数量和备牌归属，忽略顺序、名称及英雄外观。
2. 复算 [wild-exit-v1](../../wild-exit/training.json) 各分片的原生排程，按双方实际出场清单核对更新和验证计数。排除出现过的构筑和本批固定训练池。另排除仅备牌不同的变体及[以前评测过的留出套牌](../../wild-run/holdout.json)。
3. 逐套计算它与 24 套训练牌的最大主牌重合比例，优先选择重合比例低的构筑，比例相同按来源顺序。同一构筑只试一次。按来源标题里排位编号前的文字分组，每组最多取一套。沿用采集器的启发式镜像对战，种子 42、交换座次、每局最多 4,000 步。取最早完整通过的 12 个流派。只检验两局能否完成，不评价模型强弱。

归档 461 条，按页面条目计数，含重复来源。排除项包括 391 条缺牌、4 条训练构筑、2 条仅备牌不同、3 条已用于旧评测、6 条重复构筑、21 条同一流派、22 条名额已满。

| 流派与原始来源 | 主牌交集最大的训练构筑 | 共用张数 |
|---|---|---:|
| [Renathal Deios Druid](https://hearthstone-decks.net/renathal-deios-druid-335-legend-unknown-score-12-6/) | 40冠军德 | 23 / 40 |
| [Renathal C’thun Druid](https://hearthstone-decks.net/renathal-cthun-druid-494-legend-jazmazine-score-27-24/) | 40冠军德 | 32 / 40 |
| [Lynessa Libram Paladin](https://hearthstone-decks.net/lynessa-libram-paladin-164-legend-unknown-score-10-4/) | 圣契骑 | 24 / 30 |
| [Renathal Champions Druid](https://hearthstone-decks.net/renathal-champions-druid-58-legend-unknown-score-9-5/) | 40冠军德 | 33 / 40 |
| [Big Priest](https://hearthstone-decks.net/big-priest-97-legend-telly/) | 克苏恩牧 | 25 / 30 |
| [Elwynn Boar Warlock](https://hearthstone-decks.net/elwynn-boar-warlock-144-legend-unknown-score-15-6/) | 猪术 | 26 / 30 |
| [N’Zoth Rogue](https://hearthstone-decks.net/nzoth-rogue-435-legend-ataru56789/) | 恩佐斯贼 | 26 / 30 |
| [Big Quest Priest](https://hearthstone-decks.net/big-quest-priest-195-legend-unknown-score-30-24/) | 克苏恩牧 | 26 / 30 |
| [Rock ‘n’ Roll Warrior](https://hearthstone-decks.net/rock-n-roll-warrior-225-legend-unknown-score-13-8/) | 奥丁战 | 26 / 30 |
| [Illusionist Rogue](https://hearthstone-decks.net/illusionist-rogue-21-legend-aenima/) | 幻术贼 | 26 / 30 |
| [Igneous Odyn Warrior](https://hearthstone-decks.net/igneous-odyn-warrior-122-legend-unknown-score-11-6/) | 百甲战 | 27 / 30 |
| [Miracle Rogue](https://hearthstone-decks.net/miracle-rogue-22-legend-jun-score-137-58/) | 奇迹贼 | 27 / 30 |

表中交集按主牌卡牌身份计数，重复牌按双方较少的张数计，分母为留出套牌主牌数。模拟器尚未支持的卡牌会导致整套被拒，因而样本偏向已支持的构筑。本批覆盖 6 个职业，其中德鲁伊与潜行者合计 6 套。两套牌含乐队经理的备牌，其余没有备牌。最大主牌重合比例为 57.5%–90%，检验范围限于这些新构筑，不能据此推断新职业、新机制或真实天梯的表现。

## 封存与复核

[牌表](decks.json) 的 SHA-256 为 `f0a542d1023b8132b960cc976391ae542fe9f9f6b050e9119b74da52cabece7c`，[封存清单](manifest.json) 为 `9bebf613f5565201d82e7784bcc717770ef5f6ee075bf2140c677d7900ff3c89`。清单包含固定对手池和来源摘要、参评模型摘要、入选构筑身份、校验回合数和逐条排除原因。`excluded.index` 从零开始对应来源快照，缺牌详情为 DBF ID。

在仓库根目录[准备上游](../../upstreams.md)后，用新的输出目录复跑。省略两个权重参数可按已归档的记录离线重算，清单中的 `weights_verified` 为 `false`。带权重复验时要求基准及首批候选与原始记录一致。

```sh
H=docs/wild-balanced/holdout
python scripts/wild_holdout.py --sources "$H/sources.json" \
  --baseline "$INITDIR/baseline.pt" --v1 "$V1" --out runs/holdout
cmp "$H/decks.json" runs/holdout/decks.json
cmp "$H/manifest.json" runs/holdout/manifest.json
```

终测前需用 #88 的原始训练清单和最终权重再次核验。此步骤核对权重内的训练记录、均衡种子、两侧出场及原有封存内容。新模型如与留出集重叠，禁止自动换牌继续评测。

```sh
python scripts/wild_holdout.py --sources "$H/sources.json" --sealed "$H" \
  --baseline "$INITDIR/baseline.pt" --v1 "$V1" --v2 "$FINAL/candidate.pt" \
  --training "$FINAL/manifest.json" --out runs/holdout-final
```

退出码 1 表示不足 12 套，保留缺口报告，不生成牌表。训练记录缺失、摘要错配或封存复核失败时退出码为 2。仅以成功退出且包含两版候选和冻结基准摘要的最终复核清单进入终测。检查依赖已验证的训练记录，不会重新读取原始训练轨迹。
