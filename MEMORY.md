# Durable decisions

- The priority is a reliable Windows pull worker for computational chemistry. Literature collection is out of scope.
- No general-purpose remote control. Use fixed calculation contracts. Avoid GUI automation and do not assume Gaussian 16W behaves like Gaussian on Unix.
- Keep code and examples in iCloud. Use local storage for SQLite, scratch and the outbox. Clone separately on each executing host.
- A lost heartbeat is insufficient evidence that a calculation stopped. Never automatically duplicate such a job.
- MMFF screening cannot establish a global free-energy minimum. Require real-machine validation before enabling unattended Gaussian.
- Preserve heteroatom H positions in clustering. Heavy-atom-only RMSD collapsed distinct carboxylic OH orientations in the aspirin example.
- The tested Windows RDKit wheel supplied invalid type stubs. Scope the mypy skip to RDKit and keep native Windows real-chemistry tests.
- A Gaussian opt/freq output may contain intermediate normal termination markers. Validate the final step separately.
- Local MCP tools use an ephemeral controller. They do not inherit operator or remote worker credentials.

- The primary goal is Gaussian quantum chemistry. Keep MMFF outside quantum jobs. A SMILES draft uses geometry embedding only.
- SCF, IR and charges can have different layer semantics for ONIOM. Require manual review. Fragment-only population blocks must not replace whole-system charges.
- Transport success and scientific status are separate. Keep the 16W launch behind operator action until physical qualification.
- The deployed win01 uses a Windows v0.3 Gaussian worker with per-attempt progress files. The Mac mini queue and this checkout use v0.2. Do not assume the local worker matches win01. The MacBook panel uses authenticated SSH for read-only monitoring and matches the controller assignment to Windows process evidence. A running queue entry alone only confirms ownership.
- Panel 1.1 uses the existing private HTTPS API for submission and retrieval. Review a locally generated Gaussian deck before authorizing its exact submission. Keep the per-action Operator passphrase outside WebKit. The finite Chinese grammar and offline chemicals index require no model API. CAS identifies a substance, not a unique 3D geometry or electronic state.
- Panel 1.2 keeps structure-v1 and template-v1 local and pins the submitted gaussian-v1 deck. Source and conformer receipts live on the authorizing Mac. Never allow plain image/CDX fallback, enhanced stereo groups or silent fragment selection. ChemDraw 23.1.1 Copy As SMILES worked for the S-lactic example. Ordinary Copy did not provide accepted text.
- The M2 isolated three-host run used the 2895243 mini and 68271e1 Windows checkout. Only five exact water inputs have independent 16W A.03 comparisons. The older refine reference differs beyond tolerance. Preserve separate low-level thermochemistry and final SP. See docs/M2-Validation.md.

## v0.3 Windows 16W findings (2026-12-20)

- Gaussian 16 Revision A.03 on Windows 11 runs unattended with files mode `g16.exe job.gjf job.log`; `GAUSS_EXEDIR` and `GAUSS_SCRDIR` are mandatory. stdio mode produced a 135-byte incomplete log, so files is the only qualified mode. No GaussView interaction is needed.
- `g16w.ini` supplies ScratchDir_Path; per-job `GAUSS_SCRDIR` overrides it. `GAUSS_EXEDIR` must point at the directory containing g16.exe, otherwise g16 exits 2057.
- The automatic path is `gaussian-v1` via `gworker` (worker --engine gaussian-v1). A crash never relaunches a claimed attempt; delivery outbox and chunk resume recover lost uploads/acknowledgements. `/nodes` records the engine.
- Timeout/cancel must scavenge late `Gau-<g16pid>` child processes (a single pre-kill children snapshot missed one l502).
- Gaussian 16 A.03 .fchk has no literal FCHK magic (line 1 is the title). Use header fields and unfchk roundtrip. `formchk` succeeds for the verified chk files; independent Geom=Check Guess=Read restart matches the original frequencies within 1e-4 cm^-1.
- refine logs end in a Link1 SP; `quantum analyze --target minimum` reports review for them by design, while assess(task=refine) is normal. Do not mix the Link1 SCF with low-level Gibbs/ZPE.
- Physical qualification evidence lives in D:\MolRelayTests (not in Git): water manual/auto delta 0 Eh, 0 cm^-1, 0 Å; locked03 ran under lock; methane/ethanol/SMD/refine passed. Mac mini/Tailscale were absent; login task scripts are not registered.
- In this Windows build psutil process CPU counters stayed 0 for Gaussian helpers; record system CPU%, peak RSS and Gaussian Job cpu time, and do not present peak_cpu_percent as a complete CPU measure.

## M3 research batch decisions (2026-12-24)

- `batch-v1` is an operator-owned dependency graph of fixed gaussian-v1 jobs; no new worker engine or arbitrary route. Step ids hash batch id+key; repost is idempotent.
- A waiting step becomes queued only after every dependency is succeeded with scientific_status normal. Review/failure/cancel blocks successors but not independent branches. blocked_reason and batch missing list are the machine-readable truth.
- `geometry_from` is the only automatic field replacement: after normal success, atoms come from the dependency's final_geometry (same atom order/elements, validated); all other template fields stay as previewed. The summary carries final_geometry before any large-analysis recovery/compression.
- Budget is max_jobs (submission cap) and max_parallel (claim cap); a saturated batch is skipped for other queued work. No global quota, retry or reopen.
- New job states waiting and blocked are in the panel snapshot. Panel 1.3 build 9 adds a local 「新建研究批次」dialog: SMILES conformers or multi-record SDF, preview, Operator-authorized `/batches` submit; queue detail shows batch id and step key. Wait/fetch/cancel remain CLI (`batch build/submit/status/wait/cancel/fetch`).
- Validation: macOS current suite 108 tests, Ruff, mypy; isolated win01 checkout passed 106 at the time; win01 ran a real water Opt+Freq → geometry-derived Def2TZVP SP batch (complete, both normal, fetched; Windows report §12). On 2026-12-24 the three hosts were updated (controller restarted + schema migrated, Windows worker restarted, MacBook panel) and a production HTTPS batch (365db998008d4790a3a4bed62aa933b3) completed both normal steps; six artifact digests verified after chunked HTTPS download. Slow DERP path forced Client timeout 8→120 (df8a9c7); standard fetch_batch still lacks automatic retry. Panel 1.3 build 9 has a batch preview/submit dialog (no batch-level list/wait/fetch page). Windows login task not registered; logout/reboot not verified.

## v0.5 electronic-structure decisions (2026-12-24)

- The operator wants electron density and HOMO/LUMO as **files only**, not visualization. Do not add isosurface rendering or a molecular orbital viewer.
- `Quantum.cubes` is an optional literal (`none`, `density`, `frontier`, `density+frontier`). A default `none` is excluded from the log-title fingerprint so all prior water reference hashes and qualification levels stay byte-identical; a cube request is included and stays 「可预览」 until physically qualified.
- Cube delivery is fixed-name (density.cube, homo.cube/lumo.cube for one printed alpha block; alpha_/beta_ HOMO/LUMO when two spin blocks print). Spin naming follows printed orbitals, not multiplicity alone (UHF singlets exist). `cubegen.exe 0 <kind> job.fchk <name> 0 h`, 80³ default grid, atomic units, 600 s per command; no user-supplied grid, orbital number, route or path.
- `Claim.capabilities=["electronic-v1"]` gates cube jobs at `/claim`; controller must be upgraded before the worker. Empty capability lists are omitted from Claim/Ticket/Delivery JSON, so the old extra=forbid Ticket still parses tickets from a new controller. Controller rejects cube manifest names the request could not produce and requires a matching `summary.electronic` record. Cube files go through the existing 512 KiB chunk channel and hashes.
- Validation is scientific review, not a claim of physical qualification: density ∫ρ dV = N electrons within 1%; orbital ∫|φ|² dV = 1 ± 2%; MO number matches log HOMO/LUMO index; atom order and coordinates (bohr→Å, 0.002 Å) match the log. Any missing cubegen/file, failed command, decode error or failed check gives `review` plus issues, never silent success.
- Analysis now keeps full printed orbital energy arrays, frontier orbital numbers (1-based) and electron_count, and exports step-N.orbitals.csv. Occupied counts are checked against electron count (restricted alpha-only uses N/2; two spin blocks use (N±(mult−1))/2). HOMO–LUMO gap is not an excitation energy. Units are Hartree/eV as printed; cube values remain atomic units.
- Earlier on 2026-12-24 win01 was unreachable; later that evening it returned and the cube path was validated on 16W (see the validation block below). Tests then 119 macOS; synthetic cube fixtures before the run. Still undone: Hirshfeld, CHELPG, ESP, spin density, NBO, cube-surface plots, excited-state/density difference.
- The MacBook panel was rebuilt and installed as **2.0 build 12** (the cube selector is in both single-job and batch dialogs); no app-level test was attempted.
- 2026-12-24 20:40: Mac mini controller checkout fast-forwarded df8a9c7→74be614 and LaunchAgent local.molrelay.controller kickstarted (queue had only terminal jobs). Loopback and HTTPS routes answer 401 after restart. GitHub Actions 51587228553 success for 74be614. Windows win01 was still offline; its worker is not yet updated to v0.5.

## M4 conformer summary decisions (2026-12-24)

- `conformer-v1` is operator-local post-processing of a `batch fetch` directory (`batch conformers <dir> --out <new>`); no new controller route or worker capability. Default candidates are root `optfreq` steps, or an explicit `--steps` subset.
- Complete only when every selected candidate is succeeded/normal, has a valid last-section G, zero imaginary modes, geometry atom order, and the same method/basis/final_basis/solvent/charge/multiplicity/elements/T/P. Otherwise `incomplete`, `not_comparable` or `no_eligible`: write coverage/missing but no ranking or weights and exit 2. Root optfreq candidates only; follow-basis SP steps are ignored.
- G = printed Sum of electronic and thermal Free Energies; ΔG=(G−Gmin)*2625.4996394799 kJ/mol/Eh (also kcal/mol); weights g·exp(−ΔG/RT)/Σ with R=0.00831446261815324 kJ/mol/K and T from logs. No standard-state/low-frequency/entropy correction, no global-minimum claim.
- Duplicate grouping: same atom order, proper-rotation all-atom RMSD (default 0.05 Å, includes H) and |ΔG| ≤ 0.1 kcal/mol. No symmetry permutations. `--degeneracy KEY=N` is only for a distinct-group representative; default g=1. Never use sampling count as degeneracy.
- Outputs: conformer-summary.json, coverage.csv, ranking.csv (complete only), report.md; `--degeneracy` validation occurs after grouping. Tests: 127 macOS tests (7 new synthetic conformer tests), Ruff, mypy, compileall. Later that evening a real two-conformer ethanol 16W OptFreq batch was validated (see below); M4 BDE/NMR/UV-Vis remain.

## 2026-12-24 晚 · v0.5 cube / v0.6 conformer 16W validation

- win01 returned; Mac mini controller was already at 74be614; Windows fast-forwarded df8a9c7→4b38c40 and later b1f10ff; worker restarted with capability; `quantum doctor` found D:\G16W\cubegen.exe; Windows tests 127 OK (twice).
- First cube job `c7819fa65c478ef4a73274512aa85728` (water SP, cubes=density+frontier) was succeeded but review: density ∫ρ=7.99679 e vs 10. Cause: cubegen `density=scf` is frozen-core; fine grid stayed 7.999 e. FIX: use `FDensity=SCF` (commit b1f10ff); default 80³ gives 9.938826 e, fine 120³ 9.9902 e.
- Fixed rerun `7f175262f666e4c28ca9a39a86bb022d`: succeeded/normal, issues []; 80³ grid; density 9.938826 e, homo norm .99998899 (orbital 5, -0.29293 Eh), lumo .99914570 (orbital 6, .07944 Eh), gap 10.13270 eV; job.log 21505/chk 659456/fchk 96413 B; cubegen returncode 0; chunk download sha-verified to runs/v05-cube-validation-2026-12-24.
- Real conformer batch `ca3f6e3661d14b76a924e466bca3684d` (CCO, ETKDGv3 2 conformers, seed 1729, OptFreq B3LYP/6-31G(d)): both normal, complete. conformer-v1: candidates 2, eligible 2, 2 groups; c002 -154.979225, c001 -154.979221 Eh; ΔG 0.010502 kJ/mol; weights 50.106/49.894%; 0 imag; c001 G reproduces earlier ethanol reference. The pair is mirror-related OH torsion; our proper-rotation dedupe leaves them separate (signal for symmetry degeneracy review). Evidence runs/v06-conformer-validation-2026-12-24*.
- Still limited: single water SP cube validation, single ethanol conformer batch; no benchmark; symmetry degeneracy unresolved; no BDE/NMR/UV-Vis; other tasks/spins untested.

## 2026-12-25 · panel 2.0 build 13 · 中英文切换与 LaTeX

- `panel/i18n.js` holds the English dictionary (Chinese text is the lookup key), `t()` placeholders, `translateDiagnostic()` for review issues/backend errors, and the `data-i18n` static translator. Master window top-right `中文` / `EN` button; `localStorage` plus Swift UserDefaults; WK message handler `language` and a document-start `window.__panelLanguage` prelude persist it. Native menus/prompts/errors use Swift `L(zh,en)`.
- Bundled KaTeX 0.19.1 (`panel/vendor/katex`, 1.4 MB, MIT): chemical formulas from `job.name` and `structure.formula` become upright math with subscripts and charge (e.g. C₁₀H₁₂N₅O₇P²⁻); the electronic density and orbital normalization integrals use LaTeX; CSP adds `style-src 'unsafe-inline'` (KaTeX inline styles) and `font-src 'self'`; fonts are local. `build-panel.sh` copies `i18n.js` and `vendor/`; build 12→13. Do not call this a qualified physical validation.
- Validation: real snapshot + Chromium render; toggle works and survives reload, no console errors, no Chinese visible in EN except the 中文 button; detail dialog, create/batch dialogs, template options (incl. TS/IRC/refine) and analysis review are translated; electronic integral KaTeX count 2. Python 128 tests pass; Ruff, mypy, compileall pass. Build 13 built and installed to `~/Applications/MolRelay.app` (build 12 backed up in /tmp); the live window shows the EN button and KaTeX formulas. Playwright covers the language switch; the installed WKWebView was visually checked but not clicked.


