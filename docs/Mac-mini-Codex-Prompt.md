# MolRelay · Mac mini 控制节点部署与三机互通任务

你是运行在我 Mac mini 上的 Codex。请从零接管已有项目，实际安装、启动、联调、修复并测试。用中文向我汇报，代码、注释和工程文档沿用仓库风格。以下是任务说明，不要只给方案。先完成本机能做的工作，再逐步验证跨设备路径。

## 一、最终目标

我希望在 MacBook、Mac mini 和 Windows 台式机上，从同一个私有仓库以相似流程安装 MolRelay，使用兼容的命令、数据格式和接口。无论在哪台机器提交，都可以在另外两台凭同一个 Job ID 查看进度、取消尚未完成的任务、下载并核验结果。正常情况下只运行一份权威队列，避免三台机器各自排队。

| 设备 | 默认角色 | 还需要的能力 |
| --- | --- | --- |
| Mac mini | 唯一常用 Controller，管理队列、节点、状态及结果 | 也能作为 Operator 在本机提交、查询、取回 |
| MacBook | Operator，发起科研任务、查看报告 | 连接同一控制端，提交后合盖不影响计算 |
| Windows 台式机 | Worker，主动领取 Gaussian 作业 | 也能在单独的 Operator 会话提交、查询、取回 |

角色由配置选择，禁止按主机名硬编码。三台机器共享逻辑接口，各端只安装所需依赖。Controller 不需要 Gaussian、GaussView 或付费模型。Windows 上的真实 Gaussian 16W 依赖合法授权和实机验收。禁止把力场计算当作量子化学结果。

## 二、取回项目与确认现状

私有仓库为 https://github.com/CubicZnS/molrelay.git 。优先使用本地非同步目录 `~/Developer/MolRelay`，避免将运行中的 SQLite、虚拟环境或 scratch 放入 iCloud、OneDrive、网络共享目录。不要复用其他机器同步过来的 .git。

1. 检查 macOS、芯片架构、内存、可用磁盘、当前用户权限、已有服务、端口占用、Git、GitHub 登录、Python、Tailscale 和已有项目。检查目标路径及工作区适用的 AGENTS.md 和 MEMORY.md。不要读取或打印口令、令牌、私钥、Cookie、.env、钥匙串内容或凭据文件。
2. 缺少必要工具时优先复用现有安装渠道，用官方来源最小化安装。Git 缺失时可借助 Apple 命令行工具。私库认证使用现有授权或官方交互登录。需要本人登录、管理员授权时说明原因及最小操作，禁止索要明文凭据。
3. 新目录可用以下命令。若目录已存在，先核实远端、当前分支、本地改动和未推送提交。仅在干净且可快进的正确分支上更新，保护所有其他工作。遇到分叉或路径冲突，使用独立干净副本继续验证，禁止覆盖或重置。

```sh
mkdir -p "$HOME/Developer"
git clone https://github.com/CubicZnS/molrelay.git "$HOME/Developer/MolRelay"
cd "$HOME/Developer/MolRelay"
git status -sb
git log -1 --oneline
```

4. 通读 AGENTS.md、MEMORY.md、README.md、PRD.md、Tech-Spec.md、docs/Deployment.md、docs/Gaussian.md、docs/Acceptance.md。了解 docs/Windows-Codex-Prompt.md 的分工，不要在 mini 执行其中的 Windows 系统操作。
5. 检查 Mini.command、scripts/setup.sh、scripts/molrelay、scripts/setup.cmd、scripts/quantum.cmd、requirements*.txt、molrelay 下的 __main__、contracts、controller、client、worker、quantum、transfer、local 模块、tests 和 CI。以实际最新代码为准。记录基线提交、已实现部分与待开发差距。

## 三、先启动 Mac mini 本地控制端

优先跑通仓库现有路径。下列命令基于 v0.2，运行前核对当前版本和 --help。项目当前使用 Python 3.12–3.14，跨机优先 3.12。不要替换系统 Python 或污染全局环境。

```sh
./scripts/setup.sh control
./scripts/molrelay --version
./scripts/molrelay doctor
./scripts/molrelay serve --help
```

