# Windows 11 + Gaussian 16W 实机测试报告（v0.3）

日期：2026-12-20（Asia/Shanghai）。机器：Windows 11 专业版 10.0.26300 x64，Intel i5-13400F（10 物理核 / 16 逻辑线程），31.8 GB 内存，C/D/E 盘约 131/94/224 GB 空闲。Gaussian 16 Revision A.03（EM64W-G16RevA.03）安装于 `D:\G16W`，GaussView 6.0.16。Python 3.12.10（`D:\Tools\Python312`）、Git 2.56.1.windows.2（`D:\Tools\Git`）、GitHub CLI 2.108.0（`D:\Tools\gh\bin`）。Tailscale 未安装，Mac mini 不可达。

仓库：`https://github.com/CubicZnS/molrelay`，克隆于 `D:\MolRelay`，起始提交 `2895243`（main，2026-12-20 16:09）。所有测试产物位于 `D:\MolRelayTests\`（不入 Git；不提交真实日志、chk、fchk）。

## 摘要

- **真实 Gaussian 自动执行成功**：无 GaussView、无鼠标键盘操作。水分子 B3LYP/6-31G(d) Opt Freq Int=UltraFine（2 线程 / 1 GB）手动参考与三条自动路径（quantum launch、gaussian worker 自动领单回传、锁屏触发）**SCF 能量差 0.0 Hartree、三个频率差 0.0 cm⁻¹、最终几何最大分量差 0.0 Å**。
- **自动 Worker 全链路**：提交 → /claim → 独立目录 + 单独 scratch → g16.exe → 增量进度/execution.json → 解析 → formchk → 分块上传 → finish → fetch。
- **锁屏下运行成功**（locked03）：16:46:04 检测锁屏 → 16:46:07 启动 → 16:46:18 正常结束，结束后仍锁屏，无人工操作。
- **恢复**：上传中断后续传成功（recovery01）；丢失 finish 应答后只重放 finish、不重算（recovery02）；超时清理后无残留 Gaussian 进程。
- **追加真实计算**：甲烷、乙醇(+NPA)、乙醇 SMD(Water, +NPA)、refine（Opt+Freq+Link1 Def2TZVP SP）、checkpoint 独立 Freq、formchk/unfchk 回读全部成功。
- **测试**：基线 30 → 69 个 unittest 全过；ruff check、ruff format --check、mypy、compileall 全过。GitHub Actions run [50604400699](https://github.com/CubicZnS/molrelay/actions/runs/50604400699) 在 windows-latest 与 macos-latest 均通过（push e7732d3）。
- **未做**：Mac mini/Tailscale 三机 HTTPS 联调；登录任务计划只提供安装/卸载脚本，未注册（需确认）；注销/重启后的恢复未实机验证。

## 1 · 环境检查与工具安装

| 项目 | 结果 |
| --- | --- |
| Windows | 11 专业版 10.0.26300，x64 |
| CPU | i5-13400F，10 核 / 16 线程 |
| 内存 | 31.8 GB 总，初始可用 21.7 GB |
| 磁盘 | C 131 GB、D 94 GB、E 224 GB 空闲 |
| 初始状态 | 无 Git / 无 gh / python 为 Microsoft Store 别名；无 MolRelay 目录；无运行中的 Gaussian 任务 |
| Gaussian | D:\G16W\g16.exe，Rev A.03；g16w.ini scratch = D:\G16W\Scratch；GaussView 6.0.16 |
| Tailscale | 未安装 |
| 其他 | 本机无管理员权限；winget 安装 Git 下载卡住后改用官方安装包 |

安装结果：Git 2.56.1.windows.2 → `D:\Tools\Git`；Python 3.12.10（含 py launcher、pip 25.0.1）→ `D:\Tools\Python312`；GitHub CLI 2.108.0 → `D:\Tools\gh`。三者的目录已加入用户 PATH；`python`、`py -3.12`、`git`、`gh` 均从新进程验证。GitHub 登录通过浏览器 OAuth 完成；`gh auth login --with-token` 在本机对 api.github.com 的 Go HTTPS 请求持续 EOF，未用；git 的 HTTPS 认证（Git Credential Manager）工作正常，git clone/fetch 成功，凭据未写入仓库或日志。

`scripts\setup.cmd` 创建 `D:\MolRelay\.venv` 并安装 requirements-worker；`requirements-dev.txt`（ruff、mypy、mcp 等）装入同一 venv。

## 2 · 基线、兼容性问题与修复

- **起始基线**：`python -m unittest discover -s tests` 30 个通过；ruff check、ruff format --check、mypy molrelay、compileall 均通过。`molrelay doctor` 的 `g16_default_path_exists` 为 false——旧代码只看 `C:\G16W`；v0.3 改为 `winenv.discover()`（环境变量 + 候选盘符 + PATH + `--exe`），并返回版本/ formchk / scratch / warnings。
- **GAUSS_EXEDIR 必须**：首次自动 `quantum launch`（auto01 第一次尝试）返回 2057，日志 `Search path GAUSS_EXEDIR is ""` / `No executable for file l1.exe.`。手动运行因为设置了 GAUSS_EXEDIR 与 PATH 而成功。修复：`winenv.gaussian_env()` 自动注入 `GAUSS_EXEDIR=<exe目录>`、`PATH=<exe目录>;<原PATH>`；monitor 的 `GAUSS_SCRDIR` 仍指向每个任务自己的 scratch。修复后重跑成功。失败目录保留为 `auto01-attempt1-missing-gauss-exedir`。
- **stdio 接口不可用**：无参数、stdin 输入 gjf 的 `stdio` 尝试退出 0，但 job.log 仅 135 B，停在 `Initial command: ... "no-output-file"`，无完整输出。v0.3 默认且推荐 files（`g16.exe job.gjf job.log`）。`stdio_probe` 留作反例。
- **超时残留 l502**：timeout=3 s 的 anomaly02 首次测试在杀进程后仍残留一个 `l502.exe`（父进程已死，命令行为 Gau-41088.inp）。原逻辑仅在 proc.kill 前取一次 children。修复：`_terminate_tree()` 先杀树，再按 `Gau-<g16 pid>` 命令标记与工作目录扫描并循环清理；anomaly03 重测：timeout 3.25 s，**无任何 Gaussian 进程残留**。手工清理了 anomaly02 的 40844 残留。
- **fchk 没有 `FCHK` 魔数**：Gaussian 16 A.03 的 .fchk 首行是任务标题、第二行 `Freq RB3LYP 6-31G(d)`。以 `Number of atoms`、Charge、Multiplicity、basis functions 与 `unfchk.exe` 回读（成功，536,576 B chk）验证有效。formchk 7 个 chk 均 exit 0、非空。
- **refine 的 minimum 审核**：`refine_water` 末段为 Link1 SP（无频率）；`quantum analyze --target minimum` 按设计 review（退出码 2）。`--target inspect` 与 `assess(task=refine)` 均为 normal，三段全部 normal。这是多步语义，不是计算失败。

## 3 · 核心：手动 vs 自动水分子对照

输入：H2O，0 1，B3LYP/6-31G(d) Opt Freq Int=UltraFine，2 线程 / 1 GB，气相，初始坐标与题述一致（O 0 0 0；H ±0.758602 0 0.504284）。手动与 auto01 的标题分别为 `MolRelay H2O qualification` 与请求指纹；其余方法/基组/坐标/参数一致。

| 项目 | manual 手动 | auto01 quantum launch | auto02 gworker | locked03 锁屏 |
| --- | --- | --- | --- | --- |
| 触发 | 直接命令行 | 程序启动 | 提交→claim→g16→回传 | 锁屏检测后自动 |
| exit / process | 0 | exited / 0 | succeeded / exited | exited / 0 |
| elapsed_s | 16.06 | 12.48 | 17.32（全流程） | 10.72 |
| SCF (Eh) | −76.4089539737 | −76.4089539737 | −76.4089539737 | −76.4089539737 |
| 频率 (cm⁻¹) | 1712.923, 3727.7901, 3849.7982 | 同左 | 同左 | 同左 |
| ZPE (Eh) | 0.021165 | 0.021165 | 0.021165 | 0.021165 |
| Gibbs (Eh) | −76.405456 | −76.405456 | −76.405456 | −76.405456 |
| Dipole (D) | 2.0952 | 2.0952 | 2.0952 | 2.0952 |
| 状态 | normal，2 段 normal | normal | normal / succeeded | normal |

**差值**：SCF |Δ|=0.0 Eh，频率逐项 |Δ|=0.0 cm⁻¹，几何 9 个坐标最大 |Δ|=0.0 Å，ZPE/Gibbs/dipole 相同；虚频 0。`gaussian check` 对 manual 通过（checkpoint 700,416 B）；manual 与 auto01 的 `quantum analyze --target minimum` 都给出 normal、2 个 sections（Opt 后与 Freq 后各一个 Normal termination）。

`auto02` 通过完整本地 HTTP 队列完成：Submit → gworker 自动 /claim → 独立目录 → 进程 → /heartbeat → 解析 → 分块上传 → finish → `collect()` 下载。返回 job state `succeeded`、scientific_status `normal`，产出：request.json、job.gjf、job.log、job.chk（700,416 B）、job.fchk（102,332 B）、optimized.xyz、execution.json、summary.json、report.md、sha256.json、analysis/（analysis.json、report.md、step-*.csv/svg/xyz）。progress.jsonl 共 29 条快照，末条 phase=finished、scf_energy=−76.4089539737、frequency_modes=3、imaginary_modes=0、converged=true、normal_terminations=2。execution.json 含 PID 35476、started_at/finished_at、returncode 0、elapsed_s 16.84、peak_rss_bytes、formchk_returncode 0、checkpoint_bytes、fchk_bytes、last_progress。

## 4 · 追加真实计算（g16-tester，D:\MolRelayTests\extra_tests_summary.json/.md）

所有任务独立新目录、一次一个、2 核/1 GB、timeout 1200 s；全部 exit 0、所有段 normal、console 0 B。

| 测试 | elapsed_s | 状态 | 最后 SCF (Eh) | ZPE | Gibbs | dipole (D) | gap (eV) | 虚频 |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| methane CH4 Opt+Freq | 16.80 | minimum=normal, assess=normal | −40.5183829050 | 0.045223 | −40.492830 | 0.0008 | 13.79264 | 0 |
| ethanol Opt+Freq + NPA | 133.47 | normal | −155.0342898960 | 0.080399 | −154.979221 | 1.6735 | 9.22003 | 0 |
| ethanol SMD(Water) Opt+Freq + NPA | 220.72 | normal | −155.0414089560 | 0.080238 | −154.986509 | 2.2356 | 9.82141 | 0 |
| refine_water Opt+Freq 6-31G(d) → Link1 SP Def2TZVP | 11.91 | assess=normal；minimum=review（预期） | −76.4628933488（Link1 SP） | 0.021176 | −76.406099 | 2.0905 | 8.94465 | 0 |
| chk_restart：复制的 methane chk，Geom=Check Guess=Read Freq | 5.38 | normal | −40.5183829050 | 0.045223 | −40.492830 | 0.0008 | 13.79264 | 0 |

要点：

- methane 9 个实频；ethanol 21 个实频；ethanol_water 21 个实频；NPA 9 原子总和 0；乙醇偶极与 HOMO/LUMO 解析成功（气相 gap 9.22003 eV → 水相 9.82141 eV，Δdipole +0.5621 D，ΔE −0.007119060 Eh）。
- refine 三段分别保留：低水平 Opt+Freq SCF −76.4089538695，Link1 高水平 SP −76.4628933488；不得把 Link1 SCF 与低水平 Gibbs 混用。checkpoint 证据：2× Structure from the checkpoint file、4× Initial guess from the checkpoint file、Link1。
- chk_restart 的频率与 methane 最大差 0.0001 cm⁻¹（1593.0664 vs 1593.0663），ZPE/Gibbs/dipole/gap 完全相同；`chk_probe_water`（用 manual water.chk）频率/能量完全相同；`chk_refine_sp` 复现 Link1 SP（Δ=0）；unfchk 回读成功。
- G16 A.03 fchk 的标题/Method/Basis 头字段及 `Number of atoms` 等都由 formchk exit 0 生成；详见集成文档。

## 5 · 锁屏测试

- **locked01（无效的锁屏证据，保留）**：`quantum launch --delay 60` 于 16:34:19 开始等待；Gaussian 16:35:20–16:35:51 运行成功。锁屏监控记录首次锁屏 16:38:45（16:38:55 短暂解锁、16:39:02 再锁、16:40:17 解锁）——锁屏发生在计算结束之后，**不能作为锁屏计算证据**。延迟 60 s 参数本身被证实生效。
- **locked02**：只准备了输入，未启动（准备阶段用户未就绪，未使用）。
- **locked03（有效）**：watcher 16:45:57 启动；16:46:04.478 检测到 LogonUI（锁屏）；等待 3 s 后 16:46:07.775 启动 `g16.exe`（execution started_at 16:46:07），16:46:18.610 结束，**结束后仍 locked**（locked_after_run=true）；state normal、returncode 0、SCF −76.4089539737 Eh、频率 [1712.923, 3727.7901, 3849.7982]、虚频 0、execution elapsed 10.72 s。无人工操作。证据：`D:\MolRelayTests\locked03\lockwatch.jsonl`、`trigger_result.json`、execution.json、analysis.json。

## 6 · 异常处理与恢复（真实 + 模拟）

| 场景 | 方式 | 结果 |
| --- | --- | --- |
| 无 GAUSS_EXEDIR | 真实（auto01 首次） | exit 2057；日志 No executable for file l1.exe；修复环境注入后成功 |
| 非法 route 关键字 | 真实 anomaly01：`BadKeyword` | exit 2057，`QPErr`，`Error termination via Lnk1e`；解析 status=error、diagnosis=input |
| 运行超时 | 真实 anomaly02/03：timeout 3 s | process=timeout，杀进程树；修复后 anomaly03 无残留 |
| 上传中断 | 真实 recovery01：第 2 个 /parts 注入 ConnectionResetError | 第 1 轮 running 保留 pending；第 2 轮断点续传、succeeded、single attempt；第 3 轮无重算 |
| 丢失 finish 应答 | 真实 recovery02：服务端已接受后抛 TimeoutError | 状态已 succeeded；下一轮只从 delivery.json 重放、0.0 s、runner 禁止重算、single attempt |
| claim 后 worker 崩溃 | 单元 test_gworker.test_restart_never_relaunches + test_queue 同类 | 不重算；`Result(error="interrupted")` → failed/interrupted |
| 取消 | 单元 test_cancel_timeout_exit / test_cancelled_delivery / test_timeout | 心跳非 running → 杀进程树 → state=cancelled，不覆盖控制端 |
| SCF/优化收敛失败、内存、磁盘、checkpoint、输入错误 | 单元 test_failure_classification（glog diagnosis）/ test_quantum | 分类到 scf/optimization/memory/disk/checkpoint/input，并给建议 |
| 日志截断/错误日志/错误签名 | 单元 test_log / test_reject_wrong_log / test_scientific_failure_is_visible | incomplete→拒绝交付；error→scientific_status=error 仍交付 |

## 7 · 自动化检查

```text
Ran 69 tests in 14.241s — OK
ruff check . → All checks passed
ruff format --check . → 45 files already formatted
mypy molrelay → Success: no issues found in 19 source files
python -m compileall -q molrelay → OK
```

新增/扩展测试：`tests/test_progress.py` 26 个（增量、跨 chunk、终止、错误、累计计数）、`tests/test_winenv.py` 5 个（发现、ini、version、warnings、env）、`tests/test_gworker.py` 6 个（自动领单回传、重启不重算、超时、断网 finish 重放、引擎隔离、claim 365）、`tests/test_quantum.py` +2（monitor progress/evidence、finalize_run）。

GitHub Actions：[Validate MolRelay run 50604400699](https://github.com/CubicZnS/molrelay/actions/runs/50604400699) 对提交 `e7732d3` 在 `windows-latest` 与 `macos-latest` 均 completed/success；Windows 的 demo、water prepare、quantum prepare，macOS 的 demo 与 quantum draft 全部通过。

## 8 · 验收表

| 验收项目 | 实际状态 |
| --- | --- |
| GitHub 项目下载 | ✅ 已通过（git clone 2895243 → D:\MolRelay；GitHub OAuth） |
| Python 开发环境 | ✅ 已通过（Python 3.12.10 venv；依赖齐全） |
| Gaussian 安装检测 | ✅ 已通过（winenv 自动发现 D:\G16W，Rev A.03，formchk） |
| 自动生成输入文件 | ✅ 已通过（quantum prepare/draft；指纹标题、资源、SMD/NPA/refine） |
| 真实 Gaussian 自动启动 | ✅ 已通过（files 命令行；无 GUI） |
| 无需操作 GaussView | ✅ 已通过（全部自动运行 console 0 B，无弹窗） |
| 水分子真实计算 | ✅ 已通过（manual/auto01/auto02/locked03） |
| 手动与自动结果对照 | ✅ 已通过（ΔE=0，Δfreq=0，Δgeom=0） |
| 日志实时监控 | ✅ 已通过（progress.jsonl 29 条；phase/SCF/opt/收敛/频率） |
| 能量提取 | ✅ 已通过（SCF、ZPE、enthalpy、Gibbs） |
| 频率提取 | ✅ 已通过（water 3、methane 9、ethanol 21、ethanol_water 21） |
| 检查点验证 | ✅ 已通过（formchk、unfchk、Geom=Check 独立 Freq、Link1） |
| 锁屏计算 | ✅ 已通过（locked03：锁屏中 16:46:07–16:46:18 完成） |
| 异常处理 | ✅ 真实（GAUSS_EXEDIR、非法关键字、超时）+ 单元（SCF/优化/取消/截断等） |
| Worker 自动领单 | ✅ 已通过（auto02 全链路 HTTP） |
| 结果自动回传 | ✅ 已通过（分块校验、fetch 12 类文件） |
| GitHub 代码推送 | ✅ 已通过（commit e7732d3 → origin/main；Actions run 50604400699 success） |
| Windows 自动化测试 | ✅ 已通过（69 tests + scripts） |
| macOS 兼容性测试 | ✅ 已通过（Actions run 50604400699：macos-latest success；本地为 Windows） |

## 9 · 未完成 / 待后续

- **Mac mini / Tailscale 三机联调**：本机未安装 Tailscale，无法访问 Mac mini。已在 Windows 本机用 loopback HTTP 验证提交→claim→Gaussian→回传→fetch 全链路；远端 HTTPS（Tailscale Serve）与真实断网未验证。
- **登录后自动启动**：scripts\install-login-task.ps1 / uninstall-login-task.ps1 已开发并语法检查，但没有注册（修改计划任务需先说明影响并获确认）；未做重启/注销后的恢复实测。锁屏下运行已实测。
- **未做**：大规模/长时计算、真实断网（只做 loopback 字节注入）、远程取消的物理验证；Gaussian 16W 在 Session 0 服务中运行；多用户并发。
- **监控的 CPU 统计**：本机 psutil 7.2.2 的 Process.cpu_times/cpu_percent 对子进程返回 0（Windows 11 26300 上实测），因此 execution.json 记录 peak_rss_bytes、peak_system_cpu_percent、peak_cpu_*（可能为 0）、以及 Gaussian 日志的 job_cpu_seconds。内存峰值在 locked03 捕获 188,596,224 B。不要把 peak_cpu_percent 当作完整 CPU 计量。
- `quantum analyze --target minimum` 对 refine 末段为 SP 会 review（见 §2）；ONIOM 多层仍 review；这些是既有语义。
- 自动重算/替代方法/自动重试未启用（需要人工复核）。

## 10 · 数据位置

- `D:\MolRelayTests\manual` — 手动参考（water.gjf/log/chk；analysis/）
- `D:\MolRelayTests\auto01` — quantum launch 自动；同目录 `auto01-attempt1-missing-gauss-exedir`
- `D:\MolRelayTests\auto02` — 队列提交→gworker→Gaussian→fetch（output/）
- `D:\MolRelayTests\locked01`（无效锁屏时序）、`locked03`（有效锁屏）、`locked02`（未用）
- `D:\MolRelayTests\recovery01`、`recovery02`
- `D:\MolRelayTests\methane`、`ethanol`、`ethanol_water`、`refine_water`、`chk_restart`、`chk_probe_water`、`chk_refine_sp`、`formchk`
- `D:\MolRelayTests\anomaly01`、`anomaly02_timeout`、`anomaly03_timeout`、`stdio_probe`
- `D:\MolRelayTests\extra_tests_summary.json/.md` — g16-tester 的机器可读汇总

## 11 · 2026-12-23 timeout and geometry review

On win01, all 91 unit tests passed with Python 3.12.10. A separate physical
files-mode run of `examples/quantum/water.json` used the default launch limit.
`D:\MolRelayTests\timeout-review-lu9o2xh5\water\execution.json` recorded
`timeout_s=604800`, a normal process exit and 12.83 seconds elapsed.
The sections-v3 review returned normal, with final SCF energy −76.4089539737 Eh
and modes 1712.923, 3727.7901 and 3849.7982 cm⁻¹. This was a direct Windows
launch. The reflected-geometry and conflicting CDXML checks used synthetic fixtures.

## 12 · 2026-12-24 M3 research batch validation

On win01, an isolated checkout at `D:\MolRelayM3test` (commit c783635, transferred
as a local git bundle) used the existing `D:\MolRelay\.venv\Scripts\python.exe`
(Python 3.12.10) and the discovered Gaussian 16 Revision A.03 at
`D:\G16W\g16.exe`. The deployed checkout and queue were not changed.

- 106 unit tests passed in 22.475 s; `ruff check .`, `ruff format --check .` and
  `mypy molrelay` succeeded.
- A temporary in-process loopback controller (`local_queue`, SQLite inside the
  validation directory) submitted batch `a3d59aca488a4de5b0bccec1a845537c` (label
  "M3 Windows batch", budget max_jobs=2 max_parallel=1). Step `w001` was
  `examples/quantum/water.json` Opt Freq, B3LYP/6-31G(d). Step `w001-sp` had
  `after=[w001]` and `geometry_from=w001`, task=sp, B3LYP/Def2TZVP. No production
  queue, listener or service was touched.
- After submission the counts were queued 1 / waiting 1. The first worker cycle
  (worker name `m3validation`) succeeded and the batch showed succeeded 1 /
  queued 1. The second cycle could only claim `w001-sp`, returned succeeded, and
  the batch view became state `complete`, counts succeeded 2, missing []. Both
  steps had scientific_status `normal`.
- `fetch_batch` wrote both step directories under
  `D:\MolRelayTests\m3batch-2pgyrs68\download`: w001 job.log 117251 B, job.fchk
  102332 B; w001-sp job.log 27402 B, job.fchk 160917 B. Its summary reported
  downloaded `["w001","w001-sp"]` and missing `[]`.
- This covers one physical 16W water validation of the batch path (a real Opt Freq
  followed by its geometry-derived SP). The Mac mini/Tailscale production path was
  subsequently exercised (§13); the panel batch page (added later in panel 2.0 build 11)
  and sign-out/reboot were not covered by that run.
  Review, failure, cancellation and restart branches were covered with synthetic
  fixtures in the 106-test suite.

## 13 · 2026-12-24 production HTTPS three-host M3 run

After that isolated run, the three hosts were updated: the Mac mini controller
was restarted on dd275d2 (its jobs table migrated and `/batches` returned 401
instead of 404), Windows `D:\MolRelay` was fast-forwarded to df8a9c7 and the
worker restarted on that code, and the MacBook panel was rebuilt as build 6.

From the MacBook, batch `365db998008d4790a3a4bed62aa933b3` was submitted over
`https://mac-mini.tailbe3bf4.ts.net:8443`: w001 water Opt+Freq, w001-sp after
w001 via geometry_from (Def2TZVP SP). The live states were queued 1 / waiting 1,
then running 1 / waiting 1, then w001 succeeded normal with w001-sp running, then
state complete with counts succeeded 2 and missing []. Both scientific_status
were normal. Six artifact files were downloaded over HTTPS in 512 KiB parts and
all sha256 values matched the worker manifest: w001 log 117711 B, chk 700416 B,
fchk 102332 B; w001-sp log 27632 B, chk 757760 B, fchk 160917 B. Evidence is in
`runs/m3-production-2026-12-24/` (ignored by Git).

