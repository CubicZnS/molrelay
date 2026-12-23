# Gaussian 16W 集成与实机执行（v0.3）

本页记录在已授权的 Windows 11 工作站上对 Gaussian 16W 的实测结论，以及 v0.3 的自动执行路径。数值、日志文件和校验证据位于本机 `D:\MolRelayTests`（不提交到 Git）。

## 1 · 已验证的调用方式

安装：`D:\G16W\g16.exe`（Gaussian 16 Revision A.03，EM64W-G16RevA.03），`formchk.exe`、`unfchk.exe` 位于同一目录。`g16w.ini` 的 `ScratchDir_Path` 指向 `D:\G16W\Scratch`，`fullversionname.txt` 显示 GaussView 6.0.16。

**采用 files 命令行接口**（所有平台通用的 g16 命令行选项，见 https://gaussian.com/options ）：

```text
工作目录 = 该次计算的独立目录
GAUSS_EXEDIR = D:\G16W
GAUSS_SCRDIR = <任务目录>\scratch
PATH = D:\G16W;<原 PATH>
D:\G16W\g16.exe job.gjf job.log        (stdin=DEVNULL, stdout/stderr 写入 console.txt)
```

实测要点：

- 计算不经过 GaussView，不出现对话框，不需要任何人工点击。`console.txt` 为 0 字节，正常结束时日志最后一行是 `Normal termination of Gaussian 16 at ...`，退出码 0。
- **必须设置 `GAUSS_EXEDIR`**。缺少时 g16 仍会启动、退出码 2057，日志只写
  `Search path GAUSS_EXEDIR is ""` 与 `No executable for file l1.exe.`（`auto01-attempt1-missing-gauss-exedir`）。
  这是本项目在 Windows 上最重要的兼容性发现；v0.3 的 `winenv.gaussian_env()` 自动注入 `GAUSS_EXEDIR` 并把安装目录加到 `PATH`。
- 每次任务使用独立的 `GAUSS_SCRDIR`（该任务目录下的 `scratch`）。结束后 Gaussian 自行清空临时文件；不要共用旧 scratch。
- 每个 task 都有独立 `%chk=job.chk`，当前目录即 `job.gjf` 所在目录。
- `stdio` 候选方式（无参数、stdin 送 gjf）**不可用**：实测 48 s 后退出 0，但 `job.log` 只有 135 字节，停在
  `Initial command: ... l1.exe ... "no-output-file"`，无可用输出（`D:\MolRelayTests\stdio_probe`）。请使用 files 模式（`--mode files` 为默认）。
- Batch Control File（BCF）可用于 Gaussian 16W 的批处理界面（见 https://gaussian.com/g16wbatch ），但会引入 GUI 批处理状态，并未采用。
  GaussView 的 `bin\gv_gxx.bat` 使用 `g16w.exe -run -inp=... -out=...`；本实现用控制台 `g16.exe` 两位置参数，避免窗口和额外解析。
- Gaussian 的 checkpoint 是二进制格式。`formchk.exe job.chk job.fchk` 成功生成标准 formatted checkpoint；**Gaussian 16 A.03 的 fchk 没有字面 `FCHK` 前缀**（首行为任务标题，第二行为 `Freq RB3LYP 6-31G(d)` 等）。有效性以标准头字段 `Number of atoms`/`Charge`/`Multiplicity`/`Number of basis functions` 和 `unfchk.exe` 回读来验证。v0.3 不再假设存在 FCHK 魔数。
- 独立重启使用 `Geom=Check Guess=Read`（route 后无标题/坐标块）验证成功；Link1 的 `Geom=AllCheck Guess=Read` 在 `refine` 任务中也验证成功。

## 2 · 环境发现（winenv）

`molrelay.winenv` 负责发现与预检，不硬编码 `C:\G16W`：

1. 显式 `--exe`（必须是存在的 `g16.exe`）；
2. 环境变量 `MOLRELAY_G16_EXE`；
3. `GAUSS_EXEDIR` 下的 `g16.exe`；
4. 常见目录：`C:\G16W`、`D:\G16W`、`E:\G16W` 等 `G16W` / `Gaussian16` / `Gaussian 16W` / `Program Files\G16W`；
5. `PATH`。

