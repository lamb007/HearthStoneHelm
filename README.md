<div align="center">
  <img src="frontend/public/logo.png" alt="HearthStoneHelm Logo" width="112" height="112" />
  <h1>HearthStoneHelm · 炉石星舵</h1>
  <p><strong>面向 macOS Apple Silicon 和 Windows x64 的《炉石传说》决策与桌面客户端</strong></p>
  <p><strong>简体中文</strong> · <a href="README_EN.md">English</a></p>
  <p>
    <a href="https://github.com/xingbofeng/HearthStoneHelm/releases/latest"><img src="https://img.shields.io/github/v/release/xingbofeng/HearthStoneHelm?display_name=tag&label=Latest%20Release&color=16a34a" alt="Latest Release" /></a>
    <img src="https://img.shields.io/badge/Standard%20Ladder-Legend%20Proven%20%E5%B7%B2%E4%B8%8A%E4%BC%A0%E8%AF%B4-f59e0b" alt="Standard Ladder: Legend Proven" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue.svg" alt="License: AGPL-3.0" /></a>
    <img src="https://img.shields.io/badge/Platform-macOS%20arm64%20%26%20Windows%20x64-0f172a" alt="Platform: macOS arm64 & Windows x64" />
    <img src="https://img.shields.io/badge/Desktop-Electron%2034%20%2B%20Ant%20Design%205-2563eb" alt="Electron + Ant Design 5" />
    <img src="https://img.shields.io/badge/Engine-HearthPilot%20%2B%20Box%20DOM%2FOCR-ea580c" alt="HearthPilot + Box DOM/OCR" />
  </p>
  <p>
    <a href="https://github.com/xingbofeng/HearthStoneHelm/releases/latest"><strong>⬇️ 下载最新版客户端（GitHub Releases）</strong></a>
  </p>
</div>

---

> [!CAUTION]
> **免责声明 / Disclaimer（请务必阅读）**
>
> **本项目仅供个人技术学习、离线博弈 AI（神经搜索 / 强化学习）与桌面自动化工程交流研究使用，严禁用于任何商业用途、代练牟利或违反《炉石传说》及暴雪战网用户协议（EULA）的行为。**
>
> - 本项目完全基于公开日志解析与桌面交互技术构建，不修改、不注入、不破解游戏客户端内存或网络协议；
> - 在在线对局环境中使用任何第三方自动化工具均可能触发游戏官方风控机制并导致账号受限或封禁，**使用者须自行承担由此产生的一切风险与后果**，作者及贡献者不对任何直接或间接损失承担责任；
> - 如您不认同本声明，请立即停止下载、编译或使用本项目，并删除本地副本。

---

## 项目介绍

**HearthStoneHelm（炉石星舵）** 是一个将 **离线神经网络蒙特卡洛/束搜索推理层（HearthPilot）** 与 **高可靠实战状态机操作层（HSLegendArriver 原生移植与重构版）** 深度融合、同时保持**架构严格解耦**的双端《炉石传说》桌面客户端。现已完整支持 **macOS Apple Silicon（`arm64`）** 与 **Windows 10 / 11（`x64`）** 双平台，**双端均已通过标准天梯传说分段连续实机实战验证**；其中 Windows 端同时支持 **HearthPilot 本地模型**、**炉石盒子 DOM（9222 直读）** 与 **炉石盒子 OCR** 三种决策模式一键切换。

**HearthStoneHelm** 在 HearthPilot 模式下直接解析官方 `Power.log` / `Decks.log`，驱动 `.NET 10` 高速离线模拟器（`FasterStone`）与 `PyTorch` 策略-估值网络（macOS 启用 Apple Silicon `Metal MPS` 加速，Windows 支持 CPU/CUDA），在 Windows 盒子模式下完整承接上游 `HSLegendArriver` 的盒子直读 / OCR、区域校验校准与掉线守护能力，并通过标准化的 `DecisionEnginePort` 接口契约驱动原生操作层：

