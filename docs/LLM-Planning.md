# LLM 研究规划 plan-v1 与工作台

2026-12-26 的第一个本地切片：在面板里用自然语言驱动 `plan-v1` 批次方案，并由用户
确认后走现有的 `batch-v1` 提交。没有新增 controller/worker 路由，没有新增网络端点，
也没有把模型放进 Operator / Worker 权限链。

> 状态：本地 operator + 面板已实现，187 项单测通过；真实 deepseek-flash 调用一次得到
> 8 步批次方案（4 个 Ethanol Opt+Freq + 4 个 geometry-derived Def2TZVP SP），并对一个
> 单任务证据摘要做过一次真实追问。没有因此提交新的 Windows 作业；§9 的 Windows
> 端到端验收仍未完成。

## 工作台与入口

应用启动直接就是 Codex 式双栏，不是旧总览上的临时抽屉（build 44）：

- 顶部保留 MolRelay 标题、语言/模型设置/刷新，以及 MacBook / Mac mini / Windows 三主机状态；
  标题和三机状态比旧总览更紧凑。
- 下面固定两栏：左栏是当前任务/批次记录（可搜索、可折叠批次）和「新研究规划」；默认右栏是
  流式研究规划对话。点击左侧任一任务，右栏打开它的**结果讨论**（不是直接铺开任务详情）——
  先基于确定性证据自动给一份初始解读，再可围绕它继续追问。
- 任务参数、分段结果、复核、下载/取消/恢复、电子结构文件都收在讨论顶部的
  「任务详情 · 参数 · 下载」折叠里，默认收起；点开才显示原来的完整详情和操作按钮。
- 点「新研究规划」或「新对话」会清掉旧任务选中态（所有任务都不高亮）再开新对话；
  讨论右上角关闭也回到规划对话。
- 批次「解读」也从对话框移到右栏（`studioInsight`）；关闭后回到进入解读之前的视图。
- 旧的运行台总览仍可通过左栏「运行台」回到：保留手工新建计算、新建研究批次、一键恢复和
  原计算记录页；从总览点击任务仍直接进入结果讨论。
- 工作台是 `panel/studio.js` 的真 DOM 视图；任务详情原有的 DOM 内容由脚本原样搬进折叠，
  所有已有的按钮和校验逻辑保留。

## 结果讨论（build 44）

点击左栏一个有结果的记录（单任务或批次步骤）会把右栏切到「结果讨论」。

- 单任务先走新的 Operator action `jobExplain`；`operator_ui.job_explain` 把 `/jobs/{id}` 与它的
  `summary.json` 包装成一步的 `batch-explain-v1` 证据摘要（steps key=`job`、budget 1、
  `target={kind:job,id}`），再由同一路径生成初始解读。批次步骤则用该批次的 `batchExplain`。
- 初始解读沿用 `batch-explain-v1` 的证据摘要与固定四段回答。讲解完在下方「继续与 AI 讨论」
  里可以输入新问题；`resultFollowup` 把已有对话历史加上这份 digest 发给
  `explain.analyze_discussion`（单独的讨论系统提示：仍只依证据、不得改数字/状态、
  引用 step key、不能建议自动重算）。历史只含 user/assistant，≤24 条；digest ≤800KB。
- 后续追问不再需要 Operator 口令，也不会访问 controller 或重取结果；它们只用已载入的
  digest、之前的模型文字和问题。每次回答仍存一份 `analyses/<目标 id>/<时间>/` 记录。
- 没有成功回传结果的记录不会调用模型：显示「暂无可讨论的结果」提示和折叠详情。
- 流式期间点另一条记录会取消当前生成，取消完成后自动打开新记录的结果讨论。
- 初始解读后可选「重新解读」；`结果讨论` 的标题与内容用语都改用讨论文案。

## 规划流程

1. 在规划区域的「确认结构」中选择 ChemDraw MOL/CDXML（原生文件选择）、粘贴结构（MOL/
   CDXML/SMILES），或点开「输入 SMILES…」。本地 `drawing()` 重新校验并生成展示用候选
   构象；界面显示二维/三维结构、分子式、电荷、原子数、立体化学数量与警告。