## 2026-12-25 · panel 2.0 build 14 · 新建研究批次重建与 CDXML

- Bug: the batch dialog's generic `input` listener also fired for `#batchVerified`; ticking the confirmation checkbox called `batchInvalidate()`, clearing the preview and hiding the confirmation (looked like returning to the previous step). The checkbox is now excluded; edits to real inputs still invalidate the preview.
- 新建研究批次 now mirrors 新建计算任务: ChemDraw | SMILES | SDF tabs, shared 2D/3D structure inspector (moved into `#batchViews`, back to `#createViews`), ETKDGv3 conformer count, settings, template line, first-step Gaussian deck, confirmation and one 生成预览 → 确认提交批次 button. CDXML and MOL come from the existing native picker, paste or drop (`inspect` now returns the source `mode+text` in its reply); `BatchDraft.kind` accepts `cdxml`/`mol` and `batch_preview` returns `structure`, `deck` and `template`. SMILES and SDF remain.
- Validation: 129 macOS tests, Ruff check/format, mypy, compileall. Headless Chrome/CDP exercised real `operator_ui` structure + batchPreview replies for ethanol CDXML: structure viewer populated, 2 conformer steps listed, ticking the checkbox kept the preview, submit sent `batchSubmit`; SMILES flow and dialog reuse also passed with no console exception. Swift app compiled (build 14), installed to `~/Applications/MolRelay.app` after backing up build 13 to `/tmp/MolRelay-build13-backup.app`. No Windows/physical validation; no new queue route.

## 2026-12-25 · panel 2.0 build 15 · 可折叠批次栏

- Ledger: jobs sharing job.batch now fold into one native details.batch-group bar (closed by default) with label, short batch id, step total, per-state counts and max_parallel; expanding shows the step rows with their step key. expandedBatches is an in-memory Set so open state survives 10 s snapshots. Search also matches batch label/id/step; state tabs still count steps. A running→claimed/stale/returning transition rederives counts from merged jobs when all members are present.
- Snapshot: panel/mini.py queue() adds batches: [{id,label,total,counts,max_parallel,cancelled}] from read-only SQLite (body JSON label/budget + GROUP BY state); snapshot.BatchSummary joins the Mini strict model. Only batches whose jobs appear in the snapshot are included. No controller route or schema change.
- Validation: 130 macOS tests, ruff, mypy, compileall; headless Chrome/CDP synthetic 21-step batch verified closed by default, toggling, expansion survives receive, step row opens detail, label search, 计算中 tab only shows 2 rows. Live snapshot confirmed 20-step batch 81ea… "多构象批次" (20 queued, max_parallel 2). Build 15 installed after backing up 14. No physical validation.

## 2026-12-25 · panel 2.0 build 16 · 深色批次子菜单

- Expanded batch step rows use an ink-dark submenu (light text, light step keys, dark border, stronger hover) so they are clearly distinguishable from the paper-coloured collapsed batch bar. State badges stay on their existing soft backgrounds. Only CSS changed; no snapshot/controller change.
- Validation: headless Chrome screenshot of the synthetic 21-step batch confirms contrast; build 16 compiled and installed (build 15 backed up). No physical validation.

## 2026-12-25 · panel 2.0 build 17 · 撤回深色，其他单任务同栏

- Owner asked to revert the build 16 dark submenu and put all other (non-batch) single tasks into the same kind of collapsible submenu. Batch expanded rows return to the light tint; non-batch jobs now share one 「其他单任务」 (Other single tasks) details bar with total, state counts, same toggle, persisted open state and focus handling. The group uses a sentinel id; no snapshot or controller change.
- Validation: headless Chrome synthetic ledger (one single + 21-step batch) shows exactly two closed bars, opening one leaves the other closed, label search, other-group search/one row, Running tab shows only the two running batch steps, no exceptions. 130 macOS tests, ruff, mypy, compileall. Build 17 installed (build 16 backed up). No physical validation.

## 2026-12-25 · panel 2.0 build 18 · 自定义项目名字 / 单批次任务

- Default non-batch group label renamed 其他单任务 → 单批次任务 (i18n Single-batch tasks).
- Every ledger group header has a pencil rename button opening projectDialog. Names are local display aliases in projectNames (alias shown over batch label/default), stored through the WKScriptMessage handler names in UserDefaults panelProjectNames, and injected at document start as window.__panelProjectNames. Blank restores the default. The batch dialog label field is now 项目名字.
- The rename button prevents the summary toggle, and the edit target is kept in the dialog dataset.group rather than a global to avoid an asynchronous close-event race observed in the headless test.
- Validation: headless Chrome verified default labels, renaming both the single-batch and a batch group, group not toggling, names messages, alias search, simulated reload with persisted names and blank fallback; 130 tests, ruff, mypy, compileall. Build 18 built and installed after backing up 17. No controller contract change.

## 2026-12-25 · Bark 完成通知（只读侧车）

- Added `molrelay notify watch` (commit b3c51fc plus deployment notes): read-only SQLite observer; standalone jobs notify on their first terminal state, batches only after no waiting/queued/running step remains; batch steps never notify separately. `succeeded` distinguishes scientific `normal` from `review`; payload contains only an 8-char ID, state and counts (no chemistry data). No controller schema, route or worker contract change.
- Dedupe state is `notify-state.json` next to queue.sqlite (`job:<id>`/`batch:<id>` → announced state). First run records existing terminal outcomes as baseline (no backlog alert); a delivery failure is not marked seen and retries. Bark POST /push uses group MolRelay, level timeSensitive and a stable notification id.
- Device key lives in the macOS login Keychain service `local.molrelay.bark.v1`, account `bark`; the key is not in the repo/plist/log. The watcher's user LaunchAgent `local.molrelay.notify` runs the checkout venv python with `-B -m molrelay notify watch --interval 30` in the GUI session, KeepAlive, Umask 63. Important: SSH sessions get Keychain error 36 (User interaction is not allowed); setup/test must happen in the logged-in Mac session. Key setup was done via a temporary GUI-session LaunchAgent, readback + real Bark test succeeded; temp files removed.
- Deployment: after the initial 17-event baseline seed, a single job `bcd798b3…` that finished during setup was left pending and delivered (normal) at 17:02:25; state then had 18 entries. A 20-step batch 81ea… was still open (c001 succeeded, c002 running) so no batch alert yet. Validation: 139 tests, Ruff check/format, mypy, compileall. This was the first real completion push.

## 2026-12-25 · panel 2.0 build 19 · 下载进度条

- Download progress only: `operator_ui.download` forwards a byte callback through `download_result` to `fetch_files`; every completed 512 KiB chunk emits a newline-delimited `{"progress":{"done":N,"total":N,"file":"job.chk"}}` stdout line before the final JSON result, only when the request sets `progress:true`. This changes the local bridge stdout framing, not the controller/worker API or database.
- Swift `run` reads lines and dispatches progress payloads to `window.downloadProgress`; it keeps the last non-progress object as the result. The detail footer now has a determinate bar and label (file · done/total MB · %), switches at 100% to “已下载，正在校验并分析…”, clears on `operatorResult`/row change, and relocalizes with the language switch.
- Validation: 141 tests, Ruff check/format, mypy, compileall, full swiftc compile; headless Chrome DOM smoke after CSP-safe external stubs showed 26.2/41.8 MB → 63% and aria-valuenow=63, completion → 100% with the verifying label, English label and hidden-after-clear states. Build 19 is installed at `~/Applications/MolRelay.app` after backing up build 18; panel relaunched. No resume/retry change: failed downloads still discard staging (separate follow-up).

## 2026-12-25 · panel 2.0 build 20 · 0% 进度条立即显示

- First build 19 report from owner: still only “Preparing download…”. Investigation: a new bridge PID existed for the same job, staging had a 0-byte `job.log.partial` from 17:33:22, and HTTPS/Tailscale to the mini timed out for minutes again; the first 512 KiB chunk never arrived, so no progress event was emitted. The progress UI itself was not reached on this attempt.
- Fix (build 20): on clicking download, set state `{done:0,total:0,file:""}` and paint the bar at 0% with “正在连接 Mac mini，等待下载数据…” immediately; later progress payloads switch to file/done/total MB/% and then verify text. Added English translation. Headless Chrome (CSP-safe external stubs) verified pending shown/0%/label then 63% after a synthetic 26.2/41.8 MB chunk. Build 20 built from build 19 (reused catalog, no re-download) and installed; build 19 backed up; panel relaunched.

## 2026-12-25 晚 · 停电与恢复

- 18:13:49–52 停电：Windows 19:35:31 重启（Kernel-Power 41，非正常关机），Mac mini 19:47:23 重启；MacBook 未断电。Mac mini 的 controller/notify LaunchAgent 19:48:44 自动恢复（loopback 与 HTTPS 401，queue.sqlite quick_check ok，Tailscale Serve 正常）。Windows gaussian-v1 worker 没有自动恢复（登录任务未注册），win01 last_seen 停在 18:13:52。
- 队列冻结在 81ea132c87a942ee9a42115e13505076（多构象批次，20 步，C2H6O2 / B3LYP/6-31G(d) / Toluene，cubes=density）：12 succeeded（9 normal；c002/c006/c008 为 review，density.cube 积分 34.72 e vs 34，>1%），c013 running/stale（attempt ed2227a8…，Opt 第 12 步收敛后在频率阶段断电；无 execution.json/analysis.json/delivery.json），c014–c020 queued。另有单任务 58694685…（C10H13N2O8P，B3LYP/6-31+G(d,p) / Toluene / OptFreq / cubes=frontier，8 核 16 GB）queued。
- 20:00 通过临时 GUI-session LaunchAgent 读取 controller Keychain 的 worker 口令并 stdin 启动 start_win01.py：worker 把 c013 记 failed/interrupted（不重算），并立即领 c014（attempt 46ea5e92…，g16 20:00:14 启动）。c013 是否补算留待操作者；登录任务仍未注册。临时 LaunchAgent、脚本和口令文件已清理。
- 20:06 已获确认注册 Windows 用户级计划任务 `MolRelay Gaussian Worker`（AtLogOn，用户 666，Interactive/Limited，cmd → gaussian-worker.cmd URL --name win01，无时限，IgnoreNew，重试 3×1 min）。修复 install-login-task.ps1 的 cmd /c 引号：4 个引号时 cmd 剥首尾引号报文件名语法错（任务 exit 1）；改为 `/c ""worker" "url" --name win01"` 后 Start-ScheduledTask 在 Session 1 起 cmd→python 并停在 Worker 口令提示（267009）。仅验证了手动触发，未做真实注销/登录；AutoAdminLogon=0，重启后仍需有人登录，且每次登录要输入 Worker 口令。测试已停掉并清理残留 prompt python，c014 未受影响。D:\MolRelay 只同步了这个修复脚本（checkout 仍 8f933c5）。
- 随后实现凭据管理登录：Windows Credential Manager 通用凭据 `MolRelay/win01-worker` 存 27 字符 worker 口令（SSH 调 CredWrite/CredRead 报 1312，须交互会话；用临时交互计划任务 store）。新增 `scripts/windows-worker-login.py`（store/check/delete/run；run 读凭据 + 同 gworker.work；pythonw stdout/stderr → win01-login.log；需 sys.path.insert repo root；--data/--once 测试用）。install-login-task.ps1 默认 credential 模式（pythonw + run URL --name win01 --target；-Prompt 留旧模式），已重注册任务。沙盒 Start-ScheduledTask → 凭据 loaded → 127.0.0.1:8765 claim stub `null` → --once → LastTaskResult=0；真实队列未碰。仍未设自动登录：AutoAdminLogon=0、空密码 LogonUser=1326，需要账号密码。真实注销/登录未验证。

## 2026-12-25 晚 · 任务恢复（panel 2.0 build 21）

- 「恢复任务」在任务详情（仅 state != succeeded）: Operator 口令 → `POST /jobs/{id}/recover`（strict `Recovery{label}`）原子把旧任务 state=failed（原错误保留，无则 `recovered`），同 job 新任务 queued（`recovered_from`=旧 id，新 ID=`sha256("molrelay-recover-v1/"+id)[:32]`）。idempotent via recovered_from；succeeded 409；旧 attempt 心跳返回 failed、迟到 finish 409，不重算。
- 若是批次步骤：新建一步 batch-v1，label=当前项目名字（JS groupName → Recovery.label，否则源 batch label），预算 max_jobs=1 / max_parallel=1，沿用 step key（如 c013），不拷 after/geometry_from（旧 job 已含坐标）；对旧 batch 调 resolve_batch 照常 block 依赖。snapshot Job 加 recovered_from，详情显示「恢复自」。
- 验证：146 tests（新增 5：standalone + succeeded 409、batch same-label/idempotent、operator_ui handle、批次默认 label），ruff/mypy OK；headless Chrome：failed 详情显示恢复任务，点击发 {action:recover,id,label:多构象批次}，operatorResult 后关 dialog + receipt、succeeded 隐藏、EN 文案。
- 部署：mini controller checkout（800f92e）用 tar 同步 controller/contracts/operator_ui 三文件；先 sqlite backup `backups/queue-pre-recover-20261225-203119.sqlite`（317939712 B，quick_check ok）；launchctl kickstart controller，迁移 `recovered_from` 列，POST /jobs/x/recover 无认证 401。面板 build 20→21 用 build-panel.sh 构建（catalog 76471），旧 20 备份 `/tmp/MolRelay-build20-backup-1798201978.app`，安装到 ~/Applications/MolRelay.app 并重启；snapshot 正常（41 jobs，含 recovered_from）。Windows worker 未改。Git 提交后仍无法 push。

## 2026-12-25 晚 · 面板一键恢复（panel 2.0 build 22）

