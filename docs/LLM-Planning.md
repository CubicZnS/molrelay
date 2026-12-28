# LLM 研究规划 plan-v1 与工作台

2026-12-26 的第一个本地切片：在面板里用自然语言驱动 `plan-v1` 批次方案，并由用户
确认后走现有的 `batch-v1` 提交。没有新增 controller/worker 路由，没有新增网络端点，
也没有把模型放进 Operator / Worker 权限链。

> 状态：本地 operator + 面板已实现，193 项单测通过；真实 deepseek-flash 调用得到过
> plan-v1（8 步乙醇）与 plan-v2（两种溶剂/基组的独立 variants），并做过真实结果追问。
> build 45 起，下载后的结果可无口令从本地读取，讨论记录会保存并在下次打开时恢复。
> 没有因此提交新的 Windows 作业；§9 的 Windows 端到端验收仍未完成。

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
- 旧的运行台总览仍可通过左栏「运行台」回到：保留「一键恢复」和原计算记录页；手工新建计算、
  新建研究批次在左栏「新研究规划」下方（build 77 起，不再放在主区顶栏）。从总览点击任务
  仍直接进入结果讨论。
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

## 本地结果与持久讨论（build 45）

- 成功「下载结果」后，`operator_ui.download` 会把实际目录（用户选的父目录下的
  `MolRelay-<job id>`）写进 `~/Library/Application Support/MolRelay/local-results.json`；
  若该 job 属于批次，同时抓取并保存该批次的 view 快照。重复下载覆盖同一 job 的路径。
  也自动探测 `~/Downloads/MolRelay-<job id>`（以及 Desktop）作为旧下载的兜底。
- 点击记录时，JS 先用新 Operator action `resultOpen`（在 controller 认证之前处理，不需要
  口令）: 若已有 discussions 记录就直接返回 state；否则用本地 summary.json 构建 digest
  （单任务）或读保存的 batch view + 已下载的 summary 构建 digest（批次），再走
  `_explain_digest`；没有任何本地结果才返回 `{remote_required:true}`，此时才退回旧的
  `jobExplain`/`batchExplain` 并显示一次 Operator 口令框。
- 聊天记录保存到 `~/Library/Application Support/MolRelay/discussions/<kind>-<id>.json`
  （`result-discussion-state-v1`：target、digest、initial、history、turns、saved、
  local_paths）。初始解读成功时 `local_results.save_initial`；每次追问成功
  `save_followup` 追加 turn 与 history。重新打开结果直接显示已存 thread（含 reasoning
  与追问），不再调用模型/controller/口令；「重新解读」带 force 重建。
- 已下载的原始目录只读——不会改写 summary、日志或检查点；JSON 中只存引用路径与摘要。
- 本地 digest 的 step 状态、coverage 来自下载当时保存的 view 快照；没有下载的步骤没有
  summary，不会凭空补数。单任务的 digest 仍标 `target={kind:job,id}`，批次标
  `target={kind:batch,id}`。

## 运行台记录与一键停止批次（build 46）

- 结果讨论右侧新增「运行台记录」折叠块（`#insightBatchBox` / `#insightBatchDetails`），
  沿用运行台的任务列：步骤、任务 / ID、状态、节点、提交、更新。数据取当前 snapshot 的
  `jobs`（所以排队、运行中、待领取等所有未完成步骤也在里面），digest 的 job_id→step key
  用来补步骤名。summary 显示 48 步的实时状态计数；每次 snapshot 的 studioSync 都会刷新。
- 有待停止步骤时显示「一键停止批次」按钮。它走需 Operator 口令的 `batchCancel` action
  （Swift 弹口令窗口）→ `operator_ui.cancel_batch`：先读 `/batches/{id}`，记下
  waiting/queued/running 的 steps，再调 `/batches/{id}/cancel`（controller 把全批活动
  步骤置 cancelled），删除这些 job 的 preview 回执，并只对活动且 worker=win01 的 step
  调 `_windows_cleanup` 杀进程/清未完成 attempt。返回 cancelled_steps 和 cleanup；失败/
  无活动步骤返回 error。UI 显示「已停止批次：取消 N 个未完成步骤」，并刷新队列。
- 「暂无可讨论的结果」也复用同一批次的 roster，因此没有成功结果的未完成批次也能看到全部
  步骤并一键停止。