2. 勾选「我已核对结构、立体化学、电荷和多重度」，再用自然语言描述研究目标并发送。
   更换结构会清空旧对话、旧方案和旧预览；结构与确认状态不满足时不会发送。
3. 本机把同一套参数说明、结构的最小摘要和对话历史发给已配置的 OpenAI 兼容接口（与
   `batch-explain-v1` 同一 endpoint/model/API Key 设置，同一 Keychain 项）。流式返回的
   `reasoning_content` 和正文分别实时显示，思考过程是折叠的原样文本；完成后解析为
   `plan-v1` JSON。
4. 本地严格校验通过后，用确认结构 + 方案构造与手工 `BatchDraft` 完全相同的请求，调用
   `batch_preview()` 生成精确 `batch-v1` JSON 和第一段 `deck`，显示逐步骤参数、预算、
   依赖和 deck。**此时没有入队。**
5. 用户勾选确认、点「确认提交批次」，才走现有 `batchSubmit`；原生 Swift 的 Operator
   口令对话框仍需输入口令。提交使用通过校验时存下的同一个批次 ID 与 JSON。
6. 出错时分别显示：模型问澄清问题（`needs_input`）、输出不是可解析 JSON
   （`invalid`）、本地严格校验拒绝（`invalid` + 具体原因）、网络/设置错误。可点
   「让模型修正」把本地错误发回对话继续。流式期间有「停止生成」：Swift 作废后续进度、
   结束进程树（先 SIGTERM，再 SIGKILL），不会保存半截方案记录。

## `plan-v1` 模型回复

模型只能返回一个 JSON 代码块：

```json
{"status":"ready","plan":{
  "version":"plan-v1",
  "label":"简短批次名",
  "summary":"给用户看的 2–4 句计划说明",
  "checks":["提交前应确认的科学限制"],
  "options":{"task":"optfreq","method":"B3LYP","basis":"6-31G(d)","solvent":"Water"},
  "conformers":4,
  "follow_basis":"Def2TZVP",
  "parallel":2
}}
```

信息不足时是 `{"status":"needs_input","question":"…"}`。字段严格：有未知顶层字段、
未知 options 字段、错误类型或超范围都会拒绝，而不会静默取默认值。

模型拿到的参数面与手工批次界面使用同一套 `Quantum` 字段：

- `task`：`sp opt freq optfreq ts irc-forward irc-reverse td refine` 全量枚举；
  `method`、`basis`、`final_basis`、`solvent`、`cubes` 取共享 Literal 的枚举值。
- `charge` −8…8，`multiplicity` 1…9，`cores` 1…16，`memory_gb` 1…24，
  `npa` 布尔值。
- 批次：`conformers` 1…24、`follow_basis`（追加每一步的 geometry-derived SP）、
  `parallel` 1…8、`label` ≤120 字。`max_jobs` 等于生成的步数（`build_batch` 的规则）。
- 说明里还给出各基组的元素覆盖表、默认值、`conformer_seed=1729` 与约束。

不能由模型提供的内容包括：坐标、SMILES、原子/键、立体化学、源文本、文件路径、文件名、
可执行文件、任意 route 或命令。`plan` 中没有这些字段；`options.atoms`/`version`
等会被拒绝。结构文本只留在本机，发给模型的只有分子式、电荷、原子数、重原子数、元素计数、
立体中心/E-Z 计数、origin、警告和来源摘要。对话最多 24 条、总字符 ≤60000，且只接受
`user`/`assistant` 角色（不能自造 `system`）。模型没有提交/取消/恢复/改预算的接口。

### 严格验证路径

`molrelay/agent_plan.py`：

1. `parse_reply()` 取最后一个 JSON 代码块并用 PyDantic strict model 校验。
2. `validate_preview()` 拒绝未知 options；省略的 charge 按结构电荷填入，明确写错则拒绝；
   然后构造 `BatchDraft`（kind/text 来自已确认结构，`embed=False`），交给现有
   `batch_preview()` → `build_batch()` → `preflight()` 与共享 `Quantum` 校验。