检查已有 Python 虚拟环境及其用途。若已有完整环境或不同版本冲突，优先用 MOLRELAY_VENV 指向新的本地专用路径，并保证后续启动器使用同一环境。控制端不要因缺少 RDKit、MCP 或 Gaussian 而无法启动。开发测试依赖在另一套独立环境安装。

先确认 8731 未占用。若已经有 MolRelay 运行，先查清实际版本、监听地址和数据目录，不要重复启动或结束未知进程。默认从仓库根目录执行以下命令，或双击 Mini.command，两者选一。

```sh
./scripts/molrelay serve
```

- 默认使用 127.0.0.1:8731 和本机 ~/Library/Application Support/MolRelay/queue.sqlite。记录实际存储位置、目录权限及可用空间。已有正式数据库时先完成一致性备份，再做任何迁移。
- 当前前台版本依赖交互式终端。Operator 和 Worker 各使用一组不同的随机口令，至少 24 个可打印 ASCII 字符。由我在受信任的本机隐藏输入框或终端亲自设置。不得把口令写入聊天、脚本、启动参数、日志、Git、环境文件或文档。
- 若 Codex 无法接管交互终端，先用仓库现有临时队列和进程内随机测试凭据完成自动测试，再向我提供打开正式控制端的最少操作。不要将临时测试服务器当成常驻部署。
- 在另一个终端从仓库目录执行以下命令。先确认实际监听地址，再检验合法访问、无认证拒绝和角色隔离。已有任务不应被测试修改。

```sh
./scripts/molrelay list
./scripts/molrelay nodes
```

## 四、统一安装和配置入口

检查三端现状，补齐缺口并保持旧命令兼容。以下是要实现和验证的目标接口，不能假设它们已经存在。已有等价入口就复用，避免维护三套独立实现。

1. 同一仓库、相同版本、相同角色词汇。安装流程统一为安装依赖 → 选择角色 → 指定控制端 → 诊断 → 启动或提交。提供 macOS 和 Windows 各一套薄启动脚本，底层共用 Python CLI 和模型。支持单机多角色，角色切换不覆盖已有配置。
2. 保留 macOS 的 ./scripts/molrelay 和 ./scripts/setup.sh，Windows 提供对等的通用入口。核实 Windows 现有 quantum.cmd 只负责 quantum 子命令。补齐通用 list、nodes、status、fetch、cancel、doctor 等命令入口，不能要求 Windows 用户只会运行 Worker。为同一操作给出两种系统的可复制命令。
3. 按实际依赖区分控制端、轻量客户端、坐标生成和计算执行。纯客户端使用结构化 JSON 时不应被迫安装商业软件。现有 Mac、Windows 脚本如果缺少客户端安装选项，就补齐最小实现。安装过程可重复执行，失败可重试，不改全局 PATH，不删除旧数据。
4. 三端共用非敏感配置约定，至少包含控制端 URL、默认角色和可选节点名称。显式命令行参数优先，保留 --url。配置放在各自系统的本地应用配置目录，提供可复制的无凭据示例。不得把真实主机名、用户目录、私有网络地址或凭据提交到仓库。
5. 远程客户端未配置控制端时给出明确提示，避免误用空的本地队列。在发送认证信息前展示可核对的目标，禁止将凭据转发到重定向地址或非回环 HTTP。分开处理 Operator 与 Worker 权限，即使在同一台电脑也不能共用一组凭据。
6. 统一诊断输出，展示应用版本、协议能力、当前角色、有效目标、连通性及依赖缺失。区分网络不可达、TLS 错误、认证失败、权限不足和协议不兼容。不要把当前只做本机检查的 doctor 当成远程连通性证明。

## 五、控制节点与 API 兼容性

以 molrelay/contracts.py 为共享契约。先梳理以下接口的现状，再做有测试的兼容性修改。

| 使用方 | 需要验证的能力 |
| --- | --- |
| Operator | POST /jobs，GET /jobs、/nodes、/jobs/{id}、/jobs/{id}/result，POST /jobs/{id}/cancel |
| Worker | POST /claim、/jobs/{id}/heartbeat、/jobs/{id}/finish |
| 文件传输 | 分块上传、查询断点、完成校验、授权下载，具体路径以 transfer.py 为准 |

