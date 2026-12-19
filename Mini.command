#!/bin/sh
set -eu
cd "$(dirname "$0")"
VENV="${MOLRELAY_VENV:-$HOME/Library/Application Support/MolRelay/venv}"
if ! "$VENV/bin/python" -c 'import fastapi, uvicorn' 2>/dev/null; then
    ./scripts/setup.sh control
fi
printf '%s\n' 'MolRelay · 控制端仅监听 127.0.0.1:8731。请分别输入两组不同的随机口令，至少 24 个可打印 ASCII 字符。' '保持本窗口运行。跨设备连接请参阅 docs/Deployment.md。'
exec ./scripts/molrelay serve
