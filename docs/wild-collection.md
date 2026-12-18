# 采集狂野训练套牌

在仓库根目录[准备 HearthPilot](upstreams.md) 后运行。需要 Python 3.12 和 .NET 10 SDK。命令只读输入来源，将结果写入指定目录，不读取或更新客户端的狂野套牌库。

```sh
python scripts/wild_collect.py --public --batch docs/kykz_info.md --out runs/collection
python scripts/wild_collect.py --batch docs/kykz_info.md --only 海盗战 --deck 防战 AAECAeP5AwzRngap9QbDgwe2lAfUlweEnQfQsgey2Afd8QeP9web9wfDiwgJhqAEjtQEx4cH/K8HsMEHnMIHxdcHlvcHh/wHAAA= --out runs/local
```

- `--public` 采集 [Hearthstone-Decks.net 狂野榜单](https://hearthstone-decks.net/wild-decks/) 当前一页及其套牌详情。可指定同站的其他 HTTPS 分类页，或离线 HTML 索引和相对链接的详情页，见[本地样本](../tests/fixtures/wild/index.html)。页面结构变化或链接不可用时查看报告。
- `--batch` 支持 UTF-8 JSON 名称到代码的映射以及与[扫描器](wild-advisor.md)相同的 Markdown 文件。`--deck` 后依次填写名称和代码。`--only` 按原始名称精确筛选。以上参数均可重复。省略 `--public` 可离线采集。
- 同一代码只校验一次，按手工、批量、公开的顺序采用首个名称，报告保留各个名称及来源。同名不同代码自动加序号。每次运行重新生成两个文件。合并旧结果时将旧 `train.json` 作为批量输入并指定新的输出目录，旧来源保留在旧报告内。

## 校验和输出

统一导入诊断通过后，每套牌使用狂野规则与自己对战，种子为 42，交换座次共两局。标准格式也可参加。每局默认最多 4000 步，可用 `--max-steps 1` 验证中止处理。超时、异常或未完成两局的套牌全部剔除。镜像对战只检查该种子下的模拟能否完成，无法验证所有卡牌交互。

- `report.json` 中的 `accepted` 和 `rejected` 列出通过名称和拒绝原因。`decks` 含详细错误、原始来源、主牌、备牌和缺口，`missing` 汇总缺失卡牌及影响范围。`source_errors` 列出来源和筛选错误。
- `train.json` 仅含通过校验的名称和代码。即使没有可用套牌也会写入空对象。来源或筛选错误时退出码为 1，仍保留其他来源的结果。仅有套牌被拒绝时退出码为 0，训练前确认文件非空。

将筛选出的套牌交给[狂野自博弈](wild-selfplay.md)，输出路径须为新文件。

```sh
dotnet run --project hearthpilot/exp -c Release -- wild-selfplay decks=runs/local/train.json first=42 seeds=1 out=runs/local/games.jsonl
python -m unittest discover -s tests -p test_wild_collect.py
```
