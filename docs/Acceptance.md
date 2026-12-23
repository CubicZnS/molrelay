# Panel 1.2 · ChemDraw M2

See [M2 validation](M2-Validation.md) for the 2026-12-23 three-host rehearsal, scoped Windows comparisons and outstanding release checks. The v0.2 entries below describe the earlier baseline.

# Release gates · v0.2

1. **Gaussian preparation and analysis** · Implemented and tested against [74 public files](../validation/README.md). Multilayer observables remain under review. No physical Gaussian job was performed.
2. **Execution and delivery** · Offline tests cover both synthetic subprocess interfaces, preflight inputs, termination handling, cancellation, per-engine routing, wrong log detection, replay-safe upload, checkpoint reassembly and error delivery. The [Windows procedure](Gaussian.md) still needs a licensed host, physical locking and a real private network.
3. **Planning** · Keep calculations operator-initiated. Validate checkpoint reuse and process ownership before enabling unattended retries or remote agent calls.
4. **Workbench** · Local SVG and CSV exports are available. Remote monitoring and project comparisons remain future work.

## Archived v0.1 baseline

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
