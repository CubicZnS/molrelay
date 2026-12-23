# MolRelay

## MacBook 运行面板

Open `~/Applications/MolRelay M2.app` (panel 1.2) to monitor the existing three-host setup,
preview a Gaussian job, submit it and download verified results.
Use ChemDraw → Edit → Copy As → SMILES or import a single MOL / restricted CDXML.
Inspect the synchronized 2D and 3D views, confirm the deck and review individual
Gaussian sections after download. See [examples](examples/chemdraw) and
[qualification limits](docs/M2-Validation.md).

Build on the MacBook with `./scripts/build-panel.sh "$HOME/Applications/MolRelay M2.app"` after `./scripts/setup.sh`.
The script needs Swift, RDKit in the default local Python environment, and
the configured `mac-mini` SSH alias to pin the existing Tailscale Serve HTTPS origin.
It extracts a local CAS index from a digest-checked chemicals 1.5.2 wheel
(downloaded from PyPI or supplied via an absolute `MOLRELAY_CATALOG_WHEEL` path).
It will not overwrite an existing application. Pass a new absolute .app path for a second build.
See [panel instructions and status meanings](docs/Deployment.md#本机运行面板).

[中文上手与三机部署](docs/Deployment.md) · [Acceptance](docs/Acceptance.md) · [Research notes](docs/Research.md) · [Aspirin example](examples/aspirin/report.md) · [CI](https://github.com/CubicZnS/molrelay/actions)

## Gaussian first · v0.2

[中文 Gaussian 操作指南](docs/Gaussian.md) · [74-file validation](validation/README.md) · [Development plan](PRD.md)

Prepare reviewed Gaussian inputs, analyze existing logs and hand off files through a private queue. This workflow performs no MMFF minimization. The licensed quantum engine runs only on a separately qualified host. For an existing checkout refresh dependencies with `./scripts/setup.sh` on macOS or `scripts\setup.cmd` on Windows.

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
| Gaussian | Local water input, experimental launch harness and output checks. Operator-controlled handoff, file return and diagnostics. Unattended production launch remains gated. |

**Limits** · One trusted operator and trusted workers. No unattended restart, general chat server, public endpoint, docking or automatic checkpoint restart. Screens are restricted to supported neutral, closed-shell single fragments with 2–40 heavy atoms, defined stereochemistry and available MMFF parameters. Isotope effects, protonation searches, solvent, entropy and quantum energies are outside this model. Use the output as candidates for independent verification.

## Project map

| Path | Purpose |
| --- | --- |
| [PRD.md](PRD.md) / [Tech-Spec.md](Tech-Spec.md) | Scope, four milestones and protocol |
| [molrelay/contracts.py](molrelay/contracts.py) | Shared strict models, request grammar, artifact verification |
| [controller.py](molrelay/controller.py) / [client.py](molrelay/client.py) | Queue transactions, access control, HTTP client, export |
| [worker.py](molrelay/worker.py) / [chemistry.py](molrelay/chemistry.py) | Claims, progress, persistence and chemistry |
| [gaussian.py](molrelay/gaussian.py) / [agent.py](molrelay/agent.py) | Local qualification and optional tools |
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