The Tailscale path was via DERP and slow: one 512 KiB part took up to ~30 s and
some stalled. The old 8 s HTTP socket timeout was raised to a configurable
default 120 s (df8a9c7). The final download used 60 s hard per-part timeouts with
retry; automatic retry in `fetch_batch` is not implemented. A panel 2.0 build 11
batch preview/submit dialog was added after this run; a batch-level page and
Windows login task remain unbuilt/not registered, and a restart or sign-out was
not re-tested.

## 14 · 2026-12-24 v0.5 electronic-structure files — source only, no 16W run (superseded by §15)

v0.5 adds an optional `gaussian-v1` `cubes` field for raw total SCF electron
density and HOMO/LUMO cube files (`cubegen.exe` after formchk) plus full orbital
level arrays, frontier orbital numbers, `electron_count`, `step-N.orbitals.csv`
and the `electronic-v1` claim capability. Shared contracts, validation, the
fixed-name chunk allow-list and the panel selectors are described in
[Electronic-Structure.md](Electronic-Structure.md).

On macOS the suite had 119 tests OK (11 new synthetic cube tests, loopback HTTP
only), with Ruff check/format, mypy and compileall passing. **There was no
Windows 16W run:** win01 was unreachable on 2026-12-24 and the operator waived
physical testing for this stage. No real cubegen.exe command, cube file,
Windows suite run or three-host deployment happened; all cube fixtures are
labelled synthetic. The prior qualified water references are unchanged because
`cubes="none"` is omitted from the fingerprint. Before calling this qualified,
run `quantum doctor` (cubegen field), a water SP with `cubes="density+frontier"`
and check the 80³ grid, electron integral, orbital normalisation, chunk transfer
and review status.

