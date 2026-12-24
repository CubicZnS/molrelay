# MolRelay 0.2 · Gaussian 使用指南

这个版本的主流程使用 Gaussian 输入与输出。旧版 Start.command、demo 和 MCP 仍是独立的力场演示。下列 quantum 命令均不调用 MMFF。

## 1 · 在 Mac 上准备输入

已有环境先更新依赖，当前开发机已经更新。所有命令从仓库根目录执行，输出目录需为新目录。Windows 在 cmd.exe 中将 `./scripts/molrelay quantum` 替换为 `scripts\quantum.cmd`，首次运行或从旧版升级先执行 `scripts\setup.cmd`。

```sh
./scripts/setup.sh
./scripts/molrelay quantum doctor
./scripts/molrelay quantum prepare examples/quantum/water.json runs/water
./scripts/molrelay quantum draft runs/ethanol --smiles CCO --solvent Water --npa
./scripts/molrelay quantum draft runs/refine --xyz molecule.xyz --method B3LYP --basis '6-31G(d)' --task refine --final-basis Def2TZVP
```

每次写入 job.gjf 和 request.json。XYZ 必须是以 Å 为单位的单帧笛卡尔坐标，第一行原子数，第二行注释。SMILES 只使用 RDKit ETKDGv3 生成一份起始几何，未计算能量。手性、起始构象、质子化状态和自旋仍须审查。默认中性单重态，带电分子请显式指定 --charge 和 --multiplicity。只检查电子数奇偶与基本几何，不推断真实基态。

| 参数 | 可选内容 |
| --- | --- |
| --task | sp 单点，opt 优化，freq 频率，optfreq 优化及频率，ts 过渡态及频率，irc-forward 和 irc-reverse 双方向分别计算，td 前十个激发态，refine 优化及频率后 Link1 换基组算单点 |
| --method | HF、B3LYP、PBE1PBE、M062X、wB97XD |
| --basis | STO-3G、6-31G(d)、6-31+G(d,p)、Def2SVP、Def2TZVP、cc-pVDZ |
| --solvent | 省略表示气相。Water、Acetonitrile、Toluene、Ethanol、Dichloromethane 使用 SMD |
| --npa | 请求自然布居分析，取决于安装版本 |

调整资源时编辑 request.json 的 cores 和 memory_gb，再用 prepare 输出到新目录。每份请求限制 250 个原子、1 至 16 线程和 1 至 24 GB 内存。模板范围是语法约束，不担保元素基组覆盖、方法适用性或版本兼容。TS 需要合理的过渡态初猜，IRC 输入应为已验证的鞍点。refine 的高水平电子能和低水平热修正分开保留，禁止直接把最后一个 SCF 值当作自由能。任意自定义基组和用户自填 Route 未开放。

使用 `./scripts/molrelay quantum templates` 查看当前模板、步骤、适用范围与基组元素限制。用 `quantum draft runs/lactic --drawing examples/chemdraw/lactic-S.mol` 读取单个 MOL 或 CDXML。带电结构需要显式传入相符的 --charge。只有三维 MOL 可加 --use-3d。图和原子对应另存为 structure.json。

## 2 · 解析已有输出

```sh
./scripts/molrelay quantum analyze /absolute/path/water.log results/water --target minimum
./scripts/molrelay quantum analyze /absolute/path/ts.out results/ts --target ts
```

请求对应的日志可加 `--request runs/water/request.json`，逐段核对输入、计算水平、几何、振动和热化学。该选项与 --target 互斥。下载会自动使用请求复核并保留执行端判定。

默认 inspect 只检查输出完整性和常见异常。minimum 和 ts 额外检查末段优化标记、模式数、近零模式和虚频数。多步文件以终止行划段。独立 Freq、跨段优化、缺少坐标、非常规输出可能需要人工复核。正常终止不能证明科学结论。TS 即使恰有一个虚频，也应核对其振动方向和双向 IRC。

- analysis.json 保存分段结构、SCF 轨迹、单位、收敛判据、前线轨道、Mulliken 和 NPA 电荷、热化学量、振动、IR、TD、偶极矩、极化率和耗时。没有打印的量不补造。
- report.md 提供摘要。每段按可用数据导出 XYZ、SCF 与 IR 的 CSV 和 SVG。横坐标 SCF record 表示 SCF 输出序号，未必与优化步数相同。红外图为未展宽的棒谱。
- normal 表示通过所选检查，review 需复核，incomplete 可能还在写入，error 表示错误终止。后三者仍生成分析文件，命令退出码为 2。SCF、优化、内存、磁盘、输入和检查点错误会提供排查建议。程序不会擅自改变方法或自动重算。
- ONIOM 多层结果不做统一能量解释。不要把某一层 SCF 当成外推能量。只解析普通文本，文件上限为 128 MB。

### 2.1 · 电子密度与 HOMO/LUMO cube 文件（v0.5，16W 已实测 water SP）

`quantum draft`、`quantum prepare` 的 request.json 可加可选字段 `cubes`：`none`（默认）、`density`、`frontier`、`density+frontier`。CLI 对应 `--cubes`；面板的「电子结构文件」下拉框和 `batch build --cubes` 也支持。完整说明、单位和失败条件见 [Electronic-Structure.md](Electronic-Structure.md)。

```sh
./scripts/molrelay quantum draft runs/water-cube --xyz water.xyz --task sp --cubes density+frontier
./scripts/molrelay quantum draft runs/ethanol-cube --smiles CCO --task sp --cubes frontier
```