`python -m molrelay quantum doctor` 输出机器资源、发现来源、版本、formchk、g16w.ini 与 scratch 可写性。发现的版本来自同目录 `release_a03.txt`（本机为 `Gaussian 16 Revision A.03`）。

`winenv.resources()` 提供 `logical_cpu`、`physical_cpu`、`total_memory_bytes`、`available_bytes`、`free_disk_bytes`。启动前检查线程数、可用内存和至少 2 GB 空闲磁盘。

## 3 · 任务生命周期

### 3.1 输入与隔离

`molrelay.quantum.prepare()` 写入 `request.json`（严格 `Quantum` 契约）与 `job.gjf`（由 `deck()` 从请求生成，标题为请求指纹 `MolRelay-<sha256前20位>`）。每次运行独占一个目录；若 `job.log`/`job.chk`/`job.fchk`/`console.txt` 已存在则拒绝启动，防止覆盖历史。

### 3.2 启动、监控与证据

`quantum.monitor()` 以参数列表直接 `subprocess.Popen`，不使用 shell。它写：

| 文件 | 内容 |
| --- | --- |
| `started.json` | PID、开始时间、命令 |
| `progress.jsonl` | 仅在结构化状态变化时追加的进度快照（见 §3.3） |
| `execution.json` | process（exited/timeout/cancelled/nonzero_exit）、returncode、PID、起止时间、elapsed_s、scf_events、log_bytes、peak_rss_bytes、peak_system_cpu_percent、peak_cpu_percent、peak_cpu_seconds、last_progress、checkpoint_bytes、formchk 结果与 fchk_bytes |
| `console.txt` | 子进程 stdout/stderr（正常为空） |

每 ~2 s 采样 CPU/内存；每 ~5 s 输出一行 JSON 进度（stdout）。**不虚构百分比进度**。超时或心跳返回非 running（被取消）时只杀该进程树（psutil children），不会波及其他 Gaussian 任务。

### 3.3 增量进度（progress）

`molrelay.progress.Progress` 只消费完整行，保留跨 chunk 的 remainder；`flush()` 处理文件末尾无换行。字段（无打印即 None）：

- `phase`: starting → scf → optimization → frequency → finished；亦能标 link1、irc、td、error。
- `scf_cycle`, `scf_energy_hartree`
- `optimization_step`, `max_force`, `rms_force`, `max_displacement`, `rms_displacement`, `converged`
- `optimization_completed`, `frequency_modes`, `imaginary_modes`
- `normal_terminations`, `error_termination`, `diagnosis`
- `job_cpu_seconds`, `elapsed_seconds`

注意：Gaussian 在 `Opt Freq` 中进入 Freq 步骤后可能再次打印 `Step number 1`；`optimization_step` 表示“日志里最近的 Step number”，不是完整优化步数统计。`normal_terminations` 会统计中间 Link1/优化与频率段，不能只看第一次 normal。

### 3.4 解析与输出文件

正常退出（returncode 0）后 `finalize_run()`：

- `analysis/`：`glog.analyze` 的分段解析、`analysis.json`、`report.md`、step-*.csv/svg/xyz；
- 根目录 `analysis.json`、`report.md`、`optimized.xyz`（末段最后几何）；
- `formchk.exe job.chk job.fchk` 生成 `job.fchk`（若存在），把 `checkpoint_bytes`/`fchk_bytes`/`formchk_returncode` 写入 `execution.json`；
- `run_local()` 最后调用 `assess()` 返回科学状态 `normal/review/error`。

`--task refine` 的最后一段是 Link1 SP，`quantum analyze --target minimum` 会按设计给 `review`（无频率）；`assess(task=refine)` 为 `normal`。不要把 Link1 的高水平 SCF 与低水平 Gibbs 混用。

### 3.5 自动 Worker（gaussian-v1）

`python -m molrelay worker --engine gaussian-v1 --url URL --name win01 [--exe PATH] [--timeout 604800]`（默认 7 天）或 Windows 一键脚本 `scripts\gaussian-worker.cmd URL [--name win01]`：

