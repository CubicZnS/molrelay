#!/bin/sh
set -eu
cd "$(dirname "$0")"
VENV="${MOLRELAY_VENV:-$HOME/Library/Application Support/MolRelay/venv}"
if ! "$VENV/bin/python" -c 'import rdkit, uvicorn' 2>/dev/null; then
    ./scripts/setup.sh
fi
printf '%s\n' 'MolRelay · 本机构象筛选' '输入阿司匹林、乙醇、正丁烷或咖啡因。回车默认计算阿司匹林。'
IFS= read -r query
folder="results/$(date +%Y%m%d-%H%M%S)-$$"
./scripts/molrelay demo --out "$folder" -- "${query:-阿司匹林}"
cat "$folder/report.md"
open "$folder"
