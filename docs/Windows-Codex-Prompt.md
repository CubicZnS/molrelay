# MolRelay 项目接管与 Gaussian 16W 实机开发任务

## 一、项目背景

我是南开大学化学专业的学生，正在开发一个个人使用的端到端计算化学 AI Agent，项目名称为 MolRelay。

项目的最终目标是实现以下使用体验：

我在 MacBook、手机或者其他设备上，通过自然语言提出计算化学需求，例如：

“帮我使用 B3LYP/6-31G(d) 方法，在水溶液环境下优化乙醇分子的结构，进行频率计算，并分析其偶极矩。”

随后系统自动完成：

1. 理解自然语言需求。
2. 制定量子化学计算方案。
3. 建立分子三维结构。
4. 生成 Gaussian 输入文件。
5. 将计算任务发送至 Windows 台式机。
6. 自动调用 Gaussian 进行真实计算。
7. 监控计算进度并处理异常。
8. 解析计算结果。
9. 将原始计算文件、三维结构及分析报告返回给我。

整个系统的硬件架构如下：

- MacBook：用户交互、开发和结果查看。
- Mac mini：24 小时开机，作为控制节点、任务调度中心和未来的 AI Agent 运行节点。
- Windows 台式机：24 小时开机，作为实际计算节点，安装 Gaussian 16W、GaussView 等计算化学软件。
- 设备之间计划通过 Tailscale 私有网络通信。

你当前所在的电脑就是 Windows 计算节点。

## 二、已有项目

项目已经在另一台 Mac 上进行了两轮开发，目前版本为 MolRelay v0.2。

GitHub 私有仓库：

https://github.com/CubicZnS/molrelay

此前已知的最新提交为：

45f725c

请以 GitHub 上实际最新版本为准，不要回退到旧提交。

现有项目已经实现：

- Python 跨平台计算框架。
- FastAPI 任务控制端。
- SQLite 持久化任务队列。
- Windows Worker 基础框架。
- Gaussian 输入文件生成器。
- Gaussian 输出日志解析器。
- Gaussian 计算异常诊断。
- Gaussian 水分子测试程序。
- Gaussian 本地进程启动适配器原型。
- 计算任务领取、状态监控和取消。
- log、chk、fchk 文件分块上传和完整性校验。
- 本地 MCP 工具。
- Windows 和 macOS 自动化测试。

此前开发过程中，已经使用74份公开的真实 Gaussian 09 和 Gaussian 16 输出文件验证了解析功能，并进行了 cclib 交叉验证。

但是，此前的开发环境是 Mac，没有安装 Gaussian 16W。

因此，Gaussian 真实可执行程序的调用、后台运行、锁屏运行以及 Windows 实际环境兼容性仍未经过验证。

这正是你本次需要解决的核心问题。

## 三、本次任务的核心目标

请从零开始接管这个已有项目，完成 Windows 计算节点的环境搭建、Gaussian 16W 真实调用、程序开发、测试和修复。

最终目标是实现：

在不需要我手动打开 GaussView、不需要我手动点击 Submit、不需要持续操作鼠标键盘的情况下，通过程序自动启动 Gaussian 16W，完成一次真实的量子化学计算，获取完整计算结果并自动解析。

请注意：

我最终需要的是 Gaussian 量子化学计算。

不要使用 MMFF、UFF 等分子力学计算替代 Gaussian 的能量计算。

RDKit 可以用于分子识别和初始三维坐标生成。

不要使用模拟输出冒充真实 Gaussian 计算结果。

不要因为已有项目中的某些实现不完善就停止工作。你需要根据本机真实情况自主修改、调试和完善程序。

## 四、第一阶段：环境检查与项目下载

请首先检查本机环境。

包括：

1. Windows 版本及系统架构。
2. CPU 型号、物理核心数和逻辑线程数。
3. 内存容量及当前可用内存。
4. 本地磁盘及可用空间。
5. Python 安装情况。
6. Git 安装情况。
7. GitHub CLI 安装及登录状态。
8. Gaussian 16W 安装情况。
9. GaussView 安装情况。
10. Tailscale 安装情况。
11. 当前是否已有 MolRelay 项目目录。
12. 当前是否有正在运行的 Gaussian 计算任务。

不要读取、输出或复制任何密码、token、API Key、私钥、Gaussian 序列号及授权凭据。

