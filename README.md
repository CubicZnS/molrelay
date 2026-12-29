# MolRelay

## Result discussions (panel build 89)

A research request can specify varying factors, fixed controls, strata and
sample identifiers. Mixed controls prevent pooling within a group. Separate
questions can return checked results alongside unresolved requests.
Open 核算依据 → 按指标复核 to record a reason for acknowledging or excluding
one measurement for one operation. Recalculate after review. Changes to the
underlying evidence invalidate the review. Original quality flags remain
visible. Without a verified roster, observed counts do not imply completeness.
See [the synthetic evaluation](docs/Research-Agent-Evaluation.md).

Research discussions record a publication mode for each new model-path
answer. Exact roster counts and supported single-sample readings run locally.
For a checked analysis the writer can request a chart but cannot add arbitrary
conclusions or calculations. If a conflict remains without a checked result,
the panel shows local evidence status, affected samples and proposed checks.
Free-form discussion still requires human review. Select 参考条件组合 in
the analysis editor to split rows by their reference conditions.

New local analyses have editable tables and charts. Use the inline controls or
short commands such as “合并”, “分组”, “换成绿色”, “降序” and “撤销”. Select a
chart when several are present. Display changes reuse the same result.
Open 更改数据与分析 to change samples, metrics, grouping or units and run a
new local analysis. The data table remains available when drawing fails.
Legacy Markdown retains its original viewer. A render receipt describes the
observed display only. The selected current view can accompany a model follow-up.

Open 研究记录 in the discussion sidebar to inspect local findings, unresolved
checks, hypotheses and revisions. Edit the goal, manual review, open questions
or preferences in 研究背景. Clearing a preference withdraws it. A correction
is recorded as a user opinion. Recalculate an outdated analysis locally from
its saved request without starting a new Gaussian job. Older discussions seed
this view from user notes only. The panel never promotes past prose to facts.
Current research context travels to the configured model with the question.
Versioned state and verified excerpt caches stay under the settings directory.

The read-only planner can request a local research-v1 analysis. Rankings,
summaries, conversions, paired differences, correlations, regression and
leave-one-out diagnostics use typed operations over fields in the current
digest. The report shows its sample scope and exclusions. Expand 核算依据
to inspect per-step fields. Legacy records without a manifest show an
unknown total. Source conflicts and incompatible units limit derived claims.
The model chooses the operation. Ordinary prose outside this path is not
a verified calculation. See [evaluation](docs/Research-Agent-Evaluation.md)
and the [upgrade plan](docs/superpowers/plans/2026-12-28-research-agent.md).

When evidence conflicts with a conclusion, the answer opens once with the
conflict and how to distinguish it. Next-step suggestions are ranked by the
smallest useful action: reuse existing evidence, then reread delivered files
or reanalyse locally, and only then consider a new calculation. Each says
which hypothesis it would distinguish, what data it needs, how the judgement
would change and whether the current software supports it. It is a proposal,
never a queued or completed job. Display-only edits keep their status labels
without repeating the caveat; greetings and simple questions stay short.

Save a goal, hypothesis, manual review and open questions for the
current job or batch. Follow-ups use those notes and matching result fields
with the configured model. Refreshing evidence archives earlier answers locally.
Manual notes never change the scientific status or the queue.

