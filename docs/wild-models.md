# 狂野模型导入、校验与回滚

## 在 Windows 导入

安装包和便携版均不附带狂野权重。若拿到模型压缩包，请先解压，保留 `Models` 文件夹和 `卡组代码.txt`。单个 `.hsm` 可直接导入，无需解压或放进安装目录。

模型包内的 `model.pt` 含权重、配置、词表和训练信息，`manifest.json` 含适用模式、卡牌构建版本、模型类型、训练信息、评测及校验值。如果解压后的 `Models` 目录中有 `SHA256SUMS`，可用 PowerShell 的 `Get-FileHash .\Models\*.hsm -Algorithm SHA256` 逐项核对。模型包最大 128 MiB，说明文件最大 4 MiB。校验值用于识别文件损坏，请仅导入可信来源的模型包。

1. 关闭只读提示，切换到狂野模式。在「狂野套牌」中导入并选中当前构筑。专项模型须使用对应原码。
2. 打开「狂野模型 → 版本与回滚」，点击「导入模型包」选择 `.hsm`。导入后原选择保持不变。
3. 核对版本名、包编号和适用套牌。通用模型可用于所有通过导入校验的个人套牌。若附有报告，可展开查看分套牌结果和推理耗时。
4. 点击「启用此版本」，确认当前套牌后开启提示。重启后保留现用版本与上一版本。关闭提示后可点「回滚至上一版本」恢复上次选择，或在列表中启用其他历史版本。每次启用、回滚及启动提示时都会重新校验权重。

原生评测摘要同时展示两种胜率。有效局胜率以全部有效局为分母，平局计入分母。配对平均胜率只统计交换先后手后两局均有效的种子，每组两局。区间显示「—」表示没有足够数据。旧版评测按完整配对的计分局展示胜率。小样本适合验证流程。判断泛化能力时请另测留出套牌，模拟结果不能直接推算天梯胜率。

模型保存在 `hearthpilot/data/wild/models/`，与标准权重分开。目标版本缺失、损坏或不兼容时，切换失败并保留原选择。可重新导入同一个包来修复缺件或损坏的本地副本。若版本或词表不兼容，使用匹配构建 260747 和格式 1 的训练程序重新生成模型。现用模型不可用时，需修复或手动选定其他版本。

## 从训练权重导出

按[训练说明](wild-training.md)生成 CPU 验证用权重。在仓库根目录执行以下命令。输出须为新文件，所在目录须支持硬链接，如 NTFS。可省略 `--report runs/eval.json`，附带评测时 JSON 的 `candidate` 须与模型版本一致。

```sh
python scripts/wild_export.py --model runs/cpu-v2.pt --out runs/cpu-v2.hsm --report runs/eval.json
```

原生离线 ExIt 使用 `wild_exit.py` 生成的 `candidate.pt`，附上 [双模型配对评测](wild-evaluation.md) 的 `report.json`。导出、导入和启用时都会核对报告的 `candidate` 和 `candidate_sha256`。原生报告还须匹配 `match_mode` 和 `card_build`。仅有统计结果的 `games.jsonl.summary.json` 缺少版本和校验值，无法用于交付。

```sh
python scripts/wild_export.py --model runs/exit/candidate.pt --report runs/duel/report.json --out runs/exit.hsm
sha256sum runs/exit.hsm
```

## 验证交付包

将环境变量 `HELM_WILD_PT`、`HELM_SPECIALIST_PT` 分别指向 CPU 训练的通用与专项模型，可选用 `HELM_WILD_REPORT` 指定与通用模型配套的[评测报告](wild-evaluation.md)。执行 `python -m pytest tests/test_wild_export.py` 验证导出、导入、切换、重启恢复、回滚和损坏包处理。

复验 ExIt 时，将 `HELM_WILD_PT` 指向候选权重、`HELM_WILD_REPORT` 指向原生对战报告，保留已知可用的 `HELM_SPECIALIST_PT` 作为上一版本。安装 .NET 10 后，可用 `HELM_WILD_HSM` 指向实际交付包，测试会核对重导出内容。测试还会在临时模型库里用自组战、克苏恩德的 `Power.log` 回放换牌、出牌、斩杀和发现提示。在 `frontend/` 运行 `node --test tests/*.mjs`（Node 24）可核对摘要中的分母、区间和缺失数据展示。