## 15 · 2026-12-24 晚 v0.5 cube and v0.6 conformer 16W validation

win01 returned to Tailscale. The Mac mini controller was already on 74be614 (with the
empty-capability Ticket serializer), the Windows checkout was fast-forwarded df8a9c7→4b38c40
and the worker restarted (127 tests OK on Windows; after the subsequent cube fix the suite
was 127 tests OK in 23.9 s again on b1f10ff). `quantum doctor` found
`D:G16Wcubegen.exe` beside g16.exe and reported no warnings.

- **v0.5 cube, first attempt** `c7819fa65c478ef4a73274512aa85728`: water SP B3LYP/6-31G(d),
  `cubes=density+frontier`, HOMO/LUMO cubes good (norm 0.99999 / 0.99915), but density
  integral 7.99679 e vs 10 e → scientific_status `review`. Cause: cubegen `density=scf`
  uses the frozen-core (valence) density by default. Fine 120³ grid did not change it
  (9.999 e from the frozen-core cube); FDensity=SCF gave 9.9902 e on 120³ and 9.9388 e on
  the default 80³ grid. Commit `b1f10ff` changes the fixed kind to `FDensity=SCF`.
- **v0.5 cube, after fix** job `7f175262f666e4c28ca9a39a86bb022d`: succeeded, scientific_status
  `normal`, issues []. 80×80×80 grid: density.cube 6,835,629 B, ∫ρ = 9.938826 e (10 expected);
  homo.cube 6,835,612 B, ∫|φ|²=0.99998899, orbital 5, −0.29293 Eh; lumo.cube 6,835,612 B,
  ∫|φ|²=0.99914570, orbital 6, 0.07944 Eh; gap 10.13270 eV. job.log 21,505 B, job.chk
  659,456 B, job.fchk 96,413 B; cubegen returncode 0 (1.27/1.17/1.16 s), formchk 0.
  The six artifacts were downloaded with the standard chunk verifier into
  `runs/v05-cube-validation-2026-12-24/` (ignored by Git).