## 工作台侧栏收拢（build 47）

- 工作台左侧把所有不带 `batch` 的单任务也合并成一个可折叠的「单批次任务」组（使用
  `otherGroup` / `groupName`，与运行台同名，复用了 studio-batch-head 的箭头、计数样式）。
  默认仍是折叠；点组头展开 / 收起，搜索时自动展开，选中组内任务时也会展开。
- 去掉 `.studio-side` 顶部由 `linear-gradient(180deg, rgba(31,69,201,.07), transparent 34%)`
  产生的灰黑渐变，侧栏现在只是 `var(--paper-2)` 平色。

## 结构导入弹窗（build 48）

- 主规划页不再放巨大的「确认结构」块和「流程」说明/示例（`.agent-source` 不在
  `#studioPlanView` 内，`agentIntroNode()` 不再插入空 thread）。
- 点击「新研究规划」会在 `#structureDialog` 弹出「导入结构」dialog：可「选择 ChemDraw 文件…」、
  「粘贴结构 ⌘V」或展开「输入 SMILES…」。读入结构后显示 facts、2D/3D 查看器和
  `#agentVerified` 勾选；`#structureDialogConfirm` 在结构存在且已勾选前保持 disabled。
  确认后 dialog 关闭，header 显示「当前结构：C6H6N2O2 · N 个原子」，并把 `#agentChangeStructure`
  改成「更换结构」，可再次打开 dialog 更换结构。
- 没有确认结构时从 `studioShow("plan")` 进入也会自动弹 dialog（如启动默认页）；
  `#studioNewPlan` 仍会清 thread 并弹 dialog。若在无结构/未勾选时直接发送目标，
  composer 给提示并打开该 dialog。
- dialog 里的导入和校验仍复用原 `agentStructure`/`selectDrawing`/`pasteDrawing` 流程与
  `agentApplyStructure`：新结构会清掉旧 thread 和勾选。`agentComposer`、提交校验和
  plan/pv2 通道未改。

## 规划顶栏收起（build 49）

- 删除了 `#studioPlanView` 里整个 `<header class="studio-head">`：不再显示
  「RESEARCH PLANNER · PLAN-V1 / AI 研究规划」标题，以及「选择结构」「新对话」「模型设置」
  三个按钮和结构摘要行。规划视图现在顶部直接是对话，底部仍是目标输入框。
- 新对话/更换结构统一走左侧「新研究规划」：清空 thread 并弹出「导入结构」dialog。
  模型设置仍可用最上方 masthead 的「模型设置」（#llmSettingsOpen）。
- 已同步移除 studio.js 中对已删按钮的 click / disabled 赋值和 #agentStructureSummary 引用
  （syncStructureDialog 中的可选检查保留）。无头 Chrome 重新验证 dialog→导结构→勾选→确认→
  提交 agentPlan 全流程仍通过，且 `.studio-head` 不存在、无异常；193 tests OK。

## 通知自动淡出（build 50）

- `#studioNotice` 改为 receipt MutationObserver 驱动的 5 秒自动淡出：显示后 `setTimeout` 5000ms
  加 `.notice-fade`（CSS `opacity: 0`，`transition: opacity .5s`），再 500ms 设 `hidden=true`、
  清 fromReceipt/class。新 receipt 文案到来时 clear 两段 timer 重新计时；receipt 收起时也清。
  修复取消解读后「已取消解读。」长期挂在规划页顶部不消失的问题。
- 无头 Chrome：写入 receipt 的「已取消解读。」→ notice 立即显示；5.2s 时已有
  `notice-fade`、opacity≈0.37；5.8s hidden=true；无异常。193 tests OK。

## DSH 式会话工作台（build 51；build 52 收窄）

- 左侧加入「会话」列表：localStorage `molrelay.studio.sessions.v1` 保存
  `{id,title,created,updated,thread,structure,verified}`，`molrelay.studio.active.v1` 记住当前；
  首条用户目标自动作会话标题（≤30 字），最多 30 条，切换会话恢复 thread/structure/勾选状态/
  待确认方案，重启后仍在。原有任务记录/批次列表保留在下方「任务记录」。点「新研究规划」
  先把旧会话存盘，再清 thread、创建新会话并弹「导入结构」dialog。
