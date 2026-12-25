# M3 · 研究批次（batch-v1）

2026-12-24。研究批次的核心能力已实现：本地构建多记录 SDF 或多构象的固定 Gaussian 请求，控制端持久化步骤与依赖，按预算调度，支持部分失败、取消和重启恢复。验证使用本地 HTTP 与合成日志，在 win01 的隔离副本上完成了一轮真实水批次，并在更新三机后完成了生产 HTTPS 的提交→领取→下载（见文末）。面板 2.0 build 11 新增「新建研究批次」预览与提交对话框；批次级等待/下载/取消仍在 CLI。

## 范围

`batch-v1` 不增加 Gaussian 模板、不修改任何请求字段，也不新增 worker 引擎。一个批次是若干**已由本地预览/预检的 `gaussian-v1` 请求**组成的有向无环图。控制端只调度已有的普通任务；Windows worker 仍走原有 claim / heartbeat / transfer / finish 协议。

- 输入：带记录的 SDF（`--records` 从 1 开始选择），或一个 SMILES 生成的多个 ETKDGv3 候选构象（`--conformers 1-24`，固定种子可复现）。
- 依赖：`after` 声明前置步骤；可选的 `geometry_from` 表示用前置步骤的最后一段几何替换本步骤请求的原子坐标，元素顺序和原子数必须相同，其余设置保持已预览的值。
- 预算：`budget.max_jobs` 是允许提交的总步数（构建时自动设为实际步数，也可以显式收紧到不超过它）；`budget.max_parallel` 是同一批次同时运行的步骤上限。占用达到上限时，claim 会跳过这个批次去看后面的队列，不会堵住其他任务。
- 取消：取消批次把所有 `waiting`/`queued`/`running` 步骤标为 `cancelled`，已 `succeeded` 的步骤和已回传文件保留。仍在运行的 worker 在下一次心跳收到 `cancelled`，与原有单任务取消一致。
- 恢复：步骤、依赖、预算和内部结果都在控制端 SQLite 中；控制端重启后会重新核对等待步骤。原有 worker 的单次 attempt 不重启动、上传续传与 `interrupted` 语义保持不变。

范围外：面板里创建/浏览批次的页面尚未实现（面板快照只增加了 `waiting`/`blocked` 状态的显示）；没有自动构象排序、去重、相对自由能或热化学汇总（那是 M4）；没有自动重试或重新打开已取消/受阻步骤；电子结构入口与任何可视化本轮未做（已有回传仍是 `job.log` 与 `job.fchk` 等原文件）；v0.5 另有电子密度/HOMO cube 文件入口，见 [Electronic-Structure.md](Electronic-Structure.md)。

## 契约与调度语义

`molrelay/batches.py` 定义严格模型 `Batch`：

```json
{
  "version": "batch-v1",
  "id": "32-hex",
  "label": "short label",
  "budget": {"max_jobs": 2, "max_parallel": 1},
  "steps": [
    {"key": "c001", "job": { "...": "gaussian-v1 Quantum" }, "after": []},
    {"key": "c001-sp", "job": { "...": "gaussian-v1 Quantum" },
     "after": ["c001"], "geometry_from": "c001"}
  ]
}
```

- `key` 为小写字母开头的 1–32 位字母数字/下划线/连字符，批次内唯一；`after` 不能引用不存在的步骤，不能自依赖或成环；重复依赖、`geometry_from` 不在 `after` 中、元素序列不一致和超过 `budget.max_jobs` 都会被拒绝（422）。
- 步骤任务 ID 由批 ID 和 key 确定（`sha256("molrelay-batch-v1/"+id+"/"+key)[:32]`）。原样重发同一个批次是幂等的；同一 ID 改内容返回 409。
- 提交时无依赖的步骤为 `queued`，有依赖的为 `waiting`。只有所有的前置步骤都 `succeeded` 且其科学检查 `scientific_status == "normal"` 时，步骤才变成 `queued`。`review` 不会自动放行；前置 `failed`、`cancelled` 或 `blocked` 同理。
- 被挡住时：`blocked_reason` 是 `dependency_failed:<keys>`、`dependency_review:<keys>` 或 `geometry_unavailable`。`missing` 数组明确列出尚未 `succeeded` 或科学检查不是 `normal` 的步骤及原因。批次状态为 `open`、`complete`（全部 succeeded 且 normal）、`incomplete`（终态但有缺项）、`cancelled`。
- 只有 `geometry_from` 的步骤会更新自己的 `job` 对象：取前置结果 summary 的 `final_geometry`（Gaussian 最后一段的 `[Z, x, y, z]` 行，单位 Å），并做原子数/元素顺序与 Quantum 约束校验后重新入队。实际 job 与原始预览模板都可由摘要与结果追溯。
- 预算限制之外没有全局并发限制、配额账本或超时推断；步骤 attempt 仍由 worker 侧超时与取消控制。
- 科学检查来自已有的 `assess` / `templates`；本层不新增数值容差或科学断言。

