#!/usr/bin/env bash
# One-click demo server launcher (run inside WSL).
set -e
source ~/seekdb-labs/project2/.venv/bin/activate
cd "$(dirname "$0")"
echo $$ > /tmp/seekdb_demo_server.pid
echo "[demo] starting Flask on http://127.0.0.1:5000"
echo "[demo] $(date)" > /tmp/seekdb_demo_server.log
exec python app.py >> /tmp/seekdb_demo_server.log 2>&1