- 主区顶部只留小标题行：`#planSessionTitle`（当前会话标题）、
  `plan-v1 / plan-v2 · 本地校验`、本会话 tokens。**build 52 删除了 build 51 照 DSH 截图塞进
  来的「对话 / 轨迹 / 文献库」三个 tab**——没有真实轨迹/文献数据，不该做占位；现在整个
  plan 视图只有聊天 thread 与 composer。也删除了右侧 `#studioContext` 环境栏及其
  结构摘要/更换结构/模型/tokens 字段（没有这些也要显示的必要）。
- 可选深色：masthead 加 `#themeToggle`（浅色/深色），`html[data-theme="dark"]` 覆盖一套
  CSS 变量与少数硬编码浅底（board/canvas/claimed/grid），localStorage `molrelay.theme` 持久化。
- 验证（build 52 收窄后）：无头 Chrome 加载后 tabs=0、context 无、sessionList=1、theme
  按钮在、自动弹导入结构 dialog、无异常；会话 1→发送→needs_input→2 条会话→切回旧会话→
  切深色→reload 的会话/标题/thread/theme 恢复仍通过。193 tests、lint/mypy/Swift 通过。
## 新研究规划默认欢迎屏（build 53）

- 启动时不再恢复上次会话，而是找一条空会话（thread 为空；没有就新建）并清掉它的 structure，
  默认显示「新研究规划」欢迎屏；上次的活会话仍在左侧「会话」列表里，可点回切换。
- 空 thread 时 `#studioPlanView.is-welcome`：隐藏 .plan-topbar，`renderAgentThread` 插入
  `.plan-welcome`（MolRelay 字标、大标题「新研究规划」、一句真实说明、一个「导入结构」
  按钮），并通过 `.plan-main { flex:1 }` + justify-content:center 把标题区与 composer
  垂直居中；composer 宽 min(48rem, ...) 居中、有边框，空态效果参考 DSH 新会话页。
  有第一条消息后 is-welcome 移除、顶栏回来。
- 不再在 studioShow("plan") 或点「新研究规划」时自动弹导入结构 dialog。欢迎屏的
  `#agentWelcomeStructure` 按钮打开它；没有结构就发送也会照旧提示并打开它。
  `#studioNewPlan` 会保存旧会话、清 thread/structure/verified、建新会话、回欢迎屏。
- build 52 删除的照抄 tabs 与环境栏不回来。
- 无头 Chrome：启动 → welcome=true/dialog=false/topbar display:none，样式居中；点 welcome 按钮
  弹 dialog；确认结构后 welcome 仍在但按钮变「更换结构」；发送→回复后 welcome=false、
  topbar 显示，标题=第一条目标；「新研究规划」→ welcome=true、结构清空、dialog=false、
  sessions=2；reload → 仍回空欢迎屏且 2 会话都在；点历史会话 → thread=2、welcome=false。
  无异常。193 tests、lint、mypy、Swift 通过。

## 结果讨论底栏移除（build 54）

- 用户截图指出结果讨论最下面的常驻 footer 不要：删除 `#studioInsight` 中的整块
  `footer.dialog-actions`（`AI reading · evidence-bound` eyebrow、模型设置、重新解读、
  关闭 按钮）。顶部 `#insightClose` 的 X 关闭仍保留；模型设置仍在 masthead 全局入口。
- 初始解读流式的取消按钮 `#insightCancel` 仍保留，但离开 footer，放在 `#insightLive`
  下面，只在 `insightStream` 时显示（以前也只在流式时显示）；追问的停止生成仍用
  insightForm 中的 #insightFollowCancel。
- 删除了 insightDone/insightAgain/insightConfig 的 click handler 与 syncInsightButtons 的
  hidden 切换列表（现在只切 insightClose 的 hidden）；没有残留 null 引用。
- 验证：193 tests OK（test_panel 加 insight footer IDs/eyebrow 已删、insightCancel/insightClose
  仍在的静态断言）；无头 Chrome 恢复 48 步旧讨论状态→ roster→一键停批→模拟回执全通，无异常。
  未跑真实批次取消，没改队列。

## 结果讨论固定追问栏（build 55）

- 用户截图要求删掉「继续与 AI 讨论」字样，并把追问输入常驻面板底部，对话区在上方滚动。
- 结构：`#studioInsight` 改 flex column（overflow:hidden）；新增
  `#insightScroll.insight-scroll` 包住原 header/close/detail-body 与
  `#insightFollowups`，滚动在上方；新增 `#insightDock.insight-composer-dock` 放在 scroll 外、
  flex:none，装 `#insightForm` 与原来的 AI 免责声明。删除了 h3「继续与 AI 讨论」与其 panel。
