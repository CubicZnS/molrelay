# MolRelay technical spec

Python 3.12–3.14, FastAPI with Uvicorn bound to IPv4 loopback, strict Pydantic JSON contracts, SQLite on the controller, stdlib HTTP client, RDKit on workers. Single-node CLI first. Optional private HTTPS via Tailscale Serve. Separate operator and worker credentials supplied interactively. No credentials in files, jobs or URLs.

## Boundaries

- molrelay/contracts.py defines allowed requests and results. The local planner uses a finite grammar. Unknown intent fails closed.
- molrelay/controller.py persists jobs and serializes writes with BEGIN IMMEDIATE. Operator submits, lists, inspects, cancels and downloads. Worker claims, sends heartbeats and finishes a specific attempt.
- molrelay/worker.py runs one job at a time in an isolated child process. It writes a local journal and a durable outbox before HTTP delivery. A disconnected worker retains ownership. The operator sees a stale heartbeat and can fence a lost attempt by cancelling it. No automatic reassignment.
- molrelay/chemistry.py produces a bounded set of text artifacts. SHA-256 covers each UTF-8 artifact. Fixed filenames prevent remote path injection. Gaussian testing is local and opt-in.
- molrelay/__main__.py exposes plan, submit, status, fetch, cancel, serve, worker and demo. JSON goes to stdout for automation. No GUI or shell execution API.

## Verification & operations

Use unittest, Ruff, mypy and an end-to-end temporary controller with live HTTP. Windows starts in the logged-in user's session. Run the controller from a local checkout on the mini. A single private queue avoids a broker and shared-filesystem locks. Inline text is for small jobs only. Transfer of large checkpoint files requires a separate, resumable transport later.

## HTTP contract

All routes require a role-specific bearer value. Only a trusted HTTPS proxy may expose the loopback port outside the machine. The server accepts POST requests with explicit Content-Length up to 2,000,000 bytes. Result text is capped at 800,000 characters per file. Files are verified against transmitted digests and the summary must reference the queued job. Workers remain trusted scientific principals. A malicious authorized worker could fabricate data and recompute digests.

| Role | Method and path | Behavior |
| --- | --- | --- |
| Operator | POST /jobs | Idempotent Submission with a 32-hex ID and versioned Job. Conflicting reuse returns 409. |
| Operator | GET /jobs, /nodes | Up to 50 recent records or workers. Times are Unix seconds. |
| Operator | GET /jobs/{id}, /jobs/{id}/result | Job state and verified Result respectively. |
| Operator | POST /jobs/{id}/cancel | Fence queued or running work; clears result/error and uploaded chunks. |
| Operator | POST /jobs/{id}/recover | Fail an unfinished job and atomically queue identical work under a new ID (strict Recovery{label}). |
| Worker | POST /claim | Claim with worker name and attempt ID. Repeat to recover a lost assignment. |
| Worker | POST /claim/windows-v1 | WindowsClaim wraps a Gaussian Claim plus logical CPU count, total and available memory and free disk in bytes. Returns a normal Ticket or null. |
| Worker | POST /jobs/{id}/heartbeat | Return current state, refresh the timestamp for running jobs. |
| Worker | POST /jobs/{id}/finish | Accept a matching Delivery or replay the response for an identical completed delivery. |

Queued → running → succeeded or failed. Queued and running may become cancelled. Stale is a derived flag. Launch timeout is 300 seconds for RDKit. Child processes are isolated for reliability, not sandboxed for hostile workloads. Use individual trusted accounts on owned machines. The transport authenticates by role, not by unique device.

The local stdio MCP adapter invokes an ephemeral queue and writes a new output directory per request. Its tool schema contains no endpoint, shell, executable, file path, Gaussian keywords or credential fields. A host model may see the structure and the summary. Remote work remains a CLI operation.

## Opt-in Windows pair

The fixed slots win01 and win02 share one workstation. Each is a separate
foreground process with its existing per-name journal lock. Only an explicit
dual-mode launch uses the versioned route. Older controllers cannot silently
accept an unguarded secondary claim. Plain Gaussian /claim remains available
for win01. Reserve win02 for guarded claims. Never spawn a peer automatically.

Under the same write transaction as assignment, count all running Gaussian
reservations for both slots, including stale attempts. Enforce one per slot,
16 logical CPUs and 24 GiB combined across batches. For guarded polls, also
bound CPU by hardware and memory by total minus 6 GiB. Require available
memory for the new request plus 4 GiB and at least 4 GiB free disk. Skip
non-fitting jobs without editing the queue or deck. Replay the original
attempt before checking capacity. The launch-time resource check still applies.
These are admission limits, not OS quotas. Two isolated 1-thread water jobs overlapped on Windows. This does not establish full-load capacity.

### Balanced Windows claims

`POST /claim/windows-v2` adds a Windows commit budget and a measured
peer attempt/private-byte pair. The controller reserves the uncommitted part
of any running peer before testing the new job, including a 2 GiB allowance
per process tree and 512 MiB of host headroom. A missing or mismatched peer
measurement gets no credit. As for v1, a retry of an assigned attempt takes
precedence. The local controller marker `windows-v2.required` rejects new
legacy Gaussian polls from the two fixed slots with HTTP 426 after delivery,
without fencing active attempts. No schema migration is required.

Normally the worker matches Gaussian processes by exact working directory.
If access is denied during a session handover, an observer that has checked
that directory can place `handover-processes.json` in the peer slot root.
The record binds the attempt to a map of process IDs and creation times.
It expires after 10 seconds. The worker checks the live process identity
and measures private bytes itself. No observer is required in steady state.

The commit budget uses the lower live sample around peer measurement.
No future pagefile growth is assumed. A slot persists failures.json and
pauses after two consecutive failures or one nonzero exit with zero log
bytes. Successful delivery clears the streak. After diagnosis, archive
the affected slot's file and restart that worker.