- **双端自适应浮窗（全自动挂机 / 只读 AI 提示）**：既可一键 **「开始挂机」** 全自动接管匹配、换牌、出牌与结算，也可切换 **「开启 AI 提示」** 纯只读模式。HearthPilot 模式下浮窗停靠在游戏左上角棋盘外安全区；Windows 盒子模式下自动停靠右上角，绝不遮挡左侧盒子推荐面板与场上随从。
- **开箱即用的桌面客户端与首次运行自动环境引导**：基于 **Electron + React 18 + Ant Design 5** 构建，支持亮色 / 暗色 / 跟随系统外观持久化切换（`Ctrl + Shift + L`）。首次启动自动在应用内检测操作层、HearthPilot 依赖与系统权限（缺失时自动跳转独立分步初始化向导），支持**清华大学 TUNA**、**中科大 USTC** 与**官方源**一键自动下载配置。
- **52 套标准天梯训练模型即选即用**：内置 `37.2.2` 版本 52 套主流标准卡组策略配置（支持一键复制套牌代码），自动归一化全职业异画英雄皮肤卡组码，实时展示完整回合推演动作链、备选分支与 AI 胜率评估。
- **完整保留并加固实战机制热修**：全量支持四大古神（克苏恩 / 恩佐斯 / 亚煞极 / 尤格-萨隆 40s 静默窗）四技能面板、13 张黑帝国 `2×2` 拼装面板、发现/抉择、**回溯时间线（基于神经网络胜率评估自动决策「维持/回溯」并完整同步 `GAME_RESET` 状态）**、指向型地标、手牌目标与术士裂隙、双侧敌方半场投放、风怒/超级风怒连击及 11–12 张手牌扇形坐标。
- **拟真人类交互（Humanization）与风控体系**：内置贝塞尔曲线变速轨迹、**开局自动发送「你好」问候表情**、回合初思考停顿、手牌扫视、端详敌方新随从、棋盘彩蛋互动，支持低胜率连续回合认输、特征卡组规则秒投与传说目标名次停机/控分。
- **7×24 无人值守自愈**：内置常驻守护看门狗（`Resident`）、闲置断线弹窗自动点击「重新连接」、游戏热更弹窗自动退出交由战网更新重拉、平衡补丁确认弹窗自动放行，以及自动配置无 `10MB` 大小上限的 `log.config` / `client.config`。

---

## 实机演示（标准天梯已上传说）

<div align="center">
  <img src="assets/demo_shaman.gif" alt="HearthStoneHelm 标准天梯传说分段实机全自动对局与浮窗演示" width="800" />
  <p><sub>macOS Apple Silicon 实机录制：已在标准天梯实战成功打上传说段位；演示为传说分段《克苏恩萨》自动出牌、古神四选一面板指向释放、双线攻击与左上角实时悬浮提示/日志窗</sub></p>
</div>

---

## 从源码开始

首次克隆请使用 `git clone --recurse-submodules <仓库地址>`。已有工作区在拉取更新后执行 `git submodule update --init --recursive`。详见[上游版本与同步流程](docs/upstreams.md)。 编译或运行前请执行 `python scripts/prepare_pilot.py` 应用狂野引擎补丁。

Windows 玩家可在主控台使用[狂野只读 AI 提示](docs/wild-advisor.md)。手动选择套牌和导入的狂野模型后，自行排队、换牌和操作。换版前可查看[狂野通用模型的评测结果与建议](docs/wild-balanced/README.md)。

## 平台兼容性与路线图

| 操作系统与硬件架构 | 当前支持状态 | 详细说明 |
| :--- | :--- | :--- |
| **macOS · Apple Silicon（M1 / M2 / M3 / M4，`arm64`）** | **✅ 已完整支持（实机验证）** | **当前正式支持平台**（建议 macOS 13 Ventura 及以上）。原生提供 `arm64` 客户端安装包、PyTorch `Metal MPS` GPU 加速推理、Quartz `CGWindowList` / `CGEvent` 原生输入与 `16:9` 居中坐标映射、Apple `Vision.framework` 视觉识别及战网断线/热更自愈。 |
| **macOS · Intel（`x86_64`）** | **⚠️ 未针对性适配与实测** | 缺少 Apple Silicon `MPS` 神经网络硬件加速（仅能退回 `CPU` 推理）且未提供 `x64` 预构建包，强烈建议使用 **M 系列芯片 Mac** 运行。 |
| **Windows 10 / 11（`x64`）** | **✅ 已完整支持（标准天梯实机验证）** | **正式支持平台**。安装包与便携版均内嵌 **`requireAdministrator`** 提权清单，双击自动弹出 UAC 以管理员身份运行；作战中枢支持 **HearthPilot / 盒子 DOM（9222 直读）/ 盒子 OCR** 三模式下拉切换，提供一键「启动盒子 / 校验区域 / 校准推荐区域 / 对齐 1920×1080」、盒子掉线/无响应自动重拉守护、右上角防遮挡浮窗及完整拟人化交互（开局「你好」表情、棋盘彩蛋、扫手牌与随从端详）。 |

### Windows 快速开始