- 滚动重置由 `scrollInsightTop()` 操作 `#insightScroll`；CSS 给 scroll 区
  `overflow-anchor: none`，不随流式/重渲染把视口拽到底；打开/重开仍是 top=0。
  已有 followups 为空时由 `:not(:empty)` 决定是否显示分隔线。
- 验证：无头 Chrome 恢复 48 步旧讨论 state → `#insightScroll` clientH 617 / scrollH 4019、dock
  bottom=900 = pane bottom=900（固定）、scrollTop=0；scrollTo 600 后 dock bottom 不变，
  studioSync 后 scrollTop 仍 600；重新 open 回 scrollTop=0；heading false；无异常。
  193 tests、lint、mypy、Swift 通过。

## 结果讨论气泡与证据侧栏（build 56）

- 同一轮还修了用户气泡：原 DOM 把 .insight-turn.user 嵌在另一个 .insight-turn 中，外层不是 flex，导致 align-self:flex-end 无效、气泡左对齐且撑到 40rem。给 .insight-turn 加 display:flex;flex-direction:column;gap:8px；.insight-turn.user align-self:flex-end + width:fit-content + margin-left:auto；.insight-question 与 .insight-turn.assistant 都加边框/背景/圆角，像一组对话气泡。无头测量 followups 411–1325：用户气泡 1267–1325（59 宽，右对齐），模型框 411–690（左）。
- 用户截图说「任务详情·参数·下载」和步骤表「这些变成可展开的侧栏」，随后补充「不要放在最上面」。
- #studioInsight 加绝对定位的 #insightSidebar（默认 hidden，宽 min(30rem,94%)，右侧覆盖、可滚）。#insightSidebarToggle 是右侧中部竖排「详情」handle（top:50%、right:0），不是顶端按钮；展开后 handle 隐藏，sidebar 自带「关闭」。aria-expanded 同步。
- studio.js 启动时把 #insightTaskDetails（原来在 #insightMeta 后）和 #insightBatchBox、.insight-table-wrap、#insightSaved、#insightEvidence 串入 #insightSidebarBody；主滚动区只留 header、meta、insightText、reasoning、followups。setInsightSidebar(open) 控制 hidden / is-sidebar-open class / aria；beginInsightLive 与 showNoResult 都会先关侧栏。原渲染函数依据 IDs 继续更新表/roster。
- 验证：无头 Chrome 恢复 48 步旧 discussion：初始 sidebar.hidden=true、toggle display=flex 且 top=503（中间）；taskDetails/insightTable(48 rows)/batchBox 均在 sidebar，不在 #insightScroll；点 toggle → sidebar hidden=false 宽 480、aria-expanded=true、handle display=none、dock 仍在 bottom=900；点 sidebar 关闭 → hidden=true。无异常。193 tests、lint、mypy、Swift 通过。

## 结果讨论删除顶部关闭叉 + 侧栏操作区重排（build 57）

- 用户要求「对话栏右上角那个叉删掉」：删除 `#studioInsight` 内的
  `#insightClose.dialog-close` SVG X 按钮；同时移除它的 onclick 与 syncInsightButtons 中对
  insightClose 的 hidden 切换。Esc 和 view 切换路径仍可退出视图，侧栏的「关闭」是文字按钮。
- 193 tests（test_panel 改 assertNotIn insightClose）、lint/mypy/Swift 通过；无头 Chrome
  restore 旧 discussion 后 #insightClose 为 null 且无异常，侧栏 toggle 等仍工作。
- 用户接着截图：侧栏里「该任务没有申请电子结构文件…」被挤成约 90px 宽的一列，选 cube 和「追加生成」在右侧，很丑。build57 同时重排：
  #insightSidebar 内的 #download/#recover/#canceljob/#appendcubes 改纵向撑满（原先 30px 左右边距）；
  #appendcubes 用 grid：download-copy 跨两列全宽，下一行是 100% 宽 select + auto 追加按钮；
  #download/#recover/#canceljob 的按钮降到文本下方左对齐。无头测 #appendcubes 的 copy 宽 441（body 479），
  select 357 + button 76 同在下一行；截图为证。

