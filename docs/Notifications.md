# 计算完成通知（Bark）

`molrelay notify watch` 是 Mac mini 上的可选只读观察器。它读取本地
`~/Library/Application Support/MolRelay/queue.sqlite`，在新的终态出现时经 Bark 给手机发一条推送。
它不修改 controller / worker 数据或协议，不监听端口，也不把分子名、结构、日志或结果正文发给 Bark。

## 触发规则

- 独立的单个任务进入 `succeeded`、`failed`、`cancelled` 或 `blocked` 时发送一条。
- 批次只在整体 `complete`、`incomplete` 或 `cancelled` 时发送一条，不按步骤发送；还有 `waiting`、`queued` 或 `running` 步骤时不算结束。
- `succeeded` 只表示文件已回传。只有 `scientific_status=normal` 才写“通过科学检查”；`review` 写“待复核”。
- 正文只有 8 位任务/批次 ID、状态和计数，不含项目名字或化学数据。
- 第一次运行只把当前已经终结的任务/批次记入 `notify-state.json` 作为基线，不补发历史通知；之后每个新终态只发一次。发送失败不记为已发送，下一轮重试。
- Bark 请求为 `POST https://api.day.app/push`，`group=MolRelay`、`level=timeSensitive`；通知 `id` 稳定，重试会替换同一条而不是向上叠。

## 一次性配置（Mac mini）

在仓库根目录运行：

```sh
./scripts/molrelay notify set-key   # 隐藏输入 Bark 设备 key 或 api.day.app 的测试 URL
./scripts/molrelay notify test      # 手机应收到一条测试通知
./scripts/molrelay notify watch --once  # 首次运行：只写入基线
```

以上命令要在 Mac mini 已登录的图形会话里的终端运行。通过 SSH 会话访问登录钥匙串会得到
`User interaction is not allowed`；LaunchAgent 在 GUI 会话内运行，不受此限制。

key 只保存在登录钥匙串的 `local.molrelay.bark.v1`（account `bark`）条目，不写入仓库、
LaunchAgent plist 或日志。通知进程通过 `/usr/bin/security` 读取它。
`notify set-key` 可重复执行以更换 key；`notify watch` 不加 `--once` 时每 30 秒检查一次。

常驻运行使用用户级 LaunchAgent `local.molrelay.notify`：`ProgramArguments` 是仓库虚拟环境的
Python 加 `-B -m molrelay notify watch --interval 30`，工作目录为本地 checkout，
`Umask` 为 `077`。plist 属于机器本地配置，不提交，也不含 key。

```sh
# 已写好 ~/Library/LaunchAgents/local.molrelay.notify.plist 后
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.molrelay.notify.plist
launchctl bootout gui/$(id -u)/local.molrelay.notify
```

运行文件（都在 `~/Library/Application Support/MolRelay/`）：

| 文件 | 用途 |
| --- | --- |
| `notify-state.json` | 已通知的终态映射（`job:<id>` / `batch:<id>` → state） |
| `notify.log` | 轮换日志：最多 512 KiB 加 2 个备份（约 1.5 MiB），不含 key |
| `notify.lock` | 单实例锁 |

`--once` 会在状态文件不存在时建立基线（输出 `baseline` 数字，不发送）；之后手工执行
`watch --once` 会立即检查并发送待通知项。已有 LaunchAgent 运行时不要再运行手动 `watch`。

只看队列的读取是只读 SQLite 事务；不会写 controller 数据库，也不会补转以前的通知。
此路径是 macOS 专用；controller / worker 的 HTTP 契约没有变化。
