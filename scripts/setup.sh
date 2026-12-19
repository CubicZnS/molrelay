#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
VENV="${MOLRELAY_VENV:-$HOME/Library/Application Support/MolRelay/venv}"
python3 -c 'import sys; assert (3,12) <= sys.version_info[:2] <= (3,14), "Use Python 3.12 to 3.14"'
python3 -m venv "$VENV"
case "${1:-full}" in
  agent) REQS=requirements-agent.txt ;;
  control) REQS=requirements.txt ;;
  full) REQS=requirements-worker.txt ;;
  *) echo "Usage: setup.sh [control|full|agent]" >&2; exit 1 ;;
esac
"$VENV/bin/python" -m pip install --only-binary=:all: -r "$REQS"
"$VENV/bin/python" -m molrelay doctor