Dual workers split whole cores of each efficiency class evenly when the
topology allows it and the requested thread count fits. Both masks retain
the highest logical CPU's whole core for Gaussian 16W. The worker restores
its own mask after execution. The queue retains the original input and FIFO
order among eligible jobs, so faster slots never have to wait for equal counts.

## Gaussian v1 extension

Quantum requests use a tagged union and a separate claim capability. A worker without an explicit engine defaults to screen-v1. The controller never sends an executable or arbitrary route. Local operators prepare fixed job.gjf files and choose a verified mode. The job title binds the normalized request to the log by a deterministic fingerprint. It cannot authenticate a worker or distinguish two runs of identical inputs.

- deck.py and structure.py validate requests and produce inputs. glog.py and qreport.py handle per-section parsing and file export. quantum.py manages explicit operator actions and local process supervision.
- transfer.py accepts only job.log, job.chk and job.fchk, using authenticated POST parts and resume requests, and operator-only GET retrieval after completion. SQLite stores 512 KiB BLOBs. The final transaction verifies contiguous indices, sizes and SHA-256. The transfer is not benchmarked at the 4 GiB per-file protocol ceiling. Full verification holds the write lock and may exceed the client timeout on slow storage. Replaying a saved delivery is idempotent.
- The analysis cap is 128 MB of log text, read in memory. Large JSON analyses are rebuilt from the downloaded raw log. The original water probe and screen-v1 remain isolated compatibility paths. No installed service, automatic remediation or unattended remote quantum execution.

## MacBook monitor (panel-v1)

The status view uses the owner's existing authenticated SSH profiles
`mac-mini` and `win`. The refresh request has no arguments.
Two bundled, fixed Python probes return JSON metadata to the local collector.
The controller probe opens the deployed v0.2 SQLite queue read-only, checks the
loopback API separately and reports active jobs plus the latest 200 closed jobs, including any older siblings of listed batches. The panel preserves the batch step key in `step` and exposes the live Gaussian iteration separately as `optimization_step`.
The Windows v0.3 probe inspects pending attempts and their progress files.
Join by job ID, attempt and worker before displaying a verified process.
Missing telemetry means unknown. An expired heartbeat does not change ownership.
No listener, remote installation, credentials or raw logs in the UI.

## Panel operator actions (operator-v1)

- Preview accepts a local description, SMILES or XYZ text plus reviewed settings.
  The offline grammar only accepts recognized inputs. CAS lookup uses a bundled
  list of identified molecules. No external model or public resolver is called.
- The native bridge retains the exact validated Submission behind its preview ID.
  Edits require another preview. Only a matching ID and explicit native confirmation
  can send POST /jobs. Reuse the same ID after an ambiguous response.
- Download accepts a job ID. Use the existing operator GET routes and digest
  checks, stage privately and publish to a new directory only on success.
  While fetching chunks, the bridge emits newline-delimited
  `{"progress":{"done":N,"total":N,"file":"job.chk"}}` JSON lines on stdout
  before its final JSON result; only the native download request enables this.
  The WebView receives `downloadProgress` and paints a determinate bar. Failure
  still discards staging and restarts from the first chunk.
- Pin the mini HTTPS origin at build time. Native dialogs own file selection and
  secure passphrase entry. Pass the latter only through a private stdin pipe.
  The webview cannot supply an endpoint, command or filesystem path.
- `appendCubes` (panel 2.0 build 25) is an operator action for a succeeded
  `cubes=none` job. The downloaded result folder must contain `job.fchk`,
  `request.json` and `summary.json`. It runs the fixed cubegen kinds
  (`FDensity=SCF`, `MO=HOMO`, `MO=LUMO`) on Windows through SSH without a new
  SCF, validates with `validate_cube`, and writes cubes plus `electronic.json`
  into that downloaded folder. No queue row is changed; existing cube names
  are never overwritten.

## Operator task recovery (panel 2.0 build 21)

- The task detail dialog offers 「恢复任务」 for every job whose state is not
  `succeeded`. It warns that the old task becomes failed and a new identical task
  queues; the native dialog asks for the Operator passphrase.
- `POST /jobs/{id}/recover` takes a strict `Recovery{label}` (operator only). In
  one transaction it sets the old row to `state=failed` (existing error kept;
  otherwise `recovered`), then inserts a queued job with byte-identical `job` and
  `recovered_from=id`. No old attempt is relaunched or reused. Its heartbeat now
  returns `failed` and a late `/finish` is rejected (409).
- If the old job is a batch step, the same transaction creates a new one-step
  `batch-v1` whose `label` is the panel's current project name (`Recovery.label`,
  falling back to the source batch label), budget `max_jobs=1/max_parallel=1` and
  the original step key. `after`/`geometry_from` are not copied: the old step's
  job payload already holds its exact atoms. The old batch's waiting dependants
  become blocked by the failed state as usual. Standalone jobs stay standalone.
- New IDs are deterministic: `sha256("molrelay-recover-v1/" + id)[:32]` (for a
  batch step the job ID is the usual `step_id(new_batch, step)`). A repeated
  request returns the job already linked by `recovered_from`; a colliding unused
  ID is 409, as is any attempt to recover a `succeeded` job. `recovered_from` is
  part of job info and the panel snapshot (details show 「恢复自」). Recovery is
  manual only: no automatic retry, no reopen of a batch step, and the worker's
  interrupted semantics are unchanged.

## Panel one-click outage recovery (build 22)

- The ledger toolbar has 「一键恢复」. After the Operator passphrase it calls
  `POST /recover-all` with `RecoveryAll{labels}` (batch id → current displayed
  project name).
