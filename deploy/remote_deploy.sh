#!/usr/bin/env bash
# Runs ON THE SERVER as user `flood` after CI has rsynced the files.
# The site is static (frontend/, served by nginx), so nothing is installed or restarted:
# this only checks that the files arrived.
set -euo pipefail
cd /opt/flood-app
for f in frontend/index.html frontend/js/app.js frontend/data/meta.json frontend/data/pointinfo.png; do
  [ -s "$f" ] || { echo "missing: $f" >&2; exit 1; }
done
echo "frontend deployed: build $(grep -o '"build": "[0-9]*"' frontend/data/meta.json)"
