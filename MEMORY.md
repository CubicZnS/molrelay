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
