# MolRelay 0.2 · Gaussian 使用指南

这个版本的主流程使用 Gaussian 输入与输出。旧版 Start.command、demo 和 MCP 仍是独立的力场演示。下列 quantum 命令均不调用 MMFF。

## 1 · 在 Mac 上准备输入

已有环境先更新依赖，当前开发机已经更新。所有命令从仓库根目录执行，输出目录需为新目录。Windows 在 cmd.exe 中将 `./scripts/molrelay quantum` 替换为 `scripts\quantum.cmd`，首次运行或从旧版升级先执行 `scripts\setup.cmd`。

```sh
./scripts/setup.sh
./scripts/molrelay quantum doctor
./scripts/molrelay quantum prepare examples/quantum/water.json runs/water
./scripts/molrelay quantum draft runs/ethanol --smiles CCO --solvent Water --npa
./scripts/molrelay quantum draft runs/refine --xyz molecule.xyz --method B3LYP --basis '6-31G(d)' --task refine --final-basis Def2TZVP
```

每次写入 job.gjf 和 request.json。XYZ 必须是以 Å 为单位的单帧笛卡尔坐标，第一行原子数，第二行注释。SMILES 只使用 RDKit ETKDGv3 生成一份起始几何，未计算能量。手性、起始构象、质子化状态和自旋仍须审查。默认中性单重态，带电分子请显式指定 --charge 和 --multiplicity。只检查电子数奇偶与基本几何，不推断真实基态。

| 参数 | 可选内容 |
| --- | --- |
| --task | sp 单点，opt 优化，freq 频率，optfreq 优化及频率，ts 过渡态及频率，irc-forward 和 irc-reverse 双方向分别计算，td 前十个激发态，refine 优化及频率后 Link1 换基组算单点 |
| --method | HF、B3LYP、PBE1PBE、M062X、wB97XD |
| --basis | STO-3G、6-31G(d)、6-31+G(d,p)、Def2SVP、Def2TZVP、cc-pVDZ |
| --solvent | 省略表示气相。Water、Acetonitrile、Toluene、Ethanol、Dichloromethane 使用 SMD |
| --npa | 请求自然布居分析，取决于安装版本 |

调整资源时编辑 request.json 的 cores 和 memory_gb，再用 prepare 输出到新目录。每份请求限制 250 个原子、1 至 16 线程和 1 至 24 GB 内存。模板范围是语法约束，不担保元素基组覆盖、方法适用性或版本兼容。TS 需要合理的过渡态初猜，IRC 输入应为已验证的鞍点。refine 的高水平电子能和低水平热修正分开保留，禁止直接把最后一个 SCF 值当作自由能。任意自定义基组和用户自填 Route 未开放。

使用 `./scripts/molrelay quantum templates` 查看当前模板、步骤、适用范围与基组元素限制。用 `quantum draft runs/lactic --drawing examples/chemdraw/lactic-S.mol` 读取单个 MOL 或 CDXML。带电结构需要显式传入相符的 --charge。只有三维 MOL 可加 --use-3d。图和原子对应另存为 structure.json。

## 2 · 解析已有输出

```sh
./scripts/molrelay quantum analyze /absolute/path/water.log results/water --target minimum
./scripts/molrelay quantum analyze /absolute/path/ts.out results/ts --target ts
```

请求对应的日志可加 `--request runs/water/request.json`，逐段核对输入、计算水平、几何、振动和热化学。该选项与 --target 互斥。下载会自动使用请求复核并保留执行端判定。

默认 inspect 只检查输出完整性和常见异常。minimum 和 ts 额外检查末段优化标记、模式数、近零模式和虚频数。多步文件以终止行划段。独立 Freq、跨段优化、缺少坐标、非常规输出可能需要人工复核。正常终止不能证明科学结论。TS 即使恰有一个虚频，也应核对其振动方向和双向 IRC。

- analysis.json 保存分段结构、SCF 轨迹、单位、收敛判据、前线轨道、Mulliken 和 NPA 电荷、热化学量、振动、IR、TD、偶极矩、极化率和耗时。没有打印的量不补造。
- report.md 提供摘要。每段按可用数据导出 XYZ、SCF 与 IR 的 CSV 和 SVG。横坐标 SCF record 表示 SCF 输出序号，未必与优化步数相同。红外图为未展宽的棒谱。
- normal 表示通过所选检查，review 需复核，incomplete 可能还在写入，error 表示错误终止。后三者仍生成分析文件，命令退出码为 2。SCF、优化、内存、磁盘、输入和检查点错误会提供排查建议。程序不会擅自改变方法或自动重算。
- ONIOM 多层结果不做统一能量解释。不要把某一层 SCF 当成外推能量。只解析普通文本，文件上限为 128 MB。

## 3 · Mac mini 与 Windows 联调

先按 [部署指南](Deployment.md) 配置私有 HTTPS、双角色口令和 mini 控制端。所有设备升级到同一版本。Gaussian 队列按任务类型隔离，旧版 worker 不会领取量化任务。该版本每单由操作者明确启动，避免尚未验证接口就远程执行。

Mac 提交已审查的 request.json，记下返回的 JOB_ID。若响应丢失，可指定相同的 --id 重试。

```sh
./scripts/molrelay quantum submit runs/ethanol/request.json --url "$MINI"
./scripts/molrelay status JOB_ID --url "$MINI"
```

Windows 在非同步磁盘选择全新短路径。将下方示例地址替换为本人的私有服务器地址。

```bat
set "MINI=https://YOUR-MINI.YOUR-TAILNET.ts.net:8443"
scripts\quantum.cmd claim D:\MolRelay\case01 --url "%MINI%"
```

idle 表示尚无任务，再用同一命令轮询。领取成功后在 case01\run 中查看 job.gjf。先用已授权的 Gaussian 手动运行，保持输入标题和内容不变，输出命名为 job.log，可选 job.chk、job.fchk。人工操作期间没有心跳，stale 不代表计算停止。控制端不会自动另派。

仅当已通过 [水分子验收](Deployment.md) 且已确认本机命令行参数时，才用下面命令替代手动运行。files 与 stdio 为待验证的两种接口。不能在已有输出的目录重复执行。--url 开启心跳和取消检查。

```bat
scripts\quantum.cmd launch D:\MolRelay\case01\run --exe "C:\G16W\g16.exe" --mode files --timeout 3600 --url "%MINI%"
```

监控程序会检查资源、创建 scratch、记录进程退出码、增量读取 SCF 事件。超时和取消会尝试停止进程及可见后代。若启动器脱离进程树，需要人工检查。断网时已启动的进程可继续，恢复后再交付。退出后先检查文件写入完成。

```bat
scripts\quantum.cmd deliver D:\MolRelay\case01 --url "%MINI%"
```

Mac 取回文件。

```sh
./scripts/molrelay fetch JOB_ID --url "$MINI" --out results/ethanol
```

job.log 必须包含输入标题中的请求指纹。上传按 512 KiB 分块，每个二进制文件协议上限 4 GiB。中途断网可再次执行 deliver，已上传分块会跳过。保持原始文件不变。下载中断需改用新的输出目录重取。大文件、长期存储和真实断网仍需实机验证。

state 表示任务传输状态，scientific_status 表示 Gaussian 检查状态。即使 state 为 succeeded，也可能交回 error 或 review 的日志。工作站和控制端都保留研究数据，按需清理。不要将含有真实研究数据的目录提交至 Git。
