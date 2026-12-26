# 电子结构文件 · electron density 与 HOMO/LUMO cube（v0.5）

2026-12-24。这是 ChemDraw 研究计划 §4.2「电子结构 M2–M4」中**只需要文件、不做可视化**的一部分。
源码已实现并先用合成日志、合成 cube 与本地 loopback 队列验证。**2026-12-24 晚 win01 恢复后，已在 Windows 11 + Gaussian 16W A.03 上完成 water SP `cubes="density+frontier"` 的实机验证，状态 normal**（见文末「16W 实测」）。就这项范围而言是「实机核对通过」。

## Electron Cloud

面板 2.0 build 34 起，在已回传任务详情顶部点击「电子密度」「HOMO」或「LUMO」，即可在独立窗口查看本机文件。分自旋结果分别显示 α、β。点击其他文件会替换当前窗口。未下载时先点「下载结果」，未申请 Cube 的任务可用下载后的 fchk 追加生成。

面板优先使用记住的结果目录，其次检查下载、桌面下的 `MolRelay-任务ID`。其他位置点「选择结果目录」，选择包含 provenance.json、electronic.json 和 Cube 的文件夹。面板核对任务 ID、固定文件名和记录的字节数，不重复计算文件摘要。原始检查未通过的文件会标明「需复核」。渲染不代表科学检查通过。

查看器离线运行，只接收所选文件。上限为 64 MiB、400 万体素。密度图默认不启用视觉夸张。轨道按 |ψ| 采样，用双色区分正负相位，粒子数量不代表电子占据数。

## 范围

`gaussian-v1` 增加一个可选的严格字段 `cubes`，默认 `"none"`。取值：

| 取值 | 回传的文件 | cubegen kind |
| --- | --- | --- |
| `none` | 无 | — |
| `density` | `density.cube` | `FDensity=SCF`（全电子密度，含芯电子） |
| `frontier` | 见下 | `MO=HOMO` / `MO=LUMO`（两个自旋区块时用 `AMO=` / `BMO=`） |
| `density+frontier` | 以上全部 | 以上全部 |

**前线轨道文件名**由日志实际打印的自旋区块决定，不靠多重度猜：

- 只有一个 alpha 占据区块（通常的闭壳层 RHF/RDFT）：`homo.cube`、`lumo.cube`。
- 同时有 alpha、beta 区块（例如 UHF 单重态，或通常的开壳层）：
  `alpha_homo.cube`、`alpha_lumo.cube`、`beta_homo.cube`、`beta_lumo.cube`。
  若某自旋通道没有占据轨道（如 H 原子的 beta 通道），则不生成该通道的 HOMO。
- 轨道号来自打印的本征值：HOMO = 占据轨道数（按自旋分别计数），LUMO = HOMO + 1。

不申请 cube 时，既有请求字节不变，旧的水分子 deck 哈希与模板资格不变。申请 cube 的请求进入
`fingerprint()` 的摘要，因此不能用旧 water 参考 hash 冒充资格；只有本次 16W 实测过的精确
water SP + `density+frontier` deck（sha256 `a2aa7543…89512`）被列为「实机核对通过 · 仅水 SP cube 参考输入」，
其他 cube 组合仍显示「可预览」。

## 生成方式（在 Windows worker 上）

1. Gaussian files 模式结束、`formchk.exe` 生成 `job.fchk`。
2. 若 `cubes != "none"`，`quantum.finalize_run` 用固定 argv 调用 g16 同目录的 `cubegen.exe`：

   ```text
   cubegen.exe 0 FDensity=SCF job.fchk density.cube 0 h
   cubegen.exe 0 MO=HOMO   job.fchk homo.cube    0 h
   cubegen.exe 0 MO=LUMO   job.fchk lumo.cube    0 h
   ```

   **实测注意：** Gaussian cubegen 的 `density=scf` 默认是冻结芯密度（water 只积出 7.99679 e）。必须用这里的 `FDensity=SCF` 才是全电子密度；实测默认 80³ 网格的 water 密度积分为 9.9388 e（与 10 相差 0.61%），fine 120³ 为 9.9902 e。
   cwd 是任务目录，环境沿用 `GAUSS_EXEDIR`/`PATH` 与任务私有 `GAUSS_SCRDIR`。
   `0` 表示 cubegen 标准自动 80³ 网格（不论体系多大，点数固定，约 7–10 MB/文件）；`h` 带 Gaussian 头。
   每条命令 600 秒超时；超时或非零返回删除半成品、记 issue 并把科学状态降为 `review`。
   没有 `cubegen.exe`、没有 `job.fchk`、残留同名文件都会记录并降为 `review`，不会静默跳过。