- The controller selects only outage candidates: `running` with a heartbeat older
  than 60 s, or `failed` with `error=interrupted`, and never a row that already
  has a `recovered_from` child. It applies the same atomic recovery as
  `/jobs/{id}/recover` to each (deterministic new id, old failed, same job/name,
  batch label from `labels` or the source label) and returns
  `{count, recovered:[...]}`. Repeated clicks find no candidates.
- After the API call the panel checks `/nodes`; if win01's `last_seen` is older
  than 60 s it runs the fixed SSH command to
  `Start-ScheduledTask -TaskName 'MolRelay Gaussian Worker'` (the Windows
  Credential Manager launcher), then polls `/nodes` for up to 20 s and reports
  worker `online|started|timeout|error`. The SSH probe is fixed: no arbitrary
  command and no worker contract change.
- It does not auto-recover blocked dependency branches, cancelled or succeeded
  jobs, or fresh running jobs; there is no automatic retry.

## Panel task cancellation (build 24)

- Task details show 「取消任务」 for snapshot states `queued`, `waiting`, `blocked`,
  `claimed`, `running`, `stale` and `returning` (controller states other than
  succeeded/failed/cancelled). The native dialog warns that the related process
  is stopped and the task files are deleted; it asks for the Operator passphrase.
- Operator action `cancel` calls `GET /jobs/{id}` to read state/worker, then the
  existing `POST /jobs/{id}/cancel`. That route now also deletes all `chunks`
  rows for the job and clears `result`/`error`; state remains `cancelled` in the
  ledger and `resolve_batch` runs as before (waiting dependants become blocked).
- For win01 or win02 the panel uses the owner in the cancellation response.
  A fixed SSH Python script scans
  `%LOCALAPPDATA%\MolRelay\worker\*\*/ticket.json` for matching job ids, gives the
  worker up to ~10 s to notice the cancel via heartbeat, then terminates any
  remaining process whose cwd is a matching `run` directory (psutil tree,
  including helpers) and removes the matching attempt directories. The Worker
  clears its own slot journal when it observes cancellation. The panel also
  deletes the local preview receipt. The reply carries cleanup counts and `ok`.
- Completed and failed jobs cannot be cancelled. No automatic retry; downloaded
  result directories (only possible for succeeded jobs) are never touched.## ChemDraw preview and template review (panel 1.2)

The Mac owns structure-v1 (source digest, parser, ordered graph, 2D layout,
one 3D conformer and mapping) and template-v1 (one recipe per gaussian-v1 task).
File and paste actions are native. A timed local process validates one record.
WebKit receives the display model and a reference. Only the native bridge
can supply the source for a preview and the exact Submission for confirmation.
No local extension changes the gaussian-v1 payload or fingerprint. The controller
and Windows execute only the existing fixed tasks. Unsupported steps stay local.

A Mac-only receipt keyed by submission ID binds the source, conformer and
template to a deck digest. A verified fetch rechecks the request against the
downloaded deck and log, preserves worker status, and exports a separate
request-aware per-section review. A missing receipt means unknown provenance.
See docs/M2-Validation.md for scope and qualification.

## Windows Gaussian 16W extension (v0.3)

- `molrelay/winenv.py` discovers `g16.exe` (explicit `--exe`, `MOLRELAY_G16_EXE`, `GAUSS_EXEDIR`, common drives, PATH), reads the revision from `release_*.txt`, reads `ScratchDir_Path` from `g16w.ini`, checks formchk/scratch, and reports CPU/memory/disk. `quantum doctor` includes this discovery.
- `molrelay/progress.py` incrementally consumes arbitrary chunks of a growing Gaussian log (complete lines only, remainder across chunks, `flush()` at EOF) and returns a snapshot: phase, scf_cycle, scf_energy_hartree, optimization_step, max/rms force and displacement, converged, optimization_completed, frequency_modes, imaginary_modes, normal_terminations, error_termination, diagnosis, job_cpu_seconds, elapsed_seconds, changed, updated_lines. Missing fields stay None; no percentage is invented.
- `quantum.monitor` writes `started.json`, `progress.jsonl` (changed snapshots only), `execution.json` (PID, times, returncode, elapsed, scf_events, log_bytes, peak RSS/system CPU, formchk/checkpoint evidence, last_progress) and `console.txt`; appends `GAUSS_SCRDIR` and injects `GAUSS_EXEDIR`/PATH for g16. It kills only its own process tree and scavenges late `Gau-<g16pid>` helpers on timeout/cancel. `finalize_run` writes analysis artifacts, `optimized.xyz`, root `analysis.json`/`report.md`, and runs `formchk`.
- `molrelay/gworker.py` is the pull worker for `engine=gaussian-v1` (`python -m molrelay worker --engine gaussian-v1 ...`; `scripts/gaussian-worker.cmd`). It uses the same claim/attempt contract as screen-v1: pending claim file, ticket/assignment, run folder, delivery outbox. A claimed attempt is never relaunched after restart. Outbox replays finish; `execution.json` allows chunk-resumed delivery; otherwise the attempt is finished with `Result(error="interrupted")`. Timeout/cancel/nonzero outcomes map to timeout/engine_failed or closed without overwriting controller cancellation.
- `/nodes` records the engine of the last claim/heartbeat (`engine` column, migrated with ALTER TABLE). `screen-v1` and `gaussian-v1` claims remain isolated by the existing JSON engine filter.
- `quantum fetch` (`collect`) now also writes request.json, execution.json and optimized.xyz after fetching the three transfer files; summary.json includes the execution record and the full analysis; report.md is request-aware plus the parser report.
- No new URL or arbitrary command surface is added. Existing strict contracts, 512 KiB chunking, hashes, role checks, attempt fencing and fixed filenames remain in force.

## Research batch extension (batch-v1, ChemDraw plan M3)