1. **下载安装包**：前往 [GitHub Latest Release](https://github.com/xingbofeng/HearthStoneHelm/releases/latest) 下载 `HearthStoneHelm-Setup-*-win-x64.exe`（标准安装版）或 `HearthStoneHelm-Portable-*-win-x64.exe`（绿色便携版），双击后在 UAC 弹窗点击「是」以管理员身份启动（确保鼠标点击、全局急停 `Ctrl + Q` 与一键拉起炉石盒子全部正常生效）。
2. **首次环境向导**：在初始化向导中按需选择 **「仅安装盒子模式」**（轻量快速，无需 `.NET 10` / `PyTorch`）或 **「安装完整 HearthPilot 环境」**（支持清华 TUNA / 中科大 USTC / 官方源）。
3. **选择决策模式**：
   - **盒子 DOM（推荐 · 端口 `9222`）**：点击 **「启动盒子」** 一键带 `--remote-debugging-port=9222` 拉起网易炉石传说盒子，直接读取 CEF DOM 推荐文本（毫秒级、免 OCR）；支持 **「对齐 1920×1080」** 与 **「校验区域」**。
   - **盒子 OCR**：通过 PaddleOCR 读取左侧盒子「打法参考A」面板，内置 **「校验区域」**（实机暗红标题栏检测 + 16 项区域预览图）与 **「校准推荐区域」**（屏幕拖框校准，支持 4K / 150% DPI）。
   - **HearthPilot 本地模型**：直接读取 `Power.log` 本地推理，无需炉石盒子，支持自动操作与只读 AI 提示浮窗（默认 CPU，已有可用 CUDA 版 PyTorch 时可在「定时与系统」切换）。
4. **盒子掉线守护**：在「定时与系统」开启常驻守护后，若盒子在挂机期间闪退、无响应或 `9222` 调试端口断开，系统会自动终止异常进程、按当前模式重拉盒子并续跑挂机。

从源码启动与本地构建（Python 3.12 + pnpm 8）：

```powershell
py -3.12 scripts/env_bootstrap.py --box-only --mirror tuna  # 需要 HearthPilot 时去掉 --box-only
pnpm --dir frontend install --frozen-lockfile
pnpm --dir desktop install --frozen-lockfile
pnpm --dir desktop run build:web
pnpm --dir desktop start
```

Windows 安装包由 `make release-win`（或 `pnpm --dir desktop run dist:win`）生成；本地无符号链接权限时使用 `make build-win-local`（或 `pnpm --dir desktop run dist:win:local`），均会自动通过 `afterPack.cjs` 注入并校验 `requireAdministrator` 清单。

---

## 使用说明

### 1. 初次使用环境准备（支持自动下载与界面一键配置）

HearthPilot 模式依赖 **操作层 Python 环境** 与 **HearthPilot 策略推理层环境**。你**无需手动逐个折腾环境**——初次打开桌面客户端时，若检测到任一组件缺失，React 主界面会自动弹出 **「运行环境准备向导」**（8 秒倒计时自动安装，也可在主界面顶栏 **「环境向导」** 或 **「定时与系统」** 页随时点击 **「一键自动下载并配置全部环境」**）：

| 自动检测与安装组件 | 所属层级 | 自动完成内容 |
| :--- | :--- | :--- |
| **`uv` + 操作层 Python `3.12` 环境** | 操作层 (`pyproject.toml`) | 自动安装 `uv`、创建 `.venv` 并同步 `OpenCV`、`Pillow`、`PyObjC / Quartz`（macOS 原生窗口与输入依赖）等运行库 |
| **`HearthPilot` Python 推理依赖** | 推理层 (`hearthpilot/requirements.txt`) | 自动安装并校验 `PyTorch >= 2.3`（Apple Silicon 自动启用 `MPS` 加速）与 `NumPy` |
| **`.NET 10 SDK (>= 10.0.402)`** | 推理层 (`hearthpilot/fasterstone/global.json`) | 自动检测 `.NET 10.0.402+` SDK（`arm64`），未安装或版本过低时自动下载安装至 `~/.dotnet` |
| **`FasterStone` C# 模拟引擎** | 推理层 (`hearthpilot/exp/Experiment.csproj`) | 自动还原 NuGet 依赖、Release 编译 `Experiment.dll` 并执行 `advisor-live-smoke` 离线冒烟自检 |
| **策略估值网络权重 (`.pt`)** | 推理层 (`hearthpilot/checkpoints/`) | 若本地缺少权重，自动下载 `hearthpilot-r12a-eotv3-mild-18k.pt`（约 52 MB）并严格校验官方 `SHA-256` |
| **炉石客户端日志配置** | 游戏日志 (`log.config` / `client.config`) | 自动开启 `[Power]`、`[Decks]`、`[LoadingScreen]` 日志输出并解除 `10MB` 截断上限 |

#### 内置三大依赖下载镜像源（界面下拉即切）

- **清华大学开源软件镜像站（TUNA · 国内默认推荐）**：`https://pypi.tuna.tsinghua.edu.cn/simple` + 国内 NuGet / Release 加速通道（失败自动回退官方源）
- **中国科学技术大学开源镜像站（USTC）**：`https://pypi.mirrors.ustc.edu.cn/simple` + 国内 NuGet / Release 加速通道
- **官方镜像源（Official）**：`https://pypi.org/simple` + `api.nuget.org` + Microsoft `.NET` CDN + GitHub Releases

如果你更习惯命令行，也可以一行命令完成上述全套环境初始化：

```bash
# 国内清华源（默认）
python3 scripts/env_bootstrap.py --mirror tuna

# 国内中科大源
python3 scripts/env_bootstrap.py --mirror ustc

# 官方源
python3 scripts/env_bootstrap.py --mirror official
```

> **macOS 系统权限提示**：首次在 macOS 上运行前，请在 **「系统设置 → 隐私与安全性」** 中为 `炉石星舵 (HearthStoneHelm)` 开启 **「辅助功能」**（发送原生鼠标点击与拖拽）与 **「录屏与系统录音」**（窗口几何校准与弹窗识别），界面内亦提供「一键唤起 macOS 权限授权」按钮。

---

### 2. 启动与日常使用

#### 方式一：直接下载桌面客户端安装包（推荐 · macOS & Windows 双端）

- **前往 [GitHub Latest Release](https://github.com/xingbofeng/HearthStoneHelm/releases/latest) 下载最新版安装包**：
  - **macOS Apple Silicon**：下载 `HearthStoneHelm-*-arm64.dmg`（或 `*-arm64-mac.zip`），打开后将 **炉石星舵（`HearthStoneHelm.app`）** 拖入 `/Applications` 双击运行即可；
  - **Windows 10 / 11（x64）**：下载 `HearthStoneHelm-Setup-*-win-x64.exe`（安装版）或 `HearthStoneHelm-Portable-*-win-x64.exe`（便携版），双击并在 UAC 弹窗点击「是」以管理员身份启动。
- **源码直接启动客户端**：
  ```bash
  pnpm --dir desktop start
  ```

进入主界面 **「作战中枢」** 后仅需三步：
1. 在《炉石传说》客户端进入「传统对战 → 选择套牌」界面，选中你要使用的套牌（可直接点击界面套牌下拉框下方的 **「复制卡组代码」** 在游戏内一键导入）；
2. 在 **HearthStoneHelm** 顶栏按职业筛选并选中对应的训练策略（如 `海盗战`、`法力风暴法`、`傻龙战`、`克苏恩德` 等）；
3. 点击 **「开始挂机」** 即可一键开战（对局中途如需紧急接管鼠标，随时按跨平台统一全局热键 **`Ctrl + Q`**，或点击右上角 **「急停」** 立即中止一切动作；注意 macOS 下采用 `Ctrl + Q` 而非 `Cmd + Q`，避免误触系统强制退出前台游戏）。

#### 方式二：CLI 调试与构建打包

```bash
# 运行环境与系统权限一键自检
uv run python arriver/selfcheck.py

# 离线 Power.log 真实推理回放验证
uv run python scripts/replay_pilot.py

# 运行全套白盒与平台回归单元测试
uv run pytest -q

# 构建前端并打包 Apple Silicon macOS 客户端 (.app / .dmg / .zip)
pnpm --dir desktop run dist:mac
```

---

### 3. Electron 本地 `:8765` 进程自动托管与退出生命周期

**HearthStoneHelm** 客户端对本地 `:8765` Python 服务及 `.NET 10` / `PyTorch` 推理子进程树提供完整闭环托管：

1. **启动自动拉起与孤儿接管**：打开客户端自动探测 `arriver/log/ui_port.txt` 与 `127.0.0.1:8765..8768`（内置本地回环代理绕过规则，开启系统全局代理亦不白屏）；若后台未运行，自动静默拉起 `arriver/web_ui.py --no-browser`；若存在上次遗留实例则凭 `token` 自动接管。
2. **智能关窗防误触**：**挂机运行中**点击左上角红叉 `✕` 仅将窗口隐藏至 Dock 后台驻留，防止误杀正在进行的排位对局；**待机空闲时**点击红叉 `✕` 或按 **`Cmd + Q`** 即完整停机退出。
3. **三级退出零残留清理**：
   - **一级优雅停机**：依次调用 `POST /api/cancel` 与 `POST /api/serve/stop`，停止状态机线程并递归回收 `autostone_advisor_bridge.py` 与 `dotnet Experiment.dll` 推理子进程树（显式跳过炉石与战网客户端），清理 `log/ui_port.txt` 后自退；
   - **二级进程组兜底**：超时未退则对后端进程组执行 `SIGTERM -> SIGKILL` 强制回收；
   - **三级父进程存活看门狗**：后台绑定 `HEARTHSTONEHELM_PARENT_PID`，即便 Electron 主进程被 `kill -9` 强制结束，`:8765` 服务也会在 3 秒内自动自毁释放端口。

---

### 4. 上游策略模型与引擎热升级

`./hearthpilot/` 保持纯净上游目录结构，推理层与操作层完全解耦，升级模型无需重新打包客户端：

```bash
# 查看当前加载的模型检查点、推理设备（MPS/CPU）与 .NET Worker 状态
uv run python scripts/update_pilot.py status

# 一键切换并热验证新的上游 .pt 权重文件
uv run python scripts/update_pilot.py use /path/to/new-checkpoint.pt

# 同步上游 HearthPilot 最新源码并自动重编译 .NET 10 Experiment.dll
uv run python scripts/update_pilot.py sync-upstream
```

---

## 项目架构

阅读[项目模块与协作流程](docs/architecture.zh-CN.md)，了解各模块的职责，以及一场对局中游戏状态、决策和操作结果如何流转。

![HearthStoneHelm 系统架构](assets/architecture.zh-CN.png)

系统自上而下分为职责严格隔离的四层：

1. **桌面交互壳层（`desktop/` + `frontend/`）**：Electron 宿主与 React + Ant Design 5 双主题控制台，负责套牌选择与卡组码一键复制、实时决策链可视化、参数配置、多镜像源一键环境引导以及 `:8765` 后台进程树启停托管。
2. **策略推理层（`hearthpilot/` + `HearthPilotPlanner`）**：增量解析 `Power.log` 与 `Decks.log`，通过 `.NET 10 FasterStone` 离线模拟器枚举合法动作并执行 Gumbel / Beam EV 搜索，结合 `PyTorch` 策略估值网络输出最优动作序列、留牌方案、回溯时间线胜率评估与实时胜率。
3. **解耦接口契约与状态机操作层（`DecisionEnginePort` → `OperationLayer` / `FSM_action`）**：仅通过纯数据契约 `ProposedAction` / `SlotRef` 衔接推理层与操作层；操作层不耦合任何 PyTorch 或 .NET 代码，专注对局状态机流转、日志后置校验、特殊卡牌机制热修、真人化轨迹与常驻看门狗。
4. **跨平台系统适配层（`arriver/src/hslegend/adapters/platform/`）**：当前完整实现 Apple Silicon macOS 原生驱动（Quartz `CGWindowList`、`CGEvent` 原生拖拽、`16:9` 居中窗口映射、`mss` Retina 抓图、Apple `Vision.framework` 视觉识别、战网自动重连与热更重启），Windows 使用 Win32 窗口和输入驱动。

---

## 目录结构与上游对齐说明

HearthPilot 直接使用上游子模块。主仓库直接维护 `arriver/`，包括跨平台适配和决策桥接。

```text
HearthStoneHelm/
├── README.md / README_EN.md       # 中英文双语项目文档
├── Makefile                       # 本地 macOS（固定签名）/ 远端 CI 发布 / Windows 统一构建与测试入口
├── LICENSE                        # AGPL-3.0 开源协议
├── pyproject.toml / uv.lock       # 统一 Python 3.12 包与依赖清单
├── assets/                        # 品牌图标与中英文亮色系统架构图
│
├── desktop/                       # ★ [自研 · 桌面宿主层] Electron 客户端壳（支持 Apple Silicon macOS 与 Windows 打包）
│   ├── main.cjs / preload.cjs     #   :8765 进程树自动拉起、三级零残留退出清理、主题持久化与全局菜单
│   ├── match-overlay.cjs          #   双端自适应鼠标穿透浮窗（HearthPilot 左上角 / Windows 盒子模式右上角）
│   ├── afterPack.cjs              #   双端打包钩子（macOS 固定证书签名 / Windows 自动注入 requireAdministrator 与图标）
│   └── web-dist/ & splash.html    #   内嵌 React + Ant Design 5 渲染包（首次启动缺权限或依赖直接进入 3 步新手引导）
│
├── frontend/                      # ★ [自研 · 前端界面层] React 18 + TypeScript + Ant Design 5
│   └── src/components/            #   亮/暗双主题作战中枢（操作/只读双模式）、对局浮窗、3 步新手引导、风控/真人化/定时面板
│
├── scripts/                       # ★ [自研 · 环境与模型运维脚本]
│   ├── env_bootstrap.py           #   操作层 + HearthPilot 六阶段一键下载配置器（清华 / 中科大 / 官方源）
│   ├── update_pilot.py            #   上游 HearthPilot 模型权重热切换与源码同步编译脚本
│   └── replay_pilot.py            #   离线 Power.log -> HearthPilot -> 操作层端到端回放验证工具
│
├── hearthpilot/                   # Git submodule · AmazingAmbudance/HearthPilot
│   ├── client/                    #   [上游] Power.log / Decks.log 增量状态解析器与炉石日志配置器
│   ├── exp/                       #   [上游] AutoStoneNet PyTorch 策略估值推理桥与 52 套标准卡组库
│   ├── fasterstone/               #   [上游] .NET 10 高速离线炉石规则模拟与搜索引擎 (SabberStoneCore + HsSim)
│   ├── checkpoints/               #   [上游权重] 神经网络模型检查点 (.pt) 与 SHA256SUMS.txt
│   └── requirements.txt           #   [上游] HearthPilot 推理层 Python 依赖清单
│
├── arriver/                       # 本地集成版，包含平台适配与决策桥接
│   ├── FSM_action.py              #   [上游基座 + 平台钩子] 对局有限状态机主循环（保持原始相对路径，便于 git diff 合并上游热修）
│   ├── web_ui.py / hsctl.py       #   [上游基座 + 接口扩展] 本地 :8765 HTTP API 服务、常驻看门狗与 CLI 控制端
│   ├── click.py / manual_controller.py / battle_entry.py / log_op.py / log_state.py ...
│   ├── calibrate_roi.py / region_overlay.py / screen_regions.py # Windows 盒子区域校验、暗红标题栏检测与 15 项屏幕拖框校准
│   ├── src/box_api/ & src/capture/#   Windows 炉石盒子拉起器、健康检查、9222 CEF DOM 直读与桌面截图采集
│   ├── constants/ & fsm_runtime/  #   [上游基座] 棋盘坐标几何常量、投降检测与回合运行时子模块
│   ├── cards.json & rules/        #   [上游基座] 炉石卡牌元数据表与特征投降规则
│   └── src/hslegend/              #   六边形解耦架构核心包
│       ├── domain/ & application/ #   [上游基座] 领域动作契约 (ProposedAction) 与日志后置确认流 (RecommendationFlow)
│       └── adapters/
│           ├── legacy/ & arriving/#   [上游基座] 古神 / 拼装 / 发现 / 回溯 / 地标等实战动作映射与热修
│           ├── hearthpilot/       #   ★ [自研 · 策略解耦桥接层] HearthPilotPlanner（实现 DecisionEnginePort 接口契约）
│           └── platform/          #   ★ [自研 · 系统适配层] Apple Silicon macOS 原生驱动（Quartz / 16:9 映射 / Vision OCR / 战网自愈）与 Windows Win32 适配
│
└── tests/                         # ★ [自研 · 白盒回归测试层]
    ├── fixtures/                  #   真实标准天梯 Power.log 对局回放夹具
    ├── test_macos_port_and_pilot.py # macOS 坐标映射、特殊机制（古神/拼装/发现/回溯）协议与推理回放全套单测
    └── test_windows_modes.py      #   Windows 三模式切换、盒子拉起/重启、面板检测与掉线守护回归单测
```

> **上游同步指南**：
> - **升级推理层（`HearthPilot`）**：`hearthpilot/` 未掺入任何操作层代码，可直接执行 `uv run python scripts/update_pilot.py sync-upstream` 或替换 `hearthpilot/checkpoints/*.pt`。

---

## 开发与构建

本项目通过根目录 [`Makefile`](Makefile) 统一管理**本地开发调试、本地 macOS 固定签名打包、远端 CI 流水线发布以及 Windows 端构建**，将本地证书与远端发布证书严格隔离。

### 1. 开发前提

- **Python / 后端**：[uv](https://docs.astral.sh/uv/)（自动托管 Python 3.12 与 `.venv`）、`.NET 10 SDK (>= 10.0.402)`
- **前端 / 桌面端**：Node.js 20+ 与 `pnpm`（首次拉库分别执行 `pnpm --dir frontend install` 与 `pnpm --dir desktop install`）

### 2. 常用 `Makefile` 命令

| 分类 | 命令 | 说明 |
| :--- | :--- | :--- |
| **测试与校验** | `make test` | 运行全部 Python 单测（`test-py`）+ 前端浮窗单测（`test-fe`）+ 前端构建检查（`web`） |
| **测试与校验** | `make test-py` / `make test-fe` | 分别运行 Python 回归单测与 `frontend/tests/matchOverlay.test.mjs` |
| **测试与校验** | `make web` | 编译 `frontend/` 并同步产物到 `desktop/web-dist/` |
| **测试与校验** | `make signing-info` | 查看本机检测到的开发证书、当前发布签名配置以及 `/Applications/HearthStoneHelm.app` 的真实签名与 Designated Requirement |
| **本地 macOS** | `make build-mac-local` | 使用本机 `Apple Development` 固定签名快速打包 `.app`（跳过 DMG 压缩，适合高频本地迭代） |
| **本地 macOS** | `make install-mac` | 本地固定签名打包 + `ditto` 安装到 `/Applications/HearthStoneHelm.app` 并执行 `codesign --verify --deep --strict` |
| **本地 macOS** | `make run-mac` | 执行 `install-mac` 并直接启动炉石星舵客户端 |
| **本地 macOS** | `make dmg-mac-local` | 本地固定签名打包 `.dmg` + `.zip` 并生成 `dist/mac/SHA256SUMS.txt` |
| **本地 macOS** | `make reset-mac-tcc` | 一键重置本机 `com.hearthstonehelm.desktop` 的辅助功能 / 屏幕录制 / AppleEvents 权限（用于测试新用户 3 步引导链路） |
| **远端 CI macOS** | `make release-mac` | 强制使用 `RELEASE_CODE_SIGN_IDENTITY`（可选 `RELEASE_KEYCHAIN_PATH` 指定 CI 临时钥匙串）打发布版 DMG/ZIP + 校验和到 `dist/mac/` |
| **远端 CI macOS** | `make ci-mac` | CI 流水线入口：先跑全部单测，再执行 `release-mac` |
| **本地 Windows** | `make pack-win-local` | 快速打包本地 Windows 解压版（`desktop/release/win-unpacked/`）并校验 `requireAdministrator` 清单 |
| **本地 Windows** | `make build-win-local` | 本地免符号链接权限打包 Windows NSIS 安装包与 Portable 便携版，并校验 UAC 清单 |
| **本地 Windows** | `make run-win` | 执行 `pack-win-local` 并通过 Explorer 触发 UAC 以管理员身份启动 `HearthStoneHelm.exe` |
| **本地 Windows** | `make verify-win-manifest` | 校验已构建的 Windows EXE 是否内嵌 `requireAdministrator` 提权清单 |
| **远端 CI Windows** | `make release-win` / `make ci-win` | 跑全套单测、打包 Windows Setup/Portable `.exe`、校验 UAC 清单并生成 `dist/win/SHA256SUMS.txt` |
| **清理** | `make clean` | 清理 `frontend/dist`、`desktop/web-dist`、`desktop/release` 与 `dist/` |

### 3. macOS 固定签名与权限持久化机制

macOS 会将 **辅助功能（Accessibility）** 与 **屏幕录制（Screen Recording）** 权限绑定到应用的签名标识：

- **为什么本地不能只用临时签名（ad-hoc `-`）**：ad-hoc 签名每次重打包都会生成新的 `CDHash`，导致系统设置里旧的蓝色开关失效、每次改代码重装都要重新删掉再授权。
- **本地开发自动固定签名**：[`desktop/afterPack.cjs`](desktop/afterPack.cjs) 与 [`Makefile`](Makefile) 会自动从本机钥匙串识别 `Apple Development` 证书进行深层签名，使 Designated Requirement 稳定绑定在 `com.hearthstonehelm.desktop + 证书主题`，**首次授权后后续无限次 `make install-mac` / `make run-mac` 均不会掉权限**（若贡献者机器无 Apple 证书则自动回退 ad-hoc）。
- **远端 CI 发布隔离**：`make release-mac` / `make ci-mac` 默认禁止 ad-hoc 签名，通过环境变量传入发布证书与临时钥匙串（使用 `Developer ID Application:` 时自动开启 `--options runtime --timestamp`）：

```bash
# 远端 CI 正式签名打包示例（支持 .env.local 或 CI Secrets 注入）
RELEASE_CODE_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
RELEASE_KEYCHAIN_PATH="$RUNNER_TEMP/build.keychain-db" \
make ci-mac

# CI 无签名预览构建（显式放行 ad-hoc）
ALLOW_ADHOC_RELEASE=1 make ci-mac
```

### 4. 前后端热更新开发模式

日常调试前端页面或后端接口时，无需每次打包 `.app`：

```bash
# 终端 1：启动本地 :8765 后端服务
uv run python arriver/web_ui.py --no-browser

# 终端 2：启动 Vite 前端热更新（或直接 pnpm --dir desktop start 联调 Electron）
pnpm --dir frontend run dev
```

---

## 参考项目及参考版本

| 参考项目 | 仓库链接 | 参考版本 / Tag / Commit ID | 在本项目中的角色与参考内容 |
| :--- | :--- | :--- | :--- |
| **HearthPilot** | [AmazingAmbudance/HearthPilot](https://github.com/AmazingAmbudance/HearthPilot) | Commit `f417243` · Release `V6` · Patch `37.2.2` Build `260747`<br/>权重 `hearthpilot-r12a-eotv3-mild-18k.pt` | 核心策略与神经搜索推理层（`.NET 10` 搜索服务、`AutoStoneNet` 策略估值网络、52 套标准牌组及 `Power.log` 状态追踪器） |
| **HSLegendArriver（Arriver 原版）** | [donaldyip/hslegend-arriver（Gitee）](https://gitee.com/donaldyip/hslegend-arriver) | 上游基线 `v2026.10.24` · Commit `53919aa` | Arriver 操作层的原始上游，提供对局状态机与盒子推荐驱动的操作流程 |
| **HSArriver-Moyu** | [tomoe1-1/HSArriver-Moyu](https://github.com/tomoe1-1/HSArriver-Moyu) | Tag `v2026.11.10` · Commit `4a8ced1` | 基于 HSLegendArriver 的衍生项目，提供日志后置条件确认、古神/拼装/发现/回溯修复、鼠标轨迹、认输规则与常驻守护等参考 |
| **AutoHS** | [learnerLj/AutoHS](https://github.com/learnerLj/AutoHS)<br/>[Yiyuan-Dong/AutoHS](https://github.com/Yiyuan-Dong/AutoHS) | Commit `3becbf3` (`learnerLj/AutoHS`) | 早期状态机脉络与 macOS 平台底层适配参考（Quartz 窗口探测、`16:9` 居中坐标映射、Unity `LeftMouseDragged` 拖拽兼容与 Apple Vision OCR 方案） |
| **FasterStone / SoloStone** | [KeyStarr/SoloStone](https://github.com/KeyStarr/SoloStone) | Commit `8f58654`（Patch `37.0.0`） | 高速写时复制（CoW）离线《炉石传说》规则仿真引擎基线 |
| **SabberStone & HearthDb** | [HearthSim/SabberStone](https://github.com/HearthSim/SabberStone)<br/>[HearthSim/HearthDb](https://github.com/HearthSim/HearthDb) | Commit `1db6e27` | C# 炉石模拟核心实体/任务模型与卡牌数据库基础 |

---

## 致谢

衷心感谢以下开源作者与社区的无私分享与卓越工程贡献：

- 感谢 **AmazingAmbudance** 开源 [HearthPilot](https://github.com/AmazingAmbudance/HearthPilot)，为社区带来了高质量的 `37.2.2` 离线高速模拟器 `FasterStone` 与专家迭代（ExIt）神经网络搜索模型；
- 感谢 **Donald-Yip** 开源 [HSLegendArriver（Arriver 原版）](https://gitee.com/donaldyip/hslegend-arriver)，以及 **tomoe1-1** 对衍生项目 [HSArriver-Moyu](https://github.com/tomoe1-1/HSArriver-Moyu) 的维护；
- 感谢 **Yiyuan-Dong** 与 **learnerLj** 在 **AutoHS** 系列项目及 macOS 平台移植上的早期探索与开源积累；
- 感谢 **KeyStarr（SoloStone）** 以及 **HearthSim 社区（SabberStone、HearthDb）** 全体贡献者奠定的模拟器基石。

> **免责声明**：本项目仅用于离线博弈模拟、AI 搜索决策架构研究与跨平台桌面技术学习交流。请自觉遵守游戏规则与平台服务条款。*Hearthstone*（《炉石传说》）与 *Blizzard*（暴雪）相关名称、图标及商标均归 Blizzard Entertainment, Inc. 或其各自权利人所有；本项目独立于 Blizzard Entertainment，未获其背书或授权。

---

## 开源协议

本项目保持与上游严格一致的 Copyleft 开源协议体系：

- 策略与模拟引擎层（`HearthPilot` / `FasterStone` / `SabberStone`）遵循 **GNU Affero General Public License v3.0 (`AGPL-3.0`)**；
- 操作状态机基座（`HSArriver-Moyu` / `HSLegendArriver`）遵循 **GNU General Public License v3.0 (`GPL-3.0`)**；
- 依据 `GPL-3.0` 与 `AGPL-3.0` 第 13 条（Section 13）组合兼容条款，本项目整体以 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 协议开源发布，并完整保留各上游项目的原始版权声明与许可证文件。
