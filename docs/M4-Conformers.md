# M4 · 构象相对自由能与布居（conformer-v1）

2026-12-24。这是 ChemDraw 研究计划 §4.3 A「构象稳定性与布居」的第一项 M4 工作流：
读取 `batch fetch` 下载好的构象批次目录，生成本地、可复算的排名、相对自由能和 Boltzmann 权重。
2026-12-24 晚已在 Windows 11 + Gaussian 16W A.03 上完成一个真实的两构象乙醇 OptFreq 批次并得到 `complete` 的 conformer-v1 报告（见文末「16W 实测」）。

本功能完全在操作者 Mac 的本地命令行完成，不新增 HTTP 路由、不改 controller/worker 契约。

## 用法

```sh
./scripts/molrelay batch build --smiles CCO --conformers 6 --parallel 1 --out ethanol-batch.json
./scripts/molrelay batch submit ethanol-batch.json --url "$MINI"
./scripts/molrelay batch wait BATCH_ID --url "$MINI"
./scripts/molrelay batch fetch BATCH_ID --url "$MINI" --out results/ethanol
./scripts/molrelay batch conformers results/ethanol --out results/ethanol-conformers
```

`batch conformers` 的选项：

- `--steps c001,c003`：只分析指定候选；默认是所有根步骤中 `task == "optfreq"` 的步骤。
- `--degeneracy c001=2`：给去重后的某个组代表显式声明简并度 `g`（可重复）。未声明的组取 `g=1`。
- `--rmsd-tolerance 0.05`（Å）：proper-rotation 全原子 RMSD 的合并阈值。
- `--duplicate-energy-tol-kcal 0.1`：同几何的 G 差超过该值时**不**合并，留给人工复核。
- `--out` 必须是新目录。完整时退出 0；`incomplete` / `not_comparable` / `no_eligible` 仍写报告但退出 2。

## 输入与完整性

输入是 `batch fetch` 的输出目录：`batch.json`（批次 view）以及每个步骤的 `request.json`、
`summary.json`、`analysis/analysis.json`（若有；否则回退 summary 的 analysis）和原始 `job.log`。

默认候选：根步骤（`after == []`）且 `task == "optfreq"`。只汇总 `state == "succeeded"`、
`scientific_status == "normal"` 的候选；然后要求最后一段有 `gibbs_hartree`、无虚频、有温度压力、
最终几何与请求的原子数及元素顺序一致。所有合格候选还必须有同一计算水平：
`method / basis / final_basis / solvent / charge / multiplicity`、元素序列、`temperature_K`、`pressure_atm`。

- `complete`：全部选中的候选都合格且条件一致，才生成排名和布居。
- `incomplete`：至少一个候选不合格或缺失；仍写 `coverage.csv`、missing 和报告，但**不给排名/权重**。
- `not_comparable`：候选都合格但条件不一致（例如混入 HF 与 B3LYP）；同样不给结论。
- `no_eligible`：没有候选合格。

`--steps` 可以是显式子集（`batch.scope = explicit_steps`）；此时完整性只相对于这个子集，报告会写清楚。
批次里的其他步骤（如 `--follow-basis` 追加的 SP）不进入这个工作流，也不会被当作缺失项。

## 公式与输出

G 取自最后 optfreq 段的 `Sum of electronic and thermal Free Energies`：

- `ΔG_i = (G_i − G_min) × 2625.4996394799 kJ/mol/Eh`；同时给出 `ΔG_i / 4.184` kcal/mol。
- `w_i = g_i exp(−ΔG_i / RT) / Σ_j g_j exp(−ΔG_j / RT)`，`R = 0.00831446261815324 kJ/mol/K`，
  T 取日志 `temperature_K`，`RT` 记录在 JSON。
- 分组排序以 G 最低的组代表为 `min-01`；`members` 包含被合并的重复几何；`member_rmsd_angstrom` 保留逐个 RMSD。
- 去重：按输入原子顺序，将几何做 optimal proper rotation + 平移后的全原子 RMSD 与代表比较；
  RMSD ≤ `--rmsd-tolerance` 且 |ΔG| ≤ `--duplicate-energy-tol-kcal` 的归入同一组。反射不算同一旋转，平面分子按几何自然等价。
  这一步包含氢；不枚举对称等价原子置换（更严格的对称去重仍需复核）。