## 删除规划会话列表（build 58）

- 用户截图质疑「会话 1 / New research plan」这一栏，问有什么用；确认后说「删了」。
  删除整个 `.studio-sessions` 区（`#studioSessionList` / `#studioSessionCount`），以及
  studio.js 里的会话模型、切换和 localStorage 读写（STUDIO_SESSIONS_KEY /
  STUDIO_ACTIVE_KEY）；启动时主动 removeItem 清掉已存的 `molrelay.studio.sessions.v1`
  和 `molrelay.studio.active.v1`。localStorage 只保留 language 和 theme。
- 「新研究规划」现在只清 thread/structure/verified 并回到欢迎屏；不再维护历史会话。
  顶栏会话标题改为由当前 conversation 首条用户消息计算（studioPlanTitle）；无历史。
  所有原来靠 studioPersistSession 顺带触发的 topbar 刷新改成显式 studioUpdatePlanTopbar
  （agentApplyStructure / agentSubmitMessage / agentFinish / finishStudioBatchSubmit）。
- 验证：无头 Chrome fresh load sessionList 不存在、welcome=true；预置旧 localStorage 两个 key
  后 reload → 都是 null、sessionList 无；submit→title 变第一条目标、reply→usage 123 tokens；
  新研究规划→thread0/structure null/welcome；无异常。193 tests（test_panel assertNotIn
  studioSessionList / STUDIO_SESSIONS_KEY）、lint/mypy/Swift 通过。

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

## `plan-v1` / `plan-v2` 模型回复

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

**`plan-v2`（build 45 起主用）：把「多构象同参数」的限制拿掉。** 每个 `variant` 都可
独立设置全部 `quantum_options`（可换溶剂、基组、方法、task、final_basis、资源等）；
`conformers` 和 `follow_basis` 也按 variant 分别选择。一个例子：

```json
{"status":"ready","plan":{"version":"plan-v2","label":"溶剂与基组筛选",
 "summary":"水相 B3LYP 与乙腈 wB97XD 比较","checks":["不同水平不可直接比能"],
 "variants":[
  {"name":"水相 B3LYP","options":{"task":"optfreq","method":"B3LYP","basis":"6-31G(d)","solvent":"Water"},
   "conformers":2,"follow_basis":"Def2TZVP"},
  {"name":"乙腈 wB97XD","options":{"task":"optfreq","method":"wB97XD","basis":"Def2SVP","solvent":"Acetonitrile"},
   "conformers":2,"follow_basis":null}
 ],"parallel":2}}
```

variant 最多 24 个，`name` 可选（≤40 字），variant 只可有 name/options/conformers/
follow_basis；plan-v2 顶层只可有 version/label/summary/checks/variants/parallel。
合计步数 `Σ conformers×(follow_basis?2:1)` 必须 ≤100。每个 variant 各自经
`conformers_from_model` → `build_batch` → `preflight` → `Quantum` 校验，再合成
一个 `Batch`；step key 为 `v1-c001` / `v1-c001-sp` / `v2-c001` 等，各自独立。
旧的 plan-v1 仍能被 parse_reply/validate_preview 接受。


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

- `python -m unittest discover -s tests`：193 tests OK（12 个 plan-v1/v2 合约测试、
  8 个结果讨论/digest/本地持久化测试、1 个批量取消测试、1 个面板双栏静态测试）；`ruff check .`、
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
- 真实 plan-v2 调用（`deepseek-flash`）：要求比较水相 B3LYP/6-31G(d)+Def2TZVP SP 与乙腈
  wB97XD/Def2SVP，模型返回 2 个独立 variant（各 2 个构象）→ 6 步 preview、parallel 2，
  2.15 s；对应 variant 的 solvent/method/basis 各自不同，没有提交队列。
- 本地持久化：下载测试确认 `local_results.local_path` 指向首次下载目录；resultOpen 用本地
  summary 生成 digest 后，第二次 resultOpen 不调用模型而返回 saved state；followup 后
  turns/history 重载成功；无本地内容时返回 remote_required。无头 Chrome 确认恢复 state 时
  追问输入可用、显示本地结果路径，且可继续追问发送 resultFollowup。
