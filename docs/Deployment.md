# MolRelay 三机上手指南

量化计算请先看 [Gaussian 操作指南](Gaussian.md)。下方的旧版演示只验证力场和队列。

## 先在一台电脑上跑通

在当前 Mac 的「iCloud 云盘 → MolRelay」中双击 `Start.command`，回车即可计算阿司匹林。也可以输入“帮我算一下乙醇的最佳构象”。结果文件夹会自动打开。首次加载 RDKit 可能需要几十秒。

在 Windows 上安装 64 位 Python 3.12，包含 Python Launcher。用有仓库访问权的账号克隆到本地非同步目录，建议使用短路径。以下命令用于命令提示符 cmd.exe。

```bat
git clone https://github.com/CubicZnS/molrelay.git
cd molrelay
scripts\demo.cmd
```

也可直接双击 `scripts\demo.cmd`。首次运行从 PyPI 安装依赖到仓库的 .venv。若安装中断，重新运行 `scripts\setup.cmd`。已有旧版环境时，更新代码后也要重跑 setup。诊断命令为 `.venv\Scripts\python.exe -m molrelay doctor`。

本地演示依次启动临时队列、领取任务、调用 RDKit 子进程、回传和校验结果。成功时出现 succeeded 和结果目录。每次生成新目录，已有文件不会被覆盖。

| 文件 | 用途 |
| --- | --- |
| report.md | 中文计算摘要、排序、限制和阿司匹林接触几何 |
| conformers.sdf | 依照排名保存的三维结构，含氢和 MMFF94s 能量属性 |
| summary.json | 输入、版本、方法、采样种子、能量及几何数据 |
| candidate.gjf | 排名第一的候选结构对应的 Gaussian 输入草案，计算前需审查 |
| sha256.json | 四个文件的内容摘要，便于检查传输一致性 |

当前支持阿司匹林、乙醇、正丁烷、咖啡因及其英文名。其他小分子可以直接传 SMILES，例如 `./scripts/molrelay demo --smiles 'CCCO' --samples 32`。只接受受支持的中性单片段分子，要求立体化学明确。样本数为 1 至 128。遇到溶剂、自由能、离子或对接需求时，请勿直接用默认筛选结果替代。

## 在 Mac mini 上建队列

建议各设备分别从 GitHub 克隆，在非同步本地磁盘运行。若使用同步到 mini 的 iCloud 目录，也只运行其中的程序，避免在多台机器同时编辑同一份 Git 工作区。控制端数据库默认在本机的 `~/Library/Application Support/MolRelay`，退出和重启均保留。

在 Mac mini 上安装 Python 3.12 至 3.14。从仓库目录运行下面两行，或者双击 `Mini.command`。

```sh
./scripts/setup.sh control
./scripts/molrelay serve
```

根据提示输入两组不同的随机口令，每组至少 24 个可打印 ASCII 字符。用密码管理器生成和保管。第一组 Operator 仅供提交端，第二组 Worker 仅供计算端。请勿把它们放进命令、脚本、聊天、Git 或 iCloud。程序只在当前进程中使用，两端重启时需重新输入对应值。

控制端只监听本机 127.0.0.1:8731。先在 mini 的另一个终端运行 `./scripts/molrelay list`，输入 Operator 口令，首次应显示空列表。

### 让另外两台机器接入

三台设备需在同一受控 Tailscale 网络，且 mini 已获准使用 HTTPS。先检查现有 Serve 配置，避免覆盖别的服务。下面使用前台转发，端口 8443 无占用时再执行第二条。它会在私有网络中提供 HTTPS 访问，保持终端开启，按 Ctrl+C 可结束前台转发。若 Mac 未配置 tailscale 命令，可用 `/Applications/Tailscale.app/Contents/MacOS/Tailscale` 替代。

```sh
tailscale serve status
tailscale serve --https=8443 http://127.0.0.1:8731
```

