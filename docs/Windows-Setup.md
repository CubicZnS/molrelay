# Windows 计算节点搭建与一键运行（v0.3）

本机实测环境：Windows 11 专业版（10.0.26300），x64，i5-13400F（10 物理核 / 16 逻辑线程），31.8 GB 内存，D 盘约 94 GB 空闲；Gaussian 16 Revision A.03 安装在 `D:\G16W`，GaussView 6.0.16；未安装 Tailscale。

> 2026-12-20 在 `D:\MolRelay` 从零完成本流程；详细结果见 [Windows 实机测试报告](Windows-Test-Report.md) 和 [Gaussian 16W 集成说明](Gaussian16W-Integration.md)。

## 1 · 必备软件

| 软件 | 本机安装 | 校验 |
| --- | --- | --- |
| Git for Windows | `D:\Tools\Git`（2.56.1.windows.2） | `git --version` |
| Python 3.12 x64 | `D:\Tools\Python312`（3.12.10） | `python --version`，`python -m pip --version` |
| GitHub CLI | `D:\Tools\gh\bin`（2.108.0） | `gh --version`，`gh auth status` |
| Gaussian 16W | `D:\G16W\g16.exe`（Rev A.03，64 位） | `python -m molrelay quantum doctor` |
| GaussView | `D:\G16W\gview.exe` | 仅用于查看，自动流程不调用 |

安装可用官方安装包，或（正常网络下）`winget install --id Git.Git -e`、`--id Python.Python.3.12`、`--id GitHub.cli`。本机因为 winget 下载卡住，改用官方安装包：Git 的 `/CURRENTUSER /DIR=D:\Tools\Git`、Python 的 `/quiet InstallAllUsers=0 PrependPath=1 TargetDir=D:\Tools\Python312`、gh 的官方 zip 解压。安装后把 `D:\Tools\Git\cmd`、`D:\Tools\Python312`、`D:\Tools\Python312\Scripts`、`D:\Tools\gh\bin` 加到用户 PATH。不要破坏机器上已有 Python。

GitHub 认证（私有仓库）：

```bat
gh auth login --hostname github.com --git-protocol https --web
```

如果浏览器已经登录，按设备码页面授权后即可；`git` 的 HTTPS 凭据由 GitHub CLI / Git Credential Manager 管理，不要把 token 写入脚本、任务或 URL。v0.3 在 Windows 上验证的 `git ls-remote`/`clone` 通过 Git Credential Manager 的浏览器授权完成。

## 2 · 克隆与依赖

```bat
git clone https://github.com/CubicZnS/molrelay.git D:\MolRelay
cd /d D:\MolRelay
scripts\setup.cmd
```

`scripts\setup.cmd` 用 `py -3.12 -m venv .venv` 创建项目独立虚拟环境，安装 `requirements-worker.txt`（FastAPI、Pydantic、uvicorn、psutil、RDKit）并运行 `molrelay doctor`。开发/测试环境再安装：

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
.venv\Scripts\mypy.exe molrelay
.venv\Scripts\python.exe -m compileall -q molrelay
```

## 3 · 环境诊断

```bat
.venv\Scripts\python.exe -m molrelay doctor
.venv\Scripts\python.exe -m molrelay quantum doctor
.venv\Scripts\python.exe -m molrelay quantum doctor --exe D:\G16W\g16.exe
```

`quantum doctor` 会报告：

- `logical_cpu` / `physical_cpu` / `total_memory_bytes` / `available_bytes` / `free_disk_bytes`
- `gaussian.found`、`gaussian.exe`、`source`（explicit / MOLRELAY_G16_EXE / GAUSS_EXEDIR / candidate / PATH）、`version`、`formchk`、`scratch`（读 `g16w.ini`）、`warnings`

如果 Gaussian 不在常见目录，可设 `set MOLRELAY_G16_EXE=D:\path\g16.exe`，或在命令中使用 `--exe`。不需要修改 Gaussian 安装目录或授权。

## 4 · 第一次真实计算（本机水分子）

```bat
.venv\Scripts\python.exe -m molrelay quantum prepare examples\quantum\water.json D:\MolRelayTests\water01
.venv\Scripts\python.exe -m molrelay quantum launch D:\MolRelayTests\water01 ^
  --exe D:\G16W\g16.exe --mode files --timeout 900