- 新 `POST /recover-all`（operator；`RecoveryAll{labels: dict[Id,str]}`）：候选只选 `(state=running AND updated<now-60) OR (state=failed AND error=interrupted)` 且没有 `recovered_from` 子任务的旧任务；逐个走 `recover_one`（旧 failed，同 job 新 ID queued，批次步骤新建同名一步 batch，label 取 labels 映射或源 label）。返回 `{count, recovered}`；重复调用候选为 0。不选 blocked/cancelled/succeeded/新鲜 running。
- operator_ui.recover_all: 调 `/recover-all` → 查 `/nodes`；win01 last_seen >60 时固定 ssh win（Windows Python 读 stdin）执行 PowerShell `Start-ScheduledTask -TaskName 'MolRelay Gaussian Worker'`；轮询 20s → worker online|started|timeout|error。UI 工具栏「一键恢复」按钮：JS 传 labels（groupName 含本地改名）、receipt 摘要、英中切换、错误态。Swift `recoverAll` 走 Operator 口令原生框。
- 验证：151 tests（新增 5：recover-all candidates/idempotent、interrupted、batch label、recoverAll action + worker state）、ruff/mypy、headless Chrome（button、labels 我的项目、summary、EN、error）。部署：tar 同步 controller/contracts/operator_ui 后 kickstart controller，`/recover-all` 未认证 401；build 22 安装后重启（build 21 备份 /tmp/MolRelay-build21-backup-1798202909.app），snapshot 41 jobs；当前候选仍是 c013（没点一键恢复，点击会旧 failed → 同名新批次）。
- 20:57 owner screenshot: build 22 一键恢复 button still browser-default rounded light button because CSS only styled `#new, #newBatch`. Build 23: add `#recoverAll` to the same square outline selector and hover rule. Built/installed build 23 (build 22 backup /tmp/MolRelay-build22-backup-1798203496.app), relaunched; headless Chrome computed styles match newBatch (radius 0, 1px border, transparent bg, 38px high); screenshot /tmp/molrelay-toolbar-build23.png.

## 2026-12-25 晚 · 取消任务与清理（panel 2.0 build 24）

- controller `POST /jobs/{id}/cancel` 现在同时 `DELETE FROM chunks WHERE job=?` 并 `result=NULL, error=NULL`；状态仍 cancelled，resolve_batch 照旧（succeeded/failed 仍 409）。
- operator_ui 新 action `cancel` / `cancel_job`: GET job → guard succeeded/failed → POST cancel → 若 worker==win01 走 `_windows_cleanup(job_id)` 固定 SSH win（Python stdin）脚本：扫 `%LOCALAPPDATA%\MolRelay\worker\*/*/ticket.json` 中 id==job 的 attempt，等 ≤10s 心跳停 Gaussian，再按 cwd==run 的 psutil 进程树 kill（含子进程），重试 rmtree attempt，按 attempt 匹配才删 pending.json；返回 attempts/removed/killed/pending/errors。另删本地 `~/Library/Application Support/MolRelay/previews/<id>.json`。
- UI：任务详情新 footer `#canceljob`，仅 queued/claimed/stale/running/waiting/blocked/returning 显示（succeeded/failed/cancelled 隐藏）；按钮「取消任务」，Swift `case "cancel"` 原生 Operator 口令并警告会终止进程及删文件；成功 receipt「已取消任务并清理相关文件。」，清理失败则 partial 文案；中英。`busy()` 禁按钮、hint 目标 #cancel-hint。
- 验证：153 tests（新增 queue cancel chunks purge + operator_ui cancel cleanup call），ruff/mypy，headless Chrome（显示/隐藏、消息 action cancel、receipt、英文）；真实对不存在 job id 跑 `_windows_cleanup` 返回 attempts 0、ok true（只读扫描）。部署：备份 `queue-pre-cancel-20261225-210412.sqlite` (352821248 B, quick_check ok)，tar 同步 controller/contracts/operator_ui + kickstart，cancel unauth 401；build 24 安装（build 23 备份 /tmp/MolRelay-build23-backup-1798203925.app，pid 42155，snapshot 41 jobs）。
- 21:06 生产观察：单任务 58694685…（运行中的 C10H13N2O8P）已被取消（updated 21:06:06，state cancelled，error NULL）——正好发生在 build 24 重启之后，像是操作者点的取消。验证：该 job chunks 0（总 chunks 730 属于 succeeded 任务）、本机 preview receipt 已不存在、Windows 的 attempt 09637ec5… 目录不在且 cwd 无残留进程，pending 随后重建（worker 继续轮询）。
- 21:07 新建单点 602e9639…（由 bcd798b3 final-geometry xyz 上传；charge 0、Toluene、NPA、cubes density+frontier、8核16GB）在 SCF 第16轮停住约30分钟，21:38 被取消。它和来源 bcd798b3（OptFreq、charge -2、SMD Water、npa false、cubes none）的电荷和溶剂不一致 → 提醒用户。21:42 最快电子密度：不重跑 SCF，直接用 bcd798b3 attempt 2ff94009… 的 job.fchk 在 Windows 上 `cubegen.exe 0 FDensity=SCF job.fchk density.cube 0 h`（40.5s，D:\MolRelayTests\density-bcd798b3-fast）并 scp 到 `~/Desktop/bcd798b3-density.cube`；509106 points grid 107x78x61；integral 166.4342 e vs 168（-0.932%）validate_cube []；sha256 b9e35b5f…；不是队列作业，没有 electronic.json。
- 21:50 同样从 bcd798b3 fchk 直接 cubegen `MO=HOMO`/`MO=LUMO`（各 14.7s）：homo.cube mo#84 norm 1.000974；lumo.cube mo#85 norm 0.999247；用最后几何 validate_cube []；网格 107x78x61；已 scp 到 ~/Desktop/bcd798b3-homo.cube / bcd798b3-lumo.cube。HOMO -0.22982 Eh，LUMO -0.04899 Eh，gap 4.9206 eV（summary alpha_frontier）。

## 2026-12-25 晚 · 追加生成电子结构文件（panel 2.0 build 25）

- Snapshot `Job` 新增 `cubes`（`mini.summarize` 从 job JSON 取）：JS 只在 `state==="succeeded" && cubes==="none"` 时显示任务详情新 footer #appendcubes（#append-mode 选择 density / frontier / density+frontier + #append-cube「追加生成」）。已带 cube 的任务不显示。
- operator_ui `append_cubes(api, job_id, mode, folder)` + `_windows_append_cubes`: 需已下载结果文件夹（job.fchk/request.json/summary.json；q 与 controller job 一致、state succeeded、q.cubes none）；用 `cube_plan(q.model_copy(update={"cubes": mode}), section)` 生成 specs，经固定 SSH/scp 到 `D:\MolRelayTests\append-cubes\<jobid>` 跑 cubegen（GAUSS_EXEDIR/SCRDIR），再 scp 回；原文件已存在则不覆盖。`validate_cube(wanted, spec, cube, geometry)` 全过才写 `electronic.json`（appended true，可合并已有 files）。新 action `appendCubes`；Swift 的 case 使用 lastDownload 或 ~/Downloads/MolRelay-<id> 或 NSOpenPanel 选已下载目录，问 Operator 口令并警告不重跑 SCF，完成后 Finder 显示目录。
- 测试：155 tests（新增 tests/test_append_cubes.py 2 项 + test_panel cubes 字段），ruff/mypy；headless Chrome（按钮显隐、选择 frontier 发 {action:appendCubes,id,mode}、成功 hint、cubes density/failed 隐藏）。真实端到端在 bcd 下载目录的临时副本上跑过 density 与 frontier 两种模式（真正 Windows cubegen），validate 通过。
- 部署：build 25 已构建安装并重启（build 24 备份 `/tmp/MolRelay-build24-backup-1798207441.app`，pid 46102，snapshot 43 jobs，9 个 succeeded cubes=none 候选）；本轮 controller 未改。当前队列 cancelled 8 / failed 4 / succeeded 31。
## 2026-12-25 深夜 · LLM 批次解读 v0.7（panel 2.0 build 26）
- 需求：接入大语言模型分析结果，尤其批量；20 步乙二醇批次看不懂。新增 `batch-explain-v1`，不改 controller/worker 契约或 conformer-v1。`molrelay/explain.py`：digest → SYSTEM_PROMPT → OpenAI-compatible chat/completions；`batch explain <fetched-dir> --out` 与 `--digest-only`。
- Digest：coverage（state/scientific counts、gibbs_available、missing）、compact steps（G、delta_g_kj_mol 仅算术参考、imaginary、issues、electronic issues）、完整集合 conformer_v1、incomplete 时 eligible_subset（显式 normal 步骤再调 conformers.summarize，带条件性 note）、reading_guide。Prompt 禁称全局最低、禁把子集当总体、需带 step key、不提自动提交。
- `symmetry_diagnostics`：RDKit connectivity + 元素/连接图原子置换（≤32 原子、≤80 候选、≤256 permutations）、proper-rotation RMSD ≤0.05 Å 且能量差 ≤0.1 kcal → same_structure_suspects/clusters；镜像（z 反射）→ mirror_pairs。仅提示，不进入 conformer-v1 的正式去重/权重。真实乙二醇批次发现大量对称重复（c014/c003/c017 同构，c018 mirror；c007/c016/c020、c010/c011、c001/c009/c012、c002/c006 也同构）→ conformer-v1 默认同序去重的表观权重不能直接物理化。
- 设置：`~/Library/Application Support/MolRelay/llm.json`（0600, endpoint/model）+ Keychain service `local.molrelay.llm.v1` account `molrelay`；`MOLRELAY_LLM_API_KEY` 可覆盖 CLI。已用本机已有 DEEPSEEK_API_KEY 配好：endpoint `https://api.deepseek.com/chat/completions`、model `deepseek-flash`（settings 可换 `deepseek-v4-pro`，测试 65s/更详细）。端点必须 https。只发 digest（约 28–37 KB），不发 raw log / checkpoint / geometry；不写 queue/summary。
- 面板 build 26：batch 折叠栏 `.batch-insight`「解读」按钮 → `batchExplain`（Operator 口令）；`llmSettings`/`llmConfig` 模型设置 dialog；新 `insight.js`（安全 DOM markdown 渲染、20 行步骤表、reading guide、证据 JSON、已保存路径；EN 翻译）；Swift perform 添加 3 个 case；build-panel.sh 拷贝 insight.js；Info.plist 25→26。每个结果 `~/Library/Application Support/MolRelay/analyses/<batch>/<stamp>/digest.json|analysis.json|analysis.md`。
- 真实乙二醇批次 81ea132c87a942ee9a42115e13505076：19 succeeded（16 normal / 3 review c002,c006,c008：仅 density.cube 积分 34.72 vs 34 >1%）、1 failed c013 interrupted。整批 conformer_v1 incomplete，eligible_subset=16 normal complete（15 组；c014 0；c003/c017 +0.0026；c018 +0.0105；c004 +0.4385；下一档 7.86–12.02 kJ）。LLM 解读已生成（deepseek-flash）并保存/对话呈现。
- 验证：164 tests（新增 test_explain.py 8、test_operator_ui.py 1），ruff check、ruff format --check .（80 files，顺手格式化既有 scripts/windows-worker-login.py）、mypy molrelay、compileall；headless Chrome：批次「解读」按钮→batchExplain→dialog 20 行 + 5 段 markdown + 证据 JSON；llmSettings 往返/EN 切换；缺 Key 时 config dialog → 保存 → 自动重发 batchExplain 的 pendingId 流程（无 JS exception）；Swift 编译通过。
- 部署：`scripts/build-panel.sh` 构建 2.0 build 26，备份 `/tmp/MolRelay-build25-backup-1798211934.app`，替换 `~/Applications/MolRelay.app` 并重启（pid 53112；因修复 config-required 自动重试又重构建一次，build 仍 26）；bundle bridge `llmSettings` 回 endpoint/model/key_present=true。真实批次最终解读保存 `~/Library/Application Support/MolRelay/analyses/81ea…/20261225-231955/`（copy 到 `runs/v07-ethylene-glycol-2026-12-25-llm/`），deepseek-flash 3234 chars；结果见对话。
- 真实解读要点：16 normal 的 eligible_subset 最低区 5 组 0–0.4385 kJ/mol，其余 7.86–12.02 kJ/mol；对称性诊断显示 c003/c014/c017 同构、c018 对映（各 ~19.7% 表观权重不可直接当布居），c007/c016/c020、c010/c011、c001/c009/c012 也同构；c002/c006/c008 的 density cube 34.72 e vs 34 e 被 review；c013 interrupted。下一步由人工复核，不自动重算。
- 未做：单任务解读、追问会话、计费；流式已于 build 29 加上；未新开 controller route。
- 初次点击后观察到模型把 batch.state=incomplete 误说成“尚未结束/只是快照”。已在 SYSTEM_PROMPT 第 9 条、READING_GUIDE 和 EN 翻译明确：open 才表示仍有步骤，incomplete 表示已结束但有缺项。已热替换已安装 bundle 的 explain.py/i18n.js 并 ad-hoc re-sign（build 仍 26，进程未重启以不关闭用户弹窗）。
## 2026-12-26 · LLM 解读显示模型思考过程（panel 2.0 build 27）
- 用户希望像 DSH 那样看到解读「思考过程」。DeepSeek API 的 `choices[0].message.reasoning_content` 已实际返回（deepseek-flash），原 `chat_completion` 丢弃了它。
- `explain.chat_completion` 新增 `reasoning_text`（无则为空）；`analyze_digest` 记录 `elapsed_seconds`（time.perf_counter 包住模型调用）并带 reasoning_text；`analysis_markdown` 在有 reasoning 时用 `<details>` 附上。
- 面板：`#insightReasoning` 可折叠 details（summary 「思考过程（模型返回的 reasoning）」，免责声明：API 原文、非本机日志、可能不完整），`#insightReasoningText` 用 textContent；meta 行显示 `模型用时 {n} 秒`；EN 翻译齐全。旧分析无 reasoning 时隐藏该块。
- 实测一次：elapsed 9.12s, reasoning 2324 chars / 636 reasoning tokens, text 3127 chars；提示词 state 语义修正后回答为“已结束但不完整”，不再说尚未结束。代码 164 tests, ruff check/format, mypy, compileall 通过。
- 构建 2.0 build 27（备份 `/tmp/MolRelay-build26-backup-1798253815.app`），已安装 `~/Applications/MolRelay.app` 并重启（pid 31217）。再次点「解读」即可看到 reasoning 折叠块与用时。


## 2026-12-26 11:05 · 「解读」不弹窗：重启 + 捕捉显示错误（panel 2.0 build 28）

