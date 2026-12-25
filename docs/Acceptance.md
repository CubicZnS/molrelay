# Panel 1.2 · ChemDraw M2

**v0.6 conformer summary (2026-12-24)** — operator-local `batch conformers` emits `conformer-v1` ΔG ranking, weights, coverage and duplicate groups from a fetched batch. Validated on a real two-conformer ethanol OptFreq batch on Windows 16W (candidates 2, eligible 2, complete; ΔG 0.010502 kJ/mol, weights 50.106/49.894%); 127 tests pass on macOS and Windows; see [M4-Conformers.md](M4-Conformers.md).

**v0.5 electronic-structure files (2026-12-24)** — optional `cubes` for full-electron density and HOMO/LUMO, fixed `cubegen.exe` (`FDensity=SCF`) commands, `electronic-v1` claim capability, validated fixed-name cube transfer, orbital CSV. Validated on Windows 16W water SP (job `7f175262f666e4c28ca9a39a86bb022d`, normal; 80³ density integral 9.938826 e, HOMO/LUMO norms 0.99999/0.99915); see [Electronic-Structure.md](Electronic-Structure.md).

See [M2 validation](M2-Validation.md) for the 2026-12-23 three-host rehearsal, scoped Windows comparisons and outstanding release checks. The v0.2 entries below describe the earlier baseline.

**M3 research batches (2026-12-24)** — `batch-v1` is deployed on the three hosts: Mac mini controller (restarted, schema migrated), Windows worker (restarted on df8a9c7), MacBook panel 2.0 build 11. The panel adds 「新建研究批次」 (SMILES conformers or multi-record SDF → preview → authorized submit) and the queue detail shows batch and step. A production HTTPS batch (water Opt+Freq → geometry-derived Def2TZVP SP) completed both normal steps and all six artifact digests verified after chunked download; see [M3 batch](M3-Batch.md). Batch-level wait/fetch/cancel pages and logout/reboot recovery remain unverified.

# Release gates · v0.3 (Windows 16W qualified)

Qualified on 2026-12-20 on a real Windows 11 workstation with Gaussian 16 Revision A.03. Full evidence: [Windows-Test-Report.md](Windows-Test-Report.md); setup: [Windows-Setup.md](Windows-Setup.md); internals: [Gaussian16W-Integration.md](Gaussian16W-Integration.md).

| Gate | Evidence | Remaining check |
| --- | --- | --- |
| 1 · Gaussian preparation and analysis | 74 public files unchanged from v0.2; water/methane/ethanol/SMD/refine real logs parsed; `refine` Link1 keeps low-level thermal and high-level SP separate | ONIOM/multilayer remains review; extend scientific review of unusual outputs |
| 2 · Execution and delivery (Windows 16W) | Files-mode `g16.exe job.gjf job.log` verified; manual vs automatic ΔE = 0 Eh, Δν = 0 cm⁻¹, Δgeometry = 0 Å; gaussian-v1 worker auto-claim→deliver→fetch; formchk/unfchk, checkpoint restart, locked03, interrupted upload and lost finish ack recovery; timeout kills full tree | Mac mini/Tailscale three-host HTTPS, sign-out/reboot recovery, real network cuts, long/large jobs |
| 3 · Planning / Agent | Operator-controlled only; local MCP unchanged; no unattended retry or method change | Remote agent-driven Gaussian submission remains gated |
| 4 · Workbench | Local CSV/SVG/XYZ exports unchanged; fetch adds request/execution/optimized.xyz | Remote monitoring and project comparisons remain future work |

**Verified in this release:** Windows discovery/doctor; input generation; real Gaussian automatic start without GaussView; incremental progress; energy/frequency/thermodynamics parsing; checkpoint conversion and reuse; lock-screen execution; timeouts, input errors and recovery; worker auto claim and result delivery; Windows unit suite (69 tests); GitHub Actions run 50604400699 on windows-latest/macos-latest (commit e7732d3).

**Not verified:** Tailscale/3-host path (Tailscale absent), post sign-out/reboot recovery, actual network loss beyond loopback fault injection, service-session Gaussian. The Windows logon task was registered on 2026-12-25 and tested with Start-ScheduledTask (session 1, Windows Credential Manager credential → sandbox claim), not yet by a real logon.

## Archived v0.2 baseline

The [cross-platform run](https://github.com/CubicZnS/molrelay/actions/runs/50472141435) tested commit 806cba2 on hosted macOS and Windows with Python 3.12. The same 16 tests passed locally on Apple Silicon with Python 3.14.6. See [machine instructions](Deployment.md) for physical acceptance.

| Gate | Evidence | Remaining check |
| --- | --- | --- |
| 1 · Chemistry | Real aspirin screen, explicit OH sampling, SDF round trip, recomputed distances and angles, ordered energies, tamper rejection. Windows demo and Mac CLI passed. | Validate a broader set of molecules before extending the supported domain. |
| 2 · Dispatch | Independent spawned controller and worker processes communicate over loopback HTTP. Tests cover simultaneous claims, role separation, stale ownership, cancellation fencing, timeout, controller restart, lost claim response, interrupted worker, failed upload and lost finish acknowledgement. | Run on the actual three hosts via private HTTPS. Check node visibility, lock screen, network outage and resumption. |
| 3 · Gaussian | Windows input preparation, synthetic rejection tests and a separate real public Gaussian 16 water log parsing test. | Confirm the installed licensed executable, input and output conventions, checkpoint usability, delayed launch while locked and numerical agreement. |
| 3 · Agent | MCP stdio client discovers both tools, plans ethanol, computes coordinates and rejects out-of-range sample counts. | Configure a chosen host explicitly. Remote model-driven jobs remain disabled. |

## Physical test sequence

1. Verify the mini's queue and private HTTPS address. Run the signed-in Windows worker. Confirm that nodes shows recent contact from the expected name.
2. Submit one aspirin job from the laptop and check the ID, local worker journal and downloaded manifest. Verify that the SDF count matches the summary.
3. Lock Windows **before** submitting another request. Check it finishes without unlocking. Keep the machine awake.
4. Simulate an interrupted upload on a test deployment by temporarily stopping only the foreground private proxy during a sufficiently long test calculation. Restore it at the same address. Expect one attempt ID, one result, no second calculation. Never reset global networking or unrelated services for this test.
5. Run the water workflow manually, then by the verified local adapter, then with the screen locked. Record Gaussian revision, command mode, energy difference from the manual reference, frequencies, checkpoint readback and remaining processes. Capture no credentials.
6. Enable remote quantum jobs only after passing all checks and separately defining resource, licensing and output-size limits.