```

也可省略 `--exe`（自动发现）；`--mode` 默认 `files`。`--delay 60` 可延迟启动（用于锁屏测试）。参考值：B3LYP/6-31G(d) Opt Freq Int=UltraFine，2 线程 / 1 GB，SCF −76.4089539737 Eh，三个频率 1712.923 / 3727.7901 / 3849.7982 cm⁻¹。

手动对照（不使用本程序调度，直接按官方命令行）：

```text
cd <空目录>；把 water.gjf 放进去后设 GAUSS_EXEDIR=D:\G16W、GAUSS_SCRDIR=<目录>\scratch
D:\G16W\g16.exe water.gjf water.log
```

实测 `files` 模式完全自动，无需 GaussView；`stdio` 模式不可用（见集成文档）。

## 5 · 一键启动计算节点（连接控制器）

在 Mac mini 或本机控制端先 `serve`，Windows 节点运行：

```bat
scripts\gaussian-worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net:8443 --name win01
```

`scripts\gaussian-worker.cmd` 等价于：

```bat
.venv\Scripts\python.exe -m molrelay worker --engine gaussian-v1 --url "URL" --name win01
```

首次会提示输入 Worker 口令（隐藏输入，至少 24 个可打印 ASCII 字符）。该 Worker：

- 只领取 `gaussian-v1` 任务（`screen-v1` 仍由原 demo worker 处理）；
- 自动生成输入 → 调用 `g16.exe`（独立目录、独立 scratch）→ 实时进度 → 解析 → formchk → 分块上传 → finish；
- 同一时间只跑一个任务；工作目录默认 `%LOCALAPPDATA%\MolRelay\worker`，状态持久化，意外重启不会重复启动已领取的 Gaussian。

可选参数：`--exe D:\G16W\g16.exe`、`--timeout 604800`（默认 7 天）、`--data <目录>`、`--once`。

Worker 在启动时读取超时设置。升级后应在队列空闲时重启 Worker，并核对启动输出中的 `timeout_s=604800`。每次计算的 `started.json` 和 `execution.json` 也会记录实际使用的 `timeout_s`。

**没有 Mac mini 时的本机联调**（三个终端，都在 `D:\MolRelay`）：

```bat
.venv\Scripts\python.exe -m molrelay serve
.venv\Scripts\python.exe -m molrelay quantum submit examples\quantum\water.json --url http://127.0.0.1:8731
scripts\gaussian-worker.cmd http://127.0.0.1:8731 --name win01
.venv\Scripts\python.exe -m molrelay fetch JOB_ID --url http://127.0.0.1:8731 --out D:\MolRelayTests\fetch01
```

`serve` 会交互式要求 Operator 与 Worker 两组不同口令（各 ≥24 字符）。不要把口令写进文件、URL 或 Git。

## 6 · 登录后自动启动（2026-12-25 已注册 · Windows Credential Manager）

`scripts\install-login-task.ps1` 与 `scripts\uninstall-login-task.ps1` 提供“用户登录时启动 Gaussian Worker”的任务计划程序安装/卸载脚本。**修改当前用户的计划任务前，先向操作者说明影响并获确认。** 2026-12-25 已为 win01 注册。

默认（无口令提示）模式：任务 `MolRelay Gaussian Worker` 在用户登录时于交互会话（Session 1）运行 `D:\MolRelay\.venv\Scripts\pythonw.exe "D:\MolRelay\scripts\windows-worker-login.py" run "https://mac-mini.tailbe3bf4.ts.net:8443" --name win01 --target "MolRelay/win01-worker"`。`windows-worker-login.py run` 从 Windows Credential Manager 的通用凭据 `MolRelay/win01-worker`（当前用户）读 Worker 口令，然后运行与 `python -m molrelay worker --engine gaussian-v1` 相同的 gaussian-v1 worker。pythonw 没有控制台，stdout/stderr 写入 `%LOCALAPPDATA%\MolRelay\win01-login.log`。无执行时限，`MultipleInstances IgnoreNew`，失败后 1 分钟重试最多 3 次。注销后 Worker 停止，锁屏不影响已运行任务（已实测，见 `locked03`）。

首次存凭据（在 Windows 交互会话里；`store` 从 stdin 读一行口令，不打印；SSH 会话调用 CredWrite/CredRead 会报 Windows 1312 no logon session）：

    .venv\Scripts\python.exe scripts\windows-worker-login.py store MolRelay/win01-worker
    .venv\Scripts\python.exe scripts\windows-worker-login.py check MolRelay/win01-worker
    .venv\Scripts\python.exe scripts\windows-worker-login.py delete MolRelay/win01-worker

`install-login-task.ps1 -Prompt` 仍保留旧的 cmd → `gaussian-worker.cmd` → 每次登录在控制台输入 Worker 口令模式；`-CredentialTarget` 可改凭据 target。安装脚本原先把 cmd 参数写成 `/c "<worker>" "<url>" --name win01`，四个引号时 cmd.exe 会剥掉首尾引号并报语法错误；已改为外层再包一对引号（`-Prompt` 模式）。

2026-12-25 沙盒验证：临时交互计划任务以 pythonw 运行 `windows-worker-login.py run`，读到凭据（len=27）后向 127.0.0.1 的临时 claim stub 做了一轮 `--once`，任务 LastTaskResult=0；日志有 `Windows Credential Manager credential loaded`。未做实际注销/重新登录。**自动登录仍未开启**：`AutoAdminLogon=0`，账号 666 的空密码 LogonUser 返回 1326，需要操作者用 Windows 账号密码通过 netplwiz / Sysinternals Autologon / 注册表自行启用；不能在没有密码时设置。是否改用 Windows Service 需另行评估 – Gaussian 16W 不保证能在非交互 Session 0 运行。

## 7 · 目录与数据

- 源码：`D:\MolRelay`（不放在 OneDrive 等同步目录）
- 测试/研究数据：`D:\MolRelayTests\<case>\`（不进 Git）
- Worker 持久状态：`%LOCALAPPDATA%\MolRelay\worker\<hash>\<attempt>\`（`ticket.json`、`delivery.json`、`run\...`）
- 控制端：`serve --data` 指定目录（默认 `%LOCALAPPDATA%\MolRelay`）下的 `queue.sqlite`
- 下载结果：`quantum fetch --out <目录>`（每次新目录；已存在会拒绝）