`molrelay/batches.py` defines a strict operator-only `Batch` document: id, label,
budget (`max_jobs`, `max_parallel`), and ordered steps with a unique key, one
`gaussian-v1` Quantum job, optional `after` dependencies and optional
`geometry_from`. The graph must be acyclic and leave `geometry_from` in `after`;
its source and target requests must share atom order and elements. Step job IDs
are deterministic (`sha256("molrelay-batch-v1/"+batch_id+"/"+key)[:32]`), so
reposting the same Batch is idempotent and a changed document with the same id is
409. The controller persists batches and adds `batch`, `step`, `deps`, `blocked`
columns to existing jobs (migration is additive).

The operator API adds only `POST /batches`, `GET /batches`, `GET /batches/{id}`
and `POST /batches/{id}/cancel`. Root steps start `queued`; dependent steps are
`waiting` until every dependency is `succeeded` with `scientific_status ==
"normal"`. A review, failure, cancellation or blocked dependency makes the
step `blocked` with a machine-readable `blocked_reason`; unrelated branches
continue. With `geometry_from`, promotion replaces only the target job's atoms
with the last section's `geometry_atomic_number_angstrom` from the dependency
summary (validated for element order and Quantum constraints); the summary
carries `final_geometry` even when a large analysis is shortened. This is an
explicit fixed rule; no arbitrary upstream field, route or executable can be
chosen.

`max_parallel` is enforced in `/claim`: a saturated batch candidate is skipped
so other queued work can run. `max_jobs` is validated at batch submission.
Cancelling a batch sets only `waiting`/`queued`/`running` steps to `cancelled`,
leaves succeeded data in place and keeps attempt fencing unchanged (heartbeat
sees `cancelled`, a late finish is 409). All state is in SQLite; startup
re-resolves waiting steps after a controller restart. Existing single-job,
worker, chunk and download contracts are unchanged. New job states `waiting`
and `blocked` are accepted by the read-only panel snapshot; there is no panel
batch creation page. Local SDF/multi-conformer building is operator-side only
(`molrelay.batchcli`); the controller never parses molecular files.

- SDF records are split by `$$$$` and capped at 4 MiB; a record's MOL block is
  passed through the existing single-molecule validator. Record selection is
  explicit or all records. 2D records require explicit `--embed`; 3D source
  coordinates are never silently replaced. ETKDGv3 multi-conformer generation is
  bounded to 24 candidates and 1–24 is reproducible from the seed. These are
  candidate geometries; no MMFF minimization, deduplication or ranking.
- Budget and schedule semantics are the only quantitative caps. There is no
  global concurrency quota, automatic retry/re-open, energy comparison or
  thermochemical conclusion in this extension.
- Validation is local loopback HTTP plus synthetic Gaussian logs
  (`tests/test_batches.py`); an isolated win01 checkout also passed the 106-test
  suite and a real water Opt+Freq → geometry-derived Def2TZVP SP batch (Windows
  report §12). The three hosts were then updated and passed a production HTTPS
  batch end to end (submitted, claimed, completed, artifact digests verified by
  chunked download). `Client.request`'s socket timeout is now configurable,
  default 120 s after the 8 s default repeatedly timed out on a slow DERP path;
  fetch has no automatic retry yet. Panel 1.3 adds `batchPreview`/`batchSubmit`
  operator actions (local preview, native passphrase, `/batches` submit) and shows
  batch/step plus waiting/blocked in the queue detail; batch-level wait/fetch or
  cancel pages remain absent. Logout/reboot recovery remains outstanding.

## Electronic-structure cube extension (electronic-v1, v0.5)

`Quantum.cubes` is an optional literal (`none` default, `density`, `frontier`,
`density+frontier`). With `none` the serialized request and its log-title
fingerprint are byte-identical to the v0.4 contract and qualified water decks
stay qualified; a non-default value is included in that title fingerprint.
`Claim.capabilities` can include `electronic-v1`; the controller skips a cube
request for a claim that does not declare it. Deploy the controller before
workers: old controllers reject the new claim field,
while old workers may still claim ordinary `none` jobs from the new controller.
Empty capability lists are omitted from Claim/Ticket/Delivery JSON so the old
extra=forbid Ticket model continues to parse them. Cube names are fixed:
`density.cube`, `homo.cube`, `lumo.cube`, `alpha_homo.cube`, `alpha_lumo.cube`,
`beta_homo.cube`, `beta_lumo.cube`; they join the existing 512 KiB chunk channel
(one file per name, all-or-nothing manifest verification) and a manifest may not
contain cube names the request cannot produce. No arbitrary route, executable,
path or grid parameter is accepted: `cubegen.exe 0 <kind> job.fchk <name> 0 h`
uses the standard 80³ grid, a 600 s per-command timeout, the task cwd and the
existing Gaussian environment. Cube values and grid vectors are atomic units
(e/bohr^3; bohr^-3/2; bohr). `finalize_run` writes `electronic.json`, validates
atom order/coordinates, density integral and orbital normalization, and marks
any missing file, failed command or check as `review`. `summary.electronic`
survives large-analysis compression; download restores `electronic.json` and
`analysis.electronic` after its log-only re-analysis. Analysis sections now also
carry full `orbitals` arrays, frontier orbital numbers and `electron_count`,
with `step-N.orbitals.csv` exported; occupied counts are checked against the
charge/multiplicity (restricted alpha-only means N/2). This is source plus
water SP 16W validated on 2026-12-24 (after fixing the frozen-core default with FDensity=SCF); other tasks/channels remain untested.
File output only: no isosurface rendering, Hirshfeld/CHELPG/ESP/spin density or NBO.

## Conformer relative free-energy summary (conformer-v1, v0.6)

