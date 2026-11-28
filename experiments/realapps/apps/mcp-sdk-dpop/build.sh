#!/usr/bin/env bash
# Assemble a staging build context (SDK clone + our server + patch) and build the two images.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${MCPSDK_SRC:-/tmp/mcpsdk-src}"
STAGE=/tmp/w24-build

[ -d "$SRC/packages/server/src/server/middleware/dpop.ts" -o -f "$SRC/packages/server/src/server/middleware/dpop.ts" ] || { echo "SDK clone not at $SRC"; exit 1; }

rm -rf "$STAGE"
mkdir -p "$STAGE"
# copy SDK source without .git / node_modules to keep the context small
( cd "$SRC" && tar --exclude='.git' --exclude='node_modules' --exclude='**/dist' -cf - . ) | ( cd "$STAGE" && tar -xf - )
mkdir -p "$STAGE/examples/w24-dpop"
cp "$HERE/server/package.json" "$HERE/server/server.mjs" "$STAGE/examples/w24-dpop/"
cp "$HERE/sdk-cdig-mcpbind-fix.diff" "$STAGE/fix.diff"

echo "=== building baseline image (unpatched PR) ==="
docker build -q -f "$HERE/Dockerfile" --build-arg APPLY_FIX=0 -t w24-mcpsdk-app:baseline "$STAGE"
echo "=== building fixed image (patched: cdig + hdr options) ==="
docker build -q -f "$HERE/Dockerfile" --build-arg APPLY_FIX=1 -t w24-mcpsdk-app:fixed "$STAGE"
echo "DONE"
docker images | grep w24-mcpsdk-app || true