## HTTP 与 CLI

Operator 凭据：`POST /batches`（幂等提交）、`GET /batches`（最近 20 个批次概要）、`GET /batches/{id}`（步骤、计数、缺项）、`POST /batches/{id}/cancel`。旧 `/jobs` 响应增加 `batch`、`step`、`after`、`blocked_reason` 字段；新状态 `waiting` 与 `blocked`。`/jobs/{id}/result` 和分块下载保持原样，仍按单个步骤取回。

CLI（Mac 本地，不经过模型，不持有远程口令；`--url` 的默认值是 `http://127.0.0.1:8731`）：

```sh
# 单分子多构象 → 每个构象 opt+freq；并行上限 1，最多 4 步
./scripts/molrelay batch build --smiles CCO --conformers 4 --parallel 1 --out ethanol-batch.json

# 选择 SDF 第 1–3 条记录；完成后再用高水平基组做几何衍生的单点
./scripts/molrelay batch build --sdf conformers.sdf --records 1-3 \
    --follow-basis Def2TZVP --parallel 1 --out ethanol-batch.json

./scripts/molrelay batch submit ethanol-batch.json --url "$MINI"
./scripts/molrelay batch status BATCH_ID --url "$MINI"
./scripts/molrelay batch wait BATCH_ID --url "$MINI"
./scripts/molrelay batch fetch BATCH_ID --url "$MINI" --out results/batch-id
./scripts/molrelay batch cancel BATCH_ID --url "$MINI"
```

`batch build` 只写本地 JSON，不连接控制端；会调用现有 `preflight`，拒绝不受支持的模板组合。SDF 记录默认使用源 3D 坐标，没有 3D 坐标时必须显式加 `--embed` 重新生成候选构象（不静默替换坐标）。`--follow-basis` 为每个候选追加一个 `task=sp` 的后继：继承母请求的方法、电荷、多重度、溶剂和资源，只更换基组，并在前置成功后用其最终几何作为输入。多构象是独立候选，ETKDGv3 的生成不代表能量排序。

`batch fetch` 只下载 `succeeded` 的步骤（包括 `review`），目录按 key 分开，附 `batch.json` 快照；`missing` 留空表示没有缺项。`batch wait` 在 `incomplete` 或 `cancelled` 时以状态 2 退出。`batch submit` 遇到响应丢失时原样重发同一文件会复用批次 ID。

## 验证与局限

2026-12-24 在 macOS Python 3.14.6 的项目 venv 运行 `python -m unittest discover -s tests -v`：108 tests OK（含面板 batchPreview 测试）；`ruff check .`、`ruff format --check .`、`mypy molrelay` 通过。新增 `tests/test_batches.py` 覆盖：严格契约与环/重复/预算/几何元素拒绝；SDF 记录选择；ETKDG 多构象可复现；依赖放行；`geometry_from` 坐标实际更新；review 与 failure 只挡住后继分支；预算并发与不堵住独立工作；批次取消、已交付步骤保留与旧 attempt 409；幂等提交；控制端重启后的等待状态；`batch fetch`。