`molrelay batch conformers <fetched-dir> --out <new-dir>` is an operator-local post-processing
workflow over the existing `batch fetch` directory. It does not add HTTP routes or change
controller/worker contracts. It selects root `optfreq` steps (or `--steps key,...`), requires
`state=succeeded`, `scientific_status=normal`, a complete `analysis` with G, no imaginary
modes, final geometry matching the request atom order, and identical method/basis/final_basis/
solvent/charge/multiplicity/elements/temperature/pressure. Only then is `status=complete`;
an `incomplete`, `not_comparable` or `no_eligible` result writes no ranking or weights and exits 2.
G is the printed `Sum of electronic and thermal Free Energies`; ΔG = (G−Gmin)·2625.4996394799
kJ/mol/Eh, weights = g exp(−ΔG/RT)/Σ (R=0.00831446261815324 kJ/mol/K; T from the log).
Duplicates are grouped by all-atom, same-order proper-rotation RMSD (default 0.05 Å) plus an
absolute G difference (default 0.1 kcal/mol); no symmetry permutations. `--degeneracy KEY=N`
can declare g only for a distinct-group representative. Outputs: `conformer-summary.json`,
`coverage.csv`, `ranking.csv` (complete only) and `report.md`; they record constants, conditions,
missing reasons and limits. Validated on a real two-conformer ethanol OptFreq batch (2026-12-24); synthetic tests cover failure branches.

## Local Bark completion notifications (v0.6 add-on, no wire change)

`python -m molrelay notify watch` is an optional macOS operator-side observer. It opens
`queue.sqlite` in read-only mode and never touches the controller schema, HTTP routes or worker
protocol. Standalone jobs produce one notification when they first enter a terminal state; a batch
produces one only after no `waiting`/`queued`/`running` step remains. Batch steps are not sent
individually. `succeeded` is separate from `scientific_status=normal` and `review` wording. The
message carries only an 8-character ID and state/counts, not chemistry data or names.

The observer keeps `notify-state.json` beside the database, mapping `job:<id>`/`batch:<id>` to
the last announced terminal state. Its first run records existing terminal outcomes as a baseline
without sending; a delivery failure leaves the event pending for the next interval. Push uses
Bark `POST https://api.day.app/push` with `group=MolRelay`, `level=timeSensitive` and a stable
notification `id`. The device key is read from the macOS login Keychain
(`local.molrelay.bark.v1`, account `bark`) from the logged-in GUI session (SSH sessions cannot
read that Keychain) and is not stored in the repo, plist or logs.
## Grounded LLM batch reading (batch-explain-v1, v0.7, no wire change)
`batch-explain-v1` is an operator-local explanation layer over an existing fetched or fetched-on-
demand batch. It adds no controller route, schema or worker capability and never writes to the
queue or result files. `molrelay/explain.py` builds a deterministic digest from the batch view and
the delivered `summary.json` files: `batch`, `coverage` (state and scientific_status counts,
available G values, missing list), `reading_guide`, compact per-step facts (G, imaginary modes,
issues, electronic issues; `delta_g_kj_mol` relative to all available G is labelled arithmetic
only), `conformer_v1` (the unchanged `conformers.summarize` result for all expected candidates),
`eligible_subset` when the full set is incomplete (the same conformer-v1 function called with the
explicit eligible step list; a conditional view, not a batch conclusion) and `symmetry_diagnostics`.
The prompt (SYSTEM_PROMPT) may only cite the digest, must distinguish succeeded from
scientific_status=normal, must not present a subset as total population, must not call the lowest
G a global minimum and must not suggest automatic resubmission. The Markdown answer is advisory;
`analysis.json` records text, model, endpoint, usage, `prompt_sha256` and `digest_sha256`.
`symmetry_diagnostics` is an optional heuristic for up to 80 candidates and 32 atoms: RDKit
connection perception, element/connectivity-preserving atom permutations, encoded proper-rotation
all-atom RMSD (0.05 Å) within the same 0.1 kcal/mol energy band; reflection RMSD for mirror pairs.
It reports suspects only and is not used in conformer-v1 ranking, grouping or weights. A mirror
pair is not a degeneracy declaration. The heuristic is skipped if RDKit is absent or permutations
exceed 256.
Panel actions (local operator bridge only): `batchExplain` needs the Operator passphrase, calls
GET `/batches/{id}` plus GET `/jobs/{id}/result` for succeeded steps, builds the digest and calls
the configured endpoint. Missing key returns `{code: "llm_config_required"}`. `llmSettings` and
`llmConfig` read/write the non-secret `~/Library/Application Support/MolRelay/llm.json` (0600) and
the API key in login Keychain service `local.molrelay.llm.v1` account `molrelay`; the key is never
returned to the WebView or written to analysis files. Endpoint must be https and accepts an
OpenAI-compatible chat/completions JSON body; default is DeepSeek. `MOLRELAY_LLM_API_KEY` overrides
the Keychain for CLI use. The model receives only the digest (no logs, checkpoints or geometries);
outputs are stored under `~/Library/Application Support/MolRelay/analyses/<batch>/<stamp>/` as
`digest.json`, `analysis.json`, `analysis.md`. The panel dialog shows the answer, a 20-row-style
step table from the digest and collapsible evidence JSON; the language switch
also relocalizes it.
CLI: `python -m molrelay batch explain <fetched-dir> --out <new-dir>` writes `digest.json`; without
`--digest-only`, it also calls the configured endpoint and writes `llm-analysis.json` and
`llm-analysis.md`. `--endpoint` / `--model` override the saved settings for one call. The code path
is intentionally not part of the HTTP, worker or conformer-v1 contract.


