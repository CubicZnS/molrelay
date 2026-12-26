# 批次解读：基于证据摘要的大语言模型结果分析

`batch-explain-v1` 是 operator 本机的可选读结果助手。它不新增控制端路由，不改变
`batch-v1`、`conformer-v1`、worker 协议或任何结果文件；模型只能解释一份确定性的
证据摘要，不能改写数值、队列或科学状态。

## 从哪里开始

- 面板：展开或收起一个批次（例如“多构象批次”）后，点击批次栏右侧的「解读」。原生拨号框
  要求 Operator 口令；面板读取该批次已回传的 `summary.json`，在本地生成摘要后，发送给
  已配置的 OpenAI 兼容 `chat/completions` 接口。首次使用先点右上角「模型设置」。
- CLI：先照常 `batch fetch`，然后：

  ```sh
  python -m molrelay batch explain results/batch-id --out results/batch-id-explain
  # 只生成证据摘要和阅读提示，不联网：
  python -m molrelay batch explain results/batch-id --out results/batch-id-explain --digest-only
  ```

  要把 API Key 交给 CLI，可设 `MOLRELAY_LLM_API_KEY`（不要写进命令、仓库或日志）。
  模型和接口也可以用 `--model` / `--endpoint` 临时覆盖；否则读取面板保存的设置。
- 每次成功解读会保存到
  `~/Library/Application Support/MolRelay/analyses/<batch-id>/<time>/`:
  `digest.json`（发给模型的完整证据）、`analysis.json`（模型文本、用量、哈希）、
  `analysis.md`（供人阅读的一页报告）。面板同时打开同一份解读，并附可折叠的证据 JSON。

## 模型设置与数据去向

- 模型：右上角「模型设置」。接口地址必须是 `https://`；默认
  `https://api.deepseek.com/chat/completions`，默认模型 `deepseek-flash`。
- 非秘密设置写入 `~/Library/Application Support/MolRelay/llm.json`（0600）。
  API Key 只写入 macOS 登录钥匙串：service `local.molrelay.llm.v1`、account `molrelay`。
  设置对话框只显示“有没有 Key”，不回显 Key。`MOLRELAY_LLM_API_KEY` 环境变量优先于钥匙串。
- 发出去的只有证据摘要：步骤 key / 状态 / 方法基组 / 溶剂电荷 / Gibbs 数值 / issues，
  以及本地启发式诊断。**不发送**原始 `job.log`、检查点、完整几何坐标或文件。
- 模型返回的只是解释文本；不写回 `summary.json`、`conformer-summary.json` 或队列。
  若模型服务出错，面板显示简短错误，不改动任何数据。

## 证据摘要（batch-explain-v1）

`molrelay/explain.py` 的 `build_digest` 是唯一进入提示词的数据。主要字段：

| 字段 | 含义 |
| --- | --- |
| `batch` | 批次 id、label、state、状态计数、预算 |
| `coverage` | 总步数、state / scientific_status 计数、可用 G 的数量、missing 列表 |
| `reading_guide` | 固定阅读规则（succeeded≠normal；incomplete 无权重；g=1 等） |
| `steps` | 每步状态、方法/基组、溶剂、电荷、G、虚频数、issues、电子结构 issue；`delta_g_kj_mol` 是相对全部可用 G 的最低值的算术参考，不是 conformer-v1 排名 |
| `conformer_v1` | 对完整预期候选集合运行现有 `conformers.summarize` 的结果（compact）；不完整时为 `incomplete`、ranking 为空 |
| `eligible_subset` | 当完整集合不完整时，只对现有 `eligible=true` 的 normal 子集做显式 `--steps` 的 conformer-v1 汇总；带 `note`，只是条件性、探索性结果 |
| `symmetry_diagnostics` | 独立于 conformer-v1 的启发式同结构/对映提示（见下） |

`delta_g_kj_mol` 在 `steps` 上按全部已成功且报告 G 的 optfreq 候选计算；仅用于阅读，
不构成合格判定。`conformer_v1.ranking` 的判定仍完全由 `conformers.py` 决定。

`batch.state=open` 才表示仍有等待、排队或运行中的步骤；`incomplete` 表示批次已结束但
存在 review、failed 或缺项，**不是仍在计算**。提示词和 `reading_guide` 明确要求模型区分二者。

