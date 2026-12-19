# Development rules

Read PRD.md, Tech-Spec.md, MEMORY.md and README.md first. Keep contracts explicit, versioned and shared across the CLI, controller and worker. Use Python 3.12+ with pathlib and subprocess argument lists. Keep Windows scripts compatible with standard cmd.exe. Never accept arbitrary commands, executable paths or output filenames over the network. Keep secrets, research data and live databases out of Git. Do not change machine services or firewall rules as part of setup.

Dev entry: python -m molrelay --help. Test: python -m unittest discover -s tests -v. Lint: ruff check . and ruff format --check . Type check: mypy molrelay. Build: python -m compileall -q molrelay. Run the real demo before release and check the Windows job. Label synthetic fixtures and distinguish simulated tests from physical machine validation.
