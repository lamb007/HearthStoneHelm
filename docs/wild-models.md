# 离线交付狂野模型

按[训练说明](wild-training.md)生成 CPU 验证用权重。在仓库根目录执行以下命令。输出须为新文件，所在目录须支持硬链接，如 NTFS。可省略 `--report runs/evaluation.json`，附带评测时 JSON 的 `candidate` 须与模型版本一致。

```sh
python scripts/wild_export.py --model runs/cpu-v1.pt --out runs/cpu-v1.hsm --report runs/evaluation.json
```

将 `.hsm` 文件复制到 Windows 电脑。模型包内的 `model.pt` 含权重、配置、词表和训练信息，`manifest.json` 含适用模式、卡牌构建版本、模型类型、训练信息、评测及校验值。模型包最大 128 MiB，说明文件最大 4 MiB。校验值用于识别文件损坏，请仅导入可信来源的模型包。

1. 关闭只读提示，切换到狂野模式，打开「狂野模型 → 导入与选择」。
2. 点击「导入模型包」选择 `.hsm`，检查版本、训练套牌、评测样本和结果。导入后原选择保持不变。
3. 点击「启用此版本」，选定个人套牌后再开启提示。专项模型须匹配套牌代码。模型保存在 `hearthpilot/data/wild/models/`，与标准权重分开。
4. 提示包损坏或缺件时重新复制原包。若版本或词表不兼容，使用匹配构建 260747 和格式 1 的训练程序重新生成模型。提示启动时重新校验选定权重，失败时暂停并提示原因。

用环境变量 `HELM_WILD_PT` 指向 CPU 训练输出，再执行 `python -m pytest tests/test_wild_export.py`，可验证导出、离线导入、启用及损坏包拒绝流程。