- 后台在 formchk 之后用 g16 同目录的 `cubegen.exe` 从 `job.fchk` 生成：`density.cube`、`homo.cube`/`lumo.cube`（单个 alpha 区块）或 `alpha_homo.cube` 等四个（打印了 alpha、beta 两个自旋区块时）。`winenv.discover()` / `quantum doctor` 的 `cubegen` 字段报告它是否存在。
- 只回传 Gaussian 原生 cube 文件，**不渲染等值面**。所有值用原子单位（密度 e/bohr³，轨道 bohr⁻³ᐟ²，网格 bohr）；日志轨道本征值用 Hartree，`step-N.orbitals.csv` 同时给 eV。HOMO–LUMO gap 不是吸收峰。
- `cubegen` 固定参数是 `0 <kind> job.fchk <name> 0 h`（80³ 标准网格，600 秒超时）。任务会校验原子顺序/坐标、密度积分（电子数 ±1%）、轨道归一化（1 ±2%）、MO 编号；任何缺失或失败把科学状态降为 `review` 并在 `electronic.json` / issues 说明。
- 新 worker 在 claim 中声明 `capabilities: ["electronic-v1"]`；控制端只会把 cube 任务发给声明该能力的 worker。**部署顺序：先更新控制端，再更新 worker。** 回传仍是 `job.log`、`job.chk`、`job.fchk` 加新的固定名 `.cube` 分块；`summary.electronic` 和 `electronic.json` 是元数据。
- **2026-12-24 已在 Windows 16W 上实测 water SP**：全电子密度用 `FDensity=SCF`（Gaussian 默认的 `density=scf` 是冻结芯，水只有 7.99679 e）；修正后 80³ 网格密度积分 9.938826 e，HOMO/LUMO 归一化 0.99999/0.99915，状态 normal。其他任务/分子/自旋通道还未逐项实测。用旧 water 输入（`cubes` 为 none）时 deck 和旧参考哈希完全不变。

## 3 · Mac mini 与 Windows 联调（v0.3）

先按 [部署指南](Deployment.md) 配置私有 HTTPS、双角色口令和 mini 控制端。所有设备升级到同一版本。Gaussian 队列按 engine 隔离：`screen-v1` 的旧 worker 不会领取 `gaussian-v1` 任务；`/nodes` 会显示节点最近使用的 engine。

### 3.1 自动 Worker（推荐，v0.3 实机验证）

Mac 提交已审查的 request.json，记下返回的 JOB_ID。若响应丢失，可指定相同的 --id 重试。

```sh
./scripts/molrelay quantum submit runs/ethanol/request.json --url "$MINI"
./scripts/molrelay status JOB_ID --url "$MINI"
```

Windows 在非同步磁盘，首次执行 `scripts\setup.cmd`，然后：

```bat
set "MINI=https://YOUR-MINI.YOUR-TAILNET.ts.net:8443"
scripts\gaussian-worker.cmd "%MINI%" --name win01
```

该命令等价于 `.venv\Scripts\python.exe -m molrelay worker --engine gaussian-v1 --url "%MINI%" --name win01`。输入 Worker 口令后保持窗口开启。Worker 自动领单 → 独立目录与 scratch → `g16.exe job.gjf job.log`（files 模式，自动设 `GAUSS_EXEDIR`/`GAUSS_SCRDIR`）→ 心跳/进度 → 解析 → formchk → 分块上传 → finish。若 Gaussian 不在常见路径，加 `--exe D:\G16W\g16.exe`。工作记录在 `%LOCALAPPDATA%\MolRelay\worker`（持久化 attempt、delivery outbox）。

Mac 取回：

```sh
./scripts/molrelay fetch JOB_ID --url "$MINI" --out results/ethanol
```

输出目录含 request.json、job.gjf、job.log、job.chk、job.fchk、optimized.xyz、execution.json、summary.json、report.md、sha256.json 及 analysis/。`state` 是传输状态，`scientific_status` 是 Gaussian 检查状态：即使 succeeded，也可能是 error/review 日志。重启后不会自动重算已领取的 attempt；有 outbox 时只重放 finish，有 execution.json 时重试分块上传，否则报 interrupted。

### 3.2 手动控制流程（保留）

`scripts\quantum.cmd claim ...` → 手动/launch → `deliver ...` 仍可用。旧文档中的 files/stdio 两种实验接口已有结论：**files 已验证；stdio 在本机不可用**（退出 0 但只有 135 B 的 incomplete 日志）。`quantum launch` 的 `--mode` 默认 `files`，`--exe` 可省略（自动发现），`--delay 60` 可延迟启动。超时/取消会清理整个进程树（含晚生的 `Gau-<pid>` helper）；若出现无法识别的启动器，仍需人工检查。参考 [Windows 实机测试报告](Windows-Test-Report.md)。

监控会写 `progress.jsonl`（phase、scf_cycle、scf_energy_hartree、optimization_step、四个收敛指标、频率计数等）与 `execution.json`（PID、起止时间、returncode、peak_rss、formchk、checkpoint 字节）。不虚构百分比进度。

job.log 必须包含输入标题中的请求指纹。上传按 512 KiB 分块，每个二进制文件协议上限 4 GiB。中途断网可再次执行 deliver，已上传分块会跳过。保持原始文件不变。下载中断需改用新的输出目录重取。大文件、长期存储和真实断网仍需实机验证。

state 表示任务传输状态，scientific_status 表示 Gaussian 检查状态。即使 state 为 succeeded，也可能交回 error 或 review 的日志。工作站和控制端都保留研究数据，按需清理。不要将含有真实研究数据的目录提交至 Git。
