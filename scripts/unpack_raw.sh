#!/usr/bin/env bash
# Extract every packed raw-log archive in place (see RAW_ARCHIVES.txt). Run from the repo root.
set -euo pipefail
find experiments -name '*.tar.xz' | while read -r a; do
  echo "extracting $a"; tar -C "$(dirname "$a")" -xJf "$a"
done