- 用户在 build 27 点「解读」后，operator_ui 已成功保存 `20261226-110104`（10.69s、reasoning 3383 字符、正文 2610 字符），但没看到对话框。无 bridge/JS 报错日志；用相同 digest+record 在无头 Chrome 以及独立 WKWebView harness 的 `evaluateJavaScript`、`callAsyncJavaScript` 两条路径均能 `showModal`（open true、reasoning 显示）。
- 怀疑一次 render/JS 异常让 `operation` 卡在 batchExplain（导致之后 send 直接 return）。在 `operatorResult` 的 insight 分支加 try/catch：异常时清 operation/insightPending、在 #receipt 显示红字「解读显示失败：<message>」、setTimeout(render)；避免静默失败。build 28 已构建安装并重启（pid 32280；build27 备份 `/tmp/MolRelay-build27-backup-1798254303.app`）。
- 已重启 App 清掉可能的 JS 状态后让用户重点「解读」；如再失败，顶部会显示错误文本。11:01 的已完成报告仍在 `analyses/81ea…/20261226-110104/analysis.md`。


## 2026-12-26 · 实时显示思考过程（panel 2.0 build 29）

- 用户澄清「窗口没弹出」是指要点击后立刻开窗并实时看思考，不是报告弹窗。实现 build 29 流式：explain.chat_completion_stream（SSE stream:true + stream_options.include_usage，delta.reasoning_content/content；非 SSE 回退全量 JSON）。analyze_digest(on_delta) 兼容旧调用；record 仍带 reasoning_text/elapsed_seconds。
- operator_ui progress 通道：request progress=true 时 main 的 report 兼容旧三参数下载和单 dict；batch_explain 先发 phase=digest（整份 digest），再发按 80ms 合并的 phase=reasoning/text，最后 done(saved)。Swift onProgress 对 batchExplain 走 reply("insightProgress")，download 不变。
- UI：panel.js 点击「解读」→ beginInsightLive(id) 立即 showModal（在 Operator 口令前）；insightProgress 先 render digest stub，再实时展开 #insightReasoning / 更新 #insightText；#insightLive 显示「正在读取…」「模型正在思考…」「模型正在生成解读…」。renderInsight 保留 reasoning open 状态（流结束后不自动收起）；错误/取消/缺 Key 关闭。llmConfig 重试会 beginInsightLive 再 batchExplain。
- 验证：167 tests（新增流式 SSE parser、on_delta 测试、operator_ui progress 测试）；ruff/mypy/compileall OK；Swift 编译通过；headless Chrome 验证 click 即 open、digest 后 20 行、reasoning 实时显示并有 12 字、final 后保持 open，exceptions=[]；真实流式调用首 reasoning 增量 0.49s、共 19.74s，8860 字符 reasoning / 3636 字符正文，usage 14691。
- 构建 29（备份 /tmp/MolRelay-build28-backup-1798254744.app）已安装并重启，pid 33386。build 28 的 try/catch 提示仍保留。未做：单任务解读、追问、计费；未新开 controller route。


## 2026-12-26 · 取消解读（panel 2.0 build 30）

- 需求：流式解读时可取消，停止并清除进程。UI 在流式期间只显示 footer「取消解读」（隐藏关闭/重新解读/模型设置/顶部关闭；Esc 也触发），点击后禁用按钮、live 文案「正在取消解读…」，向专用 WK message handler `cancelExplain` 发 null。
- Swift: `activeAction` + `explainEpoch` + `explainProcess`；cancelExplain 仅 operating && activeAction==batchExplain 时生效：epoch++、finish(["cancelled":true])（→operatorResult→JS 清 insightStream、恢复按钮、关 dialog、#receipt「已取消解读。」）、task.terminate()、1s 后 isRunning 则 SIGKILL。`run` 新增 started 回调；started 若 epoch 已失效即 terminate（覆盖取消先于启动回调的竞态）。progress/completion 都用 epoch guard；取消不调用 _save_explanation，不落半截 analysis。
- 验证：167 tests OK、ruff/check/format、mypy、compileall、swiftc；headless Chrome：点击立即开窗→digest→reasoning→text→final 后点「重新解读」→「取消解读」发消息、live 文字、operatorResult(cancelled) 后 dialog 关闭、operation=null、receipt「已取消解读。」；exceptions=[]。
- 构建 build 30（备份 `/tmp/MolRelay-build29-backup-1798255241.app`），安装并重启 pid 34221。未新开 controller route；取消后需重新点「解读」从头开始（不会延续半截）。


## 2026-12-26 · Windows 中转下载（panel 2.0 build 31）

- 校园网下 MacBook↔Mac mini 走 DERP(nue)、无直连；但 MacBook↔Windows、Windows↔Mac mini 均直连（ping ≈7ms）。用户选“用 Windows 中转”。
- operator_ui 新增 `_windows_relay(origin)` 上下文：固定 `ssh -N -T -oBatchMode=yes -oStrictHostKeyChecking=yes -oConnectTimeout=10 -oExitOnForwardFailure=yes -oServerAliveInterval=15 -J win -L 127.0.0.1:<free>:<mini-tailscale-ip>:8443 mac-mini`；等待 loopback 端口就绪（≤6s）后只在下载期间临时重定向 `socket.getaddrinfo((host,8443))` 到本地端口（TLS SNI/证书仍用原 hostname），finally 恢复并 terminate→wait→kill ssh。`handle` 的 download 分支包在 with 中；就绪时 reply 带 `via:"windows-relay"`，JS 提示「经 Windows 中转」，失败/超时回退原直连；`MOLRELAY_DISABLE_WINDOWS_RELAY=1` 禁用。
- 验证：`_windows_relay` 0.74s 就绪，Client(错误 token).request('/nodes') 得 401（隧道+证书通）；20MiB 经 ssh -J 实测 5.35s (~3.9MB/s)。新增 disable 测试，168 tests/ruff/mypy/compileall OK。build31 已装并重启 pid 35570（backup /tmp/MolRelay-build30-backup-1798256002.app）。
- 另：用户 11:22 发起的 c014 全量下载在原直连路径上于 11:30:21 已完成（`~/Desktop/MolRelay-aabe5c772ff4e48a402aa13729785d9e`，11MB，analysis 已生成）；在切口令时它刚下完。现在后续「下载结果」自动优先走 Windows 中转。


## 2026-12-26 下午 · 精简批次解读版式（panel 2.0 build 32）

- 用户截图要求：删掉蓝色 reading guide 框；正文“一句话结论”改为“结论”；删掉“怎么看这批结果”一节。
- 删除 `panel/index.html` 的 `.insight-guide` 块、`insight.js` 对 `#insightGuide` 的填充/清理、panel.css 的 .insight-guide 样式。digest.reading_guide 仍保留在证据 JSON 里给模型使用（不再显示）。
- SYSTEM_PROMPT 改为四个固定标题：## 结论 / ## 主要发现 / ## 质量与限制 / ## 下一步（删除 ## 怎么看这批结果，## 一句话结论→## 结论）；test_explain 加断言。
- 168 tests、ruff、mypy、compileall；headless 流式 dialog 测试仍过（guide 0）。build 32 安装并重启（backup /tmp/MolRelay-build31-backup-1798274160.app，pid 45372）。旧分析仍是旧格式；重新点「解读」生成新格式。


## 2026-12-26 傍晚 · 新建计算任务输入框与右侧底部对齐（panel 2.0 build 33）

- 用户截图要求：左边输入框始终与右边“计算参数”栏下方平齐、两侧视觉重心一致；内容显示不全时内部滚动。
- panel.css 仅对 #create：`.compose-grid{align-items:stretch}`, `.compose-copy{display:flex;flex-direction:column}`, `#source{flex:1 1 auto;resize:none;overflow-y:auto}`。不再可拖拽改变高度，右列变高时自动填满；输入框内部滚动（80行测试 scrollHeight 1666 > clientHeight 296）。headless: .compose-copy bottom == .compose-side bottom 703.2，source bottom 670.9 与 #settings bottom 673.9 基本齐平（identity 提示在源框下方保持原位置）。无 JS exception。
- 首次 build33 的 build-panel.sh 在 `ssh mac-mini` 取 Tailscale serve 地址时超时失败，脚本接着 rm 旧 app 导致短暂无 app；立即从 /tmp/MolRelay-build32-backup-1798274335.app 恢复并重启。后用临时 PATH ssh wrapper（`exec /usr/bin/ssh -J win "$@"`）重试 build 成功（build_rc 0），校验 bundle 后 cp 安装 build33，pid 45915。教训：安装前必须 test -d 候选并 set -e，build 失败不能 rm 旧 app。
- 168 tests、ruff、mypy、compileall 通过（只改 CSS/Info 无新测试）。

## Panel 2.0 build 34 · Electron Cloud

Use the sibling 电子云可视化 project for Cube rendering. Rebuild its index.html and then
the panel after changing the viewer. The Mac app embeds an offline copy, passes one
local file to a separate WebView and preserves review flags from electronic.json.
Desktop results can include appended cubes even when the original request was cubes=none.

## Panel 2.0 build 35 · Cube-only viewer

The companion build now reads parts/molrelay.html and parts/molrelay.js plus shared
parser and rendering fragments directly. Keep the teaching and crystal interfaces in
the standalone app only. Rebuild the panel to update its embedded viewer.

Build 36 embeds panel.css alongside the Cube viewer. Keep the WebGL canvas full-window with the controls layered above it. Build 37 uses black backgrounds and white text in the viewer only, retaining the panel fonts and square controls.

## Panel 2.0 build 38 · Mac mini refresh

A working SSH queue query took 38 s over DERP. The old 25 s deadline mislabeled
timeouts as unavailable SSH. Use the panel-specific 90 s idle SSH master and a 60 s
query deadline. Keep the last valid queue and its original receipt time in memory
during failures. A language switch must not advance the timestamp.

## 2026-12-26 晚上 · panel 2.0 build 39 · 动效克制

- 用户分享「让 AI 做的动效不廉价的 12 个细节」截图并问哪些能用在面板；审阅后只做两项：批次展开错开出场、减弱动效补全。
- 错开出场：`panel.css` 的 `.batch-group.stagger-steps .batch-steps > .grid:nth-child(-n+6)` 是 50ms ease-out、从 opacity 0 / translateY(4px) 到正常；`panel.js` 只给前 6 个 step 写 `--step-order`（0–5），delay = 0,40,…,200ms，最后于 250ms 结束。`batchNode` 在 toggle 用 `wasOpen` 判断：只有真正从关闭到展开才加 `stagger-steps`；10 秒 snapshot 的 `replaceChildren` 重建已展开组不会重播。关闭时移除 class，重新展开可再次播放。
- `prefers-reduced-motion: reduce`：`*, *::before, *::after` 同时关闭 animation 和 transition（折叠箭头、下载条、呼吸点等）；`dialog[open]` 改为 120ms 纯 opacity 的 `dialog-fade`（不再 translateY）。
- 验证：171 tests OK（新增 `test_panel_motion_stays_restrained`；其余为 build 38 同一工作区），ruff check/format、mypy、compileall 通过。headless Chrome：6 个动画 delay 0–200ms 每 40ms、dur 50ms，全部在 250ms 后 opacity=1；receive 重绘后 0 动画；真实 summary click 无动画关闭，重开又得 6 个；reduce 下动画 keyframes 只有 opacity，chevron/progress transition 0s，breathe none；normal 恢复 rise/.15s/breathe；pageerror=[]。
- build 39 已构建、签名并安装重启：备份 `/tmp/MolRelay-build38-backup-1798289204.app`，旧 pid 55759 → 新 pid 66663。无 controller/worker 契约变更。

## 2026-12-26 晚上（续）· panel 2.0 build 40 · dialog 从触发点展开

- 接 build 39 后继续「从按钮/行展开」这条：dialog 的 rise 入场加 .985→1 轻微缩放，origin 指向点击处或触发控件。
- `panel.js` 在 `HTMLDialogElement.prototype.showModal` 前算 origin：pointerdown 记录点击坐标（5s 内有效），keydown 清掉该点；无指针点时取 `activeElement.closest("button, summary, a")` 的中心（键盘 Enter）。`--dialog-origin-x/y` 是相对 viewport 中心的 px 偏移（dialog 居中），无触发点时 remove 回中心，再调用原生 showModal。`panel.css` 的 dialog 用 `transform-origin: calc(50% + var(...)) x2`，`@keyframes rise` 的 from 由 translateY(8px) 改为 translateY(8px) scale(.985)；reduced motion 仍是 120ms opacity-only dialog-fade，不缩放。
- 验证：171 tests、ruff check/format、mypy、compileall 通过。headless Chrome：点击 #new 后 transform-origin = 点击中心（误差<1px），keyframe 有 scale(0.985)，rise 200ms；键盘 Enter 用 focus 按钮中心；无触发点程序化 showModal 清空变量并回中心；点行打开详情同样锚定；build 39 的 stagger / reduced-motion 断言仍全过；pageerror=[]。
- build 40 已构建、签名、安装并重启：备份 `/tmp/MolRelay-build39-backup-1798289459.app`，旧 pid 66663 → 新 pid 67163。无 controller/worker 契约变更。

## 2026-12-26 · 下一步开发：ChemDraw 优先的科学规划 Agent

- 用户明确要求化学文件由 ChemDraw 生成，而不是由 LLM 生成。以用户确认的结构文件/结构引用为权威来源；LLM 只负责理解研究问题、提出受限计算方案、解释已校验结果和建议下一步，不生成或改写分子文件、坐标、连接关系、立体化学或 Gaussian deck。
- 架构原则：结构确定性、计算确定性、决策智能化。RDKit 和已验证算法负责导入/构象/去重，确定性程序负责数值与科学判据；共享契约、controller/worker 权限和预算不由 LLM 决定。电子态须由用户确认，缺项先询问，不猜测。
- 下一步顺序：可信结构引用与预览失效 → 版本化受限提案契约 → 确定性 deck/批次生成与原生人工授权 → Opt+Freq 和构象科研闭环 → 本地/Windows 实测验收。保留既有手工输入入口，Agent 不用它们静默替换 ChemDraw 来源。私有结构与完整几何默认留在本机，不开放任意命令或自动重启任务。
- 已写入 PRD.md §3、Tech-Spec.md 的计划章节和 docs/ChemDraw-Research-Plan.md §9；仅为路线图，尚未实现 Agent 或更改线上协议。
- 本次整理：面板 build 38–40 已有改动单独提交；本机完整 171 项测试通过（正常权限复测）、Ruff check/format、mypy、compileall 通过，真实本地 screen-v1 乙醇四候选演示成功。未重新部署三机或发起新的 Windows Gaussian 作业。

## 2026-12-26 晚 · 研究规划工作台（panel 2.0 build 41）