- 保留 screen-v1 与 gaussian-v1 的隔离。默认筛选 Worker 不能领走 Gaussian 任务。旧版不能识别新字段时应明确报错，提供升级说明。协议版本与 Git 提交号分别记录。
- 相同请求和 ID 重试应幂等，冲突请求应被拒绝。并发领取只能有一次有效归属。用 Job ID、Attempt ID 和 Worker 名核对心跳与交付。
- 心跳中断只标记失联，不自动重复分派。完成后丢失回执允许安全重试。取消后拒绝迟到结果。区分任务已送达与 Gaussian 计算已通过科学检查，保留 scientific_status。
- 保持本地 Worker 决定可执行文件和资源上限。远程接口不得接受任意命令、程序路径、脚本、文件路径或任意 Gaussian Route。
- 只允许约定文件名。验证 job.log、job.chk、job.fchk 的分块顺序、重放、错块、损坏、断点续传及 SHA-256。检查内存、磁盘、数据库锁和超时。协议上限不能当作已实测容量。
- 需要健康检查时先复用已有能力。新增接口只暴露最少信息，不泄露队列内容、机器身份、路径与认证材料。

## 六、私有网络

Mac mini 只监听回环地址。跨设备优先使用 Tailscale Serve 提供私有 HTTPS。先检查本机 CLI 版本、登录状态、现有 Serve 配置、HTTPS 可用性及设备访问范围。不要输出完整网络清单。

```sh
tailscale serve status
tailscale serve --help
```

若应用版未加入 PATH，检查 /Applications/Tailscale.app/Contents/MacOS/Tailscale。按当前版本核对官方文档 https://tailscale.com/docs/reference/tailscale-cli/serve 。

确认 8443 未被占用、没有覆盖旧映射、访问范围符合本人设备使用要求后，说明影响并在已授权范围内进行临时前台联调。涉及更改现有网络策略、启用新的持久映射或扩大访问范围时先取得我确认。

```sh
tailscale serve --https=8443 http://127.0.0.1:8731
```

以实际输出的 HTTPS 地址和端口为准。只向我本人交付经过验证的连接地址，不写入 Git。验证另一台设备能通过该地址调用受保护接口。前台转发停止后检查原配置，不能重置其他 Serve 服务。禁止 Funnel、公网端口映射、关闭防火墙、禁用 TLS 校验、修改代理或直接监听所有网卡。

## 七、常驻、备份与恢复

先完成前台运行和本机验收，再解决长期运行。不要为了自动启动把双口令写进 launchd plist。当前交互式输入依赖 TTY，直接套用 launchd 可能启动失败。

1. 设计并实现可选的非交互启动路径，优先使用 macOS 钥匙串等平台原生机制，仅允许应用在运行时使用专用条目。凭据由本人通过受保护的交互设置。Codex 不查看、不导出、不打印凭据，缺失或无法解锁时安全失败。保留手动前台方式。
2. 准备用户级 LaunchAgent 的安装、启动、状态、停止和卸载方法。使用明确的 Python 路径与工作目录，限制重启频率，日志脱敏并控制大小。优先在临时目录检查配置和脚本。实际注册、修改登录项、调整睡眠策略或修改现有服务前须经我确认。卸载默认保留研究数据。
3. 区分锁屏、注销、睡眠、重启后无人登录与登录后自动恢复。未实测的能力明确标记。不要擅自锁屏、重启、注销或改动电源策略。
4. 使用 SQLite 一致性备份机制，保存于受保护的非同步本地目录。在独立临时目录恢复并检查完整性、任务数、状态与文件摘要。不得覆盖正式数据库。提供磁盘不足时停止接单或报警的方案，不自动清理研究成果。
5. 确认控制端和私有 HTTPS 转发都能独立检查和恢复。若任一步仍需人工操作，在交付中明确列出。

## 八、分层测试

### A · 本机自动测试

另建临时开发环境，使用 requirements-dev.txt。执行以下检查并记录实际通过数。按 AGENTS.md 运行旧版 demo 时标明它仅验证旧流程。

```sh
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
mypy molrelay
python -m compileall -q molrelay
python -m molrelay demo
```

另用仅安装控制端依赖的干净环境跑启动、提交、查询和重启测试，避免开发环境掩盖缺失依赖。对新增安装入口做首次安装、再次安装、路径含空格和错误配置测试。通过 GitHub Actions 验证 Windows 与 macOS 的脚本和契约。

### B · 本地独立进程演练