- **v0.6 conformer summary** batch `ca3f6e3661d14b76a924e466bca3684d`: SMILES CCO, ETKDGv3
  conformers=2 (seed 1729), parallel 1, OptFreq B3LYP/6-31G(d), gas phase. Both c001 and
  c002 ended succeeded/normal; state complete, missing []. fetch_batch downloaded both and
  `batch conformers` gave status complete: 2 candidates, 2 eligible, 2 groups; c002
  G −154.979225, c001 G −154.979221 Eh, ΔG 0.010502 kJ/mol (0.00251 kcal/mol), weights
  50.106/49.894%, 0 imaginary modes, 298.15 K, 1 atm. The geometries are mirror-related
  OH-torsion conformers; proper-rotation dedupe leaves them separate (g=1) — a real example
  for the documented symmetry/degeneracy limitation. Evidence:
  `runs/v06-conformer-validation-2026-12-24{-summary}/` (Git ignored).

Both validations are water/ethanol-level evidence, not a general accuracy benchmark.

## 16 · 2026-12-25 停电恢复与 Windows 登录任务

- 18:13:49–52 停电：Windows 19:35:31 重启（Kernel-Power 41 意外关机），Mac mini 19:47:23 重启。Mac mini controller/notify 已由 LaunchAgent 于 19:48:44 自动恢复。Windows gaussian-v1 worker 未自动恢复（登录任务未注册）；队列停在 81ea…（12 succeeded：9 normal、3 review；c013 running/stale；c014–c020 queued）。20:00 通过 start_win01.py 以 stdin 的 Worker 口令重新启动 worker：c013 记为 failed/interrupted（不重算），随后领取 c014（attempt 46ea5e92…）。
- 已获操作者确认并注册用户级计划任务 `MolRelay Gaussian Worker`：AtLogOn（ZHANGZIMO\666，Interactive，Limited），action `cmd.exe /c ""D:\MolRelay\scripts\gaussian-worker.cmd" "https://mac-mini.tailbe3bf4.ts.net:8443" --name win01"`，无执行时限，MultipleInstances IgnoreNew，RestartCount 3 / RestartInterval 1 min。
- 安装脚本原先的 `/c "<worker>" "<url>" --name win01` 有 4 个引号，cmd.exe 会剥掉首尾引号 → “文件名、目录名或卷标语法不正确”，手动 Start-ScheduledTask 得到 LastTaskResult=1。修正为外层再包一对引号后重新注册；`Start-ScheduledTask` 在 Session 1 启动 cmd → .venv python → `-m molrelay worker --engine gaussian-v1 …`，停在 Worker 口令提示（任务 State=Running，LastTaskResult=267009）。
- 测试未输入口令；Stop-ScheduledTask 后两个等待口令的 python 进程仍存活，已按命令行确认身份后 Stop-Process 清理；原 c014 worker 和 g16 继续运行未受影响。没有做实际的注销/重新登录验证。当前 AutoAdminLogon=0，重启后需有人登录才触发；每次登录仍要在控制台输入 Worker 口令。D:\MolRelay 仍是 8f933c5，只同步了修正的 install-login-task.ps1，没有整体更新该 checkout。