- build46 无头 Chrome（真实 48 步快照与已存 state，stub 回复）：右栏显示「运行台记录」
  （表头+48 行，含计算中 1/待领取 37/已回传 10），summary 写明「含未完成步骤」；点击
  「一键停止批次」发出 `batchCancel{id}`；模拟成功回执后 38 个活动步骤就地变为已取消，
  stop 隐藏，提示「已停止批次：取消 38 个未完成步骤。」无异常。
- 单测：local_queue 两步骤批次已 claim 一步 → `batchCancel` 把 running+queued 两步都置
  cancelled、返 cancelled_steps=2 并只对 claimed 的 win01 step 调 `_windows_cleanup`；
  再调一次 raise PlanError。

- build47 无头 Chrome：初始列表里所有无批次单任务收为「单批次任务 · 16 步」折叠组（.studio-task DOM 0 个，点组头后出现 16 个）；
  .studio-side 的 background-image 测为 none，无异常。

- build48 无头 Chrome：加载即为 plan view 且自动弹出 `#structureDialog`；`#studioPlanView .agent-source`
  与 `.agent-intro` 都不存在；取消 dialog 后点「新研究规划」再次弹出且 thread=0；点
  `#agentPick` 发 selectDrawing；喂入 CCO structure 后结构卡出现、确认按钮仍 disabled，
  勾 `#agentVerified` 后 enabled，点确认 dialog 关闭，header 显示「当前结构：C2H6O · 9 个原子」
  和「更换结构」，再提交目标发出带 structure 的 agentPlan；无异常。

- build49 无头 Chrome：加载后无 `.studio-head`、无 `#agentNewThread`/`#agentModelSettings`/`#agentChangeStructure`，
  `#structureDialog` 自动出现；取消→点「新研究规划」再弹；导 CCO→勾选→确认→提交 agentPlan 全通；无异常。

## 对话贴底与按钮归位（build 77）

- 工作区顶栏的三按钮行 `.studio-actions` 删除；`#recoverAll`（一键恢复）回到运行台
  `.workspace .toolbar`，位于搜索框与「返回工作台」之间；`#newBatch` 和 `#new` 移到左栏
  「新研究规划」下面的 `.studio-new-actions`，去掉原 `primary` 黑底，两者同为描边按钮。
  相关 `.studio-actions` CSS 删除；窄屏首行 18rem→24rem，避免新增按钮挤掉任务列表。
- 规划与结果讨论两处对话新增 `#agentToBottom` / `#insightToBottom` 圆形下箭头按钮
  `.chat-to-bottom`（绝对定位在对应 composer 上方居中，`aria-label`/`title` 为「回到底端」/
  “Back to bottom”）。`chatScrollState` 用 scroll 事件和 ResizeObserver 记录是否在底端；
  `chatSyncBottom` 在 stick 时保持 scrollTop=scrollHeight（reasoning/正文的每次流式更新、
  digest、完成和追问都调用）；用户上滚则 stick=false，显示按钮且不抢滚动；点击
  `chatStickBottom` 回到底端并恢复跟随。成功解读的 `renderInsight` 用 `{keepBottom:true}`，
  不再被 `scrollInsightTop()` 拉回顶部。
- 无头 Chrome（本地 48 步快照与已存 discussion fixture，非机器验证）：恢复讨论后 scrollTop=0
  且按钮显示；点击后到底并隐藏；digest→reasoning→text→完成、followup 发送→流式→完成均
  贴底；流式中滚到顶按钮显示，继续生成不抢滚动，点击后恢复贴底。无异常。219 tests OK，
  ruff/format、mypy、compileall、node --check 通过。
## 检索活动流与上下文修正（build 79）

- 初始解读与每条追问的答案中新增「检索过程」时间线：每轮检索规划（思考）、工具调用
  （查看步骤清单／搜索日志／读取日志等，附 steps、文件、query、行号）和读取文件（step ·
  file）按发生顺序逐行流式出现；完成时显示调用数与文件数。`retrieval.events` 随 record
  保存，打开旧讨论时可从 `retrieval.trace` / sources 回退重建。
- 最终回答的 system prompt 现在明确 `<retrieval>` 是本轮模型自己主动调用只读工具取得的
  结果（能按需读取当前任务或批次的成功回传文件，不能访问任意路径），修正“模型否认自己可以
  读取文件”的答复。build 79 曾在 4 轮 planner 用尽时设置 notice；build 81 已取消这些固定上限（见下）。