In the desktop panel, the configured model can request excerpts of delivered
results for the current job or batch. Initial reading and follow-ups use the
same read-only tools. The panel uses the existing authenticated mac-mini SSH
connection for remote evidence. No Operator prompt is needed for those reads.
The endpoint receives the question, research context, selected result fields
and retrieved excerpts. Excerpt text and line ranges remain in the saved record.
Binary checkpoints are represented by formatted checkpoint files when available.
See [read-only retrieval](Tech-Spec.md#read-only-retrieval) for limits.

While a reading runs, its retrieval rounds, tool lookups, file reads and the
model's reasoning share one expanded 「思考过程」 block. The separate 证据来源 list
is no longer displayed. The same events stay with the saved answer and can be
reopened later. Retrieval stops on planner completion or two consecutive
rounds without progress. New pages can continue without a fixed round cap. Compact per-step facts stay in
every evidence view; grouped bar chart markers accept comma-separated columns.

Press Enter to send and Shift+Enter to insert a newline in both chats.
During reasoning the collapsed preview follows the last four lines.
The model is prompted to choose equations, tables and charts when useful.
New and saved answers render KaTeX formulas and Markdown tables locally.
For tables of 2–60 rows, choose a numeric column to plot against the first
column. Bar charts use categories. Line charts require increasing numeric
x values. The model can request an inline chart after a table with
`[[plot:bar:2]]` or `[[plot:line:2]]` (one-based y column).
Charts use the displayed values without fetching remote images. While either chat streams, the newest line stays in view. Scrolling away shows a round down-arrow button above the composer to return to the bottom. The workspace top action bar is gone: 一键恢复 is back in the run-ledger toolbar, and 新建研究批次 / 新建计算任务 sit below 新研究规划 in the sidebar.

## Windows dual Worker support (opt-in)

Panel build 59 distinguishes the batch parallel limit from the two Windows
slots. The panel observes attempts and heartbeats separately. Starting the
panel, refreshing it or recovering jobs never launches win02. Recovery can
still start the existing win01 logon task.

The controller must support [guarded Windows claims](Tech-Spec.md#opt-in-windows-pair)
before a dual-mode trial. The Gaussian CLI and Windows login launcher accept
`--dual` for **one** explicitly named slot per process. Use distinct names
`win01` and `win02` on the same workstation. The secondary requires the flag.
The deployed controller requires `--dual` on both slots. Use the
[balanced claim protocol](Tech-Spec.md#balanced-windows-claims) to check both
available RAM and Windows commit headroom. Both masks retain the highest
logical CPU's core, so the two slots overlap there; on the tested host an
eight-thread request gets nine logical CPUs on win01 and eight on win02.
A partition narrower than the requested thread count retains the OS mask.
Do not replace the deployed tasks with the legacy single-worker installer.
On the deployed workstation, the separate `MolRelay Gaussian Worker win02`
task starts at the same user's interactive Windows logon as win01. Both tasks
ignore duplicate starts. A reboot requires a user sign-in before either runs.

A batch must allow at least two independent steps. Two requests for 8 threads
and 12 GB each can fit if the live checks pass. Two 16 GB requests cannot
overlap within the 24 GiB budget, even when the batch limit is four. Existing
requests are never resized. Admission uses only measured commit headroom;
projected pagefile growth is never counted. A slot pauses after a zero-log
startup crash or two consecutive failed jobs until its failures.json is
archived. An isolated Windows water pair was verified on 2026-12-27; one
12 GB pair trial failed mid-run and led to these launch and admission
corrections. Full-load
throughput and long-running recovery still require measurement. See [validation](docs/Windows-Test-Report.md#dual-worker-local-validation).

## MacBook 运行面板

Open `~/Applications/MolRelay.app` (panel 2.0) to monitor the existing three-host setup,
preview a Gaussian job, submit it and download verified results.
Use ChemDraw → Edit → Copy As → SMILES or import a single MOL / restricted CDXML.
Inspect the synchronized 2D and 3D views, confirm the deck and review individual
Gaussian sections after download. See [examples](examples/chemdraw) and
[qualification limits](docs/M2-Validation.md).

In a completed task, download the result or append cubes, then click **电子密度**, **HOMO** or
**LUMO** under **电子云可视化**. The offline viewer opens the selected file directly. Use
**选择结果目录** for an older download outside Desktop or Downloads. See
[Electron Cloud integration](docs/Electronic-Structure.md#electron-cloud).

For a first installation on the MacBook run `./scripts/build-panel.sh` after `./scripts/setup.sh`.
The script needs Swift, RDKit in the default local Python environment, and
the configured `mac-mini` SSH alias to pin the existing Tailscale Serve HTTPS origin.
To include the viewer, keep [Electron Cloud](https://github.com/CubicZnS/electron-cloud)
in the sibling directory `电子云可视化` or set `MOLRELAY_ELECTRON_CLOUD` to its absolute
path. Use a checkout with `tools/build-molrelay.mjs` and run `node tools/build.mjs` there
after editing fragments. The viewer build uses Node.js and npm. Without the sibling or
an explicit path, the panel builds without the viewer.
The panel build extracts a local CAS index from a digest-checked chemicals 1.5.2 wheel
(downloaded from PyPI or supplied via an absolute `MOLRELAY_CATALOG_WHEEL` path).
For an update, build into a temporary directory, quit MolRelay and replace the existing
`~/Applications/MolRelay.app` with the verified bundle.
See [panel instructions and status meanings](docs/Deployment.md#本机运行面板).

[中文上手与三机部署](docs/Deployment.md) · [Windows 节点搭建](docs/Windows-Setup.md) · [16W 集成](docs/Gaussian16W-Integration.md) · [Windows 实机测试报告](docs/Windows-Test-Report.md) · [Acceptance](docs/Acceptance.md) · [Research notes](docs/Research.md) · [Aspirin example](examples/aspirin/report.md) · [CI](https://github.com/CubicZnS/molrelay/actions)

## Gaussian first · v0.6

[中文 Gaussian 操作指南](docs/Gaussian.md) · [电子结构文件](docs/Electronic-Structure.md) · [构象自由能与布居](docs/M4-Conformers.md) · [74-file validation](validation/README.md) · [Development plan](PRD.md)

Prepare reviewed Gaussian inputs, analyze existing logs and hand off files through a private queue. This workflow performs no MMFF minimization. The licensed quantum engine runs only on a separately qualified host. For an existing checkout refresh dependencies with `./scripts/setup.sh` on macOS or `scripts\setup.cmd` on Windows.

**v0.3 adds Windows Gaussian 16W execution, qualified on a real licensed workstation.** `python -m molrelay worker --engine gaussian-v1 --url URL --name win01` (or `scripts\gaussian-worker.cmd URL`) claims a reviewed `gaussian-v1` job, writes an isolated run, starts `g16.exe` directly in files mode, streams structured progress, parses, runs `formchk`, uploads `.log/.chk/.fchk` and finishes. A delayed/locked-screen water Opt+Freq, a manual-vs-automatic comparison, recovery after interrupted upload and lost finish acknowledgement, and methane/ethanol/SMD/refinement/checkpoint tests all passed. See [Windows-Test-Report.md](docs/Windows-Test-Report.md) and [Gaussian16W-Integration.md](docs/Gaussian16W-Integration.md).

**v0.4 adds research batches (ChemDraw plan M3).** An operator can build one `batch-v1` dependency graph from selected SDF records or ETKDGv3 conformers, with a `max_jobs`/`max_parallel` budget. A waiting step is released only after its dependencies succeed with a normal scientific check; a reviewed or failed dependency blocks its dependants while independent branches continue. `geometry_from` carries a source-verified final geometry into a fixed follow-up single point; cancel and controller restart keep durable state. See [M3 batch](docs/M3-Batch.md). Panel 2.0 (build 11) adds 「新建研究批次」: SMILES conformers or multi-record SDF → local preview → Operator-authorized submit; the queue detail shows batch and step. Batch wait/fetch/cancel remain CLI. The three-host production HTTPS path completed one water Opt+Freq → geometry-derived SP batch with all six artifact digests verified.

**v0.5 adds optional electron-density and HOMO/LUMO cube files (ChemDraw plan §4.2, files only).** Set `cubes` to `density`, `frontier` or `density+frontier` in a reviewed gaussian-v1 request (CLI `--cubes`, or the panel’s 电子结构文件 selector in panel 2.0 build 12). After formchk the worker runs fixed `cubegen.exe` commands on `job.fchk`; the raw cube files use the fixed-name chunk channel, and a new `electronic-v1` claim capability keeps them away from workers that cannot produce them. Analysis keeps all printed orbital levels, frontier orbital numbers, `electron_count` and `step-N.orbitals.csv`, and checks orbital counts, density integrals and orbital normalization. **Windows 16W validation passed on 2026-12-24:** a water SP with `cubes="density+frontier"` completed normal with 80³ grid (density integral 9.9388 e; HOMO/LUMO norm 0.99999/0.99915) after switching from cubegen's frozen-core `density=scf` to `FDensity=SCF`. See [Electronic-Structure.md](docs/Electronic-Structure.md).

**v0.6 adds the first M4 workflow: conformer relative free energy and Boltzmann weights (`conformer-v1`).** After `batch fetch`, run `batch conformers <fetched-dir> --out <new-dir>` to get a JSON summary, coverage/ranking CSVs and a report. It requires complete optfreq candidates at one level, validates G/zero imaginary modes/same conditions, groups duplicate minima by proper-rotation RMSD and energy, and computes ΔG and weights with explicitly declared degeneracy (`g=1` by default). Incomplete or not-comparable sets produce no population. Validated on a real two-conformer ethanol OptFreq batch (both normal, complete); synthetic tests cover the failure branches. See [M4-Conformers.md](docs/M4-Conformers.md).

**v0.7 adds optional grounded LLM batch reading (`batch-explain-v1`).** A batch's ledger bar has a 「解读」 button: the local panel reads the delivered `summary.json` files, builds a deterministic evidence digest (coverage, step issues, conformer-v1, an explicitly conditional eligible-subset view, and heuristic same-structure/mirror diagnostics) and asks an OpenAI-compatible chat-completions endpoint to explain it in Chinese. The model never changes numbers, queue state or result files. The answer is shown with its evidence and saved under `~/Library/Application Support/MolRelay/analyses/`. A 「模型设置」 dialog stores the endpoint/model locally and the API key in the macOS login Keychain; the default is DeepSeek `deepseek-flash`. Build 27 additionally shows the provider's `reasoning_content` in a collapsed 「思考过程」 block and its elapsed time; the same text is saved in the analysis record (providers without reasoning hide the block). Build 29 opens the reading dialog immediately on click and streams the model's reasoning and answer incrementally (SSE via the local bridge), then replaces them with the final rendered record. Build 30 adds a 「取消解读」 button during streaming: it terminates the local bridge process (SIGTERM, then SIGKILL fallback), invalidates queued progress, closes the dialog and saves no partial analysis. Build 31 sends 「下载结果」 through an SSH jump via the Windows node (direct 7 ms path) with automatic direct fallback, and reports via=windows-relay. CLI: `python -m molrelay batch explain <fetched-dir> --out <new-dir>` (add `--digest-only` to build the evidence without a model call). No controller or worker contract change. See [LLM-Analysis.md](docs/LLM-Analysis.md).

**ChemDraw-first scientific planner — first local slice (plan-v1/v2, panel 2.0 build 58).** The app opens directly into a DSH-inspired session workbench: a compact MolRelay masthead and the three-host state band sit above a left sidebar with the 「新研究规划」 button above the task records. The planner has a small title row and an optional dark theme; clicking a record opens an evidence-bound AI discussion of that result with follow-up questions, while task parameters/details/downloads live in a collapsed fold. Selecting another task no longer means closing a dialog. 「新研究规划」 saves the previous session, clears any selected task, starts a fresh saved session and opens the 导入结构 dialog. A 深色/浅色 toggle in the masthead switches the optional dark theme. The old run-ledger overview stays behind the sidebar's 「运行台」 button. After confirming a ChemDraw structure (MOL/CDXML or SMILES), natural language is sent to the configured LLM. It streams reasoning and a strict `plan-v1` JSON proposal using the same full task-parameter surface as manual batch creation; local code validates it through `BatchDraft` / `batch_preview`, shows the exact batch and deck preview, and only an explicit tick plus the native Operator passphrase reaches the existing `batchSubmit`. The model cannot supply structures, coordinates, paths, commands or routes. Records are saved under `~/Library/Application Support/MolRelay/plans/`. Discussion history and local-result references live under `~/Library/Application Support/MolRelay/discussions/` and `local-results.json`; after a download, later discussions reuse the downloaded folder without another controller fetch or Operator prompt. The planner can also emit `plan-v2` variants that vary every task parameter (solvent, basis, method, task, resources) independently. See [LLM-Planning.md](docs/LLM-Planning.md). This is not the full §9 milestone: Windows end-to-end qualification is pending.

**Panel 2.0** is a complete visual rewrite: a warm-paper, editorial run ledger with a large serif masthead, three device instruments, a single keyboard-searchable ledger and a rebuilt dialog system. It keeps the same local-only preview, structure viewer, batch preview, Operator authorization, download and review behaviour.

**Panel 2.0 build 13** adds a 中文 / EN switch in the masthead (saved in the app's UserDefaults and applied to WebKit plus native prompts) and bundles KaTeX 0.19.1 locally to typeset chemical formulas, charge superscripts and the density/orbital integral checks. The local CSP allows the bundled stylesheet/fonts only; no network or new endpoint is added. See [Deployment](docs/Deployment.md#本机运行面板).

**Panel 2.0 build 14** rebuilds 新建研究批次 with the same two-column tabs, structure viewer, settings, deck and confirmation flow as 新建计算任务. ChemDraw CDXML/MOL (file chooser, paste or drop) joins SMILES and multi-record SDF; SMILES/CDXML conformer batches use the shared ETKDGv3 builder. Ticking the confirmation checkbox no longer invalidates the preview.

**Panel 2.0 build 15** collapses a batch's ledger steps into one expandable bar showing its label, total steps, per-state counts and parallel limit; expanding restores the step rows with their step keys. Batch metadata in the snapshot is read from the local read-only queue; no controller route is added. Build 17 reverts the brief dark-submenu styling and also puts all non-batch single tasks into one identical 单批次任务 (Single-batch tasks) collapsible bar. Build 18 adds a rename control to every ledger group: the name is a local display alias saved in UserDefaults, and leaving it blank restores the default. The batch dialog's label field is now 项目名字.

**Optional completion notifications (Bark).** On the Mac mini, a read-only `molrelay notify watch` sidecar sends one phone notification when a standalone job reaches a terminal state or a batch ends. It distinguishes delivered files from `scientific_status=normal`, keeps its own dedupe state and sends only short IDs, states and counts. See [Notifications](docs/Notifications.md).

**Panel 2.0 build 19** adds a live download progress bar. The local bridge emits newline-delimited progress events after each fetched 512 KiB artifact chunk; the WebView shows the current file, downloaded/total MB and percentage, then switches to verification/analysis text at 100%. Transfer and validation order are unchanged; a failed attempt still starts over on retry.

**Build 20** shows the 0% progress bar immediately when the download starts (with a waiting-for-data label), instead of waiting for the first chunk; a stalled or sleeping link is now visible instead of looking like an idle “Preparing” screen.

**Build 21** adds 「恢复任务」 to the task detail dialog for tasks that did not succeed. After the Operator passphrase, the old task is marked failed and an identical gaussian-v1 request is queued as a new task ID; a batch step's replacement goes into a new one-step batch under the same project name. Recovery is idempotent and never reruns the old attempt.

**Build 22** adds 「一键恢复」 in the ledger toolbar for a power outage: it recovers every stale-running or interrupted job (old → failed, same name/input requeued), then starts the Windows logon worker task if the win01 heartbeat is stale. Blocked dependency branches, queued/succeeded jobs and fresh running jobs are left alone. Build 23 gives the recovery button the same square toolbar style as its neighbours.

**Build 24** adds 「取消任务」 in the task detail dialog for unfinished tasks: after the Operator passphrase it cancels the task, stops its win01 attempt process, deletes the attempt directory and chunks, and removes local preview receipts.

**Build 25** adds 「追加生成」 for succeeded jobs that requested no cube files: it runs cubegen directly on the downloaded job.fchk (no new SCF), validates the density/HOMO/LUMO cubes, and writes them back into the downloaded result folder.

![MolRelay panel 2.0](docs/panel-2.0.webp)

```sh
./scripts/molrelay batch build --smiles CCO --conformers 4 --parallel 1 --out ethanol-batch.json
./scripts/molrelay batch submit ethanol-batch.json --url "$MINI"
./scripts/molrelay batch status BATCH_ID --url "$MINI"
./scripts/molrelay batch fetch BATCH_ID --url "$MINI" --out results/batch-id
./scripts/molrelay batch conformers results/batch-id --out results/batch-id-conformers
./scripts/molrelay batch explain results/batch-id --out results/batch-id-explain
```

```bat
scripts\setup.cmd
.venv\Scripts\python.exe -m molrelay quantum doctor
.venv\Scripts\python.exe -m molrelay quantum prepare examples\quantum\water.json D:\MolRelayTests\water01
.venv\Scripts\python.exe -m molrelay quantum launch D:\MolRelayTests\water01 --exe D:\G16W\g16.exe --mode files --timeout 900
```

```sh
./scripts/molrelay quantum templates
./scripts/molrelay quantum draft runs/lactic --drawing examples/chemdraw/lactic-S.mol
./scripts/molrelay quantum prepare examples/quantum/water.json runs/water
./scripts/molrelay quantum draft runs/ethanol --smiles CCO --solvent Water --npa
./scripts/molrelay quantum analyze /path/to/output.log results/analysis
```

On Windows use `scripts\quantum.cmd` in place of `./scripts/molrelay quantum`. A successful delivery and a scientifically acceptable result are separate. Review scientific_status and the source output. See [acceptance](docs/Acceptance.md) for the remaining Gaussian 16W checks.

## Legacy screening demo

Use 64-bit CPython 3.12 on Windows with the Python launcher, or Python 3.12–3.14 on Apple Silicon. The first setup needs access to PyPI. No API subscription or Gaussian license is required for screening.

```sh
git clone https://github.com/CubicZnS/molrelay.git
cd molrelay
```

- **Windows** · Double-click `scripts\demo.cmd`. It installs the worker dependencies in a local virtual environment and runs aspirin through a temporary controller. For a failed installation, run `scripts\setup.cmd` in Command Prompt and retry.
- **Mac** · Open `Start.command` or run the following from the project directory.

```sh
./scripts/setup.sh
./scripts/molrelay plan "帮我算一下阿司匹林分子的最佳构象"
./scripts/molrelay demo "帮我算一下阿司匹林分子的最佳构象"
./scripts/molrelay demo --smiles "CCCO" --samples 32
```

Each demo creates a fresh folder under `results/`. See the [sample](examples/aspirin) for the ranked SDF, report, JSON, SHA-256 manifest and a Gaussian input draft. A local demo uses the same HTTP contract as the private queue. It discards its temporary queue after export.

## What works

| Component | Scope |
| --- | --- |
| Laptop | Plan, submit, wait, fetch, list, inspect nodes and cancel. The offline grammar recognizes aspirin, caffeine, ethanol and n-butane in English or Chinese. |
| Mac mini | SQLite-backed controller on IPv4 loopback with separate operator and worker roles. Use Tailscale Serve for private HTTPS. |
| Windows | Logged-in foreground worker, isolated RDKit child, bounded runtime, heartbeat, disk journal and upload recovery. |
| Agent | Optional MCP over local stdio. The host model interprets open-ended questions. Tools only resolve known requests and screen supplied SMILES locally. |
| Gaussian | Windows 16W files-mode launch verified end to end (manual, automatic, locked screen), incremental progress, `formchk`/checkpoint reuse, chunked transfer and recovery. Command-line invocation is qualified for this host; remote/multi-host HTTPS and post-reboot recovery remain gated. |
| Batch | `batch-v1` controller dependency graph and CLI builder for selected SDF records, multi-conformer ETKDGv3 candidates, `max_jobs`/`max_parallel` budget, partial failure, cancel and restart recovery. Panel 2.0 adds a local batch preview/submit dialog; wait/fetch/cancel remain CLI. |
| Electronic files | Optional `cubes` request for total SCF density and HOMO/LUMO; fixed `cubegen.exe` commands, `electronic-v1` capability gate and validated fixed-name cube transfer. Water SP 16W validated 2026-12-24; no visualization. |
| Conformers | `batch conformers` reads a fetched batch and writes `conformer-v1` ΔG ranking, population weights, coverage and duplicate groups. Validated on a two-conformer ethanol OptFreq batch 2026-12-24; M4 slice, not BDE/NMR/UV-Vis. |
| Batch reading | `batch explain` and the panel 「解读」 build a grounded digest (coverage, issues, conformer-v1, eligible subset, heuristic symmetry diagnostics) and ask a configured OpenAI-compatible LLM to interpret it. Model text is advisory only; it never edits results or the queue. |

**Limits** · One trusted operator and trusted workers. No unattended restart, general chat server, public endpoint, docking or automatic checkpoint restart. Screens are restricted to supported neutral, closed-shell single fragments with 2–40 heavy atoms, defined stereochemistry and available MMFF parameters. Isotope effects, protonation searches, solvent, entropy and quantum energies are outside this model. Use the output as candidates for independent verification.

## Project map

| Path | Purpose |
| --- | --- |
| [PRD.md](PRD.md) / [Tech-Spec.md](Tech-Spec.md) | Scope, four milestones and protocol |
| [molrelay/contracts.py](molrelay/contracts.py) / [batches.py](molrelay/batches.py) / [batchcli.py](molrelay/batchcli.py) | Shared strict models, request grammar, artifact verification and batch-v1 contract/CLI |
| [controller.py](molrelay/controller.py) / [client.py](molrelay/client.py) | Queue transactions, access control, HTTP client, export |
| [worker.py](molrelay/worker.py) / [chemistry.py](molrelay/chemistry.py) | Claims, progress, persistence and chemistry |
| [gaussian.py](molrelay/gaussian.py) / [quantum.py](molrelay/quantum.py) | Local qualification, launch/monitor, delivery and analysis |
| [cube.py](molrelay/cube.py) / [electronic.py](molrelay/electronic.py) | Gaussian cube reader, density/orbital validation and cubegen post-processing |
| [conformers.py](molrelay/conformers.py) | Local `conformer-v1` relative free-energy ranking, duplicate grouping and Boltzmann weights |
| [explain.py](molrelay/explain.py) | `batch-explain-v1` grounded digest, prompt, OpenAI-compatible client, Keychain/LLM settings |
| [notify.py](molrelay/notify.py) | Optional read-only Bark completion watcher, local dedupe state and Keychain access |
| [winenv.py](molrelay/winenv.py) / [progress.py](molrelay/progress.py) / [gworker.py](molrelay/gworker.py) | 16W discovery, incremental progress snapshots and the gaussian-v1 pull worker |
| [scripts](scripts) / [tests](tests) | Platform entry points and automated checks |

## Development

Activate a fresh Python virtual environment in a local checkout. Install with `python -m pip install -r requirements-dev.txt`. Run from the repository root.

```sh
python -m molrelay --help
python -m unittest discover -s tests -v
ruff check .
ruff format --check .
mypy molrelay
python -m compileall -q molrelay
python -m molrelay demo
```

The application runs from source. The build check compiles bytecode. CI runs on macOS and Windows with Python 3.12 and tests the native Windows launchers. Third-party RDKit stubs are excluded from mypy due to invalid syntax in the Windows wheel. Native calculations and SDF round trips are tested on both systems.