## 17 · 2026-12-25 晚 · Windows Credential Manager 登录启动

- 已把 win01 worker 口令（27 字符）作为 generic credential `MolRelay/win01-worker` 存入 Windows Credential Manager（用户 666）。脚本 `scripts/windows-worker-login.py`：`store` 从 stdin 读口令（不进命令行）、`check` 只报长度、`delete`、`run` 读凭据后运行同一 gaussian-v1 worker。SSH 会话调用 CredWriteW/CredReadW 返回 1312 (no logon session)，所以 store/check 用临时交互会话计划任务执行；临时 b64 文件和任务已删。
- 新 `run`：先把 repo root 加入 sys.path（scheduled pythonw 从 scripts\ 启动时找不到 molrelay，已由测试发现并修正）；pythonw 无 stdout/stderr → `%LOCALAPPDATA%\MolRelay\win01-login.log`；`--data`/`--once` 仅供测试。
- install-login-task.ps1 默认改为 credential 模式：`pythonw.exe "…\scripts\windows-worker-login.py" run "https://...:8443" --name win01 --target "MolRelay/win01-worker"`，WorkingDirectory=D:\MolRelay，其余设置不变（AtLogOn，Interactive，无时限，IgnoreNew，3×1min）。`-Prompt` 保留旧的 gaussian-worker.cmd 口令提示模式。
- 沙盒验证：临时交互任务以 pythonw 跑 run，读取 Credential Manager 成功（log: len=27）→ 对 127.0.0.1:8765 临时 claim stub（返回 null）做一次 --once → LastTaskResult=0；test data 用临时 --data 目录，未碰真实 queue（当前 worker/c015 未受影响）。未做真实注销/登录；未启用自动登录（AutoAdminLogon=0；空密码 LogonUser 返回 1326）。