- 无头 Chrome 合成流式测试：旧记录回退、events 恢复、初始 digest→retrieval→reasoning→text→完成、
  追问检索行数、最终保存的 events 均通过且无 JS 异常。227 tests、ruff check/format、mypy、
  compileall、node --check 均通过；build 79 已安装到 ~/Applications/MolRelay.app。

## 「检索过程」并入「思考过程」（build 80）

- 去掉单独的「检索过程」标题块，把时间线列表放进原 `#insightReasoning`（summary 仍为
  「思考过程」）。块内依次是 round/tool/file 行、`N 次调用 · M 个文件` 计数行，以及用同样行
  格式呈现的 `◇ 思考 · <reasoning>`；reasoning 流式时块保持展开，无检索的旧行为仍可折叠预览。
- 删除答案下方的「证据来源 · n 个片段 · n 次检索」整块（初始和追问都不再调用
  `renderAnswerSources`，`#insightSources` 移除）；正文里的 `[G1]` 保留为普通文本。
  `retrieval.notice` 移到合并后的思考过程块底部，显示工具截断提示。
- 验证：227 tests、ruff check/format、mypy、compileall、node --check 通过；无头 Chrome（1240×850）
  验证恢复旧 state 后的合并块、初始流式 retrieval→reasoning→text、追问流式、证据来源不存在、
  无 JS 异常；截图 `/private/tmp/molrelay79-merged.png`（合成 fixture）。build 80 已安装。

## 检索额度交给模型（build 81）

- 用户指出：是否继续检索、是否重复查询应由模型判断，固定的 4 轮 / 12 次调用 / 24,000 字符 / 150 秒
  预算会把真实的查询需求提前截断（15:32 那轮就因字符预算用尽，v2-c003 的 geometry 摘录被截断）。
  build 81 删除了 `ROUNDS` / `CALLS` / `BUDGET` 及 `Session.deadline` / `remaining`，也删除了
  64 文件与 80 摘录计数上限；planner 现在一直调用直到自己返回无 tool_calls 的 DONE，最终回答才继续。
- 保留 128 MB 单文件大小上限、HTTP 请求超时、单次 excerpt 的窗口文本上限；`notice` 只在工具错误或
  摘录确实被截断时出现，不再有“检索轮数上限”的正常停机。PLAN 提示明确说没有固定轮数/字符 quota，
  由模型决定何时足够。
- 验证：更新 tests/test_log_tools.py（6 轮才停也接受，notice 为空；旧的 `remaining=0` 断言改为
  继续读取）；full suite、ruff、mypy、compileall、node --check 通过。

## 根因修复：证据选择与绘图契约（build 82）

- 用户指出不能只对“排名”这个问法加关键词。根因一在 `discussion.select_evidence`：
  `views == ["thermochemistry"]` 会把所有 TD 行过滤掉，`views == ["transitions"]` 又把
  optfreq 行过滤掉；词触发很脆，一个“排名”就让排名所需的波长数据消失。现改为 views
  只决定增加哪些重字段（excitations / conformer 等），任何 views 都保留全部 step 的紧凑行
  （含 strongest_transition/state）并总是附 strongest_by_condition。显式 step key 过滤保留。
- 根因二是绘图标记契约不一致：`OUTPUT_GUIDE` 只说明单个纵轴列，渲染器只匹配单列，但模型
  会自然写 `[[plot:bar:2,3,4,5,6]]` 说明分组对比，结果它变成字面段落且模型仍称已渲染。
  build 82 支持逗号分隔多列的分组柱状图/多系列折线（缺失用 NaN 跳过不补零、带图例），
  prompt 补了该语法。已有旧回答的该标记也能重新渲染。
- 根因三：模型把上一轮的“数据未取到”当成事实。每轮 evidence 加 `selection_note`，system
  prompt 明确每轮从当前 digest 重新选择、不得沿用旧缺失说法；并规定态编号必须取
  strongest_transition.state（修复“多为 S5/排名2起 S5”与实际 S4/S1 不符）。
- 验证：`test_transition_lookup_and_free_energy_references` 增“排名”仍返回 3 个 TD 行及
  strongest_by_condition；prompt 断言 selection_note/不得沿用；无头 Chrome 真实 state 确认
  `[[plot:bar:2,3,4,5,6]]` 渲染为 5 系列（18 个非缺失柱、5 图例）无异常，227 tests、
  ruff、mypy、compileall、node --check 全过。

