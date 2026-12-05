#!/usr/bin/env bash
# Runs ON THE SERVER as user `flood` after CI has rsynced the files.
# Requires the system package python3.12-venv (one-time, installed by an admin).
set -euo pipefail
cd /opt/flood-app

# (Re)create the venv if it is missing or incomplete (e.g. created without pip)
if [ ! -x .venv/bin/pip ]; then
  rm -rf .venv
  python3 -m venv .venv
fi
.venv/bin/pip install --quiet --disable-pip-version-check -r requirements-app.txt

sudo /usr/bin/systemctl restart flood-app

for i in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8501/_stcore/health >/dev/null 2>&1; then
    echo "flood-app healthy"
    exit 0
  fi
  sleep 1
done
echo "flood-app did not become healthy" >&2
sudo /usr/bin/systemctl status flood-app --no-pager >&2 || true
exit 1
