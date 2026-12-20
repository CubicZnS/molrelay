# Development rules

Read PRD.md, Tech-Spec.md, MEMORY.md and README.md first. Keep contracts explicit, versioned and shared across the CLI, controller and worker. Use Python 3.12+ with pathlib and subprocess argument lists. Keep Windows scripts compatible with standard cmd.exe. Never accept arbitrary commands, executable paths or output filenames over the network. Keep secrets, research data and live databases out of Git. Do not change machine services or firewall rules as part of setup.

Dev entry: python -m molrelay --help. Test: python -m unittest discover -s tests -v. Lint: ruff check . and ruff format --check . Type check: mypy molrelay. Build: python -m compileall -q molrelay. Run the real demo before release and check the Windows job. Label synthetic fixtures and distinguish simulated tests from physical machine validation.

## Windows Gaussian 16W rules (v0.3)

- On the licensed Windows host use the files interface: `g16.exe job.gjf job.log` with cwd set to the task folder, a task-local scratch in `GAUSS_SCRDIR`, `GAUSS_EXEDIR` set to the g16 directory, and PATH prefixed with it. Missing `GAUSS_EXEDIR` makes g16 exit 2057 (`No executable for file l1.exe`). The stdio interface did not produce a usable log; do not use it.
- Discover Gaussian through `molrelay.winenv` (`--exe`, `MOLRELAY_G16_EXE`, `GAUSS_EXEDIR`, candidate drives, PATH); do not hard-code `C:\G16W`. `python -m molrelay quantum doctor` reports the result.
- Gaussian jobs use `engine=gaussian-v1` (`python -m molrelay worker --engine gaussian-v1 ...`). `screen-v1` workers must not claim them. `/nodes` exposes the engine seen in the last claim/heartbeat.
- A claimed attempt must never be relaunched after a worker restart. Replay `delivery.json`/already uploaded chunks; if execution never completed, report `interrupted` and let the operator decide. Keep `job.log`/`chk`/`fchk` out of Git.
- `formchk` output has no literal `FCHK` header; validate header fields and `Number of checks`/atoms or unfchk roundtrip instead. Kill the full Gaussian process tree on timeout/cancel, including late `Gau-<pid>` helpers.
- After changing execution code, run the 69-test suite, ruff, mypy and (when possible) a real water run; record evidence in docs/Windows-Test-Report.md.
