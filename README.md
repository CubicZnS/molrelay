# MolRelay

Personal computational chemistry queue for a laptop, Mac mini and Windows workstation.

## Development

Use 64-bit Python 3.12–3.14 in a local virtual environment. Run pip install -r requirements-dev.txt and python -m molrelay --help from the repository root. See AGENTS.md for tests, formatting, types and bytecode build. The source tree runs directly without a compiler toolchain.

## Map

molrelay/ contains the CLI, controller, worker and chemistry modules. tests/ holds verification. scripts/ holds host launchers. docs/ covers research and machine acceptance. See PRD.md for the three gates and Tech-Spec.md for protocol decisions.

Initial status: starting phase 1.