同日 win01 的隔离副本 `D:\MolRelayM3test`（commit c783635，Python 3.12.10，Gaussian 16W A.03）也通过 106 tests、Ruff 与 mypy。一个临时进程内 loopback 控制器提交了真实批次 `a3d59aca488a4de5b0bccec1a845537c`：`w001` 是 `examples/quantum/water.json` 的 Opt+Freq（B3LYP/6-31G(d)），`w001-sp` 声明 `after=[w001]`、`geometry_from=w001`，做 B3LYP/Def2TZVP SP。提交时 queued 1 / waiting 1；第一次 worker cycle 后 succeeded 1 / queued 1，第二次只领取到 `w001-sp`；最终 batch state complete、counts succeeded 2、missing []，两步 scientific_status 均为 normal，并成功 fetch 两个目录（含 job.log/job.fchk）。证据在 `D:\MolRelayTests\m3batch-2pgyrs68`，详见 [Windows 测试报告 §12](Windows-Test-Report.md)。这是真实 Gaussian 的路径验证，不是定量精度基准。

### 生产 HTTPS 三机验证

三机已更新到同一提交：Mac mini 的 `~/Developer/MolRelay` controller 在 dd275d2 重启并完成 jobs 表迁移、`batches` 表与 `/batches` 路由（`df8a9c7` 的 client 超时修改不影响 controller）；Windows `D:\MolRelay` 更新到 df8a9c7 并重启 gaussian-v1 worker；MacBook 面板重建为 build 6（`Info.plist`），含 M3 代码与 timeout 修改。Mac mini 的 controller 和 Tailscale Serve 是由已有 LaunchAgent 启动的；Windows worker 通过已有 `start_win01.py` 以 stdin 中的 Worker 口令重启。

从 MacBook 经 `https://mac-mini.tailbe3bf4.ts.net:8443` 提交批次 `365db998008d4790a3a4bed62aa933b3`（label "production HTTPS M3 validation"）：`w001` = water Opt+Freq，`w001-sp` = after=`w001` 的 Def2TZVP SP。观察到 `queued 1 / waiting 1` → `running 1 / waiting 1` → `w001 succeeded normal / w001-sp running` → `complete`、`counts.succeeded=2`、`missing=[]`，两步 scientific_status 均为 normal。

通过 HTTPS `/jobs/{id}/parts/{name}/{index}` 分块下载并校验了 6 个文件：w001 的 job.log 117711 B、job.chk 700416 B、job.fchk 102332 B；w001-sp 的 job.log 27632 B、job.chk 757760 B、job.fchk 160917 B。六个 sha256 均与 summary.manifest 相符；本地证据在 `runs/m3-production-2026-12-24/`（被 .gitignore 忽略）。

这轮实际发现：Tailscale 当时走 DERP(sfo/hkg)，512 KiB 的 chunk 偶发 30 s、甚至中途停滞。原 `Client.request` 的 8 s socket timeout 过紧；已把它改为可配置 `timeout`，默认 `REQUEST_TIMEOUT=120`（并加测试）。最后使用 60 s 硬超时加逐块重试的脚本完成下载。标准 `fetch_batch` 在慢链路上仍可能等待过长，且没有自动重试，这是仍未处理的传输层改进。

仍未做：批次级面板列表/等待/下载/取消页（面板 2.0 只有构建预览和提交）、注销/重启恢复（Windows 登录任务 2026-12-25 已注册，实际重启/登录尚未验证）。失败依赖、review、取消、并发上限、幂等、重启恢复与几何阻断分支由合成日志和 loopback 测试覆盖，未在真实 Gaussian 上逐项重演。

### 面板 build 14（2026-12-25）

「新建研究批次」改为与「新建计算任务」一致的双栏面板（ChemDraw / SMILES / SDF），共享 2D/3D 结构查看器、参数、模板、首步 Gaussian 输入预览和确认流程。ChemDraw 经相同原生文件选择、粘贴与拖放入口接受 CDXML 或 MOL，再用 ETKDGv3 生成多个候选构象；`batch_preview` 额外返回 structure、deck 和 template。修复了勾选确认复选框被通用 input 监听当成编辑、立刻清空预览并隐藏确认区的 bug。校验：129 tests、Ruff、mypy、compileall 和无头 Chrome 流程；未改控制端路由或 worker 契约。

build 15 把主记录中同一批次的步骤折叠成一条可展开的栏（标签、总步数、状态计数、并行上限）；快照从只读 SQLite 增加 batches 摘要，未改控制端契约。