- 用户要的自然语言 → LLM 批次流 + 全参数权限落地为 `plan-v1`：`molrelay/agent_plan.py` 给模型完整的 `Quantum` 参数面（task/method/basis/final_basis/solvent/charge/multiplicity/cores/memory_gb/npa/cubes）和批次的 conformers/follow_basis/parallel/label；`options` 直接过现有 `BatchDraft → batch_preview → build_batch → preflight → Quantum`。模型只能发 `{status:ready, plan:{version,label,summary,checks,options,conformers,follow_basis,parallel}}` 或 `needs_input`；未知字段/范围/charge/多重度错误/ts 等都拒绝。模型收到最小结构摘要（分子式、电荷、原子元素计数、立体计数、warnings）不含 SMILES/坐标；对话 ≤24 条且只许 user/assistant。
- New operator actions（无 controller 路由，也不要 passphrase 才能生成预览）`agentStructure` / `agentPlan`，复用 `explain.chat_completion_stream` 的 endpoint/model/Keychain；`agentProgress` 用本地 stdout progress 行流式 reasoning/text。`cancelExplain` 现在也取消 `agentPlan`（epoch + SIGTERM→SIGKILL；不存半截记录）。`answer_plan` 把每次回复存 `~/Library/Application Support/MolRelay/plans/<时间>-<prompt hash>/plan.json`（含 messages、哈希、usage、reasoning、plan、preview；0600）。`agentPlan` 成功返回完整 preview；Swift 把它放进 `batchPreview` 槽，只有用户再勾选并经过原生 Operator 口令才走原有 `batchSubmit`（id 必须匹配）。
- `panel/studio.js` + CSS + index.html：工具栏 `#agentOpen` 「AI 研究规划」进入固定左右双栏 `#studio`；左边任务/批次列表（搜索、折叠）代替弹窗，右边显示从原任务 dialog 搬来的详情/复核/下载等，选中任务只换右栏。原 `#insight` 解读也搬进右栏 `#studioInsight`（可返回原任务）。规划区：确认结构（原生选择 MOL/CDXML、粘贴、SMILES 输入）→ 勾选核对 → textarea → 流式思考/正文 → plan 卡（全参数、8 步逐步骤预览、第一段 deck、checks）→ 勾选「我已核对上述方案、结构和预览」→ 确认提交 → Operator 口令。覆盖/换结构会清空旧 thread 和旧预览，旧 plan 不可提交。
- 验证：182 tests OK（新增 tests/test_agent_plan.py 10 项 + test_panel 双栏静态检查）；ruff check/format、mypy、compileall、swiftc -typecheck 通过。无头 Chrome（stub webkit bridge）：从主账本任务 click → 双栏 task，不弹 dialog；selectDrawing → structure → verified → agentPlan → reasoning/text → result → preview → confirm → batchSubmit id 匹配 → submitted；insight 右栏显示；中英切换；无 page exception。真实 DeepSeek 调用一次（deepseek-flash，乙醇）2.17s 得合法 plan，preview 8 步、max_jobs 8/max_parallel 2，未提交窗口/新作业。
- Build 41：`./scripts/build-panel.sh /tmp/MolRelay-build41.app` 成功（新增 studio.js 到 bundle，Info.plist 41），备份 `/tmp/MolRelay-build40-backup-1798297554.app`，替换 `~/Applications/MolRelay.app` 并重启 pid 78909（旧 67163）。没有改 controller/worker/三机队列；未做 Windows 端到端验收或 §9 的 A1–A5 全套。
- 文档：新增 docs/LLM-Planning.md（plan-v1、process/存储、限制）；README/Tech-Spec/PRD/Deployment/docs/ChemDraw-Research-Plan §9 改记「首个本地切片，未验收全套」。

## 2026-12-26 深夜 · 默认 Codex 式双栏壳（panel 2.0 build 42）

- 用户澄清：打开 app 直接就是双栏，不是进旧总览再点按钮；顶部 MolRelay 标题 + 三主机状态保留但略缩小，下面左列记录、右列默认大模型对话。实现：`studioShow("plan")` 在 studio.js 末尾调用作为启动状态；`body.studio-open` 下 body 为 100vh flex 列：缩小 masthead、三机 device band、隐藏旧 .workspace/.colophon，`.studio` 由 fixed overlay 改为 flex 剩余高度的 1480px 居中 grid；左栏运行台按钮仍可回旧总览（回总览时 workspace 显示、studio hidden）。
- 修复高亮 bug：`studioOpenPlan()` 先 `studioClearSelection()`（selected=null、review hidden、stdio list 重绘），所以点「新研究规划」/「新对话」/打开规划都会让所有任务不高亮；`agentNewThread` 也 clear；任务详情 X 现在回 `plan` 并 clear。任务点击仍高亮选中项。
- 验证：默认加载 studioView=plan、body.studio-open、masthead 75px/device 70px、.workspace none；点击任务 active=1，点新研究规划 active=0、selected null、view plan。无头 Chrome 无异常；test_panel 加默认 plan/selection 断言；182 tests、ruff/format、mypy、compileall、swiftc -typecheck 通过。
- Build 42：`./scripts/build-panel.sh /tmp/MolRelay-build42.app`，签名验证通过，备份 `/tmp/MolRelay-build41-backup-1798298398.app`，替换 `~/Applications/MolRelay.app` 并重启旧 78909 → 新 pid 80176。未改 controller/worker；未改 plan-v1 语义。

## 2026-12-26 深夜续 · panel 2.0 build 43 · 工具栏按钮统一

- 用户截图指出旧运行台工具栏的「AI 研究规划」按钮与旁边不一致：该按钮没被加入 `#new, #newBatch, #recoverAll` 的公共 CSS 组，仍是浏览器默认圆角浅蓝按钮。修复：把 #agentOpen 加入该组并加入 #newBatch:hover/#recoverAll:hover 的 hover 组；computed style 与 newBatch、recoverAll 一致（display flex，padding 9px 14px，1px solid rgb(25,27,30)，border-radius 0，transparent，12.32px/600）。无行为变更。
- 验证 182 tests、ruff/format、mypy、compileall、swiftc；无头 Chrome 确认三者 style 完成一致。直接 ssh timeout 后，用临时 `/tmp/molrelay-sshwrap/ssh`（套 `/usr/bin/ssh -J win`）重跑 build 成功。Build 43 安装：备份 `/tmp/MolRelay-build42-backup-1798298564.app`，旧 pid 80176 → 新 pid 80707。

## 2026-12-26 更深夜 · 结果讨论取代直接详情（panel 2.0 build 44）

- 用户要求：AI 对话台点击记录主要应和 AI 讨论这个结果，不要直接展开详情；详情改为可展开。实现：`studioSelectJob` 选择记录后进入 `studioShow("insight")`（原批次解读视图改为「结果讨论」），调用 `openResultDiscussionForJob(job.id)`。单任务 succeeded → 新 action `jobExplain`；批次步骤且批次有 succeeded → 既有 `batchExplain`（整批 digest）；无成功结果 → `showNoResult`，不发模型。
- `operator_ui.job_explain`：从 `/jobs/{id}` + `/jobs/{id}/result` 的 summary 构造单步 `batch-explain-v1` digest（key=job，budget 1、counts 1、target={kind:job,id}），走 `_explain_digest`（与 batch_explain 共用）。`result_followup`：新 action `resultFollowup`（在需要 controller origin/passphrase 之前处理），校验 digest 版本/batch/steps 与 history（复用 agent_plan.validate_messages，24 条/60000 字），用 `explain.analyze_discussion` + 新 `DISCUSSION_SYSTEM_PROMPT`，再 `_save_explanation` 落盘。后续追问不再要 Operator 口令、不访问 controller。
- UI：`insight.js` 重写为讨论会话（`insightHistory`=初始 assistant + 完成追问；`insightTurns`=用户问题 + 流式答案；`sendInsightFollowup` 发 `resultFollowup`；
  `insightProgress` 分支 reasoning/text；`insightOperatorResult` 处理 jobExplain/resultFollowup；输入框 disabled 直到初始解读完成；`#insightFollowCancel`）。页面新增 `#insightFollowups`、`#insightForm`、`#insightInput`、`#insightSend`、`#insightDiscussionTitle`。任务旧 dialog 内容（header/body/下载/恢复/取消等）在加载时搬进 `#studioInsight` 的 `<details id=insightTaskDetails>`（summary=「任务详情 · 参数 · 下载」，默认关；`#detail` 等原生逻辑不变）；`studioShow("insight")` 会调 details()，`studioTaskOpen` 对 insight 也 true。
- 切换与取消：流式中点另一条记录会把 `studioPendingSelection` 记下、调用 requestCancelInsight 取消当前；轮询等 operation 变 null 后 `studioSelectJob` 新记录。Swift：`case batchExplain, jobExplain` 口令框按 action 文案；`resultFollowup` 不需要口令；`explaining`/`progress`/cancelExplain/explainEpoch 包含 jobExplain 与 resultFollowup。
- 验证：187 tests OK（新增 tests/test_result_discussion.py 5 个：job digest、discussion messages、analyze_discussion 流式、resultFollowup 无需 controller、queued 拒绝）；ruff/format、mypy、compileall、swiftc -typecheck 全通过。无头 Chrome 合成流程：点击单任务 → jobExplain → digest → reasoning/text → 初始解读 → 追问 → resultFollowup → 流式 followup 答案 → 详情折叠默认收起/展开可看；点击批次步骤 → batchExplain；无结果 → 占位且不调模型；流式中点其他任务 → 发 cancelExplain → 取消后自动打开新任务；无 exception。真实 deepseek-flash resultFollowup（现有水单任务 digest + 初始解读，问是否全局最低）3.81s 返回并正确拒绝全局最低结论；usage 1477/793；无 controller 调用。
- Build 44：用 `/tmp/molrelay-sshwrap/ssh -J win` 包装重建 `./scripts/build-panel.sh /tmp/MolRelay-build44.app`，签名/源码比对通过；备份 `/tmp/MolRelay-build43-backup-1798299301.app`；旧 pid 80707 → 新 pid 82211；Info.plist 44。控制端/worker 未改。
- 文档：LLM-Planning.md 增「结果讨论（build 44）」；README/Deployment 说明点击记录进入结果讨论、详情折叠；测试数/证据更新为 187 与真实追问。

## 2026-12-27 凌晨 · 本地结果 + 持久讨论 + 自由 plan-v2（panel 2.0 build 45）

- 用户要求：结果下载到本机后，后续结果讨论默认从已下载路径读取（不再远程下载、不再每次输入 Operator 口令）；聊天记录也保存。新增 `molrelay/local_results.py`：`local-results.json` 记录 job 下载路径/batch/step（batch 另外保存 `/batches/{id}` view 快照）；`discussions/<kind>-<id>.json` 保存 `result-discussion-state-v1`（target,digest,initial,history,turns,saved,local_paths）。`operator_ui.download` 在成功 `work.rename(dest)` 后记录索引（额外 api 调用失败可忽略，不使下载失败）；允许 ~/Downloads、~/Desktop 旧目录按 `MolRelay-<id>` 兜底。
- 新 Operator action `resultOpen`（在 controller 认证/passphrase 前处理，不需要口令）：先读已存 discussion → 否则从本地 summary.json（job）或保存的 batch view + 已下载 summaries 构建 digest → 否则 `{remote_required:true}` 让 JS 退回 `jobExplain/batchExplain` 才弹口令。`result_open` 成功本地 digest 时补 `local_paths` 并存 state。初始 `_explain_digest` → `save_initial`；`result_followup` → `save_followup`，每次追加 turn/history。JS：`startResultDiscussion` 改发 resultOpen（`force:true` 用于重新解读），`insightOperatorResult` 新增 state restore / remote_required 分支，`restoreInsightState` 重建 text/history/turns/local path；新增 `本地结果：{path}` 元信息；Swift 增 resultOpen case（无需口令，progress/explaining/cancel 列表中）。
- 用户第二轮要求：新建批次不再只能换构象，要能自由改溶剂、基组等一切参数。新增 `plan-v2`：顶层 `{version,label,summary,checks,variants,parallel}`；`PlanVariant` 为 name/options/conformers/follow_basis；每个 variant 的 options 是完整独立 Quantum 参数面（可不同溶剂/基组/方法/task/资源等）。`parse_reply` 同时认 plan-v1/v2；`validate_variant_preview` 对每 variant 走 conformers_from_model→build_batch→preflight/Quantum，前缀键 `v1-c001` 等，合并为 `Batch`（≤24 variants，合计步数≤100），复用 batch_summary/deck/qualified_recipe 预览；prompt+capabilities 改 v2 并说明可独立变参数；JS agentPlanCard 新增变体卡片（参数网格、名称、构象数、follow_basis）并保留 v1。
- 验证：192 tests OK（新增 result discussion/local persistence 3 tests + plan-v2 2 tests + download index assert 等）；ruff check/format、mypy、compileall、swiftc -typecheck、node --check 全过。无头 Chrome：点击任务 → resultOpen → state restore（历史/前后追问/本地路径可见，不再调模型）→ 继续 resultFollowup；local digest 响应进入已可用 followup；remote_required → 自动发 jobExplain；plan-v2 变体卡 2 张且分别显示 Water/B3LYP/6-31G(d) 与 Acetonitrile/wB97XD/Def2SVP，无异常。真实 deepseek-flash：plan-v2 一次得到 2 variants (水相 B3LYP... / 乙腈 wB97XD...)，6 步 preview，2.15s；早先 resultFollowup 真实调用仍可用。
- Build 45：`/tmp/molrelay-sshwrap/ssh -J win` 重建 `/tmp/MolRelay-build45.app` 并安装，备份 `/tmp/MolRelay-build44-backup-1798300132.app`，旧 pid 82211 → 新 pid 84967；Info.plist 45。未改 controller/worker 协议；Windows 真实验收仍未做。

## 2026-12-27 上午 · 右侧运行台批次记录 + 一键停止批次（panel 2.0 build 46）

