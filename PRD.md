# MolRelay · Gaussian roadmap

The owner needs auditable Gaussian calculations from a laptop, with the queue on a Mac mini and a licensed Windows workstation. No paid API, general shell, public hosting or account system. The existing MMFF demo stays available separately. It is never a step in the Gaussian pipeline.

## 1 — Prepare and interpret Gaussian jobs

Build reproducible input from explicit coordinates, electronic state, resources, method, basis and solvent. Support SP, Opt, Freq, Opt+Freq, TS, IRC, TD and linked refinement. Read real 09/16 outputs, keep link boundaries, units and incomplete values visible. Check energy, modes and geometry against independent data. Diagnose failures and recommend a bounded next step. Never silently change the requested model.

## 2 — Execute and deliver

Exercise a local executable adapter with isolated scratch, preflight, timeout, cancellation and progress. Rehearse remote submission and delivery with explicit dry-run jobs and role-bound checkpoint transport. Require the installed Windows revision and license for final qualification. Compare manual and automated water jobs, then locked launch, process-tree cleanup, interrupted upload and checkpoint restart before enabling remote production execution.

## 3 — Scientific agent

After qualification, let a planner propose structured jobs with review of charge, spin, method, resources and expected stationary point. Add audited retry decisions, automated workflows and a restricted remote MCP surface. Never infer a minimum solely from normal termination.

### Next priority — ChemDraw-first scientific planner (2026-12-26)

**First local slice implemented (2026-12-26, panel 2.0 build 57); not yet qualified on Windows.** Structure provenance comes before autonomous planning. The user draws and exports the molecule in ChemDraw; local deterministic code imports, validates and embeds the structure. The LLM receives confirmed structure references and the research question, and proposes a bounded calculation plan only. It must not invent or write molecular files, SMILES, atom coordinates, connectivity, stereochemistry, charge or Gaussian decks. Missing or ambiguous structure/electronic state requires operator clarification, not an LLM guess.

1. Extend the existing local `structure-v1` / `template-v1` preview flow into a reusable confirmed structure and conformer reference, including source digest and atom mapping. Preserve manual SMILES, XYZ and CAS entry as explicit legacy/operator paths; never substitute them silently for the ChemDraw source in the agent workflow.
2. Define and test a versioned proposal contract referencing only authorized structures and supported templates. Validate electronic state, method, basis, solvent, dependencies and resource budget deterministically; show the exact generated deck(s) for explicit operator approval before using existing `gaussian-v1` / `batch-v1` submission.
3. Start with single-structure Opt+Freq and existing conformer batches, then link their verified results to the grounded LLM explanation layer. The model advises on next steps; it never edits results, calculates populations, bypasses scientific checks or automatically relaunches a job.