- 默认 `g=1`。`--degeneracy` 只接受去重后的组代表 key；不能用候选个数或随机采样次数当简并度。
  没有依据时不宣称简并度。

输出：

- `conformer-summary.json`：`version="conformer-v1"`、批次 id/state、scope、状态、conditions、energy 常量、
  ranking（rank/group_id/representative/members/degeneracy/delta/weight/weight_percent 等）、
  candidates（每个候选是否合格与原因）、missing、issues、limits、输入容差。
- `coverage.csv`：所有候选的合格性、原因、G、方法/基组/溶剂/电荷/多重度/温压。
- `ranking.csv`：仅 complete 时写出。
- `report.md`：条件、排名表、缺失、适用域与限制；缺失/不一致时明确写「未生成布居」。

## 适用域与仍未完成

- 这里的「G」是 Gaussian 在打印条件下的默认 RRHO 热化学自由能（理想气体、1 atm 标准态），
  未做标准态换算、低频处理、构象熵或溶液标准态修正；只用于**同一计算水平**下的相对比较。
- 未证明最低 G 是全局最低构象；结论只覆盖收到的合格候选。
- 故意不支持 `--follow-basis` 的高水平单点混合；统一水平单点外推是后续工作。
- 不从坐标重新推断键级/图形同构；请只把同一分子的多个候选放进同一个 `--steps`/同一 SMILES 多构象批次。
- 这不是完整的「首批科研工作流」：BDE、NMR、UV-Vis 对比仍是后续项目。

## 验证

macOS：126 tests OK（`tests/test_conformers.py` 7 项，全部为合成 analysis/batch，覆盖权重手算、重复几何与显式简并度、
单组权重归一、incomplete/not_comparable/no_eligible、proper-rotation/反射 RMSD、CLI 写入与退出码 2）。
Windows win01 也通过 126 tests（约 24 s）；Ruff、mypy、compileall 通过。

### 16W 实测（2026-12-24 晚）

win01 恢复后，用 `--smiles CCO --conformers 2 --parallel 1 --task optfreq` 构造真实批次 `ca3f6e3661d14b76a924e466bca3684d`
（ETKDGv3 固定种子 1729，B3LYP/6-31G(d)，气相，电荷 0 / 多重度 1），经生产 HTTPS 提交：

- `c001`、`c002` 均为 `succeeded` / `scientific_status=normal`，批次 `complete`、`missing=[]`；
  各自 OptFreq 正常终止、0 虚频，温度 298.15 K、压力 1 atm。
- `batch fetch` 通过分块校验下载两个步骤后，`batch conformers <fetched> --out <new>` 返回 0；
  `conformer-summary.json` 为 `complete`，2 个候选 / 2 个合格 / 2 个组：
  c002 G = −154.979225 Eh（rank 1），c001 G = −154.979221 Eh；ΔG 0.010502 kJ/mol（0.00251 kcal/mol），
  权重 50.106% / 49.894%。c001 的 G 与之前独立的乙醇 OptFreq 记录 −154.979221 Eh 一致。
- 这两个优化构象的坐标互为镜像（羟基扭转近似简并）。当前去重只接受 proper rotation、不做对称置换，
  所以保留为两个组（各 g=1）——这是「对称/简并需人工复核」的真实例子，也提示后续的对称去重工作。
- 证据保存在本地 `runs/v06-conformer-validation-2026-12-24/` 与 `...-summary/`（Git 忽略）。

之前用生产 water OptFreq 的 `w001` 也做过单候选冒烟：`complete`、G −76.405456 Eh、1 个组、100%；它只验证单候选通路。

`numpy==2.5.5` 是新增的本地依赖（alignment 的 SVD），Windows 环境已具备（2.5.5）。

仍未做：更多真实多构象体系/方法/溶剂的基准；不需要把单次乙醇批次的数值当作普遍精度；
对称等价去重、统一水平单点、BDE/NMR/UV-Vis 都是后续工作。