只在自己管理的私有网络中操作，按实际访问策略限制到指定设备。不要开启 Funnel、路由器端口转发或公开代理。后续把示例域名替换成上面输出的完整 HTTPS 地址，保留端口。只向核对过的 mini 地址输入口令。详见 [Tailscale Serve 文档](https://tailscale.com/docs/reference/tailscale-cli/serve)。

## 在 Windows 接单

先完成本地演示，再在 cmd.exe 的仓库目录执行下列命令，输入 Worker 口令。窗口需保持开启。

```bat
scripts\worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net:8443
```

Worker 每次只算一个任务，默认每 5 秒拉取，执行时约每 5 秒发送一次心跳。工作记录位于 `%LOCALAPPDATA%\MolRelay\worker`。同一目录使用独占锁。重启时保留相同的 URL、节点名称和数据目录，才会找到原来的待上传记录。不同节点需用 `python -m molrelay worker --name win02 --url ...` 指定不同名称。

### Windows 双 Worker 均衡调度

当前工作站由同一登录会话中的两个计划任务管理。它们使用同一账户，分别指定 `--name win01 --dual` 和 `--name win02 --dual`，优先级均为 4。双 Worker 模式只在 Windows 使用。不要用下面旧的单 Worker 安装方式覆盖计划任务。

1. 先部署支持 `/claim/windows-v2` 的控制器，再部署包含 `molrelay/winpair.py` 的 Windows 版本。保留原来的 URL、节点名和数据目录。两个任务使用独立的本地目录锁。
2. 在控制端队列文件旁放置 `windows-v2.required` 会要求这两个节点的新领取请求使用 v2。旧版在回传后下一次领取会收到 HTTP 426 并退出。此标记不会启动新版，请先准备交接。已有领取重放、心跳和回传不受影响。回退到 v1 前需移除标记。
3. 两个节点按物理核与能效等级均分 CPU，并都保留编号最高的逻辑 CPU 所在核心（本机两端共享 CPU 15；8 线程时 win01 掩码为 [0,1,4,5,8,9,12,14,15]，win02 为 [2,3,6,7,10,11,13,15]）。同时检查物理内存、实测提交余量、磁盘和同机任务预算，不预支 pagefile 扩容。已在运行的计算保留原设置。预留不足时保持排队，无需恢复或重复提交。
4. 连续两次失败，或一次非零退出且日志为 0 字节后，该 slot 会写 `failures.json` 并暂停。人工排查后归档该文件并重新启动对应登录任务；不要删除 `pending.json`，不要原地重试已领取的 attempt。
5. 实机确认请同时看两条节点心跳、两个不同的任务编号，以及新启动的 Gaussian 和辅助进程的 CPU 亲和性。两边的完成数量可能不同。

### Windows Gaussian 16W 单 Worker（旧版部署）

Gaussian 任务使用按 engine 隔离的另一条 worker（只领取 `gaussian-v1`，不会动上面的旧 `screen-v1` 队列）。首次先 `scripts\setup.cmd`，然后：

```bat
scripts\gaussian-worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net:8443 --name win01
```

等价于 `.venv\Scripts\python.exe -m molrelay worker --engine gaussian-v1 --url URL --name win01`；会自动发现 `D:\G16W\g16.exe`（必要时 `--exe`）。它独立目录/scratch 调 Gaussian、写 `progress.jsonl` 与 `execution.json`、formchk、分块上传、断点续传；worker 崩溃后不重算已领取的 attempt。锁屏下运行已实测通过（`D:\MolRelayTests\locked03`）。详见 [Gaussian 16W 集成](Gaussian16W-Integration.md)、[Windows 节点搭建](Windows-Setup.md)、[Windows 实机测试报告](Windows-Test-Report.md)。

登录后自动启动：2026-12-25 已为 win01 注册用户级 `MolRelay Gaussian Worker` AtLogOn 任务，`windows-worker-login.py run` 从 Windows Credential Manager（target `MolRelay/win01-worker`）读取 Worker 口令并启动 gaussian-v1 worker（pythonw 无控制台，日志 `%LOCALAPPDATA%\MolRelay\win01-login.log`）。卸载用 `scripts\uninstall-login-task.ps1`（不删 credential；用 `windows-worker-login.py delete` 清）。`AutoAdminLogon=0`，重启后仍需有人登录 Windows 才触发。

## 本机运行面板

双击 MacBook 的 `~/Applications/MolRelay.app`。升级时用新构建替换这个应用。窗口可见时约每 10 秒刷新一次，也可手动刷新。
筛选或搜索分子式、任务 ID、方法和节点。点开任务查看计算设置、时间和科学检查。
窗口关闭或 MacBook 休眠会暂停查看，远程队列和计算不受影响。

右上角 `EN` / `中文` 切换整个面板及原生对话框的中英文；偏好保存在本机。化学式（含下标与电荷上标）、电子密度/轨道积分使用随应用打包的 KaTeX 排版，完全离线，不请求外网资源。

### ChemDraw 单分子计算

1. 在「新建计算任务 → ChemDraw」选择或拖入一个 UTF-8 的 MOL V2000、V3000 或受限 CDXML，最大 256 KiB。也可在 ChemDraw 选中单分子，选择 Edit → Copy As → SMILES，再点「粘贴结构」。普通复制若只有图片或 CDX，请改用 MOL。不要用 SMILES 绕过增强立体组提示。先确认样品确实是指定的单一构型。
2. 先试 [S-乳酸](../examples/chemdraw/lactic-S.mol) 和 [R-乳酸](../examples/chemdraw/lactic-R.mol)。核对 2S 与 2R、形式电荷、映射和氢。拖动右图旋转，滚轮缩放，选中键查看距离。默认生成一个 ETKDGv3 构象，已有三维 MOL 可切换到源坐标。二维图按源坐标重绘，补氢为软件生成。XYZ 仅代表坐标，不推断键级。
3. 选择模板与参数。图结构仅开放单片段闭壳层单重态，最多 100 个源原子，补氢后最多 250 个。TS 和 IRC 需使用人工核对的 XYZ。预览后勾选确认，再在原生窗口授权。预览不入队。切换来源、三维坐标或参数后须重新预览。
4. 从「已回传」下载并校验后查看各段。区分执行端检查、本机复核、程序终止与人工意见。虚频数仅对有模式的段显示。精修的末段能量是单点电子能，低水平 G 单独列出。追加意见会在当前下载目录创建独立的 review-*.json。
5. 授权提交时，本机先将预览、结构与摘要保存在 `~/Library/Application Support/MolRelay/previews/`，不会上传源图。下载目录包含 request.json、provenance.json、原始文件及 analysis。匹配到本机记录时另附 preview.json。请按研究数据管理这些目录。其他机器下载时可能没有源图及尝试信息。

详见 [M2 验收记录](M2-Validation.md)。单分子 ChemDraw 入口不支持多记录 SDF；SDF 记录与多构象批次用下面的「新建研究批次」。不支持反应图、图片识别或二进制 CDX。

### 新建研究批次（面板 2.0）

1. 点主窗口的「新建研究批次」。面板与「新建计算任务」相同：顶端是 ChemDraw / SMILES / SDF 标签，左侧输入与结构预览，右侧统一计算参数、Gaussian 输入预览和确认。ChemDraw 可选 CDXML 或 MOL（拖入、选择文件或粘贴结构），SMILES 直接输入；两者都用同一分子图按 ETKDGv3 生成 1–24 个候选构象（默认 4）。SDF 可粘贴文本或选 `.sdf` 文件（最大 4 MiB），可填记录选择（如 `1,3-5`）。
2. 设置候选构象数、标签、并行上限与任务（Opt+Freq、Opt、Freq、SP、TD）、方法、基组、溶剂、电荷/多重度、核数、内存、NPA、追加 SP 基组（`--follow-basis`）。点击「生成预览」会在本机构建并显示结构、步骤、依赖、`geometry_from`、原子数、预算和首个步骤的 Gaussian 输入；预览不入队。修改任何输入都会作废预览并恢复「生成预览」。
3. 勾选已核对后按钮变为「确认提交批次」，在原生对话框输入 Operator 口令。回执后任务队列会把同一批次的步骤折叠成一条可展开的栏：栏上显示标签、总步数、各状态计数和并行上限，默认收起；展开后显示每步的 step key 和普通任务行，沿用浅色样式。非批次的独立单任务也收进同一条「单批次任务」折叠栏，使用同一套展开方式和头部计数。每条折叠栏的铅笔按钮可以自定义「项目名字」：名字只是本机面板的显示别名，保存在本机 UserDefaults，不修改控制端上的批次标签，留空则恢复默认（「单批次任务」或批次标签）。新建批次时的「项目名字」字段会写入批次 label。展开状态在本次面板里保留，搜索可按项目名字/批次标签/步骤匹配。任务详情会显示「批次」和「步骤」。`等待依赖` 和 `依赖受阻` 状态分别表示等待前置步骤和前置失败/复核/几何不可用。
4. 面板只提供批次构建、预览和提交。批次总体状态、等待、下载和取消仍用 CLI：`molrelay batch status/wait/cancel/fetch`（见 [M3 研究批次](M3-Batch.md)）。

### 构象相对自由能与布居（M4，v0.6，已实测乙醇两构象）

`batch fetch` 完成后运行 `./scripts/molrelay batch conformers <fetch目录> --out <新目录>`：默认汇总所有根 `optfreq` 步骤；有缺项会给出 coverage/missing 但不生成排名或权重（退出码 2）。`--steps` 可选子集，`--degeneracy c001=2` 给去重后的组代表声明 g。输出 `conformer-summary.json`、`coverage.csv`、`ranking.csv` 和 `report.md`。公式、阈值、去重方法和限制见 [M4-Conformers.md](M4-Conformers.md)；已在 16W 上跑通真实的乙醇两构象 OptFreq 批次（complete，权重 50.1/49.9），并做 127 tests。

### 电子密度与 HOMO/LUMO 文件（v0.5，已实测水分子 SP）

任务对话框的「电子结构文件」可选电子密度 cube、HOMO/LUMO cube 或两者（命令行 `--cubes density|frontier|density+frontier`；批次对话框也有）。回传的是原始 Gaussian cube 文件，不做等值面图。它需要 Windows 16W 的 `cubegen.exe`，并通过新的 `electronic-v1` claim 能力门控。**升级时先更新 Mac mini 控制端，再更新 Windows worker 与面板**；旧 worker 不会领取 cube 任务。先看 `quantum doctor` 的 `cubegen` 字段。2026-12-24 已在 16W 上实测 water SP：`FDensity=SCF`（不是冻结芯的 `density=scf`）得到 80³ 全电子密度积分 9.938826 e，HOMO/LUMO 归一化 0.99999/0.99915，状态 normal。细节与单位见 [Electronic-Structure.md](Electronic-Structure.md)。

### 新建计算任务与下载结果

1. 点击「新建计算任务」。可输入「计算乙醇在水中的结构优化和频率，4 核，8 GB」或「计算 CAS 123-86-4 的单点能」。也可以单独输入 CAS 号、单分子 SMILES，或选择 UTF-8 单帧 XYZ 文件（最多 64 KB）。ChemDraw 中可选中单个分子，使用 Edit → Copy As → SMILES，再粘贴至 SMILES 页。
2. 点击「生成预览」。中文解析用本机规则识别常见分子名、CAS 和参数，不调用云模型。未指定时默认气相 B3LYP/6-31G(d)、优化和频率、中性单重态、2 核、2 GB。检查分子、电子状态、溶剂和资源，展开 Gaussian 输入预览核对坐标。修改后重新生成预览。根据 SMILES 生成的单个初始构型没有经过能量优化。
3. 勾选核对声明并点击「确认提交」，在 macOS 安全输入框输入 Operator 口令。看到 Mac mini 接收回执后才算入队。遇到不确定的结果，先核对队列，保留当前预览并原样重试可复用同一个任务 ID。关闭窗口或重新预览会生成新 ID。
4. 从「已回传」任务详情点击「下载结果」，选择父目录并输入 Operator 口令。校验成功后访达显示新文件夹。保留原始日志、输入、分析和实际回传的检查点。文件回传成功仍须检查科学状态。
5. 下载时页脚会显示进度条：已下载字节 / 总字节、当前文件和百分比；到 100% 后改为“正在校验并分析”。进度按分块完成更新，失败后的重试仍从头下载。
   build 20 起刚点“下载结果”就会先显示 0% 进度条与“正在连接 Mac mini，等待下载数据…”，不会等到第一个分块到达才出现。


### 恢复任务（panel 2.0 build 21）

未成功结束的任务（状态不是 `succeeded`）在任务详情底部有「恢复任务」。点击后在原生对话框输入 Operator 口令：旧任务记为 `failed`（原错误保留；没有错误则记 `recovered`），不再重算旧 attempt；相同 gaussian-v1 请求以新的任务 ID 重新排队。若旧任务是批次步骤，会新建一个沿用当前「项目名字」作 label 的一步批次（预算 max_jobs=1 / max_parallel=1，step key 沿用原值，如 c013）；旧批次其他等待依赖会因旧步骤失败而 blocked。新任务详情会显示「恢复自」旧 ID。重复请求幂等（同一旧 ID 返回同一个新任务）。`succeeded` 任务不提供此按钮；此操作为手动，不做自动重试。

### 一键恢复（panel 2.0 build 22）

工具栏的「一键恢复」用在断电之后：输入 Operator 口令后，控制端只挑两类中断任务——心跳超过 60 秒的 `running`，以及 `error=interrupted` 的 `failed`（跳过已有 replacement 的旧任务）——逐个按「恢复任务」的同一原子规则处理：旧任务 failed、同名同输入的新任务入队（批次步骤继承当前项目名字）。返回计数并刷新。随后若 win01 的 `last_seen` 超过 60 秒，面板会用固定的 SSH 命令启动 Windows 登录任务 `MolRelay Gaussian Worker`（凭据管理器模式，无需输入 Worker 口令），最多等 20 秒看心跳，并报告 worker 状态（online/started/timeout/error）。不会动 blocked 依赖分支、正常排队/已完成任务或仍新鲜的 running 任务；没有自动重试。

### 取消任务（panel 2.0 build 24）

未完成的任务（queued / waiting / blocked / claimed / running / stale / returning 等）在任务详情底部有「取消任务」。输入 Operator 口令后会：① 控制端把任务记为 `cancelled`，同时删除该任务的 chunks、result/error（等待依赖按原规则 block）；② 若任务在 win01 上，通过固定 SSH 脚本（scan ticket.id）等待 worker 心跳取消（最多约 10 秒）→ 剩余相关进程按 run 目录 cwd 用 psutil 杀进程树 → 删除该 attempt 目录 → 若 `pending.json` 指向该 attempt 也删除；③ 本机 preview receipt 也删除。失败或已完成的任务不能取消。取消后状态保留为「已取消」，不会自动重试。

### 追加生成电子结构文件（panel 2.0 build 25）

已成功回传但请求时 `cubes=none` 的任务，任务详情底部有电子结构文件选择框（电子密度 / HOMO-LUMO / 两者）和「追加生成」按钮。点击前需已下载该任务的结果文件夹（含 job.fchk / request.json / summary.json）；输入 Operator 口令后，它复用该 job.fchk 在 Windows 上直接 cubegen（不重跑 SCF），用与在线路径相同的校验，然后把 cube 和 `electronic.json` 追加写回该下载文件夹。不会覆盖已有 cube，不改队列状态。已请求过 cube 的任务没有此按钮。
### 批次大模型解读（panel 2.0 build 26，build 27 显示思考过程）
有批次的折叠栏右侧新增「解读」按钮。输入 Operator 口令后，本机读取该批次的步骤摘要，生成
确定性的证据摘要（覆盖、issues、conformer-v1、合格子集的条件性视图、启发式对称诊断），
再发给已配置的 OpenAI 兼容 `chat/completions` 接口。结果在对话框中分行展示，也保存在
`~/Library/Application Support/MolRelay/analyses/<批次 id>/<时间>/`。
首次使用点右上角「模型设置」：接口地址须为 https（默认 DeepSeek），模型默认 `deepseek-flash`，
API Key 写入 macOS 登录钥匙串（不会回显，也不进仓库/日志）。只发送摘要，不发送原始日志、
检查点或几何。模型文本仅供参考，不会改动队列、结果或科学状态。完整数据与限制见
[批次解读](LLM-Analysis.md)。CLI：`batch explain <fetched-dir> --out <dir> [--digest-only]`。

build 27 起，对话框会显示模型用时，并在「思考过程（模型返回的 reasoning）」折叠栏里显示
API 返回的原始 `reasoning_content`（deepseek-flash 会产生；不返回该字段的模型自动隐藏）。
它不是本机程序日志，仅供参考；`analysis.json` / `analysis.md` 也会保留这段文本。 build 29 起点「解读」就立即打开对话框，随后通过本地 bridge 的 progress 行实时追加「思考过程」和正文（DeepSeek SSE），完成后再用完整记录重绘。 build 30 在流式期间显示「取消解读」：终止本地 bridge 进程、作废后续进度、关闭窗口且不保存半截文本（Esc 也可取消）。

离线索引来自 [chemicals 1.5.2](https://pypi.org/project/chemicals/1.5.2/) 的六张标识符表，排除校验位无效、缺失结构或结构标识冲突的记录。它不是完整的 [CAS REGISTRY](https://www.cas.org/cas-data/cas-registry)。名称快捷表覆盖 20 种常见物质，其他条目按 CAS 号检索。多组分、结构不明、立体化学未指定或元素不受支持时，请核实计算对象后再提供结构。

### Windows 中转下载（panel 2.0 build 31）

「下载结果」现在先尝试经 Windows 中转（本机到 Windows 约 7 ms 直连，Windows 到 Mac mini 也是直连）。
operator_ui 用固定的 `ssh -N -L 127.0.0.1:<临时端口>:<Mac mini Tailscale IP>:8443 -J win mac-mini`
建立 loopback 隧道，只在这个下载动作期间把 controller hostname 的 `getaddrinfo` 指向本地端口；
TLS 的 SNI 和证书校验仍用原 hostname。隧道在约 1 秒内就绪（此网络实测 0.74 s）；20 MiB 约 5.35 s
（≈3.9 MB/s），相比 DERP 的约 1 MiB / 2 分钟的卡顿快很多。若 ssh 中转不可用（6 秒内未就绪/失败），
自动回退到原来的直连下载。成功回执带 `via: "windows-relay"`，界面提示「经 Windows 中转」。
可设 `MOLRELAY_DISABLE_WINDOWS_RELAY=1` 禁用中转。controller、worker 和下载校验流程不变。

### AI 研究规划与双栏工作台（panel 2.0 build 58）

build 43 起，应用启动直接进入 Codex 式双栏：顶部是更紧凑的 MolRelay 标题与三主机状态，下面左栏是可搜索的任务/批次记录，右栏默认是流式研究规划对话；点击左侧任务在右栏显示结果讨论（build 44 起；更早构建直接显示详情），不再弹 dialog。侧栏「运行台」可回到旧总览。点「新研究规划」/「新对话」会清除选中任务的高亮。规划先确认 ChemDraw MOL/CDXML/SMILES 结构（本地 `drawing()` 重校验并显示二维/三维），勾选核对后再输入自然语言。LLM 与 `batch-explain-v1` 共用 endpoint/model/API Key 设置，流式显示 reasoning 与正文，返回严格 `plan-v1` JSON；本地用同一 `BatchDraft`/`batch_preview` 校验并生成精确 preview，然后需要再勾选确认并输入 Operator 口令才提交。没有新增 controller 路由。计划记录保存在 `~/Library/Application Support/MolRelay/plans/`。完整参数面、拒绝规则、取消和验证见 [LLM-Planning.md](LLM-Planning.md)。build 43 只统一旧运行台工具栏中「AI 研究规划」按钮的边框、字号、内边距，使它与「一键恢复」「新建研究批次」同一 style；无功能变更。

build 44：点击左栏一条有结果的记录，右栏不再直接显示任务详情，而是该结果的 AI 讨论。单任务走 `jobExplain`（由 summary 构造一步 `batch-explain-v1` 证据摘要），批次步骤走整批 `batchExplain`；初始解读后可在「继续与 AI 讨论」多轮追问，`resultFollowup` 只带已载入的 digest、已有对话和问题，不需要再次输入 Operator 口令也不访问 controller。任务参数、复核、下载/取消/恢复等收在折叠的「任务详情 · 参数 · 下载」中；没有结果的任务显示「暂无可讨论的结果」并保留折叠详情。流式中点击另一条记录会取消当前生成并切到新记录。初始与追问都可停止，追问历史上限 24 条，回答只基于原证据。

build 45：下载成功后会把任务目录记到 `local-results.json`（批次同时存 view 快照）。点击记录先用本地 `resultOpen`：有已存 discussion state 就直接恢复（含追问、reasoning、路径）；否则用本地 summary/view 生成 digest 并解读；都没有才退回 `batchExplain`/`jobExplain` 并弹一次 Operator 口令。后续讨论读本地，不再向 controller 重新下载或每次输口令。聊天记录持久化到 `discussions/<kind>-<id>.json`。`plan-v2` 让每个 variant 独立设置全部参数（可分别换溶剂、基组、方法、任务和资源等），合计步数 ≤100；旧的 `plan-v1` 仍兼容。

build 46：结果讨论右侧显示「运行台记录」折叠块——同样五列的任务/ID、状态、节点、提交、更新，包含排队/运行中的未完成步骤；summary 展示实时状态计数。新增「一键停止批次」按钮，经 Operator 口令走 `batchCancel`：controller 把整批 waiting/queued/running 置 cancelled，清 preview 回执，并只对 win01 活动 step 调 `_windows_cleanup`。无成功结果的批次也能看到 roster 并停止。

build 47：工作台左侧把没有批次的单任务统一收进可折叠的「单批次任务」组（默认收起，搜索/选中时展开），并移除侧栏顶部的灰黑渐变背景。

build 48：AI 研究规划主页面里的「确认结构」大块与「流程」说明/示例去掉，改为点击「新研究规划」弹出「导入结构」dialog（选 ChemDraw 文件 / 粘贴 / SMILES → 核对 → 使用此结构并开始规划）。确认后 header 显示当前结构和「更换结构」按钮。

build 49：plan 顶栏（AI 研究规划标题、选择结构/新对话/模型设置按钮）整块删除；右侧顶部直接是对话。新对话/换结构统一用左侧「新研究规划」。模型设置仍可用页头 global 的按钮。

build 50：工作台顶部通知（如「已取消解读。」）显示 5 秒后 0.5 秒透明度淡出并隐藏，之后新 receipt 会重新计时。修复这条通知长期挂留的问题。

build 51：参考 DeepSeek Harness 的会话工作台重构 AI 规划区：左侧可历史切换的会话列表（localStorage 持久化），主区顶部小标题、本会话 tokens，可选深色主题（顶层「深色/浅色」按钮，localStorage 记忆）。build 52 根据用户指正删除了照截图硬搬的「对话/轨迹/文献库」tabs 和右侧「环境」栏（没有真实轨迹/文献数据，环境栏也只是额外占位），布局回到主区单列；留下的是真实可用的会话列表、会话标题和小标题行、深色主题。

build 53：默认打开进入「新研究规划」欢迎屏（居中标题 + 居中 composer + 导入结构按钮；沿用会话列表）；启动时新建/复用空会话而不是恢复上次会话；不再自动弹出结构 dialog（由欢迎屏按钮或直接发送触发）。

build 54：删除结果讨论最下方的常驻 footer（AI reading eyebrow、模型设置、重新解读、关闭四件套）。保留顶部 X 和流式时的「取消解读」（移到 insightLive 下方）。

build 55：结果讨论的追问输入、发送和免责声明固定在最下方（#insightDock），对话/解读在上方 #insightScroll 内滚动；删除「继续与 AI 讨论」标题；打开时从顶部显示，不因滚动再跳到底部。

build 56：任务详情/步骤表等证据信息移到右侧可展开侧栏（中点右侧竖向「详情」把手，不是顶端按钮；默认收起，内部滚动，自带关闭）；主区域只留解读和对话。

build 57：删除结果讨论右上角的 X 关闭按钮（build54 曾保留它）；其余退出路径不变。侧栏里的下载/恢复/取消/追加电子结构块改为纵向铺满；追加 cube 的说明占全宽，下一行 select+按钮。 同时用户追问气泡右对齐，用户与模型回复都有边框气泡。

build 58：删除左侧「会话」列表及它的 localStorage 会话历史，只保留「新研究规划」按钮和当前对话；旧的 `molrelay.studio.sessions.v1` / `.active.v1` 启动时清除。

build 60–67：删除装饰性英文小标题和重复统计、统一首答与追问卡片、工作台/运行台切换并保留状态、三个操作按钮移到工作台右上；左栏按「今天／昨天／更早」列研究会话，每批一个入口，支持搜索、重命名和「已回传 x/y」；右侧子任务可点选，切换不重置讨论和草稿；已结束记录从 50 提到 200，跨上限的批次补齐早期步骤；`step` 与实时 `optimization_step` 分开。

build 68：恢复（recover）出来的单步批次不再在左栏各占一条：`recovered_from` 能追到源批次步骤的，归入源批次会话（原 failed 行被替换，不重复显示，按有效步骤计数）。左侧分组/搜索、右侧批次子任务、`studioSelectStep` 和批次解读按钮都按这个会话成员集；一键停止按活动子批次顺序调用 `batchCancel` 并累计计数。快照验证：104 条任务从 36 个会话变为 24 个，原批次显示「计算中 · 已回传 42/48」，右侧 48 行；模拟全部成功后显示「已回传 48/48」。

build 69：同样的归组应用到「计算记录」运行台：不再显示 12 个单步批次行，原批次展开为 48 条有效步骤（36 原成功 + 12 恢复），头部的 counts 用有效成员重算为「已回传 48 · 并行上限 4」；标签页计数按 92 条有效任务（全部 92 / 已结束 92）；搜索恢复的 step 仍命中原批次。恢复任务的详情「批次」显示原批次 id（`恢复自` 仍为旧 job id），旧 failed 行不再出现。四个分组 helper 移到 panel.js（studio.js 在 panel.js 之后加载），避免首次 render 的 ReferenceError。

build 70：结果讨论的证据会过期。`/batches/{id}` 的 step 加 `recovered_by`（最新恢复子任务）；`operator_ui._effective_batch_view` 在构建 digest 时把 old failed step 替换为恢复子任务，48 条全部 succeeded（24 normal / 24 review）。`resultRefresh`（Operator 口令）只重读最新 view+result，不调用模型；JS 恢复讨论后/追问前用 snapshot 与 digest 比对 state、scientific status，发现过期先弹结果刷新提示并发 resultRefresh，收到后替换 digest 再继续原追问。`local_results.replace_digest` 与 `save_followup` 保存新 digest。

build 71：build 70 之后实测：模型收到新 digest 后仍复述旧历史里的「10 succeeded / 1 running / 37 queued / open」。现在每次 resultFollowup 都在最后一条用户问题前插入一条 system 提醒（当前 batch.state、counts、scientific_counts，旧冲突描述已过期，必须依据当前 evidence），强制纠正历史惯性。用同一份 state 对 deepseek-flash 验证：模型回答「旧描述已过期，48 succeeded，24 normal / 24 review」。

build 72：按用户反馈「防御性太强、精简一点、问什么答什么」重写 DISCUSSION_SYSTEM_PROMPT：先给结论，限制只说一次，不重复免责声明、不说教；用户要排序时可以直接给标注清楚的「探索性排序（非 conformer_v1 正式结果）」，仅同溶剂的 delta_g_kj_mol 组内排序、不跨溶剂混排。

### 状态说明

- 面板使用已有 SSH 别名 `mac-mini`、`win` 和已验证的主机密钥，以当前用户权限运行固定只读查询。无需在面板中输入口令。
- 快照探测为只读；唯一例外是「一键恢复」在 win01 心跳超过 60 秒时，会通过同一 SSH 别名运行固定的 `Start-ScheduledTask -TaskName 'MolRelay Gaussian Worker'`（不接受任意命令参数）。
- 窗口可见时约每 10 秒请求一次快照；两个 SSH 只读探测并行，每次最多等 25 秒（SSH 连接超时 8 秒）。如果 Mac mini 这次超时，界面显示「延迟」并保留上次成功的任务和队列状态，不再立刻清空成「未连接」；下一次成功读取后恢复正常显示。
- Mac mini 读取默认本地 SQLite 队列，并检查控制端口 8731 的认证响应。面板显示全部未结束任务和最近 200 条已结束任务，并补齐这些批次中更早的步骤。未连接时不会把队列显示成空队列。
- Windows 在线表示可通过 SSH 运行查询。节点心跳来自控制端最近一次记录的 win01 通信。超过 60 秒时标为过期，任务归属不变。
- 已领取表示队列已分配，包含尚未确认进程、心跳过期和待回传的任务。只有 Windows 的任务、领取记录和 Gaussian 进程匹配时才标为计算中。进度来自 Windows Worker 的实际记录。短任务可能在两次刷新之间完成。
- 已回传表示交付完成。科学检查、最后一次 SCF 能量与最近有频率输出的步骤的虚频数需结合原始日志解读。

该面板针对当前部署。Mac 两端使用默认 MolRelay 虚拟环境，Windows 使用
`D:\MolRelay\.venv` 和默认的 `%LOCALAPPDATA%\MolRelay\worker`。运行中的 Windows 版提供
`started.json`、`progress.jsonl` 和 `execution.json`。旧版 v0.2 的手动流程不能提供同等进程信息。

## 从 MacBook 发起任务

当前 Mac 已准备本地环境。新 Mac 先执行 `./scripts/setup.sh control`。在项目根目录运行，每个命令提示时输入 Operator 口令。

```sh
MINI='https://YOUR-MINI.YOUR-TAILNET.ts.net:8443'
./scripts/molrelay nodes --url "$MINI"
./scripts/molrelay plan '帮我算一下阿司匹林的最佳构象'
./scripts/molrelay run '帮我算一下阿司匹林的最佳构象' --url "$MINI"
```

nodes 显示节点名、上次联系时间和运行中的任务。seen_within_60s 只代表近期有通信。run 一次性提交、等待、核验并下载文件。只想提交就离开时，将 run 改为 submit。关闭提交端不会自动取消已入队任务。中断后先 list 获取 ID，再选择相应操作。

```sh
./scripts/molrelay list --url "$MINI"
./scripts/molrelay status JOB_ID --url "$MINI"
./scripts/molrelay fetch JOB_ID --url "$MINI" --out results/recovered
```

- 提交时若响应丢失，使用原始请求和原始 `--id JOB_ID` 再提交。更换 ID 会生成新任务。
- 网络中断后，已开始的子进程会继续，完成的数据先保存到本地。恢复连接后优先补传。控制端不自动重派，心跳超过 60 秒显示 stale。
- 确实要放弃时运行 `./scripts/molrelay cancel JOB_ID --url "$MINI"`。控制端立刻拒收旧结果。联网 Worker 在下一次心跳发现取消后停止计算。离线时无法保证立刻停止。
- 若 Worker 被强制关闭且未留下完整结果，重启后会报告 interrupted。先核实旧进程及工作目录，再决定是否重新提交。不会自动续算 Gaussian。
- 401 通常表示使用了错误角色或口令。409 表示状态冲突。422 表示请求、任务归属数据或校验值无效。原始结果只应从可信 Worker 接收。
- 目前是前台程序。保持电脑唤醒，锁屏与注销分开验证。未安装开机服务，没有自动清理，定期检查磁盘空间。队列和输出包含研究数据，存放在本人可控的加密磁盘；在 iCloud 源码目录运行时默认 results 也会同步。敏感结果请用 `--out` 指定非同步目录。

### 计算完成通知（Bark，可选）

Mac mini 可运行只读的 `molrelay notify watch`：独立任务进入终态或批次整体收尾时，经 Bark 向手机发一条通知。首次运行记录当前终态为基线，不补发历史通知；通知只含短 ID、状态和计数，不改 controller/worker 接口。Key 存登录钥匙串，LaunchAgent、状态与日志说明见 [Bark 完成通知](Notifications.md)。

## 接入本地 Agent

本机已安装可选依赖。其他 Mac 运行 `./scripts/setup.sh agent`。支持 stdio 的 MCP 客户端可以将项目里 `scripts/agent` 的绝对路径设为启动命令，无需参数。脚本会自动切到仓库目录。Windows 在仓库目录执行 `.venv\Scripts\python.exe -m pip install -r requirements-agent.txt`，再用该 Python 启动 `-m molrelay.agent`，工作目录设为仓库根目录。

只开放 plan_conformers 和 screen_conformers。前者解析已知分子的请求，后者按给定 SMILES 在本地计算，将摘要交给宿主模型，文件存入 results/agent。宿主模型可看到工具输入与摘要，敏感项目需核对宿主的数据策略。此入口不持有远程口令，未自动注册到任何客户端。跨设备任务走上述 CLI。

## Gaussian 16W 验收

1. 在有合法授权的 Windows 用户会话中双击 `scripts\water.cmd`，生成一个新的水分子输入目录。此操作只写文件。
2. 用本机 Gaussian 打开 water.gjf，核实 B3LYP/6-31G(d)、Opt Freq、2 个线程和 1 GB 内存。将输出和检查点保存在同一目录，文件名为 water.log 与 water.chk。执行脚本提示的 check 命令。
3. check 要求中性单重态 H₂O、匹配任务标识和方法、几何优化完成、最终正常终止、三个正频率、SCF 与热自由能以及非空检查点。非空不能保证检查点可重启。inspect 只检查水分子日志，不验证检查点或本次任务标识。
4. 在安装版本文档或软件管理员确认命令行接口后，才能尝试下面的实验启动。files 表示两个位置参数，stdio 表示标准输入输出重定向。两者都未在你的设备上核实。仅选择与本机接口相符的一项，若两个都不适用就保留手动流程。

```bat
.venv\Scripts\python.exe -m molrelay.gaussian launch "%LOCALAPPDATA%\MolRelay\probe-01" --exe "C:\G16W\g16.exe" --mode files --delay 30
```

请换成已核实的绝对路径。每次使用全新目录，先在解锁状态运行，再利用延迟在启动前按 Win+L。15 分钟超时只保证处理直接子进程，出现弹窗或超时后需核查残留进程。先比对同机手动运行的能量和频率，再决定是否开放远程 Gaussian 执行。不要将 RHF 示例的数值当作该 DFT 作业的验收值。