- 用户要求：AI 工作台右侧完整显示运行台一样的批次内容，可折叠，未完成步骤也要在里面；并加一键停止整个批次。实现：index.html 在 insightMeta 后新增 #insightBatchBox（h3「运行台记录」、#insightBatchStop「一键停止批次」、#insightBatchStopHint、#insightBatchDetails 可折叠 + #insightBatchRows）。`panel/insight.js` 的 renderInsightBatchRoster() 从当前 snapshot 的 jobs（含 queue/running；digest.enrich step key fallback）生成和运行台同列（步骤/任务ID/状态/节点/提交/更新）的 48 行 roster，summary 显示 实时计数 +「含未完成步骤」；每次 studioSync / renderInsight / beginInsightLive / showNoResult / relocalize 都会刷新。无成功结果 showNoResult 也看得到 roster。
- 后端：`operator_ui.cancel_batch(api,batch_id)` 读 /batches/{id} → active=waiting|queued|running → POST /batches/{id}/cancel → 删除这些 job 的 preview 回执 → 只对 active 且 worker==win01 的 step 调 _windows_cleanup，聚合 cleanup 返回 {id,state:'cancelled',cancelled_steps,counts,cleanup}；无 active raise PlanError。handle dispatch 加 action `batchCancel`（走原 operator 口令认证、generic error 也加）。Swift main.swift case batchCancel：authorize("一键停止批次") prompt + passphrase 校验（注意 authorize 需 id: label）。JS 点击：operation=batchCancel → 回执显示「已停止批次：取消 N 个未完成步骤。」并就地标记这些 jobs cancelled、setTimeout refresh；失败显示错误。
- 关键修复：resultOpen state 分支没有 setTimeout(render,0) 导致 stop 按钮停在 disabled；在 restore 后加 setTimeout(renderInsightBatchRoster,0) 重启。
- i18n：新增「运行台记录」「一键停止批次」「含未完成步骤」「正在停止批次…」等 10 条英文。CSS：insight-batch-box/grid 行（6 列）等。
- 验证：193 tests OK（新增 test_operator_ui.test_batch_cancel_action_cancels_all_unfinished_steps_and_cleans_win01：2-step batch claim 一步→batchCancel 后 both cancelled、cancelled_steps=2、cleanup 只 called ticket.id、再次调用 PlanError）；ruff/mypy/format/compileall/swiftc OK。无头 Chrome 用真实 48 步 snapshot + saved state：roster 49 行（含表头）、summary `48步·计算中1·待领取37·已回传10·含未完成步骤`、stop 可点→payload `{action:'batchCancel',id}`、模拟成功回执 cancelled_steps=38 → 38 步变 cancelled、stop hidden、提示正常，无异常。没有点真实批次取消（没有改动队列）。
- Build 46：build-panel 到 /tmp/MolRelay-build46.app，备份 /tmp/MolRelay-build45-backup-1798335181.app，旧 pid 12327 → 新 pid 13532，Info.plist 46；docs LLM-Planning/Deployment/Tech-Spec/README/PRD 更新。

## 2026-12-27 下午 · 去掉侧栏渐变 + 单批次任务折叠（panel 2.0 build 47）

- 用户反馈（带截图）：「工作台上面的黑色渐变不要；『单批次任务』也做收回」。定位：`.studio-side` 的 `linear-gradient(180deg, rgba(31,69,201,.07), transparent 34%)` 灰黑渐变，以及 `studioRenderList` 直接把无 batch 的单个任务平铺，没有像运行台那样聚合。
- 修改：`.studio-side` 背景改纯 `var(--paper-2)`；`studioRenderList` 把所有 `!job.batch` 的可见单任务合入 `otherGroup` 的 studio-batch 折叠组（`groups.set(otherGroup, singles)`），沿用 `groupName(otherGroup)="单批次任务"`、chevron 组头和 `{n} 步`。默认折叠；搜索自动展开；选中组内任务自动展开。
- 验证：无头 Chrome 的真实 snapshot（88 jobs、16 个单任务、4 个批次）：初始组顺序 `单批次任务` 第一，`.studio-task`=0（折叠），点组头后=16；`.studio-side` 的 backgroundImage=none；无异常。tests/test_panel.py 增静态断言 `groups.set(otherGroup, singles)` 与移除 gradient。193 tests OK、ruff、mypy、swiftc。
- Build 47：/tmp/MolRelay-build47.app；备份 /tmp/MolRelay-build46-backup-1798349575.app；旧 pid 13532 → 新 pid 20565；Info.plist 47；README/PRD/Tech-Spec/Deployment/ChemDraw-Research-Plan/LLM-Planning 更新。

## 2026-12-27 下午 · 结构导入弹窗替代内联确认块（panel 2.0 build 48）

- 用户截图要求「这一坨东西都不要，在点击新研究规划的时候弹出导入结构的提示框」：去掉 #studioPlanView 内的 .agent-source 大块以及 agentIntroNode 的流程/示例（renderAgentThread 不再插 agent-intro）。
- index.html 新增 #structureDialog：标题「导入结构」，保留原结构导入 IDs（agentPick/agentPaste/agentStructureEmpty/agentStructureCard/agentStructureFacts/agentInspectorSlot/agentVerified/agentSmiles/agentSourceHint），底部 #structureDialogCancel + #structureDialogConfirm（结构存在且已勾选才 enabled）。plan header 加 #agentStructureSummary（「当前结构：C2H6O · 9 个原子」）与 #agentChangeStructure（选择结构/更换结构）。
- studio.js 新增 structureDialog 常量、syncStructureDialog()、agentOpenStructureDialog()；studioShow("plan") 无 agentStructure 时自动弹 dialog（启动默认页会看到导入提示）；#studioNewPlan 重置 thread 后弹 dialog；#agentChangeStructure 打开；#agentVerified change 更新 confirm，确认后关闭并 focus 输入；没有结构/未勾选直接提交改为 composer 提示并弹 dialog。导入仍复用 agentStructure/selectDrawing/pasteDrawing 与 agentApplyStructure（新结构清旧 thread）。
- 无头 Chrome：启动 dialog.open=true，.agent-source 无、.agent-intro 无；取消→点新研究规划→dialog.open=true thread=0；agentPick→selectDrawing；operatorResult 给 CCO → 结构卡显示 confirm disabled；勾 agentVerified → enabled；确认 → dialog 关、summary 正确、button=更换结构；提交发出含 structure 的 agentPlan；无异常。test_panel 加静态断言；193 tests OK。
- 构建时 Mac mini SSH 连续 banner timeout（经 win 跳板也断，直连同样 timeout）。用 /tmp/molrelay-sshwrap-reuse/ssh 对 build-panel 的 Tailscale serve status 探测返回已安装 app 的 controller.txt（URL + ' /'，满足 awk 行），成功 build；后网络恢复无需重试。备份 /tmp/MolRelay-build47-backup-1798350253.app；旧 pid 20565 → 新 pid 22342；Info.plist 48；文档更新。

## 2026-12-27 傍晚 · 删除规划顶栏 + 通知 5 秒渐隐（panel 2.0 build 49→50）

- 用户截图再要求：「RESEARCH PLANNER · PLAN-V1 / AI 研究规划」+ 选择结构/新对话/模型设置整段先不要。build49：从 #studioPlanView 删除整个 header.studio-head（连同 #agentStructureSummary/#agentChangeStructure/#agentNewThread/#agentModelSettings），删掉 JS 里对应 click 和 syncAgentControls 的 disabled 赋值；新对话/换结构统一由左侧「新研究规划」（清 thread → 导入结构 dialog），模型设置仍用 global #llmSettingsOpen。
- 用户随后截图：plan 顶部出现「已取消解读。」长期不消失（来自 resultOpen/batchExplain 被取消后 receipt text，MutationObserver 镜像到 #studioNotice）。build50：在 studio.js observer 加 5s timer → #studioNotice.classList.add('notice-fade')；CSS transition opacity .5s → 500ms 后 hidden、clear timer/fromReceipt；新 receipt 文案 clear timers 重新计；receipt hidden 清 timer。测试：无头 Chrome 写 receipt → notice 立显，5.2s opacity≈0.37/class notice-fade，5.8s hidden；无异常。
- 验证：193 tests OK（test_panel 加 header 已删/无 agent-source/notice-fade 断言）；ruff/mypy/swiftc/node --check 全过。build49 已生成但未安装（用户打断），合并到 build50 安装。
- Build 50：备份 /tmp/MolRelay-build48-backup-1798350471.app，旧 pid 22342 → 新 pid 23087，Info.plist 50，文档更新；PATH 复用 /tmp/molrelay-sshwrap-reuse/ssh 的 pinned controller endpoint（网络仍不可达）。

## 2026-12-27 下午 · 参考 DeepSeek Harness 的会话工作台 + 可选深色（panel 2.0 build 51）

- 用户贴 DSH 截图并确认「1 + 可选深色」：整体骨架照做（会话列表/可切换历史会话、小号标题+标签、主区对话、右侧环境卡）+ 深色主题切换。
- 左侧新增 studio-sessions：localStorage `molrelay.studio.sessions.v1` 保存 `{id,title,created,updated,thread,structure,verified}`（最多30条），`molrelay.studio.active.v1` 存 active；第一条用户目标自动当标题（30字裁剪）；「新研究规划」先 persist 旧会话→studioOpenPlan→agentNewThread→studioCreateNewSession→set tab chat→弹导入结构 dialog；切会话 studioLoadSession 恢复 thread/structure/verified/agentPendingMessage 并重渲染。原任务记录列表保留在「任务记录」标题下。
- 主区顶部：新 #planSessionTitle / #planSessionMeta / #planSessionUsage，3 个 .plan-tab（对话/轨迹/文献库；后两为明确占位，文案诚实写暂无）。#planChatPanel 包 agent-scroll+agentForm；plan-view 改 grid 两列（.plan-main + #studioContext），窄屏容器 <1080 隐藏 context。
- 右侧 #studioContext 环境卡：MolRelay 本地研究规划卡、#agentStructureSummary、#agentChangeStructure（重新接回 dialog）、#contextModel、#contextUsage。syncStructureDialog 文案改 `{formula} · {n} 个原子`，无结构显示「尚未选择结构」。
- 可选深色：masthead #themeToggle（浅色/深色），html[data-theme=dark] 覆盖 CSS vars + board/grid/canvas/claimed 硬浅底；localStorage `molrelay.theme` 持久；relocalizeStudio 调 studioApplyTheme。新增中文/英文翻译；新 i18n 标签全过 test_panel labels<=english。
- 验证：193 tests OK（panel 静态断言改为 context 版 #agentChangeStructure 并加 sessions/tabs/context/theme 断言）；node --check、ruff、mypy、compileall、swiftc 全过。无头 Chrome（临时 profile）：初始 1 空会话 + 3 tabs + context + 自动 dialog → 取消→trace tab 切换→导 CCO→确认→提交「用 CCO 做水相 optfreq」→needs_input 回复（usage 123/model）→ top/session title & context 值正确 → 新研究规划→2 sessions → 切回旧会话 thread=2 → 点 theme→dark body bg rgb(20,21,24) → reload 后 sessions=2/active/title/thread/theme=dark 全在，dialog 不误弹，无异常。
- Build 51：/tmp/MolRelay-build51.app，备份 /tmp/MolRelay-build50-backup-1798351559.app，旧 pid 23087 → 新 pid 24380，Info 51；docs（LLM-Planning 新增节、Deployment、README 文案）更新。

## 2026-12-27 傍晚 · 删除照抄的 tabs 与环境栏（panel 2.0 build 52）

- 用户批评：「你明白什么叫参考吗？没有的东西不需要加啊。『对话/轨迹/文献库』你告诉我这三个是什么？」以及「最右边的环境栏也取消！」。承认：这三个 tab 是照 DSH 截图硬加的（无真实轨迹/文献数据），环境栏也是多余占位。
- build52 删除：整个 .plan-tabs nav / 3 个 data-plan-tab 按钮 / #planTracePanel / #planLibraryPanel；studioPlanTab 变量 + setStudioPlanTab 函数、调用与点击绑定；对应 CSS（plan-tabs/plan-tab/plan-placeholder）；tests 改为 assertNotIn ids。也删 #studioContext 整个 aside（#agentStructureSummary/#agentChangeStructure/#contextModel/#contextUsage）与 context CSS + `#agentChangeStructure` click handler + contextUpdate refs；.plan-view 恢复 flex 单列，`.plan-topbar` padding-bottom 10px。保留：会话列表、会话标题行/用量、可选深色、session persistence。
- 验证：193 tests / ruff / mypy / swiftc / node --check 全过；无头 Chrome 加载 tabs=0、context=false、sessionList=1、theme 按钮在、自动 dialog、无异常。
- Build52：/tmp/MolRelay-build52.app，备份 /tmp/MolRelay-build51-backup-1798353377.app，旧 pid 24380 → 新 pid 26915，Info 52；doc 的 build51 段已改写为 51→52 收窄。

## 2026-12-27 下午 · 新研究规划默认欢迎屏（panel 2.0 build 53）

- 用户贴 DSH「新会话」空白截图：「对于『新研究规划』参考这个界面（默认打开的时候就是这个新建研究规划的界面）」。
- 启动：studioInitSessions 不再恢复 active 会话，找一条 thread 为空的 draft（没有就新建 `studioMakeSession`），清 structure/verified/title=新研究规划、updated=now；仍列历史会话，可点回。加载后默认欢迎屏。
- 新研究规划：不自动弹 dialog；`#studioNewPlan` 保存旧会话→agentNewThread→structure=null/verified=false→studioCreateNewSession（只 make blank，不继承structure）→studioOpenPlan → 欢迎屏。
- Welcome：renderAgentThread 在 agentThread 为空时插入 agentWelcomeNode（.plan-welcome：MolRelay 字标、h2#planWelcomeTitle「新研究规划」、一句说明、#agentWelcomeStructure「导入结构」按钮），并且 #studioPlanView.classList.toggle('is-welcome', welcome)。CSS: is-welcome 隐藏 .plan-topbar；.plan-main flex:1 + justify-content:center 真垂直居中；#planChatPanel flex:0 1 auto / padding-bottom 8vh；.agent-scroll flex:0 auto；.agent-composer width min(48rem) 居中 border+shadow；welcome typography (serif 3.3rem)。修过初次 flex 不居中：给 .plan-main 加 flex:1 1 auto。
- 去掉了 studioShow("plan") 与 #studioNewPlan 的 `if(!agentStructure) agentOpenStructureDialog()` 自动弹；欢迎屏 #agentWelcomeStructure 按钮（或没结构直接发送）才弹 dialog。syncStructureDialog 更新欢迎按钮 导入结构↔更换结构。
- 验证：193 tests、ruff/mypy/swiftc 通过；无头 Chrome（fresh profile）：启动 welcome=true dialog=false topbar display none、按钮文案正确；点按钮弹 dialog；确认 CCO 后 welcome 仍在且按钮=更换结构；发目标→operatorResult needs_input→welcome=false、顶栏显示、title=第一条文本；新研究规划→sessions=2/thread=0/structure=null/dialog=false；reload→仍回空欢迎屏且2会话在；点历史会话→thread=2 welcome=false；无异常。
- Build53：/tmp/MolRelay-build53.app，备份 /tmp/MolRelay-build52-backup-1798353727.app，旧 pid 26915 → 新 pid 27566，Info 53；docs LLM-Planning新增 build53 节/Deployment/README 等更新。