3. 新的固定文件名进入 512 KiB 分块通道的允许清单（`transfer.NAMES`）：`density.cube`、
   `homo.cube`、`lumo.cube`、`alpha_homo.cube`、`alpha_lumo.cube`、`beta_homo.cube`、`beta_lumo.cube`。
   服务端仍只接受请求可能产生的那组名字；没有申请 cube 的任务上传 cube 会 422。
   已回传的原始 `job.log`、`job.chk`、`job.fchk` 不变，`job.fchk` 本来就是其他工具的下游入口。

`winenv.discover()` 现在同时报告 g16 同目录的 `cubegen.exe` 是否存在。它不要求安装 GaussView。

## 单位与核对

Gaussian cube 文件全部用原子单位：原点与步长向量为 bohr，密度为 e/bohr³，轨道振幅为 bohr⁻³ᐟ²。
日志里的轨道本征值与 SCF 能量是 Hartree；导出的 CSV 同时给出 eV，换算用 27.211386245988 eV/Eh。
**HOMO–LUMO gap 只是轨道本征值之差，不是吸收峰**。没有渲染等值面，也不设/记录等值面阈值。

`finalize_run`（以及下载后的复核）对每个 cube 做以下检查，任一项失败都会追加 issue 并把状态降为 `review`：

- 头部：原子数、原子序数顺序与请求/日志几何一致（坐标 bohr→Å 比较，容差 0.002 Å），网格完整；
- 电子密度：∫ρ dV 与 `sum(Z) − charge` 相差不超过 1%；密度头原子数为正；
- 轨道：头原子数为负；MO 头恰好一个轨道、编号等于日志 HOMO/LUMO 轨道号；∫|φ|² dV 在 1 ± 2% 内；
- 任何截断、非 ASCII、非有限数、网格过大（>4,000,000 点）或文件 >128 MB 都拒绝读取。

`analysis.json` / analysis 目录新增：

- 每段 `orbitals`：`alpha`/`beta` 的 `occupied` 与 `virtual` 本征值数组（Hartree，来自日志）；
- `alpha_frontier` / `beta_frontier` 增加 `homo_orbital`、`lumo_orbital`（1 基）、
  `occupied_count`、`virtual_count`；原有 `homo_hartree`、`lumo_hartree`、`gap_eV` 保留；
- 每段 `electron_count` = 原子序数之和 − 电荷；
- `step-N.orbitals.csv`：`spin,orbital_index,occupation,energy_hartree,energy_eV,frontier`，
  其中 `frontier` 标 HOMO/LUMO，其他留空；只对日志实际打印的区块写行。

`review.assess` 现在核对占据轨道数与电子数：只打印 alpha 区块时按受限闭壳层 `N/2` 计算；
两个区块时用 `(N ± (multiplicity−1))/2`。它们与电荷/多重度不符会进入 `review`。
申请了 `frontier` 但日志没有 alpha 前线轨道（或在有 beta 通道且有 beta 电子却缺 beta 前线轨道）也会进入 `review`。

## 交付与界面

- `finalize_run` 写 `electronic.json`；`deliver` 将它合入 `analysis["electronic"]`，并放在 `summary["electronic"]`
  顶层（summary 过大被压缩时也不丢失）；`download_result` 重新分析日志后把它恢复并另写 `electronic.json`。
- `electronic.json` 记录 `requested`、电荷、多重度、电子数、`spin_channels`、每条命令的返回码/耗时/
  stderr 尾部、每个文件的 `grid`、`value_unit`、`min`/`max`、`integral_electrons` 或 `integral_squared`、
  `orbital_number`、`energy_hartree`、`bytes`、`ok`。没有生成的文件只在 `issues` 里说明。
- 面板新增「电子结构文件」下拉框（单任务与「新建研究批次」都有）；下载后的结果页显示文件名、kind、
  网格、积分/归一化、轨道号与校验状态。**不绘制轨道或密度等值面**——按操作者要求只交付文件。
- CLI：`quantum draft ... --cubes density|frontier|density+frontier`；`batch build ... --cubes ...`；
  `quantum analyze` 会导出上述 CSV 和段落字段，但没有 `job.fchk` 时不能生成 cube。

## 能力协商与部署顺序