## 研究建议与冲突优先（build 86 · M6）

- `discussion.conflicts(digest, question)` 由本地程序检测证据冲突：重复 step key、参考条件不一致、
  同字段混合单位、scientific_status=review、终止/分析异常、input_conflicts、几何依赖不一致、
  同一条件下态编号不一致，以及研究记录里 disputed finding。每项给 label、原因、影响步骤和
  区分方法；`disputed` 同时保留支持内容和反驳。空列表仅表示未发现，不表示数据完整。
- `discussion.guidance` 把冲突转成按最小行动分级的建议：reuse → reread / reanalyze →
  new computation。每条有 hypothesis / needed / expected / support（当前软件是否支持），
  固定 `status="proposed"`，文本明确「尚未执行，未写入队列」。没有冲突时不强行附加下一步。
  `style_only` 命令（与 panel 的 editFromChat 词表同源）只保留 `status_labels`，不写长冲突
  提示；问候/短寒暄也不带引导。
- `explain.build_messages`、`build_discussion_messages` 把 `guidance` 放进 evidence，
  并在 system 文本 `GUIDANCE_GUIDE` 要求：冲突在答案开头说一次，建议按影响范围与最小行动
  排序，不估成本，纯样式只确认，不能把 proposed 说成已提交。`_answer` 再在本地把
  conflict_notice 预置到答案开头，并把 next_step_text 附在末尾，所以即使模型想「直接赞同
  用户」，开头也已给出冲突与区分方法；流式 on_delta 同样先送冲突提示。
- 结构化 writer 的 hypothesis 在没有冲突（证据已足够）时不得建议重算/重提交；
  `research_checks.check_result(..., allow_new_work=False)` 会判无效并走既有一次重试。
  普通自由文本仍只受限 prompt 和确定性前置提示，不算自动验证模型推理。
- `conflicts` / `next_steps` / `guidance` 保存在新分析记录；`local_results.save_followup` 的 turn
  保存冲突与建议。旧记录、旧讨论没有这些字段仍能显示。controller/worker 无改动，没有入队入口。
- 验证：`test_research_replay` 新增反例（证据足够却要求重算、冲突仍直接赞同用户、样式修改
  不重复冲突 disclaimer、greeting/smalltalk、建议四字段、持久化、支持+反驳）；六类 24 个合成
  variant 的冲突检测均为 complete/missing/rewrite 0 冲突、conflict 1 冲突。详见
  [评测报告](../Research-Agent-Evaluation.md) 的 Build 86 节。

## 范围与未完成


- 本切片只接了单分子 ChemDraw MOL/CDXML/SMILES 结构；SDF 多记录选择/records/embed 未在
  规划 UI 暴露。多步自由依赖（`after`/`geometry_from` 任意图）未开放给模型；目前是
  手工批次已有的构象 + `follow_basis` 形状。
- 没有实现 §9 的完整可信结构引用/确认 token：本地用已确认结构重新 `drawing()` 和同一
  `batch_preview()`，前端在换结构/继续对话时丢弃旧预览；controller/worker 协议未改。
- 尚未完成「已授权 Windows 16W 主机上的真实 Opt+Freq 与下载校验」或独立验收，不能将
  §9 整体标记为完成。

## M6.1 · Build 87

- 讨论中的显式样本范围由证据选择、只读工具和核算请求共同使用。重复步骤标识不再解析到任意一个作业。单独询问候选是否全局最优时仍需考察其他候选。
- 新记录保存 publication-v1。observation 对应本地读取，checked 对应按结果 ID 发布的本地核算报告，restricted 对应受限回答，discussion 保留开放式解释。旧记录仍可打开。
- 结构化写作接口只接收有序 result_ids 与可选 plot。额外字段触发一次重试，仍不合格则使用本地报告。未核实的正文与推理不进入受限回答的流、存档或导出。
- 优先使用核算后的组内检查。单位已换算、条件已分组时，不重复套用整批原始字段差异。工具建议按当前可寻址记录和相同请求契约预检，无法绑定的步骤转为人工核对。建议不触发队列写入。
- 样本名识别和本地直接读取覆盖有限的明确表达。普通讨论仍由模型生成，发布模式不能证明科学正确性。