## 2026-12-27 下午 · 删除结果讨论常驻底栏（panel 2.0 build 54）

- 用户截图指出结果讨论最下面的常驻 footer（AI reading · evidence-bound、模型设置、重新解读、关闭）不要。
- build54：从 #studioInsight 删除整个 footer.dialog-actions；同时把 #insightCancel（只在初始流式可见的取消）从 footer 移到 #insightLive 下方，保留取消能力；顶部 #insightClose X、追问 #insightFollowCancel 保留。删除了 insightDone/insightAgain/insightConfig 的 click handler 与 syncInsightButtons 的 hidden 列表（现在只切 insightClose），避免 null 引用。
- 注意编辑时曾把 </dialog> 一起删掉，已立即恢复闭合标签（grep 验证 dialog 数保持）。
- 验证：193 tests OK（test_panel 增加 insightDone/Again/Config/eyebrow 不在、insightCancel/Close 仍在），ruff/mypy/swiftc 全过；无头 Chrome 跑 /tmp/test-batch-roster.mjs（恢复48步旧讨论→roster→停批→模拟回执）无异常。
- Build54：/tmp/MolRelay-build54.app，备份 /tmp/MolRelay-build53-backup-1798354938.app，旧 pid 27566 → 新 pid 30246，Info 54；docs 更新。

## 2026-12-27 下午 · 结果讨论固定追问栏（panel 2.0 build 55）

- 用户截图请求：删「继续与 AI 讨论」字样，把输入这块钱常驻面板下方，上面对话可滚动；补充「不要因为滚动就滑到最下面了（现在就是这样）」。
- HTML restructure：在 dialog#insight 内 wrap #insightScroll.insight-scroll around insightClose/dialog-header/detail-body + #insightFollowups（移到 detail-body 末尾）；原 section.insight-discussion + h3 删除；新建 #insightDock.insight-composer-dock 放原 #insightForm 与原 disclaimer，位于 dialog 直接子元素（scroll 外）。
- CSS：#studioInsight 改 flex column + overflow hidden；#insightScroll flex:1 min-height0 overflow auto + overflow-anchor:none；#insightDock flex:none 固定底部 border-top+shadow；窄屏 dock padding 22px。
- JS：新增 scrollInsightTop() 操作 #insightScroll（原 insightDialog.scrollTop=0 两处替换）。无自动滚动到底（不加）；重新打开 scrollTop=0。修复初版忘了给 insightScroll 闭合 div（dock 曾 inside scroll，computed children 只有 insightScroll）——补一个 </div> 后正确。
- 验证：无头 Chrome restore 48 步旧 state: insightScroll clientH 617 / scrollH4019, dock bottom=900=pane bottom 900; scrollTop0; heading false; scrollTo 600 then dock bottom still900, studioSync后600, reopen0; no exceptions。193 tests（test_panel 加 insightScroll/Dock/heading removed/overflow-anchor assertions）, ruff/mypy/swiftc。
- Build55：/tmp/MolRelay-build55.app，备份 /tmp/MolRelay-build54-backup-1798355255.app，旧 pid 30246 → 新 pid 31121，Info 55；docs 更新。

## 2026-12-27 下午 · 用户气泡右对齐 + 证据详情侧栏（panel 2.0 build 56）

- 用户先发「你好?」气泡截图：要求「用户的话放在右边 用和模型回复类似的对话框」。原 DOM 双层 .insight-turn：外层 .insight-turn 非 flex 导致内层 .insight-turn.user 的 align-self 无效且宽 40rem。改 CSS：.insight-turn display:flex flex-direction:column gap:8px；.insight-turn.user align-self:flex-end width:fit-content margin-left:auto；.insight-question 圆角气泡；.insight-turn.assistant 加 border+bg+border-radius 同风格气泡。无头测 followups 411–1325：user 1267–1325（59宽，右对齐），assistant 左 411–690；已截图确认。
- 随后用户发任务详情/步骤表截图：「这些变成可展开的侧栏」，补「不要放在最上面」。build56：新增 #insightSidebar（绝对定位右侧，默认 hidden）和 #insightSidebarToggle 右侧中部竖排「详情」把手（top50% right0，不是顶端）；sidebar 有自己的关闭按钮。studio.js 启动时把 #insightTaskDetails（原 #insightMeta after）与 #insightBatchBox/.insight-table-wrap/#insightSaved/#insightEvidence 并入 #insightSidebarBody；主 scroll 只留 header、meta、insightText、reasoning、followups。
- setInsightSidebar(open) 控制 hidden/is-sidebar-open/aria-expanded；beginInsightLive 与 showNoResult 关闭侧栏。CSS sidebar width min(30rem,94%)，内部滚动，z-index 7，toggle z-index6 居中。i18n + 详情。
- 验证：无头 Chrome state restore → initial sidebar.hidden true, toggle display flex top=503, taskDetails+insightTable(48 rows)+batchBox in sidebar not main scroll → toggle click → hidden false width480 aria-expanded true toggle display none dock bottom900 → close hidden true; no exceptions. 193 tests（panel 静态加 sidebar assertions），ruff/mypy/swiftc 全过。
- Build56：/tmp/MolRelay-build56.app，备份 /tmp/MolRelay-build55-backup-1798355504.app，旧 pid 31121 → 新 pid 31621，Info 56；docs 更新（含气泡修复）。

## 2026-12-27 下午 · 删掉结果讨论右上角 X + 侧栏追加 cube 排版（panel 2.0 build 57）

- 用户「行 对话栏右上角那个叉删掉吧」：删掉 #studioInsight 内 #insightClose.dialog-close；移除其 onclick 与 syncInsightButtons 的 close hidden 查询；test_panel 改 assertNotIn。Esc 和 view 切换仍可退出。
- 之后用户截图侧栏 appendcubes：文本被挤成约90px窄列，select/button 在右，太丑。build57 同轮：`#insightSidebar #download/#recover/#canceljob/#appendcubes` 改纵向 flex 全宽、padding 14 0 18、border-top line-soft；#appendcubes 改 grid 2 列（download-copy 跨2列；下面 select 100% 宽 + 追加按钮），download/recover/canceljob 的按钮降到文本下方左对齐。这些选择器优先级要带 #insightSidebar 才能盖过 .insight-task-details > div > #x 的 1id+class 规则。
- 验证：193 tests、ruff/mypy/swiftc；无头 Chrome restore 旧 discussion→#insightClose null→sidebar toggle 仍然可用；用 succeeded task daae… 的 details 打开 sidebar：appendcubes display grid, copyWidth 441 (sidebar body 479), select 357, button 76 下一行；截图保存。
- Build57：/tmp/MolRelay-build57.app，备份 /tmp/MolRelay-build56-backup-1798355732.app，旧 pid 31621 → 新 pid 32338，Info 57；docs 更新。

## 2026-12-27 下午 · 删除规划会话列表（panel 2.0 build 58）

- 用户截图「会话 1 / New research plan」疑问这一栏有什么用；解释它是会话历史后确认「删了」。build58 删除整个 .studio-sessions HTML 区（studioSessionList/Count）、CSS .studio-session* 样式、JS session model/save/load/render/restore/create/init 全部函数与 state（STUDIO_SESSIONS_KEY/ACTIVE_KEY, studioSessions, studioActiveSessionId, studioSessionId, studioSessionTitle 等）；启动时清除 localStorage 的 molrelay.studio.sessions.v1 和 .active.v1（保留 language/theme）。
- 保留 studioPlanTitle(thread)=第一条用户消息打头 30 字（前 studioSessionTitle），studioUpdatePlanTopbar 用当前 thread 而非 session。删掉 studioPersistSession 后也顺手重插它原先顺带触发的 topbar 刷新：agentApplyStructure/agentSubmitMessage/agentFinish/finishStudioBatchSubmit 末尾 studioUpdatePlanTopbar()。
- 新研究规划 handler 变 agentNewThread→agentStructure=null→verified=false→studioOpenPlan()。无会话历史，重开回欢迎屏。
- 验证：无头 Chrome fresh：sessionList=null, welcome true, dialog false；预置旧的 2 个 localStorage key 后 reload→都为 null, sessionList 无；设结构 CCO→submit→title 变目标、reply→usage 123 tokens；新研究规划→thread0/structure null/welcome；无异常。193 tests（test_panel assertNotIn studioSessionList/STUDIO_SESSIONS_KEY）、ruff/mypy/swiftc 全过。
- Build58：/tmp/MolRelay-build58.app，备份 /tmp/MolRelay-build57-backup-1798356939.app，旧 pid 32338 → 新 pid 33944，Info 58；docs 更新。

## 2026-12-27 下午-晚 · Windows 双 Worker 均衡调度 + 12 条恢复（panel 2.0 build 59→67）

- 双 Worker 调度（commit 0269614）：win01/win02 各一个登录计划任务、各带 `--dual`、独立数据目录锁。新增 `molrelay/winpair.py`、`/claim/windows-v2` 和 `windows-v2.required` 标记（拒绝旧版高斯领取 426）。同事务限制 16 逻辑 CPU、24 GiB；按 `commit_free_bytes`、peer attempt/private bytes、可用内存、磁盘与同机预算准入。CPU 按能效核组和 SMT 宽度整核拆分，worker 执行前设掩码、结束后还原。旧 v1 路由保留。
- 实机调试：排除最高逻辑 CPU 15 时 g16/link 会在启动后 0xC0000005（1 GB 水也会），把掩码对调则故障换边；改为两端都保留最高 CPU 所在整核。最终 8 线程掩码 win01 [0,1,4,5,8,9,12,14,15]，win02 [2,3,6,7,10,11,13,15]。提交预算只认 `commit_snapshot` 前后两次实测的较小值，不再预支 pagefile 增长。新增 failures.json：连续两次失败，或一次非零退出且日志 0 字节则暂停（成功清空）；`pending.json` 不能删，不得原地重试已领取 attempt。
- 12 条恢复：batch 8b8f34450439416db45915b79e07a913 的 v10-c001..v12-c004（12 GB，engine_failed）按原 step key 为 label 逐条 `/jobs/{id}/recover` 成 one-step batch（新 id：30c4f8c7… v10-c001、876726fb… v10-c002、43fa5748… v10-c003、deac4457… v10-c004、8c801e12… v11-c001、913b18e8… v11-c002、c3b82b65… v11-c003、5ee1a158… v11-c004、213569ba… v12-c001、b0b8e389… v12-c002、d00bd9eb… v12-c003、45e2ed3a… v12-c004）；原 36 条 succeeded 未动。20:45 启动两个 Worker，win01 领到 v10-c001 并在跑，win02 因实测 commit 余量 11.52 GiB 不足而等待（自动串行）。
- 验证：本地 213 tests、ruff、mypy、compileall、node --check 全过；Windows focused 26 tests 过。修正后两个 slot 各跑 12 GB/8 线程 water 都 normal（18.69 s / 18.88 s，非同时）；详见 docs/Windows-Test-Report.md 末节。
- panel 60–67（和这个未提交批次同树）：删装饰英文小字/重复统计，统一首答与追问卡片；工作台是主界面，进入运行台/返回工作台并保留状态，三按钮移到工作台右上；左栏按「今天/昨天/更早」列研究会话（每批一个入口，独立任务各一条），可搜索重命名、显示「已回传 x/y」，点击子任务只换右栏详情不重置讨论/草稿；右栏批次子任务可点；mini 已结束上限 50→200 并补齐跨边界批次的早期步骤，snapshot 保留 step 并把实时优化步单独放 optimization_step。

## 2026-12-27 晚 · build 68：恢复步骤归回原批次会话

- 用户指出恢复的 12 条在左栏是 12 个单独对话，不符合 build 67「每批一个入口」。`panel/studio.js` 新增 studioRecoveryBatch / studioConversationId / studioReplacedJobs / studioConversationMembers / studioConversationKind：job.recovered_from 指向的源 job 属于某批次时，把恢复行归入该批次会话；被恢复的旧 failed 行不进有效成员集（48 步 = 36 原成功 + 12 恢复）。
- studioRenderList 用有效成员分组（搜索含 recovered_from）；studioSelectStep、studioOpenConversation、studioOpenTask、批次解读按钮、renderInsightBatchRoster 全走会话成员；insightBatchStop 改成按活动子批次 id 顺序发 batchCancel（insightBatchCancelQueue、累加 cancelled_steps，最多 6 次）。
- 无头 Chrome（真实 snap）验证：会话 36→24，原批次行「计算中 · 已回传 42/48」，右侧 48 行；点恢复的 v10-c001 子行 selected=child id；模拟全 succeeded 后行「已回传 48/48」、dot=succeeded、停止按钮隐藏；停止模拟发 6 个 batchCancel，提示取消 6 个。
- Build68 安装：/tmp/MolRelay-build68.app，备份 /tmp/MolRelay-build67-backup-1798379899.app，旧 pid 62465 → 新 pid 70355。local 213 tests、ruff、mypy、compileall、node --check 全过（test_panel 断言改新 helper）。

## 2026-12-27 深夜 · build 69：计算记录也按原批次归组，12 条全部成功