## Dual Worker local validation

2026-12-27 · Panel 2.0 build 59 source, macOS only. No production controller
or scheduled task changes. No second Windows Worker or Gaussian process was
started for this validation.

- All 204 local tests passed. Ruff checks and formatting, mypy, compileall,
  Swift type checking, plist validation and JavaScript syntax checks passed.
- Temporary SQLite and real loopback HTTP with simulated Windows capacity.
  The two synthetic water runners overlap at a barrier, heartbeat independently,
  and return separate results. Tests exercise simultaneous claims, duplicate
  slot exclusion, lost claim response replay, stale reservations, CPU, memory,
  disk and batch limits, cancellation fencing and cleanup selection. SSH cleanup
  and process termination are mocked.
- Headless Chrome with synthetic snapshots at 880 and 1280 px. Checked primary
  only, expired secondary heartbeat, both running and English/Chinese switching.
- Before enabling production concurrency, qualify two small public water jobs
  on an isolated Windows queue. Verify distinct processes, scratch, checkpoint
  and returned artifacts, compare results with serial baselines, then cancel
  one test attempt and confirm its peer finishes. Check host memory and disk
  pressure through Gaussian and cube postprocessing. This remains untested.

### Windows physical follow-up · 2026-12-27

On the licensed host, a separate loopback queue ran the public water Opt+Freq
fixture with one thread and 1 GB per job. A serial baseline took 11.59 s.
Two simultaneous Gaussian processes in separate attempt directories took
20.39 s and 20.27 s. Both jobs terminated normally, returned log, chk and
fchk files and matched the baseline final SCF energy and all three frequencies
at the recorded precision. The host was also running an unrelated production
job. These times are not a throughput benchmark. Physical cancellation while
a peer runs, cube peak memory and unattended restart remain unverified.