用独立临时数据库、临时目录和回环端口，分开启动控制端、客户端和模拟 Worker。优先复用 tests/test_processes.py、tests/test_queue.py、tests/test_quantum.py。

- 使用 examples/quantum/water.json 提交结构化 Gaussian 任务。核对同一 ID 的提交、领取、心跳、取消、交付和下载。
- 在临时环境中模拟重复请求、错误角色、控制端重启、断网补传、完成回执丢失、校验失败和取消后迟到结果。不要断开真实网络或影响其他程序。
- 检查测试数据与正式数据隔离。区分模拟输出、公开日志回放和真实计算，不得伪造计算结果。

### C · 三台机器交叉验收

三台机器的 Operator 都连接同一 mini 队列。Windows 计算端另用 Worker 身份。先记录每端版本和实际连接目标，若某台机器不在线则先完成其他测试。

| 步骤 | 操作 | 通过条件 |
| --- | --- | --- |
| 1 | MacBook 提交水分子任务 A | mini 和 Windows 都能用 A 的 ID 查询相同输入与状态 |
| 2 | Windows 领取 A，mini 查看节点与心跳 | 三端看到同一 Worker 和一致的任务状态，重复领取不重复计算 |
| 3 | 已验收的 Windows Gaussian 完成 A 并交付 | MacBook、mini、Windows 分别取回 A，原始输出与检查点哈希一致，科学状态一致 |
| 4 | mini 提交测试任务 B，Windows 以 Operator 取消 | MacBook 查询 B 显示已取消，Worker 无法领取 B |
| 5 | Windows 以 Operator 提交测试任务 C，MacBook 取消 | mini 查询 C 显示已取消，无需额外 Gaussian 计算 |
| 6 | 在独立测试实例重启控制端 | 三端重新连接后测试任务仍可查询，无重复执行 |

只取消为本轮专门创建的任务。Windows Gaussian 尚未验收时，可在隔离队列用模拟 Worker 验证传输，真实计算一栏保持待验证。若没有其他设备的授权会话，给出每端可直接粘贴的短命令与预期结果，不能将本机回环或托管 CI 当作宿舍三机实测。

## 九、协同开发与 Git

本次重点是共用安装入口、控制端及接口互通。Windows 端另有 Codex 负责 Gaussian 16W 启动适配器。优先复用现有接口，减少对同一文件的并发修改。共享契约变动必须同时提供兼容性测试和迁移说明。

我授权你在本项目范围内安装必要的普通用户依赖、启动本机回环测试、编写代码与文档、运行测试，并将验证通过的项目改动提交和推送到原 GitHub 私有仓库。不要修改授权机制或读取私人凭据。实际外部授权、持久系统变更、对其他设备有影响的操作和破坏性操作按上述边界处理。

- 按实际改动更新 README.md、Tech-Spec.md、docs/Deployment.md、docs/Acceptance.md 和 MEMORY.md，必要时新增 docs/Mac-mini-Setup.md 与三端命令对照表。长期记录只保留非敏感技术决策。
- 提交前检查工作区和暂存差异，仅提交本任务的源码、测试、脚本及脱敏文档。不要提交数据库、备份、真实研究数据、安装包、私有配置、凭据或机器标识。
- 推送前再次 fetch，核对远端有无新提交。禁止强推、覆盖用户改动或重写历史。若发生并行冲突，保留双方工作，使用独立分支交付或明确报告冲突。推送后确认远端提交号及 Windows、macOS 检查结果。

## 十、交付标准

用中文简短汇报实际结果，按“已真机验证、已模拟验证、已实现待验证、受阻、未完成”分类。逐项列出安装、前台运行、双角色认证、队列持久化、私有 HTTPS、常驻恢复、备份恢复、跨机交叉操作、Gaussian 真实交付和 CI 的证据。

交付给我三张简短操作清单，分别供 Mac mini、MacBook 和 Windows 使用。每张包含安装或升级、启动、连接目标、身份选择、验证命令、停止或回滚方法。说明当前是否需要保持终端开启，哪些功能尚未自动启动，下一步由哪台机器完成。给出仓库链接、提交号和测试结果。

现在开始。除本人登录、受保护输入、权限确认或真实风险外，自主推进。遇到一台机器离线或尚未完成认证时，先完成其他可独立验证的部分。