### 为什么不完整的批次仍能看到一点排序

`conformer-v1` 的契约不变：只有全部被选候选 succeeded + scientific_status=normal + 有 G
+ 无虚频 + 条件一致 + 几何一致时才 `complete`。本功能不会放宽这条规则。对于部分合格的
批次，摘要另外放入 `eligible_subset`：它把合格的 normal 步骤作为显式 `--steps` 交给同一个
`summarize`，因此每个数字都来自既有 conformer-v1。提示词强制模型说明这不是整批结论、
并列出缺失的 step；它不得把子集权重称为总体布居。

### symmetry_diagnostics

现有 conformer-v1 的去重只比较同原子顺序、proper-rotation 全原子 RMSD（0.05 Å）与能量
（0.1 kcal/mol），不枚举对称等价原子。对中小体系（≤32 原子），本功能用 RDKit 从最后几何
判定连接，枚举元素与连接图一致的原子置换，再对每个置换做同样的 aligned RMSD；在能量容差
内 RMSD ≤0.05 Å 的成对计入 `same_structure_suspects`（并连成 `same_structure_clusters`）；
反射（z → −z）后再对齐、RMSD ≤0.05 Å 的成对计入 `mirror_pairs`。超过 80 个候选或超过 256
个置换时跳过，不让启发式失败影响摘要。

这一步只提供“请核对”的提示，不进入 conformer-v1 的正式去重、排名或权重。若提示属实，
现行同序 RMSD 分组中的重复计数会抬高表观权重；不要手动把它当简并度，也不要自动合并。

## 提示词规则与解读输出

系统提示（`SYSTEM_PROMPT`）要求：只用 `<evidence>` 的数字；区分 succeeded 与
scientific_status=normal；`conformer_v1.status != complete` 不得给总体布居；
`eligible_subset` 是 条件性结果；不得称“全局最低点”；默认 g=1 不得用采样数当简并度；
引用 step key；不提出自动重算或自动提交。模型输出为简体中文 Markdown，固定四节：
结论、主要发现、质量与限制、下一步。界面不再显示原先的阅读规则蓝框（`reading_guide` 仍保留在证据中供模型使用）。

`analyze_digest` 记录模型名、接口、`prompt_sha256`、`digest_sha256`、usage 与文本；
不会把 API Key 写入记录或报告。面板把文本以安全 DOM 方式渲染（不使用 innerHTML），
并显示整张证据摘要的 JSON 原样。

build 27 起，`analyze_digest` 还记录 `elapsed_seconds` 和模型响应中的
`message.reasoning_content`（`reasoning_text`，如果接口返回）。面板在解读正文下方以默认折叠的
「思考过程（模型返回的 reasoning）」显示它，并在 meta 行显示模型用时。这是 API 的原始
reasoning 文本，不是本机程序日志，也不保证完整或正确；`analysis.json` / `analysis.md` 同样
保留它（Markdown 中放在 `<details>` 里）。不返回 reasoning_content 的模型该块隐藏。

- 2026-12-26 实测：DeepSeek `deepseek-flash` 返回 2324 字符 reasoning（636 reasoning tokens），
  用时 9.12 s（提示词改为明确 state 语义后，回答不再把 incomplete 说成尚未结束）。

## 已做的验证（2026-12-25）

- 合成测试：部分批次 → `incomplete` + `eligible_subset`、完整批次 → complete；设置地址/模型校验；
  OpenAI 兼容响应解析；prompt/digest 哈希绑定；`--digest-only` CLI。
- 单元测试：`python -m unittest discover -s tests -v` → 168 tests OK；`ruff check .`、
  `ruff format --check .`、`mypy molrelay`、`python -m compileall -q molrelay` 通过。
- 真实批次 `81ea132c87a942ee9a42115e13505076`（20 步乙二醇 OptFreq，B3LYP/6-31G(d)，
  Toluene）生成摘要并调用 DeepSeek：19 succeeded（16 normal、3 review），1 failed；
  `conformer_v1.status=incomplete`，`eligible_subset=true` 的 16 个 normal 候选可读；
  `symmetry_diagnostics` 发现 c014/c003/c017 同构、c018 为其镜像等，提示权重不能直接当物理布居。
