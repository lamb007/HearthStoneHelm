# 狂野训练记录 · 260747

本次运行以官方标准模型 `hearthpilot-r12a-eotv3-mild-18k.pt` 为起点。用快速启发式策略模拟 12,288 局，17 局中止，剔除异常所在的整对后保留 6,127 对、12,254 局。86 套不同构筑各出场 188 至 544 次。出场次数按双方分别计数。

## 训练牌表及限制

- [第一组](pool.json)含 44 套标准预设和原样本中的狂野海盗战。标准预设也按狂野规则对战。
- [第二组](wpool.json)含同一套狂野海盗战和 41 套人工改构。选用中立随从替换部分相近费用的非传说牌，覆盖肉用僵尸、送葬者、卑劣的脏鼠、索瑞森大帝、奇利亚斯等狂野牌。清单保留完整代码。人工改构用于扩展模拟覆盖，不代表天梯主流牌表。
- [固定集](fixed.json)包含训练中的八套牌。[留出集](holdout.json)由七套独立改构与一套[公开海盗战](https://hearthstone-decks.net/wild-decks/warrior-wild-decks/other-warrior-decks-warrior-wild-decks/pirate-warrior-wild/)组成。留出集不含原版 52 套标准预设。评测会排除两个模型训练记录中出现的相同构筑。近似构筑仍可能共享大量卡牌。

## 复跑条件

自博弈使用集成分支的 `e4d398f` 引擎，已包含海盗战、雷纳索尔王子及乐队经理。后续合入的芬利、感知宝珠及黑暗低语目标修复会改变部分种子结果。每批使用 [wild-selfplay](../wild-selfplay.md)，指定 `first=批号×512`、`seeds=512`。同一种子交换先后手各一局。

|批号|牌表|并发数|
|---|---|---|
|100–103|pool.json|10|
|201–204|pool.json|12|
|300–303|wpool.json|10|

将同一种子的两个座次都成功完成的轨迹按种子、座次升序合并为 `paired.jsonl`。训练器先逐局验证再打乱顺序，按文件偏移读取批次。训练数据、模型包和服务器登录信息均不随源码提交。

使用 Python 3.12、PyTorch 2.5.1+cu124 和 RTX 3080 Ti 12 GB，运行以下命令。标准模型路径按实际情况调整。

```sh
python scripts/wild_train.py --init standard.pt --games paired.jsonl --device cuda --batch-games 8 --epochs 1 --seed 42 --lr 0.000003 --version wild-260747-gpu-v1 --out wild-260747-gpu-v1.pt
```

训练目标包括模仿自博弈动作及预测终局结果。模拟局数能反映采样规模，无法单独证明胜率提升。当前 25 套原始狂野样本仍只有一套完整通过导入，尤其缺少其他流派的实战验证。