The mini's controller and contracts were upgraded after a verified SQLite
backup. The original win01 attempt continued heartbeating with the same ID.
The guarded endpoint rejected 16 + 12 GB and admitted 12 + 12 GB in a
separate test queue. The primary initially used the legacy claim route.
The secondary runs from a separate Windows directory via the
`MolRelay Gaussian Worker win02` task. Both slots reported fresh heartbeats
while the 16 GB primary job held its reservation.

The secondary task was updated in place to use the same user logon trigger
as win01, with StartWhenAvailable, priority 4, IgnoreNew and no time limit.
Task readback confirmed the enabled trigger, unchanged action and unchanged
last run time. Both Worker PIDs were preserved. The signed panel build 59
replaced build 58 and its installed probe reported both slots. No reboot
or sign-out test was performed during active calculations.


### Balanced slot handover · 2026-12-27

- Before the change the older primary ran in session 0 and the secondary in
  session 1. Both were Normal with all 16 CPUs allowed. During 32 half-second
  samples when the secondary consumed under 0.45 logical CPUs, the four
  efficiency CPUs averaged 3.89 busy and the performance CPUs 0.16 combined.
  This is aggregate evidence of skew, not per-thread tracing or a causal test.
- The two SCF helper processes each committed roughly 13.5 GiB, with much
  smaller working sets. Windows reported a system-managed pagefile. The new
  admission check reserves 2 GiB per slot over the request plus 512 MiB
  system-wide. This is a preflight estimate, not a quota or a guarantee.