3. 共享校验仍然决定科学可行性：图结构入口只允许闭壳层单重态；`ts` / IRC 需要经核对的
   XYZ，在此入口拒绝；`final_basis` 仅可用于 `refine` 且必须不同于 `basis`。
4. 成功返回的 `preview` 与手工同参数 `BatchDraft` 的 `batch_preview` 精确一致
   （从 batch JSON 到 deck 都是同一个生成器）；没有第二套 Gaussian 输入语法。

## 本地 IPC/存储

- Operator action `agentStructure`：`{kind,text,use_3d}` → `{structure,source}`。
- Operator action `agentPlan`：`{structure:{kind,text}, messages:[{role,content},…]}`；
  返回 `kind=plan`（含 `plan` 与完整 `preview`）、`needs_input`、`invalid` 或 error。
  进度走本机 bridge 的 stdout JSON 行（`phase` 为 `reasoning`/`text`），Swift 转给页面的
  `agentProgress`；没有 HTTP route。
- Swift 把 `agentPlan` 的 `preview.id`/`preview.batch` 放进当前批次预览槽；后续
  `batchSubmit` 仍要求该 ID 匹配，并仍通过原生的 Operator 口令框。
- 每次模型返回（含 invalid）存到 `~/Library/Application Support/MolRelay/plans/<时间>-<prompt哈希>/plan.json`（0600），
  包含实际发送的 messages、prompt/context 哈希、模型/用量、reasoning 原文、回复、解析结果和预览。
  记录里不含 API Key，也不保存结构源文件。
- 取消复用 `cancelExplain` WKScriptMessageHandler；`activeAction` 为 `batchExplain`、
  `jobExplain`、`resultFollowup` 或 `agentPlan` 时生效，epoch 保证取消后不会把迟到进度
  写回。

## 本地验证（2026-12-26）

- `python -m unittest discover -s tests`：187 tests OK（新增 10 个 plan-v1 合约测试、
  5 个结果讨论 / digest 测试、1 个面板双栏静态测试）；`ruff check .`、
  `ruff format --check .`、`mypy molrelay`、`compileall`、Swift `-typecheck` 通过。
- 合成 UI（无头 Chrome，stubbed WK bridge）：`AI 研究规划` 进入双栏；从主账本点击任务
  不弹 dialog；选择结构 → 确认 → 发送 → reasoning/text 流式显示 → plan 预览 8 步 →
  勾选 → `batchSubmit` 的 ID 与 preview 相同 → 成功回执；批次解读在右栏打开；
  语言切换无异常。合成 fixture 明确是本地 stub，不代表实机计算。
- 真实 DeepSeek 调用（`deepseek-flash`，不提交队列）：请求 ethanol，模型在 2.17 s
  返回一个 `plan-v1`：4 个候选构象、B3LYP/6-31G(d) 水相 Opt+Freq + Def2TZVP SP、
  parallel=2，本地验证得到 8 步 preview（max_jobs 8）。确认它只用已确认结构生成
  的是本机 `batch_preview`；没有新的 Windows 作业。
- 真实 `resultFollowup`：对已有水单任务证据摘要 + 初始解读追问「为什么只有 1 步？能不能据此
  说全局最低点？」，3.81 s 流式返回；模型引用 step、scientific_status 与 conformer 限制，
  明确拒绝「全局最低点」结论。无 controller 调用。

## 范围与未完成

- 本切片只接了单分子 ChemDraw MOL/CDXML/SMILES 结构；SDF 多记录选择/records/embed 未在
  规划 UI 暴露。多步自由依赖（`after`/`geometry_from` 任意图）未开放给模型；目前是
  手工批次已有的构象 + `follow_basis` 形状。
- 没有实现 §9 的完整可信结构引用/确认 token：本地用已确认结构重新 `drawing()` 和同一
  `batch_preview()`，前端在换结构/继续对话时丢弃旧预览；controller/worker 协议未改。
- 尚未完成「已授权 Windows 16W 主机上的真实 Opt+Freq 与下载校验」或独立验收，不能将
  §9 整体标记为完成。