如果缺少 Git、Python、GitHub CLI 等必要开发工具，可以在现有权限允许的范围内，优先使用官方渠道或 winget 安装。

Python 优先使用 3.12 64 位版本。

不要破坏本机已有 Python 环境，不要随意升级或卸载已有软件。

如果需要我完成 GitHub 登录、管理员授权或其他必须由本人完成的身份验证，请明确告诉我具体需要做什么。

如果本机尚未下载项目，请优先将项目克隆到：

`D:\MolRelay`

如果没有 D 盘，则使用：

`C:\MolRelay`

选择本地非同步目录，避免 OneDrive、网络磁盘以及过于复杂的路径。

如果项目已经存在，先检查 Git 状态和未提交修改，保留现有工作。

下载完成后，必须首先阅读：

- AGENTS.md
- MEMORY.md
- README.md
- PRD.md
- Tech-Spec.md
- docs/Gaussian.md
- docs/Deployment.md
- docs/Acceptance.md
- docs/Research.md
- validation/README.md

然后详细检查以下代码：

- molrelay/gaussian.py
- molrelay/quantum.py
- molrelay/deck.py
- molrelay/glog.py
- molrelay/worker.py
- molrelay/controller.py
- molrelay/contracts.py
- molrelay/transfer.py
- scripts/setup.cmd
- scripts/water.cmd
- scripts/quantum.cmd

理解现有项目设计后再开始修改。

这是已有项目，请直接进入接管与实机开发流程，不需要重新进行产品需求访谈。

## 五、第二阶段：搭建项目运行环境

优先使用现有项目脚本完成安装：

`scripts\setup.cmd`

建立项目独立的 Python 虚拟环境。

安装运行、开发和测试所需要的依赖。

执行已有自动化测试、静态检查和运行环境检查。

包括但不限于：

- python -m unittest discover -s tests -v
- ruff check .
- ruff format --check .
- mypy molrelay
- python -m compileall -q molrelay
- python -m molrelay doctor
- python -m molrelay quantum doctor

实际执行时使用项目虚拟环境对应的 Python 和工具。

记录当前环境的测试基线。

如果发现 Windows 特有的路径、编码、依赖、权限或者兼容性问题，请先定位原因，再进行修复。

## 六、第三阶段：研究 Gaussian 16W 的真实调用方式

这是本次任务最重要的阶段。

请检测本机 Gaussian 16W 的实际安装路径、版本、可执行程序和运行环境。

重点关注：

- g16.exe
- Gaussian Windows 主程序。
- Gaussian 的命令行调用接口。
- Gaussian 批处理机制。
- Batch Control File（BCF）。
- Gaussian Scratch 工作目录。
- 环境变量配置。
- 输入输出文件命名规则。
- 检查点文件生成位置。
- Gaussian 子进程管理机制。
- Gaussian 与 GaussView 的调用关系。

请优先查阅：

1. 本机已安装的 Gaussian 帮助文档。
2. Gaussian 官方文档。
3. Gaussian 16W 用户手册。
4. 已有开源计算化学软件的 Gaussian Windows 集成实现。
5. 可信的第三方软件集成文档。
6. 相关 GitHub 开源项目及真实使用案例。

请主动联网调研，并保留关键技术资料链接。

不要假设 Windows 版本 Gaussian 与 Linux 版本具有完全相同的命令行调用方式。

现有项目预留了两种实验性接口：

files 模式：

`g16.exe water.gjf water.log`

stdio 模式：

`g16.exe < water.gjf > water.log`

这两种方式尚未在本机验证。

请根据本机实际安装版本及可靠技术资料，判断应该采用哪一种调用方式，或者需要另外开发新的专用适配器。

调用方式优先级：

1. Gaussian 官方支持的原生命令行接口。
2. Gaussian 官方支持的批处理接口。
3. Windows 原生进程控制。
4. Windows UI Automation 控件自动化。
5. 最后才考虑图像识别和鼠标点击。

尽可能避免依赖屏幕坐标、窗口位置及桌面持续解锁。

禁止修改 Gaussian 授权机制、破解软件、绕过许可证限制或者修改 Gaussian 原始可执行文件。

## 七、第四阶段：完成第一次真实 Gaussian 计算

请首先使用标准水分子计算作为最小测试案例。

计算参数：

