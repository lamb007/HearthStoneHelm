# 第三方源码与 Git 子模块

## 来源核对

主仓库仅将 HearthPilot 作为 Git 子模块管理。下表记录首次迁移时的比对结果，当前锁定版本以 `git submodule status --cached` 为准。

| 子模块 | 上游及跟踪分支 | 迁移基线 | 用途 |
| --- | --- | --- | --- |
| `hearthpilot/` | [AmazingAmbudance/HearthPilot](https://github.com/AmazingAmbudance/HearthPilot) 的 `main` | `f417243` | 直接运行和打包。3,781 个文件中仅有一处 CUDA BF16 兼容修改，已移到主仓库的启动适配层 |

主仓库直接维护运行和打包所用的 `arriver/`。需要引入上游修复时，可单独克隆 [HSLegendArriver](https://gitee.com/donaldyip/hslegend-arriver)，按需合并改动。

首次比对时，本地 `arriver/` 有 188 个文件，与 Gitee 的 `v2026.12.14`（`4d73db4`）相比，135 个内容一致，46 个有修改，7 个为本地新增。直接替换会丢失平台适配和 HearthPilot 桥接等功能。README 提及的 HSArriver-Moyu 版本只有 18 个文件与本地同路径且内容一致，因此保留为参考来源。AutoHS 也只作为参考。

FasterStone 随 HearthPilot 一起更新，其中包含基于 SoloStone、SabberStone 和 HearthDb 的衍生代码。来源见 [HearthPilot NOTICE](../hearthpilot/NOTICE)。独立替换这些目录会覆盖上游已整合的规则和模拟器修改。Python、Node 和 .NET 包依赖继续由原有包管理工具管理。

## 首次克隆与日常更新

首次克隆加上 `--recurse-submodules`。已有工作区在拉取主仓库或切换分支后执行以下命令，恢复主仓库锁定的版本。

```sh
git submodule update --init --recursive
git submodule status
```

模型权重仍按原来的环境向导安装。

## 升级 HearthPilot

```sh
git submodule update --init --remote hearthpilot
git diff --submodule=log -- hearthpilot
```

也可用 `uv run python scripts/update_pilot.py sync-upstream` 同步并重建 .NET 引擎，有权重时还会运行回放。若手工指定其他远程或本地克隆，提交前请确认该提交能从 `.gitmodules` 配置的远程获取。验证后用 `git add hearthpilot` 记录新版本。

## 狂野模式的本地引擎修改

主仓库先应用 `patches/wild.patch`，再应用 `patches/lookahead.patch`。第一份保留历史评测使用的原始字节，第二份包含新的提示、离线搜索及诊断。新版本对战报告使用两份补丁按顺序拼接后的 SHA-256，不能混入历史评测。初始化子模块后，在仓库根目录运行 `python scripts/prepare_pilot.py`，再进行编译、测试、扫描或打包。重复执行不会重复应用。CI 和发布工作流会执行这一步。应用后 `git status` 会显示子模块含本地修改，无需提交子模块指针。

更新主仓库、切换分支或升级上游前，用旧版本的 `python scripts/prepare_pilot.py --undo` 撤销补丁。若有冲突，先保存个人改动。升级上游时需重新核对补丁、导入测试和模型兼容性。