1. 以 `Claim(engine="gaussian-v1")` 轮询 `/claim`；`screen-v1` 任务不会被领取，反之亦然。
2. 领取成功 → 保存 `ticket.json`/`assignment.json` → `prepare()` 生成 `run/`。
3. 调用 `run_local()`（monitor + finalize + assess）；执行中心跳为 `POST /jobs/{id}/heartbeat`，每 5 秒一次。
4. `deliver()` 上传 `job.log`/`job.chk`/`job.fchk` 到分块接口（断点续传按已有 chunk 跳过），然后构造 3 个内联文件 `summary.json`（含 job、analysis、execution、artifacts）、`job.gjf`、`report.md` 并 `POST /jobs/{id}/finish`。
5. 成功 finish 后删除 `pending.json`；若网络失败，保留 `pending.json` 与已写好的 `delivery.json`（outbox），下一轮只重试 finish，不重算。

**恢复语义**：

- 有 `delivery.json`：只重放 finish（已成功的服务端会幂等返回）。
- 无 outbox，但 `run/execution.json` 存在（进程已结束）：重试 deliver（分块续传）。
- 无 execution（worker 在进程启动前后崩溃）：**绝不重启 Gaussian**；登记 `Result(error="interrupted")` 并 finish，由操作者核实后再决定是否重新提交。
- 心跳被取消 → monitor 杀进程树，worker 以 closed 结束，不覆盖控制端 cancelled。
- 超时 → `Result(error="timeout")`；非零退出且日志不可解析 → `engine_failed`；日志有 error termination 时可由 assess 得到 `scientific_status=error` 并仍然交付日志。

`/nodes` 的节点记录现在带 `engine`（最近一次 claim/heartbeat 的引擎），可用于确认节点能力（如 `gaussian-v1`）。

### 3.6 结果文件（控制端 fetch 后）

`quantum fetch`/`collect()` 后目录通常含有：

`request.json`, `job.gjf`, `job.log`, `job.chk`, `job.fchk`, `optimized.xyz`, `execution.json`, `summary.json`, `report.md`, `sha256.json`, `analysis/analysis.json`, `analysis/report.md`, `analysis/step-*.csv|svg|xyz`。

`summary.json.execution` 与 `execution.json` 相同；`summary.json.analysis` 为完整解析；`summary.json.artifacts` 为分块文件的大小与 SHA-256 清单。

## 4 · 实机结果与边界

- 手动参考与自动 `quantum launch`：water B3LYP/6-31G(d) Opt Freq Int=UltraFine（2 threads / 1 GB）数值完全一致：SCF −76.4089539737 Eh，频率 1712.923 / 3727.7901 / 3849.7982 cm⁻¹，ZPE 0.021165 Eh，Gibbs −76.405456 Eh，偶极 2.0952 D。
- 锁屏状态下的 `locked03`：16:46:04 检测到锁屏 → 16:46:07 启动 → 16:46:18 正常结束，结束后仍处于锁屏；结果同上。
- 其他真实计算：methane、ethanol(+NPA)、ethanol SMD(Water)、refine（Opt+Freq+Link1 SP）、checkpoint 独立 Freq、formchk/unfchk 回读。详见 `docs/Windows-Test-Report.md` 与 `D:\MolRelayTests\extra_tests_summary.md`。
- 未完成/边界：未连接 Mac mini 或 Tailscale（本机未安装 Tailscale）；没有未经确认注册登录计划任务；未做真实三机 HTTPS 联调。锁屏下正常运行已实测，注销/重启后的恢复未实机验证。ONIOM 多层解析仍为 review。自动重整/重试属于后续工作。

## 5 · 参考

- https://gaussian.com/options （g16 命令行选项，所有平台）
- https://gaussian.com/g16wbatch （Gaussian 16W Batch Control File）
- https://gaussian.com/g16/g16win_install.pdf （Gaussian 16 Windows 安装说明）
- 本机 GaussView 帮助 `D:\G16W\help\prefjobsetup.htm` 与 `D:\G16W\bin\gv_gxx.bat`
- https://gaussian.com/wp-content/uploads/dl/vib.pdf （频率说明）