Build 29 adds local NDJSON progress on the same bridge protocol (no HTTP change). A batchExplain request with progress=true makes operator_ui.main emit `{"progress":{"phase":"digest","digest":...}}`, then coalesced `{"phase":"reasoning"|"text","text":...}` deltas (~80 ms) from an OpenAI-compatible SSE `stream:true` response (reasoning_content/content; stream_options.include_usage), then `{"phase":"done","saved":...}`. Swift routes them to JS insightProgress. The insight dialog opens immediately on the click, before the native Operator prompt; digest/progress lines fill the table, expand the reasoning `<details>` live and append the answer. The final operatorResult still carries the complete digest/analysis/saved record. Fallback for a non-SSE JSON response is supported; no API key is ever included in progress messages.

Build 30 adds buildExplain cancellation: a dedicated cancelExplain WK message increments an in-main explanation epoch (invalidating queued progress/old completions), finishes operatorResult with {cancelled:true}, and terminates the tracked bridge Process (SIGTERM, SIGKILL after 1 s); a started callback with a stale epoch terminates late starts. The dialog hides other footer buttons during streaming, offers 取消解读 (and Esc), closes on cancellation, shows 已取消解读。 and saves no partial analysis.

Build 31: operator_ui.handle download wraps download() in _windows_relay(origin). It starts the fixed /usr/bin/ssh -N -T -J win -L 127.0.0.1:<free port>:<resolved Mac mini Tailscale IPv4>:8443 mac-mini; after a loopback readiness probe (<=6 s) it temporarily redirects socket.getaddrinfo for the pinned controller hostname+8443 to 127.0.0.1:<port> so HTTPS SNI/cert verification is unchanged. The context always restores getaddrinfo and terminates (SIGKILL fallback) the ssh process. Reply carries via=windows-relay; timeout/OSError yields None and falls back to the direct Client path. MOLRELAY_DISABLE_WINDOWS_RELAY=1 disables the attempt. No controller/worker contract change; download_result/fetch_files validation is untouched.

## Electron Cloud viewer (panel 2.0 build 34)

The optional viewer is a build-time snapshot of the companion project. Its offline build
bundles three.js and addons in a separate resource directory. The isolated WKWebView
has no panel message handlers, no network access via fetch and no result-folder access.
The panel requests a list with cubeFiles(id), then openCube(id, name) rechecks provenance,
electronic metadata, size and the local filename allowlist. chooseCubes(id) opens a native
folder picker. Paths stay native. No controller, worker or credential changes.

Run the synthetic folder checks on macOS with
`swiftc panel/ElectronCloud.swift tests/ElectronCloudTests.swift -o /tmp/molrelay-cloud-check && /tmp/molrelay-cloud-check`.
For integration, open a downloaded task, verify density and both orbital labels, then
reopen the task after restart and check that an unrelated folder is rejected.

## Panel 2.0 build 38 · Mac mini queue diagnostics

Local panel-v1 snapshots add optional mini_error (ssh, timeout, command, invalid,
local or queue) and mini_seconds. A missing jobs list never supersedes a valid
in-memory queue. Reuse only the read-only Mac mini SSH probe connection for 90 s
of idle time. Allow 20 s to connect within a 60 s query deadline. Windows retains
its existing limits. Never forward stderr or remote output on failure.

## Panel 2.0 build 39 · restrained motion

Dialog entry keeps its 200ms ease-out 8px rise and fade. Opening a batch group
stagger-animates only its first six visible steps: 50ms ease-out at 40ms intervals
(last starts at 200ms, the sequence ends at 250ms). The stagger class is added only
by a closed-to-open toggle; a 10s snapshot rebuild of an already expanded group
must not replay it.

Under `prefers-reduced-motion: reduce`, all animations and transitions are disabled
and dialog opening uses only a 120ms opacity fade. The breathing status dot is static.

## Panel 2.0 build 40 · dialog origin

A showModal wrapper sets CSS dialog-origin variables from the latest pointerdown
(valid for 5 s) or the keyboard-focused trigger centre (button, summary or link).
The values are offsets from the viewport centre; dialogs are centred. Untriggered
programmatic opens clear the variables back to centre. The 200ms ease-out `rise`
now adds scale(.985 → 1) around that origin alongside the existing 8px rise.
Reduced motion keeps the opacity-only 120ms fade without scaling.

## Planned next milestone · ChemDraw-first scientific planner

This section is a design boundary, not a deployed contract. The existing local
`structure-v1` / `template-v1` and native preview receipts are the baseline.
The Agent must accept operator-confirmed structure and conformer references from
ChemDraw imports, never model-generated molecular files, SMILES, XYZ, coordinates,
connectivity or stereochemistry. User-confirmed charge and multiplicity belong to
the structure/electronic-state input; an unresolved state fails closed.

- Local parsers and geometry tools own the source digest, graph, atom mapping,
  conformer generation, version/seed and validation. An edit invalidates the
  confirmation and any dependent preview. User-supplied legacy structure paths
  remain supported outside the ChemDraw-first workflow.
- Define a strict versioned proposal model before implementation: confirmed
  structure/conformer references, allowed template IDs and parameters, dependencies,
  expected scientific checks and bounded resources. The LLM proposes; trusted
  local code resolves references, checks compatibility and builds the exact deck(s).
  No model-provided executable, arbitrary Gaussian route, path, filename or
  credential is accepted. Keep structure files and raw geometry local by default.
- The native operator confirmation binds the validated preview and generated
  deck digest to an exact existing `gaussian-v1` or `batch-v1` submission. A plan
  is not submission authorization. Controller/worker retain their current strict
  protocol, capabilities, attempt fencing, budget and artifact validation.
- Result parsing, scientific status, conformer deduplication, thermodynamic
  arithmetic and coverage remain deterministic. Existing `batch-explain-v1`
  provides advisory interpretation of verified evidence. Retry or follow-up still
  requires a new reviewed plan and authorization; a claimed attempt is never
  relaunched. No new network route or execution authority is planned for A1–A4.