Acceptance requires structure fidelity for stereochemistry, formal charge, E/Z and atom mapping; rejection of unconfirmed/changed references and unsupported model proposals; reproducible drafts and unchanged queue state before approval; local tests and one real Windows end-to-end public test molecule. See [next-step implementation plan](docs/ChemDraw-Research-Plan.md#9-下一步--chemdraw-优先的科学规划-agent).

The first local slice is `plan-v1` plus the two-pane studio: all manual Quantum parameters are available to the planner (`agent_plan.py`), a strict proposal is validated through the same `batch_preview` path, and only an explicit confirmation plus the existing Operator passphrase submits it. See [LLM-Planning.md](docs/LLM-Planning.md).

## 4 — Workbench

Compare consistent methods, thermochemical conditions, geometries and spectra. Add project history and mobile monitoring after stable physical deployment.

## v0.3 state — Windows 16W qualification (2026-12-20)

- **1 Prepare and interpret** — implemented for fixed templates (SP, Opt, Freq, Opt+Freq, TS, IRC, TD, refine); validated on 74 public logs. `refine` keeps low-level thermal terms and the Link1 high-level SP energy separate; `--target minimum` does not apply to the final SP section.
- **2 Execute and deliver** — Windows 11 + Gaussian 16 Revision A.03 files-mode execution, discovery, incremental progress, formchk conversion, checkpoint restart and chunked delivery were exercised on the real workstation. Water manual vs automatic: ΔE 0 Eh, Δν 0 cm⁻¹, Δgeometry 0 Å. A locked-screen job completed without input. Upload interruption and lost finish acknowledgement recover without rerunning Gaussian.
- Qualified local path: `python -m molrelay worker --engine gaussian-v1 --url URL --name win01` (or `scripts\gaussian-worker.cmd URL`). The former manual `quantum claim/launch/deliver` commands remain for operator-controlled runs.
- **Still gated** — Mac mini/Tailscale three-host HTTPS, sign-out/reboot recovery, automatic retry/remediation, and remote agent-driven quantum submission. Login-task install/uninstall scripts exist but are not registered.
- **3 Agent / 4 Workbench** — unchanged; workbench exports stay local.

## v0.4 state — research batches (ChemDraw research plan M3, 2026-12-24)

- **Done in source / local synthetic validation:** operator-built `batch-v1` dependency graphs of fixed gaussian-v1 jobs; selected SDF records and bounded ETKDGv3 conformers; `after` dependencies, `geometry_from` follow-up single points; `max_jobs`/`max_parallel` budget; partial failure, `waiting`/`blocked` states, batch cancel and controller-restart recovery. See [M3 batch](docs/M3-Batch.md).
- **Validated:** win01 isolated checkout passed 106 tests/Ruff/mypy and one real water Opt+Freq → geometry-derived Def2TZVP SP batch (complete, both normal, both fetched); see Windows report §12. Then the three hosts were updated and a production HTTPS batch completed both normal steps, with six artifact digests verified after chunked download (see M3-Batch.md).
- **Not done:** logout/reboot recovery (Windows logon task registered 2026-12-25; real logon not yet verified), batch-level wait/fetch/cancel panel pages (a local batch preview/submit dialog exists in panel 1.3), automatic energy ranking or thermochemical aggregation (M4), and PRD stage 3 scientific agent. Electron-structure visualization was explicitly excluded; file delivery remains the existing job.log/job.fchk path.

## v0.5 state — electronic-structure files: density and HOMO/LUMO cubes (2026-12-24)

- **Done and validated on Windows 16W for water SP (2026-12-24):** an optional `gaussian-v1` `cubes` field (`none`, `density`, `frontier`, `density+frontier`). After formchk, the worker runs fixed `cubegen.exe` commands from `job.fchk` for the full-electron density (`FDensity=SCF`) and HOMO/LUMO (`homo.cube`/`lumo.cube` for one printed alpha block, alpha/beta names when both spin blocks print). Cube files use the existing fixed-name chunk transfer; a new `electronic-v1` claim capability keeps them away from workers that cannot produce them. Analysis now keeps the full printed orbital levels, frontier orbital numbers, `electron_count` and `step-N.orbitals.csv`, checks occupied counts, and validates cube grid, atom order, density integral (1%) and orbital normalization (2%). See [Electronic-Structure.md](docs/Electronic-Structure.md).
- **Validated scope and remaining limits:** job `7f175262f666e4c28ca9a39a86bb022d` (water SP, 80³, density ∫ρ=9.938826 e, HOMO/LUMO norms 0.99999/0.99915) is `succeeded`/`normal`. The first job exposed that cubegen `density=scf` is frozen-core (7.99679 e); `FDensity=SCF` fixed it. Other tasks/molecules/spin channels are still untested. No visualization or isosurface. Hirshfeld/CHELPG/ESP/spin density/NBO remain undone; the qualified water references keep their old decks and `cubes="none"`.

## v0.6 state — first M4 workflow: conformer relative free energy and population (2026-12-24)

- **Done and validated on a real two-conformer ethanol OptFreq batch (2026-12-24):** `batch conformers <fetched-dir> --out <new-dir>` reads a fetched `batch-v1` directory and writes `conformer-v1`: coverage, ranked relative G (ΔG in kJ/mol and kcal/mol), Boltzmann weights with explicit g (default 1), proper-rotation all-atom RMSD duplicate groups, and a report. It requires all selected root optfreq candidates to be succeeded/normal at the same level/charge/spin/solvent/temperature; incomplete, non-comparable or empty sets produce no population. See [M4-Conformers.md](docs/M4-Conformers.md).
- **Not done:** broader multi-conformer/method benchmarks; level-consistent higher-level single points; symmetry-aware degeneracies; BDE, NMR or UV-Vis comparison; the rest of M4.

## v0.7 state — grounded LLM batch reading (2026-12-25)

- **Done and validated on the real 20-step ethylene glycol batch (81ea…):** the panel batch bar's 「解读」 button and `python -m molrelay batch explain <fetched-dir> --out <dir>` build `batch-explain-v1` (coverage, step issues, unchanged `conformer-v1`, an explicit conditional eligible-subset view and heuristic same-structure/mirror diagnostics) and send only that digest to a configured OpenAI-compatible LLM (default DeepSeek `deepseek-flash`). The answer is advisory, saved with hashes under `~/Library/Application Support/MolRelay/analyses/`, and never changes queue, result files or scientific status. The API key lives in the macOS login Keychain; endpoint/model are local settings. See [LLM-Analysis.md](docs/LLM-Analysis.md).
- **v0.7 build 29:** clicking 「解读」 opens the dialog immediately; the bridge streams OpenAI-compatible SSE `reasoning_content` and `content` deltas into the dialog (throttled progress lines, not a new HTTP route), then renders the final saved record. See [LLM-Analysis.md](docs/LLM-Analysis.md).
- **v0.7 build 30:** streaming shows 「取消解读」; it stops the local bridge process (SIGTERM/SIGKILL fallback), invalidates queued progress via an epoch and saves no partial analysis.
- **Limits:** no new controller/worker contract, no single-job explanation, follow-up chat or cost accounting. LLM text can be wrong; symmetry diagnostics are a heuristic outside conformer-v1. The 20-step batch remains incomplete (16 normal, 3 review, 1 failed): no full population conclusion; its eligible subset is conditional only. PRD stage 3 scientific agent remains unimplemented.
