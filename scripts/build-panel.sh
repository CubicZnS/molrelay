#!/bin/sh
set -eu
cd "$(dirname "$0")/../panel"
APP="${1:-$HOME/Applications/MolRelay.app}"
VENV="$HOME/Library/Application Support/MolRelay/venv"
"$VENV/bin/python" -IB -c 'import pydantic, rdkit, sys; assert sys.version_info >= (3, 12)'
case "$APP" in
    /*.app) ;;
    *) echo "Expected an absolute .app destination" >&2; exit 1 ;;
esac
if [ -e "$APP" ]; then
    echo "Choose an unused absolute destination ending in .app" >&2
    exit 1
fi
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
CONTENTS="$BUILD/MolRelay.app/Contents"
RES="$CONTENTS/Resources"
mkdir -p "$CONTENTS/MacOS" "$RES/ui" "$BUILD/Icon.iconset"
CLOUD="${MOLRELAY_ELECTRON_CLOUD:-$PWD/../../电子云可视化}"
if [ -f "$CLOUD/tools/build-molrelay.mjs" ]; then
    mkdir "$RES/electron-cloud"
    cp panel.css "$RES/electron-cloud/"
    npm install --prefix "$BUILD/cloud-deps" --prefer-offline --no-audit --no-fund --ignore-scripts \
        three@0.161.0 esbuild@0.27.7
    node "$CLOUD/tools/build-molrelay.mjs" "$BUILD/cloud-deps" "$RES/electron-cloud"
elif [ -n "${MOLRELAY_ELECTRON_CLOUD:-}" ]; then
    echo "Missing Electron Cloud tools/build-molrelay.mjs" >&2
    exit 1
else
    echo "Building without Electron Cloud (sibling checkout unavailable)" >&2
fi
swiftc -O main.swift DrawingInput.swift ElectronCloud.swift -o "$CONTENTS/MacOS/MolRelay"
cp Info.plist "$CONTENTS/"
cp snapshot.py windows.py mini.py bridge.py "$RES/"
cp atom.svg index.html panel.css panel.js actions.js research.js batch.js answers.js artifacts.js insight.js studio.js i18n.js "$RES/ui/"
cp -R vendor "$RES/ui/"
mkdir "$RES/molrelay"
cp ../molrelay/*.py "$RES/molrelay/"
# Resolve and pin the existing private controller at build time only.
ssh -T -oBatchMode=yes -oStrictHostKeyChecking=yes -oConnectTimeout=5 mac-mini \
    '/Applications/Tailscale.app/Contents/MacOS/Tailscale serve status' \
    | awk '/^https:\/\/[a-zA-Z0-9.-]+\.ts\.net:8443 / {print $1}' > "$RES/controller.txt"
if [ "$(wc -l < "$RES/controller.txt")" -ne 1 ]; then
    echo "Cannot determine the private Mac mini endpoint" >&2
    exit 1
fi
WHEEL="${MOLRELAY_CATALOG_WHEEL:-$BUILD/chemicals-1.5.2-py3-none-any.whl}"
if [ ! -f "$WHEEL" ]; then
    "$VENV/bin/python" -m pip download -q --disable-pip-version-check --no-deps \
        --only-binary=:all: chemicals==1.5.2 -d "$BUILD"
fi
PYTHONPATH=.. "$VENV/bin/python" ../scripts/build_catalog.py "$WHEEL" "$RES"
for size in 16 32 128 256 512; do
    for scale in 1 2; do
        suffix=""
        if [ "$scale" = 2 ]; then suffix="@2x"; fi
        sips -s format png -z "$((size * scale))" "$((size * scale))" atom.svg \
          --out "$BUILD/Icon.iconset/icon_${size}x${size}$suffix.png" >/dev/null
    done
done
iconutil -c icns "$BUILD/Icon.iconset" -o "$RES/MolRelay.icns"
codesign --force --sign - "$BUILD/MolRelay.app"
mkdir -p "$(dirname "$APP")"
mv "$BUILD/MolRelay.app" "$APP"
echo "$APP"
