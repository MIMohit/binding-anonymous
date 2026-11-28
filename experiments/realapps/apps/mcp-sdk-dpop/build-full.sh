#!/usr/bin/env bash
# Build the full-handler images (SDK clone + server-full + patch), baseline and patched.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${MCPSDK_SRC:-/tmp/mcpsdk-src}"
STAGE=/tmp/w24-build-full
[ -f "$SRC/packages/server/src/server/middleware/dpop.ts" ] || { echo "SDK clone not at $SRC"; exit 1; }
rm -rf "$STAGE"; mkdir -p "$STAGE"
( cd "$SRC" && tar --exclude='.git' --exclude='node_modules' --exclude='**/dist' -cf - . ) | ( cd "$STAGE" && tar -xf - )
mkdir -p "$STAGE/examples/w24-dpop-full"
cp "$HERE/server-full/package.json" "$HERE/server-full/server.mjs" "$STAGE/examples/w24-dpop-full/"
cp "$HERE/sdk-cdig-mcpbind-fix.diff" "$STAGE/fix.diff"
docker build -q -f "$HERE/Dockerfile.full" --build-arg APPLY_FIX=0 -t w24-mcpsdk-full:baseline "$STAGE"
docker build -q -f "$HERE/Dockerfile.full" --build-arg APPLY_FIX=1 -t w24-mcpsdk-full:fixed "$STAGE"
docker images | grep w24-mcpsdk-full || true