- Molecule: H2O
- Charge: 0
- Multiplicity: 1
- Method: B3LYP
- Basis set: 6-31G(d)
- Calculation: Opt + Freq
- Environment: Gas phase
- CPU threads: 2
- Memory: 1GB
- Integration grid: UltraFine

优先使用项目已有的水分子测试输入：

```text
%chk=water.chk
%nprocshared=2
%mem=1GB
#p B3LYP/6-31G(d) Opt Freq Int=UltraFine

MolRelay H2O qualification

0 1
O  0.000000  0.000000  0.000000
H  0.758602  0.000000  0.504284
H -0.758602  0.000000  0.504284

```

请确保 Gaussian 输入文件末尾包含必要的空行。

为每次测试建立独立目录，例如：

`D:\MolRelayTests\`

其中包含：

`manual\`
`auto01\`
`auto02\`
`locked01\`
`recovery01\`

不要覆盖历史计算数据。

首先建立一次可靠的手动对照计算。如果必须由我在 GaussView 中操作，请指导我完成最少的必要操作。

随后使用程序自动执行同一个计算。

重点验证：

1. Python 是否成功启动真实 Gaussian 进程。
2. Gaussian 是否成功读取输入文件。
3. Gaussian 是否开始执行计算。
4. 是否必须人工点击确认。
5. 是否存在阻塞性弹窗。
6. 日志文件是否正常生成和持续更新。
7. 检查点文件是否正确生成。
8. 计算结束后进程是否正常退出。
9. 程序是否能够判断计算结束。
10. 是否能够自动解析计算结果。

允许执行必要的小规模、本地、非破坏性 Gaussian 测试计算。

初始测试保持低资源占用，避免影响电脑正常使用。

## 八、第五阶段：验证计算结果的科学正确性

不能只根据程序退出码判断计算成功。

必须检查：

- Gaussian Normal termination。
- 是否存在 Error termination。
- SCF 是否收敛。
- 几何优化是否完成。
- 优化梯度与位移收敛情况。
- 是否获得最终分子坐标。
- 是否存在三个合理的正振动频率。
- 是否不存在虚频。
- 是否获得 SCF 能量。
- 是否获得零点能校正。
- 是否获得热力学焓和吉布斯自由能。
- 是否获得偶极矩。
- 是否生成有效的检查点文件。

对手动计算与自动计算的结果进行比较。

在方法、基组、计算参数和初始坐标完全一致的情况下，可以先将以下标准作为项目验收参考：

- SCF 能量差小于 10^-6 Hartree。
- 对应振动频率差小于 1 cm^-1。
- 分子结构一致。
- 虚频数量一致。

如果存在差异，请调查原因，不能为了通过测试而修改真实计算数据。

如果本机支持 Gaussian formchk 等相关程序，请进一步验证：

- chk 文件是否能够成功转换为 fchk 文件。
- 检查点文件是否能够被 Gaussian 正常读取。
- 是否可以利用检查点进行后续计算。

## 九、第六阶段：完善 Windows Gaussian 执行器

在第一次真实自动计算成功后，请继续完善 Windows Worker。

重点实现或检查以下功能。

### 1. 计算环境发现

- 自动检测 Gaussian 安装位置。
- 支持用户指定 Gaussian 安装路径。
- 检测可执行程序是否存在。
- 检测 CPU、内存和磁盘资源。
- 检测 Scratch 工作目录。
- 检测运行权限。

### 2. 任务执行管理

- 每个计算任务独立工作目录。
- 自动生成 gjf 输入文件。
- 自动设置 Scratch 目录。
- 自动启动 Gaussian。
- 记录进程 PID 和启动时间。
- 监控实际计算子进程。
- 监控 CPU 和内存占用。
- 记录运行时间。
- 超时处理。
- 任务取消。
- 防止重复启动。
- 防止误杀其他 Gaussian 计算任务。

### 3. 实时日志监控

尽可能实现增量日志读取和结构化进度提取。

包括：

- 当前计算阶段。
- SCF 迭代次数。
- 当前 SCF 能量。
- 几何优化步数。
- Maximum Force。
- RMS Force。
- Maximum Displacement。
- RMS Displacement。
- 当前收敛状态。
- 频率计算阶段。
- CPU 时间。
- 已运行时间。
- 错误类型。

不要在无法确定总计算量时虚构百分比进度。

### 4. 结果管理

每个计算任务尽可能保存以下文件：

- request.json
- job.gjf
- job.log
- job.chk
- job.fchk
- optimized.xyz
- execution.json
- analysis.json
- report.md
- 相关能量曲线和红外光谱

所有结果必须能够追溯到原始输入和实际计算过程。

### 5. 异常处理

重点验证或者完善：

- SCF 不收敛。
- 几何优化不收敛。
- 输入文件错误。
- Gaussian 路径错误。
- Scratch 目录不可用。
- 磁盘空间不足。
- 检查点文件缺失。
- 进程异常退出。
- 日志文件截断。
- 任务取消。
- Worker 意外停止。
- 结果上传中断。

对于可能造成系统异常的边界情况，优先使用模拟测试。

不要通过实际填满磁盘、耗尽系统内存、强制断电等方式测试。

如果需要改变计算方法、基组、电荷、自旋或研究目标才能继续计算，必须保留原始任务并记录修改建议，不得擅自改变科学问题。

## 十、第七阶段：进行更多真实计算测试

水分子测试通过后，在资源允许且不影响其他工作的情况下，可以继续进行小规模真实 Gaussian 测试。

建议测试体系：

1. 水分子 H2O
   - Opt + Freq

2. 甲烷 CH4
   - Opt + Freq

3. 乙醇 C2H5OH
   - Opt + Freq
   - 偶极矩
   - 分子轨道分析

4. 乙醇水溶液
   - SMD Water
   - Opt + Freq

5. 多步计算
   - 几何优化
   - 频率分析
   - 基于检查点进行单点能计算

所有案例必须采用合理的资源限制和超时机制。

不要未经确认启动大型分子、长时间高负载计算或大量并行计算。

每个案例都要区分真实 Gaussian 计算、已有日志回放和模拟测试。

## 十一、第八阶段：锁屏和无人值守测试

普通自动计算成功后，请协助我完成锁屏测试。

项目已有 --delay 参数，可以设置延迟启动。

测试流程：

1. 创建一个全新的水分子计算任务。
2. 设置延迟60秒启动。
3. 通知我按下 Win + L 锁定电脑。
4. 在电脑锁屏状态下启动新的 Gaussian 作业。
5. 等待计算结束。
6. 解锁后检查计算日志和结果。
7. 验证任务是否完全不需要人工操作。

不要未经我确认主动锁定电脑、注销用户、关闭系统或者重启电脑。

如果锁屏状态下可以正常工作，请进一步设计和开发：

- Windows 用户登录后自动启动 Worker。
- Worker 后台常驻。
- 任务状态持久化。
- 进程意外退出后的恢复。
- 登录会话断开后的运行能力。

优先考虑 Windows 用户会话和任务计划程序。

是否适合注册为 Windows Service，需要根据 Gaussian 对交互式桌面的依赖程度判断。

涉及实际注册系统服务、修改系统启动项、计划任务、防火墙或电源策略时，需要提前说明影响并获得我的确认。

可以提前开发好安装和卸载脚本。

## 十二、第九阶段：为 Mac mini 远程联调做准备

请检查原有控制端与 Worker 的通信架构。

最终应该实现：

MacBook 提交任务
→ Mac mini 保存和调度任务
→ Windows Worker 主动领取任务
→ Gaussian 自动执行
→ Windows Worker 回传计算结果
→ MacBook 查看结果和报告。

Windows Worker 应当通过主动拉取方式接收结构化任务。

禁止向远程 Agent 开放任意 PowerShell、CMD 或系统命令执行能力。

允许的操作只能是经过严格验证的计算任务。

请检查：

- Gaussian 任务提交接口。
- Windows 节点能力注册。
- 心跳机制。
- 任务领取。
- 任务取消。
- 状态同步。
- 结果回传。
- 分块上传。
- 断网补传。
- SHA-256 文件完整性校验。
- 重复任务防护。

如果暂时无法连接 Mac mini，可以先在 Windows 本机启动独立的控制端和 Worker，通过本地回环网络验证完整流程。

本次开发优先打通：

提交结构化 Gaussian 任务
→ Windows Worker 自动领取
→ 真实 Gaussian 计算
→ 自动解析
→ 自动回传
→ 控制端下载完整结果。

不要因为 Mac mini 暂时无法连接就停止其他可以进行的开发工作。

## 十三、工程规范

请遵守以下要求：

1. 优先阅读已有项目规则和代码。
2. 尽量复用已有模块和接口。
3. 保持 Windows 与 macOS 的跨平台兼容性。
4. 使用 pathlib 等跨平台路径处理方式。
5. 使用安全的 subprocess 参数列表启动程序。
6. 不拼接不可信 Shell 命令。
7. 不删除或覆盖已有研究数据。
8. 不擅自修改 Gaussian 安装文件和授权配置。
9. 不读取或记录敏感凭据。
10. 不将真实研究数据上传到公共服务。
11. 不将 Gaussian 商业程序、授权文件、完整计算日志和大型检查点提交至 GitHub。
12. 保留原有功能，不进行无关重构。
13. 新功能必须有对应测试。
14. 每次重要修改后执行验证。
15. 所有测试失败都应优先定位根因并修复。
16. 不得伪造计算结果、程序运行状态或测试成功记录。

## 十四、项目文档与 GitHub 更新

完成本次开发后，请根据实际开发结果更新：

- README.md
- PRD.md
- Tech-Spec.md
- AGENTS.md
- MEMORY.md
- docs/Gaussian.md
- docs/Deployment.md
- docs/Acceptance.md

必要时新增：

- docs/Windows-Setup.md
- docs/Gaussian16W-Integration.md
- docs/Windows-Test-Report.md

记录本机已经验证的 Gaussian 调用方法、兼容性问题、技术决策和后续开发注意事项。

避免记录个人隐私数据和敏感信息。

如果核心真实调用功能已经验证通过，可以将项目版本升级至 v0.3。

我明确授权你在这个项目范围内：

- 创建和修改项目文件。
- 安装必要的开发依赖。
- 执行自动化测试。
- 执行低资源、小规模的真实 Gaussian 测试。
- 提交经过验证的项目代码。
- 将修改推送至原 GitHub 私有仓库。
- 查看并验证 GitHub Actions 的执行结果。

提交前检查 Git 工作区，确保没有敏感文件、商业软件、计算临时文件以及无关用户修改。

不要强制推送，不要重写 Git 历史，不要覆盖其他设备上的新提交。

## 十五、最终验收与汇报

请在最终汇报中逐项展示以下结果：

| 验收项目 | 实际状态 |
|---|---|
| GitHub 项目下载 | |
| Python 开发环境 | |
| Gaussian 安装检测 | |
| 自动生成输入文件 | |
| 真实 Gaussian 自动启动 | |
| 无需操作 GaussView | |
| 水分子真实计算 | |
| 手动与自动结果对照 | |
| 日志实时监控 | |
| 能量提取 | |
| 频率提取 | |
| 检查点验证 | |
| 锁屏计算 | |
| 异常处理 | |
| Worker 自动领单 | |
| 结果自动回传 | |
| GitHub 代码推送 | |
| Windows 自动化测试 | |
| macOS 兼容性测试 | |

每一项明确标注：

- 已通过真实测试
- 已通过模拟测试
- 已开发但待验证
- 未完成
- 存在具体阻碍

同时告诉我：

1. 当前系统已经能够自动完成哪些工作。
2. 我应该如何一键启动 Windows 计算节点。
3. 怎样提交一个新的 Gaussian 计算任务。
4. 计算文件保存在哪里。
5. 下一步如何连接 Mac mini。
6. 距离最终自然语言驱动的科研 Agent 还缺少哪些模块。

## 十六、执行方式

请现在直接开始工作。

这是一个已有项目的实际开发和实机联调任务，不是让我阅读的技术方案咨询。

不要只给出计划、示例代码或操作建议。

你需要尽可能亲自完成环境配置、项目下载、程序开发、真实计算、调试、验证、文档更新和 GitHub 推送。

我可能会离开电脑一段时间，在已有授权范围内请持续自主推进。

除非遇到必须由我本人完成的身份验证、管理员授权、锁屏操作、真实的数据安全风险，或者确实需要我决定的技术方向，否则不要反复询问我是否继续。

如果某一步暂时受阻，请先完成其他不依赖该步骤的工作。

整个任务以真实 Gaussian 自动计算成功、结果正确且能够被系统可靠接收为最终验收目标。

开始执行。
