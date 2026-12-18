# 狂野 CPU 自博弈

应用 HearthPilot 补丁后，在仓库根目录用 .NET 10 运行。两边均使用 FasterStone 的快速启发式策略，适合生成起步训练样本，无需模型或显卡。

```sh
dotnet run --project hearthpilot/exp -c Release -- wild-selfplay decks=docs/wild-run/pool.json first=42 seeds=1 out=runs/wild-42/games.jsonl
```

使用[采集命令](wild-collection.md)生成 `train.json`，或示例使用经校验的[训练牌表](wild-run/pool.json)。标准预设中的克苏恩术和兆示术含狂野禁牌背叛者高弗雷，因此不要直接把 52 套标准预设整体传给狂野自博弈。将 `decks` 换成自己的 UTF-8 JSON 文件即可指定套牌。键为套牌名，值为套牌代码。下面的标准套牌也能用于狂野对局。

```json
{
  "防战": "AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJhqAEjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA="
}
```

导入器按套牌格式校验构筑。全数通过后，从 `first` 起连续使用 `seeds` 个整数种子，按文件顺序和种子选出两套牌，每个种子交换先后手打两局。只有一套牌时双方使用相同套牌，同种子两局可能重复。默认 `workers=1`，可增加并发数，此时输出行顺序可变。`out` 必须是新文件。

每行记录一局完整的 AutoStone 轨迹。除双方可见信息、动作、事件与结果外，还记录 `MatchMode`（`wild`）、`CardBuild`（`260747`）、`Seed`、`Seat`（主套牌先手为 1，后手为 2）、`Primary`、`Opponent` 及各自的 `PrimaryCode`、`OpponentCode`。训练时按模式和版本筛选，旧版标准轨迹没有这两个字段。模型对战命令 `autostone-duel` 可用 `match_mode=wild` 和相同的 `decks` 文件选择狂野规则，默认仍为标准。

退出码 0 表示全部成功，1 表示部分或全部对局异常，2 表示参数、导入或文件错误。异常对局只在标准错误中给出种子、座次、套牌和原因，输出文件仅保留成功对局。可用 `max_steps=1` 复验强制中止，默认上限为 4000 次操作。运行下列离线测试需安装 PyTorch 和 NumPy，验证训练读取与编码、异常排除以及标准与狂野卡池隔离。

```sh
python -m unittest discover -s tests -p 'test_wild_selfplay.py'
python -m unittest discover -s tests -p 'test_wild_pools.py'
```

下一步可用生成的轨迹[训练狂野通用模型](wild-training.md)。
