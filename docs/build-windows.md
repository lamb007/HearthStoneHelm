# 在另一台 Windows 电脑上编译炉石星舵

只想运行客户端时，从[本仓库的发布页](https://github.com/lamb007/HearthStoneHelm/releases)下载 Windows x64 安装版或便携版。两个版本都需要联网完成首次环境配置。狂野模型包由玩家单独导入。

要复现发布版，请用 Git 克隆对应标签。GitHub 自动生成的源码压缩包缺少 HearthPilot 子模块内容。请使用新目录构建，避免把日常使用的配置、日志或权重带入安装包。

## 1. 准备工具

使用 Windows 10 或 11 x64，在 PowerShell 中操作。安装 Git、uv、.NET 10 SDK（10.0.402 或更高的 10.0.x）、Node.js 22 的近期补丁版和 pnpm 8。仅安装 .NET Runtime 无法编译引擎。uv 会按需下载 Python 3.12。打包无需 GPU、训练数据或模型。

可使用 [Git for Windows](https://git-scm.com/download/win)、[uv](https://docs.astral.sh/uv/getting-started/installation/)、[.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [Node.js 22 x64](https://nodejs.org/dist/latest-v22.x/) 的官方安装包或安装命令。

重新打开 PowerShell，再安装 pnpm 并检查环境。

```powershell
npm.cmd install --global pnpm@8.15.9
git --version
uv --version
dotnet --list-sdks
node --version
pnpm.cmd --version
```

## 2. 克隆与构建

以下命令从主分支构建。复现指定版本时，在 `clone` 后加上对应的 `--branch v1.3.0-rc.1`。优先选用短路径。命令里的 Git 配置只对本次操作生效。

```powershell
Set-Location $HOME
git -c core.autocrlf=false -c core.longpaths=true clone --recurse-submodules https://github.com/lamb007/HearthStoneHelm.git HelmBuild
Set-Location HelmBuild
git rev-parse HEAD
git submodule status
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

这里的执行策略只对新启动的 PowerShell 进程生效。它检查并应用仓库自带的狂野补丁，编译 Experiment 和 WildScan，按锁文件安装前端与桌面依赖，运行前端及 Windows 启动测试，再打包并检查后端文件、权限清单和校验值。任一构建命令失败时脚本停止。仅需目录版时，可把最后一行换成下面的命令。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -Unpacked
```

| 产物 | 用途 |
| --- | --- |
| `dist\win\HearthStoneHelm-Setup-*-win-x64.exe` | 安装版 |
| `dist\win\HearthStoneHelm-Portable-*-win-x64.exe` | 单文件便携启动器 |
| `dist\win\SHA256SUMS.txt` | 本次生成的两个程序的 SHA-256 |
| `desktop\release\win-unpacked\HearthStoneHelm.exe` | 目录版入口，复制时保留整个 win-unpacked 文件夹 |

`-Unpacked` 只生成最后一行的目录版。便携启动器也会在本机创建运行环境。不要从其他电脑复制 `.venv`、已安装的 SDK 或用户配置。

从 `1.3.0-rc.3` 起，Windows 安装版和便携版随包提供编译好的推理引擎和狂野套牌校验工具。两者的主程序集都叫 `Experiment.dll`，分别位于 `hearthpilot/exp` 和 `tools/WildScan` 下，不能互换。打包脚本对照本次构建检查两组文件，并对包内的推理引擎运行 `advisor-live-smoke`。启动时星舵会检查默认工作目录并补齐缺失或过期的文件。手动指定的独立源码目录仍由使用者自行编译。

## 3. 校验和首次运行

对本地构建，在仓库根目录运行下列命令。对发布页下载的版本，将所选程序与同一版本的 `SHA256SUMS.txt` 放在同一目录，进入该目录后跳过第一行。校验只针对已经下载的 Windows 程序。重新编译生成的文件可能因时间戳等因素与发布附件不同。

```powershell
Set-Location .\dist\win
$files = @(Get-ChildItem -File -Filter 'HearthStoneHelm-*-win-x64.exe')
if (-not $files.Count) { throw 'Missing Windows executable' }
$sums = Get-Content .\SHA256SUMS.txt
foreach ($file in $files) {
    $hash = (Get-FileHash $file.FullName -Algorithm SHA256).Hash
    if ("$hash  $($file.Name)" -notin $sums) { throw "SHA-256 mismatch $file" }
    Write-Host "OK $file"
}
```

1. 退出旧客户端。核对下载来源和校验值后打开程序。Windows 包未做发布者签名，启动时会申请管理员权限。
2. 在首次配置中安装完整 HearthPilot 环境，等 Python、PyTorch、.NET、模拟器和标准权重检查通过。仅配置盒子模式无法使用 HearthPilot 推理。
3. 若要复用试用模型，另行复制原机的 `Models\*.hsm` 和 `卡组代码.txt`。在 **HearthPilot → 狂野（只读）** 关闭提示，导入并选中对应原码，再从 **狂野模型 → 版本与回滚 → 导入模型包** 导入，核对版本并点击 **启用此版本**。专项模型要求牌表匹配。详见[模型管理](wild-models.md)。
4. 检查游戏日志路径，开启只读提示，自行进入对局。切换模型前关闭提示。模拟对战胜率不能直接推算天梯表现。

## 4. 开发验证和更新

回到仓库根目录。发布流程还会运行下面的 Python 回归测试。部分对战测试依赖另行准备的权重，缺失时会跳过。首次编译和完整回归可能耗时较长。

```powershell
Set-Location "$HOME\HelmBuild"
uv sync --python 3.12 --frozen --group pilot
uv run --no-sync python -m pytest -q
uv run --no-sync python scripts/env_bootstrap.py --probe-json
```

检查环境只输出状态。需要在源码目录补齐标准权重时，可运行 `uv run --no-project --python 3.12 python scripts/env_bootstrap.py --mirror official`。完成后用 `pnpm.cmd --dir desktop start` 启动源码版。

更新前确认子模块里没有自己额外修改的代码。补丁应用后，Git 报告 hearthpilot 有改动是预期行为。用旧版脚本撤销补丁，再更新主分支和子模块。

```powershell
uv run --no-project --python 3.12 python scripts/prepare_pilot.py --undo
git switch main
git pull --ff-only
git -c core.autocrlf=false submodule update --init --recursive
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1
```

## 常见问题

- **补丁冲突或版本不匹配**　用 `git ls-tree HEAD hearthpilot` 与 `git -C hearthpilot rev-parse HEAD` 对比提交号。旧补丁、换行转换及手改上游代码都会影响应用。保留原目录，按第 2 节重新克隆可排除这些因素。
- **Python 退出码 9009**　确认 `uv --version` 可用，执行 `uv python install 3.12` 后重新打开终端和客户端。
- **找不到 SDK**　用 `dotnet --version` 检查当前实际选中的 SDK。若安装了多个版本，确认本次构建选用 .NET 10 SDK。
- **打包时无法创建符号链接**　检查 Windows 开发者模式和当前账号的符号链接权限。修正后重新执行脚本。缺少权限清单的本地实验包不应作为发布附件。
- **下载失败**　检查访问 GitHub Releases、Python 包源、NuGet 和 npm 的网络。确认 pnpm 为 8.x，保留两个项目的锁文件。

## 维护者发布

在 GitHub Actions 的 **Release** 工作流选择目标提交所在的分支，填写全新版本标签。预发布请勾选 prerelease 并使用带后缀的标签。推送 `v*` 标签也会触发同一流程，二者选一即可。默认仅测试、构建和发布 Windows x64。若手动勾选 `include_macos`，才会额外构建 macOS arm64 并要求两端同时通过。工作流在发布前校验附件。带连字符的版本会标为预发布。发布后核对标签指向、附件列表和 SHA-256。