`Claim` 增加可选的 `capabilities` 列表，唯一值 `electronic-v1`。新的 Gaussian worker 在 claim 时声明它；
控制端的 `/claim` 只在 worker 声明 `electronic-v1` 时才把 `cubes != "none"` 的任务发出去。
旧 worker 不会领取自己无法解释的 cube 请求，任务保持 queued。该字段随 claim/ticket/delivery 共享，
旧控制端不认识新字段会拒绝新 claim，因此**部署时必须先更新 Mac mini 控制端，再更新 Windows worker 与面板**。空的 `capabilities` 不写入 Claim/Ticket/Delivery JSON，所以新控制端仍能向未升级的 worker 返回它认识的旧式 ticket，普通非 cube 任务不会因升级而中断。
`none` 的普通任务仍可被旧 worker 领取（Capability 是新增字段，旧端已知的 Claim JSON 仍可解析）。

## 16W 实测（2026-12-24）

win01 恢复在线后，三端更新到当前代码（Windows 从 `df8a9c7` 快进到 `b1f10ff`，127 tests OK，worker 以 `electronic-v1` 能力重启）。
真实 Windows 11 + Gaussian 16W A.03 的 water SP `cubes="density+frontier"`（B3LYP/6-31G(d)，2 核 1 GB）：

- `quantum doctor` 找到 `D:\G16W\cubegen.exe`（与 g16.exe 同目录）。
- 第一次任务 `c7819fa65c478ef4a73274512aa85728` 传输 succeeded 但 scientific_status 为 `review`：
  cubegen 默认 `density=scf` 是冻结核密度，∫ρ = 7.99679 e，比 10 少约 2 e（正是氧 1s 芯电子）。这个问题是实机验证才暴露的。
- 改用 `FDensity=SCF`（commit `b1f10ff`）重跑任务 `7f175262f666e4c28ca9a39a86bb022d`：`succeeded`/`normal`、issues []。
  80×80×80 网格；`density.cube` 6,835,629 B，∫ρ = 9.938826 e（预期 10 e）；
  `homo.cube` 6,835,612 B，∫|φ|² = 0.99998899，轨道 5，−0.29293 Eh；
  `lumo.cube` 6,835,612 B，∫|φ|² = 0.99914570，轨道 6，0.07944 Eh；gap 10.13270 eV。
  `job.log` 21,505 B、`job.chk` 659,456 B、`job.fchk` 96,413 B；三条 cubegen 命令返回 0，约 1.2 s/条；formchk returncode 0。
- 通过标准分块下载做 sha256 校验并写入 `runs/v05-cube-validation-2026-12-24/`（Git 忽略）：16 个文件的电子结构元数据、analysis 和原始 cube 都在。

这是 **water SP** 的实机验证：其他任务、其他分子与开放壳层通道的 cube 尚未逐项实测，不能外推为普遍精度。

## 验证边界与下一步

macOS 本地 127 tests（新增 `tests/test_electronic.py` 11 项，含合成 cube 与 fake cubegen）和 Windows 127 tests 通过；Ruff/mypy/compileall 通过。
仍缺：其他任务/分子/自旋通道的 cube 实机；Hirshfeld、CHELPG、ESP、自旋密度、NBO、等值面绘图、
激发态电子密度与差分密度；cube 数值方法精度基准。对默认 80³ 网格的 1% 积分容差只是合理复核门槛，不是精度承诺。

## 追加生成（panel 2.0 build 25）

对 `cubes="none"` 且已成功回传的任务，任务详情底部提供「追加生成」：选择电子密度 / HOMO-LUMO / 两者后输入 Operator 口令。它不新建队列任务、不重跑 SCF，而是读取该任务已下载结果文件夹里的 `job.fchk`、`request.json`、`summary.json`，用固定 SSH 把 fchk 复制到 Windows 工作目录并执行与之前完全相同的 `cubegen.exe ... 0 <kind> job.fchk <name> 0 h` 命令（`FDensity=SCF` / `MO=HOMO` / `MO=LUMO`，沿用 `GAUSS_EXEDIR`、`PATH`、`GAUSS_SCRDIR`）。需要先点过「下载结果」（会使用上次下载目录，或 `~/Downloads/MolRelay-<job_id>`，否则弹出选择文件夹）。

生成后使用与在线路径相同的 `validate_cube` 检查（原子顺序/最终几何、密度积分 1%、轨道归一化 2%、MO 编号），再把 cube 文件与 `electronic.json`（`appended: true`）写入该下载文件夹；不会覆盖已存在的同名 cube。队列状态不变，也不改写原 `summary.json`。该请求只对 succeeded 且 `cubes=none` 的任务显示；已请求过 cube 的任务没有按钮，直接调用也会被拒绝。
