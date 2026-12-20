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

### Windows Gaussian 16W Worker（v0.3，实机验证）

Gaussian 任务使用按 engine 隔离的另一条 worker（只领取 `gaussian-v1`，不会动上面的旧 `screen-v1` 队列）。首次先 `scripts\setup.cmd`，然后：

```bat
scripts\gaussian-worker.cmd https://YOUR-MINI.YOUR-TAILNET.ts.net:8443 --name win01
```

等价于 `.venv\Scripts\python.exe -m molrelay worker --engine gaussian-v1 --url URL --name win01`；会自动发现 `D:\G16W\g16.exe`（必要时 `--exe`）。它独立目录/scratch 调 Gaussian、写 `progress.jsonl` 与 `execution.json`、formchk、分块上传、断点续传；worker 崩溃后不重算已领取的 attempt。锁屏下运行已实测通过（`D:\MolRelayTests\locked03`）。详见 [Gaussian 16W 集成](Gaussian16W-Integration.md)、[Windows 节点搭建](Windows-Setup.md)、[Windows 实机测试报告](Windows-Test-Report.md)。

登录后自动启动的安装/卸载脚本为 `scripts\install-login-task.ps1` 和 `scripts\uninstall-login-task.ps1`；**未注册**（会改计划任务，需先确认）。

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