See [ChemDraw research plan §9](docs/ChemDraw-Research-Plan.md) for staged work
and acceptance gates. Do not mark this milestone implemented until the contract,
regression tests and independent Windows qualification are complete.

**First local slice (2026-12-26, panel 2.0 build 58).** `molrelay/agent_plan.py`
implements the strict `plan-v1` reply (`ready` with a proposal, or `needs_input`):
the model receives capability JSON containing every `Quantum` parameter field plus
batch `conformers` / `follow_basis` / `parallel` / `label`, and a structure summary
with no coordinates or SMILES. `agentPlan` validates through the shared
`BatchDraft` → `batch_preview` path and returns the exact preview without
contacting the controller. The panel's two-pane studio (`panel/studio.js`) keeps a
fixed left task list; task details, downloads/review, batch reading and streaming
planner output live in the right pane. See [LLM-Planning.md](docs/LLM-Planning.md).
Build 45 adds `plan-v2` variants with independent full `Quantum` options (solvent,
basis, method, task and resources may differ; total ≤100 steps), plus a persistent
local result index (`local-results.json`) and saved discussion state under
`discussions/`. `resultOpen` first restores a discussion or builds the digest
from the downloaded summary/view; only a miss falls back to controller fetch.
Build 46 adds the right-pane collapsible run-ledger roster (all states, including unfinished) and a passphrase-authorized one-click `batchCancel` that cancels waiting/queued/running steps and cleans the win01 attempt.
See [LLM-Planning.md](docs/LLM-Planning.md). This does not complete the Windows
end-to-end qualification.

