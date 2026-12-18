# 狂野自博弈

## 原生模型搜索与离线 ExIt

按[训练说明](wild-training.md)准备官方权重、环境和 `../wild-run/start/initial.pt`。在仓库根目录为固定的 HearthPilot `f417243` 应用补丁并重新构建。下面从[24 套原码](wild-collection.md)中选出海盗战和暗牧，用 CPU 验证一个训练种子。

```sh
python scripts/prepare_pilot.py
dotnet build hearthpilot/exp -c Release
python scripts/wild_decks.py --out runs/wild24
python - <<'PY'
import json
from pathlib import Path

decks = json.loads(Path("runs/wild24/decks.json").read_bytes())
pair = {name: decks[name] for name in ("海盗战", "暗牧")}
Path("../wild-run/pair.json").write_text(json.dumps(pair, ensure_ascii=False), encoding="utf-8")
PY
python scripts/wild_rollout.py --init ../wild-run/start/initial.pt --decks ../wild-run/pair.json --first 42 --seeds 1 --workers 4 --device cpu --out ../wild-run/rollout-42
```

命令启动原生推理服务，双方使用同一个初始模型。调用 `autostone-rollout` 时显式传入 `match_mode=wild`、`opp_model=self` 和牌表，沿用狂野导入、禁牌和卡池规则。省略 `match_mode` 的原生调用仍使用标准模式。每个种子按原生调度交换座次，每个座次采样 4 次，合计 8 局。沿用上游 Gumbel 搜索的 `rollout_k=16`，有斩杀机会时引擎默认将预算提高到 `lethal_k=64`。实际访问次数可低于预算。

- `manifest.json` 记录模型版本和校验值、词表校验值、构建、模式、牌表与顺序、种子范围、计划与实际局数、异常数、用时和分片校验值。
- 只有所有对局完成且通过重读检查，才会生成 `rollout-42.jsonl`。每局保留双方原码、`Seat`、`GroupId`（0 至 3）、`Seed`、`ModelSha256` 和 `Winner`。原生离线 ExIt 用搜索动作的 `SearchVisits`、`SearchQ`、`RootValueLogit` 与采样模型的先验恢复策略目标。
- 输出目录必须是新目录。超时、异常或缺局时，命令以非零状态退出。查看标准错误与清单，不要将 `.partial` 改名交给训练器。默认采样超时为 3600 秒，可用 `--timeout` 调整。

正式采样使用 `--decks runs/wild24/decks.json --device cuda`。CUDA 启用 BF16 与上游快速采样，需支持这些功能的显卡及 PyTorch。每次选取独立的连续种子范围和新目录。原生训练器把能被 10 整除的种子留作验证，其余用于训练。单个种子的示例只用于检查流程。

设置 `HELM_WILD_INITIAL` 与 `HELM_STANDARD_PT` 分别指向初始狂野权重和官方标准权重后，运行 `python -m pytest -q tests/test_wild_rollout.py tests/test_wild_pools.py`，复验 CPU 采样、原生分片读取、强制超时、默认标准模式和卡池隔离。

## 快速启发式自博弈

这种轨迹缺少模型搜索目标，不能用于上面的离线 ExIt。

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