- 22:52:49 全部 12 条 recovered 任务 succeeded（后台等待 job 输出 ALL_SUCCEEDED）。
- 用户截图指出「计算记录」仍有 12 个单步批次行、原批次仍是 已回传36·失败12。panel.js render 改用 studioReplacedJobs/liveJobs + studioConversationId：组键 = 会话 id，旧 failed 行剔除，原批组显示 48 个有效步骤；paintSnapshot 用 studioConversationMembers(summary.id) 重算 batchSummary.counts（48 succeeded）；details 的「批次」也显示会话/原批次 id。
- 把 studioRecoveryBatch/studioConversationId/studioReplacedJobs/studioConversationMembers/studioConversationKind 五个 helper 从 studio.js 移到 panel.js（否则 panel.js 初始 refresh→render 在 studio.js 加载前会 ReferenceError）。
- 无头 Chrome（snap5，全成功）：ledger 5 个 batch 组（8b8f/__other/81ea/ca3/365），原组「已回传 48 · 并行上限 4」，展开 48 行且含 v10-c001 恢复 job id、无旧 failed id；tabs 全部 92 / 已结束 92；左栏原会话「已回传 48/48」dot succeeded；搜索 v10-c001 仅原组命中。无异常。
- Build69 安装：/private/tmp/MolRelay-build69.app，备份 /private/tmp/MolRelay-build68-backup-1798383278.app，旧 pid 70355 → 新 pid 74397；装后 UI 与源码逐个 cmp 相同，用安装版无头 Chrome 复跑全成功快照测试通过，无异常。本地 213 tests + ruff/mypy/compileall + node --check 全过。

## 2026-12-27 午夜前 · build 70：结果讨论过期证据自动刷新

- 用户问题：算完后再追问，模型仍依据第一轮打开时的旧 digest（实际保存 state：state open counts succeeded10/running1/queued37，turns 3，最后回答仍说“没有新证据”）。
- controller.batch_view detail 给每个 step 加 recovered_by（追恢复链到最新 child，字段 job_id/state/scientific_status/error/worker/updated/blocked_reason）；不改原 batch 的 counts/state（仍是 36 succeeded 12 failed / incomplete，测试 test_batches 已断言）。已把 controller.py 同步到 Mac mini 并 restart launchctl（hash a078465...），/nodes 401 正常。
- operator_ui 新增 _effective_batch_view：用 recovered_by 替换 step 的 state/scientific/error/worker/updated，重算 counts（48 succeeded）、missing（24 review）、state=incomplete；_batch_digest 公共 builder，batch_explain 也走有效视图；新 result_refresh(api,batch_id) 返回 digest 不调用 LLM，并 local_results.replace_digest。
- local_results.replace_digest；save_followup 现在 state['digest']=digest。Swift 加 resultRefresh 授权提示（“刷新结果证据”，只读最新状态/摘要，不调用模型），加 explaining/progress 列表；JS insightDigestStale() 比对 snapshot state/science vs digest：restore 时先 setFollowHint（旧证据提示）；sendInsightFollowup 发现 stale → send resultRefresh → 收 digest 后 renderInsight + setFollowHint(证据已更新) → 自动继续原问题的 resultFollowup（history 保留）。新增 i18n 3 条。
- 验证：无头 Chrome 用旧 discussion 文件 + snap5：stale true → 输入“现在呢”→ resultRefresh → 收到 fresh digest 后自动 resultFollowup，digest count 48；stale after false。用真实 controller probe 结果在本地 _batch_digest 校验：counts 48 succeeded，coverage missing 24 review，v10-c001 replacement job 30c4f8c7 且 normal，gibbs_available 24。已 local_results.replace_digest 替换本地旧 state（备份 /private/tmp/discussion-8b8f-before-refresh.json）→ turns3 保留。
- 新增测试 test_recovered_batch_evidence_refreshes_from_effective_view + test_recovered_step_exposes_replacement_state_for_digest；full suite 215 tests 全过，ruff/format/mypy/compileall/node --check 全过。
- Build70：panel/Info.plist 70，装后旧 pid 74397 → 新 pid 75789，备份 /private/tmp/MolRelay-build69-backup-1798383961.app；安装版无头测试：新 state stale=false 直接 resultFollowup（digest count 48），旧 state stale=true → resultRefresh → resultFollowup，无异常。controller hash 560e894f… 已部署重启。清理 refresh-probe LaunchAgent 与 /private/tmp 临时 code。

## 2026-12-27 23:12 · build 71：模型仍复述旧状态 → 每题前加 system 提醒

- 用户说四硝基苯胺「也没恢复」。查 23:09:37 的 turn「继续？」：prompt_sha 证明它发送的确是 fresh digest（48 succeeded），digest_sha 一致；但模型 reasoning 说“仍无新证据”，回答照旧 open 10/1/37。旧 assistant 历史太强，system prompt 第7条不够。
- 修：explain.build_discussion_messages(digest, history, refreshed=False) 支持 refreshed；在最后一条 user 前插 system：“注意：本轮 <evidence> 已经刷新为最新队列快照。batch.state=… counts=… scientific_counts=… 此前历史… 都已过期…”；operator_ui.result_followup 所有追问都按 refreshed=True（不再依赖前端标志）；JS 的 insightEvidenceRefreshed 仍传但服务端忽略。用同一 state 真实调 deepseek-flash 验证：返回“旧描述已过期，48 succeeded，24 normal/24 review，state incomplete”。
- 216 tests OK、ruff/mypy/compileall 全过；Build71 安装：/private/tmp/MolRelay-build71.app，备份 /private/tmp/MolRelay-build70-backup-1798384588.app，旧 pid 75789 → 新 pid 76893，Info 71；装后 UI 与源码 cmp 一致。

## 2026-12-27 23:25 · build 72：讨论提示词改为精简、先答问题

- 用户说回复「防御性太强」「精简一点 问什么答什么」。重写 DISCUSSION_SYSTEM_PROMPT：允许在用户要排序时给「探索性排序（非 conformer_v1 正式结果）」，按同溶剂组内 delta_g_kj_mol 排，不跨溶剂混排；保留科学状态规则但不反复免责声明；先结论、限制一次、不说教。
- 实际用新提示词（+ refreshed reminder）调 deepseek-flash：用户问「溶剂致变色有什么作用」得到直接的分节回答，说明缺少激发能并列出可用的基态数据。
- Build72 Info 72；216 tests/ruff/mypy/compileall OK。安装 /private/tmp/MolRelay-build72.app，备份 /private/tmp/MolRelay-build71-backup-1798385187.app，旧 pid 76893 → 新 pid 77733。

## 2026-12-28 · build 77：按钮归位，对话流式贴底与「回到底端」

- 用户截图要求删掉工作台右上角的三按钮（`.studio-actions`）。一键恢复 `#recoverAll` 放回运行台 `.workspace .toolbar`（搜索与「返回工作台」之间）；新增研究批次 `#newBatch` 与新建计算任务 `#new` 放到左栏「新研究规划」正下方的 `.studio-new-actions`（同为描边按钮，不再用 #new 的黑底）。删掉相关 `.studio-actions` CSS；窄屏首行 18rem→24rem 给左栏按钮留高度。
- 规则/结果讨论两处对话：`#agentToBottom` / `#insightToBottom` 是 composer 上方的圆形下箭头（`.chat-to-bottom`，aria/title「回到底端」/“Back to bottom”）。`chatScrollState` + `chatAtBottom` / `chatRefreshBottom` / `chatSyncBottom` / `chatStickBottom` 用 scroll 事件与 ResizeObserver 维护贴底：初始解读的 digest/reasoning/text、追问流式和完成都保持 scrollTop=scrollHeight；用户上滚则 stick=false，不抢滚动并显示按钮，点击回到底端并恢复跟随。`renderInsight` 新 `{keepBottom:true}` 选项，成功/完成路径不再被 `scrollInsightTop()` 拉回顶部。
- 验证：219 tests OK、ruff check/format、mypy、compileall、node --check 全过；无头 Chrome 用 48 步快照与已存 discussion：位置/按钮显示、流式贴底、上滚显示、点击回底、英文 aria 均通过，无异常。
- Build77 安装：`/private/tmp/molrelay77.djJISj/MolRelay.app` → `~/Applications/MolRelay.app`，备份 `/private/tmp/MolRelay-build76-backup-1798437306.app`，旧 pid 23076 → 新 pid 25072，Info 77；装后 UI cmp 一致并用安装版无头 Chrome 复验。

## 2026-12-28 · build 79：检索活动流与检索上下文修正

- build 78 的只读检索新增活动事件：`log_tools.Session.activity` 把 round / tool / file / done
  同时作为 `phase=retrieval` 进度发送给面板并存入 `retrieval.events`（tool 带 `describe_call` 的简短
  detail）；build 79 在初始答案 `#insightActivity` 和每条追问的 assistant 气泡里流式画出「思考 ·
  第 n 轮检索规划」「搜索日志 · …」「读取文件 · …」时间线，summary 显示调用数和文件数；旧记录
  无 events 时从 trace/sources 回退重建。
- `GUIDE` 明确 `<retrieval>` 是模型本轮主动调用只读工具取得的结果，并说明仅能读当前任务/批次的成功回传文件；
  修复模型在“你能否自由读取文件”时否认自己可检索。4 轮 planner 轮数自然用尽也设 notice
  「达到本轮检索轮数上限，结果可能不完整。」（for…else），不再只在时间/字符/12 次调用上限时提示。
- 验证：unittest、ruff check/format、mypy、compileall、node --check；无头 Chrome 1240×850：旧 state 回退、
  修改 events 恢复、初始 retrieval→reasoning→text→operatorResult、追问 events 与行数断言、无异常，截图
  `/private/tmp/molrelay78-activity.png`（合成，不是实机）。
- Build79 安装：`/private/tmp/molrelay79.6QPyO1/MolRelay.app` → `~/Applications/MolRelay.app`，备份
  `/private/tmp/MolRelay-build78-backup-1798441773.app`，旧 pid 28053 → 新 pid 32136，Info 79；
  安装版与构建/源文件 cmp 一致，codesign verify 通过。

## 2026-12-28 · build 80：检索过程并入思考过程，删除证据来源块

- 用户要求「检索过程」并入「思考过程」，格式向检索过程对齐，标题仍为「思考过程」，并删掉下面的
  「证据来源」。`#insightActivity` 移进 `#insightReasoning`；不再创建 details.insight-activity 和
  「检索过程 · n 次调用」summary，改为「思考过程」内直接呈现同一组 row 列表 + 计数行 + 用 row 呈现
  的 reasoning（`◇ 思考 · <pre>`）；`updateThinking` 在 block 有活动时保持可见与展开（hash 判
  hasActivity），跟随 reasoning 的流式预览仍保留给无活动块。
- `renderAnswerSources` 不再被 insight 调用：`#insightSources` 和追问 `.answer-sources` 全删，
  正文 [G1] 留在文本中。audit notice 改由 `renderInsightActivity(host, events, notice)` 放在
  该块末尾；轮数/预算的 notice 文案仍显示。`sendInsightFollowup` 的 turn `reasoningOpen` 初始
  改 null，最终有 activity 时默认展开。i18n 加 `{calls} 次调用 · {files} 个文件`。
- 验证：227 tests、ruff check/format、mypy、compileall、node --check 通过；无头 Chrome 1240×850
  覆盖 restore 后的合并块（row 5+thinking 1）、初始流式（digest→round→tool→file→reasoning→text→
  operatorResult）、追问流式、notices、无 `.answer-sources/.answer-evidence`、无 JS 异常；截图
  `/private/tmp/molrelay79-merged.png`。
- Build80 安装：先 `/private/tmp/molrelay80.mkHb40`（pid 33663），补 notice-only 默认展开后重建为
  `/private/tmp/molrelay80b.DaItVa/MolRelay.app` → `~/Applications/MolRelay.app`，备份
  `/private/tmp/MolRelay-build79-backup-1798442708.app`，最终 pid 33792，Info 80；
  安装版与源文件 cmp 一致，codesign verify 通过。

## 2026-12-28 · build 81：取消固定检索上限，由模型决定停止

- 用户反对按 4 轮/12 次/24k 字符等固定额度停止：「重复检索应该是模型问题，不应设限制，否则可能查不够」。
  `molrelay/log_tools.py` 删 `ROUNDS/CALLS/BUDGET`、`Session.remaining/deadline`、64 文件/80 摘录上限；
  `while True` 只在模型没有 tool_calls（DONE）或协议错误时结束。`PLAN` 明说没有固定 quota，由模型决定何时足够。
  保留 128 MB 单文件、单请求超时与单次 excerpt 窗口；截断/错误 notice 保留。
- 验证：test_hard_stop_on_repeated_calls 改为 5 轮 tool call 后 DONE → 6 次请求、notice 空、trace 5；
  test_search_and_offsets 不再依赖 remaining；227 tests、ruff check/format、mypy、compileall 全过。
- Build81 安装：`/private/tmp/molrelay81.rJlU4m/MolRelay.app` → `~/Applications/MolRelay.app`，备份
  `/private/tmp/MolRelay-build80-backup-1798443796.app`，旧 pid 33792 → 新 pid 35449，Info 81；
  安装版 log_tools.py 与源码 cmp 一致，codesign verify 通过。

## 2026-12-28 · build 82：按根因修证据选择与绘图契约

- 用户指出不能只对「排名」这个任务打补丁。根因一：`discussion.select_evidence` 的 views 过滤
  （`views==["thermochemistry"]` 删 TD、`views==["transitions"]` 删 optfreq）让一个关键词决定
  整行数据是否存在；改为 views 只增重字段，所有 step 的紧凑行（含 strongest_transition/state）
  始终保留，总是附 strongest_by_condition；显式 step key 过滤仍保留。
- 根因二：渲染器只认单列 `[[plot:(bar|line):N]]`，模型自然写多列 `[[plot:bar:2,3,4,5,6]]` 后
  变成字面段落还自称已渲染。build 82 支持逗号多列分组柱/多系列折线（缺失 NaN 跳柱不补零、图例、
  颜色），OUTPUT_GUIDE 补语法；旧信息也能补画。
- 根因三：旧轮「未取到」被沿用；每轮 evidence 加 selection_note，DISCUSSION_SYSTEM_PROMPT 说明
  每轮重新选择、不得沿用旧缺失说法；态编号必须取 strongest_transition.state。
- 验证：test_transition_lookup_and_free_energy_references 增「排名」仍得 3 个 TD 行+strongest_by_condition；
  prompt 断言 selection_note；无头 Chrome 真实 state 的 [[plot:bar:2,3,4,5,6]] 渲染为 5 系列（18 柱、
  5 图例）无异常；227 tests、ruff、mypy、compileall、node --check 全过。
- Build82 安装：`/private/tmp/molrelay82.31aPMm/MolRelay.app` → `~/Applications/MolRelay.app`，备份
  `/private/tmp/MolRelay-build81-backup-1798445737.app`，旧 pid 35449 → 新 pid 39067，Info 82；
  安装版三文件与源码 cmp 一致，codesign verify 通过。