- The Windows topology probe verified separate masks 0,1,4,5,8,9,12,14 and
  2,3,6,7,10,11,13,15. Each contains three whole SMT cores and two efficiency
  cores. Local Python child processes inherited each mask and the parent
  restored all 16 CPUs. The pressure test left an isolated 12 GB job queued.
  No extra Gaussian test job was launched under high commit pressure.
- 210 tests on macOS, 24 focused tests on Windows, Ruff, mypy and compileall
  passed. The mini's temporary queue verified legacy ticket replay, heartbeat,
  finish, HTTP 426 on a new legacy poll and admission on the v2 route.
  Production controller reload preserved both attempts and heartbeats.
- Both existing logon tasks were updated in place for interactive `--dual`
  launches at scheduler priority 4. A one-shot watcher waits for each older
  worker to exit after handoff before starting its updated task. Old task
  inputs, current CPU affinity and system pagefile settings remain unchanged.
  Compare matched workloads after both slots switch before claiming a speedup.
- The legacy session's journal needed Modify access for the scheduled task
  account on the slot root and its immediate files. The original ACL was
  saved before the change. Both logon tasks remain non-elevated.
  A temporary observer verified the older process directories across
  sessions. Its identity file was removed after the secondary started.
- At 20:00 local time, the secondary picked up a real 12 GB Opt+Freq job.
  Both its Gaussian parent and helpers used the second mask. The legacy
  primary kept its original PID and mask. Across 40 samples about 750 ms
  apart, their mean private commitments were 13.74 GiB (primary) and
  13.92 GiB (secondary). Free commit reached a low of 0.81 GiB with
  21.98 GiB or more physical memory available. Windows had expanded its
  managed pagefile to 6501 MiB. No pagefile configuration was changed.
- In a later 50-interval sample (primary L1110, secondary L502),
  CPU-time deltas averaged 3.08 and 3.61 logical CPUs respectively,
  with host CPU use averaging 44.16%. Both committed 13.74 GiB privately.
  Different calculation stages and the legacy primary preclude drawing
  throughput conclusions. An interactive non-elevated probe verified that
  the next primary can identify and measure the secondary without an observer.

### Gaussian launch and pause correction · 2026-12-27

The previous mask excluded logical CPU 15 on the primary. A 1 GB water job
reproduced 0xC0000005 even alone. Swapping masks moved the fault between
directories. Swapping CPUs 14 and 15 moved it again. Changing the mask
after the first log write also crashed a link. Both slots now retain the
last whole core and still request eight threads each. This is a workstation
observation, not a claim about the internals of Gaussian.

One paired 12 GB trial exited mid-run and a repeat passed. Admission now
uses only measured commit, with no projected pagefile growth. The slot
stops after two consecutive failed attempts or one nonzero exit with zero
log bytes. After diagnosis, archive the affected slot's failures.json and
start its logon task. Do not remove pending.json or retry a ticket in place.
Local suite 213 passed. Windows focused suite 26 passed.

After that mask correction, a 12 GB / 8-thread water Opt+Freq on each slot
returned normal: win01 20:36:24-43 (18.69 s, 5 SCF events, 117297 log bytes),
win02 20:36:58-37:17 (18.88 s, 5 SCF events, 117334 log bytes); both
formchk runs exited 0 and wrote a 102332-byte fchk. The runs were 34 s
apart, so this confirms the launch placement, not simultaneous throughput.
Commit free was about 11-12 GiB while each ran.

The 12 `engine_failed` steps v10-c001..v12-c004 were then recovered, one
request per step, preserving the step key as the one-step batch label and
the identical 12 GB request (the old job IDs remain failed and are linked
by `recovered_from`). The new job IDs, in step order, were:
30c4f8c7802bf5ac5579844248d7b33a, 876726fbe10545e9e0f2ec5485186851,
43fa57482ca608306230de43c4172143, deac44570764dc5c0ff371c5b6b250b3,
8c801e127723f0f3b9173a7cddd5cee0, 913b18e8d53b48af7cf6f46db1966aec,
c3b82b650c58fc0dd0e1be4b954fc03f, 5ee1a15841949ea5f043152f435f3cbf,
213569ba435d8c8e7769a7ff6074b6f7, b0b8e389c139053b6c500a822c5b6e80,
d00bd9eb72fc5c9bde5a163516d53ed7, 45e2ed3a49a3d3271518ca910347059b.

The workers were started again at 20:45; win01 claimed v10-c001 with
logical CPUs [0, 1, 4, 5, 8, 9, 12, 14, 15] and both slots reported fresh
heartbeats. With that 12 GB job running, commit free was 11.52 GiB and
win02 remained without a claim: measured headroom, not a projected
pagefile, decides when the next 12 GB job may start.