- 无头 Chrome 打开内置面板 HTML：批次栏「解读」→ 发送 `batchExplain` → 结果对话框显示 20 行
  数据表、五节解读、证据 JSON、已保存路径；模型设置读取/保存；中英文切换。
- 2026-12-26：带 reasoning_content 的响应、`elapsed_seconds` 字段和无 reasoning 模型的隐藏
  分支通过测试与无头 Chrome 检查；build 27 已安装。

## 实时显示（build 29）

点击批次栏的「解读」时，JavaScript 会立即打开「批次解读」对话框并显示「正在读取批次结果」；
随后才是原生 Operator 口令框。口令通过后，本地 bridge 通过 stdout 的 `{"progress": ...}` 行
（与下载进度同一通道）推送；Swift 将其转给页面的 `insightProgress`，不是新的 HTTP 路由：

- `{"phase":"digest","digest":…}`：证据摘要已就绪，立即填好 20 行步骤表和证据；
- `{"phase":"reasoning","text":"…"}`：`chat_completion_stream` 收到的 `reasoning_content` 增量；
  面板会展开「思考过程」折叠块并实时追加；
- `{"phase":"text","text":"…"}`：正式答案的 `delta.content` 增量，实时以 Markdown 段落渲染；
- `{"phase":"done","saved":"…"}`：最终 `operatorResult` 到来后，用完整记录再渲染一次并显示保存路径。

`chat_completion_stream` 使用 OpenAI 兼容的 `stream: true`、`stream_options.include_usage: true`，
逐行读取 `data: …` / `data: [DONE]` SSE；`delta.reasoning_content` 与 `delta.content` 分别累积并
回调 `on_delta("reasoning"|"text", chunk)`。若服务端忽略 stream 返回普通 JSON，则回退读全量。
bridge 侧把增量按 80 ms 时间片合并（避免每 token 一次 IPC），再作为 progress 行发出。
`operatorResult` 仍传完整的 `digest`/`analysis`/`saved`，保证最终留档一致；若中途错误，对话框/
#receipt 显示错误并复位 `operation`，不会卡住后续点击。

实测（2026-12-26）：20 步乙二醇摘要流式调用 deepseek-flash，首条 reasoning 增量约 0.49 s
到达，总耗时 19.74 s（该次 8,860 字符 reasoning、3,636 字符正文）。

## 取消解读（build 30）

流式解读进行中，对话框底部只显示「取消解读」（其他按钮暂时隐藏，Esc 也触发取消）；按钮调用
专用 WKScriptMessageHandler `cancelExplain`（无需口令）。Swift `cancelExplain()` 仅当
`operating && activeAction == "batchExplain"` 时生效：

1. `explainEpoch += 1`，使排队中的 `insightProgress` 与旧任务的 completion 在各自 epoch 检查处
   直接返回，不再写回界面；
2. 立即 `finish(["cancelled": true])` → `operatorResult` → 前端清 `insightStream`、恢复按钮、
   关闭解读窗口并在 #receipt 显示「已取消解读。」；
3. 对保存的 `Process` 发 SIGTERM，等 1 秒仍存活则 `kill(pid, SIGKILL)`；进程死掉即关闭
   urllib 的 SSE 连接。若取消发生在 Process 启动回调到达前，epoch 不匹配的 `started` 回调会
   直接 terminate 新进程。

取消不写 `analyses/`：只有 analyze_digest 完整返回且 `_save_explanation` 之后才有记录，半截文本
不落盘。取消后可再次点击「解读」重新开始。
## 限制

- 这是解释层，不是新的科学计算或自动决策。LLM 可能出错，报告始终带“仅供参考”提示；
  以原始日志、`summary.json` 和既有科学检查为准。
- 不发送原始日志，模型也无法重新检查未包含在摘要中的细节；`symmetry_diagnostics` 是启发式，
  依赖连接感知且只覆盖中小体系，可能漏报或误报，需要人工核对。
- 已加入批次解读的流式显示（build 29）；尚未加入单任务逐段解读、对话式追问或模型调用计费/限额；也没有新的控制器接口。