**Result-discussion evidence refresh (panel 2.0 build 70).** A saved discussion used to keep the digest from the moment it was first built (often while the batch was open), so a later follow-up still saw stale counts. `GET /batches/{id}` detail steps now carry `recovered_by` (the latest recovery child's job_id/state/scientific_status/error/worker/updated/blocked_reason) without changing the original batch's counts or state. The new `resultRefresh` operator action (passphrase prompt, same shell as batchExplain) builds the digest from a copy of the view in which a recovered step is replaced by its current replacement, fetches each succeeded step's result summary, and returns it without calling the LLM. The old `batchExplain` also uses this effective view. The panel compares the digest with the live snapshot (state and scientific status per step) on restore and before a follow-up: if stale, it shows a notice, sends `resultRefresh`, replaces `insightReply.digest`, and then continues the pending `resultFollowup` with the same history. `local_results.replace_digest` stores the fresh evidence and `save_followup` now persists the digest with the new turn. The model still repeated the old snapshot from a long history even when given the new digest; therefore every `resultFollowup` prompt now inserts a system reminder immediately before the last user question with the current batch.state, counts and scientific_counts, and says old conflicting statements are expired (build 71). Build 72 shortens the discussion prompt to answer-first: state the answer, limit caveats to once, no repeated disclaimers; an explicitly labelled exploratory ranking within one solvent may be given instead of refusing every ranking request.

**Result discussions (build 73).** The local discussion record adds optional
`research` and `evidence_start` fields. The latter indexes the first message
grounded in the current digest. The panel sends only the new question with
the digest. The bridge restores saved context by target and includes up to
two recent exchanges and short excerpts of earlier questions since refresh.
`resultContext` saves validated notes locally. Follow-ups select structured
evidence locally by step, solvent, excitation number and topic. The model
has no filesystem or queue access. TD groups report ranges of the strongest
positive oscillator strength transition wavelengths across normal results
under matching conditions. These are neither broadened spectra nor assignments
of the same electronic state across solvents.

## Read-only retrieval

Panel build 82 uses the existing authenticated mac-mini SSH identity and a
bundled, fixed Python probe. The remote database connection uses SQLite
`mode=ro`. Native panel actions `jobExplain`, `batchExplain` and `resultRefresh`
accept an ID, never an executable, path or SQL. Queue writes and operator HTTP
routes retain their authentication. The CLI remains digest-only.

The initial digest or saved discussion binds eligible step keys to the delivered
job IDs, including the effective recovery child. A separate chat-completion
request can select read-only functions for each answer. The planner receives
a roster, research notes and recent messages. The final stream receives the
digest or selected fields and retrieved evidence. Endpoints without compatible
tool calling can still answer from summaries. The UI reports retrieval failures.
The planner decides when the evidence is sufficient. It continues calling
read-only tools until it returns no tool calls or the panel 84 stall guard fires. There is no fixed round, call,
file-count, excerpt-count or character budget per answer. Each complete file is
limited to 128 MB. Each HTTP request still has a timeout. Cancellation
terminates the active bridge.

Allowed text includes job.log, job.gjf, summary.json, report.md, job.fchk and
the delivered cube names. Files are checked against SHA-256 before cache reuse
under `evidence-cache/<job-id>/` in the local settings directory. Each answer
can include optional `retrieval` metadata and `sources` (file, step, job ID,
checksum, first and last line, text and a per-answer reference). The UI resolves
references against that answer only. A matching reference establishes provenance
of the excerpt, not validity of a scientific inference.

`retrieval.events` records the ordered round / tool / file actions and a short
literal call detail for the live activity timeline. The panel rebuilds the
timeline from these saved events (older records fall back to `trace`).
`notice` is reserved for real tool errors or excerpts still truncated (for
example an over-long line). Build 80 renders the activity list and the reasoning
text together inside the existing 思考过程 block (same title); the separate
证据来源 block is removed, while snippets and provenance stay in the saved
record. Build 81 removes the per-answer round/call/character caps so the planner
itself decides when retrieval is complete. Build 82 makes evidence views
additive: they only add bulky detail, never drop the compact per-step rows or
`strongest_by_condition`; a `selection_note` restates that re-selected evidence
wins over older “missing data” answers. Chart markers accept one or comma-
separated numeric columns for grouped plots.

## research-v1 · local, read-only analysis (panel 83)

The planner may request analyze_results with an operation, field, optional paired
x_field, explicit scope, task filter, grouping, ordering and output unit. Only
the current target supplies records. Keys are exact, units are registered and
operations are enumerated. No expression, path, raw values or job submission
is accepted. An explicit list is always labelled as a subset. The authoritative
manifest is separate from the rows returned. Legacy digests without a manifest
have unknown coverage. Each requested key is included, excluded or missing
exactly once. Unexpected rows are quarantined. Grouping and pairing use stable
keys, never display position. Results reference the target, evidence revision,
request, unrounded values, units, checks and source field paths. The versioned
contract is local to the discussion and adds no controller or worker endpoint.

Checks distinguish pass, warn, block and unknown. Missing prerequisites restrict
the affected operation or interpretation. A completed process alone does not
establish a stationary point, comparable reference or shared state identity.
The writer references result IDs. Local rendering owns numbers, citations,
coverage, table and restrictions. On invalid output retry once then show only
local results. No unchecked quantitative draft is streamed for this path.

## Panel 84 · research memory and retrieval

A discussion revision points to a target-bound research-state-v1 JSON file.
Use the existing atomic JSON writer, serialize commits by target and compare
the revision captured before analysis. Commit the discussion pointer last.
Unsupported or corrupt state is read-only. Only user notes seed legacy state.
Scientific results retain source dependencies. Stale and superseded findings
cannot support future answers. Recalculation uses a stored request by ID only.
Model proposals are questions or hypotheses, never operator actions or facts.
All edits are local. No controller or worker API changes.

Within a turn deduplicate normalized tool calls and snippets. Between turns
reuse only versioned, integrity-checked extractions. Distinguish pending,
found, absent, unavailable and truncated. Stop after two consecutive rounds
with no new evidence, viable range or pagination progress. Keep advancing
long searches and retain partial results and original cancellation semantics.

## Panel 85 · artifact-v1

Structured research results own an append-only list of display revisions.
An edit is bound to a discussion target and revision, artifact ID and current
artifact revision. A display patch changes only enumerated presentation
properties. Data changes accept a typed AnalysisRequest and run the ordinary
analysis and scientific checks on the stored digest. Old evidence must first
be refreshed or recalculated. Undo creates another revision pointing to the
previous display and result. Legacy Markdown remains readable.

The panel returns an observed table count, visible SVG mark count, series,
legend count, resolved colors and status for the exact revision. The local
bridge checks these against the bound rows before saving. A failed chart
keeps its table and last successful revision. Receipts confirm DOM output
only. No model-provided markup, selectors, scripts, CSS or raw rows are
accepted. All actions are local, with no controller or worker changes.

## Panel 86 · research guidance (M6)

`discussion.conflicts` deterministically detects duplicate step keys, mixed
reference conditions, mixed units, review status, abnormal termination,
input conflicts, geometry mismatches, unstable transition-state numbering and
disputed research findings. It works only from the target-local digest and
current analysis checks and never reads a file, calls a model or writes a
queue. A conflict carries its affected ids, a distinction method and (for a
disputed finding) both the supporting statement and the objection.

`discussion.guidance` ranks next steps by the smallest useful action: reuse
existing evidence, reread a delivered file or reanalyse locally, and only
then consider a new calculation. Each typed step states its hypothesis, the
data it needs, how the judgement would change and whether the current
software supports it. It is `status=proposed`; no step can enqueue a job.
The record keeps `guidance`, `conflicts` and `next_steps`; saved turns keep
the last two. Any conflict that changes the conclusion is prepended to the
answer once by local code while the system prompt asks for the same order.
A style-only command keeps its `status_labels` only. Greetings and smalltalk
get no guidance. Old discussions without these fields remain readable.

The writer's optional hypothesis must not propose a recalculation when the
evidence already answers within scope (`check_result(... allow_new_work=...)`).
No controller, worker or wire contract changes; the panel build is 86.

## Panel 87 · publication-v1 (M6.1)

The discussion binds explicit sample selection before planner calls. Analysis
requests supply the metric and comparison groups. Evidence issues stay scoped
to the affected rows and group. A roster count is a local observation, separate
from inference. With unresolved conflicts and no checked results the publisher
emits a local evidence summary and proposed checks before any model text can
stream. Checked reports admit only ordered result references and an optional
plot. Suggestions carry a validated read-only tool request or identify a
manual review. Duplicate identifiers cannot resolve a file. Saved publication
metadata is additive and older transcripts remain readable.

## M7 research scope and measurement eligibility

The optional AnalysisRequest.design binds factors, controls, strata,
independent_id and pair_key to observed fields. A question-v1 plan references
the target, evidence revision, operation, response, optional predictor, scope,
required fields and role origins. Explicit selections narrow the denominator.
Check controls and identifier uniqueness inside each stratum before computing.
A pair key guards identity and does not implement a paired estimator.
analyze_questions handles up to six proposals independently. Preserve valid
results and identify unresolved requests with at most one clarification.

quality-v1 decisions attach to record, field and use. Follow declared field
dependencies and source issues, including grouping and control inputs. Allow
limited use only with evidence of independence. Unknown dependencies, conflicting
sources or incompatible units cannot be cleared by acknowledging a warning.
Adapter rules stay separate from the generic dependency traversal.

Field reviews persist locally with the result, observation, operation, field,
reason, time and source revision. Rebind against current evidence before
analysis and recalculation. Historical output remains available for inspection.
Legacy roster recovery is read-only and requires matching target and membership.
Keep missing denominators unknown. No controller or worker migration is needed.
