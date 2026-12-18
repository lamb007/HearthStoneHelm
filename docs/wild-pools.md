# 狂野对局规则与随机卡池

在仓库根目录应用 HearthPilot 补丁后，可用 .NET 10 运行一次离线验证。

```sh
python -m unittest discover -s tests -p test_wild_pools.py -v
```

验证使用标准格式的防战套牌和固定种子，交替创建标准、狂野对局，核对发现、随机生成、巨型随从的直接召唤限制以及只读局面的卡池。

导入对战的 Experiment 命令在 `--deck` 或 `--deck-list` 之前接受 `--match-mode wild`。默认使用标准规则。狂野对局允许双方使用不同格式的套牌，套牌的原始格式仍用于导入校验。自博弈通过 `ExperimentMeta.Load("black-empire", GenerationFormat.Wild)` 选用同一套规则。只读提示请求通过 `matchMode` 指定 `wild` 或 `standard`，派生的选择推演继承该设置。

运行时使用引擎内嵌的 260747 卡池，无需下载。升级版本时，先更新扫描器的版本、校验和及禁牌范围，再运行 `python -m scripts.wild_pools` 生成 `WildPool.xml.gz`，同步更新引擎的版本检查和补丁。生成器保留每个印刷版本的 DBF ID，排除三符文卡。引擎完成效果注册后再核对 Card ID、可收藏性和实现状态。显式指定“过去”的效果继续使用引擎原有的限定候选。
