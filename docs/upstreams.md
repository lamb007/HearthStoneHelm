# 第三方源码与 Git 子模块

## 来源核对

主仓库通过 Git 子模块固定两个上游版本。下表记录首次迁移时的比对结果，当前锁定版本以 `git submodule status --cached` 为准。

| 子模块 | 上游及跟踪分支 | 迁移基线 | 用途 |
| --- | --- | --- | --- |
| `hearthpilot/` | [AmazingAmbudance/HearthPilot](https://github.com/AmazingAmbudance/HearthPilot) 的 `main` | `f417243` | 直接运行和打包。3,781 个文件中仅有一处 CUDA BF16 兼容修改，已移到主仓库的启动适配层 |
| `upstream/arriver/` | [donaldyip/hslegend-arriver](https://gitee.com/donaldyip/hslegend-arriver) 的 `develop` | `4d73db4`，标签 `v2026.12.14` | 提供上游比对基线。程序仍从主仓库的 `arriver/` 运行 |

本地 `arriver/` 有 188 个文件，与 Gitee 基线相比，135 个内容一致，46 个有修改，7 个为本地新增。直接替换会丢失平台适配和 HearthPilot 桥接等功能。README 提及的 HSArriver-Moyu 版本只有 18 个文件与本地同路径且内容一致，因此保留为参考来源。AutoHS 也只作为参考。

FasterStone 随 HearthPilot 一起更新，其中包含基于 SoloStone、SabberStone 和 HearthDb 的衍生代码。来源见 [HearthPilot NOTICE](../hearthpilot/NOTICE)。独立替换这些目录会覆盖上游已整合的规则和模拟器修改。Python、Node 和 .NET 包依赖继续由原有包管理工具管理。

## 首次克隆与日常更新

首次克隆加上 `--recurse-submodules`。已有工作区在拉取主仓库或切换分支后执行以下命令，恢复主仓库锁定的版本。

```sh
git submodule update --init --recursive
git submodule status
```

只需运行项目时，可仅初始化 `git submodule update --init hearthpilot`。模型权重仍按原来的环境向导安装。

## 升级 HearthPilot

```sh
git submodule update --init --remote hearthpilot
git diff --submodule=log -- hearthpilot
```

也可用 `uv run python scripts/update_pilot.py sync-upstream` 同步并重建 .NET 引擎，有权重时还会运行回放。若手工指定其他远程或本地克隆，提交前请确认该提交能从 `.gitmodules` 配置的远程获取。验证后用 `git add hearthpilot` 记录新版本。

## 合并 Arriver 更新

先保存本地改动。同步工具以主仓库暂存区的子模块提交为旧版本，以子模块工作区的 HEAD 为新版本。**预览和合并完成前，先不要暂存新指针。**

```sh
git submodule update --init --remote upstream/arriver
python scripts/sync_arriver.py
python scripts/sync_arriver.py --apply
git diff -- arriver
```

工具仅处理旧版上游与本地都跟踪的路径。预览会列出修改统计和检查完整上游差异的命令。新增文件需要单独评估，尤其要检查重命名和新增依赖。若补丁冲突，工具会停止，不写入部分补丁。此时按完整差异逐项合并，保留本地适配。

检查结果并运行 `uv run pytest -q` 后，用 `git add arriver upstream/arriver` 将集成修改和上游指针一起暂存，再提交到主仓库。
